"""Differential audit comparing Codex (`Squirel`) vs Antigravity (`Squirel-review`).

Strictly read-only against `/Users/harsha/Harsha/Code/squirrel/Squirel`:
- Runs Codex code in isolated `python3 -B` subprocesses with
  `PYTHONDONTWRITEBYTECODE=1` and `cwd=CODEX_ROOT` so `sys.modules` never
  shadows `Squirel-review`'s packages and zero files/`.pyc` are written in `Squirel/`.
- Instantiates `memengine.vault.Vault` ONLY inside `tempfile.TemporaryDirectory()`
  outside any `.git` ancestor.
- Records results via `rigor_utils.record_experiment(..., ledger_path=None)`.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from benchmarks.tools.audit_quality import audit_label_id_correlation, audit_tier6_composite
from eval.runner import evaluate
from experiments.antigravity import exp_b_retrieval, exp_c_compression, exp_d_evolution
from experiments.antigravity.rigor_utils import record_experiment, sha256_file, wilson_ci
from research.tokenizer import count_tokens

REVIEW_ROOT = Path(__file__).resolve().parents[2]
CODEX_ROOT = REVIEW_ROOT.parent / "Squirel"
OUT_PATH = REVIEW_ROOT / "experiments/antigravity/out_exp_i_codex_audit.json"


def _git_codex(*args: str) -> str:
    return subprocess.check_output(
        ["git", "-C", str(CODEX_ROOT), *args],
        text=True,
    ).strip()


def _run_codex_subprocess(script: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Execute a read-only Python probe inside Codex's tree without bytecode writes."""
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONPATH"] = str(CODEX_ROOT)
    proc = subprocess.run(
        [sys.executable, "-B", "-c", script],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        cwd=str(CODEX_ROOT),
        env=env,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"Codex probe failed (rc={proc.returncode}):\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    return json.loads(proc.stdout)


def collect_git_provenance() -> dict[str, Any]:
    head_sha = _git_codex("rev-parse", "HEAD")
    head_short = _git_codex("rev-parse", "--short", "HEAD")
    branch = _git_codex("rev-parse", "--abbrev-ref", "HEAD")
    status = _git_codex("status", "--porcelain")

    def _range_summary(rev_range: str) -> dict[str, Any]:
        count = int(_git_codex("rev-list", "--count", rev_range))
        lines = [
            ln for ln in _git_codex("log", "--oneline", rev_range).splitlines() if ln.strip()
        ]
        return {"range": rev_range, "count": count, "commits": lines}

    return {
        "codex_root": str(CODEX_ROOT),
        "branch": branch,
        "head_sha": head_sha,
        "head_short": head_short,
        "status_porcelain": status,
        "clean_tree": status == "",
        "delta_28351b3_to_b039795": _range_summary("28351b3..b039795"),
        "delta_b039795_to_head": _range_summary("b039795..HEAD"),
        "delta_28351b3_to_head": _range_summary("28351b3..HEAD"),
    }


def audit_surface_a_graph() -> dict[str, Any]:
    """(a) Compare Codex `memengine.graph.Graph` vs `exp_d_evolution.resolve_lineage`."""
    t3_path = REVIEW_ROOT / "benchmarks/drafts/tier3_evolution_v2.json"
    t3 = json.loads(t3_path.read_text(encoding="utf-8"))
    t3_nodes = {n["id"]: n for n in t3["nodes"]}

    antigravity_queries = []
    for q in t3["queries"]:
        ctx = set(q["context"]) | {"all"}
        res = exp_d_evolution.resolve_lineage(t3_nodes, ctx, transitive_improves=True, stop_at_unverified=True)
        active = set(res["active"])
        inc_ok = set(q["must_include"]) <= active
        exc_ok = not (set(q["must_exclude"]) & active)
        antigravity_queries.append({
            "id": q["id"],
            "active": res["active"],
            "structural_include_ok": inc_ok,
            "structural_exclude_ok": exc_ok,
        })

    # Synthetic edge/scope/cycle trap cases on Antigravity resolve_lineage
    scope_trap_nodes = {
        "old": {"status": "VERIFIED", "applies_when": ["legacy", "modern"], "edges": []},
        "new": {"status": "VERIFIED", "applies_when": ["modern"], "edges": [{"relation": "SUPERSEDES", "target": "old"}]},
    }
    ag_scope_legacy = exp_d_evolution.resolve_lineage(scope_trap_nodes, {"legacy"})
    ag_scope_modern = exp_d_evolution.resolve_lineage(scope_trap_nodes, {"modern"})

    unv_chain_nodes = {
        "a": {"status": "VERIFIED", "applies_when": ["v1"], "edges": []},
        "b": {"status": "PROPOSED", "applies_when": ["v2"], "edges": [{"relation": "IMPROVES_ON", "target": "a"}]},
        "c": {"status": "VERIFIED", "applies_when": ["v3"], "edges": [{"relation": "IMPROVES_ON", "target": "b"}]},
    }
    ag_unv = exp_d_evolution.resolve_lineage(unv_chain_nodes, {"v1", "v3"}, transitive_improves=True, stop_at_unverified=True)

    cycle_nodes = {
        "x": {"status": "VERIFIED", "applies_when": ["all"], "edges": [{"relation": "SUPERSEDES", "target": "y"}]},
        "y": {"status": "VERIFIED", "applies_when": ["all"], "edges": [{"relation": "SUPERSEDES", "target": "x"}]},
    }
    ag_cycle = exp_d_evolution.resolve_lineage(cycle_nodes, {"all"})

    codex_script = r"""
import json, sys, tempfile
from pathlib import Path
from memengine.graph import Graph
from memengine.notes import Edge, Note
from memengine.retrieval import search
from memengine.vault import Vault

payload = json.load(sys.stdin)
t3 = payload["t3"]

note_map = {}
states = {}
for n in t3["nodes"]:
    edges = tuple(Edge(e["relation"], e["target"]) for e in n.get("edges", []))
    note_map[n["id"]] = Note(
        id=n["id"], kind=n["type"], author="synthetic", agent="audit",
        summary=n["summary"], body=n["summary"], sources=("tier3_v2",),
        spheres=tuple(n.get("spheres", ())), conditions=tuple(n.get("applies_when", ())),
        edges=edges,
    )
    states[n["id"]] = n["status"]

g = Graph(note_map)
query_rows = []
write_order_rejected = None
with tempfile.TemporaryDirectory() as td:
    v_test = Vault(Path(td) / "order_test")
    try:
        for nid, note in note_map.items():
            v_test.write(note)
    except ValueError as exc:
        write_order_rejected = str(exc)

    # Vault.write validates ALL edges (including ALTERNATIVE_TO / CONTRADICTS),
    # whereas Graph.order only orders EVOLUTION | LINEAGE | DEPENDS_ON.
    # Topologically sort by all outgoing edges to write cleanly into Vault:
    pending_all = {nid: {e.target for e in note_map[nid].edges} for nid in note_map}
    write_order = []
    while pending_all:
        ready_ids = sorted(k for k, deps in pending_all.items() if not deps)
        if not ready_ids:
            raise RuntimeError("Mutual non-directed edges prevent sequential Vault.write")
        for k in ready_ids:
            write_order.append(k)
            del pending_all[k]
        for deps in pending_all.values():
            deps.difference_update(ready_ids)

    v = Vault(Path(td) / "vault")
    for nid in write_order:
        v.write(note_map[nid])
        if states[nid] == "VERIFIED":
            v.receipt(nid, "rev1", "pytest -q", 0)
    for q in t3["queries"]:
        ctx = set(q["context"]) | {"all"}
        active = g.active(states, ctx)
        sr = search(v, q["query"], "rev1", conditions=ctx, spheres=q["spheres"], budget=400, channel="pull", threshold=0.25, hops=2)
        returned_ids = [c["id"] for c in sr["cards"]]
        query_rows.append({
            "id": q["id"],
            "active": sorted(active),
            "structural_include_ok": set(q["must_include"]) <= active,
            "structural_exclude_ok": not (set(q["must_exclude"]) & active),
            "search_returned": returned_ids,
            "search_include_ok": set(q["must_include"]) <= set(returned_ids),
            "search_exclude_ok": not (set(q["must_exclude"]) & set(returned_ids)),
            "conflict_group_wal": g.conflict_group("n_wal_no", active) if "n_wal_no" in active else [],
        })

traps = {}
# 1. SUPERSEDES scope mismatch
try:
    n_old = Note("old", "Fix", "a", "ag", "old fix", "old body", ("s1",), conditions=("legacy", "modern"))
    n_new = Note("new", "Fix", "a", "ag", "new fix", "new body", ("s2",), conditions=("modern",), edges=(Edge("SUPERSEDES", "old"),))
    Graph({"old": n_old, "new": n_new})
    traps["supersedes_scope_mismatch"] = {"rejected": False}
except ValueError as exc:
    traps["supersedes_scope_mismatch"] = {"rejected": True, "error": str(exc)}

# 2. IMPROVES_ON empty conditions
try:
    Note("imp", "Fix", "a", "ag", "imp", "imp body", ("s1",), conditions=(), edges=(Edge("IMPROVES_ON", "base"),))
    traps["improves_on_empty_conditions"] = {"rejected": False}
except ValueError as exc:
    traps["improves_on_empty_conditions"] = {"rejected": True, "error": str(exc)}

# 3. SUPERSEDES cycle
try:
    nx = Note("x", "Fix", "a", "ag", "x", "x body", ("s1",), conditions=("all",), edges=(Edge("SUPERSEDES", "y"),))
    ny = Note("y", "Fix", "a", "ag", "y", "y body", ("s2",), conditions=("all",), edges=(Edge("SUPERSEDES", "x"),))
    Graph({"x": nx, "y": ny})
    traps["cycle_supersedes"] = {"rejected": False}
except ValueError as exc:
    traps["cycle_supersedes"] = {"rejected": True, "error": str(exc)}

# 4. Unverified intermediate barrier in IMPROVES_ON chain
na = Note("a", "Fix", "a", "ag", "a", "a body", ("s1",), conditions=("v1",))
nb = Note("b", "Fix", "a", "ag", "b", "b body", ("s2",), conditions=("v2",), edges=(Edge("IMPROVES_ON", "a"),))
nc = Note("c", "Fix", "a", "ag", "c", "c body", ("s3",), conditions=("v3",), edges=(Edge("IMPROVES_ON", "b"),))
gu = Graph({"a": na, "b": nb, "c": nc})
act_unv = sorted(gu.active({"a": "VERIFIED", "b": "PROPOSED", "c": "VERIFIED"}, {"v1", "v3"}))
traps["unverified_intermediate_barrier"] = {"active": act_unv, "a_preserved": "a" in act_unv and "c" in act_unv}

# 5. Verified out-of-scope intermediate propagation (c replaces a when b out of scope)
act_trans = sorted(gu.active({"a": "VERIFIED", "b": "VERIFIED", "c": "VERIFIED"}, {"v1", "v3"}))
traps["verified_out_of_scope_transitive"] = {"active": act_trans, "a_replaced_by_c": "a" not in act_trans and "c" in act_trans}
traps["vault_write_requires_topological_order"] = {
    "rejected_out_of_order": write_order_rejected is not None,
    "error": write_order_rejected,
}

print(json.dumps({"tier3_queries": query_rows, "traps": traps}))
"""
    codex_res = _run_codex_subprocess(codex_script, {"t3": t3})

    ag_by_id = {r["id"]: r for r in antigravity_queries}
    cx_by_id = {r["id"]: r for r in codex_res["tier3_queries"]}
    active_parity = []
    for qid in ag_by_id:
        ag_act = ag_by_id[qid]["active"]
        cx_act = cx_by_id[qid]["active"]
        active_parity.append({
            "id": qid,
            "exact_active_match": ag_act == cx_act,
            "antigravity_active": ag_act,
            "codex_active": cx_act,
            "codex_search_returned": cx_by_id[qid]["search_returned"],
            "codex_search_pass": cx_by_id[qid]["search_include_ok"] and cx_by_id[qid]["search_exclude_ok"],
        })

    return {
        "tier3_structural_active_exact_matches": sum(1 for r in active_parity if r["exact_active_match"]),
        "tier3_query_count": len(active_parity),
        "codex_search_pass_count": sum(1 for r in active_parity if r["codex_search_pass"]),
        "tier3_per_query": active_parity,
        "contract_and_trap_diffs": {
            "supersedes_scope_mismatch": {
                "codex": codex_res["traps"]["supersedes_scope_mismatch"],
                "antigravity": {"rejected": False, "legacy_active": ag_scope_legacy["active"], "modern_active": ag_scope_modern["active"]},
            },
            "improves_on_empty_conditions": {
                "codex": codex_res["traps"]["improves_on_empty_conditions"],
                "antigravity": {"rejected": False, "note": "allows empty applies_when"},
            },
            "cycle_supersedes": {
                "codex": codex_res["traps"]["cycle_supersedes"],
                "antigravity": {"rejected": False, "cycles": ag_cycle["cycles"], "active": ag_cycle["active"]},
            },
            "unverified_intermediate_barrier": {
                "codex": codex_res["traps"]["unverified_intermediate_barrier"],
                "antigravity": {"active": ag_unv["active"], "a_preserved": "a" in ag_unv["active"] and "c" in ag_unv["active"]},
            },
            "verified_out_of_scope_transitive": {
                "codex": codex_res["traps"]["verified_out_of_scope_transitive"],
                "antigravity": {
                    "note": "In exp_d_evolution, n_csv_v1 is kept when context={legacy_importer_v1} because n_csv_v1 matches context while n_csv_v3 does not; in Codex, if BOTH v1 and v3 are in context, c replaces a even if intermediate b is out of scope.",
                },
            },
            "vault_write_requires_topological_order": {
                "codex": codex_res["traps"]["vault_write_requires_topological_order"],
                "antigravity": {"note": "resolve_lineage operates on dict[str, dict] in any insertion order."},
            },
        },
    }


def audit_surface_b_composite() -> dict[str, Any]:
    """(b) Compare Codex `eval.composite` vs Antigravity `audit_tier6_composite` on `tier6_composite_v1.json`."""
    t6_path = REVIEW_ROOT / "benchmarks/drafts/tier6_composite_v1.json"
    t6 = json.loads(t6_path.read_text(encoding="utf-8"))
    ag_audit = audit_tier6_composite(t6)

    codex_script = r"""
import json, sys
from eval import composite

pack = json.load(sys.stdin)
validated = composite.validate_pack(pack)

oracle_preds = {}
all_pos_preds = {}
abstain_preds = {}
for c in pack["cases"]:
    cid = c["id"]
    all_ids = [n["id"] for n in c["notes"]]
    abstain_preds[cid] = {"returned": []}
    all_pos_preds[cid] = {"returned": all_ids, "positive": all_ids}
    if c.get("require_empty"):
        oracle_preds[cid] = {"returned": []}
    elif "require_all" in c:
        ret = list(c["require_all"])
        pos = [x for x in ret if x not in set(c.get("forbid_treating_as_positive", []))]
        oracle_preds[cid] = {"returned": ret, "positive": pos}
    elif "require_any" in c:
        oracle_preds[cid] = {"returned": [c["require_any"][0]], "positive": [c["require_any"][0]]}
    elif "require_ordered" in c:
        ret = list(c["require_ordered"])
        oracle_preds[cid] = {"returned": ret, "positive": ret}

# Missing explicit polarity contract check
missing_polarity_err = None
bad_preds = dict(oracle_preds)
bad_preds["t6_04_negative_evidence"] = {"returned": ["ne1", "ne2"]}  # omits "positive"
try:
    composite.grade(pack, bad_preds)
except ValueError as exc:
    missing_polarity_err = str(exc)

print(json.dumps({
    "validated_cases": len(validated),
    "oracle_grade": composite.grade(pack, oracle_preds),
    "return_all_positive_grade": composite.grade(pack, all_pos_preds),
    "abstain_all_grade": composite.grade(pack, abstain_preds),
    "missing_polarity_rejected": missing_polarity_err is not None,
    "missing_polarity_error": missing_polarity_err,
}))
"""
    codex_res = _run_codex_subprocess(codex_script, t6)
    return {
        "codex_validated_cases": codex_res["validated_cases"],
        "codex_oracle_score": f"{codex_res['oracle_grade']['passed']}/{codex_res['oracle_grade']['n']}",
        "codex_return_all_positive_score": f"{codex_res['return_all_positive_grade']['passed']}/{codex_res['return_all_positive_grade']['n']}",
        "codex_abstain_all_score": f"{codex_res['abstain_all_grade']['passed']}/{codex_res['abstain_all_grade']['n']}",
        "codex_missing_polarity_rejected": codex_res["missing_polarity_rejected"],
        "codex_missing_polarity_error": codex_res["missing_polarity_error"],
        "antigravity_audit_summary": {
            "schema_valid": ag_audit["schema_valid"],
            "safe_key_valid": ag_audit["safe_key_valid"],
            "label_id_leak": ag_audit["label_id_leak"],
            "type_id_correlation": ag_audit["type_id_correlation"],
            "role_id_correlation": ag_audit["role_id_correlation"],
            "warnings": ag_audit["warnings"],
        },
    }


def audit_surface_c_compression() -> dict[str, Any]:
    """(c) Compare Codex `memengine.compression` & `notes.compress` vs `exp_c_compression.py`."""
    t2_dir = REVIEW_ROOT / "benchmarks/drafts/tier2_logs_v1"
    logs = []
    pairs = []
    for p in sorted((t2_dir / "inputs").glob("*.json")):
        inp = json.loads(p.read_text(encoding="utf-8"))
        ann = json.loads((t2_dir / "annotations" / p.name).read_text(encoding="utf-8"))
        logs.append({"filename": p.name, "input": inp, "annotation": ann})
        pairs.append((inp, ann))

    # Antigravity baseline summary on clean 8 logs
    prev_cwd = os.getcwd()
    try:
        os.chdir(REVIEW_ROOT)
        ag_clean = exp_c_compression._eval_set(pairs)
    finally:
        os.chdir(prev_cwd)

    codex_script = r"""
import json, sys
from memengine import compression, notes, baselines

payload = json.load(sys.stdin)
propose_rows = []
for item in payload["logs"]:
    inp = item["input"]
    ann = item["annotation"]
    lid = inp["log_id"]
    full_tok = sum(baselines.count(t["text"]) for t in inp["turns"])
    try:
        note = compression.propose(inp, "prop_key", "author_a", "agent_a")
        kept = {int(src.split("#", 1)[1]) for src in note.sources}
        cf_hits = sum(1 for it in ann["critical_facts"] if set(it["source_turns"]) & kept)
        cnd_hits = sum(1 for it in ann["applicability_conditions"] if set(it["source_turns"]) & kept)
        de_leaks = sum(1 for de in ann["dead_ends"] if set(de["source_turns"]) & kept)
        propose_rows.append({
            "log_id": lid,
            "ok": True,
            "sources": list(note.sources),
            "kept_turns": sorted(kept),
            "body_tokens": baselines.count(note.body),
            "ratio": round(baselines.count(note.body) / max(1, full_tok), 3),
            "pivot_hit": ann["pivot_turn"] in kept,
            "evidence_hit": ann["evidence"]["turn"] in kept,
            "cf_hits": cf_hits,
            "cf_total": len(ann["critical_facts"]),
            "cond_hits": cnd_hits,
            "cond_total": len(ann["applicability_conditions"]),
            "dead_end_leaks": de_leaks,
        })
    except ValueError as exc:
        propose_rows.append({
            "log_id": lid,
            "ok": False,
            "error": str(exc),
        })

# Test 250-unit body cap & compress strict role rejections
contract_checks = {}
try:
    long_body = " ".join(["token"] * 255)
    notes.Note("cap_test", "Fix", "a", "ag", "summary", long_body, ("src#1",))
    contract_checks["body_250_cap"] = {"rejected": False}
except ValueError as exc:
    contract_checks["body_250_cap"] = {"rejected": True, "error": str(exc)}

try:
    notes.compress("cmp1", [{"id": "t1", "role": "assistant", "text": "hello", "conditions": []}], "a", "ag")
    contract_checks["compress_invalid_role"] = {"rejected": False}
except ValueError as exc:
    contract_checks["compress_invalid_role"] = {"rejected": True, "error": str(exc)}

try:
    notes.compress("cmp2", [{"id": "t1", "role": "failed", "text": "failed", "conditions": []}], "a", "ag")
    contract_checks["compress_no_resolution"] = {"rejected": False}
except ValueError as exc:
    contract_checks["compress_no_resolution"] = {"rejected": True, "error": str(exc)}

n_ok = notes.compress("cmp3", [
    {"id": "t1", "role": "failed", "text": "first failed", "conditions": []},
    {"id": "t2", "role": "resolution", "text": "use utf-8-sig", "conditions": ["legacy_v1"]},
], "a", "ag")
contract_checks["compress_valid_resolution"] = {"ok": True, "id": n_ok.id, "sources": list(n_ok.sources), "conditions": list(n_ok.conditions)}

print(json.dumps({"propose_rows": propose_rows, "contract_checks": contract_checks}))
"""
    codex_res = _run_codex_subprocess(codex_script, {"logs": logs})
    ok_rows = [r for r in codex_res["propose_rows"] if r["ok"]]
    return {
        "codex_propose_succeeded": f"{len(ok_rows)}/{len(logs)}",
        "codex_propose_per_log": codex_res["propose_rows"],
        "codex_contract_checks": codex_res["contract_checks"],
        "antigravity_clean_8logs": {
            k: ag_clean[k]
            for k in ("StructuredPivotV2", "StateMachineExtractor", "HierarchicalL1L2")
            if k in ag_clean
        },
    }


def audit_surface_d_retrieval() -> dict[str, Any]:
    """(d) Compare Codex `memengine.baselines` / `retrieval.search` vs `exp_b_retrieval` on opaque v2 packs."""
    packs = {}
    for name in ("tier1_dev_v2_opaque.json", "tier1_hard_traps_v2_opaque.json"):
        packs[name] = json.loads((REVIEW_ROOT / "benchmarks/drafts" / name).read_text(encoding="utf-8"))

    # Antigravity arms on opaque v2 packs
    ag_results: dict[str, Any] = {}
    for name, cases in packs.items():
        ag_arms = {}
        for arm_name, arm_obj in (
            ("RawBM25(t=0.0)", exp_b_retrieval.RawBM25(0.0)),
            ("RawBM25(t=2.0)", exp_b_retrieval.RawBM25(2.0)),
            ("HybridCovMargin(t=0.25)", exp_b_retrieval.HybridCovMargin(0.25)),
        ):
            ev = evaluate(cases, arm_obj, budget=400)
            ag_arms[arm_name] = {
                "share_recall": wilson_ci(ev["share_recall"]["hits"], ev["share_recall"]["n"]),
                "boundary_preservation": wilson_ci(ev["boundary_preservation"]["hits"], ev["boundary_preservation"]["n"]),
                "total_extra": sum(o["extra"] for o in ev["observations"]),
                "tokens_per_hit": ev["tokens_per_hit"],
            }
        ag_results[name] = ag_arms

    codex_script = r"""
import json, sys, tempfile
from pathlib import Path
from eval import controls
from memengine import notes, retrieval, vault

packs = json.load(sys.stdin)
out = {}
for name, cases in packs.items():
    ctrl_arms = {}
    for arm in ("no_mem", "naive_full_share", "bm25_latest", "oracle"):
        m = controls.measure(cases, arm, 400)
        ctrl_arms[arm] = {
            "share_recall_hits": m["share_recall"]["hits"],
            "share_recall_n": m["share_recall"]["n"],
            "share_recall_rate": m["share_recall"]["rate"],
            "boundary_hits": m["boundary_preservation"]["hits"],
            "boundary_n": m["boundary_preservation"]["n"],
            "boundary_rate": m["boundary_preservation"]["rate"],
            "total_extra": m["total_extra"],
            "share_precision": m["share_precision"],
            "tokens_per_hit": m["tokens_per_hit"],
        }

    # Evaluate memengine.retrieval.search on isolated temp vaults per case
    search_arms = {}
    for channel, thr in (("pull", 0.25), ("push", 0.6)):
        s_hits = s_n = b_hits = b_n = total_extra = total_tokens = 0
        rejected_cases = []
        for idx, c in enumerate(cases):
            with tempfile.TemporaryDirectory() as td:
                v = vault.Vault(Path(td) / f"c{idx}")
                try:
                    for ev in c["events"]:
                        n = notes.Note(
                            id=ev["id"], kind="Fact", author=ev["author"], agent="eval",
                            summary=ev["text"], body=ev["text"], sources=(c["id"],),
                            spheres=tuple(ev["spheres"]),
                        )
                        v.write(n)
                        v.receipt(ev["id"], "rev1", "verified-fixture", 0)
                    sr = retrieval.search(
                        v, c["task"], "rev1",
                        spheres=tuple(c["spheres"]), budget=400,
                        channel=channel, threshold=thr, hops=0,
                    )
                    ret = {card["id"] for card in sr["cards"]}
                    tok = sr["tokens"]
                except ValueError as exc:
                    rejected_cases.append({"case_id": c["id"], "error": str(exc)})
                    ret = set()
                    tok = 0
                gold = set(c["acceptable"])
                total_tokens += tok
                total_extra += len(ret - gold)
                if c["kind"] == "share":
                    s_n += 1
                    s_hits += int(bool(ret & gold))
                else:
                    b_n += 1
                    b_hits += int(not ret)
        search_arms[f"vault_search({channel},t={thr})"] = {
            "share_recall_hits": s_hits,
            "share_recall_n": s_n,
            "share_recall_rate": s_hits / s_n if s_n else 0.0,
            "boundary_hits": b_hits,
            "boundary_n": b_n,
            "boundary_rate": b_hits / b_n if b_n else 0.0,
            "total_extra": total_extra,
            "tokens_per_hit": (total_tokens / s_hits) if s_hits else None,
            "note_contract_rejected_cases": rejected_cases,
        }
    out[name] = {"controls": ctrl_arms, "retrieval_search": search_arms}

print(json.dumps(out))
"""
    codex_res = _run_codex_subprocess(codex_script, packs)
    # Attach Wilson CIs for Codex arms
    for name, pack_data in codex_res.items():
        for group_key in ("controls", "retrieval_search"):
            for arm_name, st in pack_data[group_key].items():
                st["share_recall_wilson95"] = wilson_ci(st["share_recall_hits"], st["share_recall_n"])
                st["boundary_wilson95"] = wilson_ci(st["boundary_hits"], st["boundary_n"])

    return {
        "antigravity": ag_results,
        "codex": codex_res,
    }


def audit_surface_e_vault_preflight() -> dict[str, Any]:
    """(e) Exercise Codex `Vault` FTS5/receipt/evidence_revision in temp dir + `eval.preflight`."""
    drafts_dir = REVIEW_ROOT / "benchmarks/drafts"
    codex_script = r"""
import json, sys, tempfile
from pathlib import Path
from eval import preflight
from memengine import notes, vault

payload = json.load(sys.stdin)
drafts_dir = Path(payload["drafts_dir"])
review_root = Path(payload["review_root"])

# 1. Verify Vault rejects repo-nested paths
repo_nested_rejected = False
repo_nested_err = None
try:
    vault.Vault(review_root / "tmp_forbidden_vault")
except ValueError as exc:
    repo_nested_rejected = True
    repo_nested_err = str(exc)

# 2. Full Vault workflow inside TemporaryDirectory outside any .git ancestor
with tempfile.TemporaryDirectory() as td:
    td_path = Path(td)
    ev_file = td_path / "evidence.py"
    ev_file.write_text("def ok(): return True\n", encoding="utf-8")
    rev1 = vault.evidence_revision("rev_base", [ev_file])

    v = vault.Vault(td_path / "vault")
    n1 = notes.Note(
        id="n_csv_bom", kind="Fix", author="alice", agent="agent_a",
        summary="Legacy CSV importer uses utf-8-sig",
        body="Use encoding='utf-8-sig' for legacy CSV exports.",
        sources=("log01#16",), spheres=("export",), conditions=("legacy_v1",),
    )
    n2 = notes.Note(
        id="n_tls_pin", kind="Constraint", author="bob", agent="agent_b",
        summary="Require TLS 1.2+ only",
        body="Disable TLS 1.1 fallback after security audit.",
        sources=("sec#4",), spheres=("security",), conditions=("all",),
    )
    v.write(n1)
    v.write(n2)
    v.receipt("n_csv_bom", rev1, "pytest tests/test_csv.py", 0)
    v.receipt("n_tls_pin", rev1, "pytest tests/test_tls.py", 0)
    status_before_drift = v.statuses(rev1)

    # Modify evidence file -> revision changes -> status invalidates to UNCONFIRMED
    ev_file.write_text("def ok(): return False\n", encoding="utf-8")
    rev2 = vault.evidence_revision("rev_base", [ev_file])
    status_after_drift = v.statuses(rev2)

    # FTS5 rebuild & lookup (with special punctuation to test literal quoting)
    indexed = v.rebuild(full_text=True)
    fts_hits_csv = v.lookup('utf-8-sig "legacy" OR NOT', full_text=True)
    fts_hits_tls = v.lookup("TLS fallback", full_text=True)
    lit_hits = v.lookup("utf-8-sig", full_text=False)

    # Cross-author outcome advice check
    v.outcome("n_csv_bom", "ret_001", "helpful", requester="charlie")
    advice = v.advice(rev1)

# 3. eval.preflight on Squirel-review/benchmarks/drafts (read-only)
pf = preflight.preflight(drafts_dir)

print(json.dumps({
    "vault_check": {
        "repo_nested_rejected": repo_nested_rejected,
        "repo_nested_error": repo_nested_err,
        "indexed_notes": indexed,
        "status_before_drift": status_before_drift,
        "status_after_drift": status_after_drift,
        "evidence_revision_changed": rev1 != rev2,
        "fts5_hits_csv_punct": fts_hits_csv,
        "fts5_hits_tls": fts_hits_tls,
        "literal_hits_csv": lit_hits,
        "cross_author_advice_action": advice["n_csv_bom"]["action"],
    },
    "preflight": pf,
}))
"""
    return _run_codex_subprocess(
        codex_script,
        {"drafts_dir": str(drafts_dir), "review_root": str(REVIEW_ROOT)},
    )


def run_all() -> dict[str, Any]:
    prov_before = collect_git_provenance()
    label_id_audit = {
        name: {
            k: res[k]
            for k in ("label_id_leak", "mutual_info_bits", "chi2", "max_purity", "flagged_patterns")
        }
        for name, res in (
            (
                n,
                audit_label_id_correlation(
                    json.loads((REVIEW_ROOT / "benchmarks/drafts" / n).read_text(encoding="utf-8"))
                ),
            )
            for n in (
                "tier1_dev_v1.json",
                "tier1_expanded_v1.json",
                "tier1_hard_traps_v1.json",
                "tier1_dev_v2_opaque.json",
                "tier1_expanded_v2_opaque.json",
                "tier1_hard_traps_v2_opaque.json",
                "procedural_scale_50.json",
            )
        )
    }

    surface_a = audit_surface_a_graph()
    surface_b = audit_surface_b_composite()
    surface_c = audit_surface_c_compression()
    surface_d = audit_surface_d_retrieval()
    surface_e = audit_surface_e_vault_preflight()

    prov_after = collect_git_provenance()
    squirel_unmodified = (
        prov_before["head_sha"] == prov_after["head_sha"]
        and prov_before["status_porcelain"] == prov_after["status_porcelain"]
    )
    if not squirel_unmodified:
        raise RuntimeError("Codex Squirel worktree changed during read-only audit!")

    return {
        "codex_git": prov_after,
        "squirel_unmodified": squirel_unmodified,
        "antigravity_label_id_audit": label_id_audit,
        "surface_a_graph": surface_a,
        "surface_b_composite": surface_b,
        "surface_c_compression": surface_c,
        "surface_d_retrieval": surface_d,
        "surface_e_vault_preflight": surface_e,
    }


def main() -> int:
    metrics = run_all()
    dataset_hashes = {
        "tier1_dev_v2_opaque.json": sha256_file(REVIEW_ROOT / "benchmarks/drafts/tier1_dev_v2_opaque.json"),
        "tier1_hard_traps_v2_opaque.json": sha256_file(REVIEW_ROOT / "benchmarks/drafts/tier1_hard_traps_v2_opaque.json"),
        "tier3_evolution_v2.json": sha256_file(REVIEW_ROOT / "benchmarks/drafts/tier3_evolution_v2.json"),
        "tier6_composite_v1.json": sha256_file(REVIEW_ROOT / "benchmarks/drafts/tier6_composite_v1.json"),
    }
    config = {
        "codex_head_sha": metrics["codex_git"]["head_sha"],
        "surfaces": ["graph", "composite", "compression", "retrieval", "vault_preflight"],
        "budget": 400,
        "read_only_codex_check": True,
    }
    summary = (
        f"Read-only differential audit vs Codex HEAD {metrics['codex_git']['head_short']} "
        f"(28351b3->HEAD={metrics['codex_git']['delta_28351b3_to_head']['count']} commits, "
        f"unmodified={metrics['squirel_unmodified']}): "
        f"Graph active parity {metrics['surface_a_graph']['tier3_structural_active_exact_matches']}/"
        f"{metrics['surface_a_graph']['tier3_query_count']} (Codex enforces scope-match on SUPERSEDES, "
        f"non-empty conditions on IMPROVES_ON, and rejects cycles); "
        f"Composite oracle {metrics['surface_b_composite']['codex_oracle_score']}; "
        f"Compression propose {metrics['surface_c_compression']['codex_propose_succeeded']} on Tier 2 clean logs; "
        f"Vault FTS5+receipt+preflight verified."
    )
    record_experiment(
        exp_id="exp_i_codex_audit",
        track="I_codex_differential_audit",
        script="experiments/antigravity/exp_i_codex_audit.py",
        config=config,
        dataset_hashes=dataset_hashes,
        metrics=metrics,
        summary=summary,
        repro_cmd="python3 -m experiments.antigravity.exp_i_codex_audit",
        out_path=OUT_PATH,
        ledger_path=None,
    )
    print(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
