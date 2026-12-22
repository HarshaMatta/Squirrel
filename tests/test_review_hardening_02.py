"""Role B Hardening 02 tests: W1-W5 and B2 error-separated evaluation contract."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from benchmarks.tools.eval_contract_v2 import evaluate_separating_errors
from experiments.antigravity.exp_a5_opcost_traversal import run_all as run_a5
from experiments.antigravity.exp_b5_slot_abstention_v2 import run as run_b5
from experiments.antigravity.exp_b6_nested_calibration import run_nested
from experiments.antigravity.exp_c4_span_grading import run_demo as run_c4
from experiments.antigravity.exp_e5_common_cause import simulate_common_cause

ROOT = Path(__file__).resolve().parent.parent


class RoleBHardening02Tests(unittest.TestCase):
    def test_b2_error_separation_never_credits_exceptions_as_abstention(self):
        cases = [
            {"id": "s1", "kind": "share", "acceptable": ["a"]},
            {"id": "i1", "kind": "isolate", "acceptable": []},
            {"id": "i2", "kind": "isolate", "acceptable": []},
        ]

        def flaky(c):
            if c["id"] == "i1":
                raise ValueError("rejected benign bearer prose")
            return ([], 0)

        res = evaluate_separating_errors(cases, flaky)
        self.assertEqual(res["errored"], 1)
        self.assertEqual(res["completed"], 2)
        self.assertEqual(res["completed_boundary"], 1.0)
        self.assertEqual(res["conservative_boundary"], 0.5)

        # All-invalid arm produces undefined recall/boundary and coverage == 0.0
        def always_fail(c):
            raise RuntimeError("broken importer")

        bad = evaluate_separating_errors(cases, always_fail)
        self.assertEqual(bad["coverage"], 0.0)
        self.assertIsNone(bad["completed_share_recall"])
        self.assertIsNone(bad["completed_boundary"])

    def test_w3_nested_calibration_bit_identical_under_outer_label_flip(self):
        exp = json.loads((ROOT / "benchmarks/drafts/tier1_expanded_v2_opaque.json").read_text())
        res = run_nested(exp)
        self.assertEqual(res["outer_label_leak_invariance"], "5/5")
        self.assertEqual(res["status"], "DEVELOPMENT_ONLY")

    def test_w2_versioned_b5_blocks_promotion_on_drift(self):
        res = run_b5()
        self.assertEqual(res["status"], "DEVELOPMENT_ONLY")
        self.assertTrue(res["historical_drift_detected"])
        self.assertTrue(res["promotion_blocked"])
        self.assertEqual(res["recomputed_oof_threshold"], 0.8)

    def test_w1_span_grader_catches_truncation_and_revoked_verified(self):
        res = run_c4()
        self.assertFalse(res["truncated_misses_qualifier"]["passed"])
        self.assertTrue(res["full_passes"]["passed"])
        self.assertFalse(res["late_failure_flags_prior_verified"]["passed"])

    def test_w4_opcost_accounts_for_degree_reads_and_reversals(self):
        res = run_a5(seeds=10, budget=16)
        self.assertGreater(res["mean_ops_per_case"]["anti_hub"]["degree_reads"], 0.0)
        self.assertEqual(res["mean_ops_per_case"]["bfs"]["degree_reads"], 0.0)

    def test_w5_common_cause_breaks_author_disjoint_but_not_harness_disjoint(self):
        a = [simulate_common_cause("AuthorDisjointK2", harness_defect_rate=1.0, seed=s)["false_rate"] for s in range(5)]
        h = [simulate_common_cause("HarnessDisjointK2", harness_defect_rate=1.0, seed=s)["false_rate"] for s in range(5)]
        self.assertGreater(sum(a) / len(a), 0.0)
        self.assertEqual(sum(h) / len(h), 0.0)


if __name__ == "__main__":
    unittest.main()
