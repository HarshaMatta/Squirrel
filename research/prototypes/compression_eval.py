"""Phase 2 compression research: evaluator + 3 deterministic baselines on Tier 2 logs.

Note: Uses source-turn retention and rejection-tag proxies for offline repeatability.
Semantic fact accuracy still requires human or frozen-judge review in Phase 2 exit.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from benchmarks.tools.distractors import approx_ws_tokens

REJECT_MARKERS = re.compile(
    r"\b(failed|rejected|dropped|dropping|reverting|not viable|ruled out|does not|didn't|won't|ineffective|unsafe|disallowed|persisted|stuck|broke|worsened|caused)\b",
    re.IGNORECASE,
)
PIVOT_MARKERS = re.compile(r"\b(pivot|aha|two separate bugs|root cause|actually)\b", re.IGNORECASE)
EVIDENCE_MARKERS = re.compile(r"\b(exit code 0|exit 0|verified|passed|converged|matched \d|identical bit)\b", re.IGNORECASE)
COND_MARKERS = re.compile(r"\b(only|requires|must|unsafe on|does not apply|applies|caveat|edge case|disallowed|ambiguous|unless|same .* cluster|strictly positive)\b", re.IGNORECASE)
KEYWORD_MARKERS = re.compile(r"\b(fix|fixed|exit|test|verified|passed|pivot|ttl|wal|utf-8|log-space|dual-write|parity|mutex|fsum|threads)\b", re.IGNORECASE)


def compress_tail_window(turns: list[dict], k: int = 8) -> dict:
    picked = turns[-k:]
    return {
        "strategy": f"TailWindow(k={k})",
        "kept_turns": [t["turn"] for t in picked],
        "rejected_turns": [],
        "text": "\n".join(f"[t{t['turn']}] {t['text']}" for t in picked),
    }


def compress_keyword_receipt(turns: list[dict]) -> dict:
    picked = [t for t in turns if KEYWORD_MARKERS.search(t["text"])]
    return {
        "strategy": "KeywordReceipt",
        "kept_turns": [t["turn"] for t in picked],
        "rejected_turns": [],
        "text": "\n".join(f"[t{t['turn']}] {t['text']}" for t in picked),
    }


def compress_structured_pivot(turns: list[dict]) -> dict:
    kept: list[int] = []
    rejected: list[int] = []
    lines: list[str] = []
    for t in turns:
        txt = t["text"]
        tn = t["turn"]
        is_reject = bool(REJECT_MARKERS.search(txt)) and not bool(EVIDENCE_MARKERS.search(txt))
        is_pivot = bool(PIVOT_MARKERS.search(txt))
        is_ev = bool(EVIDENCE_MARKERS.search(txt))
        is_cond = bool(COND_MARKERS.search(txt))
        # Prioritize explicit pivot & exit-0 evidence, then explicit rejection markers,
        # so failed/unsafe approaches containing words like "only"/"must"/"unsafe"
        # are tagged [REJECTED] instead of unlabelled [CONDITION].
        if is_pivot or is_ev:
            kept.append(tn)
            tag = "PIVOT" if is_pivot else "VERIFIED"
            lines.append(f"[{tag} t{tn}] {txt}")
        elif is_reject:
            rejected.append(tn)
            lines.append(f"[REJECTED t{tn}] {txt}")
        elif is_cond:
            kept.append(tn)
            lines.append(f"[CONDITION t{tn}] {txt}")
    return {
        "strategy": "StructuredPivot",
        "kept_turns": sorted(set(kept)),
        "rejected_turns": sorted(set(rejected)),
        "text": "\n".join(lines),
    }


def score_compression(inp: dict, ann: dict, comp: dict) -> dict:
    turns = inp["turns"]
    full_words = sum(approx_ws_tokens(t["text"]) for t in turns)
    comp_words = approx_ws_tokens(comp["text"])
    kept = set(comp["kept_turns"])
    rejected = set(comp["rejected_turns"])

    def _item_hit_rate(items: list[dict]) -> tuple[int, int]:
        hits = sum(1 for it in items if set(it["source_turns"]) & kept)
        return hits, len(items)

    cf_hit, cf_n = _item_hit_rate(ann["critical_facts"])
    cond_hit, cond_n = _item_hit_rate(ann["applicability_conditions"])

    # Dead-end leakage proxy: dead-end source turn included in kept (unlabelled as REJECTED)
    de_leaked = 0
    for de in ann["dead_ends"]:
        st = set(de["source_turns"])
        # Leaked if a dead-end turn is presented in kept WITHOUT being tagged rejected
        if (st & kept) and not (st & rejected):
            de_leaked += 1

    pivot_retained = ann["pivot_turn"] in kept
    ev_retained = ann["evidence"]["turn"] in kept
    disc_kept = len(set(ann["discardable_turns"]) & (kept | rejected))

    return {
        "log_id": inp["log_id"],
        "strategy": comp["strategy"],
        "compression_ratio": round(comp_words / full_words, 3) if full_words else 0.0,
        "full_words": full_words,
        "comp_words": comp_words,
        "cf_turn_hits": cf_hit,
        "cf_total": cf_n,
        "cond_turn_hits": cond_hit,
        "cond_total": cond_n,
        "pivot_retained": pivot_retained,
        "evidence_retained": ev_retained,
        "dead_end_unlabelled_leaks": de_leaked,
        "dead_ends_total": len(ann["dead_ends"]),
        "discardable_kept": disc_kept,
    }


def run_all(tier2_dir: Path) -> dict:
    inputs = sorted((tier2_dir / "inputs").glob("*.json"))
    strategies = [compress_tail_window, compress_keyword_receipt, compress_structured_pivot]
    rows = []
    agg: dict[str, dict] = {}
    for p in inputs:
        inp = json.loads(p.read_text(encoding="utf-8"))
        ann = json.loads((tier2_dir / "annotations" / p.name).read_text(encoding="utf-8"))
        for fn in strategies:
            comp = fn(inp["turns"])
            r = score_compression(inp, ann, comp)
            rows.append(r)
            s = agg.setdefault(r["strategy"], {
                "logs": 0, "sum_ratio": 0.0, "cf_hits": 0, "cf_total": 0,
                "cond_hits": 0, "cond_total": 0, "pivots": 0, "evidence": 0,
                "dead_end_leaks": 0, "dead_ends_total": 0, "discardable_kept": 0,
            })
            s["logs"] += 1
            s["sum_ratio"] += r["compression_ratio"]
            s["cf_hits"] += r["cf_turn_hits"]
            s["cf_total"] += r["cf_total"]
            s["cond_hits"] += r["cond_turn_hits"]
            s["cond_total"] += r["cond_total"]
            s["pivots"] += int(r["pivot_retained"])
            s["evidence"] += int(r["evidence_retained"])
            s["dead_end_leaks"] += r["dead_end_unlabelled_leaks"]
            s["dead_ends_total"] += r["dead_ends_total"]
            s["discardable_kept"] += r["discardable_kept"]

    summary = {}
    for name, s in agg.items():
        summary[name] = {
            "mean_compression_ratio": round(s["sum_ratio"] / s["logs"], 3),
            "cf_turn_retention": f"{s['cf_hits']}/{s['cf_total']} ({round(s['cf_hits']/s['cf_total'], 3)})",
            "cond_turn_retention": f"{s['cond_hits']}/{s['cond_total']} ({round(s['cond_hits']/s['cond_total'], 3)})",
            "pivot_retention": f"{s['pivots']}/{s['logs']}",
            "evidence_retention": f"{s['evidence']}/{s['logs']}",
            "dead_end_unlabelled_leaks": f"{s['dead_end_leaks']}/{s['dead_ends_total']}",
            "discardable_kept": s["discardable_kept"],
        }
    return {"summary": summary, "per_log": rows}


def main() -> int:
    root = Path(__file__).resolve().parent.parent.parent
    result = run_all(root / "benchmarks/drafts/tier2_logs_v1")
    print(json.dumps(result["summary"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
