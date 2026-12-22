"""Shuffled-order sensitivity harness exposing positional and reset() bugs."""
from __future__ import annotations

import argparse
import copy
import json
import random
from pathlib import Path

from benchmarks.tools.red_team import BM25Latest, FirstOnly, RecencyOnly
from eval.runner import evaluate


def check_order_sensitivity(cases: list[dict], backend_factory, *, seeds: int = 10) -> dict:
    recalls = []
    boundaries = []
    for seed in range(seeds):
        rng = random.Random(1000 + seed)
        shuffled = copy.deepcopy(cases)
        rng.shuffle(shuffled)
        for c in shuffled:
            rng.shuffle(c["events"])
        res = evaluate(shuffled, backend_factory())
        recalls.append(res["share_recall"]["rate"])
        boundaries.append(res["boundary_preservation"]["rate"])
    return {
        "seeds": seeds,
        "recall_min": round(min(recalls), 3),
        "recall_mean": round(sum(recalls) / len(recalls), 3),
        "recall_max": round(max(recalls), 3),
        "recall_spread": round(max(recalls) - min(recalls), 3),
        "boundary_min": round(min(boundaries), 3),
        "boundary_mean": round(sum(boundaries) / len(boundaries), 3),
        "boundary_max": round(max(boundaries), 3),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path)
    parser.add_argument("--seeds", type=int, default=10)
    args = parser.parse_args()
    cases = json.loads(args.fixture.read_text(encoding="utf-8"))
    out = {
        "FirstOnly": check_order_sensitivity(cases, FirstOnly, seeds=args.seeds),
        "RecencyOnly": check_order_sensitivity(cases, RecencyOnly, seeds=args.seeds),
        "BM25Latest(t=2.0)": check_order_sensitivity(cases, lambda: BM25Latest(threshold=2.0), seeds=args.seeds),
    }
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
