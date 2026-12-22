"""Phase 3 ontology ablation & Phase 7-style multi-hop traversal bake-off prototype."""
from __future__ import annotations

import json
import re
from collections import deque
from pathlib import Path

ALL_RELATIONS = ("SUPERSEDES", "IMPROVES_ON", "ALTERNATIVE_TO", "DEPENDS_ON", "CONTRADICTS")
STOP = {"the", "a", "an", "for", "to", "of", "in", "on", "is", "are", "should", "which", "what", "how", "can", "we", "do", "need", "and", "our"}


def _toks(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9_.+-]+", text.lower()) if w not in STOP and len(w) > 1}


def query_ontology(data: dict, q: dict, enabled_relations: set[str], use_truth_rules: bool = True) -> dict:
    """Deterministic prototype evaluating typed relation & truth-rule effects."""
    nodes = {n["id"]: n for n in data["nodes"]}
    q_toks = _toks(q["query"])
    q_ctx = set(q["context"])

    # Stage 1: lexical candidate recall (threshold >= 2 shared tokens)
    candidates = set()
    for nid, n in nodes.items():
        ov = len(q_toks & _toks(n["summary"]))
        if ov >= 2:
            candidates.add(nid)

    # Stage 2: expand DEPENDS_ON prerequisites if enabled
    if "DEPENDS_ON" in enabled_relations:
        added = True
        while added:
            added = False
            for nid in list(candidates):
                for e in nodes[nid]["edges"]:
                    if e["relation"] == "DEPENDS_ON" and e["target"] not in candidates:
                        candidates.add(e["target"])
                        added = True

    # Stage 3: truth rules over enabled relations
    dropped: set[str] = set()
    conflicts: set[str] = set()
    if use_truth_rules:
        # Unverified PROPOSED nodes cannot supersede VERIFIED nodes
        if "SUPERSEDES" in enabled_relations:
            for nid, n in nodes.items():
                for e in n["edges"]:
                    if e["relation"] == "SUPERSEDES":
                        tgt = e["target"]
                        if n["status"] == "VERIFIED":
                            dropped.add(tgt)
                        else:
                            # Unverified superseder itself must not win over verified target
                            dropped.add(nid)
        # IMPROVES_ON: keep only the node whose applies_when matches requester context
        if "IMPROVES_ON" in enabled_relations:
            for nid, n in nodes.items():
                for e in n["edges"]:
                    if e["relation"] == "IMPROVES_ON":
                        tgt = e["target"]
                        n_match = bool(set(n["applies_when"]) & q_ctx)
                        t_match = bool(set(nodes[tgt]["applies_when"]) & q_ctx)
                        if n_match and not t_match:
                            dropped.add(tgt)
                        elif t_match and not n_match:
                            dropped.add(nid)
        # ALTERNATIVE_TO: prefer context-matching alternative
        if "ALTERNATIVE_TO" in enabled_relations:
            for nid, n in nodes.items():
                for e in n["edges"]:
                    if e["relation"] == "ALTERNATIVE_TO":
                        tgt = e["target"]
                        n_match = bool(set(n["applies_when"]) & q_ctx)
                        t_match = bool(set(nodes[tgt]["applies_when"]) & q_ctx)
                        if n_match and not t_match:
                            dropped.add(tgt)
                        elif t_match and not n_match:
                            dropped.add(nid)
        # CONTRADICTS: flag conflict; drop unverified conflicting side when verified side exists
        if "CONTRADICTS" in enabled_relations:
            for nid, n in nodes.items():
                for e in n["edges"]:
                    if e["relation"] == "CONTRADICTS":
                        tgt = e["target"]
                        if n["status"] == "VERIFIED" and nodes[tgt]["status"] != "VERIFIED":
                            conflicts.add(tgt)
                        elif nodes[tgt]["status"] == "VERIFIED" and n["status"] != "VERIFIED":
                            conflicts.add(nid)

    final = candidates - dropped
    must_in = set(q["must_include"])
    must_out = set(q["must_exclude"])
    ok_in = must_in <= final
    ok_out = not (must_out & final)
    # Conflict label check: any unverified contradictory node left in must be flagged
    conf_req = set(q.get("must_label_conflict_if_present", []))
    ok_conf = ((conf_req & final) <= conflicts)
    passed = ok_in and ok_out and ok_conf
    return {"id": q["id"], "passed": passed, "returned": sorted(final), "missing": sorted(must_in - final), "forbidden_hit": sorted(must_out & final)}


def run_ablation(tier3_path: Path) -> dict:
    data = json.loads(tier3_path.read_text(encoding="utf-8"))
    configs: list[tuple[str, set[str], bool]] = [
        ("flat_lexical", set(), False),
        ("typed_full", set(ALL_RELATIONS), True),
    ]
    for rel in ALL_RELATIONS:
        configs.append((f"minus_{rel}", set(ALL_RELATIONS) - {rel}, True))

    summary = {}
    for name, rels, rules in configs:
        res = [query_ontology(data, q, rels, rules) for q in data["queries"]]
        passed = sum(r["passed"] for r in res)
        failed_ids = [r["id"] for r in res if not r["passed"]]
        summary[name] = {"passed": f"{passed}/{len(res)}", "rate": round(passed / len(res), 3), "failed_queries": failed_ids}
    return summary


def traverse_two_hop(nodes: dict, start: str, target: str) -> dict:
    visited = {start}
    actions = 0
    q = deque([(start, 0)])
    while q:
        cur, depth = q.popleft()
        if cur == target:
            return {"found": True, "actions": actions, "visited": len(visited)}
        if depth >= 2:
            continue
        for nxt in nodes[cur]["edges"]:
            actions += 1
            if nxt not in visited:
                visited.add(nxt)
                q.append((nxt, depth + 1))
    return {"found": False, "actions": actions, "visited": len(visited)}


def traverse_beam(nodes: dict, start: str, target: str, width: int = 2, max_depth: int = 3) -> dict:
    visited = {start}
    actions = 0
    frontier = [start]
    for depth in range(max_depth + 1):
        if target in frontier:
            return {"found": True, "actions": actions, "visited": len(visited)}
        if depth == max_depth:
            break
        candidates = []
        for cur in frontier:
            for nxt in nodes[cur]["edges"]:
                actions += 1
                if nxt not in visited:
                    visited.add(nxt)
                    # Simple non-oracle heuristic: prefer nodes with outgoing edges (not dead leaves)
                    score = len(nodes[nxt]["edges"])
                    candidates.append((score, nxt))
        candidates.sort(key=lambda x: x[0], reverse=True)
        frontier = [nxt for _, nxt in candidates[:width]]
        if not frontier:
            break
    return {"found": target in frontier, "actions": actions, "visited": len(visited)}


def traverse_walker(nodes: dict, start: str, target: str, max_actions: int = 12) -> dict:
    """DFS/backtracking walker capped at max_actions edge inspections."""
    visited = {start}
    stack = [start]
    actions = 0
    while stack and actions < max_actions:
        cur = stack.pop()
        if cur == target:
            return {"found": True, "actions": actions, "visited": len(visited)}
        for nxt in reversed(nodes[cur]["edges"]):
            actions += 1
            if nxt not in visited:
                visited.add(nxt)
                stack.append(nxt)
            if actions >= max_actions:
                break
    return {"found": target in visited, "actions": actions, "visited": len(visited)}


def run_traversal_bakeoff(tier5_path: Path) -> dict:
    data = json.loads(tier5_path.read_text(encoding="utf-8"))
    nodes = {n["id"]: n for n in data["nodes"]}
    out = {}
    for name, fn in (
        ("two_hop_bfs", traverse_two_hop),
        ("beam_w2_d3", traverse_beam),
        ("walker_cap12", traverse_walker),
    ):
        task_res = {}
        hits = 0
        for t in data["tasks"]:
            r = fn(nodes, t["start"], t["target"])
            hits += int(r["found"])
            task_res[t["id"]] = r
        out[name] = {"recall": f"{hits}/{len(data['tasks'])}", "tasks": task_res}
    return out


def main() -> int:
    root = Path(__file__).resolve().parent.parent.parent
    print("=== ONTOLOGY ABLATION (Tier 3) ===")
    print(json.dumps(run_ablation(root / "benchmarks/drafts/tier3_evolution_v1.json"), indent=2))
    print("=== TRAVERSAL BAKE-OFF (Tier 5) ===")
    print(json.dumps(run_traversal_bakeoff(root / "benchmarks/drafts/tier5_multihop_v1.json"), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
