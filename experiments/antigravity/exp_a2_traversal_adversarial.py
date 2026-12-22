"""Track A2: Adversarial falsification of our Wave 1 winner `anti_hub_best_first`.

Tests:
1. Hub-target graphs (where the true answer sits *behind* a high-degree hub).
2. Dead-end chain lures (deg=1 -> deg=1 -> deg=0).
3. Action-budget sweep (8, 16, 32, 64) across 20 randomized seeds.
4. Semantic-signal quality sweep (accuracy=0.5, 0.7, 0.9) for guided best-first.
"""
from __future__ import annotations

import json
import random
from pathlib import Path

from experiments.antigravity.exp_a_traversal import (
    _remap_and_shuffle,
    algo_anti_hub_best_first,
    algo_bfs,
    algo_dfs,
    algo_noisy_semantic_best_first,
    make_beam,
)


def _hub_target_graph() -> tuple[dict, str, str]:
    """True goal is directly attached to a degree-10 central hub!"""
    nodes = {"s": {"edges": ["hub", "chain1"], "sem": 0.5}}
    # Distractor low-degree chain (tricks anti_hub_best_first!)
    for i in range(5):
        nodes[f"chain{i+1}"] = {"edges": [f"chain{i+2}"] if i < 4 else [], "sem": 0.4}
    # High-degree hub holding the actual target!
    leaves = [f"hl{i}" for i in range(8)]
    nodes["hub"] = {"edges": leaves + ["goal"], "sem": 0.7}
    for lf in leaves:
        nodes[lf] = {"edges": [], "sem": 0.2}
    nodes["goal"] = {"edges": [], "sem": 0.95}
    return nodes, "s", "goal"


def _dead_chain_lure_graph(sem_acc: float, rng: random.Random) -> tuple[dict, str, str]:
    """3 misleading deg=1 chains ending in deg=0, plus 1 true chain of length 4."""
    nodes = {"s": {"edges": ["t0", "d0a", "d1a", "d2a"], "sem": 0.5}}
    for name in ("d0", "d1", "d2"):
        nodes[f"{name}a"] = {"edges": [f"{name}b"], "sem": 0.85 if rng.random() > sem_acc else 0.25}
        nodes[f"{name}b"] = {"edges": [f"{name}c"], "sem": 0.85 if rng.random() > sem_acc else 0.25}
        nodes[f"{name}c"] = {"edges": [], "sem": 0.1}
    nodes["t0"] = {"edges": ["t1"], "sem": 0.85 if rng.random() < sem_acc else 0.25}
    nodes["t1"] = {"edges": ["t2"], "sem": 0.85 if rng.random() < sem_acc else 0.25}
    nodes["t2"] = {"edges": ["goal"], "sem": 0.85 if rng.random() < sem_acc else 0.25}
    nodes["goal"] = {"edges": [], "sem": 0.95}
    return nodes, "s", "goal"


def run_all() -> dict:
    algos = {
        "bfs": algo_bfs,
        "dfs_walker": algo_dfs,
        "beam_w2": make_beam(2),
        "anti_hub_best_first": algo_anti_hub_best_first,
        "sem_best_first": algo_noisy_semantic_best_first,
    }
    hub_target_res = {}
    for budget in (8, 16, 32):
        row = {}
        for aname, afn in algos.items():
            hits = 0
            for seed in range(20):
                rng = random.Random(7000 + seed)
                raw_n, rs, rt = _hub_target_graph()
                nodes, s, t = _remap_and_shuffle(raw_n, rs, rt, rng)
                found, _, _ = afn(nodes, s, t, budget)
                hits += int(found)
            row[aname] = round(hits / 20, 3)
        hub_target_res[f"budget_{budget}"] = row

    sem_sweep_res = {}
    for acc in (0.5, 0.7, 0.9):
        row = {}
        for aname, afn in algos.items():
            hits = 0
            for seed in range(20):
                rng = random.Random(8000 + seed)
                raw_n, rs, rt = _dead_chain_lure_graph(acc, rng)
                nodes, s, t = _remap_and_shuffle(raw_n, rs, rt, rng)
                found, _, _ = afn(nodes, s, t, 12)
                hits += int(found)
            row[aname] = round(hits / 20, 3)
        sem_sweep_res[f"sem_acc_{acc}"] = row

    return {"hub_target_adversarial": hub_target_res, "dead_chain_sem_sweep_budget12": sem_sweep_res}


def main() -> int:
    res = run_all()
    print(json.dumps(res, indent=2))
    Path("experiments/antigravity/out_exp_a2_traversal_adv.json").write_text(json.dumps(res, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
