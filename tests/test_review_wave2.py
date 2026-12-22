"""Verification tests for Nightshift 03 Wave 2: opaque IDs, adversarial traversal, bad receipts, OOD Platt, 100k RSS."""
import json
import unittest
from pathlib import Path

from eval.runner import evaluate
from experiments.antigravity.exp_a2_traversal_adversarial import run_all as run_a2
from experiments.antigravity.exp_b_retrieval import LabelIdLeakExploit
from experiments.antigravity.exp_e2_multiagent_adv import simulate_adv

ROOT = Path(__file__).resolve().parent.parent


class Nightshift03Wave2(unittest.TestCase):
    def test_opaque_v2_packs_defeat_label_id_leak(self):
        for name in (
            "tier1_dev_v2_opaque.json",
            "tier1_expanded_v2_opaque.json",
            "tier1_hard_traps_v2_opaque.json",
        ):
            cases = json.loads((ROOT / "benchmarks/drafts" / name).read_text())
            r = evaluate(cases, LabelIdLeakExploit(0.5))
            with self.subTest(pack=name):
                self.assertEqual(r["share_recall"]["rate"], 0.0)
                self.assertEqual(r["boundary_preservation"]["rate"], 1.0)

    def test_wave2_a2_exposes_anti_hub_failure_on_hub_target(self):
        res = run_a2()
        b8 = res["hub_target_adversarial"]["budget_8"]
        self.assertLess(b8["anti_hub_best_first"], b8["bfs"])
        self.assertGreater(res["dead_chain_sem_sweep_budget12"]["sem_acc_0.9"]["sem_best_first"], 0.8)

    def test_wave2_e2_replication_reduces_bad_receipt_infection(self):
        r1 = [simulate_adv("ReceiptOnly", bad_receipt_rate=0.25, seed=s)["false_rate"] for s in range(5)]
        r2 = [simulate_adv("ReceiptPlusReplicationK2", bad_receipt_rate=0.25, seed=s)["false_rate"] for s in range(5)]
        self.assertLess(sum(r2), sum(r1))

    def test_wave2_g2_rss_artifact_present_and_sqlite_smaller(self):
        data = json.loads((ROOT / "experiments/antigravity/out_exp_g2_rss_100k.json").read_text())
        self.assertLess(data["sqlite_disk"]["os_peak_rss_mb"], data["inverted"]["os_peak_rss_mb"])
        self.assertEqual(data["sqlite_disk"]["needle_recall"], "10/10")


if __name__ == "__main__":
    unittest.main()
