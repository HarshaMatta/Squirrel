"""Dataset quality, duplicate, coverage, difficulty, and leakage auditor."""
from __future__ import annotations

import argparse
import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "before", "by", "can", "do", "does",
    "for", "from", "how", "in", "into", "is", "it", "of", "on", "or", "our", "should",
    "so", "that", "the", "this", "to", "use", "we", "what", "when", "which", "why",
    "with", "without", "after", "only", "not", "no",
}

SAFE_KEY_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
TIER6_BASE_KEYS = {"id", "type", "notes", "query", "rationale"}
TIER6_REQUIRE_KEYS = {"require_all", "require_any", "require_ordered", "require_empty"}
TIER6_OPTIONAL_KEYS = {"forbid", "forbid_treating_as_positive"}

_HEX_RUN_RE = re.compile(r"[0-9a-f]{6,}", re.IGNORECASE)
_DIGIT_RUN_RE = re.compile(r"\d+")
_KIND_SE_RE = re.compile(r"s_e\d+")
_KIND_IE_RE = re.compile(r"i_e\d+")
_KIND_WORD_RE = re.compile(r"(?:^|[_-])(share|isolate|iso)(?:$|[_0-9-])")
_ROLE_GOLD_RE = re.compile(r"(?:^|[_-])(gold|accept|acceptable|pos|positive)(?:$|[_0-9-])")
_ROLE_TRAP_RE = re.compile(r"(?:^|[_-])(trap|dist|distractor|neg|negative)(?:$|[_0-9-])")


def tokenize(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9_+-]+", text.lower()) if t not in STOPWORDS and len(t) > 1}


def jaccard(a: set[str], b: set[str]) -> float:
    if not a and not b:
        return 0.0
    return len(a & b) / len(a | b)


def audit_tier1(cases: list[dict], *, dup_threshold: float = 0.72) -> dict:
    kinds = Counter(c["kind"] for c in cases)
    sphere_transitions = Counter()
    first_words = Counter()
    leakage_hits: list[str] = []
    near_duplicates: list[dict] = []
    difficulty_counts = Counter()
    overlaps_share: list[float] = []
    overlaps_isolate: list[float] = []

    task_tokens = [(c["id"], c["kind"], tokenize(c["task"])) for c in cases]
    for i in range(len(task_tokens)):
        id_i, kind_i, tok_i = task_tokens[i]
        for j in range(i + 1, len(task_tokens)):
            id_j, kind_j, tok_j = task_tokens[j]
            sim = jaccard(tok_i, tok_j)
            if sim >= dup_threshold:
                near_duplicates.append({
                    "a": id_i, "b": id_j, "kinds": [kind_i, kind_j], "jaccard": round(sim, 3)
                })

    for c in cases:
        req_spheres = set(c["spheres"])
        ev_map = {e["id"]: e for e in c["events"]}
        first_word = c["task"].strip().split()[0].lower().rstrip("?:,.")
        first_words[(c["kind"], first_word)] += 1

        # Leakage: case ID or explicit label marker embedded in event text
        for e in c["events"]:
            low = e["text"].lower()
            if c["id"].lower() in low:
                leakage_hits.append(f"{c['id']}:{e['id']}:case_id_in_text")
            if re.search(r"\b(gold_label|must_share|must_isolate|acceptable_id)\b", low):
                leakage_hits.append(f"{c['id']}:{e['id']}:label_token_in_text")

        t_tok = tokenize(c["task"])
        if c["kind"] == "share":
            gold_ev = ev_map[c["acceptable"][0]]
            same = bool(set(gold_ev["spheres"]) & req_spheres)
            sphere_transitions["share:same-sphere" if same else "share:cross-sphere"] += 1
            ov = jaccard(t_tok, tokenize(gold_ev["text"]))
            overlaps_share.append(ov)
            if ov < 0.12:
                difficulty_counts["hard-low-overlap"] += 1
            elif same:
                difficulty_counts["sphere-balanced-same-share"] += 1
            else:
                difficulty_counts["standard-share"] += 1
        else:
            # For isolate, compare max overlap with any event (trap strength)
            any_same = any(bool(set(e["spheres"]) & req_spheres) for e in c["events"])
            sphere_transitions["isolate:same-sphere" if any_same else "isolate:cross-sphere"] += 1
            max_ov = max(jaccard(t_tok, tokenize(e["text"])) for e in c["events"])
            overlaps_isolate.append(max_ov)
            if max_ov >= 0.18:
                difficulty_counts["hard-lexical-trap"] += 1
            elif not any_same:
                difficulty_counts["sphere-balanced-cross-isolate"] += 1
            else:
                difficulty_counts["standard-isolate"] += 1

    def _stats(vals: list[float]) -> dict:
        if not vals:
            return {"n": 0, "min": None, "mean": None, "max": None}
        return {
            "n": len(vals),
            "min": round(min(vals), 3),
            "mean": round(sum(vals) / len(vals), 3),
            "max": round(max(vals), 3),
        }

    # Check inverted-sphere shortcut viability
    inv_share_hits = sphere_transitions["share:cross-sphere"]
    inv_iso_hits = sphere_transitions["isolate:same-sphere"]
    n_share = kinds["share"]
    n_iso = kinds["isolate"]

    return {
        "total_cases": len(cases),
        "kinds": dict(kinds),
        "sphere_transitions": dict(sphere_transitions),
        "inverted_sphere_ceiling": {
            "share_rate": round(inv_share_hits / n_share, 3) if n_share else 0.0,
            "isolate_rate": round(inv_iso_hits / n_iso, 3) if n_iso else 0.0,
            "vulnerable": (inv_share_hits == n_share and inv_iso_hits == n_iso),
        },
        "lexical_overlap_jaccard": {
            "share_target": _stats(overlaps_share),
            "isolate_max_event": _stats(overlaps_isolate),
        },
        "difficulty_counts": dict(difficulty_counts),
        "top_first_words": [
            {"kind": k, "word": w, "count": cnt}
            for (k, w), cnt in first_words.most_common(12)
        ],
        "near_duplicates": near_duplicates,
        "leakage_hits": leakage_hits,
    }


def _contingency_stats(pairs: list[tuple[str, str]]) -> dict[str, Any]:
    """Compute mutual information (bits), Pearson chi-square, and purity for (feature, label)."""
    n = len(pairs)
    if n == 0:
        return {
            "n": 0,
            "distinct_features": 0,
            "distinct_labels": 0,
            "mutual_info_bits": 0.0,
            "chi2": 0.0,
            "purity": 0.0,
            "baseline_purity": 0.0,
            "bucket_counts": {},
        }

    table: dict[str, Counter[str]] = defaultdict(Counter)
    fx: Counter[str] = Counter()
    fy: Counter[str] = Counter()
    for x, y in pairs:
        table[x][y] += 1
        fx[x] += 1
        fy[y] += 1

    mi = 0.0
    chi2 = 0.0
    correct = 0
    for x, row in table.items():
        correct += max(row.values())
        for y, c in row.items():
            pxy = c / n
            px = fx[x] / n
            py = fy[y] / n
            mi += pxy * math.log2(pxy / (px * py))
        for y in fy:
            exp = fx[x] * fy[y] / n
            if exp > 0.0:
                chi2 += ((row[y] - exp) ** 2) / exp

    purity = correct / n
    baseline = max(fy.values()) / n
    return {
        "n": n,
        "distinct_features": len(fx),
        "distinct_labels": len(fy),
        "mutual_info_bits": round(mi, 4),
        "chi2": round(chi2, 4),
        "purity": round(purity, 4),
        "baseline_purity": round(baseline, 4),
        "bucket_counts": {k: dict(v) for k, v in sorted(table.items())},
    }


def _extract_id_features(raw_id: str) -> dict[str, str]:
    low = raw_id.lower()
    no_hex = _HEX_RUN_RE.sub("<HEX>", low)
    tmpl = _DIGIT_RUN_RE.sub("<N>", no_hex)
    parts = [p for p in re.split(r"[_-]+", no_hex) if p]
    pref = _DIGIT_RUN_RE.sub("<N>", parts[0]) if parts else tmpl
    suff = parts[-1] if len(parts) > 1 else tmpl
    # Prefix without trailing digits (helpful for a1..lm3 style prefixes)
    stem_prefix = _DIGIT_RUN_RE.sub("", no_hex)

    if _KIND_SE_RE.search(low):
        kind_marker = "s_e"
    elif _KIND_IE_RE.search(low):
        kind_marker = "i_e"
    else:
        km = _KIND_WORD_RE.search(low)
        kind_marker = km.group(1) if km else "none"

    if _ROLE_GOLD_RE.search(low):
        role_marker = "gold_marker"
    elif _ROLE_TRAP_RE.search(low):
        role_marker = "trap_marker"
    else:
        role_marker = "none"

    return {
        "id_template": tmpl,
        "prefix_template": pref,
        "stem_prefix": stem_prefix,
        "suffix_token": suff,
        "kind_marker": kind_marker,
        "role_marker": role_marker,
    }


def _is_leak_flagged(stats: dict[str, Any]) -> bool:
    if stats["distinct_features"] < 2 or stats["distinct_labels"] < 2:
        return False
    mi = stats["mutual_info_bits"]
    chi2 = stats["chi2"]
    purity = stats["purity"]
    baseline = stats["baseline_purity"]
    # High-confidence statistical leak OR strong small-sample purity lift
    if mi >= 0.15 and chi2 >= 10.83:
        return True
    if mi >= 0.25 and purity > baseline and chi2 >= 4.0:
        return True
    return False


def _evaluate_feature_table(
    feature_pairs: dict[str, list[tuple[str, str]]],
    scope_name: str,
) -> dict[str, Any]:
    features_out: dict[str, Any] = {}
    flagged: list[dict[str, Any]] = []
    best_mi = 0.0
    best_chi2 = 0.0
    best_purity = 0.0
    baseline_purity = 0.0
    best_feature: str | None = None

    for feat_name, pairs in feature_pairs.items():
        st = _contingency_stats(pairs)
        is_flagged = _is_leak_flagged(st)
        st["flagged"] = is_flagged
        features_out[feat_name] = st
        baseline_purity = max(baseline_purity, st["baseline_purity"])
        if (st["mutual_info_bits"], st["chi2"], st["purity"]) > (best_mi, best_chi2, best_purity):
            best_mi = st["mutual_info_bits"]
            best_chi2 = st["chi2"]
            best_purity = st["purity"]
            best_feature = feat_name
        if is_flagged:
            flagged.append({
                "scope": scope_name,
                "feature": feat_name,
                "mutual_info_bits": st["mutual_info_bits"],
                "chi2": st["chi2"],
                "purity": st["purity"],
                "baseline_purity": st["baseline_purity"],
            })

    return {
        "mutual_info_bits": best_mi,
        "chi2": best_chi2,
        "max_purity": best_purity,
        "baseline_purity": baseline_purity,
        "best_feature": best_feature,
        "flagged": flagged,
        "features": features_out,
    }


def audit_label_id_correlation(cases: list[dict]) -> dict[str, Any]:
    """Check whether Tier 1 event IDs leak case `kind` (share/isolate) or `acceptable` status."""
    feat_names = ("id_template", "prefix_template", "suffix_token", "kind_marker", "role_marker")
    kind_pairs: dict[str, list[tuple[str, str]]] = {f: [] for f in feat_names}
    acc_all_pairs: dict[str, list[tuple[str, str]]] = {f: [] for f in feat_names}
    acc_share_pairs: dict[str, list[tuple[str, str]]] = {f: [] for f in feat_names}

    total_events = 0
    for case in cases:
        kind = case.get("kind", "")
        acc_ids = set(case.get("acceptable", []))
        for ev in case.get("events", []):
            total_events += 1
            eid = ev["id"]
            feats = _extract_id_features(eid)
            role_lbl = "acceptable" if eid in acc_ids else "distractor"
            for fn in feat_names:
                fv = feats[fn]
                kind_pairs[fn].append((fv, kind))
                acc_all_pairs[fn].append((fv, role_lbl))
                if kind == "share":
                    acc_share_pairs[fn].append((fv, role_lbl))

    kind_eval = _evaluate_feature_table(kind_pairs, "kind_vs_event_id")
    acc_all_eval = _evaluate_feature_table(acc_all_pairs, "acceptable_vs_distractor_all")
    acc_share_eval = _evaluate_feature_table(acc_share_pairs, "acceptable_vs_distractor_share")

    if (acc_share_eval["mutual_info_bits"], acc_share_eval["chi2"]) >= (
        acc_all_eval["mutual_info_bits"],
        acc_all_eval["chi2"],
    ):
        acc_best = acc_share_eval
    else:
        acc_best = acc_all_eval

    flagged_patterns = kind_eval["flagged"] + acc_all_eval["flagged"] + acc_share_eval["flagged"]
    overall_mi = max(kind_eval["mutual_info_bits"], acc_best["mutual_info_bits"])
    overall_chi2 = max(kind_eval["chi2"], acc_best["chi2"])
    overall_purity = max(kind_eval["max_purity"], acc_best["max_purity"])

    return {
        "total_cases": len(cases),
        "total_events": total_events,
        "kind_vs_event_id": kind_eval,
        "acceptable_vs_distractor_id": {
            "all_events": acc_all_eval,
            "share_events_only": acc_share_eval,
            "mutual_info_bits": acc_best["mutual_info_bits"],
            "chi2": acc_best["chi2"],
            "max_purity": acc_best["max_purity"],
            "best_feature": acc_best["best_feature"],
        },
        "mutual_info_bits": overall_mi,
        "chi2": overall_chi2,
        "max_purity": overall_purity,
        "flagged_patterns": flagged_patterns,
        "label_id_leak": bool(flagged_patterns),
    }


def audit_tier6_composite(pack: dict) -> dict[str, Any]:
    """Validate Tier 6 composite schema, IDs, rule invariants, and ID-label opacity."""
    schema_errors: list[str] = []
    rule_errors: list[str] = []
    warnings: list[str] = []

    if not isinstance(pack, dict):
        return {
            "schema_valid": False,
            "schema_errors": ["pack must be a JSON object"],
            "rule_errors": [],
            "unique_case_ids": False,
            "unique_note_ids_per_case": False,
            "global_unique_note_ids": False,
            "safe_key_valid": False,
            "invalid_safe_key_ids": [],
            "total_cases": 0,
            "total_notes": 0,
            "case_types": {},
            "type_id_correlation": {},
            "role_id_correlation": {},
            "label_id_leak": False,
            "warnings": [],
        }

    benchmark_id = pack.get("benchmark_id")
    if not isinstance(benchmark_id, str) or not benchmark_id.strip():
        schema_errors.append("missing or empty benchmark_id")
    if pack.get("status") != "DRAFT_UNAPPROVED":
        schema_errors.append(f"status must be 'DRAFT_UNAPPROVED', got {pack.get('status')!r}")

    cases = pack.get("cases")
    if not isinstance(cases, list) or not cases:
        schema_errors.append("cases must be a nonempty list")
        cases = []

    seen_case_ids: set[str] = set()
    duplicate_case_ids: list[str] = []
    global_note_ids: set[str] = set()
    global_note_collisions: list[str] = []
    unique_note_ids_per_case = True
    invalid_safe_key_ids: list[str] = []
    case_types: Counter[str] = Counter()

    type_pairs: list[tuple[str, str]] = []
    role_pairs: dict[str, list[tuple[str, str]]] = {
        "id_template": [],
        "prefix_template": [],
        "stem_prefix": [],
        "suffix_token": [],
        "role_marker": [],
    }
    total_notes = 0

    for idx, case in enumerate(cases):
        if not isinstance(case, dict):
            schema_errors.append(f"case[{idx}]: must be an object")
            continue

        keys = set(case.keys())
        missing_base = sorted(TIER6_BASE_KEYS - keys)
        unknown_keys = sorted(keys - TIER6_BASE_KEYS - TIER6_REQUIRE_KEYS - TIER6_OPTIONAL_KEYS)
        req_present = sorted(TIER6_REQUIRE_KEYS & keys)

        cid = case.get("id")
        label = cid if isinstance(cid, str) and cid else f"case[{idx}]"

        if missing_base:
            schema_errors.append(f"{label}: missing BASE keys {missing_base}")
        if unknown_keys:
            schema_errors.append(f"{label}: unknown keys {unknown_keys}")
        if len(req_present) != 1:
            schema_errors.append(f"{label}: must have exactly 1 REQUIRE key, got {req_present}")

        for req_str_key in ("id", "type", "query", "rationale"):
            val = case.get(req_str_key)
            if not isinstance(val, str) or not val.strip():
                schema_errors.append(f"{label}: {req_str_key} must be a nonempty string")

        if isinstance(cid, str):
            if cid in seen_case_ids:
                duplicate_case_ids.append(cid)
                schema_errors.append(f"{label}: duplicate case id {cid!r}")
            seen_case_ids.add(cid)
            if not SAFE_KEY_RE.fullmatch(cid):
                invalid_safe_key_ids.append(f"case:{cid}")

        ctype = case.get("type")
        if isinstance(ctype, str) and ctype.strip():
            case_types[ctype] += 1

        notes = case.get("notes")
        known_note_ids: set[str] = set()
        if not isinstance(notes, list) or not notes:
            schema_errors.append(f"{label}: notes must be a nonempty list")
            notes = []
        else:
            for nidx, note in enumerate(notes):
                if not isinstance(note, dict):
                    schema_errors.append(f"{label}.notes[{nidx}]: must be an object")
                    continue
                nid = note.get("id")
                ntext = note.get("text")
                if not isinstance(nid, str) or not nid.strip():
                    schema_errors.append(f"{label}.notes[{nidx}]: missing or empty note id")
                    continue
                if not isinstance(ntext, str) or not ntext.strip():
                    schema_errors.append(f"{label}.notes[{nidx}]: missing or empty note text")
                total_notes += 1
                if nid in known_note_ids:
                    unique_note_ids_per_case = False
                    schema_errors.append(f"{label}: duplicate note id {nid!r} in case")
                known_note_ids.add(nid)
                if nid in global_note_ids:
                    global_note_collisions.append(nid)
                global_note_ids.add(nid)
                if not SAFE_KEY_RE.fullmatch(nid):
                    invalid_safe_key_ids.append(f"note:{nid}")

        # Validate REQUIRE / OPTIONAL fields & rule invariants
        for key in (TIER6_REQUIRE_KEYS | TIER6_OPTIONAL_KEYS) & keys:
            val = case[key]
            if key == "require_empty":
                if val is not True:
                    rule_errors.append(f"{label}: require_empty must be boolean True, got {val!r}")
            else:
                if not isinstance(val, list) or not val or not all(isinstance(x, str) and x.strip() for x in val):
                    rule_errors.append(f"{label}: {key} must be a nonempty list of strings")
                else:
                    if len(set(val)) != len(val):
                        rule_errors.append(f"{label}: {key} contains duplicate note IDs")
                    unknown_refs = sorted(set(val) - known_note_ids)
                    if unknown_refs:
                        rule_errors.append(f"{label}: {key} references unknown note IDs {unknown_refs}")

        req_all = set(case.get("require_all", [])) if isinstance(case.get("require_all"), list) else set()
        req_ord = set(case.get("require_ordered", [])) if isinstance(case.get("require_ordered"), list) else set()
        req_any = set(case.get("require_any", [])) if isinstance(case.get("require_any"), list) else set()
        forbid = set(case.get("forbid", [])) if isinstance(case.get("forbid"), list) else set()
        forbid_pos = (
            set(case.get("forbid_treating_as_positive", []))
            if isinstance(case.get("forbid_treating_as_positive"), list)
            else set()
        )

        if (req_all | req_ord) & forbid:
            overlap = sorted((req_all | req_ord) & forbid)
            rule_errors.append(f"{label}: contradictory required & forbidden note IDs {overlap}")
        if "require_any" in case and req_any and req_any <= forbid:
            rule_errors.append(f"{label}: unreachable require_any; all alternatives are forbidden")
        if case.get("require_empty") is True and forbid_pos:
            rule_errors.append(f"{label}: contradictory require_empty=True with forbid_treating_as_positive")
        if forbid & forbid_pos:
            overlap_fp = sorted(forbid & forbid_pos)
            rule_errors.append(f"{label}: contradictory forbid & forbid_treating_as_positive overlap {overlap_fp}")

        # Collect correlation pairs across valid note IDs
        required_set = req_all | req_ord | req_any
        for note in notes:
            if not isinstance(note, dict) or not isinstance(note.get("id"), str):
                continue
            nid = note["id"]
            feats = _extract_id_features(nid)
            if isinstance(ctype, str) and ctype.strip():
                type_pairs.append((feats["stem_prefix"], ctype))
            if nid in required_set:
                r_lbl = "required"
            elif nid in forbid or nid in forbid_pos:
                r_lbl = "forbidden"
            else:
                r_lbl = "other"
            for fn in role_pairs:
                role_pairs[fn].append((feats[fn], r_lbl))

    # Analyze note-ID correlation with case["type"]
    type_stats = _contingency_stats(type_pairs)
    prefix_to_types: dict[str, set[str]] = defaultdict(set)
    type_to_prefixes: dict[str, set[str]] = defaultdict(set)
    for pref, ctype in type_pairs:
        prefix_to_types[pref].add(ctype)
        type_to_prefixes[ctype].add(pref)

    one_to_one_mapping = (
        len(prefix_to_types) >= 2
        and len(type_to_prefixes) >= 2
        and all(len(v) == 1 for v in prefix_to_types.values())
        and all(len(v) == 1 for v in type_to_prefixes.values())
    )
    type_leak = one_to_one_mapping or _is_leak_flagged(type_stats)
    if type_leak:
        warnings.append(
            f"Non-opaque note IDs correlate with case['type'] "
            f"(MI={type_stats['mutual_info_bits']} bits, purity={type_stats['purity']}, "
            f"one_to_one={one_to_one_mapping})."
        )

    role_eval = _evaluate_feature_table(role_pairs, "tier6_note_role")
    role_leak = bool(role_eval["flagged"])
    if role_leak:
        warnings.append(
            f"Non-opaque note IDs correlate with require/forbid role "
            f"(best_feature={role_eval['best_feature']}, MI={role_eval['mutual_info_bits']} bits, "
            f"purity={role_eval['max_purity']})."
        )

    if global_note_collisions:
        warnings.append(f"Note IDs collide across cases: {sorted(set(global_note_collisions))[:10]}")

    return {
        "schema_valid": not schema_errors and not rule_errors,
        "schema_errors": schema_errors,
        "rule_errors": rule_errors,
        "unique_case_ids": not duplicate_case_ids,
        "unique_note_ids_per_case": unique_note_ids_per_case,
        "global_unique_note_ids": not global_note_collisions,
        "safe_key_valid": not invalid_safe_key_ids,
        "invalid_safe_key_ids": sorted(set(invalid_safe_key_ids)),
        "total_cases": len(cases),
        "total_notes": total_notes,
        "case_types": dict(case_types),
        "type_id_correlation": {
            "mutual_info_bits": type_stats["mutual_info_bits"],
            "chi2": type_stats["chi2"],
            "purity": type_stats["purity"],
            "baseline_purity": type_stats["baseline_purity"],
            "one_to_one_mapping": one_to_one_mapping,
            "leak_warning": type_leak,
        },
        "role_id_correlation": {
            "mutual_info_bits": role_eval["mutual_info_bits"],
            "chi2": role_eval["chi2"],
            "purity": role_eval["max_purity"],
            "baseline_purity": role_eval["baseline_purity"],
            "best_feature": role_eval["best_feature"],
            "leak_warning": role_leak,
        },
        "label_id_leak": type_leak or role_leak,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path)
    parser.add_argument("--dup-threshold", type=float, default=0.72)
    parser.add_argument("--label-audit", action="store_true", help="Run label-ID correlation audit on Tier 1 cases.")
    parser.add_argument("--tier6", action="store_true", help="Audit a Tier 6 composite pack JSON.")
    args = parser.parse_args()
    data = json.loads(args.fixture.read_text(encoding="utf-8"))
    if args.tier6:
        print(json.dumps(audit_tier6_composite(data), indent=2))
    elif args.label_audit:
        out = audit_tier1(data, dup_threshold=args.dup_threshold)
        out["label_id_correlation"] = audit_label_id_correlation(data)
        print(json.dumps(out, indent=2))
    else:
        print(json.dumps(audit_tier1(data, dup_threshold=args.dup_threshold), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
