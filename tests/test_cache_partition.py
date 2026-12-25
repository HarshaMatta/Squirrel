"""Tests for per-partition hybrid cache invalidation (actor, rights, source, shared)."""
import json
import unittest

from memengine.v2.records import digest
from tests import test_m2, test_sprint


class CachePartitionTests(unittest.TestCase):
    setUp = test_sprint.Sprint.setUp
    note = test_sprint.Sprint.note
    enable = test_sprint.Sprint.enable
    find = test_sprint.Sprint.find

    def test_revoke_invalidates_only_revoked_actor(self):
        self.enable()
        self.note("item", "CSV export")
        other_tok = test_m2.grant(self.s, "ben", "reader2", {"read"})

        self.find("CSV")
        self.s.call(other_tok, "search", query="CSV", strategy="rerank")
        key_b = digest(self.b.encode())
        key_other = digest(other_tok.encode())

        self.assertTrue(any(k[0] == key_b for k in self.s.hybrid.cache))
        self.assertTrue(any(k[0] == key_other for k in self.s.hybrid.cache))

        self.s.revoke(self.b)
        self.assertFalse(any(k[0] == key_b for k in self.s.hybrid.cache))
        self.assertTrue(any(k[0] == key_other for k in self.s.hybrid.cache))

    def test_set_rights_invalidates_only_matching_scope_and_user(self):
        self.enable()
        self.note("item", "CSV export")
        self.s.set_rights("carl", "lab", "work", "other_pol", {"read", "submit"})
        carl_w = self.s.delegate("carl", "w2", "lab", "work", "other_pol", {"read", "submit"})
        self.s.call(carl_w, "submit", source="c_doc", key="c1", parent=None, content="CSV export carl")
        self.s.run_one()

        self.find("CSV")
        self.s.call(carl_w, "search", query="CSV", strategy="rerank")
        key_b = digest(self.b.encode())
        key_carl = digest(carl_w.encode())

        self.s.set_rights("ben", "demo", "export", "team", {"read"})
        self.assertFalse(any(k[0] == key_b for k in self.s.hybrid.cache))
        self.assertTrue(any(k[0] == key_carl for k in self.s.hybrid.cache))

    def test_restrict_and_delete_invalidate_only_target_source_in_scope(self):
        self.enable()
        self.note("item1", "CSV export one")
        self.note("item2", "CSV export two")
        self.s.set_rights("carl", "lab", "work", "other_pol", {"read", "submit"})
        carl_w = self.s.delegate("carl", "w2", "lab", "work", "other_pol", {"read", "submit"})
        self.s.call(carl_w, "submit", source="item1", key="c1", parent=None, content="CSV export carl")
        self.s.run_one()

        self.find("CSV")
        self.s.call(carl_w, "search", query="CSV", strategy="rerank")
        key_b = digest(self.b.encode())
        key_carl = digest(carl_w.encode())

        self.call("restrict", source="item1", version=1)
        self.assertFalse(any(k[0] == key_b and k[4] == "item1" for k in self.s.hybrid.cache))
        self.assertTrue(any(k[0] == key_b and k[4] == "item2" for k in self.s.hybrid.cache))
        self.assertTrue(any(k[0] == key_carl and k[4] == "item1" for k in self.s.hybrid.cache))

        self.call("delete", source="item2", version=1)
        self.assertFalse(any(k[0] == key_b and k[4] == "item2" for k in self.s.hybrid.cache))
        self.assertTrue(any(k[0] == key_carl and k[4] == "item1" for k in self.s.hybrid.cache))

    def test_disclosure_rule_and_private_source_invalidate_shared_entries(self):
        self.enable()
        self.note("public_doc", "CSV public")
        act = json.dumps({"id": "e1", "type": "decision", "decision": "ok", "text": "CSV private"})
        self.call("submit", source="priv_act", key="p1", parent=None, kind="activity", content=act)
        self.s.run_one()
        self.s.disclosure_rule(self.a, "priv_act", "ok", "CSV shared rule")

        res = self.find("CSV", budget=1600)
        self.assertTrue(any(it.get("source") is None for it in res["items"]))
        key_b = digest(self.b.encode())
        self.assertTrue(any(k[0] == key_b and k[4] is None for k in self.s.hybrid.cache))
        self.assertTrue(any(k[0] == key_b and k[4] == "public_doc" for k in self.s.hybrid.cache))

        # Updating disclosure_rule invalidates None-source shared entries, keeping public_doc cached.
        self.s.disclosure_rule(self.a, "priv_act", "ok", None)
        self.assertFalse(any(k[0] == key_b and k[4] is None for k in self.s.hybrid.cache))
        self.assertTrue(any(k[0] == key_b and k[4] == "public_doc" for k in self.s.hybrid.cache))

        # Restricting private source also clears None-source shared entries.
        self.s.disclosure_rule(self.a, "priv_act", "ok", "CSV shared rule 2")
        self.find("CSV", budget=1600)
        self.assertTrue(any(k[0] == key_b and k[4] is None for k in self.s.hybrid.cache))
        self.call("restrict", source="priv_act", version=1)
        self.assertFalse(any(k[0] == key_b and k[4] is None for k in self.s.hybrid.cache))
        self.assertTrue(any(k[0] == key_b and k[4] == "public_doc" for k in self.s.hybrid.cache))


if __name__ == "__main__":
    unittest.main()
