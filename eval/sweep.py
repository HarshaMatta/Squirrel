"""Offline engineering comparisons. A separate directory per immutable manifest."""
import argparse
import hashlib
import json
import os
import platform
import random
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile

from memengine.baselines import REGISTRY, SERIALIZER, TOKENIZER
from .controls import measure, verify_measurement
from .runner import FIXTURES, code_digest, decode, revision, strings, validate

DEFERRED = {"human_handoff": "awaiting owner prose and fact review",
            "hybrid_rerank": "models deferred"}


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def atomic(path, content):
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        stream.write(content)
    os.replace(stream.name, path)


def check_config(config):
    if not isinstance(config, dict) or set(config) - {"noise_layout"} != {
        "version", "split", "arms", "budgets", "distractor_tokens", "seed"
    } or config.get("noise_layout", "tail") not in ("tail", "mixed"):

        raise ValueError("invalid experiment config")
    if (type(config["version"]) is not int or config["version"] != 1
            or config["split"] != "engineering" or type(config["seed"]) is not int):
        raise ValueError("expected engineering v1")
    arms = config["arms"]
    if (not strings(arms) or len(arms) != len(set(arms))
            or set(arms) - REGISTRY.keys() - DEFERRED.keys() - {"oracle"}
            or not set(arms) - DEFERRED.keys()):
        raise ValueError("unknown, duplicate or unavailable arms")
    for key in ("budgets", "distractor_tokens"):
        values = config[key]
        if (not isinstance(values, list) or not values
                or any(type(v) is not int or v < 0 for v in values)
                or len(set(values)) != len(values)):
            raise ValueError(key)


def engineering_cases(original, noise, seed, layout="tail"):
    """Inject exactly noise body units. Never change source data or read gold labels."""
    cases = []
    for case in original:
        events = list(case["events"])
        if noise:
            if layout == "tail":
                events.append(dict(id="engineering-noise", author="synthetic", spheres=["noise"],
                                   text=" ".join(["quartz"] * noise)))
            else:
                rng = random.Random(seed)
                for pos in range(0, noise, 20):
                    size = min(noise - pos, 20)
                    words = ["quartz"] * size
                    if pos % 60 == 0:
                        words[0] = "CSV"
                    events.insert(rng.randrange(len(events) + 1), dict(
                        id=f"noise-{pos}", author="synthetic", spheres=["noise"], text=" ".join(words)))
        cases.append(dict(case, events=events))
    random.Random(seed).shuffle(cases)
    validate(cases)
    return cases


def regressions(previous, current):
    """Paired retrieval losses, distinct from end-to-end silent regressions."""
    keys = ("fixture_sha256", "config_sha256", "tokenizer", "serializer", "event_ids")
    if any(previous["manifest"][k] != current["manifest"][k] for k in keys):
        raise ValueError("incomparable runs")

    def index(report):
        rows = {}
        for r in report["rows"]:
            for obs in r["observations"]:
                key = (r["arm"], r["budget"], r["noise"], obs["id"])
                if key in rows:
                    raise ValueError("duplicate observation in paired comparison")
                rows[key] = obs
        return rows

    old, new = index(previous), index(current)
    if old.keys() != new.keys():
        raise ValueError("unpaired cases")
    return [dict(key=key, lost_hit=old[key]["hit"] and not obs["hit"],
                 extra_delta=obs["extra"] - old[key]["extra"])
            for key, obs in new.items()
            if (old[key]["hit"] and not obs["hit"]) or obs["extra"] > old[key]["extra"]]


def markdown(report):
    lines = ["# Engineering smoke comparison", "", "Synthetic and unapproved. Units use "
             + TOKENIZER + ". Noise counts body units only.", ""]
    for arm, reason in report["deferred"].items():
        lines.append(f"- {arm} unavailable ({reason})")
    lines += ["", "|Arm|Cap|Noise|Share|Isolate|Extras|Share precision|Units|Units/hit|Pull P95 ms|",
              "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for row in report["rows"]:
        share, isolate = row["share_recall"], row["boundary_preservation"]
        precision = "—" if row["share_precision"] is None else f"{row['share_precision']:.3f}"
        lines.append(f"|{row['arm']}|{row['budget']}|{row['noise']}|"
                     f"{share['hits']}/{share['n']}|{isolate['hits']}/{isolate['n']}|"
                     f"{row['total_extra']}|{precision}|{row['total_tokens']}|"
                     f"{row['tokens_per_hit'] if row['tokens_per_hit'] is not None else '—'}|"
                     f"{row['p95_ms']:.6f}|")
    if "regressions" in report:
        lines += ["", f"Paired losses or increased extras: {len(report['regressions'])}"]
    return "\n".join(lines) + "\n"


def sweep(config, output, *, previous=None, command=None, fixture=FIXTURES):
    check_config(config)
    raw = fixture.read_bytes()
    original = decode(raw)
    validate(original)
    commit, dirty = revision()
    manifest = dict(version=2, approved=False, config=config, config_sha256=digest(config),
                    fixture_canonical_sha256=digest(original), event_ids="position-v1",
                    code_sha256=code_digest(), fixture_sha256=hashlib.sha256(raw).hexdigest(),
                    tokenizer=TOKENIZER, serializer=SERIALIZER, python=platform.python_version(), command=command,
                    commit=commit, dirty=dirty, channel="pull", models=[])
    if previous is not None:
        manifest["previous_sha256"] = digest(previous)
    output.mkdir(parents=True, exist_ok=True)
    path = output / "manifest.json"
    if path.exists() and path.read_bytes() != canonical(manifest):
        raise ValueError("manifest mismatch, choose a new output directory")
    atomic(path, canonical(manifest))
    deferred = {a: DEFERRED[a] for a in config["arms"] if a in DEFERRED}
    rows = []
    for noise in config["distractor_tokens"]:
        cases = engineering_cases(original, noise, config["seed"], config.get("noise_layout", "tail"))
        for budget in config["budgets"]:
            for arm in config["arms"]:
                if arm in deferred:
                    continue
                key = dict(arm=arm, budget=budget, noise=noise)
                part = output / f"{arm}-{budget}-{noise}.json"
                if part.exists():
                    saved = decode(part.read_bytes())
                    row = saved["row"]
                    if (saved["checksum"] != digest([manifest, key, row])
                            or any(row[k] != v for k, v in key.items())):
                        raise ValueError(f"invalid checkpoint {part}")
                else:
                    row = dict(**key, **measure(cases, arm, budget))
                checked = dict(**key, **verify_measurement(row, cases, arm, budget))
                if canonical(row) != canonical(checked):
                    raise ValueError(f"inconsistent measurement {key}")
                if not part.exists():
                    atomic(part, canonical(dict(row=row, checksum=digest([manifest, key, row]))))
                rows.append(row)
    report = dict(manifest=manifest, deferred=deferred, rows=rows)
    if previous is not None:
        report["regressions"] = regressions(previous, report)
    atomic(output / "report.md", markdown(report).encode())
    atomic(output / "report.json", canonical(report))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--fixture", type=Path, default=FIXTURES)
    args = parser.parse_args()
    before = decode(args.previous.read_bytes()) if args.previous else None
    result = sweep(decode(args.config.read_bytes()), args.output, previous=before,
                   command=sys.orig_argv, fixture=args.fixture)
    print(markdown(result))
