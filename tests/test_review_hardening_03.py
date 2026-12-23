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

    def test_case_574_preserves_valid_prereq_and_delivers_conflict_bundle(self):
        """Case 574: IMPROVES_ON preference must NOT invalidate an otherwise valid prerequisite."""
        eng = self._make_engine()
        notes = [
            {"id": "n0", "summary": "note n0 gamma", "body": "guidance for gamma task rule zeroonly", "status": "VERIFIED", "applies_when": ["all"], "edges": []},
            {"id": "n1", "summary": "note n1 alpha", "body": "guidance for alpha task rule 1", "status": "VERIFIED", "applies_when": ["all"], "edges": [{"relation": "DEPENDS_ON", "target": "n0"}]},
            {"id": "n3", "summary": "note n3 gamma", "body": "guidance for gamma task rule 3", "status": "VERIFIED", "applies_when": ["c3"], "edges": [{"relation": "IMPROVES_ON", "target": "n0"}, {"relation": "CONTRADICTS", "target": "n1"}]},
        ]
        eng.write_notes_bulk(notes, write_receipts=True)
        eng.rebuild_from_vault()
        full = eng.retrieve_verified("guidance alpha", context={"c1", "c3"}, budget=400, channel="pull")
        cards_by_id = {c["id"]: c for c in full["cards"]}
        self.assertEqual(sorted(cards_by_id), ["n0", "n1", "n3"])
        self.assertTrue(cards_by_id["n1"]["conflict"])
        self.assertTrue(cards_by_id["n3"]["conflict"])
        self.assertFalse(cards_by_id["n0"]["conflict"])
        # Tight budget withholds the entire conflict+prerequisite bundle atomically.
        tight = eng.retrieve_verified("guidance alpha", context={"c1", "c3"}, budget=full["tokens"] - 1, channel="pull")
        self.assertEqual(tight["cards"], [])
        # Standalone query matching ONLY replaced n0 does not recommend n0 alone.
        pref = eng.retrieve_verified("zeroonly", context={"c1", "c3"}, budget=400, channel="pull")
        self.assertEqual(pref["cards"], [])

    def test_case_882_excludes_out_of_scope_prereq_and_dependent_returns_improvement(self):
        """Case 882: out-of-scope n0 excludes dependent n1; independently valid n2 is returned."""
        eng = self._make_engine()
        notes = [
            {"id": "n0", "summary": "note n0 gamma", "body": "guidance for gamma task rule 0", "status": "VERIFIED", "applies_when": ["c3"], "edges": []},
            {"id": "n1", "summary": "note n1 gamma", "body": "guidance for gamma task rule 1", "status": "VERIFIED", "applies_when": ["all"], "edges": [{"relation": "DEPENDS_ON", "target": "n0"}]},
            {"id": "n2", "summary": "note n2 beta", "body": "guidance for beta task rule 2", "status": "VERIFIED", "applies_when": ["c1"], "edges": [{"relation": "IMPROVES_ON", "target": "n0"}, {"relation": "CONTRADICTS", "target": "n1"}]},
        ]
        eng.write_notes_bulk(notes, write_receipts=True)
        eng.rebuild_from_vault()
        res = eng.retrieve_verified("guidance alpha", context={"c1"}, budget=120, channel="pull")
        self.assertEqual([c["id"] for c in res["cards"]], ["n2"])
        self.assertFalse(res["cards"][0]["conflict"])

    def test_case_155_out_of_scope_dep_prevents_improves_on_suppression(self):
        """Case 155: n2 (DEPENDS_ON out-of-scope n0) is invalid and must NOT suppress valid n1."""
        eng = self._make_engine()
        notes = [
            {"id": "n0", "summary": "note n0 beta", "body": "guidance for beta task rule 0", "status": "VERIFIED", "applies_when": ["c3"], "edges": []},
            {"id": "n1", "summary": "note n1 beta", "body": "guidance for beta task rule 1", "status": "VERIFIED", "applies_when": ["all"], "edges": []},
            {"id": "n2", "summary": "note n2 gamma", "body": "guidance for gamma task rule 2", "status": "VERIFIED", "applies_when": ["c1"], "edges": [{"relation": "DEPENDS_ON", "target": "n0"}, {"relation": "IMPROVES_ON", "target": "n1"}]},
        ]
        eng.write_notes_bulk(notes, write_receipts=True)
        eng.rebuild_from_vault()
        res = eng.retrieve_verified("guidance alpha", context={"c1", "c2"}, budget=200, channel="pull")
        self.assertEqual([c["id"] for c in res["cards"]], ["n1"])


if __name__ == "__main__":
    unittest.main()
