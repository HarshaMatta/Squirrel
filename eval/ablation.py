"""Engineering-only graph interventions. No tuning or benchmark labels."""
import argparse
import platform
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from memengine.baselines import TOKENIZER, count
from memengine.graph import LINKS
from memengine.notes import Edge, Note
from memengine.retrieval import search
from memengine.vault import Vault
from .runner import code_digest, revision, summarize
from .sweep import atomic, canonical, digest

QUERIES = [
    ("old", "legacy csv", ["v2"], ["legacy"]),
    ("new", "legacy csv", ["v3"], ["modern"]),
    ("unknown", "legacy csv", [], ["legacy"]),
    ("bridge", "migration guide", [], ["legacy"]),
    ("unrelated", "terminal font", [], []),
    ("overlap", "legacy csv delimiter", [], []),
]


def build(vault):
    notes = [
        Note("legacy", "Fix", "a", "one", "Legacy CSV", "Use BOM.", ("t1",)),
        Note("modern", "Fix", "b", "two", "Legacy CSV", "Use UTF-8.", ("t2",),
             conditions=("v3",), edges=(Edge("IMPROVES_ON", "legacy"),)),
        Note("route", "Fact", "a", "one", "Migration guide", "Export checklist.", ("t3",),
             derived_from=("legacy",)),
        Note("noise", "Fact", "c", "three", "Colors", "Terminal palette.", ("t4",),
             edges=(Edge("ALTERNATIVE_TO", "route"),)),
    ]
    for note in notes:
        vault.write(note)
        # Constructed state for a graph unit experiment, never real test evidence.
        vault.receipt(note.id, "synthetic", "synthetic precondition", 0,
                      expected_digest=note.digest())
    return [note.digest() for note in notes]


def strategies():
    yield "lexical", {"hops": 0}
    yield "two_hops", {"hops": 2}
    yield "beam", {"hops": 3, "width": 2}
    yield "bounded_bfs", {"hops": 3, "limit": 12}
    for link in sorted(LINKS):
        yield "without_" + link, {"hops": 2, "disabled": [link]}


def run_matrix(budget=400):
    commit, dirty = revision()
    rows = []
    with TemporaryDirectory() as directory:
        vault = Vault(Path(directory))
        hashes = build(vault)
        for name, settings in strategies():
            for channel in ("pull", "push"):
                for threshold in (0.25, 0.6, 0.9):
                    observations = []
                    for key, task, conditions, gold in QUERIES:
                        start = time.perf_counter_ns()
                        result = search(vault, task, "synthetic", conditions=conditions,
                                        channel=channel, threshold=threshold, budget=budget,
                                        **settings)
                        elapsed = (time.perf_counter_ns() - start) / 1e6
                        ids = [c["id"] for c in result["cards"]]
                        units = count(result["context"])
                        if units != result["tokens"] or units > budget:
                            raise ValueError("invalid accounting")
                        observations.append(dict(
                            id=key, kind="share" if gold else "isolate", returned=ids,
                            hit=bool(set(ids) & set(gold)) if gold else not ids,
                            extra=len(set(ids) - set(gold)), tokens=units, ms=elapsed,
                            scores=result["scores"], hops=result["hops"], skipped=result["skipped"]))
                    rows.append(dict(arm=name, settings=settings, channel=channel,
                                     threshold=threshold, budget=budget,
                                     extras=sum(o["extra"] for o in observations),
                                     **summarize(observations)))
    return dict(approved=False, split="engineering", python=platform.python_version(),
                commit=commit, dirty=dirty, tokenizer=TOKENIZER, code_sha256=code_digest(),
                fixture_sha256=digest([hashes, QUERIES]), command=sys.orig_argv if __name__ == "__main__" else None,
                rows=rows)


def table(report):
    lines = ["# Synthetic graph interventions", "",
             "Unapproved engineering cases. Times include vault reads. No model used.", "",
             "|Arm|Channel|Threshold|Cap|Share|Isolate|Extras|P95 ms|",
             "|---|---|---:|---:|---:|---:|---:|---:|"]
    for row in report["rows"]:
        share, isolate = row["share_recall"], row["boundary_preservation"]
        lines.append(f"|{row['arm']}|{row['channel']}|{row['threshold']}|{row['budget']}|"
                     f"{share['hits']}/{share['n']}|{isolate['hits']}/{isolate['n']}|"
                     f"{row['extras']}|{row['p95_ms']:.4f}|")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--budget", type=int, default=400)
    args = parser.parse_args()
    report = run_matrix(args.budget)
    args.output.mkdir(parents=True, exist_ok=False)
    atomic(args.output / "ablation.json", canonical(report))
    atomic(args.output / "ablation.md", table(report).encode())
    print(table(report))
