"""Phase 4 retrieval research: threshold sweep, distractor sweep, cost-ratio utility & failure taxonomy."""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from benchmarks.tools.audit_quality import jaccard, tokenize
from benchmarks.tools.distractors import inject_distractors
from benchmarks.tools.red_team import BM25Latest
from eval.runner import evaluate


def threshold_sweep(cases: list[dict], thresholds: list[float]) -> list[dict]:
    rows = []
    for t in thresholds:
        res = evaluate(cases, BM25Latest(threshold=t))
        tp = sum(1 for o in res["observations"] if o["kind"] == "share" and o["hit"])
        fn = sum(1 for o in res["observations"] if o["kind"] == "share" and not o["hit"])
        fp = sum(1 for o in res["observations"] if o["kind"] == "isolate" and not o["hit"])
        tn = sum(1 for o in res["observations"] if o["kind"] == "isolate" and o["hit"])
        prec = tp / (tp + fp) if (tp + fp) else 0.0
        # Net minutes saved under PLAN-v0.3 cost ratios: E = tp*b - fp*c
        rows.append({
            "threshold": t,
            "share_recall": round(res["share_recall"]["rate"], 3),
            "boundary": round(res["boundary_preservation"]["rate"], 3),
            "precision_binary": round(prec, 3),
            "tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "util_b10_c2": tp * 10 - fp * 2,
            "util_b10_c10": tp * 10 - fp * 10,
            "util_b10_c20": tp * 10 - fp * 20,
        })
    return rows


def distractor_sweep(cases: list[dict], extra_budgets: list[int], threshold: float = 2.0) -> list[dict]:
    rows = []
    for extra in extra_budgets:
        swept = inject_distractors(cases, extra_tokens=extra, seed=20261222)
        res = evaluate(swept, BM25Latest(threshold=threshold))
        rows.append({
            "extra_tokens": extra,
            "avg_events_per_case": round(sum(len(c["events"]) for c in swept) / len(swept), 1),
            "share_recall": round(res["share_recall"]["rate"], 3),
            "boundary": round(res["boundary_preservation"]["rate"], 3),
            "tokens_per_hit": round(res["tokens_per_hit"], 2) if res["tokens_per_hit"] is not None else None,
        })
    return rows


def failure_taxonomy(cases: list[dict], rationale_path: Path, threshold: float = 2.0) -> dict:
    rat = json.loads(rationale_path.read_text(encoding="utf-8"))
    cat_by_case = {}
    for p in rat.get("pairs", []):
        cat = p.get("category", p.get("domain", "unknown"))
        cat_by_case[p["share_id"]] = cat
        cat_by_case[p["isolate_id"]] = cat

    res = evaluate(cases, BM25Latest(threshold=threshold))
    case_map = {c["id"]: c for c in cases}
    buckets = Counter()
    examples = []

    for o in res["observations"]:
        if o["hit"]:
            continue
        c = case_map[o["id"]]
        ev_map = {e["id"]: e for e in c["events"]}
        cat = cat_by_case.get(c["id"], "unknown")
        if o["kind"] == "share":
            if not o["returned"]:
                gold_ov = jaccard(tokenize(c["task"]), tokenize(ev_map[c["acceptable"][0]]["text"]))
                bucket = "miss_low_lexical_overlap" if gold_ov < 0.12 else "miss_abstained_above_threshold"
            else:
                bucket = "miss_distractor_or_wrong_branch_captured"
        else:
            bucket = f"false_hit_on_{cat}"
        buckets[bucket] += 1
        if len(examples) < 12:
            examples.append({"case": c["id"], "kind": o["kind"], "bucket": bucket, "returned": o["returned"]})
    return {"threshold": threshold, "buckets": dict(buckets), "examples": examples}


def main() -> int:
    root = Path(__file__).resolve().parent.parent.parent
    dev = json.loads((root / "benchmarks/drafts/tier1_dev_v1.json").read_text(encoding="utf-8"))
    exp = json.loads((root / "benchmarks/drafts/tier1_expanded_v1.json").read_text(encoding="utf-8"))
    thresholds = [0.0, 1.0, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0]
    out = {
        "dev_threshold_sweep": threshold_sweep(dev, thresholds),
        "expanded_threshold_sweep": threshold_sweep(exp, thresholds),
        "expanded_distractor_sweep_t2": distractor_sweep(exp, [0, 200, 400, 800, 1600], threshold=2.0),
        "expanded_failure_taxonomy_t2": failure_taxonomy(exp, root / "benchmarks/drafts/tier1_expanded_v1_rationale.json", threshold=2.0),
    }
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
