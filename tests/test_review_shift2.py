"""Verification tests for Shift 02 additions: hard traps, Tier 3 v2, Tier 5 branching, N-invariant scoring, order sensitivity."""
import json
import unittest
from pathlib import Path

from benchmarks.tools.audit_quality import audit_tier1
from benchmarks.tools.order_sensitivity import check_order_sensitivity
from benchmarks.tools.red_team import BM25Latest, run_suite
from benchmarks.tools.validate_fixtures import validate_tier1, validate_tier2_dir
from research.prototypes.ontology_ablation import run_ablation, run_traversal_bakeoff
from research.prototypes.retrieval_norm import run_comparison

ROOT = Path(__file__).resolve().parent.parent


class Shift02Verification(unittest.TestCase):
    def test_hard_traps_pack_valid_and_crushes_bm25(self):
        cases = json.loads((ROOT / "benchmarks/drafts/tier1_hard_traps_v1.json").read_text())
        self.assertEqual(len(cases), 24)
        self.assertEqual(validate_tier1(cases, require_global_unique_event_ids=True), [])
        audit = audit_tier1(cases)
        self.assertEqual(audit["near_duplicates"], [])
        self.assertEqual(audit["leakage_hits"], [])
        self.assertFalse(audit["inverted_sphere_ceiling"]["vulnerable"])
        # Confirm isolate lexical overlap is genuinely high (>= 0.30 mean)
        self.assertGreaterEqual(audit["lexical_overlap_jaccard"]["isolate_max_event"]["mean"], 0.30)
        res = run_suite(cases)
        self.assertEqual(res["BM25Latest(t=2.0)"]["boundary"], 0.0)

    def test_tier3_v2_exercises_all_five_relations(self):
        ab = run_ablation(ROOT / "benchmarks/drafts/tier3_evolution_v2.json")
        full = ab["typed_full"]["rate"]
        self.assertGreater(full, ab["flat_lexical"]["rate"])
        for rel in ("SUPERSEDES", "IMPROVES_ON", "ALTERNATIVE_TO", "DEPENDS_ON", "CONTRADICTS"):
            with self.subTest(relation=rel):
                self.assertLess(ab[f"minus_{rel}"]["rate"], full)
        # Known real finding: single-hop IMPROVES_ON check misses 2-hop chain t3_12
        self.assertIn("t3_12_chain_v1_preserved", ab["typed_full"]["failed_queries"])

    def test_tier5_branching_60_nodes(self):
        data = json.loads((ROOT / "benchmarks/drafts/tier5_branching_v1.json").read_text())
        self.assertEqual(len(data["nodes"]), 60)
        self.assertEqual(len(data["tasks"]), 12)
        trav = run_traversal_bakeoff(ROOT / "benchmarks/drafts/tier5_branching_v1.json")
        self.assertEqual(trav["two_hop_bfs"]["recall"], "4/12")
        self.assertEqual(trav["beam_w2_d3"]["recall"], "8/12")
        self.assertEqual(trav["walker_cap12"]["recall"], "12/12")

    def test_n_invariant_scoring_prevents_idf_collapse(self):
        exp = json.loads((ROOT / "benchmarks/drafts/tier1_expanded_v1.json").read_text())
        comp = run_comparison(exp, budgets=[0, 200, 1600])
        raw_1600 = comp["RawBM25(t=2.0)"][-1]["boundary"]
        hyb_1600 = comp["HybridCovMargin(t=0.20)"][-1]["boundary"]
        cov_1600 = comp["QueryCoverage(t=0.25)"][-1]["boundary"]
        self.assertEqual(raw_1600, 0.0)
        self.assertGreaterEqual(hyb_1600, 0.75)
        self.assertGreaterEqual(cov_1600, 0.65)

    def test_order_sensitivity_bm25_deterministic(self):
        exp = json.loads((ROOT / "benchmarks/drafts/tier1_expanded_v1.json").read_text())
        s = check_order_sensitivity(exp, lambda: BM25Latest(threshold=2.0), seeds=10)
        self.assertEqual(s["recall_spread"], 0.0)

    def test_tier2_eight_logs_valid(self):
        self.assertEqual(validate_tier2_dir(ROOT / "benchmarks/drafts/tier2_logs_v1"), [])
        count = len(list((ROOT / "benchmarks/drafts/tier2_logs_v1/inputs").glob("*.json")))
        self.assertEqual(count, 8)


if __name__ == "__main__":
    unittest.main()
