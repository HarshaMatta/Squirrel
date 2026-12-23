"""Development comparison, independent of the smoke scoreboard."""
import argparse
import json
import resource
import hashlib
import tempfile
from collections import Counter, defaultdict
from pathlib import Path
from time import perf_counter

from memengine.baselines import count
from memengine.compression import propose
from memengine.notes import encode
from memengine.proposals import compress, extract, publish_batch
from memengine.retrieval import search
from memengine.suggestions import narrower
from memengine.vault import Vault

from .paired import paired
from .intelligence_cases import FREEZE, load, score
from .intelligence_review import REV, issue, review


def write(history, arm):
    if arm == "current":
        try:
            return [propose(dict(log_id="dev", domain="synthetic", turns=history),
                            "current", "team", "writer")], []
        except ValueError as exc:
            if str(exc) != "no supported proposal after the last reported failure":
                raise
            return [], [("current", "refused")]
    claims, log = extract(history, simple=arm == "simple")
    notes, decisions = compress(claims)
    return notes, decisions + log


def prepare(root, history, arm):
    vault = Vault(root)
    notes, log = write(history, arm)
    suggestions = []
    if arm == "suggested":
        suggestions = [narrower(n, notes[:i]) for i, n in enumerate(notes)]
        log = log + suggestions
    plan, approved = review(history, notes, arm == "reviewed", suggestions)
    publish_batch(vault, plan, apply=True)
    return vault, issue(vault, approved), log


def pull(vault, issued, task, cap):
    reply = search(vault, task["query"], REV, conditions=task["conditions"], budget=cap)
    records = []
    for card in reply["cards"]:
        note = vault.read(card["id"])
        if issued.get(note.id) != note.digest() or vault.statuses(REV)[note.id] != "VERIFIED":
            raise ValueError("unissued delivery")
        if card["body"] != note.body or card["conditions"] != list(note.conditions) or card["summary"] != note.summary:
            raise ValueError("card mismatch")
        records.append(dict(card=card, sources=[int(s.split("#")[-1]) for s in note.sources],
                            scope=list(note.conditions), issued=True, digest=note.digest()))
    reason = "delivered" if records else ("budget or bundle" if reply["skipped"]
                                         else "no eligible lexical match")
    return reply["context"], records, reason


def case(history, task, key, arm, cap):
    if arm == "none":
        return "", [], "control", {}
    if arm in ("history", "full"):
        payload = ""
        for turn in reversed(history):
            candidate = encode(turn) + "\n" + payload
            if arm != "full" and count(candidate) > cap:
                break
            payload = candidate
        return payload, [], "history", dict(truncated=len(history)-payload.count("\n"))
    if arm == "oracle":
        if not key["sources"]:
            return "", [], "oracle silence", {}
        card = dict(body=history[key["sources"][0]-1]["text"], scope=key["scope"],
                    sources=key["sources"], id="oracle")
        payload = encode(card)
        if count(payload) > cap:
            return "", [], "oracle budget", {}
        return payload, [dict(card, card=card, issued=True)], "oracle", {}
    with tempfile.TemporaryDirectory() as root:
        vault, issued, log = prepare(Path(root), history, arm)
        cold = perf_counter()
        result = pull(vault, issued, task, cap)
        warm = perf_counter()
        if pull(vault, issued, task, cap) != result:
            raise ValueError("unstable")
        end = perf_counter()
        size = sum(p.stat().st_size for p in Path(root).rglob("*") if p.is_file())
        return *result, dict(cold_ms=1000*(warm-cold), warm_ms=1000*(end-warm),
                             stored_bytes=size, unapproved=len(vault.notes())-len(issued),
                             decisions=log)


def run_one(history, task, key, arm, cap):
    start = perf_counter()
    try:
        context, records, reason, extra = case(history, task, key, arm, cap)
        limit = count(context) if arm == "full" else cap
        status = "refused" if ("current", "refused") in extra.get("decisions", []) else "ok"
        metrics = score(task, key, context, records, limit, status)
        return dict(context=context, records=records, reason=reason, units=count(context),
                    ms=1000*(perf_counter()-start), status=status, **extra, **metrics)
    except Exception as exc:
        return dict(status="failed", reason=repr(exc), executed=False, passed=False)


def benchmark(out):
    histories, tasks, keys = map(load, ("history", "tasks", "keys"))
    pairs = defaultdict(list)
    totals = defaultdict(Counter)
    families = defaultdict(lambda: defaultdict(Counter))
    for cap in FREEZE["caps"]:
        for trial in range(FREEZE["trials"]):
            for i, (task, key) in enumerate(zip(tasks, keys, strict=True)):
                family = task["history"]
                for arm in [*FREEZE["arms"], "suggested"]:
                    if arm == "full" and cap != 400:
                        continue
                    row = run_one(histories[family], task, key, arm, cap)
                    row.update(task=i, trial=trial, family=family, cap=cap, arm=arm)
                    out.write(encode(row)+"\n")
                    if arm == "none":
                        base = row["passed"]
                        baseline_valid = row["executed"]
                    match = ("both_pass" if base else "rescued") if row["passed"] else (
                        "regression" if base else "both_fail")
                    label = f"{arm}-{cap}"
                    available = baseline_valid and row["executed"]
                    pairs[label].append(dict(id=f"t{i}-r{trial}", competency=f"domain{family}",
                                             no_memory=base if available else None,
                                             memory=row["passed"] if available else None,
                                             unavailable=None if available else row["status"]))
                    if not available:
                        match = "unavailable"
                    for c in (totals[label], families[label][family]):
                        c[match] += 1
                        c[row["status"]] += 1
                        c["total"] += 1
                        for field in ("executed", "passed", "harmful", "units", "ms", "cold_ms",
                                      "warm_ms", "stored_bytes", "unapproved"):
                            c[field] += row.get(field, 0)
                        for field in (("complete", "qualifier", "evidence") if key["sources"] else ("boundary",)):
                            c[field] += row.get(field, 0)
    hashes = {str(path): hashlib.sha256(path.read_bytes()).hexdigest()
              for folder in ("eval", "memengine") for path in sorted(Path(folder).glob("*.py"))}
    for arm, rows in pairs.items():
        summary = paired(dict(benchmark="synthetic-dev", revision=FREEZE["digests"]["tasks"],
                              evaluator="fixed-client-v1", license="internal development",
                              arm=arm, tasks=rows))
        if len(summary["competencies"]) != len(histories):
            raise ValueError("family omitted")
    return dict(sources=hashes, schema="intelligence-dev-1.1", exploratory=["suggested"], freeze=FREEZE, totals=totals, families=families,
                peak_rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--suite", choices=["dev"], required=True)
    parser.add_argument("--offline", action="store_true", required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    root = args.out or Path(tempfile.mkdtemp(prefix="squirel-v1-"))
    if args.out:
        root.mkdir(parents=True)
    print(root)
    with (root/"traces.jsonl").open("x") as out:
        report = benchmark(out)
    with (root/"score.json").open("x") as out:
        json.dump(report, out, indent=2)
    for name, c in report["totals"].items():
        print(name, c["passed"], c["complete"], c["boundary"], c["failed"])
    if any(c["failed"] for c in report["totals"].values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
