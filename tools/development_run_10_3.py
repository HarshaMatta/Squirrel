"""Resumable A5/A12 comparison on the pinned DEVELOPMENT generator only."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

from tools import ablate_dev, eval_checkpoint
from tools.eval_10_2 import verify_runtime


def verify_checkout(expected):
    root = Path(__file__).resolve().parents[1]
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
    dirty = subprocess.check_output(["git", "status", "--porcelain"], cwd=root)
    if expected != commit or dirty:
        raise SystemExit("Requires a clean checkout and its complete commit SHA")
    return commit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frozen-commit", required=True)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--cases", type=int, default=576)
    parser.add_argument("--retrieval-only", action="store_true")
    args = parser.parse_args()
    if args.out.exists() or not args.out.parent.is_dir():
        parser.error("Use a new report in an existing directory")

    commit = verify_checkout(args.frozen_commit)
    enabled = not args.retrieval_only
    models = verify_runtime(enabled)
    bench = ablate_dev._load_bench()
    cases = ablate_dev.pilot(bench, args.cases)
    if len({case["id"] for case in cases}) != args.cases or any(c["split"] != "dev" for c in cases):
        raise ValueError("invalid development case manifest")
    protocol = dict(contract="full-development-10.3-v1", commit=commit, models=models,
                    model=ablate_dev.DEFAULT_MODEL, model_enabled=enabled, hybrid=True,
                    python=sys.version.split()[0], budget=650,
                    reference_sha256=ablate_dev.BENCH_PIN,
                    cases_sha256=hashlib.sha256(bench["js"](cases).encode()).hexdigest())
    arms = {}
    for config in ("A5", "A12"):
        print(f"Starting {config}", flush=True)
        checkpoint = args.out.with_suffix(f".{config}.sqlite")
        arms[config] = eval_checkpoint.measure(
            checkpoint, dict(protocol, config=config), cases, bench,
            progress=lambda n, total: print(f"{n}/{total}", flush=True),
        )
    verify_checkout(commit)
    if verify_runtime(enabled) != models:
        raise ValueError("local model identity changed")
    with args.out.open("x") as stream:
        json.dump(dict(protocol=protocol, arms=arms), stream, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
