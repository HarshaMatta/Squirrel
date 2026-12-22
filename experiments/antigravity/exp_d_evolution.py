"""Track D: Transitive knowledge evolution, anti-propagation barriers, cycles, rollback, invalidation."""
from __future__ import annotations

import hashlib
import json
from collections import deque
from pathlib import Path


def detect_cycles(nodes: dict[str, dict], relations: set[str]) -> list[list[str]]:
    """Return any directed cycles formed by the specified relation types."""
    cycles = []
    color = {nid: 0 for nid in nodes}  # 0=white, 1=gray, 2=black
    path: list[str] = []

    def dfs(u: str):
        color[u] = 1
        path.append(u)
        for e in nodes[u].get("edges", []):
            if e["relation"] not in relations:
                continue
            v = e["target"]
            if v not in color:
                continue
            if color[v] == 1:
                idx = path.index(v)
                cycles.append(path[idx:] + [v])
            elif color[v] == 0:
                dfs(v)
        path.pop()
        color[u] = 2

    for nid in nodes:
        if color[nid] == 0:
            dfs(nid)
    return cycles


def effective_status(node: dict, current_file_hashes: dict[str, str] | None = None) -> str:
    """Compute truth status from receipt + evidence hash freshness (no self-attestation)."""
    if node.get("rolled_back"):
        return "ROLLED_BACK"
    if node.get("status") != "VERIFIED":
        return node.get("status", "PROPOSED")
    if current_file_hashes and node.get("evidence_hashes"):
        for fpath, expected_sha in node["evidence_hashes"].items():
            if fpath in current_file_hashes and current_file_hashes[fpath] != expected_sha:
                return "UNCONFIRMED"
    return "VERIFIED"


def resolve_lineage(
    nodes: dict[str, dict],
    context: set[str],
    *,
    now_day: int = 100,
    file_hashes: dict[str, str] | None = None,
    transitive_improves: bool = True,
    stop_at_unverified: bool = True,
) -> dict:
    """Resolve active nodes using transitive IMPROVES_ON closure + anti-propagation barriers."""
    statuses = {nid: effective_status(n, file_hashes) for nid, n in nodes.items()}
    cycles = detect_cycles(nodes, {"SUPERSEDES", "IMPROVES_ON"})
    cycle_nodes = {nid for cyc in cycles for nid in cyc}

    dropped: set[str] = set()
    kept_reason: dict[str, str] = {}

    # 1. Temporal expiration & rollback
    for nid, n in nodes.items():
        if statuses[nid] == "ROLLED_BACK":
            dropped.add(nid)
        if n.get("expires_day") is not None and now_day > n["expires_day"]:
            dropped.add(nid)
        if n.get("valid_from_day") is not None and now_day < n["valid_from_day"]:
            dropped.add(nid)

    # 2. Simultaneous direct SUPERSEDES retirement over all non-cycle, non-dropped nodes (G5 fix).
    # Computing retirements in a separate set prevents loop-order / node-rename dependence
    # when c SUPERSEDES b and b SUPERSEDES a (always yields only c across all permutations!).
    sup_dropped: set[str] = set()
    for nid, n in nodes.items():
        if nid in cycle_nodes or nid in dropped:
            continue
        for e in n.get("edges", []):
            if e["relation"] != "SUPERSEDES":
                continue
            tgt = e["target"]
            if tgt not in nodes:
                continue
            if statuses[nid] == "VERIFIED" and statuses[tgt] != "ROLLED_BACK":
                # Only supersede if scopes overlap or superseder applies to 'all'
                n_sc = set(n.get("applies_when", ["all"]))
                t_sc = set(nodes[tgt].get("applies_when", ["all"]))
                if "all" in n_sc or t_sc <= n_sc or (n_sc & context and t_sc & context):
                    sup_dropped.add(tgt)
            elif statuses[nid] != "VERIFIED" and statuses[tgt] == "VERIFIED":
                sup_dropped.add(nid)
    dropped.update(sup_dropped)

    # 3. IMPROVES_ON: single-hop vs transitive lineage closure with anti-propagation barrier
    def ancestors(start: str) -> set[str]:
        seen = set()
        q = deque([start])
        while q:
            cur = q.popleft()
            for e in nodes[cur].get("edges", []):
                if e["relation"] != "IMPROVES_ON":
                    continue
                tgt = e["target"]
                if tgt not in nodes or tgt in seen or tgt in cycle_nodes:
                    continue
                # Anti-propagation barrier: do not bridge across incompatible branch tags
                if nodes[cur].get("branch") and nodes[tgt].get("branch") and nodes[cur]["branch"] != nodes[tgt]["branch"]:
                    continue
                # Anti-propagation barrier: do not propagate through unverified intermediate
                if stop_at_unverified and cur != start and statuses[cur] != "VERIFIED":
                    continue
                seen.add(tgt)
                if transitive_improves:
                    q.append(tgt)
        return seen

    for nid, n in nodes.items():
        if nid in dropped or nid in cycle_nodes:
            continue
        if statuses[nid] != "VERIFIED":
            continue
        n_match = bool(set(n.get("applies_when", [])) & context)
        for anc in ancestors(nid):
            if anc in dropped:
                continue
            a_match = bool(set(nodes[anc].get("applies_when", [])) & context)
            if n_match and not a_match:
                dropped.add(anc)
                kept_reason[nid] = f"matched context; transitively replaced {anc}"
            elif a_match and not n_match:
                dropped.add(nid)
                kept_reason[anc] = f"matched context; kept predecessor over {nid}"

    active = {nid for nid in nodes if nid not in dropped}
    return {"active": sorted(active), "dropped": sorted(dropped), "statuses": statuses, "cycles": cycles, "reasons": kept_reason}


def reconcile_duplicates(notes: list[dict]) -> dict:
    """Group exact duplicates ONLY when normalized summary, scope, branch, and evidence match (G5 fix)."""
    buckets: dict[str, dict] = {}
    for n in notes:
        norm = " ".join(n["summary"].lower().split())
        scope_key = tuple(sorted(n.get("applies_when", ["all"])))
        branch_key = str(n.get("branch", ""))
        ev_key = tuple(sorted((n.get("evidence_hashes") or {}).items()))
        key_payload = json.dumps([norm, scope_key, branch_key, ev_key], separators=(",", ":"))
        h = hashlib.sha256(key_payload.encode("utf-8")).hexdigest()[:12]
        if h not in buckets:
            buckets[h] = {
                "canonical_id": n["id"],
                "merged_ids": [n["id"]],
                "authors": {n["author"]},
                "verified": n.get("status") == "VERIFIED",
                "applies_when": list(scope_key),
                "branch": branch_key,
            }
        else:
            b = buckets[h]
            b["merged_ids"].append(n["id"])
            b["authors"].add(n["author"])
            b["verified"] = b["verified"] or (n.get("status") == "VERIFIED")
    return {k: {**v, "authors": sorted(v["authors"]), "independent_count": len(v["authors"])} for k, v in buckets.items()}


def update_promotion(stats: dict, *, cross_author_success: bool = False, unused_pull: bool = False, harmful_pull: bool = False) -> dict:
    s = dict(stats)
    if cross_author_success:
        s["tier"] = "shared_promoted"
        s["bad_pulls"] = 0
    if unused_pull or harmful_pull:
        s["bad_pulls"] = s.get("bad_pulls", 0) + 1
        if s["bad_pulls"] >= 3:
            s["tier"] = "demoted"
    return s


def run_suite() -> dict:
    t3v2 = json.loads(Path("benchmarks/drafts/tier3_evolution_v2.json").read_text())
    t3_nodes = {n["id"]: n for n in t3v2["nodes"]}
    results = {}

    # Test 1: Fixes t3_12_chain_v1_preserved! (transitive vs single-hop)
    single = resolve_lineage(t3_nodes, {"legacy_importer_v1"}, transitive_improves=False)
    trans = resolve_lineage(t3_nodes, {"legacy_importer_v1"}, transitive_improves=True)
    results["t3_12_single_hop_drops_v3"] = ("n_csv_v3" not in single["active"])
    results["t3_12_transitive_drops_v3"] = ("n_csv_v3" not in trans["active"] and "n_csv_v1" in trans["active"])

    # Test 2: Anti-propagation across incompatible branch tags
    branch_nodes = {
        "a": {"status": "VERIFIED", "applies_when": ["v1"], "branch": "main", "edges": []},
        "b": {"status": "VERIFIED", "applies_when": ["v2_linux"], "branch": "linux", "edges": [{"relation": "IMPROVES_ON", "target": "a"}]},
        "c": {"status": "VERIFIED", "applies_when": ["v2_macos"], "branch": "macos", "edges": [{"relation": "IMPROVES_ON", "target": "b"}]},
    }
    br = resolve_lineage(branch_nodes, {"v2_macos"}, transitive_improves=True)
    # c must NOT transitively drop a (different branch)
    results["anti_prop_branch_barrier"] = ("c" in br["active"] and "a" in br["active"])

    # Test 3: Anti-propagation through unverified intermediate
    unv_nodes = {
        "a": {"status": "VERIFIED", "applies_when": ["old"], "edges": []},
        "b": {"status": "PROPOSED", "applies_when": ["mid"], "edges": [{"relation": "IMPROVES_ON", "target": "a"}]},
        "c": {"status": "VERIFIED", "applies_when": ["new"], "edges": [{"relation": "IMPROVES_ON", "target": "b"}]},
    }
    unv_stop = resolve_lineage(unv_nodes, {"new"}, transitive_improves=True, stop_at_unverified=True)
    unv_leak = resolve_lineage(unv_nodes, {"new"}, transitive_improves=True, stop_at_unverified=False)
    results["anti_prop_unverified_barrier"] = ("a" in unv_stop["active"]) and ("a" not in unv_leak["active"])

    # Test 4: Cycle detection rejects A -> B -> A SUPERSEDES loop
    cyc_nodes = {
        "x": {"status": "VERIFIED", "applies_when": ["all"], "edges": [{"relation": "SUPERSEDES", "target": "y"}]},
        "y": {"status": "VERIFIED", "applies_when": ["all"], "edges": [{"relation": "SUPERSEDES", "target": "x"}]},
    }
    cyc = resolve_lineage(cyc_nodes, {"all"})
    results["cycle_detected_and_preserved"] = (len(cyc["cycles"]) == 1 and set(cyc["active"]) == {"x", "y"})

    # Test 5: Knowledge rollback restores predecessor
    rb_nodes = {
        "v1": {"status": "VERIFIED", "applies_when": ["all"], "edges": []},
        "v2": {"status": "VERIFIED", "applies_when": ["all"], "rolled_back": True, "edges": [{"relation": "SUPERSEDES", "target": "v1"}]},
    }
    rb = resolve_lineage(rb_nodes, {"all"})
    results["rollback_restores_v1"] = (rb["active"] == ["v1"])

    # Test 6: Evidence file hash invalidation downgrades VERIFIED -> UNCONFIRMED
    inv_nodes = {
        "f1": {"status": "VERIFIED", "applies_when": ["all"], "evidence_hashes": {"auth.py": "aaa"}, "edges": []}
    }
    inv = resolve_lineage(inv_nodes, {"all"}, file_hashes={"auth.py": "bbb"})
    results["evidence_invalidation_unconfirmed"] = (inv["statuses"]["f1"] == "UNCONFIRMED")

    # Test 7: Temporal validity window
    tmp_nodes = {
        "exp": {"status": "VERIFIED", "applies_when": ["all"], "expires_day": 50, "edges": []},
        "fut": {"status": "VERIFIED", "applies_when": ["all"], "valid_from_day": 150, "edges": []},
        "cur": {"status": "VERIFIED", "applies_when": ["all"], "valid_from_day": 1, "expires_day": 200, "edges": []},
    }
    tmp = resolve_lineage(tmp_nodes, {"all"}, now_day=100)
    results["temporal_window_filter"] = (tmp["active"] == ["cur"])

    # Test 8: Duplicate reconciliation + independent discovery count
    dups = reconcile_duplicates([
        {"id": "n1", "author": "alice", "summary": "Pin   foo-codec<2.0 on Python 3.11", "status": "PROPOSED"},
        {"id": "n2", "author": "bob", "summary": "pin foo-codec<2.0 on python 3.11", "status": "VERIFIED"},
    ])
    only = next(iter(dups.values()))
    results["duplicate_reconciliation"] = (only["independent_count"] == 2 and only["verified"] is True)

    # Test 9: Promotion & 3-strike demotion
    p0 = {"tier": "task_local", "bad_pulls": 0}
    p1 = update_promotion(p0, cross_author_success=True)
    p2 = update_promotion(update_promotion(update_promotion(p1, unused_pull=True), unused_pull=True), harmful_pull=True)
    results["promotion_and_3strike_demotion"] = (p1["tier"] == "shared_promoted" and p2["tier"] == "demoted")

    # Test 10: Conditional supersession preserves older when scope narrower
    cond_sup = {
        "old": {"status": "VERIFIED", "applies_when": ["legacy", "modern"], "edges": []},
        "new": {"status": "VERIFIED", "applies_when": ["modern"], "edges": [{"relation": "SUPERSEDES", "target": "old"}]},
    }
    cs = resolve_lineage(cond_sup, {"legacy"})
    results["conditional_supersession_keeps_legacy"] = ("old" in cs["active"])

    # Overall summary
    passed = sum(1 for v in results.values() if v is True)
    return {"passed": f"{passed}/{len(results)}", "checks": results}


def main() -> int:
    res = run_suite()
    print(json.dumps(res, indent=2))
    Path("experiments/antigravity/out_exp_d_evolution.json").write_text(json.dumps(res, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
