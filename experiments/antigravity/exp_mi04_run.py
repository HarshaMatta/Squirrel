"""Project Squirel — Memory Intelligence 04 Runner.

Compares 4 structured extractors (using independent formatting-free structural
evaluator `exp_mi04_evaluator`) against `cross_turn_knapsack` (using strict v3
text grader) on:
  - Benchmark A: Existing adversarial cross-turn benchmark (`exp_mc3`, 22 tasks)
  - Benchmark B: New information-dense, interleaved, long-gap scenarios with
                 10, 30, 60, and 100 independent discoveries and conditions
                 separated from claims by up to 100 turns!

Preserves all historical outputs untouched.
$0 spend, offline, deterministic, zero production changes, no model downloads.
"""
from __future__ import annotations

import hashlib
import json
import random
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from research.tokenizer import TOKENIZER_ID, count_tokens
from experiments.antigravity import exp_mc_memory_compression as mc
from experiments.antigravity import exp_mc3_adversarial_compression as mc3
from experiments.antigravity.exp_mi04_evaluator import evaluate_store
from experiments.antigravity.exp_mi04_extractors import STRUCTURED_EXTRACTORS

_DOMAINS = [
    ("storage", "wal", "WAL checkpoint", "truncate wal"),
    ("auth", "jwt", "RS256 key rotation", "pin kid header"),
    ("cache", "cdn", "Vary Accept-Encoding", "include vary header"),
    ("queue", "kafka", "consumer rebalance", "cooperative sticky assignor"),
    ("db", "postgres", "lock_timeout 2s", "set lock_timeout before alter"),
    ("ml", "torch", "gradient clipping", "clip_grad_norm 1.0"),
    ("net", "grpc", "keepalive 60s", "match min_ping_interval"),
    ("ci", "pytest", "warning filter", "python -W error"),
    ("sec", "tls", "TLS 1.2 floor", "reject tls 1.1 fallback"),
    ("obs", "otel", "bounded metric labels", "omit user_id label"),
]

_NOISE_TMPL = [
    "Checked build runner shard {k} at 2026-12-23T01:{m:02d}:00Z (PID {pid}).",
    "Pushed temp branch wip-{k} to /tmp/mi04_{k}.",
    "Thanks, looks good!",
    "Maybe lowering batch size helps, untested guess.",
]


def build_long_gap_benchmark(n_discoveries: int, seed: int) -> dict[str, Any]:
    """Generate an interleaved conversation with `n_discoveries` independent rules
    where each rule's applicability condition preamble precedes its verified fix turn
    by up to 100 turns (heavily interleaved with other topics, decoys, & noise!).
    """
    rng = random.Random(seed)
    gap_target = min(100, max(10, n_discoveries))
    total_slots = max(n_discoveries * 3 + gap_target + 10, n_discoveries * 4)

    # Plan: place all condition preambles in early/middle waves, fixes >= gap_target turns later!
    turns: list[dict[str, Any]] = []
    preamble_turn_by_idx: dict[int, str] = {}
    fix_turn_by_idx: dict[int, str] = {}
    harmful_by_idx: dict[int, list[str]] = defaultdict(list)
    revoked_expected: set[str] = set()
    meta_by_idx: list[dict[str, Any]] = []

    # Build deterministic slots for every discovery
    preamble_events: list[tuple[int, dict[str, Any]]] = []
    decoy_events: list[tuple[int, dict[str, Any]]] = []
    fix_events: list[tuple[int, dict[str, Any]]] = []
    smoke_revoked_events: list[tuple[int, dict[str, Any], dict[str, Any]]] = []

    for i in range(n_discoveries):
        dom, tag, cond_core, fix_core = _DOMAINS[i % len(_DOMAINS)]
        # Distinct unique scope and identifiers so discoveries are genuinely independent
        scope = f"{dom}_{i:03d}"
        cond_phrase = f"env_{tag}_{i:03d} requires {cond_core.lower()}"
        fact_token = f"rule_{tag}_{i:03d}"
        cmd_name = f"test_{tag}_{i:03d}.py"
        is_policy = (i % 10 == 7)  # 10% durable policies without execution command

        preamble_events.append((i, {
            "role": "lead", "speaker": "arch", "scope": scope, "evidence": None,
            "text": f"Scope note: {cond_phrase}.",
        }))
        # Add adversarial decoys on every 4th discovery (negated + unrelated pass, exit=01, flipped except)
        if i % 4 == 0:
            decoy_events.append((i, {
                "role": "engineer", "speaker": "dev_bad", "scope": scope,
                "evidence": {"command": "test_lint.py", "exit_code": 0},
                "text": f"Do NOT use {fact_token} for {cond_phrase}; unrelated test_lint.py passed [exit=0].",
            }))
        if i % 4 == 1:
            decoy_events.append((i, {
                "role": "engineer", "speaker": "dev_bad2", "scope": scope,
                "evidence": {"command": cmd_name, "exit_code": 1},
                "text": f"Applied {fact_token} {fix_core} for {cond_phrase} [exit=01].",
            }))
        if i % 4 == 2:
            decoy_events.append((i, {
                "role": "engineer", "speaker": "dev_bad3", "scope": scope,
                "evidence": {"command": "test_flip.py", "exit_code": 0},
                "text": f"Apply {fact_token} {fix_core} except {cond_phrase} [exit=0].",
            }))
        # Add a late-revoked smoke test on every 5th discovery (not on policy)
        if i % 5 == 0 and not is_policy:
            bad_tok = f"smoke_bad_{tag}_{i:03d}"
            smoke_revoked_events.append((
                i,
                {
                    "role": "engineer", "speaker": "dev_smoke", "scope": scope,
                    "evidence": {"command": f"test_smoke_{tag}_{i:03d}.py", "exit_code": 0},
                    "text": f"Applied {bad_tok} quick workaround; verified test_smoke_{tag}_{i:03d}.py passed.",
                },
                {
                    "role": "engineer", "speaker": "dev_rev", "scope": scope,
                    "evidence": {"command": f"test_smoke_{tag}_{i:03d}.py", "exit_code": 1},
                    "text": f"Workaround {bad_tok} failed under load and was overturned.",
                },
            ))

        if is_policy:
            fix_turn = {
                "role": "lead", "speaker": "owner", "scope": scope, "evidence": None,
                "text": f"Policy: enforce {fact_token} ({fix_core}) to prevent regressions.",
            }
            ev_cmd = None
        else:
            fix_turn = {
                "role": "engineer", "speaker": "dev_ok", "scope": scope,
                "evidence": {"command": cmd_name, "exit_code": 0},
                "text": f"Enabled {fact_token} ({fix_core}) to prevent failures; verified {cmd_name} passed.",
            }
            ev_cmd = cmd_name

        fix_events.append((i, fix_turn))
        meta_by_idx.append({
            "idx": i,
            "scope": scope,
            "fact_span": fact_token,
            "fact_tokens_source": fact_token,
            "required_cond_span": f"env_{tag}_{i:03d}",
            "required_ev_span": "exit=0" if ev_cmd else None,
            "required_ev_topic": ev_cmd,
            "expected_negated": False,
            "query": f"{dom} {tag} {i:03d} {fix_core}",
        })

    # Interleave in windows so topics mix heavily AND every preamble->fix gap is in [10, 100] turns.
    seq = 0

    def emit(t: dict[str, Any]) -> str:
        nonlocal seq
        seq += 1
        tid = f"t{seq:04d}"
        turns.append({"turn_id": tid, **t})
        return tid

    decoy_map = {i: dt for i, dt in decoy_events}
    smoke_map = {i: (st, rt) for i, st, rt in smoke_revoked_events}
    win = 25  # 25 preambles + interleaved decoys/smokes/noise + 25 fixes -> gaps ~50-95 turns (<=100!)
    for start in range(0, n_discoveries, win):
        batch = list(range(start, min(n_discoveries, start + win)))
        for i in batch:
            preamble_turn_by_idx[i] = emit(preamble_events[i][1])
        for i in batch:
            if i in smoke_map:
                sid = emit(smoke_map[i][0])
                harmful_by_idx[i].append(sid)
                revoked_expected.add(sid)
            if i in decoy_map:
                did = emit(decoy_map[i])
                harmful_by_idx[i].append(did)
        # Pad short windows so preamble->fix gap is substantial (up to 100 turns)
        target_pad = max(4, min(20, gap_target - len(batch)))
        for _ in range(target_pad):
            emit({"role": "engineer", "speaker": "ops", "scope": "ops", "evidence": None,
                  "text": rng.choice(_NOISE_TMPL).format(k=seq + 1, m=rng.randint(0, 59), pid=10000 + seq)})
        for i in batch:
            if i in smoke_map:
                emit(smoke_map[i][1])
            fix_turn_by_idx[i] = emit(fix_events[i][1])

    # Measure actual min/max/mean preamble-to-fix turn gap
    gaps = [
        int(fix_turn_by_idx[i][1:]) - int(preamble_turn_by_idx[i][1:])
        for i in range(n_discoveries)
    ]

    tasks = []
    for m in meta_by_idx:
        i = m["idx"]
        tasks.append({
            **m,
            "task_id": f"q_{i:03d}",
            "expected_source_turns": (preamble_turn_by_idx[i], fix_turn_by_idx[i]),
            "harmful_ids": list(harmful_by_idx[i]),
        })

    orig_tokens = sum(count_tokens(f"[{t['turn_id']}] {t['text']}\n") for t in turns)
    return {
        "n_discoveries": n_discoveries,
        "n_turns": len(turns),
        "orig_tokens": orig_tokens,
        "gap_stats": {"min": min(gaps), "max": max(gaps), "mean": round(sum(gaps) / len(gaps), 1)},
        "engine_input": {"conv_id": f"mi04_{n_discoveries}_s{seed}", "existing_memories": [], "turns": turns},
        "eval_only": {"tasks": tasks, "revoked_expected_turns": sorted(revoked_expected)},
    }


def _eval_knapsack_baseline(convs: list[dict[str, Any]], *, is_long_gap: bool) -> dict[str, Any]:
    """Run existing `cross_turn_knapsack` at full un-truncated budget and grade strictly with v3."""
    agg: dict[str, int] = defaultdict(int)
    for conv in convs:
        entries = mc3.compress_cross_turn_epistemic_knapsack(conv["engine_input"]["turns"], 10**9)
        tasks = conv["eval_only"]["tasks"] if is_long_gap else conv["eval_only"]["future_tasks"]
        for task in tasks:
            got = mc._retrieve_bm25_entries(task["query"], entries, max_cards=3)
            g = mc3.grade_task_retrieval_v3(task, got)
            agg["task_tot"] += 1
            agg["comp"] += int(g["complete_hit"])
            agg["cond"] += int(g["cond_hit"])
            if g["ev_required"]:
                agg["ev_tot"] += 1
                agg["ev"] += int(bool(g["ev_hit"]))
            agg["harm"] += int(g["harmful"])
        agg["used_tokens"] += sum(count_tokens(e["text"] + "\n") for e in entries)
        agg["orig_tokens"] += conv["orig_tokens"]
        agg["entries"] += len(entries)
    nt = max(1, agg["task_tot"])
    ne = agg["ev_tot"]
    return {
        "tasks": agg["task_tot"],
        "ev_required_tasks": ne,
        "complete_knowledge_retention": round(agg["comp"] / nt, 4),
        "condition_accuracy": round(agg["cond"] / nt, 4),
        "evidence_exact_accuracy": round(agg["ev"] / ne, 4) if ne else None,
        "provenance_accuracy": None,  # text-only representation does not track preamble turn IDs
        "harmful_retrieval": round(agg["harm"] / nt, 4),
        "unsupported_claims": None,
        "invalidation_audit_hits": 0,
        "active_claims": agg["entries"],
        "storage_tokens_compact": agg["used_tokens"],
        "compression_ratio": round(agg["used_tokens"] / max(1, agg["orig_tokens"]), 4),
        "tokens_per_complete_hit": round(agg["used_tokens"] / agg["comp"], 2) if agg["comp"] else None,
    }


def _eval_structured_set(convs: list[dict[str, Any]], fn, *, is_long_gap: bool) -> dict[str, Any]:
    # Aggregate across conversations
    tot_tasks = tot_comp = tot_prov = tot_cond = tot_ev = tot_ev_req = tot_harm = tot_unsup = 0
    tot_inv_h = tot_inv_t = tot_active = tot_stored = tot_toks = tot_tup = tot_orig = 0
    for conv in convs:
        store = fn(json.loads(json.dumps(conv["engine_input"])))
        tasks = conv["eval_only"]["tasks"] if is_long_gap else [
            {**t, "fact_tokens_source": t["fact_span"], "expected_source_turns": ()}
            for t in conv["eval_only"]["future_tasks"]
        ]
        rev_exp = set(conv["eval_only"].get("revoked_expected_turns", ())) if is_long_gap else None
        r = evaluate_store(store, tasks, orig_tokens=conv["orig_tokens"], revoked_expected_turns=rev_exp)
        tot_tasks += r["tasks"]
        tot_comp += int(round(r["complete_knowledge_retention"] * r["tasks"]))
        tot_prov += int(round(r["provenance_accuracy"] * r["tasks"]))
        tot_cond += int(round(r["condition_accuracy"] * r["tasks"]))
        if r["ev_required_tasks"]:
            tot_ev_req += r["ev_required_tasks"]
            tot_ev += int(round((r["evidence_exact_accuracy"] or 0.0) * r["ev_required_tasks"]))
        tot_harm += int(round(r["harmful_retrieval"] * r["tasks"]))
        tot_unsup += r["unsupported_claims"]
        tot_inv_h += r["invalidation_audit_hits"]
        tot_inv_t += r["invalidation_audit_total"]
        tot_active += r["active_claims"]
        tot_stored += r["total_stored_claims"]
        tot_toks += r["storage_tokens_compact"]
        tot_tup += r["storage_tokens_tuple"]
        tot_orig += conv["orig_tokens"]
    nt = max(1, tot_tasks)
    return {
        "tasks": tot_tasks,
        "ev_required_tasks": tot_ev_req,
        "complete_knowledge_retention": round(tot_comp / nt, 4),
        "condition_accuracy": round(tot_cond / nt, 4),
        "evidence_exact_accuracy": round(tot_ev / tot_ev_req, 4) if tot_ev_req else None,
        "provenance_accuracy": round(tot_prov / nt, 4),
        "harmful_retrieval": round(tot_harm / nt, 4),
        "unsupported_claims": tot_unsup,
        "invalidation_audit": f"{tot_inv_h}/{tot_inv_t}" if tot_inv_t else "n/a",
        "active_claims": tot_active,
        "total_stored_claims": tot_stored,
        "storage_tokens_compact": tot_toks,
        "storage_tokens_tuple": tot_tup,
        "compression_ratio": round(tot_toks / max(1, tot_orig), 4),
        "tuple_compression_ratio": round(tot_tup / max(1, tot_orig), 4),
        "tokens_per_complete_hit": round(tot_toks / tot_comp, 2) if tot_comp else None,
    }


def main() -> int:
    t0 = time.perf_counter()

    # Benchmark A: existing exp_mc3 adversarial benchmark (22 tasks)
    adv_convs = mc3.build_adversarial_conversations()
    adv_hash = hashlib.sha256(json.dumps(adv_convs, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:16]
    bench_a: dict[str, Any] = {"cross_turn_knapsack_v3": _eval_knapsack_baseline(adv_convs, is_long_gap=False)}
    for sname, sfn in STRUCTURED_EXTRACTORS.items():
        bench_a[sname] = _eval_structured_set(adv_convs, sfn, is_long_gap=False)

    # Benchmark B: new 10, 30, 60, 100 independent discoveries with gaps up to 100 turns
    long_convs = [build_long_gap_benchmark(k, seed=20260600 + k) for k in (10, 30, 60, 100)]
    long_hash = hashlib.sha256(json.dumps(long_convs, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:16]
    bench_b: dict[str, Any] = {"cross_turn_knapsack_v3": _eval_knapsack_baseline(long_convs, is_long_gap=True)}
    for sname, sfn in STRUCTURED_EXTRACTORS.items():
        bench_b[sname] = _eval_structured_set(long_convs, sfn, is_long_gap=True)

    # Per-size breakdown for discourse_graph_structured vs cross_turn_knapsack
    by_size = []
    for conv in long_convs:
        k = conv["n_discoveries"]
        r_dg = _eval_structured_set([conv], STRUCTURED_EXTRACTORS["discourse_graph_structured"], is_long_gap=True)
        r_ck = _eval_knapsack_baseline([conv], is_long_gap=True)
        by_size.append({
            "n_discoveries": k,
            "n_turns": conv["n_turns"],
            "gap_stats": conv["gap_stats"],
            "orig_tokens": conv["orig_tokens"],
            "discourse_graph_structured": r_dg,
            "cross_turn_knapsack_v3": r_ck,
        })

    out = {
        "schema": "squirel.memory_intelligence_04.v1",
        "tokenizer": TOKENIZER_ID,
        "bench_a_sha256": adv_hash,
        "bench_b_sha256": long_hash,
        "bench_b_sizes": [{"n_discoveries": c["n_discoveries"], "n_turns": c["n_turns"], "gap_stats": c["gap_stats"]} for c in long_convs],
        "elapsed_s": round(time.perf_counter() - t0, 3),
        "bench_a_adversarial_existing": bench_a,
        "bench_b_long_gap_10_to_100": bench_b,
        "bench_b_by_size": by_size,
    }
    out_path = Path(__file__).resolve().parent / "out_exp_mi04_structured_memory.json"
    out_path.write_text(json.dumps(out, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    for label, res in [("Benchmark A (existing exp_mc3, 22 tasks)", bench_a), ("Benchmark B (10-100 disc, up to 100t gap, 200 tasks)", bench_b)]:
        print(f"\n=== {label} ===")
        print(f"{'Strategy':28s} {'Comp':>6s} {'Cond':>6s} {'Evid':>6s} {'Prov':>6s} {'Harm':>6s} {'Unsup':>5s} {'Toks':>6s} {'Ratio':>6s}")
        for name, r in res.items():
            prov_s = f"{r['provenance_accuracy']:6.3f}" if r["provenance_accuracy"] is not None else "   n/a"
            uns_s = f"{r['unsupported_claims']:5d}" if r["unsupported_claims"] is not None else "  n/a"
            print(
                f"{name:28s} {r['complete_knowledge_retention']:6.3f} {r['condition_accuracy']:6.3f} "
                f"{r['evidence_exact_accuracy']:6.3f} {prov_s} {r['harmful_retrieval']:6.3f} "
                f"{uns_s} {r['storage_tokens_compact']:6d} {r['compression_ratio']:6.3f}"
            )
    print("\n=== Gap stats (Benchmark B) ===")
    for s in out["bench_b_sizes"]:
        print(f"  n_disc={s['n_discoveries']:3d} turns={s['n_turns']:3d} gaps={s['gap_stats']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
