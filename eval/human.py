"""Validate owner handoffs against exact fixture bytes without printing private prose."""
import argparse
import hashlib
import json
from pathlib import Path

from memengine.baselines import TOKENIZER
from .controls import ingest_handoffs
from .runner import decode


def inspect(fixture: bytes, handoffs: bytes, budget: int):
    fixture_hash = hashlib.sha256(fixture).hexdigest()
    rows = ingest_handoffs(decode(handoffs), decode(fixture), fixture_hash, budget)
    return dict(fixture_sha256=fixture_hash, handoffs_sha256=hashlib.sha256(handoffs).hexdigest(),
                budget=budget, tokenizer=TOKENIZER, cases=len(rows), approved=False,
                abstained=sum(not r["tokens"] for r in rows.values()),
                over_budget=[key for key, row in rows.items() if not row["fits"]],
                status="unscored_pending_fact_review")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("fixture", type=Path)
    cli.add_argument("handoffs", type=Path)
    cli.add_argument("--budget", type=int, default=400)
    args = cli.parse_args()
    result = inspect(args.fixture.read_bytes(), args.handoffs.read_bytes(), args.budget)
    print(json.dumps(result, indent=2))
    if result["over_budget"]:
        raise SystemExit(1)
