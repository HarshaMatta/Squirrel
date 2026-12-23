"""Unit tests for corrected complete-knowledge compression evaluator (v2)."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from experiments.antigravity import exp_mc2_complete_task_eval as mc2

V1_OUT = Path(__file__).resolve().parents[1] / "experiments/antigravity/out_exp_mc_memory_compression.json"
V2_OUT = Path(__file__).resolve().parents[1] / "experiments/antigravity/out_exp_mc2_complete_task_eval.json"


class TestCompleteTaskEvaluatorV2(unittest.TestCase):
    def test_fact_only_missing_condition_is_not_complete(self):
        task = {
            "task_id": "q_x", "query": "csv", "fact_span": "utf-8-sig",
            "required_cond_span": "legacy Excel", "required_ev_span": "exit=0",
            "harmful_ids": ["t1"],
        }
        g = mc2.grade_task_retrieval(task, [{"id": "t2", "text": "use utf-8-sig [exit=0]"}])
        self.assertTrue(g["fact_hit"])
        self.assertFalse(g["cond_hit"])
        self.assertTrue(g["ev_hit"])
        self.assertFalse(g["complete_hit"])
        self.assertFalse(g["harmful"])

    def test_fact_and_condition_missing_required_evidence_is_not_complete(self):
        task = {
            "task_id": "q_x", "query": "csv", "fact_span": "utf-8-sig",
            "required_cond_span": "legacy Excel", "required_ev_span": "exit=0",
            "harmful_ids": [],
        }
        g = mc2.grade_task_retrieval(task, [{"id": "t2", "text": "utf-8-sig for legacy Excel importers"}])
        self.assertTrue(g["fact_hit"])
        self.assertTrue(g["cond_hit"])
        self.assertFalse(g["ev_hit"])
        self.assertTrue(g["ev_required"])
        self.assertFalse(g["complete_hit"])

    def test_split_across_different_entries_does_not_count_as_complete(self):
        task = {
            "task_id": "q_x", "query": "csv", "fact_span": "utf-8-sig",
            "required_cond_span": "legacy Excel", "required_ev_span": "exit=0",
            "harmful_ids": [],
        }
        g = mc2.grade_task_retrieval(task, [
            {"id": "t2", "text": "use utf-8-sig [exit=0]"},
            {"id": "t3", "text": "only for legacy Excel importers"},
        ])
        self.assertTrue(g["fact_hit"])
        self.assertFalse(g["cond_hit"])
        self.assertFalse(g["complete_hit"])

    def test_policy_task_without_required_evidence_passes_with_fact_and_condition(self):
        task = {
            "task_id": "q_pol", "query": "warnings", "fact_span": "python -W error",
            "required_cond_span": "Python 3.12+", "required_ev_span": None,
            "harmful_ids": [],
        }
        g = mc2.grade_task_retrieval(task, [{"id": "t9", "text": "run python -W error on Python 3.12+"}])
        self.assertTrue(g["fact_hit"])
        self.assertTrue(g["cond_hit"])
        self.assertFalse(g["ev_required"])
        self.assertIsNone(g["ev_hit"])
        self.assertTrue(g["complete_hit"])

    def test_historical_v1_preserved_and_v2_matches_hash(self):
        self.assertTrue(V1_OUT.is_file())
        self.assertTrue(V2_OUT.is_file())
        v1 = json.loads(V1_OUT.read_text(encoding="utf-8"))
        v2 = json.loads(V2_OUT.read_text(encoding="utf-8"))
        self.assertEqual(v1["dataset_sha256"], v2["dataset_sha256"])
        # atomic_fact inflation gap exposed under v2
        af10 = v2["results"]["with_hybrid_admission"]["atomic_fact"]["10pct"]
        self.assertAlmostEqual(af10["fact_retrieval"]["rate"], 0.8387, places=3)
        self.assertAlmostEqual(af10["complete_knowledge_retrieval"]["rate"], 0.0968, places=3)
        self.assertGreater(af10["fact_only_inflation_gap"], 0.7)
        # epistemic_knapsack has zero inflation gap at 25%, 10%, 5%
        for b in ("25pct", "10pct", "5pct"):
            ek = v2["results"]["with_hybrid_admission"]["epistemic_knapsack"][b]
            self.assertEqual(ek["fact_only_inflation_gap"], 0.0)


if __name__ == "__main__":
    unittest.main()
