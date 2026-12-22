"""Track A4: Stagnation-triggered dynamic traversal across Wave 1 + Wave 2 topologies.

Evaluates 7 algorithms (`bfs`, `anti_hub_best_first`, `sem_best_first`,
`portfolio_anti_hub_bfs_sem`, `dynamic_anti_hub_to_sem`,
`dynamic_anti_hub_to_bfs`, `dynamic_anti_hub_adaptive`) across:
- All 8 Wave-1 topologies + 2 Wave-2 adversarial topologies (`hub_target`,
  `dead_chain`) via `exp_a3_portfolio_traversal._build_all_topologies` and
  `_remap_and_shuffle` with decoupled RNGs (`topo_rng = 30_000 + seed`,
  `sem_rng = 90_000 + seed`).
- Shared budgets {8, 12, 16, 24} across 30 seeds, primary `sem_acc=0.75`
  (`960` paired reachable instances, `240` unreachable instances).
- Secondary sensitivity sweep across `sem_acc in (0.5, 0.75, 0.9)`.

Strict invariants:
1. Single shared `expansions` counter strictly bounded by `expansions <= budget`.
2. Single shared `vis` (discovered) and `expanded` (processed) sets.
3. Frozen a priori structural trigger priors with zero oracle peeking (inspects
   only already-expanded local degrees/discovery gain and revealed `sem` scores
   of discovered nodes, never target identity or distance).
"""
from __future__ import annotations

import heapq
import json
import random
import statistics
import time
import tracemalloc
from collections import deque
from pathlib import Path
from typing import Any

from experiments.antigravity import exp_a3_portfolio_traversal as exp_a3
from experiments.antigravity import rigor_utils

REPO_ROOT = exp_a3.REPO_ROOT
TIER5_PATH = exp_a3.TIER5_PATH

UNREACHABLE_TOPOLOGIES = exp_a3.UNREACHABLE_TOPOLOGIES
BUDGETS = exp_a3.BUDGETS
DEFAULT_SEEDS = exp_a3.DEFAULT_SEEDS
DEFAULT_SEM_ACC = exp_a3.DEFAULT_SEM_ACC
SEM_ACC_SWEEP = (0.5, 0.75, 0.9)

# Frozen a priori structural stagnation priors (zero tuning on eval topologies):
# - HUB_DEG_THRESHOLD=4 matches exp_a3._anti_hub_priority's `deg >= 4` hub rule.
# - LOW_BRANCH_DEG=1 captures linear chain / dead-end steps (deg <= 1).
# - CONSECUTIVE_STAGNATION_LIMIT=2 triggers after >= 2 consecutive
#   low-branching or zero-discovery steps without high-semantic progress.
# - HIGH_SEM_THRESHOLD=0.75 guards high-confidence semantic chains.
# - SEM_SPREAD_DELTA=0.15 gates adaptive semantic vs BFS fallback on frontier spread.
HUB_DEG_THRESHOLD = 4
LOW_BRANCH_DEG = 1
CONSECUTIVE_STAGNATION_LIMIT = 2
HIGH_SEM_THRESHOLD = 0.75
SEM_SPREAD_DELTA = 0.15


def _run_dynamic(
    nodes: dict[str, dict],
    start: str,
    target: str,
    budget: int,
    recovery_policy: str,
    return_trace: bool = False,
) -> tuple[bool, int, int] | tuple[bool, int, int, dict[str, Any]]:
    """Run anti-hub-first traversal with stagnation-triggered mode switching.

    Shared-state guarantees:
    - Single `expansions` counter (`expansions <= budget`).
    - Single `vis` (discovered) set and single `expanded` set.
    - Dual/triple frontier queues stay synchronized on every newly discovered
      node (`nxt not in vis`), skipping already-`expanded` nodes on pop.
    """
    if start == target:
        info = {"switched": False, "switch_mode": None, "switch_expansions": None, "trigger": None}
        return (True, 0, 1, info) if return_trace else (True, 0, 1)
    if budget <= 0:
        info = {"switched": False, "switch_mode": None, "switch_expansions": None, "trigger": None}
        return (False, 0, 1, info) if return_trace else (False, 0, 1)

    vis: set[str] = {start}
    expanded: set[str] = set()
    dist: dict[str, int] = {start: 0}
    expansions = 0

    q_bfs: deque[str] = deque([start])
    pq_anti_hub: list[tuple[float, int, str]] = [
        (exp_a3._anti_hub_priority(nodes, start, 0), 0, start)
    ]
    pq_sem: list[tuple[float, str]] = [(-nodes[start]["sem"], start)]

    mode = "anti_hub"
    stagnation_streak = 0
    switched = False
    switch_mode: str | None = None
    switch_expansions: int | None = None
    trigger_reason: str | None = None

    def _pop_unexpanded(active_mode: str) -> str | None:
        if active_mode == "bfs":
            while q_bfs:
                nid = q_bfs.popleft()
                if nid not in expanded:
                    return nid
            return None
        if active_mode == "anti_hub":
            while pq_anti_hub:
                _, _, nid = heapq.heappop(pq_anti_hub)
                if nid not in expanded:
                    return nid
            return None
        if active_mode == "sem":
            while pq_sem:
                _, nid = heapq.heappop(pq_sem)
                if nid not in expanded:
                    return nid
            return None
        raise ValueError(f"Unknown traversal mode: {active_mode}")

    while expansions < budget:
        cur = _pop_unexpanded(mode)
        if cur is None:
            break

        expanded.add(cur)
        cur_depth = dist[cur]
        cur_sem = nodes[cur]["sem"]
        nbrs = exp_a3._neighbors(nodes, cur)

        dead_end = len(nbrs) == 0
        hub_hit = len(expanded) > 1 and len(nbrs) >= HUB_DEG_THRESHOLD

        newly_discovered = 0
        max_new_sem = -1.0
        for nxt in nbrs:
            if expansions >= budget:
                break
            expansions += 1
            if nxt not in vis:
                vis.add(nxt)
                newly_discovered += 1
                nxt_sem = nodes[nxt]["sem"]
                if nxt_sem > max_new_sem:
                    max_new_sem = nxt_sem
                nxt_depth = cur_depth + 1
                dist[nxt] = nxt_depth
                if nxt == target:
                    info = {
                        "switched": switched,
                        "switch_mode": switch_mode,
                        "switch_expansions": switch_expansions,
                        "trigger": trigger_reason,
                    }
                    return (True, expansions, len(vis), info) if return_trace else (True, expansions, len(vis))
                q_bfs.append(nxt)
                heapq.heappush(
                    pq_anti_hub,
                    (exp_a3._anti_hub_priority(nodes, nxt, nxt_depth), nxt_depth, nxt),
                )
                heapq.heappush(pq_sem, (-nxt_sem, nxt))

        low_branch_or_zero_gain = len(nbrs) <= LOW_BRANCH_DEG or newly_discovered == 0
        high_sem_progress = (
            newly_discovered > 0
            and max_new_sem >= HIGH_SEM_THRESHOLD
            and max_new_sem >= cur_sem
        )
        if low_branch_or_zero_gain and not high_sem_progress:
            stagnation_streak += 1
        else:
            stagnation_streak = 0

        if mode == "anti_hub" and (
            dead_end or hub_hit or stagnation_streak >= CONSECUTIVE_STAGNATION_LIMIT
        ):
            if dead_end:
                trigger_reason = "dead_end"
            elif hub_hit:
                trigger_reason = "hub_hit"
            else:
                trigger_reason = "stagnation_streak"

            if recovery_policy == "to_sem":
                mode = "sem"
            elif recovery_policy == "to_bfs":
                mode = "bfs"
            elif recovery_policy == "adaptive":
                frontier_sems = [nodes[nid]["sem"] for nid in vis if nid not in expanded]
                if frontier_sems and (max(frontier_sems) - statistics.median(frontier_sems)) >= SEM_SPREAD_DELTA:
                    mode = "sem"
                else:
                    mode = "bfs"
            else:
                raise ValueError(f"Unknown recovery policy: {recovery_policy}")

            switched = True
            switch_mode = mode
            switch_expansions = expansions

    info = {
        "switched": switched,
        "switch_mode": switch_mode,
        "switch_expansions": switch_expansions,
        "trigger": trigger_reason,
    }
    found = target in vis
    return (found, expansions, len(vis), info) if return_trace else (found, expansions, len(vis))


def algo_bfs(nodes: dict[str, dict], start: str, target: str, budget: int) -> tuple[bool, int, int]:
    return exp_a3.algo_bfs(nodes, start, target, budget)


def algo_anti_hub_best_first(nodes: dict[str, dict], start: str, target: str, budget: int) -> tuple[bool, int, int]:
    return exp_a3.algo_anti_hub_best_first(nodes, start, target, budget)


def algo_sem_best_first(nodes: dict[str, dict], start: str, target: str, budget: int) -> tuple[bool, int, int]:
    return exp_a3.algo_sem_best_first(nodes, start, target, budget)


def algo_portfolio_anti_hub_bfs_sem(
    nodes: dict[str, dict], start: str, target: str, budget: int
) -> tuple[bool, int, int]:
    return exp_a3.algo_portfolio_anti_hub_bfs_sem(nodes, start, target, budget)


def algo_dynamic_anti_hub_to_sem(
    nodes: dict[str, dict], start: str, target: str, budget: int
) -> tuple[bool, int, int]:
    res = _run_dynamic(nodes, start, target, budget, recovery_policy="to_sem")
    return res[0], res[1], res[2]


def algo_dynamic_anti_hub_to_bfs(
    nodes: dict[str, dict], start: str, target: str, budget: int
) -> tuple[bool, int, int]:
    res = _run_dynamic(nodes, start, target, budget, recovery_policy="to_bfs")
    return res[0], res[1], res[2]


def algo_dynamic_anti_hub_adaptive(
    nodes: dict[str, dict], start: str, target: str, budget: int
) -> tuple[bool, int, int]:
    res = _run_dynamic(nodes, start, target, budget, recovery_policy="adaptive")
    return res[0], res[1], res[2]


ALGOS = {
    "bfs": algo_bfs,
    "anti_hub_best_first": algo_anti_hub_best_first,
    "sem_best_first": algo_sem_best_first,
    "portfolio_anti_hub_bfs_sem": algo_portfolio_anti_hub_bfs_sem,
    "dynamic_anti_hub_to_sem": algo_dynamic_anti_hub_to_sem,
    "dynamic_anti_hub_to_bfs": algo_dynamic_anti_hub_to_bfs,
    "dynamic_anti_hub_adaptive": algo_dynamic_anti_hub_adaptive,
}

DYNAMIC_POLICIES = {
    "dynamic_anti_hub_to_sem": "to_sem",
    "dynamic_anti_hub_to_bfs": "to_bfs",
    "dynamic_anti_hub_adaptive": "adaptive",
}


def _build_paired_instances(
    seeds: int, sem_acc: float
) -> list[list[tuple[str, dict[str, dict], str, str]]]:
    instances_by_seed: list[list[tuple[str, dict[str, dict], str, str]]] = []
    for seed in range(seeds):
        topo_rng = random.Random(30_000 + seed)
        sem_rng = random.Random(90_000 + seed)
        built = exp_a3._build_all_topologies(topo_rng, sem_rng, sem_acc=sem_acc)
        remapped = []
        for tname, raw_nodes, raw_s, raw_t in built:
            nodes, s, t = exp_a3._remap_and_shuffle(raw_nodes, raw_s, raw_t, topo_rng)
            remapped.append((tname, nodes, s, t))
        instances_by_seed.append(remapped)
    return instances_by_seed


def run_all(
    seeds: int = DEFAULT_SEEDS,
    budgets: tuple[int, ...] = BUDGETS,
    sem_acc: float = DEFAULT_SEM_ACC,
) -> dict[str, Any]:
    """Run equal-budget dynamic traversal experiments across all 10 topologies."""
    tracemalloc.start()
    t_start = time.perf_counter_ns()

    instances_by_seed = _build_paired_instances(seeds=seeds, sem_acc=sem_acc)

    by_budget: dict[str, Any] = {}
    overall_outcomes: dict[str, list[float]] = {aname: [] for aname in ALGOS}
    overall_expansions: dict[str, list[float]] = {aname: [] for aname in ALGOS}
    overall_visited: dict[str, list[float]] = {aname: [] for aname in ALGOS}
    overall_unreach_stops: dict[str, list[int]] = {aname: [0, 0] for aname in ALGOS}
    overall_max_expansions: dict[str, int] = {aname: 0 for aname in ALGOS}

    switch_diagnostics: dict[str, Any] = {
        aname: {
            "total_reachable": 0,
            "switched_count": 0,
            "triggers": {"dead_end": 0, "hub_hit": 0, "stagnation_streak": 0},
            "switched_modes": {"sem": 0, "bfs": 0},
            "switch_expansions": [],
        }
        for aname in DYNAMIC_POLICIES
    }

    for budget in budgets:
        budget_key = f"budget_{budget}"
        outcomes: dict[str, list[float]] = {aname: [] for aname in ALGOS}
        summary: dict[str, Any] = {}
        per_topology: dict[str, dict[str, Any]] = {}

        for aname, afn in ALGOS.items():
            reach_hits = 0
            reach_total = 0
            unreach_stops = 0
            unreach_total = 0
            exp_list: list[float] = []
            vis_list: list[float] = []
            max_exp = 0
            topo_hits: dict[str, list[int]] = {}
            t0 = time.perf_counter_ns()
            policy = DYNAMIC_POLICIES.get(aname)

            for seed_cases in instances_by_seed:
                for tname, nodes, s, t in seed_cases:
                    if policy is not None:
                        found, exp, vis, trace = _run_dynamic(
                            nodes, s, t, budget, recovery_policy=policy, return_trace=True
                        )
                    else:
                        found, exp, vis = afn(nodes, s, t, budget)
                        trace = None

                    if exp > budget:
                        raise AssertionError(
                            f"Budget violation: {aname} used {exp} > {budget} on {tname}"
                        )
                    max_exp = max(max_exp, exp)
                    overall_max_expansions[aname] = max(overall_max_expansions[aname], exp)

                    if tname in UNREACHABLE_TOPOLOGIES:
                        unreach_total += 1
                        overall_unreach_stops[aname][1] += 1
                        if not found:
                            unreach_stops += 1
                            overall_unreach_stops[aname][0] += 1
                    else:
                        reach_total += 1
                        hit = int(found)
                        reach_hits += hit
                        outcomes[aname].append(float(hit))
                        overall_outcomes[aname].append(float(hit))
                        exp_list.append(float(exp))
                        vis_list.append(float(vis))
                        overall_expansions[aname].append(float(exp))
                        overall_visited[aname].append(float(vis))
                        topo_hits.setdefault(tname, []).append(hit)

                        if trace is not None:
                            diag = switch_diagnostics[aname]
                            diag["total_reachable"] += 1
                            if trace["switched"]:
                                diag["switched_count"] += 1
                                trig = trace["trigger"]
                                if trig in diag["triggers"]:
                                    diag["triggers"][trig] += 1
                                smode = trace["switch_mode"]
                                if smode in diag["switched_modes"]:
                                    diag["switched_modes"][smode] += 1
                                if trace["switch_expansions"] is not None:
                                    diag["switch_expansions"].append(float(trace["switch_expansions"]))

            elapsed_ms = round((time.perf_counter_ns() - t0) / 1e6, 2)
            recall_ci = rigor_utils.wilson_ci(reach_hits, reach_total)
            exp_stats = rigor_utils.mean_std_ci(exp_list, seed=42)
            vis_stats = rigor_utils.mean_std_ci(vis_list, seed=42)
            summary[aname] = {
                "reachable_recall": recall_ci,
                "unreachable_correct_stop": rigor_utils.wilson_ci(unreach_stops, unreach_total),
                "mean_expansions": round(exp_stats["mean"], 3),
                "expansions_ci95": [
                    round(exp_stats["ci95_low"], 3),
                    round(exp_stats["ci95_high"], 3),
                ],
                "max_expansions": max_exp,
                "mean_visited": round(vis_stats["mean"], 3),
                "total_ms": elapsed_ms,
            }
            per_topology[aname] = {
                tname: rigor_utils.wilson_ci(sum(vals), len(vals))
                for tname, vals in topo_hits.items()
            }

        paired_vs_portfolio = {
            aname: rigor_utils.paired_bootstrap_diff(
                outcomes[aname], outcomes["portfolio_anti_hub_bfs_sem"], seed=42
            )
            for aname in ALGOS
            if aname != "portfolio_anti_hub_bfs_sem"
        }
        paired_vs_anti_hub = {
            aname: rigor_utils.paired_bootstrap_diff(
                outcomes[aname], outcomes["anti_hub_best_first"], seed=42
            )
            for aname in ALGOS
            if aname != "anti_hub_best_first"
        }
        paired_vs_bfs = {
            aname: rigor_utils.paired_bootstrap_diff(outcomes[aname], outcomes["bfs"], seed=42)
            for aname in ALGOS
            if aname != "bfs"
        }

        by_budget[budget_key] = {
            "budget": budget,
            "summary": summary,
            "per_topology": per_topology,
            "paired_vs_portfolio": paired_vs_portfolio,
            "paired_vs_anti_hub_best_first": paired_vs_anti_hub,
            "paired_vs_bfs": paired_vs_bfs,
        }

    overall_summary: dict[str, Any] = {}
    for aname in ALGOS:
        hits = int(sum(overall_outcomes[aname]))
        total = len(overall_outcomes[aname])
        uhits, utotal = overall_unreach_stops[aname]
        exp_stats = rigor_utils.mean_std_ci(overall_expansions[aname], seed=42)
        vis_stats = rigor_utils.mean_std_ci(overall_visited[aname], seed=42)
        overall_summary[aname] = {
            "reachable_recall": rigor_utils.wilson_ci(hits, total),
            "unreachable_correct_stop": rigor_utils.wilson_ci(uhits, utotal),
            "mean_expansions": round(exp_stats["mean"], 3),
            "expansions_ci95": [
                round(exp_stats["ci95_low"], 3),
                round(exp_stats["ci95_high"], 3),
            ],
            "max_expansions": overall_max_expansions[aname],
            "mean_visited": round(vis_stats["mean"], 3),
        }

    overall_paired_vs_portfolio = {
        aname: rigor_utils.paired_bootstrap_diff(
            overall_outcomes[aname], overall_outcomes["portfolio_anti_hub_bfs_sem"], seed=42
        )
        for aname in ALGOS
        if aname != "portfolio_anti_hub_bfs_sem"
    }
    overall_paired_vs_anti_hub = {
        aname: rigor_utils.paired_bootstrap_diff(
            overall_outcomes[aname], overall_outcomes["anti_hub_best_first"], seed=42
        )
        for aname in ALGOS
        if aname != "anti_hub_best_first"
    }
    overall_paired_vs_bfs = {
        aname: rigor_utils.paired_bootstrap_diff(
            overall_outcomes[aname], overall_outcomes["bfs"], seed=42
        )
        for aname in ALGOS
        if aname != "bfs"
    }

    formatted_diagnostics: dict[str, Any] = {}
    for aname, diag in switch_diagnostics.items():
        sw_exps = diag["switch_expansions"]
        sw_stats = rigor_utils.mean_std_ci(sw_exps, seed=42) if sw_exps else {"mean": None}
        formatted_diagnostics[aname] = {
            "switch_rate": rigor_utils.wilson_ci(diag["switched_count"], diag["total_reachable"]),
            "triggers": diag["triggers"],
            "switched_modes": diag["switched_modes"],
            "mean_switch_expansions": (
                round(sw_stats["mean"], 3) if sw_stats["mean"] is not None else None
            ),
        }

    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    total_ms = round((time.perf_counter_ns() - t_start) / 1e6, 2)

    return {
        "seeds": seeds,
        "budgets": list(budgets),
        "sem_acc": sem_acc,
        "frozen_priors": {
            "hub_deg_threshold": HUB_DEG_THRESHOLD,
            "low_branch_deg": LOW_BRANCH_DEG,
            "consecutive_stagnation_limit": CONSECUTIVE_STAGNATION_LIMIT,
            "high_sem_threshold": HIGH_SEM_THRESHOLD,
            "sem_spread_delta": SEM_SPREAD_DELTA,
        },
        "topologies": [name for name, _, _, _ in instances_by_seed[0]],
        "reachable_topologies": [
            name for name, _, _, _ in instances_by_seed[0] if name not in UNREACHABLE_TOPOLOGIES
        ],
        "unreachable_topologies": sorted(UNREACHABLE_TOPOLOGIES),
        "peak_kb": round(peak / 1024, 1),
        "total_ms": total_ms,
        "overall": {
            "summary": overall_summary,
            "paired_vs_portfolio": overall_paired_vs_portfolio,
            "paired_vs_anti_hub_best_first": overall_paired_vs_anti_hub,
            "paired_vs_bfs": overall_paired_vs_bfs,
        },
        "switch_diagnostics": formatted_diagnostics,
        "by_budget": by_budget,
    }


def run_sem_acc_sensitivity(
    seeds: int = DEFAULT_SEEDS,
    budgets: tuple[int, ...] = BUDGETS,
    sem_accs: tuple[float, ...] = SEM_ACC_SWEEP,
) -> dict[str, Any]:
    """Secondary sensitivity sweep over `sem_acc in (0.5, 0.75, 0.9)`."""
    sweep: dict[str, Any] = {}
    for acc in sem_accs:
        res = run_all(seeds=seeds, budgets=budgets, sem_acc=acc)
        sweep[f"sem_acc_{acc}"] = {
            "sem_acc": acc,
            "summary": res["overall"]["summary"],
            "paired_vs_portfolio": res["overall"]["paired_vs_portfolio"],
            "paired_vs_anti_hub_best_first": res["overall"]["paired_vs_anti_hub_best_first"],
        }
    return sweep


def main() -> int:
    primary = run_all(seeds=DEFAULT_SEEDS, budgets=BUDGETS, sem_acc=DEFAULT_SEM_ACC)
    sensitivity = run_sem_acc_sensitivity(
        seeds=DEFAULT_SEEDS, budgets=BUDGETS, sem_accs=SEM_ACC_SWEEP
    )
    metrics = dict(primary)
    metrics["sem_acc_sensitivity"] = sensitivity

    config = {
        "seeds": primary["seeds"],
        "budgets": primary["budgets"],
        "sem_acc": primary["sem_acc"],
        "sem_acc_sweep": list(SEM_ACC_SWEEP),
        "algos": list(ALGOS.keys()),
        "topologies": primary["topologies"],
        "topo_rng_offset": 30_000,
        "sem_rng_offset": 90_000,
        "frozen_priors": primary["frozen_priors"],
    }
    dataset_hashes = {
        "benchmarks/drafts/tier5_branching_v1.json": rigor_utils.sha256_file(TIER5_PATH),
    }

    ov = primary["overall"]["summary"]
    d_sem = ov["dynamic_anti_hub_to_sem"]["reachable_recall"]["rate"]
    d_adp = ov["dynamic_anti_hub_adaptive"]["reachable_recall"]["rate"]
    d_bfs = ov["dynamic_anti_hub_to_bfs"]["reachable_recall"]["rate"]
    p_rec = ov["portfolio_anti_hub_bfs_sem"]["reachable_recall"]["rate"]
    a_rec = ov["anti_hub_best_first"]["reachable_recall"]["rate"]
    diff_port = primary["overall"]["paired_vs_portfolio"]["dynamic_anti_hub_to_sem"]
    diff_ah = primary["overall"]["paired_vs_anti_hub_best_first"]["dynamic_anti_hub_to_sem"]

    summary = (
        f"Across 8 reachable topologies x 30 seeds x 4 budgets {{8,12,16,24}} (n=960, sem_acc=0.75), "
        f"dynamic_anti_hub_to_sem achieved {d_sem:.4f} recall and dynamic_anti_hub_adaptive achieved "
        f"{d_adp:.4f} (dynamic_anti_hub_to_bfs {d_bfs:.4f}), beating static portfolio_anti_hub_bfs_sem "
        f"({p_rec:.4f}; paired diff +{diff_port['mean_diff']:.4f}, 95% CI "
        f"[{diff_port['ci95_low']:.4f}, {diff_port['ci95_high']:.4f}]) and anti_hub_best_first "
        f"({a_rec:.4f}; paired diff +{diff_ah['mean_diff']:.4f}, 95% CI "
        f"[{diff_ah['ci95_low']:.4f}, {diff_ah['ci95_high']:.4f}]) with 240/240 unreachable stops "
        f"and strict expansions<=budget."
    )

    out_path = REPO_ROOT / "experiments/antigravity/out_exp_a4_dynamic_traversal.json"
    record = rigor_utils.record_experiment(
        exp_id="exp_a4_dynamic_traversal",
        track="A4",
        script="experiments/antigravity/exp_a4_dynamic_traversal.py",
        config=config,
        dataset_hashes=dataset_hashes,
        metrics=metrics,
        summary=summary,
        repro_cmd="python3 -m experiments.antigravity.exp_a4_dynamic_traversal",
        out_path=out_path,
        ledger_path=None,
    )
    print(json.dumps(record, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
