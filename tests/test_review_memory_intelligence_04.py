"""Unit tests for Project Squirel Memory Intelligence 04 (Structured Memory)."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from experiments.antigravity import exp_mi04_evaluator as ev04
from experiments.antigravity import exp_mi04_run as r04
from experiments.antigravity.exp_mi04_extractors import (
    extract_discourse_graph_structured,
    extract_single_turn_structured,
)
from experiments.antigravity.exp_mi04_schema_store import EvidenceRef, StructuredClaim

OUT_PATH = Path(__file__).resolve().parents[1] / "experiments/antigravity/out_exp_mi04_structured_memory.json"


class TestMemoryIntelligence04(unittest.TestCase):
    def test_evidence_ref_rejects_non_int_exit_code(self):
        for bad in ("0", "01", True, 0.0, None):
            with self.subTest(bad=bad), self.assertRaises(TypeError):
                EvidenceRef(command="test_x.py", exit_code=bad, turn_id="t1")  # type: ignore[arg-type]

    def test_structural_evaluator_ignores_formatting_and_checks_exact_fields(self):
        task = {
            "task_id": "q1", "query": "csv", "fact_tokens_source": "utf-8-sig",
            "required_cond_span": "legacy excel", "required_ev_topic": "test_csv_bom.py",
            "expected_negated": False, "expected_source_turns": ("t001", "t006"),
            "harmful_ids": (),
        }
        good = StructuredClaim(
            claim_id="c1", scope="csv", claim="  UTF-8-SIG;;;  ", polarity="positive",
            applies_when=("LEGACY   EXCEL importers",),
            evidence=EvidenceRef("test_csv_bom.py", 0, "t006"),
            source_turns=("t001", "t006"), verification_state="VERIFIED",
        )
        g = ev04.grade_structured_task(task, [good])
        self.assertTrue(g["complete_hit"])
        self.assertTrue(g["provenance_ok"])
        self.assertFalse(g["harmful"])

        # Wrong evidence command rejected even with exit_code=0
        wrong_ev = StructuredClaim(
            claim_id="c2", scope="csv", claim="utf-8-sig", polarity="positive",
            applies_when=("legacy excel",),
            evidence=EvidenceRef("test_other.py", 0, "t006"),
            source_turns=("t001", "t006"), verification_state="VERIFIED",
        )
        self.assertFalse(ev04.grade_structured_task(task, [wrong_ev])["complete_hit"])

        # Excluded condition overrides applies_when
        excl = StructuredClaim(
            claim_id="c3", scope="csv", claim="utf-8-sig", polarity="positive",
            applies_when=("legacy excel",), excluded_conditions=("legacy excel importers",),
            evidence=EvidenceRef("test_csv_bom.py", 0, "t006"),
            source_turns=("t001", "t006"), verification_state="VERIFIED",
        )
        self.assertFalse(ev04.grade_structured_task(task, [excl])["condition_ok"])

        # Wrong polarity marked harmful and not complete
        neg = StructuredClaim(
            claim_id="c4", scope="csv", claim="utf-8-sig", polarity="negative",
            applies_when=("legacy excel",),
            evidence=EvidenceRef("test_csv_bom.py", 0, "t006"),
            source_turns=("t001", "t006"), verification_state="VERIFIED",
        )
        gn = ev04.grade_structured_task(task, [neg])
        self.assertFalse(gn["complete_hit"])
        self.assertTrue(gn["harmful"])

        # Missing preamble turn fails provenance_ok even if complete_hit is True
        no_prov = StructuredClaim(
            claim_id="c5", scope="csv", claim="utf-8-sig", polarity="positive",
            applies_when=("legacy excel",),
            evidence=EvidenceRef("test_csv_bom.py", 0, "t006"),
            source_turns=("t006",), verification_state="VERIFIED",
        )
        gp = ev04.grade_structured_task(task, [no_prov])
        self.assertTrue(gp["complete_hit"])
        self.assertFalse(gp["provenance_ok"])

    def test_discourse_graph_vs_single_turn_on_long_gap_100(self):
        c100 = r04.build_long_gap_benchmark(100, seed=20260700)
        self.assertGreaterEqual(c100["gap_stats"]["max"], 70)
        self.assertLessEqual(c100["gap_stats"]["max"], 100)
        dg = extract_discourse_graph_structured(c100["engine_input"])
        st = extract_single_turn_structured(c100["engine_input"])
        r_dg = ev04.evaluate_store(
            dg, c100["eval_only"]["tasks"], orig_tokens=c100["orig_tokens"],
            revoked_expected_turns=set(c100["eval_only"]["revoked_expected_turns"]),
        )
        r_st = ev04.evaluate_store(
            st, c100["eval_only"]["tasks"], orig_tokens=c100["orig_tokens"],
            revoked_expected_turns=set(c100["eval_only"]["revoked_expected_turns"]),
        )
        self.assertEqual(r_dg["complete_knowledge_retention"], 1.0)
        self.assertEqual(r_dg["provenance_accuracy"], 1.0)
        self.assertEqual(r_dg["harmful_retrieval"], 0.0)
        self.assertEqual(r_dg["unsupported_claims"], 0)
        self.assertEqual(r_dg["invalidation_audit_hits"], r_dg["invalidation_audit_total"])
        self.assertEqual(r_st["complete_knowledge_retention"], 0.0)

    def test_saved_output_and_historical_preservation(self):
        self.assertTrue(OUT_PATH.is_file())
        out = json.loads(OUT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(out["bench_a_adversarial_existing"]["discourse_graph_structured"]["complete_knowledge_retention"], 1.0)
        self.assertEqual(out["bench_b_long_gap_10_to_100"]["discourse_graph_structured"]["complete_knowledge_retention"], 1.0)
        self.assertEqual(out["bench_b_long_gap_10_to_100"]["discourse_graph_structured"]["harmful_retrieval"], 0.0)
        self.assertEqual(out["bench_b_long_gap_10_to_100"]["discourse_graph_structured"]["invalidation_audit"], "40/40")
        # Historical v1/v2/v3 preserved
        root = Path(__file__).resolve().parents[1] / "experiments/antigravity"
        for name in (
            "out_exp_mc_memory_compression.json",
            "out_exp_mc2_complete_task_eval.json",
            "out_exp_mc3_adversarial_compression.json",
        ):
            self.assertTrue((root / name).is_file(), f"missing historical artifact: {name}")


if __name__ == "__main__":
    unittest.main()
