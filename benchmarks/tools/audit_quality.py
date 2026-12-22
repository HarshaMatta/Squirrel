"""Dataset quality, duplicate, coverage, difficulty, and leakage auditor."""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "before", "by", "can", "do", "does",
    "for", "from", "how", "in", "into", "is", "it", "of", "on", "or", "our", "should",
    "so", "that", "the", "this", "to", "use", "we", "what", "when", "which", "why",
    "with", "without", "after", "only", "not", "no",
}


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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path)
    parser.add_argument("--dup-threshold", type=float, default=0.72)
    args = parser.parse_args()
    cases = json.loads(args.fixture.read_text(encoding="utf-8"))
    print(json.dumps(audit_tier1(cases, dup_threshold=args.dup_threshold), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
