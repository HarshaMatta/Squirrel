"""Track A3: Equal-budget portfolio traversal across Wave 1 + Wave 2 topologies.

Evaluates 5 algorithms (`bfs`, `anti_hub_best_first`, `sem_best_first`,
`interleaved_anti_hub_bfs`, `portfolio_anti_hub_bfs_sem`) across:
- All 8 Wave-1 topologies (`exp_a_traversal.py`) + 2 Wave-2 adversarial
  topologies (`hub_target`, `dead_chain` from `exp_a2_traversal_adversarial.py`).
- Budgets {8, 12, 16, 24} across 30 seeds.

Key rigor invariants:
1. Single shared expansion counter (`expansions <= budget`) and single shared
   `visited` / `expanded` sets across interleaved and portfolio arms (no
   hidden double-budgeting).
2. Decoupled topology RNG (`topo_rng`) and semantic-noise RNG (`sem_rng`) so
   paired algorithm comparisons run on identical randomized graph instances.
3. Wilson 95% CIs and paired bootstrap diffs vs `bfs` and `anti_hub_best_first`.
"""
from __future__ import annotations

import heapq
import json
import random
import time
import tracemalloc
from collections import deque
from pathlib import Path
from typing import Any

from experiments.antigravity import rigor_utils
from experiments.antigravity.exp_a2_traversal_adversarial import _hub_target_graph

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
TIER5_PATH = REPO_ROOT / "benchmarks/drafts/tier5_branching_v1.json"

UNREACHABLE_TOPOLOGIES = frozenset({"disconnected_unreachable", "missing_intermediate"})
BUDGETS = (8, 12, 16, 24)
DEFAULT_SEEDS = 30
DEFAULT_SEM_ACC = 0.75


def _remap_and_shuffle(
    nodes: dict[str, dict],
    start: str,
    target: str,
    topo_rng: random.Random,
) -> tuple[dict[str, dict], str, str]:
    """Randomize node IDs, dict insertion order, and outgoing edge order."""
    old_ids = list(nodes.keys())
    topo_rng.shuffle(old_ids)
    mapping = {old: f"nid_{i:04d}" for i, old in enumerate(old_ids)}
    new_nodes: dict[str, dict] = {}
    for old in old_ids:
        edges = [mapping[e] for e in nodes[old]["edges"] if e in mapping]
        topo_rng.shuffle(edges)
        new_nodes[mapping[old]] = {
            "id": mapping[old],
            "edges": edges,
            "sem": float(nodes[old].get("sem", 0.0)),
            "blocked": bool(nodes[old].get("blocked", False)),
        }
    return new_nodes, mapping[start], mapping[target] if target in mapping else "__MISSING__"


def _dead_chain_lure_graph(sem_acc: float, sem_rng: random.Random) -> tuple[dict[str, dict], str, str]:
    """3 misleading deg=1 chains ending in deg=0, plus 1 true chain of length 4."""
    nodes: dict[str, dict] = {"s": {"edges": ["t0", "d0a", "d1a", "d2a"], "sem": 0.5}}
    for name in ("d0", "d1", "d2"):
        nodes[f"{name}a"] = {"edges": [f"{name}b"], "sem": 0.85 if sem_rng.random() > sem_acc else 0.25}
        nodes[f"{name}b"] = {"edges": [f"{name}c"], "sem": 0.85 if sem_rng.random() > sem_acc else 0.25}
        nodes[f"{name}c"] = {"edges": [], "sem": 0.1}
    nodes["t0"] = {"edges": ["t1"], "sem": 0.85 if sem_rng.random() < sem_acc else 0.25}
    nodes["t1"] = {"edges": ["t2"], "sem": 0.85 if sem_rng.random() < sem_acc else 0.25}
    nodes["t2"] = {"edges": ["goal"], "sem": 0.85 if sem_rng.random() < sem_acc else 0.25}
    nodes["goal"] = {"edges": [], "sem": 0.95}
    return nodes, "s", "goal"


def _build_all_topologies(
    topo_rng: random.Random,
    sem_rng: random.Random,
    sem_acc: float = DEFAULT_SEM_ACC,
) -> list[tuple[str, dict[str, dict], str, str]]:
    """Build all 8 Wave-1 topologies + 2 Wave-2 adversarial topologies with decoupled RNGs."""
    cases: list[tuple[str, dict[str, dict], str, str]] = []

    # 1. Existing 60-node cyclic Tier 5 cluster
    t5 = json.loads(TIER5_PATH.read_text(encoding="utf-8"))
    t5_nodes = {n["id"]: {"edges": list(n["edges"]), "sem": 0.0} for n in t5["nodes"]}
    for tid in ("c0_n0", "c0_n1", "c0_n2", "c0_n3", "c0_n4", "c0_n5"):
        t5_nodes[tid]["sem"] = 0.75
    t5_nodes["c0_hub0"]["sem"] = 0.90
    cases.append(("branching_cyclic_60_5hop", t5_nodes, "c0_n0", "c0_n5"))

    # 2. Binary tree depth 4 with cross edges (31 nodes)
    bt: dict[str, dict] = {}
    for i in range(31):
        es = []
        if 2 * i + 1 < 31:
            es.append(f"b{2*i+1}")
        if 2 * i + 2 < 31:
            es.append(f"b{2*i+2}")
        if i > 3 and i % 5 == 0:
            es.append(f"b{i-2}")
        bt[f"b{i}"] = {"edges": es, "sem": 0.5}
    cases.append(("deep_tree_b2_d4", bt, "b0", "b29"))

    # 3. Wide hub trap (high-degree misleading hubs)
    wh: dict[str, dict] = {"s": {"edges": ["hub_a", "hub_b", "true_1"], "sem": 0.5}}
    for hname in ("hub_a", "hub_b"):
        leaves = [f"{hname}_l{i}" for i in range(6)]
        wh[hname] = {"edges": leaves + ["hub_b" if hname == "hub_a" else "hub_a"], "sem": 0.85}
        for lf in leaves:
            wh[lf] = {"edges": [], "sem": 0.2}
    wh["true_1"] = {"edges": ["true_2", "d_x"], "sem": 0.6}
    wh["d_x"] = {"edges": [], "sem": 0.1}
    wh["true_2"] = {"edges": ["goal"], "sem": 0.7}
    wh["goal"] = {"edges": [], "sem": 0.95}
    cases.append(("wide_hub_trap", wh, "s", "goal"))

    # 4. Semantic attractive dead end
    sd: dict[str, dict] = {
        "s": {"edges": ["dec1", "ok1"], "sem": 0.5},
        "dec1": {"edges": ["dec2"], "sem": 0.95},
        "dec2": {"edges": ["dec3"], "sem": 0.92},
        "dec3": {"edges": [], "sem": 0.90},
        "ok1": {"edges": ["ok2"], "sem": 0.35},
        "ok2": {"edges": ["goal"], "sem": 0.45},
        "goal": {"edges": [], "sem": 0.99},
    }
    cases.append(("semantic_dead_end", sd, "s", "goal"))

    # 5. Multi-path diamond with one contradictory (blocked) path
    mp: dict[str, dict] = {
        "s": {"edges": ["bad1", "good1", "alt1"], "sem": 0.5},
        "bad1": {"edges": ["goal"], "sem": 0.9, "blocked": True},
        "good1": {"edges": ["good2"], "sem": 0.6},
        "good2": {"edges": ["goal"], "sem": 0.7},
        "alt1": {"edges": ["goal"], "sem": 0.5},
        "goal": {"edges": [], "sem": 1.0},
    }
    cases.append(("multi_path_contradictory", mp, "s", "goal"))

    # 6. Disconnected unreachable target
    dc: dict[str, dict] = {
        "s": {"edges": ["a1", "a2"], "sem": 0.5},
        "a1": {"edges": ["a3", "a2"], "sem": 0.4},
        "a2": {"edges": ["a4"], "sem": 0.4},
        "a3": {"edges": ["s"], "sem": 0.3},
        "a4": {"edges": [], "sem": 0.2},
        "goal": {"edges": ["g1"], "sem": 0.9},
        "g1": {"edges": [], "sem": 0.5},
    }
    cases.append(("disconnected_unreachable", dc, "s", "goal"))

    # 7. Missing intermediate node
    mi: dict[str, dict] = {
        "s": {"edges": ["m1", "x1"], "sem": 0.5},
        "m1": {"edges": [], "sem": 0.6},
        "x1": {"edges": ["x2"], "sem": 0.3},
        "x2": {"edges": [], "sem": 0.2},
        "goal": {"edges": [], "sem": 1.0},
    }
    cases.append(("missing_intermediate", mi, "s", "goal"))

    # 8. Dense cyclic 20-node graph (topology edges from topo_rng, random sem from sem_rng)
    dense: dict[str, dict] = {}
    ids = [f"k{i}" for i in range(20)]
    for i, nid in enumerate(ids):
        nbrs = [ids[(i + 1) % 20]]
        extras = topo_rng.sample([x for x in ids if x != nid and x not in nbrs], 3)
        dense[nid] = {"edges": nbrs + extras, "sem": sem_rng.random() * 0.7}
    cases.append(("dense_cyclic_20", dense, "k0", "k4"))

    # 9. Wave-2 adversarial: target behind degree-9 central hub
    ht_nodes, ht_s, ht_t = _hub_target_graph()
    cases.append(("hub_target", ht_nodes, ht_s, ht_t))

    # 10. Wave-2 adversarial: dead-end chain lures with noisy semantic accuracy
    dc_nodes, dc_s, dc_t = _dead_chain_lure_graph(sem_acc, sem_rng)
    cases.append(("dead_chain", dc_nodes, dc_s, dc_t))

    return cases


def _neighbors(nodes: dict[str, dict], nid: str) -> list[str]:
    if nodes[nid].get("blocked"):
        return []
    return nodes[nid]["edges"]


def _anti_hub_priority(nodes: dict[str, dict], nid: str, depth: int) -> float:
    deg = len(nodes[nid]["edges"])
    penalty = 10 if deg == 0 else (deg * 2 if deg >= 4 else deg)
    return penalty + depth * 0.5


def algo_bfs(nodes: dict[str, dict], start: str, target: str, budget: int) -> tuple[bool, int, int]:
    if start == target:
        return True, 0, 1
    vis: set[str] = {start}
    q: deque[str] = deque([start])
    expansions = 0
    while q and expansions < budget:
        cur = q.popleft()
        for nxt in _neighbors(nodes, cur):
            if expansions >= budget:
                break
            expansions += 1
            if nxt not in vis:
                vis.add(nxt)
                if nxt == target:
                    return True, expansions, len(vis)
                q.append(nxt)
    return target in vis, expansions, len(vis)


def algo_anti_hub_best_first(nodes: dict[str, dict], start: str, target: str, budget: int) -> tuple[bool, int, int]:
    if start == target:
        return True, 0, 1
    vis: set[str] = {start}
    pq: list[tuple[float, int, str]] = [(_anti_hub_priority(nodes, start, 0), 0, start)]
    expansions = 0
    while pq and expansions < budget:
        _, depth, cur = heapq.heappop(pq)
        for nxt in _neighbors(nodes, cur):
            if expansions >= budget:
                break
            expansions += 1
            if nxt not in vis:
                vis.add(nxt)
                if nxt == target:
                    return True, expansions, len(vis)
                heapq.heappush(pq, (_anti_hub_priority(nodes, nxt, depth + 1), depth + 1, nxt))
    return target in vis, expansions, len(vis)


def algo_sem_best_first(nodes: dict[str, dict], start: str, target: str, budget: int) -> tuple[bool, int, int]:
    if start == target:
        return True, 0, 1
    vis: set[str] = {start}
    pq: list[tuple[float, str]] = [(-nodes[start]["sem"], start)]
    expansions = 0
    while pq and expansions < budget:
        _, cur = heapq.heappop(pq)
        for nxt in _neighbors(nodes, cur):
            if expansions >= budget:
                break
            expansions += 1
            if nxt not in vis:
                vis.add(nxt)
                if nxt == target:
                    return True, expansions, len(vis)
                heapq.heappush(pq, (-nodes[nxt]["sem"], nxt))
    return target in vis, expansions, len(vis)


def _run_portfolio(
    nodes: dict[str, dict],
    start: str,
    target: str,
    budget: int,
    arms: tuple[str, ...],
) -> tuple[bool, int, int]:
    """Run an interleaved multi-arm traversal with strictly shared state.

    Enforces:
    - Single shared `expansions` counter strictly bounded by `expansions <= budget`.
    - Single shared `vis` (discovered) set and `expanded` (processed) set.
    - When a node is newly discovered (`nxt not in vis`), it is added to `vis`
      and queued into every arm's frontier with that arm's scoring rule so no
      arm starves another, while `expanded` prevents duplicate expansions.
    """
    if start == target:
        return True, 0, 1

    vis: set[str] = {start}
    expanded: set[str] = set()
    dist: dict[str, int] = {start: 0}
    expansions = 0

    q_bfs: deque[str] = deque([start])
    pq_anti_hub: list[tuple[float, int, str]] = [(_anti_hub_priority(nodes, start, 0), 0, start)]
    pq_sem: list[tuple[float, str]] = [(-nodes[start]["sem"], start)]

    def _pop_unexpanded(arm: str) -> str | None:
        if arm == "bfs":
            while q_bfs:
                nid = q_bfs.popleft()
                if nid not in expanded:
                    return nid
            return None
        if arm == "anti_hub":
            while pq_anti_hub:
                _, _, nid = heapq.heappop(pq_anti_hub)
                if nid not in expanded:
                    return nid
            return None
        if arm == "sem":
            while pq_sem:
                _, nid = heapq.heappop(pq_sem)
                if nid not in expanded:
                    return nid
            return None
        raise ValueError(f"Unknown arm: {arm}")

    step = 0
    n_arms = len(arms)
    while expansions < budget:
        cur: str | None = None
        for offset in range(n_arms):
            arm = arms[(step + offset) % n_arms]
            cur = _pop_unexpanded(arm)
            if cur is not None:
                break
        if cur is None:
            break
        step += 1

        expanded.add(cur)
        cur_depth = dist[cur]

        for nxt in _neighbors(nodes, cur):
            if expansions >= budget:
                break
            expansions += 1
            if nxt not in vis:
                vis.add(nxt)
                nxt_depth = cur_depth + 1
                dist[nxt] = nxt_depth
                if nxt == target:
                    return True, expansions, len(vis)
                if "bfs" in arms:
                    q_bfs.append(nxt)
                if "anti_hub" in arms:
                    heapq.heappush(pq_anti_hub, (_anti_hub_priority(nodes, nxt, nxt_depth), nxt_depth, nxt))
                if "sem" in arms:
                    heapq.heappush(pq_sem, (-nodes[nxt]["sem"], nxt))

    return target in vis, expansions, len(vis)


def algo_interleaved_anti_hub_bfs(
    nodes: dict[str, dict], start: str, target: str, budget: int
) -> tuple[bool, int, int]:
    return _run_portfolio(nodes, start, target, budget, arms=("anti_hub", "bfs"))


def algo_portfolio_anti_hub_bfs_sem(
    nodes: dict[str, dict], start: str, target: str, budget: int
) -> tuple[bool, int, int]:
    return _run_portfolio(nodes, start, target, budget, arms=("anti_hub", "bfs", "sem"))


ALGOS = {
    "bfs": algo_bfs,
    "anti_hub_best_first": algo_anti_hub_best_first,
    "sem_best_first": algo_sem_best_first,
    "interleaved_anti_hub_bfs": algo_interleaved_anti_hub_bfs,
    "portfolio_anti_hub_bfs_sem": algo_portfolio_anti_hub_bfs_sem,
}


def run_all(
    seeds: int = DEFAULT_SEEDS,
    budgets: tuple[int, ...] = BUDGETS,
    sem_acc: float = DEFAULT_SEM_ACC,
) -> dict[str, Any]:
    """Run equal-budget portfolio traversal experiments across all 10 topologies."""
    tracemalloc.start()
    t_start = time.perf_counter_ns()

    # Pre-build paired graph instances per seed so all algorithms & budgets see
    # identical topology structures and semantic signals.
    instances_by_seed: list[list[tuple[str, dict[str, dict], str, str]]] = []
    for seed in range(seeds):
        topo_rng = random.Random(30_000 + seed)
        sem_rng = random.Random(90_000 + seed)
        built = _build_all_topologies(topo_rng, sem_rng, sem_acc=sem_acc)
        remapped = []
        for tname, raw_nodes, raw_s, raw_t in built:
            nodes, s, t = _remap_and_shuffle(raw_nodes, raw_s, raw_t, topo_rng)
            remapped.append((tname, nodes, s, t))
        instances_by_seed.append(remapped)

    by_budget: dict[str, Any] = {}
    overall_outcomes: dict[str, list[float]] = {aname: [] for aname in ALGOS}
    overall_expansions: dict[str, list[float]] = {aname: [] for aname in ALGOS}
    overall_visited: dict[str, list[float]] = {aname: [] for aname in ALGOS}
    overall_unreach_stops: dict[str, list[int]] = {aname: [0, 0] for aname in ALGOS}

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

            for seed_cases in instances_by_seed:
                for tname, nodes, s, t in seed_cases:
                    found, exp, vis = afn(nodes, s, t, budget)
                    if exp > budget:
                        raise AssertionError(
                            f"Budget violation: {aname} used {exp} > {budget} on {tname}"
                        )
                    max_exp = max(max_exp, exp)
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

            elapsed_ms = round((time.perf_counter_ns() - t0) / 1e6, 2)
            recall_ci = rigor_utils.wilson_ci(reach_hits, reach_total)
            exp_stats = rigor_utils.mean_std_ci(exp_list, seed=42)
            vis_stats = rigor_utils.mean_std_ci(vis_list, seed=42)
            summary[aname] = {
                "reachable_recall": recall_ci,
                "unreachable_correct_stop": rigor_utils.wilson_ci(unreach_stops, unreach_total),
                "mean_expansions": round(exp_stats["mean"], 3),
                "expansions_ci95": [round(exp_stats["ci95_low"], 3), round(exp_stats["ci95_high"], 3)],
                "max_expansions": max_exp,
                "mean_visited": round(vis_stats["mean"], 3),
                "total_ms": elapsed_ms,
            }
            per_topology[aname] = {
                tname: rigor_utils.wilson_ci(sum(vals), len(vals))
                for tname, vals in topo_hits.items()
            }

        paired_vs_bfs = {
            aname: rigor_utils.paired_bootstrap_diff(outcomes[aname], outcomes["bfs"], seed=42)
            for aname in ALGOS
            if aname != "bfs"
        }
        paired_vs_anti_hub = {
            aname: rigor_utils.paired_bootstrap_diff(
                outcomes[aname], outcomes["anti_hub_best_first"], seed=42
            )
            for aname in ALGOS
            if aname != "anti_hub_best_first"
        }

        by_budget[budget_key] = {
            "budget": budget,
            "summary": summary,
            "per_topology": per_topology,
            "paired_vs_bfs": paired_vs_bfs,
            "paired_vs_anti_hub_best_first": paired_vs_anti_hub,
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
            "mean_visited": round(vis_stats["mean"], 3),
        }

    overall_paired_vs_bfs = {
        aname: rigor_utils.paired_bootstrap_diff(
            overall_outcomes[aname], overall_outcomes["bfs"], seed=42
        )
        for aname in ALGOS
        if aname != "bfs"
    }
    overall_paired_vs_anti_hub = {
        aname: rigor_utils.paired_bootstrap_diff(
            overall_outcomes[aname], overall_outcomes["anti_hub_best_first"], seed=42
        )
        for aname in ALGOS
        if aname != "anti_hub_best_first"
    }

    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    total_ms = round((time.perf_counter_ns() - t_start) / 1e6, 2)

    return {
        "seeds": seeds,
        "budgets": list(budgets),
        "sem_acc": sem_acc,
        "topologies": [name for name, _, _, _ in instances_by_seed[0]],
        "reachable_topologies": [
            name for name, _, _, _ in instances_by_seed[0] if name not in UNREACHABLE_TOPOLOGIES
        ],
        "unreachable_topologies": sorted(UNREACHABLE_TOPOLOGIES),
        "peak_kb": round(peak / 1024, 1),
        "total_ms": total_ms,
        "overall": {
            "summary": overall_summary,
            "paired_vs_bfs": overall_paired_vs_bfs,
            "paired_vs_anti_hub_best_first": overall_paired_vs_anti_hub,
        },
        "by_budget": by_budget,
    }


def main() -> int:
    res = run_all()
    config = {
        "seeds": res["seeds"],
        "budgets": res["budgets"],
        "sem_acc": res["sem_acc"],
        "algos": list(ALGOS.keys()),
        "topologies": res["topologies"],
        "topo_rng_offset": 30_000,
        "sem_rng_offset": 90_000,
    }
    dataset_hashes = {
        "benchmarks/drafts/tier5_branching_v1.json": rigor_utils.sha256_file(TIER5_PATH),
    }
    p_recall = res["overall"]["summary"]["portfolio_anti_hub_bfs_sem"]["reachable_recall"]["rate"]
    b_recall = res["overall"]["summary"]["bfs"]["reachable_recall"]["rate"]
    a_recall = res["overall"]["summary"]["anti_hub_best_first"]["reachable_recall"]["rate"]
    i_recall = res["overall"]["summary"]["interleaved_anti_hub_bfs"]["reachable_recall"]["rate"]
    summary = (
        f"Across 8 reachable Wave-1+Wave-2 topologies x 30 seeds x 4 shared budgets {{8,12,16,24}}, "
        f"portfolio_anti_hub_bfs_sem achieved {p_recall:.4f} recall vs interleaved {i_recall:.4f}, "
        f"anti_hub_best_first {a_recall:.4f}, and bfs {b_recall:.4f} with strict expansions<=budget."
    )
    out_path = REPO_ROOT / "experiments/antigravity/out_exp_a3_portfolio_traversal.json"
    record = rigor_utils.record_experiment(
        exp_id="exp_a3_portfolio_traversal",
        track="A3",
        script="experiments/antigravity/exp_a3_portfolio_traversal.py",
        config=config,
        dataset_hashes=dataset_hashes,
        metrics=res,
        summary=summary,
        repro_cmd="python3 -m experiments.antigravity.exp_a3_portfolio_traversal",
        out_path=out_path,
        ledger_path=None,
    )
    print(json.dumps(record, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
