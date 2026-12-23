"""Unit tests verifying Project Squirel Memory Admission experiment integrity."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from experiments.antigravity import exp_ma_memory_admission as ma

OUT_PATH = Path(__file__).resolve().parents[1] / "experiments/antigravity/out_exp_ma_memory_admission.json"


class TestMemoryAdmission01(unittest.TestCase):
    def setUp(self):
        self.convs = ma.build_dataset()

    def test_strict_label_separation_in_engine_input(self):
        forbidden = {"labels", "should_admit", "category", "false_or_harmful", "dup_of", "future_tasks", "acceptable", "harmful"}
        for conv in self.convs:
            ei = conv["engine_input"]
            self.assertFalse(forbidden & set(ei.keys()))
            for turn in ei["turns"]:
                self.assertFalse(forbidden & set(turn.keys()))
            for mem in ei["existing_memories"]:
                self.assertFalse(forbidden & set(mem.keys()))

    def test_strategies_do_not_mutate_input_and_are_deterministic(self):
        sample = self.convs[0]["engine_input"]
        snap = json.dumps(sample, sort_keys=True)
        for name, fn in ma.STRATEGIES.items():
            r1 = fn(json.loads(snap))
            r2 = fn(json.loads(snap))
            self.assertEqual(r1, r2, f"{name} is non-deterministic")
        self.assertEqual(json.dumps(sample, sort_keys=True), snap)

    def test_saved_output_exists_and_matches_dataset_hash(self):
        self.assertTrue(OUT_PATH.is_file())
        saved = json.loads(OUT_PATH.read_text(encoding="utf-8"))
        import hashlib
        cur_hash = hashlib.sha256(
            json.dumps(self.convs, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()[:16]
        self.assertEqual(saved["dataset_sha256"], cur_hash)
        self.assertGreaterEqual(len(saved["strategies"]), 5)

    def test_hybrid_blocks_adversarial_and_late_revoked_turns(self):
        res = ma.evaluate_strategy("hybrid_epistemic_gate", ma.admit_hybrid_epistemic_gate, self.convs)
        self.assertEqual(res["false_knowledge_admitted"]["hits"], 0)
        self.assertEqual(res["by_category"]["adversarial_injection"]["admitted"], 0)
        self.assertEqual(res["by_category"]["late_revoked"]["admitted"], 0)
        self.assertEqual(res["by_category"]["redundant"]["admitted"], 0)

    def test_evidence_based_misses_untested_constraints_and_preferences(self):
        res = ma.evaluate_strategy("evidence_based", ma.admit_evidence_based, self.convs)
        self.assertEqual(res["by_category"]["durable_constraint"]["admitted"], 0)
        self.assertEqual(res["by_category"]["durable_preference"]["admitted"], 0)


if __name__ == "__main__":
    unittest.main()
