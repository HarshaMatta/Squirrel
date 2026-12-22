"""Non-destructive opaque-ID sanitizer for Tier 1 fixtures.

Replaces label-correlated event IDs (such as 'd01s_e1' / 'd01i_e1') with
content-independent SHA-256 opaque IDs so cheating backends cannot inspect
ID substrings to infer 'share' vs 'isolate'.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from benchmarks.tools.validate_fixtures import validate_tier1


def sanitize_tier1(cases: list[dict], *, salt: str = "squirel-opaque-v2") -> list[dict]:
    out = []
    for c_idx, c in enumerate(cases):
        id_map = {}
        new_events = []
        for e_idx, e in enumerate(c["events"]):
            # Deliberately excludes case kind, acceptable, or 's'/'i' suffixes!
            opaque = "ev_" + hashlib.sha256(f"{salt}:{c_idx}:{e_idx}:{e['text']}".encode("utf-8")).hexdigest()[:12]
            id_map[e["id"]] = opaque
            new_events.append({**e, "id": opaque})
        new_case = {
            **c,
            "events": new_events,
            "acceptable": [id_map[g] for g in c["acceptable"]],
        }
        out.append(new_case)
    return out


def main() -> int:
    pairs = [
        ("benchmarks/drafts/tier1_dev_v1.json", "benchmarks/drafts/tier1_dev_v2_opaque.json"),
        ("benchmarks/drafts/tier1_expanded_v1.json", "benchmarks/drafts/tier1_expanded_v2_opaque.json"),
        ("benchmarks/drafts/tier1_hard_traps_v1.json", "benchmarks/drafts/tier1_hard_traps_v2_opaque.json"),
    ]
    for src, dst in pairs:
        data = json.loads(Path(src).read_text(encoding="utf-8"))
        san = sanitize_tier1(data)
        errs = validate_tier1(san, require_global_unique_event_ids=True)
        if errs:
            raise ValueError(f"{dst}: {errs}")
        Path(dst).write_text(json.dumps(san, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {dst} ({len(san)} cases, opaque IDs verified)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
