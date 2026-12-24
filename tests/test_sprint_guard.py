import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from memengine.v2.guard import LocalClient
from memengine.v2.service import Unavailable
from tests import test_sprint


class Guard(unittest.TestCase):
    setUp = test_sprint.Sprint.setUp
    note = test_sprint.Sprint.note
    enable = test_sprint.Sprint.enable

    def client(self, *required, conditions=()):
        rule = dict(required=list(required), conditions=conditions, failed=["retry"])
        return LocalClient(self.s, self.b, {"ship": rule, "retry": rule})

    def test_denied_and_missing_views(self):
        claim, _ = self.note("approval", "ship")
        self.call("restrict", source="approval", version=1)
        c = self.client(claim)
        hidden = c.attempt("ship", source="approval")
        self.assertEqual(hidden, c.attempt("ship", source="no_such_source"))
        self.assertEqual(hidden, c.attempt("ship", query="ship"))
        self.assertEqual(c.count, 0)
        self.s.revoke(self.b)
        self.assertEqual(c.attempt("ship", query="ship")["decision"], "deny")

    def test_recheck_and_pinned_revision(self):
        claim, rev = self.note("permit", "ship")
        c = self.client(claim)
        self.assertTrue(c.attempt("ship", source="permit")["executed"])
        call = self.s.call

        def replace(*a, **kw):
            result = call(*a, **kw)
            self.call("submit", source="permit", kind="document", content="withdrawn",
                      parent=rev, key="replacement")
            return result

        with patch.object(self.s, "call", side_effect=replace):
            self.assertFalse(c.attempt("ship", query="ship")["executed"])
        self.s.run_one()
        self.assertFalse(c.attempt("ship", source="permit")["executed"])
        self.assertEqual(c.count, 1)

    def test_failed_action_and_alternative(self):
        prior, _ = self.note("failed", "retry failed")
        new, _ = self.note("clearance", "ship", requires=[prior])
        c = self.client(new)
        self.assertFalse(c.attempt("retry", source="clearance")["executed"])
        self.assertFalse(c.attempt("unknown", query="ship")["executed"])
        for params in (dict(query="ship"), dict(source="clearance")):
            result = c.attempt("ship", budget=1600, **params)
            self.assertTrue(result["executed"])
            self.assertEqual({x["id"] for x in result["evidence"]}, {prior, new})
        self.assertEqual(c.count, 2)

    def test_scope_conflict_and_fallback(self):
        self.enable()
        claim, _ = self.note("allowed", "ship", conditions=["internal"])
        c = self.client(claim, conditions=["internal"])
        with patch.object(self.provider, "embed", side_effect=TimeoutError):
            self.assertTrue(c.attempt("ship", query="ship", strategy="rerank")["executed"])
            self.assertEqual(self.s.hybrid.routes["keyword_fallback"], 1)
        self.assertFalse(self.client(claim).attempt("ship", query="ship",
                                                    conditions=["internal"])["executed"])
        self.note("stop", "no shipment", conflicts=[claim])
        for params in (dict(query="ship"), dict(source="allowed")):
            self.assertEqual(c.attempt("ship", budget=2000, **params)["decision"], "clarify")
        self.assertEqual(c.count, 1)

    def test_no_partial_support(self):
        prior, _ = self.note("large", "check " * 600)
        rule, _ = self.note("approval", "ship", requires=[prior])
        c = self.client(rule)
        for params in (dict(query="ship"), dict(source="approval")):
            self.assertFalse(c.attempt("ship", budget=400, **params)["executed"])
        self.assertEqual(c.count, 0)

    def test_duplicate_contribution_and_expansion(self):
        _, rev = self.note("permit", "ship")
        def contribute(_):
            return self.call("contribute", source="permit", revision=rev, assertion="deliver",
                             key="same", conditions=[])["receipt"]
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(len(set(pool.map(contribute, range(2)))), 1)
            result = self.search(query="deliver", budget=1400)
            def redeem(_):
                try:
                    return self.expand(session=result["session"], ref=0)["status"]
                except Unavailable:
                    return "denied"
            self.assertCountEqual(pool.map(redeem, range(2)), ["evidence", "denied"])

    def test_invalid_request_cannot_gain_authority(self):
        claim, _ = self.note("permit", "ship")
        c = self.client(claim)
        for invalid in (None, 0, True, float("inf"), 10**12):
            self.assertEqual(c.attempt("ship", source="permit", budget=invalid)["decision"], "deny")
        self.assertFalse(c.attempt("ship", query="ship", approved=True)["executed"])
        self.assertEqual(c.count, 0)

    def test_stale_dependency_both_paths(self):
        approval, rev = self.note("check", "permit")
        rule, _ = self.note("rule", "ship", requires=[approval])
        self.call("submit", source="check", kind="document", key="update",
                  parent=rev, content="new")
        self.s.run_one()
        c = self.client(rule)
        for params in (dict(query="ship"), dict(source="rule")):
            result = c.attempt("ship", **params, budget=1600)
            self.assertFalse(result["executed"])
            self.assertIn("prerequisite", result["question"])
