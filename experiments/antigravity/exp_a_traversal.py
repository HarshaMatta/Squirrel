"""Track A: Graph traversal falsification across 9 algorithms, 8 topologies, 20 seeds.

Strictly equal edge-inspection budgets. Audits for gold-answer leakage and
randomizes edge ordering, node IDs, and insertion order on every seed.
"""
from __future__ import annotations

import heapq
import json
import random
import time
import tracemalloc
from collections import deque
from pathlib import Path


def _remap_and_shuffle(nodes: dict[str, dict], start: str, target: str, rng: random.Random):
    """Randomize node IDs, dict insertion order, and outgoing edge order."""
    old_ids = list(nodes.keys())
    rng.shuffle(old_ids)
    mapping = {old: f"nid_{i:04d}" for i, old in enumerate(old_ids)}
    new_nodes: dict[str, dict] = {}
    for old in old_ids:
        edges = [mapping[e] for e in nodes[old]["edges"] if e in mapping]
        rng.shuffle(edges)
        new_nodes[mapping[old]] = {
            "id": mapping[old],
            "edges": edges,
            "sem": nodes[old].get("sem", 0.0),
            "blocked": nodes[old].get("blocked", False),
        }
    return new_nodes, mapping[start], mapping[target] if target in mapping else "__MISSING__"


def _build_topologies(rng: random.Random) -> list[tuple[str, dict, str, str]]:
    cases = []

    # 1. Existing 60-node cyclic Tier 5 cluster (re-randomized every seed!)
    t5 = json.loads(Path("benchmarks/drafts/tier5_branching_v1.json").read_text())
    t5_nodes = {n["id"]: {"edges": list(n["edges"]), "sem": 0.0} for n in t5["nodes"]}
    for tid in ("c0_n0", "c0_n1", "c0_n2", "c0_n3", "c0_n4", "c0_n5"):
        t5_nodes[tid]["sem"] = 0.75
    t5_nodes["c0_hub0"]["sem"] = 0.90  # deceptive attractive hub!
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
            es.append(f"b{i-2}")  # cross/cycle edge
        bt[f"b{i}"] = {"edges": es, "sem": 0.5}
    cases.append(("deep_tree_b2_d4", bt, "b0", "b29"))

    # 3. Wide hub trap (high-degree misleading hubs, branching factor 5)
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

    # 4. Semantic attractive dead end (deep high-score decoy branch)
    sd: dict[str, dict] = {"s": {"edges": ["dec1", "ok1"], "sem": 0.5}}
    sd["dec1"] = {"edges": ["dec2"], "sem": 0.95}
    sd["dec2"] = {"edges": ["dec3"], "sem": 0.92}
    sd["dec3"] = {"edges": [], "sem": 0.90}
    sd["ok1"] = {"edges": ["ok2"], "sem": 0.35}
    sd["ok2"] = {"edges": ["goal"], "sem": 0.45}
    sd["goal"] = {"edges": [], "sem": 0.99}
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

    # 6. Disconnected unreachable target (measures graceful stop)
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

    # 7. Missing intermediate node (broken chain)
    mi: dict[str, dict] = {
        "s": {"edges": ["m1", "x1"], "sem": 0.5},
        "m1": {"edges": [], "sem": 0.6},  # bridge m2 removed!
        "x1": {"edges": ["x2"], "sem": 0.3},
        "x2": {"edges": [], "sem": 0.2},
        "goal": {"edges": [], "sem": 1.0},
    }
    cases.append(("missing_intermediate", mi, "s", "goal"))

    # 8. Dense cyclic 20-node graph (avg degree ~4)
    dense: dict[str, dict] = {}
    ids = [f"k{i}" for i in range(20)]
    for i, nid in enumerate(ids):
        nbrs = [ids[(i + 1) % 20]]  # guarantee reachable ring
        extras = rng.sample([x for x in ids if x != nid and x not in nbrs], 3)
        dense[nid] = {"edges": nbrs + extras, "sem": rng.random() * 0.7}
    cases.append(("dense_cyclic_20", dense, "k0", "k4"))

    return cases


def _neighbors(nodes, nid):
    if nodes[nid].get("blocked"):
        return []
    return nodes[nid]["edges"]


def algo_bfs(nodes, start, target, budget):
    vis = {start}
    q = deque([start])
    actions = 0
    while q and actions < budget:
        cur = q.popleft()
        if cur == target:
            return True, actions, len(vis)
        for nxt in _neighbors(nodes, cur):
            actions += 1
            if nxt not in vis:
                vis.add(nxt)
                if nxt == target:
                    return True, actions, len(vis)
                q.append(nxt)
            if actions >= budget:
                break
    return target in vis, actions, len(vis)


def algo_dfs(nodes, start, target, budget):
    vis = {start}
    stack = [start]
    actions = 0
    while stack and actions < budget:
        cur = stack.pop()
        if cur == target:
            return True, actions, len(vis)
        for nxt in _neighbors(nodes, cur):
            actions += 1
            if nxt not in vis:
                vis.add(nxt)
                if nxt == target:
                    return True, actions, len(vis)
                stack.append(nxt)
            if actions >= budget:
                break
    return target in vis, actions, len(vis)


def algo_iddfs(nodes, start, target, budget):
    actions = 0
    vis_total = {start}
    for limit in range(1, 8):
        stack = [(start, 0)]
        path_vis = {start}
        while stack and actions < budget:
            cur, d = stack.pop()
            if cur == target:
                return True, actions, len(vis_total)
            if d >= limit:
                continue
            for nxt in _neighbors(nodes, cur):
                actions += 1
                vis_total.add(nxt)
                if nxt == target:
                    return True, actions, len(vis_total)
                if nxt not in path_vis:
                    path_vis.add(nxt)
                    stack.append((nxt, d + 1))
                if actions >= budget:
                    break
        if actions >= budget:
            break
    return False, actions, len(vis_total)


def make_beam(width: int):
    def _run(nodes, start, target, budget):
        vis = {start}
        frontier = [start]
        actions = 0
        while frontier and actions < budget:
            cands = []
            for cur in frontier:
                for nxt in _neighbors(nodes, cur):
                    actions += 1
                    if nxt not in vis:
                        vis.add(nxt)
                        if nxt == target:
                            return True, actions, len(vis)
                        # Non-oracle heuristic: prefer low-degree (anti-hub) nodes
                        cands.append((len(nodes[nxt]["edges"]), nxt))
                    if actions >= budget:
                        break
                if actions >= budget:
                    break
            cands.sort(key=lambda x: x[0])
            frontier = [n for _, n in cands[:width]]
        return target in vis, actions, len(vis)
    return _run


def algo_anti_hub_best_first(nodes, start, target, budget):
    """Novel: degree-penalized best-first favoring non-hub leaf-ward chains."""
    vis = {start}
    pq = [(len(nodes[start]["edges"]), 0, start)]
    actions = 0
    while pq and actions < budget:
        _, depth, cur = heapq.heappop(pq)
        if cur == target:
            return True, actions, len(vis)
        for nxt in _neighbors(nodes, cur):
            actions += 1
            if nxt not in vis:
                vis.add(nxt)
                if nxt == target:
                    return True, actions, len(vis)
                deg = len(nodes[nxt]["edges"])
                # Penalize dead leaves (deg==0) AND huge hubs (deg>=4), reward chain nodes (deg 1-2)
                penalty = 10 if deg == 0 else (deg * 2 if deg >= 4 else deg)
                heapq.heappush(pq, (penalty + depth * 0.5, depth + 1, nxt))
            if actions >= budget:
                break
    return target in vis, actions, len(vis)


def algo_noisy_semantic_best_first(nodes, start, target, budget):
    """Best-first guided by node['sem'] (deliberately deceived by semantic dead ends!)."""
    vis = {start}
    pq = [(-nodes[start]["sem"], start)]
    actions = 0
    while pq and actions < budget:
        _, cur = heapq.heappop(pq)
        if cur == target:
            return True, actions, len(vis)
        for nxt in _neighbors(nodes, cur):
            actions += 1
            if nxt not in vis:
                vis.add(nxt)
                if nxt == target:
                    return True, actions, len(vis)
                heapq.heappush(pq, (-nodes[nxt]["sem"], nxt))
            if actions >= budget:
                break
    return target in vis, actions, len(vis)


def algo_adaptive_frontier(nodes, start, target, budget):
    """Novel hybrid: BFS normally, switches to anti-hub penalty when out-degree > 3."""
    vis = {start}
    pq = [(0.0, start, 0)]
    actions = 0
    while pq and actions < budget:
        _, cur, depth = heapq.heappop(pq)
        if cur == target:
            return True, actions, len(vis)
        nbrs = _neighbors(nodes, cur)
        hub_pen = max(0, len(nbrs) - 3) * 3.0
        for nxt in nbrs:
            actions += 1
            if nxt not in vis:
                vis.add(nxt)
                if nxt == target:
                    return True, actions, len(vis)
                ndeg = len(nodes[nxt]["edges"])
                leaf_pen = 5.0 if ndeg == 0 else 0.0
                # Mildly reward semantic score while penalizing hubs & dead leaves
                prio = depth * 0.8 + hub_pen + leaf_pen - 0.6 * nodes[nxt]["sem"]
                heapq.heappush(pq, (prio, nxt, depth + 1))
            if actions >= budget:
                break
    return target in vis, actions, len(vis)


def algo_bidirectional_bfs_oracle_target(nodes, start, target, budget):
    """Reference upper bound when target ID is already known (NOT blind forward search)."""
    if target not in nodes:
        return False, 0, 1
    rev: dict[str, list[str]] = {k: [] for k in nodes}
    for u, data in nodes.items():
        if data.get("blocked"):
            continue
        for v in data["edges"]:
            if v in rev:
                rev[v].append(u)
    vf, vb = {start}, {target}
    qf, qb = deque([start]), deque([target])
    actions = 0
    while (qf or qb) and actions < budget:
        if qf and (len(qf) <= len(qb) or not qb):
            cur = qf.popleft()
            for nxt in _neighbors(nodes, cur):
                actions += 1
                if nxt in vb:
                    return True, actions, len(vf | vb)
                if nxt not in vf:
                    vf.add(nxt)
                    qf.append(nxt)
                if actions >= budget:
                    break
        elif qb:
            cur = qb.popleft()
            for nxt in rev.get(cur, []):
                actions += 1
                if nxt in vf:
                    return True, actions, len(vf | vb)
                if nxt not in vb:
                    vb.add(nxt)
                    qb.append(nxt)
                if actions >= budget:
                    break
    return False, actions, len(vf | vb)


ALGOS = {
    "bfs": algo_bfs,
    "dfs_walker": algo_dfs,
    "iddfs": algo_iddfs,
    "beam_w1": make_beam(1),
    "beam_w2": make_beam(2),
    "beam_w4": make_beam(4),
    "anti_hub_best_first": algo_anti_hub_best_first,
    "noisy_sem_best_first": algo_noisy_semantic_best_first,
    "adaptive_frontier": algo_adaptive_frontier,
    "bidir_bfs_KNOWN_TGT": algo_bidirectional_bfs_oracle_target,
}


def run_experiment(seeds: int = 20, budget: int = 16) -> dict:
    tracemalloc.start()
    summary: dict[str, dict] = {}
    per_topo: dict[str, dict[str, float]] = {}

    for aname, afn in ALGOS.items():
        reach_hits = 0
        reach_total = 0
        unreach_stops = 0
        unreach_total = 0
        acts = []
        vis_counts = []
        t0 = time.perf_counter_ns()

        topo_hits: dict[str, list[int]] = {}
        for seed in range(seeds):
            rng = random.Random(3000 + seed)
            for tname, raw_nodes, raw_s, raw_t in _build_topologies(rng):
                nodes, s, t = _remap_and_shuffle(raw_nodes, raw_s, raw_t, rng)
                found, act, vis = afn(nodes, s, t, budget)
                is_unreach = tname in ("disconnected_unreachable", "missing_intermediate")
                if is_unreach:
                    unreach_total += 1
                    if not found:
                        unreach_stops += 1
                else:
                    reach_total += 1
                    reach_hits += int(found)
                    acts.append(act)
                    vis_counts.append(vis)
                    topo_hits.setdefault(tname, []).append(int(found))

        elapsed_ms = (time.perf_counter_ns() - t0) / 1e6
        summary[aname] = {
            "reachable_recall": round(reach_hits / reach_total, 3),
            "hits": f"{reach_hits}/{reach_total}",
            "unreachable_correct_stop": f"{unreach_stops}/{unreach_total}",
            "mean_actions": round(sum(acts) / len(acts), 2),
            "mean_visited": round(sum(vis_counts) / len(vis_counts), 2),
            "total_ms": round(elapsed_ms, 2),
        }
        per_topo[aname] = {k: round(sum(v) / len(v), 2) for k, v in topo_hits.items()}

    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return {"budget": budget, "seeds": seeds, "peak_kb": round(peak / 1024, 1), "summary": summary, "per_topology": per_topo}


def main() -> int:
    res = run_experiment(seeds=20, budget=16)
    print(json.dumps(res, indent=2))
    out = Path("experiments/antigravity/out_exp_a_traversal.json")
    out.write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
