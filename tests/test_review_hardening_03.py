"""Hardening 03 — Regression tests for SQLite retrieve_verified() and G2 fallback."""
import tempfile
import unittest
from pathlib import Path

from experiments.antigravity.exp_g4_sqlite_unified_engine import UnifiedSQLiteVaultEngine


class TestSQLiteRetrieveVerified03(unittest.TestCase):
    def _make_engine(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        eng = UnifiedSQLiteVaultEngine(Path(td.name) / "vault")
        self.addCleanup(eng.close)
        return eng

    def test_zero_proposed_or_unconfirmed_leakage(self):
        eng = self._make_engine()
        notes = [
            {"id": "v1", "summary": "alpha verified", "body": "alpha verified rule", "status": "VERIFIED", "applies_when": ["all"], "edges": []},
            {"id": "p1", "summary": "alpha proposed", "body": "alpha proposed rule", "status": "PROPOSED", "applies_when": ["all"], "edges": []},
            {"id": "u1", "summary": "alpha unconfirmed", "body": "alpha unconfirmed rule", "status": "UNCONFIRMED", "applies_when": ["all"], "edges": []},
            {"id": "r1", "summary": "alpha rolledback", "body": "alpha rolledback rule", "status": "VERIFIED", "rolled_back": True, "applies_when": ["all"], "edges": []},
        ]
        eng.write_notes_bulk(notes, write_receipts=True)
        eng.rebuild_from_vault()
        # Unrestricted inspector still sees PROPOSED/UNCONFIRMED for diagnostics
        inspector_ids = {r["id"] for r in eng.query("alpha", context={"all"}, limit=10)}
        self.assertIn("p1", inspector_ids)
        # Dedicated verified delivery API NEVER leaks non-VERIFIED notes
        res = eng.retrieve_verified("alpha", context={"all"}, budget=400, channel="pull")
        self.assertEqual([c["id"] for c in res["cards"]], ["v1"])
        self.assertTrue(all(c["status"] == "VERIFIED" for c in res["cards"]))

    def test_g2_fallback_unusable_upgrade_preserves_predecessor(self):
        eng = self._make_engine()
        notes = [
            {"id": "dep_old", "summary": "old dep", "body": "old dep", "status": "VERIFIED", "applies_when": ["all"], "edges": []},
            {"id": "dep_new", "summary": "new dep", "body": "new dep", "status": "VERIFIED", "applies_when": ["all"], "edges": [{"relation": "SUPERSEDES", "target": "dep_old"}]},
            {"id": "base", "summary": "alpha base", "body": "alpha baseline", "status": "VERIFIED", "applies_when": ["all"], "edges": []},
            {"id": "upgrade", "summary": "alpha upgrade", "body": "alpha upgrade", "status": "VERIFIED", "applies_when": ["c1"], "edges": [{"relation": "IMPROVES_ON", "target": "base"}, {"relation": "DEPENDS_ON", "target": "dep_old"}]},
        ]
        eng.write_notes_bulk(notes, write_receipts=True)
        eng.rebuild_from_vault()
        res = eng.retrieve_verified("alpha", context={"c1"}, budget=400, channel="pull")
        self.assertEqual([c["id"] for c in res["cards"]], ["base"])

    def test_conditional_child_replaces_all_ancestor_and_no_duplicates(self):
        """Regression tests for Case 40 ('all' ancestor) and Case 49 (duplicate card ID)."""
        eng = self._make_engine()
        notes = [
            {"id": "n0", "summary": "alpha base", "body": "guidance alpha 0", "status": "VERIFIED", "applies_when": ["all"], "edges": []},
            {"id": "n1", "summary": "alpha mid", "body": "guidance alpha 1", "status": "VERIFIED", "applies_when": ["all"], "edges": []},
            {"id": "n2", "summary": "alpha spec", "body": "guidance alpha 2", "status": "VERIFIED", "applies_when": ["c2"], "edges": [{"relation": "IMPROVES_ON", "target": "n1"}]},
            {"id": "n3", "summary": "alpha child", "body": "guidance alpha 3", "status": "VERIFIED", "applies_when": ["all"], "edges": [{"relation": "DEPENDS_ON", "target": "n0"}]},
        ]
        eng.write_notes_bulk(notes, write_receipts=True)
        eng.rebuild_from_vault()
        res = eng.retrieve_verified("guidance alpha", context={"c1", "c2"}, budget=400, max_cards=10, channel="pull")
        ids = [c["id"] for c in res["cards"]]
        self.assertEqual(len(ids), len(set(ids)), "duplicate card emitted")
        self.assertIn("n2", ids)
        self.assertNotIn("n1", ids, "conditional IMPROVES_ON child must replace 'all' ancestor")
        self.assertIn("n0", ids)
        self.assertIn("n3", ids)

    def test_budget_accounts_for_full_serialized_json_and_atomic_bundle(self):
        eng = self._make_engine()
        notes = [
            {"id": "dep", "summary": "prereq", "body": "mandatory prereq body", "status": "VERIFIED", "applies_when": ["all"], "edges": []},
            {"id": "par", "summary": "alpha", "body": "alpha rule", "status": "VERIFIED", "applies_when": ["all"], "edges": [{"relation": "DEPENDS_ON", "target": "dep"}]},
        ]
        eng.write_notes_bulk(notes, write_receipts=True)
        eng.rebuild_from_vault()
        full = eng.retrieve_verified("alpha", context={"all"}, budget=400, channel="pull")
        self.assertEqual(sorted(c["id"] for c in full["cards"]), ["dep", "par"])
        tight = eng.retrieve_verified("alpha", context={"all"}, budget=full["tokens"] - 1, channel="pull")
        self.assertEqual(tight["cards"], [])

    def test_subset_scope_excludes_partial_and_out_of_scope_notes(self):
        """Kills M20_sql_scope_match_bypass: requires full subset applies_when <= context."""
        eng = self._make_engine()
        notes = [
            {"id": "exact_match", "summary": "alpha exact", "body": "alpha exact rule", "status": "VERIFIED", "applies_when": ["c1"], "edges": []},
            {"id": "partial_match", "summary": "alpha partial", "body": "alpha partial rule", "status": "VERIFIED", "applies_when": ["c1", "c2"], "edges": []},
            {"id": "other_scope", "summary": "alpha other", "body": "alpha other rule", "status": "VERIFIED", "applies_when": ["c3"], "edges": []},
        ]
        eng.write_notes_bulk(notes, write_receipts=True)
        eng.rebuild_from_vault()
        res_c1 = eng.retrieve_verified("alpha", context={"c1"}, budget=400, channel="pull")
        self.assertEqual([c["id"] for c in res_c1["cards"]], ["exact_match"])
        res_both = eng.retrieve_verified("alpha", context={"c1", "c2"}, budget=400, channel="pull")
        self.assertEqual(sorted(c["id"] for c in res_both["cards"]), ["exact_match", "partial_match"])


if __name__ == "__main__":
    unittest.main()
