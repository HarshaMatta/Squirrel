"""Tests for save-time clause-level claim extraction (memengine.v2.capture)."""
import json
import unittest

from memengine.v2 import capture
from tests import test_sprint


class CaptureTests(unittest.TestCase):
    setUp = test_sprint.Sprint.setUp
    note = test_sprint.Sprint.note

    def test_extract_claims_preserves_polarity_scope_conditions_and_uncertainty(self):
        claims = capture.extract_claims(
            "Live plan: run double if tests pass. "
            "Do not deploy without finance approval! "
            "Maybe check tentative cache settings?"
        )
        self.assertEqual(len(claims), 3)

        c0, c1, c2 = claims
        self.assertEqual(c0["polarity"], "positive")
        self.assertFalse(c0["negated"])
        self.assertEqual(c0["scope"], "live")
        self.assertEqual(c0["conditions"], ["if tests pass"])
        self.assertFalse(c0["uncertain"])

        self.assertEqual(c1["polarity"], "negative")
        self.assertTrue(c1["negated"])
        self.assertEqual(c1["conditions"], ["without finance approval"])
        self.assertFalse(c1["uncertain"])

        self.assertTrue(c2["uncertain"])
        self.assertEqual(c2["polarity"], "positive")

    def test_run_one_populates_source_claims_without_creating_attributed_claims(self):
        self.call("submit", source="doc1", key="d1", parent=None,
                  content="Production plan: run double when approved. Do not skip audit.")
        self.s.run_one()

        # Must never insert into claims (no self-authorizing receipts).
        self.assertEqual(self.s.db.execute("SELECT COUNT(*) FROM claims").fetchone()[0], 0)
        rows = self.s.db.execute("SELECT * FROM source_claims").fetchall()
        self.assertEqual(len(rows), 2)

        with self.s.changed:
            actor = self.s._auth(capture.digest(self.b.encode()), "read")
            visible = self.s._visible(actor)
            loaded = capture.load_captured_claims(self.s.db, visible)
        self.assertEqual(len(loaded), 2)
        self.assertEqual(loaded[0]["source"], "doc1")
        self.assertEqual(loaded[0]["scope"], "live")
        self.assertEqual(loaded[0]["conditions"], ["when approved"])
        self.assertTrue(loaded[1]["negated"])
        self.assertEqual(loaded[1]["polarity"], "negative")

    def test_conversation_and_activity_parse_json_text_only(self):
        act = "\n".join([
            json.dumps({"id": "e1", "type": "test", "exit_code": 1, "text": "pytest failed on parser"}),
            json.dumps({"id": "e2", "type": "decision", "decision": "use_v2", "text": "Use v2 parser only if validated"}),
        ])
        self.call("submit", source="act_log", key="a1", parent=None, kind="activity", content=act)
        self.s.run_one()

        with self.s.changed:
            owner = self.s._auth(capture.digest(self.a.encode()), "read")
            reader = self.s._auth(capture.digest(self.b.encode()), "read")
            owner_claims = capture.load_captured_claims(self.s.db, self.s._visible(owner))
            reader_claims = capture.load_captured_claims(self.s.db, self.s._visible(reader))

        # Private activity source is visible only to submitting grant, never to reader.
        self.assertEqual(reader_claims, [])
        self.assertEqual(len(owner_claims), 2)
        self.assertTrue(owner_claims[0]["negated"])
        self.assertEqual(owner_claims[0]["assertion"], "pytest failed on parser")
        self.assertEqual(owner_claims[1]["conditions"], ["only if validated"])

    def test_purge_on_restrict_delete_and_revision_replacement(self):
        _, rev = self.note("plan", "Live plan: run double.")
        self.assertGreater(self.s.db.execute("SELECT COUNT(*) FROM source_claims").fetchone()[0], 0)

        # Replacement clears prior revision claims on publish.
        self.call("submit", source="plan", key="rep", parent=rev, kind="document",
                  content="Do not run double.")
        self.s.run_one()
        rows = self.s.db.execute("SELECT assertion, negated FROM source_claims").fetchall()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["negated"], 1)

        # Restrict removes source_claims.
        self.call("restrict", source="plan", version=2)
        self.assertEqual(self.s.db.execute("SELECT COUNT(*) FROM source_claims").fetchone()[0], 0)

        # Delete removes source_claims.
        self.note("plan2", "Live plan: run min.")
        self.assertGreater(self.s.db.execute("SELECT COUNT(*) FROM source_claims").fetchone()[0], 0)
        self.call("delete", source="plan2", version=1)
        self.assertEqual(self.s.db.execute("SELECT COUNT(*) FROM source_claims").fetchone()[0], 0)

    def test_legacy_store_fallback_reads_without_writing(self):
        self.note("legacy_doc", "Live plan: do not ship without review.")
        self.s.db.execute("DELETE FROM source_claims")
        with self.s.changed:
            actor = self.s._auth(capture.digest(self.b.encode()), "read")
            visible = self.s._visible(actor)
            loaded = capture.load_captured_claims(self.s.db, visible)
        self.assertEqual(len(loaded), 1)
        self.assertTrue(loaded[0]["negated"])
        self.assertEqual(self.s.db.execute("SELECT COUNT(*) FROM source_claims").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
