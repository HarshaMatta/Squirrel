"""Strict validator for Squirel Tier 1 and Tier 2 draft fixtures."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

TIER1_CASE_KEYS = {"id", "events", "requester", "spheres", "task", "kind", "acceptable"}
TIER1_EVENT_KEYS = {"id", "author", "spheres", "text"}
FORBIDDEN_LEAK_KEYS = {
    "gold",
    "label",
    "labels",
    "acceptable",
    "kind",
    "answer",
    "rationale",
    "expected",
    "is_relevant",
    "annotation",
}
TIER2_INPUT_KEYS = {"log_id", "domain", "turns"}
TIER2_TURN_KEYS = {"turn", "speaker", "role", "text"}
TIER2_ANN_KEYS = {
    "log_id",
    "status",
    "pivot_turn",
    "verified_outcome",
    "evidence",
    "critical_facts",
    "applicability_conditions",
    "dead_ends",
    "discardable_turns",
}


def _nonempty_clean_str(val: object) -> bool:
    return isinstance(val, str) and bool(val.strip()) and val == val.strip()


def _nonempty_text(val: object) -> bool:
    return isinstance(val, str) and bool(val.strip())


def _clean_str_list(val: object, *, min_items: int = 0, unique: bool = False) -> bool:
    if not isinstance(val, list) or len(val) < min_items:
        return False
    if not all(_nonempty_clean_str(x) for x in val):
        return False
    if unique and len(set(val)) != len(val):
        return False
    return True


def canonical_sha256(obj: object) -> str:
    payload = json.dumps(obj, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def validate_tier1(cases: object, *, require_global_unique_event_ids: bool = True) -> list[str]:
    """Return list of validation errors (empty means valid)."""
    errors: list[str] = []
    if not isinstance(cases, list) or len(cases) < 2:
        return ["Tier 1 fixture must be a list with at least 2 cases."]

    seen_cases: set[str] = set()
    global_event_ids: set[str] = set()
    kinds_seen: set[str] = set()

    for idx, case in enumerate(cases):
        prefix = f"case[{idx}]"
        if not isinstance(case, dict):
            errors.append(f"{prefix}: expected object")
            continue
        if set(case) != TIER1_CASE_KEYS:
            extra = sorted(set(case) - TIER1_CASE_KEYS)
            missing = sorted(TIER1_CASE_KEYS - set(case))
            errors.append(f"{prefix}: key mismatch (missing={missing}, extra={extra})")
            continue
        cid = case["id"]
        if not _nonempty_clean_str(cid):
            errors.append(f"{prefix}: invalid or padded case id {cid!r}")
        elif cid in seen_cases:
            errors.append(f"{prefix}: duplicate case id {cid!r}")
        else:
            seen_cases.add(cid)
            prefix = f"case[{cid}]"

        if not _nonempty_clean_str(case["requester"]):
            errors.append(f"{prefix}: invalid requester {case['requester']!r}")
        if not _nonempty_text(case["task"]):
            errors.append(f"{prefix}: empty task")
        if not _clean_str_list(case["spheres"], min_items=1, unique=True):
            errors.append(f"{prefix}: spheres must be nonempty unique trimmed strings")

        events = case["events"]
        if not isinstance(events, list) or not events:
            errors.append(f"{prefix}: events must be a nonempty list")
            continue

        local_ids: set[str] = set()
        for eidx, ev in enumerate(events):
            eprefix = f"{prefix}.events[{eidx}]"
            if not isinstance(ev, dict):
                errors.append(f"{eprefix}: expected object")
                continue
            leak_keys = sorted(set(ev) & FORBIDDEN_LEAK_KEYS)
            if leak_keys:
                errors.append(f"{eprefix}: forbidden leak keys {leak_keys}")
            if set(ev) != TIER1_EVENT_KEYS:
                errors.append(f"{eprefix}: bad event keys {sorted(ev)}")
                continue
            eid = ev["id"]
            if not _nonempty_clean_str(eid):
                errors.append(f"{eprefix}: invalid or padded event id {eid!r}")
            elif eid in local_ids:
                errors.append(f"{eprefix}: duplicate event id {eid!r} inside case")
            else:
                local_ids.add(eid)
                if require_global_unique_event_ids:
                    if eid in global_event_ids:
                        errors.append(
                            f"{eprefix}: event id {eid!r} reused across cases (masks reset bugs)"
                        )
                    global_event_ids.add(eid)
            if not _nonempty_clean_str(ev["author"]):
                errors.append(f"{eprefix}: invalid author")
            if not _nonempty_text(ev["text"]):
                errors.append(f"{eprefix}: empty text")
            if not _clean_str_list(ev["spheres"], min_items=1, unique=True):
                errors.append(f"{eprefix}: spheres must be nonempty unique trimmed strings")

        kind = case["kind"]
        gold = case["acceptable"]
        if kind not in {"share", "isolate"}:
            errors.append(f"{prefix}: invalid kind {kind!r}")
        else:
            kinds_seen.add(kind)
        if not _clean_str_list(gold, min_items=0, unique=True):
            errors.append(f"{prefix}: acceptable must be list of unique trimmed strings")
        elif not set(gold) <= local_ids:
            errors.append(f"{prefix}: unreachable gold ids {sorted(set(gold) - local_ids)}")
        if kind == "share" and not gold:
            errors.append(f"{prefix}: share case must have >= 1 acceptable id")
        if kind == "isolate" and gold:
            errors.append(f"{prefix}: isolate case must have 0 acceptable ids")

    if kinds_seen != {"share", "isolate"}:
        errors.append(f"fixture must contain both share and isolate kinds; got {sorted(kinds_seen)}")
    return errors


def validate_tier2_dir(base_dir: Path, *, min_turns: int = 30, max_turns: int = 50) -> list[str]:
    """Validate strictly separated inputs/ and annotations/ Tier 2 logs."""
    errors: list[str] = []
    inputs_dir = base_dir / "inputs"
    ann_dir = base_dir / "annotations"
    if not inputs_dir.is_dir() or not ann_dir.is_dir():
        return [f"{base_dir}: expected inputs/ and annotations/ subdirectories"]

    input_files = {p.stem: p for p in sorted(inputs_dir.glob("*.json"))}
    ann_files = {p.stem: p for p in sorted(ann_dir.glob("*.json"))}
    if set(input_files) != set(ann_files):
        errors.append(
            f"mismatched input/annotation ids: "
            f"only_inputs={sorted(set(input_files)-set(ann_files))}, "
            f"only_anns={sorted(set(ann_files)-set(input_files))}"
        )

    for log_id in sorted(set(input_files) & set(ann_files)):
        inp = json.loads(input_files[log_id].read_text(encoding="utf-8"))
        ann = json.loads(ann_files[log_id].read_text(encoding="utf-8"))
        prefix = f"tier2[{log_id}]"

        if set(inp) != TIER2_INPUT_KEYS:
            errors.append(f"{prefix}: bad input keys {sorted(inp)}")
            continue
        if inp["log_id"] != log_id or ann.get("log_id") != log_id:
            errors.append(f"{prefix}: log_id mismatch between filename/input/annotation")

        turns = inp["turns"]
        if not isinstance(turns, list) or not (min_turns <= len(turns) <= max_turns):
            errors.append(f"{prefix}: turn count {len(turns)} outside [{min_turns}, {max_turns}]")
            continue

        valid_turns: set[int] = set()
        for expected_idx, t in enumerate(turns, start=1):
            if not isinstance(t, dict) or set(t) != TIER2_TURN_KEYS:
                errors.append(f"{prefix}.turn[{expected_idx}]: bad keys {sorted(t)}")
                continue
            leak = sorted(set(t) & FORBIDDEN_LEAK_KEYS)
            if leak:
                errors.append(f"{prefix}.turn[{expected_idx}]: forbidden leak keys {leak}")
            if t["turn"] != expected_idx:
                errors.append(f"{prefix}.turn[{expected_idx}]: non-sequential turn={t['turn']}")
            if not (_nonempty_clean_str(t["speaker"]) and _nonempty_clean_str(t["role"]) and _nonempty_text(t["text"])):
                errors.append(f"{prefix}.turn[{expected_idx}]: empty speaker/role/text")
            valid_turns.add(t["turn"])

        if set(ann) != TIER2_ANN_KEYS:
            errors.append(f"{prefix}: bad annotation keys {sorted(ann)}")
            continue

        if ann["pivot_turn"] not in valid_turns:
            errors.append(f"{prefix}: pivot_turn {ann['pivot_turn']} not in turns")
        ev = ann["evidence"]
        if not isinstance(ev, dict) or ev.get("turn") not in valid_turns or ev.get("exit_code") != 0:
            errors.append(f"{prefix}: invalid evidence block {ev!r}")

        referenced_important: set[int] = {ann["pivot_turn"], ev.get("turn")}
        for field in ("critical_facts", "applicability_conditions", "dead_ends"):
            items = ann[field]
            if not isinstance(items, list) or not items:
                errors.append(f"{prefix}: {field} must be nonempty list")
                continue
            for item in items:
                st = item.get("source_turns", [])
                if not st or not all(isinstance(x, int) and x in valid_turns for x in st):
                    errors.append(f"{prefix}.{field}[{item.get('id')}]: bad source_turns {st}")
                referenced_important.update(st)

        disc = ann["discardable_turns"]
        if not isinstance(disc, list) or not all(isinstance(x, int) and x in valid_turns for x in disc):
            errors.append(f"{prefix}: bad discardable_turns {disc}")
        else:
            overlap = sorted(set(disc) & referenced_important)
            if overlap:
                errors.append(f"{prefix}: discardable_turns overlaps critical/pivot/dead-end turns {overlap}")

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tier1", type=Path, help="Path to Tier 1 fixture JSON")
    parser.add_argument("--tier2", type=Path, help="Path to Tier 2 directory (inputs/ + annotations/)")
    parser.add_argument("--allow-colliding-event-ids", action="store_true")
    args = parser.parse_args()

    all_errors: list[str] = []
    if args.tier1:
        cases = json.loads(args.tier1.read_text(encoding="utf-8"))
        errs = validate_tier1(cases, require_global_unique_event_ids=not args.allow_colliding_event_ids)
        print(f"tier1 {args.tier1}: {'OK' if not errs else f'{len(errs)} ERROR(S)'} "
              f"(cases={len(cases)}, sha256={canonical_sha256(cases)[:12]})")
        all_errors.extend(errs)
    if args.tier2:
        errs = validate_tier2_dir(args.tier2)
        count = len(list((args.tier2 / "inputs").glob("*.json"))) if (args.tier2 / "inputs").is_dir() else 0
        print(f"tier2 {args.tier2}: {'OK' if not errs else f'{len(errs)} ERROR(S)'} (logs={count})")
        all_errors.extend(errs)

    for e in all_errors:
        print(f"  ERROR: {e}", file=sys.stderr)
    return 1 if all_errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
