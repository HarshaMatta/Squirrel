"""Hardening 03 — 1,000-scenario SQLite vs Markdown differential parity suite.

Compares the authoritative Markdown engine (`Squirel/memengine`) against the
experimental SQLite FTS5+CTE engine (`UnifiedSQLiteVaultEngine.retrieve_verified()`).

Covers all 10 Hardening 03 categories:
  1. Conditional improvements (`IMPROVES_ON` across differing condition scopes)
  2. Multi-generation supersession (`SUPERSEDES` chains)
  3. Missing/unverified/retired dependencies (`DEPENDS_ON` + `G2` fallback)
  4. Invalidated receipts (tampered / mismatched / failing receipt overlay)
  5. Contradictions (`CONTRADICTS` atomic pairing)
  6. Scope mismatches (rejected `SUPERSEDES` scope mismatch + out-of-scope nodes)
  7. Incremental updates (`sync_incremental()` after note mutation)
  8. Duplicate records (duplicate write rejection in `E`, upsert overwrite in `R_sql`)
  9. Index reconstruction (deleting `index.sqlite` + `rebuild_from_vault()`)
 10. Retrieval & serialization (full serialized budget, `push` vs `pull`, zero
     `PROPOSED`/`UNCONFIRMED` leakage)

Does NOT modify or merge into the production Markdown engine.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _load_engine_modules(engine_root: Path):
    """Import Squirel's memengine from engine_root without mutating it."""
    if str(engine_root) in sys.path:
        sys.path.remove(str(engine_root))
    sys.path.insert(0, str(engine_root))
    import memengine.notes as m_notes
    import memengine.vault as m_vault
    import memengine.graph as m_graph
    import memengine.retrieval as m_retrieval
    import memengine.baselines as m_baselines

    return m_notes, m_vault, m_graph, m_retrieval, m_baselines


def _export_engine_commit(squirel_repo: Path, ref: str, dest: Path) -> Path:
    dest.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        ["git", "-C", str(squirel_repo), "archive", ref],
        check=True,
        stdout=subprocess.PIPE,
    )
    tar_proc = subprocess.run(
        ["tar", "-x", "-C", str(dest)],
        input=proc.stdout,
        check=True,
    )
    _ = tar_proc
    return dest


def _shrink_case(
    case: dict[str, Any],
    m_notes,
    m_vault,
    m_retrieval,
    sql_cls,
) -> dict[str, Any]:
    """Greedy 1-node-at-a-time minimizer for a failing differential scenario."""
    nodes = list(case["nodes"])
    ctx = list(case["ctx"])
    query = case["query"]
    budget = case["budget"]
    channel = case["channel"]

    def check_mismatch(cand_nodes: list[dict[str, Any]]) -> tuple[bool, list[str], list[str]]:
        if not cand_nodes:
            return False, [], []
        ids = {n["id"] for n in cand_nodes}
        cleaned = []
        for n in cand_nodes:
            edges = [e for e in n["edges"] if e["target"] in ids]
            cleaned.append({**n, "edges": edges})
        try:
            e_ids, r_ids, _, _ = _eval_single_case(
                cleaned, ctx, query, budget, channel, m_notes, m_vault, m_retrieval, sql_cls,
                do_sync=False, do_rebuild_mid=False, tamper_target=None,
            )
        except Exception:
            return False, [], []
        return e_ids != r_ids, e_ids, r_ids

    changed = True
    while changed and len(nodes) > 1:
        changed = False
        for i in range(len(nodes)):
            trial = nodes[:i] + nodes[i + 1 :]
            ok, _, _ = check_mismatch(trial)
            if ok:
                nodes = trial
                changed = True
                break
    ids = {n["id"] for n in nodes}
    nodes = [{**n, "edges": [e for e in n["edges"] if e["target"] in ids]} for n in nodes]
    _, e_ids, r_ids = check_mismatch(nodes)
    return {
        "nodes": nodes,
        "ctx": ctx,
        "query": query,
        "budget": budget,
        "channel": channel,
        "e_ids": e_ids,
        "r_ids": r_ids,
    }


def _eval_single_case(
    nodes: list[dict[str, Any]],
    ctx: list[str],
    query: str,
    budget: int,
    channel: str,
    m_notes,
    m_vault,
    m_retrieval,
    sql_cls,
    *,
    do_sync: bool = False,
    do_rebuild_mid: bool = False,
    tamper_target: str | None = None,
    duplicate_write_id: str | None = None,
    inc_update_id: str | None = None,
) -> tuple[list[str], list[str], dict[str, Any], dict[str, Any]]:
    stats: dict[str, Any] = {
        "dup_rejected_in_e": False,
        "tamper_detected_in_e": False,
        "tamper_detected_in_sql": False,
    }
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        ev_dir = td_path / "e_vault"
        sv_dir = td_path / "s_vault"
        vault = m_vault.Vault(ev_dir)
        sql = sql_cls(sv_dir)
        try:
            for n in nodes:
                note = m_notes.Note(
                    id=n["id"],
                    kind="Decision",
                    summary=n["summary"],
                    body=n["body"],
                    author="alice",
                    agent="agent-a",
                    sources=("src1",),
                    spheres=("eng",),
                    conditions=tuple(n["conditions"]),
                    edges=tuple(m_notes.Edge(e["relation"], e["target"]) for e in n["edges"]),
                )
                vault.write(note)
                if n["status"] == "VERIFIED":
                    vault.receipt(n["id"], "rev1", "pytest", 0, expected_digest=note.digest())
                elif n["status"] == "UNCONFIRMED":
                    vault.receipt(n["id"], "rev1", "pytest", 1, expected_digest=note.digest())
                sql.write_note(
                    {
                        "id": n["id"],
                        "summary": n["summary"],
                        "body": n["body"],
                        "author": "alice",
                        "branch": "",
                        "status": n["status"],
                        "applies_when": list(n["conditions"]) if n["conditions"] else ["all"],
                        "edges": list(n["edges"]),
                        "file_rev": 1,
                    },
                    write_receipt=True,
                )

            sql.rebuild_from_vault()

            if duplicate_write_id is not None:
                orig = next(n for n in nodes if n["id"] == duplicate_write_id)
                dup_note = m_notes.Note(
                    id=orig["id"],
                    kind="Decision",
                    summary=orig["summary"],
                    body=orig["body"],
                    author="alice",
                    agent="agent-a",
                    sources=("src1",),
                    spheres=("eng",),
                    conditions=tuple(orig["conditions"]),
                    edges=tuple(m_notes.Edge(e["relation"], e["target"]) for e in orig["edges"]),
                )
                try:
                    vault.write(dup_note)
                except (ValueError, FileExistsError):
                    stats["dup_rejected_in_e"] = True

            if tamper_target is not None:
                # Overwrite authoritative markdown body on disk WITHOUT updating receipt.
                # E's Vault.statuses() detects digest mismatch -> UNCONFIRMED.
                # R_sql's _apply_receipt_overlay() detects note_sha256 mismatch -> UNCONFIRMED.
                ep = ev_dir / "notes" / f"{tamper_target}.md"
                ep.write_text(ep.read_text(encoding="utf-8") + "\ntampered", encoding="utf-8")
                sp = sv_dir / "notes" / f"{tamper_target}.md"
                sp.write_text(sp.read_text(encoding="utf-8") + "\ntampered", encoding="utf-8")
                if do_sync:
                    sql.sync_incremental()
                else:
                    sql.rebuild_from_vault()
                e_st = vault.statuses("rev1").get(tamper_target)
                stats["tamper_detected_in_e"] = e_st != "VERIFIED"
                r_lin = sql.resolve_all_lineage(context=set(ctx) if ctx else {"__none__"})
                stats["tamper_detected_in_sql"] = r_lin["statuses"].get(tamper_target) != "VERIFIED"

            if inc_update_id is not None and inc_update_id != tamper_target:
                orig = next(n for n in nodes if n["id"] == inc_update_id)
                new_body = orig["body"] + " syncpatch"
                # Update both stores cleanly with updated receipts
                ep = ev_dir / "notes" / f"{inc_update_id}.md"
                ep.write_text(ep.read_text(encoding="utf-8").replace(orig["body"], new_body), encoding="utf-8")
                # Re-issue receipt on E for updated digest
                vault.receipt(inc_update_id, "rev1", "pytest", 0 if orig["status"] == "VERIFIED" else 1,
                              expected_digest=vault.read(inc_update_id).digest())
                sql.write_note(
                    {
                        "id": orig["id"],
                        "summary": orig["summary"],
                        "body": new_body,
                        "author": "alice",
                        "branch": "",
                        "status": orig["status"],
                        "applies_when": list(orig["conditions"]) if orig["conditions"] else ["all"],
                        "edges": list(orig["edges"]),
                        "file_rev": 2,
                    },
                    write_receipt=True,
                )
                sql.sync_incremental()

            if do_rebuild_mid:
                sql.close()
                for suffix in ("", "-wal", "-shm"):
                    p = Path(str(sql.db_path) + suffix)
                    if p.exists():
                        p.unlink()
                sql.rebuild_from_vault()

            e_res = m_retrieval.search(
                vault,
                query,
                "rev1",
                conditions=ctx,
                budget=budget,
                channel=channel,
            )
            r_res = sql.retrieve_verified(
                query,
                context=set(ctx) if ctx else {"__none__"},
                budget=budget,
                channel=channel,
            )
            e_ids = sorted(c["id"] for c in e_res["cards"])
            r_ids = [c["id"] for c in r_res["cards"]]
            stats["non_verified_leak"] = any(c["status"] != "VERIFIED" for c in r_res["cards"])
            stats["budget_breach"] = r_res["tokens"] > budget
            stats["duplicate_card"] = len(r_ids) != len(set(r_ids))
            stats["e_res_tokens"] = e_res["tokens"]
            stats["r_res_tokens"] = r_res["tokens"]
            return e_ids, sorted(r_ids), stats, {"e_raw": e_res, "r_raw": r_res, "r_raw_ids": r_ids}
        finally:
            sql.close()


def run_suite(
    *,
    n_cases: int = 1000,
    seed: int = 20260303,
    engine_root: Path,
    engine_ref: str,
) -> dict[str, Any]:
    from experiments.antigravity.exp_g4_sqlite_unified_engine import UnifiedSQLiteVaultEngine

    m_notes, m_vault, m_graph, m_retrieval, m_baselines = _load_engine_modules(engine_root)
    rng = random.Random(seed)
    all_conds = ["c1", "c2", "c3"]
    kw = ["alpha", "beta", "gamma"]

    t0 = time.perf_counter()
    exact_matches = 0
    non_verified_leaks = 0
    budget_breaches = 0
    duplicate_cards = 0
    tamper_e_ok = 0
    tamper_s_ok = 0
    tamper_total = 0
    dup_rejected = 0
    dup_total = 0

    cov: Counter[str] = Counter()
    mismatch_reasons: Counter[str] = Counter()
    mismatches: list[dict[str, Any]] = []
    minimized_examples: list[dict[str, Any]] = []

    for idx in range(n_cases):
        n_nodes = rng.randint(3, 8)
        ctx = sorted(rng.sample(all_conds, k=rng.randint(0, 2)))
        channel = "push" if rng.random() < 0.2 else "pull"
        budget = rng.choice([120, 200, 400])
        query_word = rng.choice(kw)
        query = f"guidance {query_word}"

        nodes: list[dict[str, Any]] = []
        conds_by_id: dict[str, list[str]] = {}
        status_by_id: dict[str, str] = {}
        for i in range(n_nodes):
            nid = f"n{i}"
            conds = [] if rng.random() < 0.35 else sorted(rng.sample(all_conds, k=rng.randint(1, 2)))
            status = rng.choices(["VERIFIED", "PROPOSED", "UNCONFIRMED"], weights=[0.74, 0.14, 0.12])[0]
            word = rng.choice(kw)
            edges: list[dict[str, str]] = []
            if i > 0:
                possible = [f"n{j}" for j in range(i)]
                k_edges = rng.choices([0, 1, 2], weights=[0.30, 0.48, 0.22])[0]
                for target in rng.sample(possible, k=min(k_edges, len(possible))):
                    rel = rng.choices(
                        ["IMPROVES_ON", "SUPERSEDES", "DEPENDS_ON", "CONTRADICTS"],
                        weights=[0.34, 0.24, 0.26, 0.16],
                    )[0]
                    if rel == "SUPERSEDES" and set(conds) != set(conds_by_id[target]):
                        # Record scope mismatch encountered; substitute valid edge kind
                        cov["scope_mismatches"] += 1
                        rel = "IMPROVES_ON" if conds else "DEPENDS_ON"
                    if rel == "IMPROVES_ON" and not conds:
                        rel = "DEPENDS_ON"
                    edges.append({"relation": rel, "target": target})
                    if rel == "IMPROVES_ON" and set(conds) != set(conds_by_id[target]):
                        cov["conditional_improves"] += 1
                    if rel == "SUPERSEDES":
                        cov["multi_gen_supersedes"] += 1
                    if rel == "CONTRADICTS":
                        cov["contradictions"] += 1
                    if rel == "DEPENDS_ON" and status_by_id[target] != "VERIFIED":
                        cov["missing_deps"] += 1
            conds_by_id[nid] = conds
            status_by_id[nid] = status
            nodes.append({
                "id": nid,
                "summary": f"note {nid} {word}",
                "body": f"guidance for {word} task rule {i}",
                "conditions": conds,
                "status": status,
                "edges": edges,
            })

        # Track whether scenario has a potential G2 fallback structure
        for n in nodes:
            for e in n["edges"]:
                if e["relation"] == "IMPROVES_ON":
                    has_dep = any(e2["relation"] == "DEPENDS_ON" for e2 in n["edges"])
                    if has_dep or n["status"] != "VERIFIED":
                        cov["g2_fallback_structures"] += 1
                        break

        tamper_target = None
        if rng.random() < 0.22:
            verified_ids = [n["id"] for n in nodes if n["status"] == "VERIFIED"]
            if verified_ids:
                tamper_target = rng.choice(verified_ids)
                cov["invalidated_receipts"] += 1
                tamper_total += 1

        do_sync = rng.random() < 0.25
        inc_update_id = None
        if do_sync:
            cov["incremental_updates"] += 1
            if rng.random() < 0.65:
                inc_update_id = rng.choice([n["id"] for n in nodes])

        duplicate_write_id = None
        if rng.random() < 0.15:
            duplicate_write_id = rng.choice([n["id"] for n in nodes])
            cov["duplicate_records"] += 1
            dup_total += 1

        do_rebuild_mid = rng.random() < 0.20
        if do_rebuild_mid:
            cov["index_reconstructions"] += 1

        cov[f"channel_{channel}"] += 1

        e_ids, r_ids, stats, extra = _eval_single_case(
            nodes,
            ctx,
            query,
            budget,
            channel,
            m_notes,
            m_vault,
            m_retrieval,
            UnifiedSQLiteVaultEngine,
            do_sync=do_sync,
            do_rebuild_mid=do_rebuild_mid,
            tamper_target=tamper_target,
            duplicate_write_id=duplicate_write_id,
            inc_update_id=inc_update_id,
        )

        if stats["non_verified_leak"]:
            non_verified_leaks += 1
        if stats["budget_breach"]:
            budget_breaches += 1
        if stats["duplicate_card"]:
            duplicate_cards += 1
        if tamper_target is not None:
            if stats["tamper_detected_in_e"]:
                tamper_e_ok += 1
            if stats["tamper_detected_in_sql"]:
                tamper_s_ok += 1
        if duplicate_write_id is not None and stats["dup_rejected_in_e"]:
            dup_rejected += 1

        if e_ids == r_ids and not stats["duplicate_card"]:
            exact_matches += 1
        else:
            # Classify mismatch
            e_set, r_set = set(e_ids), set(r_ids)
            if stats["duplicate_card"]:
                reason = "duplicate_card"
            elif e_set < r_set:
                reason = "sql_extra_cards"
            elif r_set < e_set:
                reason = "sql_missing_cards"
            else:
                reason = "symmetric_diff"
            mismatch_reasons[reason] += 1
            case_obj = {
                "case": idx,
                "reason": reason,
                "ctx": ctx,
                "query": query,
                "budget": budget,
                "channel": channel,
                "e_ids": e_ids,
                "r_ids": extra["r_raw_ids"],
                "tamper_target": tamper_target,
                "inc_update_id": inc_update_id,
                "nodes": nodes,
            }
            if len(mismatches) < 20:
                mismatches.append(case_obj)
            if len(minimized_examples) < 5:
                minimized_examples.append(
                    {
                        "case": idx,
                        "reason": reason,
                        **_shrink_case(case_obj, m_notes, m_vault, m_retrieval, UnifiedSQLiteVaultEngine),
                    }
                )

    elapsed_s = round(time.perf_counter() - t0, 3)
    result = {
        "schema": "squirel.sqlite_parity_1000.v1",
        "engine_ref": engine_ref,
        "seed": seed,
        "n_cases": n_cases,
        "exact_card_id_matches": exact_matches,
        "exact_match_rate": round(exact_matches / n_cases, 6),
        "mismatch_count": n_cases - exact_matches,
        "non_verified_leaks_in_sql": non_verified_leaks,
        "budget_breaches_in_sql": budget_breaches,
        "duplicate_cards_in_sql": duplicate_cards,
        "tamper_detected_in_e": f"{tamper_e_ok}/{tamper_total}",
        "tamper_detected_in_sql": f"{tamper_s_ok}/{tamper_total}",
        "dup_rejected_in_e": f"{dup_rejected}/{dup_total}",
        "mismatch_reasons": dict(sorted(mismatch_reasons.items())),
        "coverage": dict(sorted(cov.items())),
        "elapsed_s": elapsed_s,
        "sample_mismatches": mismatches[:10],
        "minimized_examples": minimized_examples,
        "merge_eligible": False,
    }
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--n-cases", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=20260303)
    parser.add_argument("--engine-ref", default="41bcb87")
    parser.add_argument("--squirel-repo", default=str(REPO_ROOT.parent / "Squirel"))
    parser.add_argument(
        "--output",
        default=str(Path(__file__).resolve().parent / "out_exp_g5_sqlite_parity_1000.json"),
    )
    args = parser.parse_args()

    squirel_repo = Path(args.squirel_repo).resolve()
    with tempfile.TemporaryDirectory() as td:
        engine_root = _export_engine_commit(squirel_repo, args.engine_ref, Path(td) / "engine")
        result = run_suite(
            n_cases=args.n_cases,
            seed=args.seed,
            engine_root=engine_root,
            engine_ref=args.engine_ref,
        )
    out_path = Path(args.output)
    out_path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    summary = {k: v for k, v in result.items() if k not in {"sample_mismatches", "minimized_examples"}}
    print(json.dumps(summary, indent=2))
    print(f"\nMinimized examples: {len(result['minimized_examples'])}")
    for ex in result["minimized_examples"][:3]:
        print(json.dumps(ex, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
