"""Direct engine tests for the public Service.visibility_counts API."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from memengine.v2.service import MAX_ATTEMPTS, Service
from tests.test_m2 import grant


class VisibilityCountsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="sq-status-api-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "store"
        self.s = self.enterContext(Service(self.root))
        self.ana = grant(self.s, "ana", "author")
        self.ben = grant(self.s, "ben", "reader", {"read"})
        self.s.set_rights("carol", "demo", "export", "team", {"submit"})
        self.carol = self.s.delegate("carol", "submitter", "demo", "export", "team", {"submit"})

    def submit(self, source="doc", key="one", content="Invoice identifiers are immutable."):
        return self.s.call(self.ana, "submit", source=source, key=key, parent=None, content=content)

    def test_counts_require_read_and_are_read_only(self):
        before = self.s.one("SELECT count(*) FROM audit")[0]
        for bad in ("fake-token", None, 123):
            with self.assertRaises(PermissionError):
                self.s.visibility_counts(bad)
        with self.assertRaises(PermissionError):
            self.s.visibility_counts(self.carol)
        summary = self.s.visibility_counts(self.ben)
        self.assertEqual(summary, {
            "visible": {"sources": 0, "pending_jobs": 0, "failed_jobs": 0},
            "incomplete_sources": 0,
            "store": {"schema_ok": True, "missing_tables": []},
        })
        self.assertEqual(self.s.one("SELECT count(*) FROM audit")[0], before)

        # Counts only: no source names or content are returned and no audit is written.
        self.submit(content="CANARY_STATUS_NO_CONTENT_123")
        before = self.s.one("SELECT count(*) FROM audit")[0]
        for token in (self.ana, self.ben):
            text = str(self.s.visibility_counts(token))
            self.assertNotIn("CANARY_STATUS_NO_CONTENT_123", text)
            self.assertNotIn("doc", text)
        self.assertEqual(self.s.one("SELECT count(*) FROM audit")[0], before)

    def test_store_schema_check_reports_missing_tables(self):
        self.s.db.execute("DROP TABLE approval_extractions")
        self.s.db.execute("DROP TABLE source_approvals")
        summary = self.s.visibility_counts(self.ana)
        self.assertIs(summary["store"]["schema_ok"], False)
        self.assertEqual(summary["store"]["missing_tables"],
                         ["approval_extractions", "source_approvals"])

    def test_visibility_pending_completion_failure_and_restriction(self):
        submitted = self.submit()
        self.assertEqual(submitted["version"], 1)
        pending = self.s.visibility_counts(self.ana)
        self.assertEqual(pending["visible"],
                         {"sources": 1, "pending_jobs": 1, "failed_jobs": 0})
        self.assertEqual(pending["incomplete_sources"], 1)
        self.assertEqual(self.s.visibility_counts(self.ben)["visible"], pending["visible"])

        self.assertTrue(self.s.run_one())
        complete = self.s.visibility_counts(self.ana)
        self.assertEqual(complete["visible"],
                         {"sources": 1, "pending_jobs": 0, "failed_jobs": 0})
        self.assertEqual(complete["incomplete_sources"], 0)
        self.assertEqual(self.s.visibility_counts(self.ben)["visible"]["sources"], 1)

        self.s.call(self.ana, "restrict", source="doc", version=1)
        self.assertEqual(self.s.visibility_counts(self.ana)["visible"]["sources"], 1)
        self.assertEqual(self.s.visibility_counts(self.ben)["visible"]["sources"], 0)

        # A failing job retries up to MAX_ATTEMPTS, then reports failed/incomplete.
        original = self.s.processor
        self.addCleanup(setattr, self.s, "processor", original)
        self.s.processor = lambda content: (0, "0" * 64)
        bad = self.submit(source="bad", key="two", content="Unprocessed content.")
        self.assertEqual(bad["version"], 1)
        for attempt in range(1, MAX_ATTEMPTS + 1):
            self.assertTrue(self.s.run_one())
            counts = self.s.visibility_counts(self.ben)
            if attempt < MAX_ATTEMPTS:
                self.assertEqual(counts["visible"],
                                 {"sources": 1, "pending_jobs": 1, "failed_jobs": 0})
            else:
                self.assertEqual(counts["visible"],
                                 {"sources": 1, "pending_jobs": 0, "failed_jobs": 1})
            self.assertEqual(counts["incomplete_sources"], 1)
            self.assertEqual(self.s.one("SELECT state FROM jobs WHERE id=?", bad["job"])[0],
                             "pending" if attempt < MAX_ATTEMPTS else "failed")


if __name__ == "__main__":
    unittest.main()
