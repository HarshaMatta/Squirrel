"""Compare completed M0 runs to the recorded baseline and verify fixture integrity."""
import argparse
import json
from pathlib import Path

from tools.m0 import PINS, digest


def verify_pack(folder, spec):
    for name, checksum in spec["hashes"].items():
        if digest(folder / name) != checksum:
            raise ValueError(f"Fixture changed: {name}")
    cases = json.loads((folder / "inputs.json").read_text())
    rubric = json.loads((folder / "rubric.json").read_text())
    ids = {case["id"] for case in cases}
    if len(ids) != len(cases) or ids != set(rubric):
        raise ValueError("Duplicate or unmatched case")
    if any(set(case) != {"id", "events", "query"} for case in cases):
        raise ValueError("Unexpected input fields")
    if {r["outcome"] for r in rubric.values()} != {
        "recall", "abstain", "conflict", "clarify", "delete", "revoke"
    }:
        raise ValueError("Incomplete review set")
    return ids


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--held-out", type=Path)
    args = parser.parse_args()
    data = json.loads(args.manifest.read_text())
    expected = json.loads((PINS.parent / "baseline.json").read_text())
    for field in ("pins", "seeds", "results"):
        if data[field] != expected[field]:
            raise ValueError(f"Baseline mismatch in {field}")
    print("Pinned controls match the M0 baseline.")
    spec = json.loads((PINS.parent / "freeze.json").read_text())
    dev = verify_pack(PINS.parent / "draft", spec["development"])
    if args.held_out:
        other = verify_pack(args.held_out, spec["held_out"])
        if other & dev:
            raise ValueError("Shared case IDs")
    print("Fixture integrity verified for", "both splits" if args.held_out else "development only")


if __name__ == "__main__":
    main()
