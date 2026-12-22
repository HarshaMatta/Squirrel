"""Role B regression tests verifying Astra Audit 01 repairs (S1, S2, S6, G5, B1, B3, B5, H1)."""
from __future__ import annotations

import itertools
import json
import tempfile
import unittest
from pathlib import Path

from benchmarks.tools.distractors import inject_distractors
from benchmarks.tools.report import build_closed_manifest
from experiments.antigravity.exp_d_evolution import reconcile_duplicates, resolve_lineage
from experiments.antigravity.exp_f_tier6_scorer import _project_blind_case, evaluate_retriever
from experiments.antigravity.exp_g4_sqlite_unified_engine import UnifiedSQLiteVaultEngine
from experiments.antigravity.exp_h2_blackbox_arch import run_all as run_h2
from experiments.antigravity.rigor_utils import record_experiment

ROOT = Path(__file__).resolve().parent.parent


class RoleBHardeningTests(unittest.TestCase):
    def test_s1_stale_receipt_never_certifies_edited_note(self):
        with tempfile.TemporaryDirectory() as td:
            eng = UnifiedSQLiteVaultEngine(Path(td) / "vault")
            eng.write_note(
                {"id": "b", "file_rev": 1, "status": "VERIFIED", "summary": "beta", "body": "beta verified"},
                write_receipt=True,
            )
            eng.rebuild_from_vault()
            # Overwrite with revision 2 PROPOSED without a new receipt
            eng.write_note(
                {"id": "b", "file_rev": 2, "status": "PROPOSED", "summary": "edited", "body": "edited unverified"},
                write_receipt=False,
            )
            eng.sync_incremental()
            rows_sync = eng.query("edited")
            self.assertEqual(len(rows_sync), 1)
            self.assertNotEqual(rows_sync[0]["eff_status"], "VERIFIED")
            eng.rebuild_from_vault()
            rows_reb = eng.query("edited")
            self.assertEqual(len(rows_reb), 1)
            self.assertNotEqual(rows_reb[0]["eff_status"], "VERIFIED")
            # Also verify SAME-revision content edit invalidates receipt via note_sha256!
            eng.write_note(
                {"id": "c", "file_rev": 1, "status": "VERIFIED", "summary": "orig", "body": "orig"},
                write_receipt=True,
            )
            eng.write_note(
                {"id": "c", "file_rev": 1, "status": "VERIFIED", "summary": "tampered", "body": "tampered"},
                write_receipt=False,
            )
            eng.rebuild_from_vault()
            rows_tampered = eng.query("tampered")
            self.assertEqual(len(rows_tampered), 1)
            self.assertNotEqual(rows_tampered[0]["eff_status"], "VERIFIED")
            eng.close()

    def test_s6_mismatched_receipt_filename_and_note_id_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            eng = UnifiedSQLiteVaultEngine(Path(td) / "vault")
            eng.write_note({"id": "a", "file_rev": 1, "status": "PROPOSED", "summary": "alpha", "body": "alpha"}, write_receipt=False)
            eng.write_note({"id": "b", "file_rev": 1, "status": "PROPOSED", "summary": "alpha", "body": "alpha"}, write_receipt=False)
            eng.rebuild_from_vault()
            # Malformed receipt: filename b.json declaring note_id "a"
            (eng.receipts_dir / "b.json").write_text(
                json.dumps({"note_id": "a", "status": "VERIFIED", "file_rev": 1}),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "S6"):
                eng.sync_incremental()
            with self.assertRaisesRegex(ValueError, "S6"):
                eng.rebuild_from_vault()
            eng.close()

    def test_s2_pre_limit_scope_filter_prevents_starvation(self):
        with tempfile.TemporaryDirectory() as td:
            eng = UnifiedSQLiteVaultEngine(Path(td) / "vault")
            for i in range(32):
                eng.write_note(
                    {"id": f"d{i:02d}", "file_rev": 1, "status": "VERIFIED", "summary": f"alpha noise {i}", "body": "alpha", "applies_when": ["other"]},
                    write_receipt=True,
                )
            eng.write_note(
                {"id": "z", "file_rev": 1, "status": "VERIFIED", "summary": "alpha target", "body": "alpha", "applies_when": ["target_scope"]},
                write_receipt=True,
            )
            eng.rebuild_from_vault()
            rows = eng.query("alpha", context={"target_scope"}, filter_by_scope=True, limit=1)
            self.assertEqual([r["id"] for r in rows], ["z"])
            eng.close()

    def test_g5_supersedes_chain_permutation_and_rename_invariant(self):
        # All 6 permutations across two opposing naming schemes MUST yield only newest!
        for oldest, mid, newest in (("a", "b", "c"), ("c", "b", "a")):
            base = {
                oldest: {"status": "VERIFIED", "applies_when": ["all"], "edges": []},
                mid: {"status": "VERIFIED", "applies_when": ["all"], "edges": [{"relation": "SUPERSEDES", "target": oldest}]},
                newest: {"status": "VERIFIED", "applies_when": ["all"], "edges": [{"relation": "SUPERSEDES", "target": mid}]},
            }
            for perm in itertools.permutations([oldest, mid, newest]):
                ordered = {k: base[k] for k in perm}
                res = resolve_lineage(ordered, {"all"})
                with self.subTest(scheme=(oldest, mid, newest), perm=perm):
                    self.assertEqual(res["active"], [newest])

    def test_g5_reconcile_duplicates_respects_scope_and_branch(self):
        dups = reconcile_duplicates([
            {"id": "x", "author": "a1", "summary": "Enable WAL mode", "status": "PROPOSED", "applies_when": ["scope1"]},
            {"id": "y", "author": "a2", "summary": "Enable WAL mode", "status": "VERIFIED", "applies_when": ["scope2"]},
        ])
        self.assertEqual(len(dups), 2)

    def test_b1_distractors_do_not_leak_case_kind_in_ids(self):
        cases = json.loads((ROOT / "benchmarks/drafts/tier1_expanded_v2_opaque.json").read_text())
        swept = inject_distractors(cases[:4], extra_tokens=200, seed=42)
        for c in swept:
            for e in c["events"]:
                self.assertNotIn("share", e["id"].lower())
                self.assertNotIn("isolate", e["id"].lower())

    def test_b3_blind_projection_strips_tier6_labels(self):
        pack = json.loads((ROOT / "benchmarks/drafts/tier6_composite_v2_opaque.json").read_text())
        seen_keys = set()

        class Spy:
            name = "Spy"

            def predict_case(self, case, budget_tokens=160):
                seen_keys.update(case.keys())
                return {"returned": [], "positive": [], "tokens_used": 0}

        evaluate_retriever(pack, Spy(), budget_tokens=160)
        self.assertEqual(seen_keys, {"id", "query", "notes"})
        for forbidden in ("rationale", "type", "require_all", "require_any", "forbid", "require_empty"):
            self.assertNotIn(forbidden, seen_keys)

    def test_b5_ledger_dedup_includes_dataset_hashes(self):
        with tempfile.TemporaryDirectory() as td:
            lp = Path(td) / "ledger.jsonl"
            record_experiment("E1", "T", "s.py", {"k": 1}, {"d": "hashA"}, {"m": 1}, "sum", "cmd", ledger_path=lp)
            # Same exp_id + config, DIFFERENT dataset hash -> MUST append!
            record_experiment("E1", "T", "s.py", {"k": 1}, {"d": "hashB"}, {"m": 2}, "sum", "cmd", ledger_path=lp)
            # Identical exp_id + config + dataset hash -> MUST deduplicate!
            record_experiment("E1", "T", "s.py", {"k": 1}, {"d": "hashB"}, {"m": 2}, "sum", "cmd", ledger_path=lp)
            lines = [json.loads(x) for x in lp.read_text().splitlines() if x.strip()]
            self.assertEqual(len(lines), 2)

    def test_b3_closed_manifest_covers_all_drafts(self):
        m = build_closed_manifest(ROOT)
        self.assertIn("tier1_expanded_v2_opaque.json", m["tier1_packs"])
        self.assertIn("procedural_scale_50.json", m["tier1_packs"])
        self.assertIn("tier6_composite_v2_opaque.json", m["structured_packs"])
        self.assertIn("tier2_logs_heldout_v1", m["tier2_dirs"])
        self.assertEqual(
            m["tier2_dirs"]["tier2_logs_heldout_v1"]["split_label"],
            "in_tree_unexposed_dev_split_NOT_external_heldout",
        )

    def test_h1_blackbox_architectures_executable(self):
        res = run_h2()
        self.assertEqual(res["TypedLineageHybrid"]["rate"], 1.0)
        self.assertLess(res["ReceiptFlatNoGraph"]["rate"], 1.0)
        self.assertLess(res["FlatSearch"]["rate"], res["EventSourcedAppend"]["rate"])


if __name__ == "__main__":
    unittest.main()
