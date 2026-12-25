"""Gate 2 regression tests for reproduced bugs."""
import json
import unittest

from memengine.v2.records import digest
from tests import test_m2, test_sprint


class SharedCacheInvalidationRegressions(unittest.TestCase):
    setUp = test_sprint.Sprint.setUp
    enable = test_sprint.Sprint.enable

    def test_revoke_and_set_rights_invalidate_other_actors_shared_none_cache_entries(self):
        self.enable()
        self.s.set_rights("alice", "lab", "work", "team", {"read", "submit", "contribute"})
        self.s.set_rights("bob", "lab", "work", "team", {"read"})
        alice_w = self.s.delegate("alice", "alice_w", "lab", "work", "team", {"read", "submit", "contribute"})
        bob_r1 = self.s.delegate("bob", "bob_r1", "lab", "work", "team", {"read"})
        bob_r2 = self.s.delegate("bob", "bob_r2", "lab", "work", "team", {"read"})

        act = json.dumps({"id": "e1", "type": "decision", "decision": "ok", "text": "private canary"})
        self.s.call(alice_w, "submit", source="priv_act", key="p1", parent=None, kind="activity", content=act)
        self.s.run_one()
        self.s.disclosure_rule(alice_w, "priv_act", "ok", "CSV shared conclusion")

        res = self.s.call(bob_r1, "search", query="CSV", strategy="rerank", budget=1600)
        self.assertTrue(any(it.get("source") is None for it in res["items"]))
        key_r1 = digest(bob_r1.encode())
        self.assertTrue(any(k[0] == key_r1 and k[4] is None for k in self.s.hybrid.cache))

        # Revoking the submitting grant removes _shared visibility for bob_r1; stale None-source cache must clear.
        self.s.revoke(alice_w)
        self.assertFalse(any(k[0] == key_r1 and k[4] is None for k in self.s.hybrid.cache))

        # Re-populate via a second submitting grant for alice, cache under bob_r2, then drop submit via set_rights.
        alice_w2 = self.s.delegate("alice", "alice_w2", "lab", "work", "team", {"read", "submit", "contribute"})
        self.s.call(alice_w2, "submit", source="priv_act2", key="p2", parent=None, kind="activity", content=act)
        self.s.run_one()
        self.s.disclosure_rule(alice_w2, "priv_act2", "ok", "CSV shared conclusion two")

        res2 = self.s.call(bob_r2, "search", query="CSV", strategy="rerank", budget=1600)
        self.assertTrue(any(it.get("source") is None for it in res2["items"]))
        key_r2 = digest(bob_r2.encode())
        self.assertTrue(any(k[0] == key_r2 and k[4] is None for k in self.s.hybrid.cache))

        self.s.set_rights("alice", "lab", "work", "team", {"read"})
        self.assertFalse(any(k[0] == key_r2 and k[4] is None for k in self.s.hybrid.cache))


if __name__ == "__main__":
    unittest.main()
