"""Acceptance & regression tests for Nightshift 03 Wave 3 (Milestones W3-1 through W3-7)."""
from __future__ import annotations

import contextlib
import inspect
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Iterator

from benchmarks.tools.audit_quality import audit_label_id_correlation, audit_tier6_composite
from benchmarks.tools.validate_fixtures import validate_tier2_dir
from eval.runner import evaluate
from experiments.antigravity import (
    exp_a3_portfolio_traversal as exp_a3,
    exp_b3_calibration_rrf_cost as exp_b3,
    exp_c2_condition_compression as exp_c2,
    exp_d_evolution,
    exp_d2_evolution_order as exp_d2,
    exp_e3_multiagent_forged_vocab as exp_e3,
    exp_f_tier6_scorer as exp_f,
    exp_g3_fts_cte_lineage as exp_g3,
    rigor_utils,
)
from research.tokenizer import wilson95

ROOT = Path(__file__).resolve().parent.parent
DRAFTS = ROOT / "benchmarks" / "drafts"
ANTIGRAVITY_DIR = ROOT / "experiments" / "antigravity"
LEDGER_PATH = ROOT / "research" / "EXPERIMENT_LEDGER.jsonl"
LEDGER_SHA_AT_IMPORT = rigor_utils.sha256_file(LEDGER_PATH)
CODEX_ROOT = ROOT.parent / "Squirel"


@contextlib.contextmanager
def _cwd(path: Path) -> Iterator[None]:
    prev = Path.cwd()
    os.chdir(path)
    try:
        yield
    finally:
        os.chdir(prev)


class Nightshift03Wave3(unittest.TestCase):
    def test_01_rigor_utils_ledger_safety_dedup_guards_and_wilson_parity(self):
        sig = inspect.signature(rigor_utils.record_experiment)
        self.assertIsNone(sig.parameters["ledger_path"].default)

        ledger_sha_before = rigor_utils.sha256_file(LEDGER_PATH)
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            out_file = td_path / "rec.json"
            rec = rigor_utils.record_experiment(
                exp_id="w3_test_default_ledger",
                track="TEST",
                script="tests/test_review_wave3.py",
                config={"alpha": 1, "beta": "x"},
                dataset_hashes={"d": "abc"},
                metrics={"score": 0.75},
                summary="default ledger_path=None test",
                repro_cmd="python3 -m unittest tests.test_review_wave3",
                out_path=out_file,
            )
            self.assertTrue(out_file.is_file())
            self.assertEqual(rec["exp_id"], "w3_test_default_ledger")
        self.assertEqual(rigor_utils.sha256_file(LEDGER_PATH), ledger_sha_before)

        # (exp_id, config_sha256) dedup inside TemporaryDirectory
        with tempfile.TemporaryDirectory() as td:
            ledger = Path(td) / "ledger.jsonl"
            common_kwargs = dict(
                track="TEST",
                script="tests/test_review_wave3.py",
                dataset_hashes={},
                metrics={"m": 1},
                summary="dedup",
                repro_cmd="noop",
                ledger_path=ledger,
            )
            rigor_utils.record_experiment(exp_id="e1", config={"a": 1, "b": 2}, **common_kwargs)
            rigor_utils.record_experiment(exp_id="e1", config={"b": 2, "a": 1}, **common_kwargs)
            self.assertEqual(len(ledger.read_text(encoding="utf-8").splitlines()), 1)

            rigor_utils.record_experiment(exp_id="e1", config={"a": 1, "b": 3}, **common_kwargs)
            rigor_utils.record_experiment(exp_id="e2", config={"a": 1, "b": 2}, **common_kwargs)
            self.assertEqual(len(ledger.read_text(encoding="utf-8").splitlines()), 3)

        # n=0 / n=1 guards
        self.assertEqual(
            rigor_utils.mean_std_ci([]),
            {"n": 0, "mean": None, "std": None, "ci95_low": None, "ci95_high": None},
        )
        self.assertEqual(
            rigor_utils.mean_std_ci([3.5]),
            {"n": 1, "mean": 3.5, "std": 0.0, "ci95_low": 3.5, "ci95_high": 3.5},
        )
        self.assertEqual(
            rigor_utils.paired_bootstrap_diff([], []),
            {"n": 0, "mean_diff": None, "ci95_low": None, "ci95_high": None, "wins": 0, "ties": 0, "losses": 0},
        )
        self.assertEqual(
            rigor_utils.paired_bootstrap_diff([5.0], [2.0]),
            {"n": 1, "mean_diff": 3.0, "ci95_low": 3.0, "ci95_high": 3.0, "wins": 1, "ties": 0, "losses": 0},
        )

        # allow_nan=False / non-finite float rejection
        for bad in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    rigor_utils.sha256_obj({"bad": bad})
                with self.assertRaises(ValueError):
                    rigor_utils.mean_std_ci([1.0, bad])
                with self.assertRaises(ValueError):
                    rigor_utils.paired_bootstrap_diff([bad], [1.0])
                with tempfile.TemporaryDirectory() as td:
                    bad_out = Path(td) / "bad.json"
                    bad_ledger = Path(td) / "bad_ledger.jsonl"
                    with self.assertRaises(ValueError):
                        rigor_utils.record_experiment(
                            exp_id="bad",
                            track="T",
                            script="s",
                            config={"ok": 1},
                            dataset_hashes={},
                            metrics={"v": bad},
                            summary="bad",
                            repro_cmd="noop",
                            out_path=bad_out,
                            ledger_path=bad_ledger,
                        )
                    self.assertFalse(bad_out.exists())
                    self.assertFalse(bad_ledger.exists())

        # wilson_ci parity with research.tokenizer.wilson95
        for hits, total in ((0, 10), (1, 10), (5, 10), (10, 10), (27, 30), (1, 1)):
            with self.subTest(hits=hits, total=total):
                w = rigor_utils.wilson_ci(hits, total)
                lo, hi = wilson95(hits, total)
                self.assertEqual((w["ci_low"], w["ci_high"]), (lo, hi))
                self.assertEqual(w["rate"], round(hits / total, 4))

    def test_02_audit_quality_tier1_and_tier6_leakage_detection(self):
        for name in ("tier1_dev_v1.json", "tier1_expanded_v1.json", "tier1_hard_traps_v1.json"):
            with self.subTest(v1_pack=name):
                res = audit_label_id_correlation(json.loads((DRAFTS / name).read_text(encoding="utf-8")))
                self.assertTrue(res["label_id_leak"])

        for name in (
            "tier1_dev_v2_opaque.json",
            "tier1_expanded_v2_opaque.json",
            "tier1_hard_traps_v2_opaque.json",
            "procedural_scale_50.json",
        ):
            with self.subTest(clean_pack=name):
                res = audit_label_id_correlation(json.loads((DRAFTS / name).read_text(encoding="utf-8")))
                self.assertFalse(res["label_id_leak"])

        t6_v1 = audit_tier6_composite(json.loads((DRAFTS / "tier6_composite_v1.json").read_text(encoding="utf-8")))
        self.assertTrue(t6_v1["schema_valid"])
        self.assertTrue(t6_v1["label_id_leak"])

        t6_v2 = audit_tier6_composite(json.loads((DRAFTS / "tier6_composite_v2_opaque.json").read_text(encoding="utf-8")))
        self.assertTrue(t6_v2["schema_valid"])
        self.assertFalse(t6_v2["label_id_leak"])
        self.assertEqual(t6_v2["total_cases"], 30)
        self.assertTrue(t6_v2["global_unique_note_ids"])
        self.assertTrue(t6_v2["safe_key_valid"])

    def test_03_exp_g3_fts_cte_lineage_and_tombstone_resilience(self):
        eq_res = exp_g3.verify_lineage_equivalence()
        self.assertTrue(eq_res["all_equivalent"])
        self.assertEqual(eq_res["passed"], eq_res["total_checks"])
        self.assertEqual(eq_res["mismatches"], [])

        comma_nodes = {
            "a,b": {
                "id": "a,b",
                "status": "VERIFIED",
                "applies_when": ["all"],
                "edges": [{"relation": "SUPERSEDES", "target": "c,d"}],
            },
            "c,d": {
                "id": "c,d",
                "status": "VERIFIED",
                "applies_when": ["all"],
                "edges": [{"relation": "IMPROVES_ON", "target": "a,b"}],
            },
        }
        with tempfile.TemporaryDirectory() as td:
            conn = exp_g3.connect_sqlite(Path(td) / "comma_cycle.db")
            exp_g3.create_schema(conn)
            exp_g3.load_notes_and_edges(conn, list(comma_nodes.values()))
            sql_comma = exp_g3.resolve_lineage_sql(conn, {"all"})
            conn.close()
        py_comma = exp_d_evolution.resolve_lineage(comma_nodes, {"all"})
        self.assertEqual(sql_comma["active"], py_comma["active"])
        self.assertEqual(sql_comma["dropped"], py_comma["dropped"])
        self.assertEqual(sql_comma["statuses"], py_comma["statuses"])
        self.assertEqual(sql_comma["cycles"], exp_g3.canonicalize_cycles(py_comma["cycles"]))
        self.assertEqual(sql_comma["cycles"], [["a,b", "c,d", "a,b"]])

        q_res = exp_g3.verify_fts5_quoting_safety()
        self.assertTrue(q_res["all_passed"])
        self.assertEqual(exp_g3.quote_fts5_query("NOT"), '"NOT"')
        self.assertEqual(exp_g3.quote_fts5_query("AND OR NEAR"), '"AND" OR "OR" OR "NEAR"')
        self.assertEqual(exp_g3.quote_fts5_query('foo"bar'), '"foo""bar"')
        self.assertEqual(exp_g3.quote_fts5_query(""), "")

        tomb_res = exp_g3.benchmark_tombstone_vs_native(sizes=(1000,), seed=42)["n_1000"]
        self.assertEqual(tomb_res["naive_post_limit_would_truncate"], "50/50")
        for arm in ("tombstone_not_exists", "tombstone_left_join"):
            with self.subTest(arm=arm):
                self.assertEqual(tomb_res[arm]["stale_leaks_topk"], 0)
                self.assertEqual(tomb_res[arm]["topk_truncations"], 0)
                self.assertEqual(tomb_res[arm]["needle_recall"], "50/50")

        rb_res = exp_g3.test_crash_rollback_atomicity()
        self.assertTrue(rb_res["passed"])
        self.assertTrue(rb_res["exception_caught"])
        self.assertEqual(rb_res["edge_count"], 0)
        self.assertEqual(rb_res["old_token_hits"], ["n1"])
        self.assertEqual(rb_res["aborted_token_hits"], [])

        out_g3 = json.loads((ANTIGRAVITY_DIR / "out_exp_g3_fts_cte_lineage.json").read_text(encoding="utf-8"))
        wal = out_g3["metrics"]["resilience_wal_contention"]
        self.assertTrue(wal["passed"])
        self.assertEqual(wal["writer"]["errors"], [])
        self.assertEqual(wal["reader"]["errors"], [])
        self.assertEqual(wal["reader"]["corrupt_reads"], 0)
        self.assertEqual(wal["post_run_tombstone_leaks"], 0)
        for size_key in ("n_10000", "n_100000"):
            m = out_g3["metrics"]["tombstone_vs_native_benchmark"][size_key]
            self.assertEqual(m["tombstone_not_exists"]["stale_leaks_topk"], 0)
            self.assertEqual(m["tombstone_not_exists"]["topk_truncations"], 0)

    def test_04_exp_f_tier6_scorer_atomic_conflict_and_v2_opaque(self):
        v1 = json.loads((DRAFTS / "tier6_composite_v1.json").read_text(encoding="utf-8"))
        v2 = json.loads((DRAFTS / "tier6_composite_v2_opaque.json").read_text(encoding="utf-8"))

        cases = exp_f.validate_pack(v2, expected_benchmark_id="squirel-tier6-composite-v2-opaque")
        self.assertEqual(len(cases), 30)
        self.assertTrue(exp_f.audit_tier6_pack(v2, reference_v1=v1)["opaque_clean"])

        challenger = exp_f.build_challenger_stress_pack()
        atomic = exp_f.verify_atomic_conflict_budgeting([v1, v2, challenger])
        self.assertTrue(atomic["atomic_invariant_holds"])
        self.assertEqual(atomic["atomic_violations"], [])
        self.assertGreater(atomic["full_group_emissions"], 0)
        self.assertGreater(atomic["clean_budget_omissions"], 0)

        cah = exp_f.evaluate_retriever(v2, exp_f.ContradictionAwareHybrid(), budget_tokens=160)
        bm25 = exp_f.evaluate_retriever(v2, exp_f.BM25(), budget_tokens=160)
        self.assertGreater(cah["overall"]["hits"], bm25["overall"]["hits"])
        self.assertGreater(cah["overall"]["rate"], bm25["overall"]["rate"])

        out_f = json.loads((ANTIGRAVITY_DIR / "out_exp_f_tier6_scorer.json").read_text(encoding="utf-8"))
        f_metrics = out_f["metrics"]
        self.assertIn("challenger_stress_v1", f_metrics["benchmarks"])
        self.assertIn("tier1_hard_traps_v2_opaque", f_metrics)
        self.assertTrue(f_metrics["atomic_conflict_budgeting"]["atomic_invariant_holds"])

    def test_05_exp_b3_rrf_size_aware_oof_and_l1_vs_l2_budget_400(self):
        with _cwd(ROOT):
            exp_cases = json.loads((DRAFTS / "tier1_expanded_v2_opaque.json").read_text(encoding="utf-8"))
            folds = exp_b3.build_category_stratified_folds(exp_cases, n_folds=5, seed=exp_b3.SEED)

            def _oof_balanced_f1(cls, grid: list[float]) -> float:
                s_h = s_n = i_h = i_n = 0
                for k in range(len(folds)):
                    val = folds[k]
                    train = [c for j, f in enumerate(folds) if j != k for c in f]
                    t_k = exp_b3._select_best_threshold(train, cls, grid)
                    rv = evaluate(val, cls(t_k))
                    s_h += int(rv["share_recall"]["hits"])
                    s_n += int(rv["share_recall"]["n"])
                    i_h += int(rv["boundary_preservation"]["hits"])
                    i_n += int(rv["boundary_preservation"]["n"])
                rec = s_h / s_n
                bnd = i_h / i_n
                return 2.0 * rec * bnd / (rec + bnd)

            f1_raw = _oof_balanced_f1(exp_b3.RRF_Raw, [0.15, 0.20, 0.24, 0.26, 0.28, 0.30, 0.32, 0.33, 0.34])
            f1_gated = _oof_balanced_f1(
                exp_b3.RRF_SizeAwareGate, [0.2, 0.4, 0.6, 0.8, 1.0, 1.2, 1.4, 1.6, 1.8, 2.0, 2.5]
            )
            self.assertGreater(f1_gated, f1_raw)

            exp3 = exp_b3.run_experiment_3(size_aware_threshold=1.2)
            for pack_key in ("tier2_logs_v1_clean_30_36t", "tier2_logs_v1_noisy_75t"):
                with self.subTest(pack=pack_key):
                    b400 = exp3["packs"][pack_key]["budget_400"]
                    self.assertGreater(
                        b400["L1_Card"]["micro_recall"]["rate"],
                        b400["L2_FullNote"]["micro_recall"]["rate"],
                    )

        out_b3 = json.loads((ANTIGRAVITY_DIR / "out_exp_b3_calibration_rrf_cost.json").read_text(encoding="utf-8"))
        m1 = out_b3["metrics"]["experiment_1_rrf_magnitude_gate"]["methods"]
        self.assertGreater(
            m1["RRF_SizeAwareGate"]["oof_expanded_v2_opaque"]["balanced_f1"],
            m1["RRF_Raw"]["oof_expanded_v2_opaque"]["balanced_f1"],
        )

    def test_06_exp_a3_shared_budget_and_exp_e3_forged_and_reverify(self):
        a3_res = exp_a3.run_all(seeds=5, budgets=(8, 12, 16, 24))
        for b in (8, 12, 16, 24):
            summary = a3_res["by_budget"][f"budget_{b}"]["summary"]
            for aname in exp_a3.ALGOS:
                with self.subTest(budget=b, algo=aname):
                    self.assertLessEqual(summary[aname]["max_expansions"], b)

        out_a3 = json.loads((ANTIGRAVITY_DIR / "out_exp_a3_portfolio_traversal.json").read_text(encoding="utf-8"))
        for b in (8, 12, 16, 24):
            for aname, stats in out_a3["metrics"]["by_budget"][f"budget_{b}"]["summary"].items():
                self.assertLessEqual(stats["max_expansions"], b, msg=f"{aname} exceeded budget {b}")

        # Part A: DigestBoundPlusTrustedReplicationK2 eliminates all 3 attack vectors' false beliefs
        for attack in exp_e3.ATTACK_TYPES:
            with self.subTest(attack=attack):
                k2_runs = [
                    exp_e3.simulate_part_a(
                        attack,
                        "DigestBoundPlusTrustedReplicationK2",
                        malicious_rate=0.25,
                        n_agents=20,
                        seed=s,
                    )
                    for s in range(5)
                ]
                unauth_runs = [
                    exp_e3.simulate_part_a(
                        attack,
                        "UnauthenticatedReceipt",
                        malicious_rate=0.25,
                        n_agents=20,
                        seed=s,
                    )
                    for s in range(5)
                ]
                self.assertEqual(sum(r["false_rate"] for r in k2_runs), 0.0)
                self.assertGreater(sum(r["false_rate"] for r in unauth_runs), 0.0)

        # Part A colluding_compromised (trusted_bad_rate=0.05, k_sybil=2)
        for attack in exp_e3.ATTACK_TYPES:
            with self.subTest(colluding_attack=attack):
                k2_col = [
                    exp_e3.simulate_part_a(
                        attack,
                        "DigestBoundPlusTrustedReplicationK2",
                        malicious_rate=0.25,
                        n_agents=20,
                        trusted_bad_rate=0.05,
                        k_sybil=2,
                        seed=s,
                    )
                    for s in range(5)
                ]
                unauth_col = [
                    exp_e3.simulate_part_a(
                        attack,
                        "UnauthenticatedReceipt",
                        malicious_rate=0.25,
                        n_agents=20,
                        trusted_bad_rate=0.05,
                        k_sybil=2,
                        seed=s,
                    )
                    for s in range(5)
                ]
                self.assertLess(
                    sum(r["false_rate"] for r in k2_col) / 5,
                    sum(r["false_rate"] for r in unauth_col) / 5,
                )

        # Part B: AliasGlossaryBridge improves cross-team recall over LexicalOnly
        part_b = exp_e3.run_part_b(seeds=2)
        for cov_key in ("glossary_cov_100pct", "glossary_cov_75pct"):
            for scale_key, entry in part_b[cov_key].items():
                with self.subTest(cov=cov_key, scale=scale_key):
                    self.assertGreater(
                        entry["AliasGlossaryBridge"]["cross_team_recall"]["mean"],
                        entry["LexicalOnly"]["cross_team_recall"]["mean"],
                    )

        # Part C: ReceiptPlusReverifyQueue eliminates Wave 2 freshness dip
        for br in exp_e3.PART_C_BAD_RATES:
            with self.subTest(bad_receipt_rate=br):
                fresh = [exp_e3.simulate_part_c("ReceiptPlusFreshness", bad_receipt_rate=br, seed=s) for s in range(10)]
                reverify = [exp_e3.simulate_part_c("ReceiptPlusReverifyQueue", bad_receipt_rate=br, seed=s) for s in range(10)]
                mean_true_fresh = sum(r["true_rate"] for r in fresh) / 10
                mean_true_rev = sum(r["true_rate"] for r in reverify) / 10
                mean_false_fresh = sum(r["false_rate"] for r in fresh) / 10
                mean_false_rev = sum(r["false_rate"] for r in reverify) / 10
                self.assertGreater(mean_true_rev, mean_true_fresh)
                self.assertLessEqual(mean_false_rev, mean_false_fresh)

        fresh_40 = [exp_e3.simulate_part_c("ReceiptPlusFreshness", bad_receipt_rate=0.40, seed=s) for s in range(10)]
        ro_40 = [exp_e3.simulate_part_c("ReceiptOnly", bad_receipt_rate=0.40, seed=s) for s in range(10)]
        rev_40 = [exp_e3.simulate_part_c("ReceiptPlusReverifyQueue", bad_receipt_rate=0.40, seed=s) for s in range(10)]
        self.assertLess(sum(r["true_rate"] for r in fresh_40), sum(r["true_rate"] for r in ro_40))
        self.assertGreater(sum(r["true_rate"] for r in rev_40), sum(r["true_rate"] for r in ro_40))
        self.assertLess(sum(r["false_rate"] for r in rev_40), sum(r["false_rate"] for r in ro_40))

        # Part C skewed_70_30 + ReceiptPlusFairReverifyQueue
        skew_fresh = [
            exp_e3.simulate_part_c(
                "ReceiptPlusFreshness",
                bad_receipt_rate=0.40,
                demand_mode="skewed_70_30",
                reverify_error=0.05,
                reverify_budget_per_round=1,
                seed=s,
            )
            for s in range(10)
        ]
        skew_fair = [
            exp_e3.simulate_part_c(
                "ReceiptPlusFairReverifyQueue",
                bad_receipt_rate=0.40,
                demand_mode="skewed_70_30",
                reverify_error=0.05,
                reverify_budget_per_round=1,
                seed=s,
            )
            for s in range(10)
        ]
        self.assertGreater(sum(r["true_rate"] for r in skew_fair) / 10, sum(r["true_rate"] for r in skew_fresh) / 10)
        self.assertGreater(sum(r["cold_true_rate"] for r in skew_fair) / 10, sum(r["cold_true_rate"] for r in skew_fresh) / 10)
        self.assertLessEqual(sum(r["false_rate"] for r in skew_fair) / 10, sum(r["false_rate"] for r in skew_fresh) / 10)
        self.assertGreater(sum(r["reverified_true"] for r in skew_fair), 0.0)

        out_e3 = json.loads((ANTIGRAVITY_DIR / "out_exp_e3_multiagent_forged_vocab.json").read_text(encoding="utf-8"))
        self.assertIn("colluding_compromised", out_e3["metrics"]["part_a_threat_models"])
        self.assertIn("glossary_cov_75pct", out_e3["metrics"]["part_b_vocab_transfer"])
        self.assertIn("skewed_70_30_noisy_reverify", out_e3["metrics"]["part_c_reverify_queue"])

    def test_07_exp_c2_heldout_compression_and_exp_d2_canonical_invariance(self):
        held_dir = DRAFTS / "tier2_logs_heldout_v1"
        self.assertEqual(validate_tier2_dir(held_dir), [])
        self.assertEqual(len(list((held_dir / "inputs").glob("*.json"))), 4)

        with _cwd(ROOT):
            c2_res = exp_c2.run_all()
            d2_res = exp_d2.run_all(n_seeds=10)

        for split_name in ("tier2_heldout_clean_4", "tier2_heldout_noisy_75t_4"):
            with self.subTest(split=split_name):
                algos = c2_res["splits"][split_name]["algorithms"]
                cpe = algos["ConditionPreservingExtractor"]
                sp2 = algos["StructuredPivotV2"]
                self.assertEqual(cpe["within_budget_logs"], "4/4")
                self.assertGreater(cpe["cond_ret"]["rate"], sp2["cond_ret"]["rate"])

        for sc_name, sc in d2_res["scenarios"].items():
            for mode_name, m in sc["modes"].items():
                with self.subTest(scenario=sc_name, mode=mode_name):
                    self.assertEqual(m["raw_canonical_set_invariance"]["hits"], 10)
                    self.assertEqual(m["canonical_resolver_equivalence"]["hits"], 10)
                    self.assertTrue(m["canonical_resolver_byte_invariant"])
                    self.assertEqual(m["canonical_resolver_exact_json_variants"], 1)
                    self.assertGreaterEqual(m["raw_reasons_key_order_variants"], 1)
        self.assertGreater(
            d2_res["scenarios"]["adv_cycle_contradiction_temporal"]["modes"]["node_edge_shuffle"][
                "raw_cycles_order_variants"
            ],
            1,
        )
        self.assertGreater(
            d2_res["scenarios"]["adv_cycle_contradiction_temporal"]["modes"]["event_order_shuffle"][
                "raw_cycles_order_variants"
            ],
            1,
        )
        self.assertEqual(
            d2_res["scenarios"]["adv_rollback_cascade"]["modes"]["node_edge_shuffle"]["rollback_restoration_fidelity"]["hits"],
            10,
        )

    def test_08_exp_i_codex_audit_and_worktree_unmodified(self):
        out_i = json.loads((ANTIGRAVITY_DIR / "out_exp_i_codex_audit.json").read_text(encoding="utf-8"))
        metrics = out_i["metrics"]
        self.assertTrue(metrics["squirel_unmodified"])
        self.assertTrue(metrics["codex_git"]["clean_tree"])
        self.assertEqual(metrics["codex_git"]["status_porcelain"], "")

        if CODEX_ROOT.is_dir():
            live_status = subprocess.check_output(
                ["git", "-C", str(CODEX_ROOT), "status", "--porcelain"],
                text=True,
            ).strip()
            live_head = subprocess.check_output(
                ["git", "-C", str(CODEX_ROOT), "rev-parse", "HEAD"],
                text=True,
            ).strip()
            self.assertEqual(live_status, "")
            # Historical exp_i snapshot pinned 371a694; sibling build/harness may legitimately
            # advance in subsequent Hardening commits (41bcb87+), so verify valid 40-hex SHA
            # and confirm snapshot SHA is an ancestor of live_head.
            self.assertRegex(live_head, r"^[0-9a-f]{40}$")
            self.assertEqual(
                subprocess.call(
                    ["git", "-C", str(CODEX_ROOT), "merge-base", "--is-ancestor", metrics["codex_git"]["head_sha"], live_head]
                ),
                0,
            )

    def test_09_wave3_outputs_fresh_and_valid_json(self):
        patterns = (
            "out_exp_a3*.json",
            "out_exp_b3*.json",
            "out_exp_c2*.json",
            "out_exp_d2*.json",
            "out_exp_e3*.json",
            "out_exp_f*.json",
            "out_exp_g3*.json",
            "out_exp_i*.json",
        )
        loaded_files = []
        for pat in patterns:
            matches = sorted(ANTIGRAVITY_DIR.glob(pat))
            self.assertEqual(len(matches), 1, msg=f"Expected 1 file for {pat}, got {matches}")
            path = matches[0]
            loaded_files.append(path)
            with self.subTest(output_file=path.name):
                data = json.loads(path.read_text(encoding="utf-8"))
                self.assertIsInstance(data.get("config_sha256"), str)
                self.assertTrue(data["config_sha256"].strip())
                self.assertIsInstance(data.get("dataset_hashes"), dict)
                self.assertTrue(data["dataset_hashes"])
                self.assertIsInstance(data.get("repro_cmd"), str)
                self.assertTrue(data["repro_cmd"].strip())
                self.assertIsInstance(data.get("summary"), str)
                self.assertTrue(data["summary"].strip())
        self.assertEqual(len(loaded_files), 8)
        self.assertEqual(rigor_utils.sha256_file(LEDGER_PATH), LEDGER_SHA_AT_IMPORT)


if __name__ == "__main__":
    unittest.main()
