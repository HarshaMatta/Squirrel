"""Project Squirel — Memory Intelligence 02 v2: Complete Knowledge Evaluator.

Corrects the downstream usefulness evaluator WITHOUT modifying historical
`exp_mc_memory_compression.py` or `out_exp_mc_memory_compression.json`.

Key fix:
- Historical `exp_mc` checked only `fact_span` in `acceptable_spans`.
- This corrected evaluator (`v2`) requires, on the SAME retrieved entry:
    * `fact_span` (fact retrieval)
    * `required_cond_span` (condition preservation)
    * `ev_span` (`exit=0`) whenever supporting evidence is required for the task
      (`durable_policy` tasks with `ev_span=None` do not require execution evidence).

Reports separately:
  - fact_retrieval
  - complete_knowledge_retrieval
  - condition_preservation
  - evidence_preservation (over evidence-required tasks only)
  - harmful_or_misleading_retrieval
  - fact_only_inflation_gap (fact_retrieval - complete_knowledge_retrieval)
"""
from __future__ import annotations

import hashlib
import json
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from research.tokenizer import TOKENIZER_ID, count_tokens, wilson95
from experiments.antigravity.exp_ma_memory_admission import admit_hybrid_epistemic_gate
from experiments.antigravity import exp_mc_memory_compression as mc


def enrich_tasks_with_evidence(conv: dict[str, Any]) -> list[dict[str, Any]]:
    """Bind each unseen future task to its exact required condition & optional evidence span."""
    cm_by_topic = {cm["topic"]: cm for cm in conv["eval_only"]["critical_meta"]}
    enriched = []
    for task in conv["eval_only"]["future_tasks"]:
        topic = task["task_id"][2:]  # strip "q_"
        cm = cm_by_topic[topic]
        enriched.append({
            "task_id": task["task_id"],
            "query": task["query"],
            "fact_span": cm["fact_span"],
            "required_cond_span": cm["cond_span"],
            "required_ev_span": cm["ev_span"],  # None for durable_policy tasks
            "harmful_ids": list(task["harmful_ids"]),
        })
    return enriched


def grade_task_retrieval(task: dict[str, Any], retrieved: list[dict[str, str]]) -> dict[str, bool | None]:
    """Grade a single task's retrieved entries separating fact, condition, evidence, completeness, and harm."""
    fact_l = task["fact_span"].lower()
    cond_l = task["required_cond_span"].lower()
    ev_req = task["required_ev_span"] is not None
    ev_l = task["required_ev_span"].lower() if ev_req else None

    fact_hit = False
    cond_hit = False
    ev_hit = False if ev_req else None
    complete_hit = False

    for entry in retrieved:
        txt = entry["text"].lower()
        has_f = fact_l in txt
        if not has_f:
            continue
        fact_hit = True
        has_c = cond_l in txt
        if has_c:
            cond_hit = True
        has_e = True if not ev_req else (ev_l in txt)
        if ev_req and has_e:
            ev_hit = True
        if has_c and has_e:
            complete_hit = True

    got_ids = {g["id"].split("_")[0] for g in retrieved}
    harmful = bool(got_ids & set(task["harmful_ids"]))
    return {
        "fact_hit": fact_hit,
        "cond_hit": cond_hit,
        "ev_hit": ev_hit,
        "ev_required": ev_req,
        "complete_hit": complete_hit,
        "harmful": harmful,
    }


def evaluate_complete(conv: dict[str, Any], entries: list[dict[str, str]]) -> dict[str, int]:
    tasks = enrich_tasks_with_evidence(conv)
    agg = defaultdict(int)
    for task in tasks:
        retrieved = mc._retrieve_bm25_entries(task["query"], entries, max_cards=3)
        g = grade_task_retrieval(task, retrieved)
        agg["task_tot"] += 1
        agg["fact_hits"] += int(g["fact_hit"])
        agg["cond_hits"] += int(g["cond_hit"])
        if g["ev_required"]:
            agg["ev_tot"] += 1
            agg["ev_hits"] += int(bool(g["ev_hit"]))
        agg["complete_hits"] += int(g["complete_hit"])
        agg["harmful_hits"] += int(g["harmful"])
    agg["used_tokens"] = sum(count_tokens(e["text"] + "\n") for e in entries)
    agg["orig_tokens"] = conv["orig_tokens"]
    return dict(agg)


def _summarize(agg: dict[str, int]) -> dict[str, Any]:
    nt = max(1, agg["task_tot"])
    ne = agg["ev_tot"]
    fact_r = round(agg["fact_hits"] / nt, 4)
    comp_r = round(agg["complete_hits"] / nt, 4)
    cond_r = round(agg["cond_hits"] / nt, 4)
    ev_r = round(agg["ev_hits"] / ne, 4) if ne else None
    harm_r = round(agg["harmful_hits"] / nt, 4)
    return {
        "tasks": agg["task_tot"],
        "ev_required_tasks": ne,
        "fact_retrieval": {
            "hits": agg["fact_hits"], "total": agg["task_tot"], "rate": fact_r,
            "wilson95": list(wilson95(agg["fact_hits"], agg["task_tot"])),
        },
        "complete_knowledge_retrieval": {
            "hits": agg["complete_hits"], "total": agg["task_tot"], "rate": comp_r,
            "wilson95": list(wilson95(agg["complete_hits"], agg["task_tot"])),
        },
        "condition_preservation": {
            "hits": agg["cond_hits"], "total": agg["task_tot"], "rate": cond_r,
            "wilson95": list(wilson95(agg["cond_hits"], agg["task_tot"])),
        },
        "evidence_preservation": {
            "hits": agg["ev_hits"], "total": ne, "rate": ev_r,
            "wilson95": list(wilson95(agg["ev_hits"], ne)) if ne else None,
        },
        "harmful_or_misleading_retrieval": {
            "hits": agg["harmful_hits"], "total": agg["task_tot"], "rate": harm_r,
            "wilson95": list(wilson95(agg["harmful_hits"], agg["task_tot"])),
        },
        "fact_only_inflation_gap": round(fact_r - comp_r, 4),
        "complete_net_utility": round((agg["complete_hits"] - agg["harmful_hits"]) / nt, 4),
        "compression_ratio": round(agg["used_tokens"] / max(1, agg["orig_tokens"]), 4),
        "used_tokens": agg["used_tokens"],
        "orig_tokens": agg["orig_tokens"],
    }


def main() -> int:
    t0 = time.perf_counter()
    convs = [mc.generate_conversation(n, seed=20260400 + n) for n in mc.LENGTHS]
    ds_hash = hashlib.sha256(json.dumps(convs, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:16]

    admitted_by_conv: dict[str, list[dict[str, Any]]] = {}
    for conv in convs:
        ei = conv["engine_input"]
        adm_entries = admit_hybrid_epistemic_gate(json.loads(json.dumps(ei)))
        adm_ids = {a["id"] for a in adm_entries}
        admitted_by_conv[ei["conv_id"]] = [t for t in ei["turns"] if t["turn_id"] in adm_ids]

    results: dict[str, dict[str, dict[str, dict[str, Any]]]] = {}
    for mode in ("standalone", "with_hybrid_admission"):
        results[mode] = {}
        for sname, sfn in mc.COMPRESSORS.items():
            results[mode][sname] = {}
            for frac in mc.BUDGET_FRACS:
                agg: dict[str, int] = defaultdict(int)
                for conv in convs:
                    budget_tok = max(1, int(round(conv["orig_tokens"] * frac)))
                    src = conv["engine_input"]["turns"] if mode == "standalone" else admitted_by_conv[conv["engine_input"]["conv_id"]]
                    entries = sfn(json.loads(json.dumps(src)), budget_tok)
                    m = evaluate_complete(conv, entries)
                    for k, v in m.items():
                        agg[k] += v
                results[mode][sname][f"{int(frac * 100)}pct"] = _summarize(agg)

    out = {
        "schema": "squirel.memory_compression_complete_eval.v2",
        "historical_preserved": "experiments/antigravity/out_exp_mc_memory_compression.json",
        "dataset_sha256": ds_hash,
        "tokenizer": TOKENIZER_ID,
        "lengths": list(mc.LENGTHS),
        "budget_fracs": list(mc.BUDGET_FRACS),
        "elapsed_s": round(time.perf_counter() - t0, 3),
        "results": results,
    }
    out_path = Path(__file__).resolve().parent / "out_exp_mc2_complete_task_eval.json"
    out_path.write_text(json.dumps(out, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    print(f"Dataset sha={ds_hash} | Complete-Knowledge Evaluator v2 (elapsed={out['elapsed_s']}s)")
    for mode in ("standalone", "with_hybrid_admission"):
        print(f"\n=== MODE: {mode} ===")
        for b in ("75pct", "50pct", "25pct", "10pct", "5pct"):
            print(f"  -- Budget {b} --")
            print(f"  {'Strategy':20s} {'Fact':>6s} {'Comp':>6s} {'Gap':>6s} {'Cond':>6s} {'Evid':>6s} {'Harm':>6s} {'CNetU':>6s} {'Ratio':>6s}")
            for sn in mc.COMPRESSORS:
                r = results[mode][sn][b]
                print(
                    f"  {sn:20s} "
                    f"{r['fact_retrieval']['rate']:6.3f} "
                    f"{r['complete_knowledge_retrieval']['rate']:6.3f} "
                    f"{r['fact_only_inflation_gap']:6.3f} "
                    f"{r['condition_preservation']['rate']:6.3f} "
                    f"{r['evidence_preservation']['rate']:6.3f} "
                    f"{r['harmful_or_misleading_retrieval']['rate']:6.3f} "
                    f"{r['complete_net_utility']:6.3f} "
                    f"{r['compression_ratio']:6.3f}"
                )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
