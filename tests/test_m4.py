import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from unittest.mock import patch

from memengine.baselines import count
from memengine.notes import encode
from memengine.v2.context import ALLOCATIONS
from memengine.v2.ranking import STRATEGIES
from memengine.v2.service import FreshnessUnavailable, Service, Unavailable
from memengine.v2.sources import transcript
from tests.test_m2 import grant


def units(result):
    return count(encode(dict(result=result)))


class ContextTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.s = self.enterContext(Service(self.tmp.name))
        self.a = grant(self.s, "ada", "writer")
        self.b = grant(self.s, "ben", "reader", {"read"})
        self.call = partial(self.s.call, self.a)
        self.search = partial(self.s.call, self.b, "search")
        self.expand = partial(self.s.call, self.b, "expand")

    def note(self, source, assertion, *, body=None, **fields):
        revision = self.call("submit", source=source, key=source, content=body or assertion,
                             parent=None, kind="document")["revision"]
        self.s.run_one()
        result = self.call("contribute", source=source, revision=revision, key=source+"x",
                           assertion=assertion, conditions=fields.pop("conditions", []), **fields)
        return result["receipt"], revision

    def test_transitive_conflicting_bundle(self):
        first, _ = self.note("policy", "Limit retention", conditions=["legacy"])
        second, _ = self.note("override", "Remove limit", conflicts=[first])
        self.note("billing", "Invoices", requires=[second])
        result = self.search(query="Invoices", budget=1000)
        self.assertEqual(result["status"], "clarify")
        self.assertEqual(set(result["warnings"]), {"check_conditions", "conflict"})
        self.assertEqual({item["source"] for item in result["items"]}, {"policy","override","billing"})
        # Alpha-only fixed-width IDs trim ~34 tokens of random hex overhead per card;
        # use budget=140 to stay below a single-card overview while preserving the assertion.
        small = self.search(query="Invoices", budget=140)
        self.assertEqual(small["status"], "insufficient_budget")
        self.assertIn("conflict", small["warnings"])
        self.assertFalse(small["items"])
        self.assertNotIn("check_conditions", self.search(query="Invoices", budget=1000,
                                                        conditions=["legacy"])["warnings"])
        self.call("restrict", source="policy", version=1)
        hidden = self.search(query="Invoices", budget=1000)
        self.assertFalse(hidden["items"])
        self.assertNotIn(first, encode(hidden))
        self.assertNotIn("retention", encode(hidden))

    def test_matched_budgets(self):
        for i in range(4):
            self.note(f"source{i}", f"Forecast {i}", body="record " * (5+i))
        for strategy in STRATEGIES:
            for allocation in ALLOCATIONS:
                for cap in [400,1000,2000]:
                    with self.subTest(strategy=strategy, allocation=allocation, cap=cap):
                        r = self.search(query="forecast", strategy=strategy,
                                        allocation=allocation, budget=cap)
                        used = units(r)
                        self.assertEqual(used+int(r["remaining"]), cap)
                        for item in r["items"]:
                            if "ref" not in item or cap-used < 35:
                                continue
                            more = self.expand(session=r["session"], ref=item["ref"])
                            used += units(more)
                            self.assertEqual(used + int(more["remaining"]), cap)
                        self.assertLessEqual(used, cap)

    def test_no_answer_and_invalid_options(self):
        self.note("name", "Exact CODE_42")
        for strategy in STRATEGIES:
            self.assertEqual(self.search(query="zebra", strategy=strategy)["status"], "abstain")
            self.assertEqual(self.search(query="CODE_42", strategy=strategy)["items"][0]["source"], "name")
        for kwargs in ({"strategy":"unknown"}, {"allocation":"bad"}, {"budget":1},
                       {"overview_budget":500}, {"conditions":"legacy"}, {"mode":"bad"}):
            with self.assertRaises(ValueError):
                self.search(query="code", **kwargs)

    def test_expansion_rechecks_grant_and_source(self):
        self.note("doc", "Example", body="secret passage")
        result = self.search(query="Example", budget=1000)
        args = dict(session=result["session"],ref=0)
        with self.assertRaises(Unavailable):
            self.call("expand", **args)
        self.assertEqual(self.expand(**args)["evidence"]["content"], "secret passage")
        with self.assertRaises(Unavailable):
            self.expand(**args)
        args["session"] = self.search(query="Example")["session"]
        self.call("restrict", source="doc", version=1)
        with self.assertRaises(Unavailable):
            self.expand(**args)
        self.assertFalse(self.search(query="secret")["items"])
        self.s.revoke(self.b)
        with self.assertRaises(PermissionError):
            self.expand(**args)

    def test_update_and_strong_freshness(self):
        _, rev = self.note("memo", "retention old")
        r = self.search(query="retention")
        self.call("submit", key="redo", source="memo", kind="document",
                  parent=rev, content="retention new")
        with self.assertRaises(Unavailable):
            self.expand(session=r["session"], ref=0)
        with self.assertRaises(FreshnessUnavailable):
            self.search(query="retention", mode="strong", timeout_ms=0)
        fresh = self.search(query="retention", budget=1000)
        self.assertIn("check_freshness", fresh["warnings"])
        self.assertEqual({c["freshness"] for c in fresh["items"]}, {"stale","incomplete"})
        self.s.run_one()
        fresh = self.search(query="retention", mode="strong")
        self.assertEqual([c["text"] for c in fresh["items"]], ["retention new"])

    def test_expansion_is_single_use_under_concurrency(self):
        self.note("doc", "Example")
        result = self.search(query="Example", budget=1000)
        ref = next(item["ref"] for item in result["items"] if "ref" in item)
        def read(_):
            try:
                self.expand(session=result["session"], ref=ref)
                return True
            except Unavailable:
                return False
        with ThreadPoolExecutor(4) as pool:
            self.assertEqual(sum(pool.map(read, range(8))), 1)

    def test_large_excerpt_and_expiry(self):
        raw = "# Heading\n" + "example " * 110 + "except weekends"
        self.call("submit", source="doc", content=raw, kind="document", parent=None, key="one")
        self.s.run_one()
        short = self.search(query="weekends", overview_budget=300, budget=1000)
        self.assertEqual(short["items"][0]["text"], "")
        self.assertEqual(self.expand(session=short["session"], ref=0)["evidence"]["content"], raw)
        with patch("memengine.v2.context.SESSION_TTL", 0):
            expired = self.search(query="example")
        with self.assertRaises(Unavailable):
            self.expand(session=expired["session"], ref=0)

    def test_private_projection_only(self):
        turns = transcript([dict(turn=1, role="user", speaker="bob", text="Cobalt detail", decision="move")])
        self.call("submit", key="x", source="private", kind="conversation", content=turns, parent=None)
        self.s.run_one()
        self.s.disclosure_rule(self.a, "private", "move", "Venue changed")
        for strategy in STRATEGIES:
            self.assertFalse(self.search(query="cobalt", strategy=strategy)["items"])
            result = self.search(query="venue", strategy=strategy)
            self.assertEqual(result["items"][0]["evidence"], "restricted")
            self.assertNotIn("session", result)
            self.assertNotIn("Cobalt", encode(result))

    def test_unavailable_edge_rolls_back(self):
        self.call("submit", key="doc", source="doc", parent=None, content="sample")
        rev = self.call("retrieve", source="doc")["revision"]
        with self.assertRaises(Unavailable):
            self.call("contribute", key="req", source="doc", assertion="invisible",
                      revision=rev, conditions=[], requires=["missing"])
        self.assertFalse(self.search(query="invisible")["items"])

    def test_related_unlinked_drafts_are_not_answers(self):
        for name, data in (("east", "Draft: limit visitor capacity to 60 on opening night."),
                           ("west", "Proposed visitor capacity is 80 for the launch.")):
            self.call("submit", key=name, source=name, parent=None, content=data)
            self.s.run_one()
        result = self.search(query="opening night")
        self.assertIn("compare_drafts", result["warnings"])
        self.assertEqual(result["status"], "clarify")
        self.assertEqual(len(result["items"]), 2)
        small = self.search(query="opening night", budget=200)
        self.assertEqual(small["status"], "insufficient_budget")
        self.assertFalse(small["items"])

    def test_foreign_scope_never_influences_ranking(self):
        self.note("memo", "Only public words")
        t = grant(self.s, "other", "manager", task="other")
        self.s.call(t, "submit", source="memo", key="new", parent=None, content="hiddenword")
        self.s.run_one()
        for strategy in STRATEGIES:
            result = self.search(query="hiddenword", strategy=strategy)
            self.assertEqual(result["status"], "abstain")
            self.assertFalse(result["items"])

    def test_delete_invalidates_session_and_links(self):
        prior, _ = self.note("first", "Never ship unchecked")
        self.note("second", "Deploy bundle", requires=[prior])
        result = self.search(query="Deploy", budget=1000)
        self.call("delete", source="first", version=1)
        with self.assertRaises(Unavailable):
            self.expand(session=result["session"], ref=0)
        after = self.search(query="Deploy", budget=1000)
        self.assertIn("missing_dependency", after["warnings"])
        self.assertEqual(after["items"], [])
        self.assertNotIn("unchecked", encode(after))

    def test_expand_does_not_overrun_or_clip(self):
        self.note("doc", "Example", body="detail " * 1000 + "except weekends")
        result = self.search(query="Example", budget=400)
        more = self.expand(session=result["session"], ref=0)
        self.assertEqual(more["status"], "insufficient_budget")
        self.assertNotIn("detail", encode(more))
        self.assertEqual(units(result)+units(more)+int(more["remaining"]),400)
