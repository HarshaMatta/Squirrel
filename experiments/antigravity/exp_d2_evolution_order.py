"""Track D2: Evolution order-sensitivity, canonical invariance, and rollback fidelity.

Runs 50 randomized edge-list, node-dict insertion, and event-order shuffles
(seeds 0..49) on tier3_evolution_v2.json and 3 adversarial multi-branch /
rollback / cycle / contradiction graphs.

Explicitly distinguishes:
  - Canonical set invariance on exp_d_evolution.resolve_lineage:
    frozenset(active), frozenset(dropped), statuses, sorted canonicalized cycles
  - Raw `reasons` dict insertion/overwrite order variance (and raw DFS cycle order)
  - Exact byte-for-byte invariance of resolve_lineage_canonical (deterministic
    sorted traversal + non-overwriting sorted reason lists)
  - Rollback restoration fidelity (post-rollback active set vs pre-bad-write snapshot)
"""
from __future__ import annotations

import copy
import json
import random
from collections import deque
from pathlib import Path
from typing import Any

from experiments.antigravity import exp_d_evolution as exp_d
from experiments.antigravity import rigor_utils


def canonicalize_cycles(cycles: list[list[str]]) -> list[list[str]]:
    """Canonicalize directed cycles [u, ..., u] by rotating min(cycle[:-1]) first and sorting."""
    canon: list[list[str]] = []
    for cyc in cycles:
        body = cyc[:-1] if len(cyc) > 1 and cyc[0] == cyc[-1] else list(cyc)
        if not body:
            continue
        min_idx = min(range(len(body)), key=lambda i: body[i])
        rot = body[min_idx:] + body[:min_idx]
        canon.append(rot + [rot[0]])
    canon.sort()
    return canon


def _canonical_signature(res: dict[str, Any]) -> dict[str, Any]:
    """Extract order-invariant canonical semantics from a lineage resolution dict."""
    return {
        "active": sorted(res["active"]),
        "dropped": sorted(res["dropped"]),
        "statuses": {k: res["statuses"][k] for k in sorted(res["statuses"])},
        "canonical_cycles": canonicalize_cycles(res["cycles"]),
    }


def resolve_lineage_canonical(
    nodes: dict[str, dict],
    context: set[str],
    *,
    now_day: int = 100,
    file_hashes: dict[str, str] | None = None,
    transitive_improves: bool = True,
    stop_at_unverified: bool = True,
) -> dict[str, Any]:
    """Deterministic sorted-traversal lineage resolver with non-overwriting sorted reasons."""
    sorted_nodes: dict[str, dict] = {}
    for nid in sorted(nodes):
        ncopy = copy.deepcopy(nodes[nid])
        ncopy["edges"] = sorted(
            ncopy.get("edges", []),
            key=lambda e: (e.get("relation", ""), e.get("target", "")),
        )
        sorted_nodes[nid] = ncopy

    statuses = {nid: exp_d.effective_status(sorted_nodes[nid], file_hashes) for nid in sorted_nodes}
    cycles = canonicalize_cycles(exp_d.detect_cycles(sorted_nodes, {"SUPERSEDES", "IMPROVES_ON"}))
    cycle_nodes = {nid for cyc in cycles for nid in cyc}

    dropped: set[str] = set()
    reasons_map: dict[str, set[str]] = {}

    for nid, n in sorted_nodes.items():
        if statuses[nid] == "ROLLED_BACK":
            dropped.add(nid)
        if n.get("expires_day") is not None and now_day > n["expires_day"]:
            dropped.add(nid)
        if n.get("valid_from_day") is not None and now_day < n["valid_from_day"]:
            dropped.add(nid)

    for nid, n in sorted_nodes.items():
        if nid in cycle_nodes or nid in dropped:
            continue
        for e in n.get("edges", []):
            if e["relation"] != "SUPERSEDES":
                continue
            tgt = e["target"]
            if tgt not in sorted_nodes:
                continue
            if statuses[nid] == "VERIFIED" and statuses[tgt] != "ROLLED_BACK":
                n_sc = set(n.get("applies_when", ["all"]))
                t_sc = set(sorted_nodes[tgt].get("applies_when", ["all"]))
                if "all" in n_sc or t_sc <= n_sc or (n_sc & context and t_sc & context):
                    dropped.add(tgt)
            elif statuses[nid] != "VERIFIED" and statuses[tgt] == "VERIFIED":
                dropped.add(nid)

    def ancestors(start: str) -> list[str]:
        seen: set[str] = set()
        q = deque([start])
        while q:
            cur = q.popleft()
            for e in sorted_nodes[cur].get("edges", []):
                if e["relation"] != "IMPROVES_ON":
                    continue
                tgt = e["target"]
                if tgt not in sorted_nodes or tgt in seen or tgt in cycle_nodes:
                    continue
                if (
                    sorted_nodes[cur].get("branch")
                    and sorted_nodes[tgt].get("branch")
                    and sorted_nodes[cur]["branch"] != sorted_nodes[tgt]["branch"]
                ):
                    continue
                if stop_at_unverified and cur != start and statuses[cur] != "VERIFIED":
                    continue
                seen.add(tgt)
                if transitive_improves:
                    q.append(tgt)
        return sorted(seen)

    for nid, n in sorted_nodes.items():
        if nid in dropped or nid in cycle_nodes:
            continue
        if statuses[nid] != "VERIFIED":
            continue
        n_match = bool(set(n.get("applies_when", [])) & context)
        for anc in ancestors(nid):
            if anc in dropped:
                continue
            a_match = bool(set(sorted_nodes[anc].get("applies_when", [])) & context)
            if n_match and not a_match:
                dropped.add(anc)
                reasons_map.setdefault(nid, set()).add(f"matched context; transitively replaced {anc}")
            elif a_match and not n_match:
                dropped.add(nid)
                reasons_map.setdefault(anc, set()).add(f"matched context; kept predecessor over {nid}")

    active = sorted(nid for nid in sorted_nodes if nid not in dropped)
    reasons = {nid: sorted(reasons_map[nid]) for nid in sorted(reasons_map)}
    return {
        "active": active,
        "dropped": sorted(dropped),
        "statuses": statuses,
        "cycles": cycles,
        "reasons": reasons,
    }


def _shuffle_graph(nodes: dict[str, dict], seed: int) -> dict[str, dict]:
    """Return a copy of nodes with randomized node insertion order and edge-list order."""
    rng = random.Random(seed)
    nids = list(nodes.keys())
    rng.shuffle(nids)
    shuffled: dict[str, dict] = {}
    for nid in nids:
        ncopy = copy.deepcopy(nodes[nid])
        edges = list(ncopy.get("edges", []))
        rng.shuffle(edges)
        ncopy["edges"] = edges
        shuffled[nid] = ncopy
    return shuffled


def _graph_to_events(nodes: dict[str, dict]) -> list[tuple[str, str, Any]]:
    """Convert a node graph into granular mutation events (add_node, add_edge, set_rollback)."""
    events: list[tuple[str, str, Any]] = []
    for nid, n in nodes.items():
        base = {k: copy.deepcopy(v) for k, v in n.items() if k not in ("edges", "rolled_back")}
        base["edges"] = []
        events.append(("add_node", nid, base))
        for e in n.get("edges", []):
            events.append(("add_edge", nid, copy.deepcopy(e)))
        if n.get("rolled_back"):
            events.append(("set_rollback", nid, True))
    return events


def _replay_events_arrival_order(events: list[tuple[str, str, Any]], seed: int) -> dict[str, dict]:
    """Shuffle event arrival order and materialize graph preserving arrival insertion order."""
    rng = random.Random(seed)
    ev = list(events)
    rng.shuffle(ev)

    nodes: dict[str, dict] = {}
    pending_edges: dict[str, list[dict]] = {}
    pending_rollbacks: set[str] = set()

    for op, nid, payload in ev:
        if op == "add_node":
            node = copy.deepcopy(payload)
            node["edges"] = pending_edges.pop(nid, [])
            if nid in pending_rollbacks:
                node["rolled_back"] = True
                pending_rollbacks.discard(nid)
            nodes[nid] = node
        elif op == "add_edge":
            if nid in nodes:
                nodes[nid]["edges"].append(copy.deepcopy(payload))
            else:
                pending_edges.setdefault(nid, []).append(copy.deepcopy(payload))
        elif op == "set_rollback":
            if nid in nodes:
                nodes[nid]["rolled_back"] = True
            else:
                pending_rollbacks.add(nid)
    return nodes


def _build_scenarios() -> list[dict[str, Any]]:
    t3v2 = json.loads(Path("benchmarks/drafts/tier3_evolution_v2.json").read_text(encoding="utf-8"))
    t3_nodes = {n["id"]: n for n in t3v2["nodes"]}

    # Adversarial Graph 1: Multi-branch IMPROVES_ON diamond + unverified bridge + multi-ancestor overwrite
    adv_multi_branch = {
        "base_v0": {"id": "base_v0", "status": "VERIFIED", "applies_when": ["legacy"], "branch": "main", "edges": []},
        "mid_v1": {
            "id": "mid_v1",
            "status": "VERIFIED",
            "applies_when": ["staging"],
            "branch": "main",
            "edges": [{"relation": "IMPROVES_ON", "target": "base_v0"}],
        },
        "leaf_v2": {
            "id": "leaf_v2",
            "status": "VERIFIED",
            "applies_when": ["prod_x86"],
            "branch": "main",
            "edges": [{"relation": "IMPROVES_ON", "target": "mid_v1"}],
        },
        "alt_arm": {
            "id": "alt_arm",
            "status": "VERIFIED",
            "applies_when": ["prod_arm"],
            "branch": "arm64",
            "edges": [{"relation": "IMPROVES_ON", "target": "base_v0"}],
        },
        "unv_mid": {
            "id": "unv_mid",
            "status": "PROPOSED",
            "applies_when": ["canary"],
            "edges": [{"relation": "IMPROVES_ON", "target": "base_v0"}],
        },
        "post_unv": {
            "id": "post_unv",
            "status": "VERIFIED",
            "applies_when": ["prod_x86"],
            "edges": [{"relation": "IMPROVES_ON", "target": "unv_mid"}],
        },
    }

    # Adversarial Graph 2: Multi-branch rollback cascade (pre-bad-write snapshot vs post-rollback)
    rb_pre_snapshot = {
        "auth_v1": {"id": "auth_v1", "status": "VERIFIED", "applies_when": ["prod"], "edges": []},
        "auth_v2": {
            "id": "auth_v2",
            "status": "VERIFIED",
            "applies_when": ["prod"],
            "edges": [{"relation": "SUPERSEDES", "target": "auth_v1"}],
        },
        "auth_dep": {
            "id": "auth_dep",
            "status": "VERIFIED",
            "applies_when": ["prod"],
            "edges": [{"relation": "DEPENDS_ON", "target": "auth_v2"}],
        },
        "cli_alt": {
            "id": "cli_alt",
            "status": "VERIFIED",
            "applies_when": ["cli_local"],
            "edges": [{"relation": "ALTERNATIVE_TO", "target": "auth_v2"}],
        },
    }
    adv_rollback = copy.deepcopy(rb_pre_snapshot)
    adv_rollback["auth_bad_v3"] = {
        "id": "auth_bad_v3",
        "status": "VERIFIED",
        "rolled_back": True,
        "applies_when": ["prod"],
        "edges": [
            {"relation": "SUPERSEDES", "target": "auth_v2"},
            {"relation": "IMPROVES_ON", "target": "auth_v1"},
        ],
    }
    adv_rollback["auth_bad_v4"] = {
        "id": "auth_bad_v4",
        "status": "VERIFIED",
        "rolled_back": True,
        "applies_when": ["prod"],
        "edges": [{"relation": "SUPERSEDES", "target": "auth_bad_v3"}],
    }

    # Adversarial Graph 3: Overlapping cycles, CONTRADICTS, temporal expiration, and evidence invalidation
    adv_cycle_contra = {
        "cyc_a": {
            "id": "cyc_a",
            "status": "VERIFIED",
            "applies_when": ["all"],
            "edges": [{"relation": "SUPERSEDES", "target": "cyc_b"}],
        },
        "cyc_b": {
            "id": "cyc_b",
            "status": "VERIFIED",
            "applies_when": ["all"],
            "edges": [{"relation": "IMPROVES_ON", "target": "cyc_c"}],
        },
        "cyc_c": {
            "id": "cyc_c",
            "status": "VERIFIED",
            "applies_when": ["all"],
            "edges": [{"relation": "SUPERSEDES", "target": "cyc_a"}],
        },
        "pair_x": {
            "id": "pair_x",
            "status": "VERIFIED",
            "applies_when": ["all"],
            "edges": [{"relation": "SUPERSEDES", "target": "pair_y"}],
        },
        "pair_y": {
            "id": "pair_y",
            "status": "VERIFIED",
            "applies_when": ["all"],
            "edges": [{"relation": "SUPERSEDES", "target": "pair_x"}],
        },
        "contra_claim": {"id": "contra_claim", "status": "PROPOSED", "applies_when": ["nfs"], "edges": []},
        "contra_truth": {
            "id": "contra_truth",
            "status": "VERIFIED",
            "applies_when": ["nfs"],
            "edges": [{"relation": "CONTRADICTS", "target": "contra_claim"}],
        },
        "exp_old": {"id": "exp_old", "status": "VERIFIED", "applies_when": ["all"], "expires_day": 50, "edges": []},
        "fut_new": {"id": "fut_new", "status": "VERIFIED", "applies_when": ["all"], "valid_from_day": 150, "edges": []},
        "valid_target": {"id": "valid_target", "status": "VERIFIED", "applies_when": ["all"], "edges": []},
        "stale_sup": {
            "id": "stale_sup",
            "status": "VERIFIED",
            "applies_when": ["all"],
            "evidence_hashes": {"cfg.py": "sha_old"},
            "edges": [{"relation": "SUPERSEDES", "target": "valid_target"}],
        },
    }

    return [
        {
            "name": "tier3_evolution_v2",
            "nodes": t3_nodes,
            "context": {"streaming_v3", "multi_process", "prod", "python_3_12_plus"},
            "now_day": 100,
            "file_hashes": None,
            "pre_rollback_nodes": None,
        },
        {
            "name": "adv_multi_branch_diamond",
            "nodes": adv_multi_branch,
            "context": {"prod_x86"},
            "now_day": 100,
            "file_hashes": None,
            "pre_rollback_nodes": None,
        },
        {
            "name": "adv_rollback_cascade",
            "nodes": adv_rollback,
            "context": {"prod"},
            "now_day": 100,
            "file_hashes": None,
            "pre_rollback_nodes": rb_pre_snapshot,
        },
        {
            "name": "adv_cycle_contradiction_temporal",
            "nodes": adv_cycle_contra,
            "context": {"all", "nfs"},
            "now_day": 100,
            "file_hashes": {"cfg.py": "sha_new"},
            "pre_rollback_nodes": None,
        },
    ]


def _eval_scenario(scenario: dict[str, Any], seeds: list[int]) -> dict[str, Any]:
    nodes = scenario["nodes"]
    ctx = scenario["context"]
    now_day = scenario["now_day"]
    f_hashes = scenario["file_hashes"]
    pre_rb = scenario["pre_rollback_nodes"]

    base_raw = exp_d.resolve_lineage(nodes, ctx, now_day=now_day, file_hashes=f_hashes)
    base_sig = _canonical_signature(base_raw)
    base_canon = resolve_lineage_canonical(nodes, ctx, now_day=now_day, file_hashes=f_hashes)
    base_canon_sha = rigor_utils.sha256_obj(base_canon)

    pre_rb_active = (
        frozenset(resolve_lineage_canonical(pre_rb, ctx, now_day=now_day, file_hashes=f_hashes)["active"])
        if pre_rb is not None
        else None
    )

    events = _graph_to_events(nodes)
    modes = ("node_edge_shuffle", "event_order_shuffle")
    mode_results: dict[str, Any] = {}

    for mode in modes:
        raw_sig_matches = 0
        canon_eq_matches = 0
        canon_sha_set: set[str] = set()
        raw_reasons_key_orders: set[tuple[str, ...]] = set()
        raw_reasons_items_sets: set[frozenset[tuple[str, str]]] = set()
        raw_cycles_orders: set[tuple[tuple[str, ...], ...]] = set()
        rollback_fidelity_hits = 0

        for s in seeds:
            if mode == "node_edge_shuffle":
                g = _shuffle_graph(nodes, seed=s)
            else:
                g = _replay_events_arrival_order(events, seed=1000 + s)

            r_raw = exp_d.resolve_lineage(g, ctx, now_day=now_day, file_hashes=f_hashes)
            r_canon = resolve_lineage_canonical(g, ctx, now_day=now_day, file_hashes=f_hashes)

            if _canonical_signature(r_raw) == base_sig:
                raw_sig_matches += 1
            if _canonical_signature(r_canon) == base_sig:
                canon_eq_matches += 1
            canon_sha_set.add(rigor_utils.sha256_obj(r_canon))

            raw_reasons_key_orders.add(tuple(r_raw["reasons"].keys()))
            raw_reasons_items_sets.add(frozenset(r_raw["reasons"].items()))
            raw_cycles_orders.add(tuple(tuple(c) for c in r_raw["cycles"]))

            if pre_rb_active is not None:
                if frozenset(r_raw["active"]) == pre_rb_active and frozenset(r_canon["active"]) == pre_rb_active:
                    rollback_fidelity_hits += 1

        n = len(seeds)
        entry: dict[str, Any] = {
            "n_seeds": n,
            "raw_canonical_set_invariance": rigor_utils.wilson_ci(raw_sig_matches, n),
            "canonical_resolver_equivalence": rigor_utils.wilson_ci(canon_eq_matches, n),
            "canonical_resolver_exact_json_variants": len(canon_sha_set),
            "canonical_resolver_byte_invariant": len(canon_sha_set) == 1,
            "raw_reasons_key_order_variants": len(raw_reasons_key_orders),
            "raw_reasons_value_set_variants": len(raw_reasons_items_sets),
            "raw_cycles_order_variants": len(raw_cycles_orders),
        }
        if pre_rb_active is not None:
            entry["rollback_restoration_fidelity"] = rigor_utils.wilson_ci(rollback_fidelity_hits, n)
        mode_results[mode] = entry

    return {
        "node_count": len(nodes),
        "edge_count": sum(len(n.get("edges", [])) for n in nodes.values()),
        "baseline_canonical_signature": base_sig,
        "baseline_canonical_sha256": base_canon_sha,
        "modes": mode_results,
    }


def run_all(n_seeds: int = 50) -> dict[str, Any]:
    """Run order-sensitivity and rollback fidelity suite across 50 seeds.

    Does NOT write to research/EXPERIMENT_LEDGER.jsonl.
    """
    seeds = list(range(n_seeds))
    scenarios = _build_scenarios()
    results = {sc["name"]: _eval_scenario(sc, seeds) for sc in scenarios}
    t3_sha = rigor_utils.sha256_file(Path("benchmarks/drafts/tier3_evolution_v2.json"))
    return {
        "n_seeds": n_seeds,
        "seeds": [0, n_seeds - 1],
        "dataset_hashes": {"tier3_evolution_v2.json": t3_sha},
        "scenarios": results,
    }


def main() -> int:
    res = run_all(n_seeds=50)
    out_path = Path("experiments/antigravity/out_exp_d2_evolution_order.json")
    config = {"n_seeds": res["n_seeds"], "seed_range": "0..49", "modes": ["node_edge_shuffle", "event_order_shuffle"]}

    all_set_inv = all(
        m["raw_canonical_set_invariance"]["hits"] == res["n_seeds"]
        and m["canonical_resolver_byte_invariant"] is True
        for sc in res["scenarios"].values()
        for m in sc["modes"].values()
    )
    rb_hits = res["scenarios"]["adv_rollback_cascade"]["modes"]["node_edge_shuffle"]["rollback_restoration_fidelity"]
    t3_reasons_v = res["scenarios"]["tier3_evolution_v2"]["modes"]["node_edge_shuffle"]["raw_reasons_value_set_variants"]
    cyc_v = res["scenarios"]["adv_cycle_contradiction_temporal"]["modes"]["node_edge_shuffle"]["raw_cycles_order_variants"]
    summary = (
        f"all_canonical_set_invariant={all_set_inv} across 50 seeds x 4 graphs x 2 shuffle modes; "
        f"tier3_v2 raw_reasons_value_variants={t3_reasons_v}; cycle_raw_variants={cyc_v}; "
        f"rollback_fidelity={rb_hits['hits']}/{rb_hits['total']}"
    )
    record = rigor_utils.record_experiment(
        exp_id="exp_d2_evolution_order",
        track="D2",
        script="experiments/antigravity/exp_d2_evolution_order.py",
        config=config,
        dataset_hashes=res["dataset_hashes"],
        metrics=res["scenarios"],
        summary=summary,
        repro_cmd="python3 -m experiments.antigravity.exp_d2_evolution_order",
        out_path=out_path,
        ledger_path=None,
    )
    print(json.dumps(record, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
