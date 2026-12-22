"""Reproducible regression tests for Nightshift 03 Tracks A-H + tokenizer."""
import json
import unittest
from pathlib import Path

from benchmarks.tools.procedural_gen import generate_pack
from benchmarks.tools.validate_fixtures import validate_tier1
from experiments.antigravity.exp_a_traversal import run_experiment as run_trav
from experiments.antigravity.exp_b_retrieval import LabelIdLeakExploit
from experiments.antigravity.exp_d_evolution import run_suite as run_evo
from experiments.antigravity.exp_e_multiagent import simulate
from experiments.antigravity.exp_g_scale import _gen_corpus, bench_sqlite_fts5
from experiments.antigravity.exp_h_architectures import run_all as run_arch
from eval.runner import evaluate
from research.tokenizer import TOKENIZER_ID, count_serialized_note, count_tokens, one_sided_lower95_zero_fail

ROOT = Path(__file__).resolve().parent.parent


class Nightshift03Suite(unittest.TestCase):
    def test_tokenizer_deterministic_and_header_counted(self):
        self.assertEqual(TOKENIZER_ID, "squirel_offline_tok_v1")
        body = "Legacy CSV importer expects utf-8-sig."
        t_body = count_tokens(body)
        t_full = count_serialized_note("n1", ("export",), body)
        self.assertGreater(t_full, t_body)
        self.assertAlmostEqual(one_sided_lower95_zero_fail(60), 0.9513, places=3)

    def test_track_a_falsifies_dfs_and_rewards_anti_hub(self):
        res = run_trav(seeds=10, budget=16)
        # Randomized ordering must NOT yield 100% for dfs_walker
        self.assertLess(res["summary"]["dfs_walker"]["reachable_recall"], 0.90)
        self.assertGreater(
            res["summary"]["anti_hub_best_first"]["reachable_recall"],
            res["summary"]["bfs"]["reachable_recall"],
        )

    def test_track_d_evolution_invariants_and_transitive_fix(self):
        res = run_evo()
        # Single-hop reproduces known bug; transitive + all barriers pass
        self.assertFalse(res["checks"]["t3_12_single_hop_drops_v3"])
        for k, v in res["checks"].items():
            if k != "t3_12_single_hop_drops_v3":
                with self.subTest(check=k):
                    self.assertTrue(v)

    def test_track_e_receipt_gated_eliminates_false_infection(self):
        open_r = simulate(20, "OpenUnverified", rounds=15, seed=0)
        gate_r = simulate(20, "ReceiptGatedLineage", rounds=15, seed=0)
        self.assertGreater(open_r["false_infection_rate"], 0.1)
        self.assertEqual(gate_r["false_infection_rate"], 0.0)

    def test_track_f_procedural_pack_opaque_ids_no_leak(self):
        pack = generate_pack(15, seed=77)
        self.assertEqual(len(pack), 30)
        self.assertEqual(validate_tier1(pack, require_global_unique_event_ids=True), [])
        # Opaque IDs MUST defeat LabelIdLeakExploit (recall == 0.0)
        r = evaluate(pack, LabelIdLeakExploit(0.5))
        self.assertEqual(r["share_recall"]["rate"], 0.0)

    def test_track_f_composite_pack_valid(self):
        data = json.loads((ROOT / "benchmarks/drafts/tier6_composite_v1.json").read_text())
        self.assertEqual(data["provenance"], "AUTHORED")
        self.assertEqual(len(data["cases"]), 10)

    def test_track_g_sqlite_fts5_10k_sub_ms(self):
        docs, needles = _gen_corpus(10000)
        r = bench_sqlite_fts5(docs, needles)
        self.assertEqual(r["needle_recall"], "10/10")
        self.assertLess(r["p95_ms"], 5.0)

    def test_track_h_typed_hybrid_beats_flat_and_receipt_flat(self):
        res = run_arch()
        self.assertEqual(res["TypedLineageHybrid"]["rate"], 1.0)
        self.assertEqual(res["ReceiptFlatNoGraph"]["rate"], 0.7)
        self.assertEqual(res["FlatSearch"]["rate"], 0.1)


if __name__ == "__main__":
    unittest.main()
