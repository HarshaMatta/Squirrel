"""Tests for save-time scope classification and pre-ranking filtering."""
import unittest

from memengine.v2 import scope
from tests import test_sprint


class ScopeFilterTests(unittest.TestCase):
    setUp = test_sprint.Sprint.setUp
    note = test_sprint.Sprint.note

    def test_classifier_handles_unseen_wordings_and_ambiguity(self):
        self.assertEqual(scope.classify_scope("rehearsal copy: run plus_two then sum"), "non_live")
        self.assertEqual(scope.classify_scope("dry-run worksheet for checkout flow"), "non_live")
        self.assertEqual(scope.classify_scope("deprecated playbook, do not use"), "non_live")
        self.assertEqual(scope.classify_scope("practice only copy of production plan"), "non_live")
        self.assertEqual(scope.classify_scope("active rollout instructions: run double then min"), "live")
        self.assertEqual(scope.classify_scope("production instructions: begin with keep_even"), "live")
        self.assertEqual(scope.classify_scope("sample screening live plan: run plus_two then sum"), "live")
        self.assertEqual(scope.classify_scope("specimen transport sample 3, sandbox only"), "non_live")
        self.assertEqual(scope.classify_scope("notes from Tuesday meeting"), "unknown")

    def test_live_search_excludes_non_live_and_keeps_unknown(self):
        self.note("live_doc", "production instructions: run double then min")
        self.note("rehearsal_doc", "rehearsal copy: run double then max")
        self.note("dryrun_doc", "dry-run worksheet: run double then sum")
        self.note("ambig_doc", "double check Tuesday numbers")

        res = self.search(query="double", strategy="bm25", conditions=["live"], budget=1600)
        names = {it["source"] for it in res["items"]}
        self.assertIn("live_doc", names)
        self.assertIn("ambig_doc", names)
        self.assertNotIn("rehearsal_doc", names)
        self.assertNotIn("dryrun_doc", names)

        # Without conditions=["live"], legacy callers still see non-live records.
        full = self.search(query="double", strategy="bm25", budget=1600)
        self.assertIn("rehearsal_doc", {it["source"] for it in full["items"]})

    def test_purge_on_restrict(self):
        self.note("rehearsal_doc", "rehearsal copy: run double")
        self.assertTrue(self.s.db.execute("SELECT COUNT(*) FROM source_scopes").fetchone()[0])
        self.call("restrict", source="rehearsal_doc", version=1)
        self.assertEqual(self.s.db.execute("SELECT COUNT(*) FROM source_scopes").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
