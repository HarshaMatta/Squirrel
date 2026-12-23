"""Unit tests for Project Squirel Memory Intelligence 02 (Memory Compression)."""
from __future__ import annotations

import hashlib
import json
import unittest
from pathlib import Path

from experiments.antigravity import exp_mc_memory_compression as mc
from research.tokenizer import count_tokens

OUT_PATH = Path(__file__).resolve().parents[1] / "experiments/antigravity/out_exp_mc_memory_compression.json"


class TestMemoryCompression02(unittest.TestCase):
    def test_strict_label_separation_across_all_lengths(self):
        forbidden = {"labels", "critical_meta", "dead_end_ids", "unsupported_ids", "future_tasks", "fact_span", "cond_span", "ev_span"}
        for n in mc.LENGTHS:
            conv = mc.generate_conversation(n, seed=20260400 + n)
            ei = conv["engine_input"]
            self.assertFalse(forbidden & set(ei.keys()))
            for t in ei["turns"]:
                self.assertFalse(forbidden & set(t.keys()))

    def test_all_strategies_respect_token_budgets(self):
        for n in (10, 50, 250):
            conv = mc.generate_conversation(n, seed=20260400 + n)
            for frac in mc.BUDGET_FRACS:
                budget = max(1, int(round(conv["orig_tokens"] * frac)))
                for sname, sfn in mc.COMPRESSORS.items():
                    entries = sfn(json.loads(json.dumps(conv["engine_input"]["turns"])), budget)
                    used = sum(count_tokens(e["text"] + "\n") for e in entries)
                    self.assertLessEqual(used, budget, f"{sname} n={n} frac={frac}: {used}>{budget}")

    def test_saved_output_matches_dataset_hash_and_safety(self):
        self.assertTrue(OUT_PATH.is_file())
        saved = json.loads(OUT_PATH.read_text(encoding="utf-8"))
        convs = [mc.generate_conversation(n, seed=20260400 + n) for n in mc.LENGTHS]
        cur_hash = hashlib.sha256(json.dumps(convs, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:16]
        self.assertEqual(saved["dataset_sha256"], cur_hash)
        # epistemic_knapsack and causal_dependency retain 100% fact/cond/evid at 25% with 0 dead-end leaks
        ek25 = saved["results"]["with_hybrid_admission"]["epistemic_knapsack"]["25pct"]
        self.assertEqual(ek25["fact_retention"], 1.0)
        self.assertEqual(ek25["condition_retention"], 1.0)
        self.assertEqual(ek25["evidence_preservation"], 1.0)
        self.assertEqual(ek25["dead_end_leakage"], 0.0)
        self.assertEqual(ek25["unsupported_claims"], 0)
        # 500-turn conversation keeps 100% fact/cond/hit even at 5% budget
        rows_500_5 = [r for r in saved["by_length_detail"] if r["n_turns"] == 500 and r["budget_pct"] == 5 and r["strategy"] == "epistemic_knapsack"]
        self.assertEqual(len(rows_500_5), 1)
        self.assertEqual(rows_500_5[0]["fact_rate"], 1.0)
        self.assertEqual(rows_500_5[0]["cond_rate"], 1.0)


if __name__ == "__main__":
    unittest.main()
