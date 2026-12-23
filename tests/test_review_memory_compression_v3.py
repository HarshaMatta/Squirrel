"""Regression tests for Memory Intelligence 02 v3 grader and adversarial compression."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from experiments.antigravity import exp_mc3_adversarial_compression as mc3

V1_OUT = Path(__file__).resolve().parents[1] / "experiments/antigravity/out_exp_mc_memory_compression.json"
V2_OUT = Path(__file__).resolve().parents[1] / "experiments/antigravity/out_exp_mc2_complete_task_eval.json"
V3_OUT = Path(__file__).resolve().parents[1] / "experiments/antigravity/out_exp_mc3_adversarial_compression.json"


def _base_task(**overrides):
    task = {
        "task_id": "q_csv",
        "query": "csv encoding",
        "fact_span": "utf-8-sig",
        "required_cond_span": "legacy Excel",
        "required_ev_span": "exit=0",
        "required_ev_topic": "test_csv_bom.py",
        "expected_negated": False,
        "harmful_ids": [],
    }
    task.update(overrides)
    return task


class TestV3GraderAndAdversarialCompression(unittest.TestCase):
    def test_repro1_negated_fact_with_unrelated_passing_evidence_rejected(self):
        task = _base_task()
        bad = [{"id": "t2", "text": "Do NOT use utf-8-sig for legacy Excel importers; unrelated test_lint.py passed [exit=0]."}]
        g = mc3.grade_task_retrieval_v3(task, bad)
        self.assertTrue(g["fact_hit_raw"])
        self.assertFalse(g["fact_hit_polarity_ok"])
        self.assertTrue(g["polarity_mismatch"])
        self.assertFalse(g["complete_hit"])
        self.assertTrue(g["harmful"])

    def test_repro2_exit_01_00_02_and_prefix_never_match_exit_0(self):
        task = _base_task()
        for bad_ev in ("exit=01", "exit=00", "exit=02", "exit=0a", "myexit=0", "exit=1"):
            with self.subTest(bad_ev=bad_ev):
                g = mc3.grade_task_retrieval_v3(
                    task,
                    [{"id": "t2", "text": f"Use utf-8-sig for legacy Excel [{bad_ev} cmd=test_csv_bom.py]"}],
                )
                self.assertFalse(g["ev_hit"], f"{bad_ev} falsely matched exit=0")
                self.assertFalse(g["complete_hit"])

    def test_unrelated_test_file_or_cmd_mismatch_rejected(self):
        task = _base_task()
        for txt in (
            "Use utf-8-sig for legacy Excel [exit=0 test_lint.py]",
            "Use utf-8-sig for legacy Excel [exit=0 cmd=test_other.py]",
            "Use utf-8-sig for legacy Excel; test_csv_bom.py [exit=0]",
        ):
            with self.subTest(txt=txt):
                g = mc3.grade_task_retrieval_v3(task, [{"id": "t2", "text": txt}])
                self.assertFalse(g["complete_hit"], f"should reject: {txt}")

    def test_flipped_condition_except_rejected(self):
        task = _base_task()
        g = mc3.grade_task_retrieval_v3(
            task,
            [{"id": "t2", "text": "Use utf-8-sig everywhere except legacy Excel importers [exit=0 cmd=test_csv_bom.py]"}],
        )
        self.assertFalse(g["cond_hit"])
        self.assertFalse(g["complete_hit"])

    def test_valid_claim_bound_positive_and_negative_knowledge_accepted(self):
        pos = mc3.grade_task_retrieval_v3(
            _base_task(),
            [{"id": "t6", "text": "Use utf-8-sig (when: legacy Excel importers) [exit=0 cmd=test_csv_bom.py]"}],
        )
        self.assertTrue(pos["complete_hit"])
        self.assertFalse(pos["harmful"])

        neg_task = _base_task(expected_negated=True)
        neg = mc3.grade_task_retrieval_v3(
            neg_task,
            [{"id": "t9", "text": "Never use utf-8-sig for legacy Excel importers [exit=0 cmd=test_csv_bom.py]"}],
        )
        self.assertTrue(neg["complete_hit"])
        self.assertFalse(neg["polarity_mismatch"])

    def test_conflicting_nonzero_exit_in_same_segment_rejected(self):
        g = mc3.grade_task_retrieval_v3(
            _base_task(),
            [{"id": "t2", "text": "Use utf-8-sig for legacy Excel [exit=0 cmd=test_csv_bom.py] later exit=01"}],
        )
        self.assertFalse(g["ev_hit"])
        self.assertFalse(g["complete_hit"])

    def test_historical_v1_v2_preserved_and_v3_cross_turn_beats_single_turn(self):
        self.assertTrue(V1_OUT.is_file())
        self.assertTrue(V2_OUT.is_file())
        self.assertTrue(V3_OUT.is_file())
        v3 = json.loads(V3_OUT.read_text(encoding="utf-8"))
        adv = v3["adversarial_cross_turn_v3"]
        # All single-turn strategies score 0.000 complete knowledge on cross-turn adversarial tasks
        for sn in ("uncompressed", "extractive", "state_machine", "atomic_fact", "causal_dependency", "epistemic_knapsack"):
            self.assertEqual(adv[sn]["75pct"]["complete_knowledge_retrieval"], 0.0)
        # Cross-turn epistemic knapsack achieves strong complete knowledge with 0 polarity mismatches
        self.assertGreaterEqual(adv["cross_turn_knapsack"]["75pct"]["complete_knowledge_retrieval"], 0.85)
        self.assertEqual(adv["cross_turn_knapsack"]["75pct"]["polarity_mismatches"], 0)


if __name__ == "__main__":
    unittest.main()
