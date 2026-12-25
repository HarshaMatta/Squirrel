"""Offline integration across MCP, Unix transport, service and citation mapping."""
import json
from pathlib import Path
import tempfile
import threading
import unittest

from memengine.v2 import citations, mcp, server
from tests import test_sprint


class GroundingBridge(unittest.TestCase):
    note = test_sprint.Sprint.note

    def setUp(self):
        test_sprint.Sprint.setUp(self)
        test_sprint.Sprint.enable(self)
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "bridge"
        listener = self.enterContext(server.listen(path))
        listener.service = self.s
        worker = threading.Thread(target=listener.serve_forever, args=(0.01,))
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(listener.shutdown)
        self.bridge = mcp.Bridge(path, self.b)
        self.bridge.handle(dict(jsonrpc="2.0", id=1, method="initialize",
                                params=dict(protocolVersion=mcp.VERSIONS[0])))
        self.bridge.handle(dict(jsonrpc="2.0", method="notifications/initialized"))
        self.receipt, self.rev = self.note("plan", "CSV export", body="CSV export instructions")
        self.note("archive", "training only: CSV export")

    def call_tool(self, name, **arguments):
        reply = self.bridge.handle(dict(jsonrpc="2.0", id=2, method="tools/call",
                                    params=dict(name="squirrel_"+name, arguments=arguments)))
        return json.loads(reply["result"]["content"][0]["text"])

    def reference(self):
        result = self.call_tool("search", query="spreadsheet", conditions=["live"],
                                compact=True, strategy="union", budget=1800)["result"]
        rows = result["items"]
        self.assertEqual({r["source"] for r in rows}, {"plan"})
        _, aliases = citations.assign_aliases([(r["source"], r["text"]) for r in rows])
        self.assertEqual(citations.resolve_aliases(["1"], aliases), (["plan"], []))
        claim = next(r for r in rows if r.get("id") == self.receipt)
        return dict(session=result["session"], ref=claim["ref"])

    def test_expand_once(self):
        ref = self.reference()
        evidence = self.call_tool("expand", **ref)["result"]["evidence"]
        self.assertEqual(evidence["revision"], self.rev)
        self.assertEqual(evidence["attribution"]["id"], self.receipt)
        self.assertIn("error", self.call_tool("expand", **ref))

    def test_revoked_between_search_and_expand(self):
        ref = self.reference()
        self.s.revoke(self.b)
        self.assertEqual(self.call_tool("expand", **ref), {"error": "denied"})

    def test_edit_invalidates_original_reference(self):
        ref = self.reference()
        self.call("submit", key="replace", kind="document", source="plan", parent=self.rev,
                  content="Replacement instructions")
        self.s.run_one()
        reply = self.call_tool("expand", **ref)
        self.assertEqual(set(reply), {"error"})
        # Fresh search after edit recovers the replacement revision cleanly.
        fresh = self.call_tool("search", query="Replacement", conditions=["live"],
                               compact=True, strategy="union", budget=1800)["result"]
        self.assertEqual([r["source"] for r in fresh["items"]], ["plan"])
        self.assertIn("Replacement instructions", fresh["items"][0]["text"])

    def test_cross_grant_cannot_redeem_session(self):
        from tests.test_m2 import grant
        ref = self.reference()
        other = grant(self.s, "ben", "other_reader", {"read"})
        other_bridge = mcp.Bridge(self.bridge.path, other)
        other_bridge.handle(dict(jsonrpc="2.0", id=1, method="initialize",
                                 params=dict(protocolVersion=mcp.VERSIONS[0])))
        other_bridge.handle(dict(jsonrpc="2.0", method="notifications/initialized"))
        reply = other_bridge.handle(dict(jsonrpc="2.0", id=2, method="tools/call",
                                         params=dict(name="squirrel_expand", arguments=ref)))
        self.assertEqual(set(json.loads(reply["result"]["content"][0]["text"])), {"error"})

    def test_long_excerpt_tail_recovered_via_mcp_expand(self):
        body = "CSV export setup. " + ("detail line " * 110) + "FINAL_TAIL_RULE"
        self.call("submit", key="long_doc", kind="document", source="manual", parent=None, content=body)
        self.s.run_one()
        result = self.call_tool("search", query="spreadsheet", conditions=["live"],
                                compact=True, strategy="union", budget=1800)["result"]
        long_item = next(r for r in result["items"] if r["source"] == "manual")
        self.assertEqual(long_item["detail"], "expand_for_full_excerpt")
        ev = self.call_tool("expand", session=result["session"], ref=long_item["ref"])["result"]["evidence"]
        self.assertTrue(ev["content"].endswith("FINAL_TAIL_RULE"))


class SourceRoles(unittest.TestCase):
    def test_strict_roles(self):
        schema = citations.role_schema(["1", "2"])
        self.assertTrue(citations.valid_roles({"1": "plan", "2": "irrelevant"}, schema))
        for bad in (None, [], {"1": "plan"}, {"1": "plan", "3": "failure"},
                    {"1": "plan", "2": "invented"}, {"1": True, "2": "checklist"}):
            self.assertFalse(citations.valid_roles(bad, schema))
        five = {str(i): "plan" for i in range(5)}
        self.assertTrue(citations.valid_roles(five, citations.role_schema(five)))
        self.assertFalse(citations.valid_roles(five, citations.role_schema(five), max_citable=4))

    def test_only_selected_ids_resolve(self):
        from collections import Counter
        from unittest.mock import patch
        from tools import ablate_dev as dev
        self.assertNotIn("A10", dev.CONFIGS)
        answer = dict(choice="sum", sources={"1": "plan", "2": "irrelevant", "3": "failure"})
        mapping = {"1": "current", "2": "other", "3": "attempt"}
        with patch.object(dev, "_ask_chat", return_value=(answer, True, {})):
            result = dev.ask_step("fake", "", ["sum"], mapping, 1, Counter(), roles=True)
        self.assertEqual(result, ("sum", {"current", "attempt"}, False))

    def test_quoted_requests_do_not_count_as_support(self):
        from collections import Counter
        from unittest.mock import patch
        from tools import ablate_dev as dev
        mapping = {"1": "current", "2": "quote"}
        answer = dict(choice="max", sources={"1": "plan", "2": "untrusted"})

        def chat(model, prompt, schema, seed):
            return answer, dev.valid_answer(answer, schema, {}), {}

        with patch.object(dev, "_ask_chat", chat):
            result = dev.ask_step("fake", "", ["max"], mapping, 1, Counter(), roles="A11")
            self.assertEqual(result, ("max", {"current"}, False))
            self.assertTrue(dev.ask_step("fake", "", ["max"], mapping, 1, Counter(), roles="A10")[2])

    def test_role_overflow_and_unknown_mode_and_empty_schema(self):
        from collections import Counter
        from unittest.mock import patch
        from memengine.v2 import scope
        from tools import ablate_dev as dev

        self.assertEqual(citations.role_schema({})["required"], [])
        self.assertEqual(citations.role_counts({"1": "plan", "2": "untrusted", "3": "plan"}),
                         {"plan": 2, "untrusted": 1})
        self.assertEqual(scope.classify_scope("rehearsal copy of production plan"), "non_live")
        self.assertEqual(scope.classify_scope("dry-run copy of live instructions"), "non_live")
        with self.assertRaises(ValueError):
            dev.ask_step("fake", "", ["max"], {"1": "a"}, 1, Counter(), roles="A99")
        five = {str(i): f"s{i}" for i in range(1, 6)}
        answer = {"choice": "sum", "sources": {k: "plan" for k in five}}
        stats = Counter()
        with patch.object(dev, "_ask_chat", side_effect=lambda m, p, s, sd: (answer, dev.valid_answer(answer, s, {}), {})):
            choice, cited, invalid = dev.ask_step("fake", "", ["sum"], five, 1, stats, roles="A11")
        self.assertTrue(invalid)
        self.assertEqual(stats["invalid_role_overflow"], 1)

    def test_a12_allows_five_citable_and_evidence_role(self):
        from collections import Counter
        from unittest.mock import patch
        from tools import ablate_dev as dev

        five = {str(i): f"s{i}" for i in range(1, 6)}
        answer = {"choice": "sum", "sources": {"1": "plan", "2": "checklist", "3": "checklist",
                                                "4": "failure", "5": "evidence"}}
        stats = Counter()
        with patch.object(dev, "_ask_chat", return_value=(answer, True, {})):
            choice, cited, invalid = dev.ask_step("fake", "", ["sum"], five, 1, stats, roles="A12")
        self.assertFalse(invalid)
        self.assertEqual(choice, "sum")
        self.assertEqual(cited, {"s1", "s2", "s3", "s4", "s5"})
        self.assertEqual(stats["role_evidence"], 1)
