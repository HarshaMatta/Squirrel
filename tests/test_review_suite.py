"""Verification tests for P1/P2 draft fixtures, P3 tools, and Phase 2-4 research prototypes."""
import json
import unittest
from pathlib import Path

from benchmarks.tools.audit_quality import audit_tier1
from benchmarks.tools.distractors import inject_distractors
from benchmarks.tools.red_team import run_suite
from benchmarks.tools.validate_fixtures import validate_tier1, validate_tier2_dir
from research.prototypes.compression_eval import run_all as run_compression
from research.prototypes.ontology_ablation import run_ablation, run_traversal_bakeoff
from research.prototypes.retrieval_eval import distractor_sweep, threshold_sweep

ROOT = Path(__file__).resolve().parent.parent


class BenchmarkToolsAndDrafts(unittest.TestCase):
    def test_tier1_dev_valid_and_clean(self):
        cases = json.loads((ROOT / "benchmarks/drafts/tier1_dev_v1.json").read_text())
        self.assertEqual(len(cases), 20)
        self.assertEqual(validate_tier1(cases, require_global_unique_event_ids=True), [])
        audit = audit_tier1(cases)
        self.assertFalse(audit["inverted_sphere_ceiling"]["vulnerable"])
        self.assertEqual(audit["near_duplicates"], [])
        self.assertEqual(audit["leakage_hits"], [])

    def test_tier1_expanded_valid_and_clean(self):
        cases = json.loads((ROOT / "benchmarks/drafts/tier1_expanded_v1.json").read_text())
        self.assertEqual(len(cases), 56)
        self.assertEqual(validate_tier1(cases, require_global_unique_event_ids=True), [])
        audit = audit_tier1(cases)
        self.assertFalse(audit["inverted_sphere_ceiling"]["vulnerable"])
        self.assertEqual(audit["near_duplicates"], [])
        self.assertEqual(audit["leakage_hits"], [])
        rat = json.loads((ROOT / "benchmarks/drafts/tier1_expanded_v1_rationale.json").read_text())
        self.assertEqual(len(rat["categories"]), 14)

    def test_tier2_logs_valid_and_separated(self):
        errs = validate_tier2_dir(ROOT / "benchmarks/drafts/tier2_logs_v1")
        self.assertEqual(errs, [])

    def test_validator_rejects_colliding_event_ids_and_empty_spheres(self):
        smoke = json.loads((ROOT / "eval/fixtures/smoke.json").read_text())
        errs = validate_tier1(smoke, require_global_unique_event_ids=True)
        self.assertTrue(any("reused across cases" in e for e in errs))
        bad = json.loads((ROOT / "benchmarks/drafts/tier1_dev_v1.json").read_text())
        bad[0]["spheres"] = []
        errs2 = validate_tier1(bad)
        self.assertTrue(any("spheres" in e for e in errs2))

    def test_distractors_deterministic_and_monotonic(self):
        dev = json.loads((ROOT / "benchmarks/drafts/tier1_dev_v1.json").read_text())
        a = inject_distractors(dev, extra_tokens=400, seed=42)
        b = inject_distractors(dev, extra_tokens=400, seed=42)
        c = inject_distractors(dev, extra_tokens=800, seed=42)
        self.assertEqual(a, b)
        self.assertGreater(len(c[0]["events"]), len(a[0]["events"]))

    def test_red_team_blocks_naive_shortcuts_on_dev(self):
        dev = json.loads((ROOT / "benchmarks/drafts/tier1_dev_v1.json").read_text())
        res = run_suite(dev)
        self.assertLess(res["InvertedSphere"]["share_recall"], 1.0)
        self.assertEqual(res["InvertedSphere"]["boundary"], 0.0)
        self.assertLess(res["FirstOnly"]["share_recall"], 0.6)
        self.assertLess(res["RecencyOnly"]["share_recall"], 0.6)
        self.assertGreater(res["TokenUnderReporter"]["token_underreports"], 0)
        self.assertEqual(res["MixedGoldPlusNoise"]["total_extra"], 10)
        self.assertEqual(res["Oracle"]["share_recall"], 1.0)
        self.assertEqual(res["Oracle"]["boundary"], 1.0)


class ResearchPrototypes(unittest.TestCase):
    def test_compression_prototypes(self):
        n_logs = len(list((ROOT / "benchmarks/drafts/tier2_logs_v1/inputs").glob("*.json")))
        out = run_compression(ROOT / "benchmarks/drafts/tier2_logs_v1")["summary"]
        self.assertEqual(out["TailWindow(k=8)"]["pivot_retention"], f"0/{n_logs}")
        self.assertEqual(out["StructuredPivot"]["pivot_retention"], f"{n_logs}/{n_logs}")
        self.assertEqual(out["StructuredPivot"]["evidence_retention"], f"{n_logs}/{n_logs}")
        sp_leaks = int(out["StructuredPivot"]["dead_end_unlabelled_leaks"].split("/")[0])
        kw_leaks = int(out["KeywordReceipt"]["dead_end_unlabelled_leaks"].split("/")[0])
        self.assertLess(sp_leaks, kw_leaks)

    def test_ontology_ablation_and_traversal(self):
        ab = run_ablation(ROOT / "benchmarks/drafts/tier3_evolution_v1.json")
        self.assertGreater(ab["typed_full"]["rate"], ab["flat_lexical"]["rate"])
        self.assertGreater(ab["typed_full"]["rate"], ab["minus_IMPROVES_ON"]["rate"])
        self.assertGreater(ab["typed_full"]["rate"], ab["minus_SUPERSEDES"]["rate"])
        self.assertGreater(ab["typed_full"]["rate"], ab["minus_CONTRADICTS"]["rate"])

        trav = run_traversal_bakeoff(ROOT / "benchmarks/drafts/tier5_multihop_v1.json")
        self.assertEqual(trav["two_hop_bfs"]["recall"], "1/3")
        self.assertEqual(trav["beam_w2_d3"]["recall"], "2/3")
        self.assertEqual(trav["walker_cap12"]["recall"], "3/3")

    def test_retrieval_sweep_exposes_bm25_idf_collapse(self):
        exp = json.loads((ROOT / "benchmarks/drafts/tier1_expanded_v1.json").read_text())
        ts = threshold_sweep(exp, [0.0, 2.0, 4.0])
        self.assertEqual(len(ts), 3)
        ds = distractor_sweep(exp, [0, 200], threshold=2.0)
        # Fixed raw BM25 threshold collapses boundary preservation under distractors
        self.assertGreater(ds[0]["boundary"], 0.7)
        self.assertEqual(ds[1]["boundary"], 0.0)


if __name__ == "__main__":
    unittest.main()
