"""W4 fix: Op-cost-accounted traversal across forward + reversed adjacency permutations
with whole-seed-group cluster bootstrap confidence intervals.
"""
from __future__ import annotations

import json
import random
from pathlib import Path

from experiments.antigravity.exp_a_traversal import _build_topologies, _remap_and_shuffle


def _run_counted(algo: str, nodes: dict, start: str, target: str, budget: int) -> tuple[bool, dict]:
    import heapq
    from collections import deque

    ops = {"edge_reads": 0, "revisits": 0, "queue_ops": 0, "degree_reads": 0}
    vis = {start}
    if algo == "bfs":
        q = deque([start])
        while q and ops["edge_reads"] < budget:
            cur = q.popleft()
            ops["queue_ops"] += 1
            if cur == target:
                return True, ops
            if nodes[cur].get("blocked"):
                continue
            for nxt in nodes[cur]["edges"]:
                ops["edge_reads"] += 1
                if nxt in vis:
                    ops["revisits"] += 1
                else:
                    vis.add(nxt)
                    if nxt == target:
                        return True, ops
                    q.append(nxt)
                    ops["queue_ops"] += 1
                if ops["edge_reads"] >= budget:
                    break
        return target in vis, ops

    if algo == "anti_hub":
        pq = [(len(nodes[start]["edges"]), 0, start)]
        ops["degree_reads"] += 1
        while pq and ops["edge_reads"] < budget:
            _, depth, cur = heapq.heappop(pq)
            ops["queue_ops"] += 1
            if cur == target:
                return True, ops
            if nodes[cur].get("blocked"):
                continue
            for nxt in nodes[cur]["edges"]:
                ops["edge_reads"] += 1
                if nxt in vis:
                    ops["revisits"] += 1
                else:
                    vis.add(nxt)
                    if nxt == target:
                        return True, ops
                    deg = len(nodes[nxt]["edges"])
                    ops["degree_reads"] += 1
                    pen = 10 if deg == 0 else (deg * 2 if deg >= 4 else deg)
                    heapq.heappush(pq, (pen + depth * 0.5, depth + 1, nxt))
                    ops["queue_ops"] += 1
                if ops["edge_reads"] >= budget:
                    break
        return target in vis, ops

    raise ValueError(algo)


def _cluster_bootstrap_ci(seed_diffs: list[float], n_boot: int = 2000, seed: int = 123) -> list[float]:
    rng = random.Random(seed)
    n = len(seed_diffs)
    means = sorted(sum(rng.choices(seed_diffs, k=n)) / n for _ in range(n_boot))
    return [round(means[int(0.025 * n_boot)], 4), round(means[int(0.975 * n_boot)], 4)]


def run_all(seeds: int = 20, budget: int = 16) -> dict:
    per_seed = {a: [] for a in ("bfs", "anti_hub")}
    op_totals = {a: {"edge_reads": 0, "revisits": 0, "queue_ops": 0, "degree_reads": 0} for a in ("bfs", "anti_hub")}
    rev_flips = {"bfs": 0, "anti_hub": 0}
    n_cases = 0

    for s in range(seeds):
        rng = random.Random(4000 + s)
        s_hits = {"bfs": 0, "anti_hub": 0}
        s_tot = 0
        for tname, raw_n, rs, rt in _build_topologies(rng):
            if tname in ("disconnected_unreachable", "missing_intermediate"):
                continue
            nodes, st, tg = _remap_and_shuffle(raw_n, rs, rt, rng)
            rev_nodes = {k: {**v, "edges": list(reversed(v["edges"]))} for k, v in nodes.items()}
            s_tot += 1
            n_cases += 1
            for a in ("bfs", "anti_hub"):
                ok_f, ops_f = _run_counted(a, nodes, st, tg, budget)
                ok_r, _ = _run_counted(a, rev_nodes, st, tg, budget)
                s_hits[a] += int(ok_f)
                if ok_f != ok_r:
                    rev_flips[a] += 1
                for k in op_totals[a]:
                    op_totals[a][k] += ops_f[k]
        for a in ("bfs", "anti_hub"):
            per_seed[a].append(s_hits[a] / s_tot)

    diffs = [per_seed["anti_hub"][i] - per_seed["bfs"][i] for i in range(seeds)]
    return {
        "seeds": seeds,
        "reachable_cases": n_cases,
        "budget": budget,
        "bfs_mean_recall": round(sum(per_seed["bfs"]) / seeds, 4),
        "anti_hub_mean_recall": round(sum(per_seed["anti_hub"]) / seeds, 4),
        "cluster_bootstrap_95ci_diff": _cluster_bootstrap_ci(diffs),
        "reversed_edge_flips": rev_flips,
        "mean_ops_per_case": {a: {k: round(v / n_cases, 2) for k, v in op_totals[a].items()} for a in op_totals},
    }


def main() -> int:
    res = run_all()
    print(json.dumps(res, indent=2))
    Path("experiments/antigravity/out_exp_a5_opcost_traversal.json").write_text(json.dumps(res, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
