"""Tests for MCP squirrel_readiness schema, argument validation, and readiness decisions."""
import json
import unittest
from unittest.mock import patch

from memengine.notes import encode
from memengine.v2 import mcp, readiness, server
from tests import test_m4
from tests.test_m2 import grant


class McpReadinessBridgeTests(unittest.TestCase):
    def setUp(self):
        self.bridge = mcp.Bridge("socket", "private-grant")
        mock = patch("memengine.v2.mcp.request", return_value={"result": readiness.ready_response()})
        self.request = mock.start()
        self.addCleanup(mock.stop)
        self.rpc("initialize", protocolVersion="2025-11-25")
        self.assertIsNone(self.bridge.handle(dict(jsonrpc="2.0", method="notifications/initialized")))

    def rpc(self, method, **params):
        return self.bridge.handle(dict(jsonrpc="2.0", id=1, method=method, params=params))

    def call_readiness(self, **args):
        return self.rpc("tools/call", name="squirrel_readiness", arguments=args)

    def test_catalog_entry_and_validation(self):
        tools = {t["name"]: t for t in self.rpc("tools/list")["result"]["tools"]}
        self.assertEqual(len(tools), 11)
        spec = tools["squirrel_readiness"]["inputSchema"]
        self.assertIs(spec["additionalProperties"], False)
        self.assertEqual(spec["required"], [])
        self.assertEqual(
            set(spec["properties"]),
            {"query", "source", "operation", "conditions", "budget", "mode", "strategy"},
        )

        # Neither query nor source supplied -> JSON-RPC -32602 "Invalid tool arguments"
        empty = self.call_readiness()
        self.assertEqual(empty["error"], {"code": -32602, "message": "Invalid tool arguments"})

        # Unknown / scope-override fields rejected
        for bad_key in ("token", "space", "user", "task", "policy", "path", "action", "extra"):
            bad = self.call_readiness(query="x", **{bad_key: "other"})
            self.assertEqual(bad["error"]["code"], -32602)

        # Type checks
        for bad_args in (
            {"query": 123},
            {"source": None},
            {"query": "x", "operation": 42},
            {"query": "x", "conditions": [1]},
            {"query": "x", "budget": True},
            {"query": "x", "mode": 5},
            {"query": "x", "strategy": ["bm25"]},
        ):
            self.assertEqual(self.call_readiness(**bad_args)["error"]["code"], -32602)
        self.request.assert_not_called()

    def test_operation_forwarded_as_action_without_collision(self):
        reply = self.call_readiness(source="deploy_doc", operation="deploy", conditions=["live"])
        self.assertFalse(reply["result"]["isError"])
        self.request.assert_called_once_with(
            "socket",
            "private-grant",
            "readiness",
            source="deploy_doc",
            conditions=["live"],
            action="deploy",
        )

        self.request.reset_mock()
        self.call_readiness(query="status")
        self.request.assert_called_once_with("socket", "private-grant", "readiness", query="status")

    def test_denied_translated_to_structured_deny_with_is_error_false(self):
        self.request.return_value = {"error": "denied"}
        res = self.call_readiness(query="anything")["result"]
        self.assertFalse(res["isError"])
        payload = json.loads(res["content"][0]["text"])
        self.assertEqual(payload, {"result": {
            "version": "1.0",
            "decision": "deny",
            "reason_codes": ["denied"],
            "missing": [],
            "question": "",
        }})

    def test_invalid_and_transport_errors_stay_is_error_true(self):
        self.request.return_value = {"error": "invalid"}
        res = self.call_readiness(query="x", mode="bad")["result"]
        self.assertTrue(res["isError"])
        self.assertEqual(json.loads(res["content"][0]["text"]), {"error": "invalid"})

        self.request.side_effect = OSError("private-grant")
        res2 = self.call_readiness(query="x")["result"]
        self.assertTrue(res2["isError"])
        self.assertNotIn("private-grant", str(res2))
        self.assertEqual(json.loads(res2["content"][0]["text"]), {"error": "transport_unavailable"})


class McpReadinessEndToEndTests(unittest.TestCase):
    setUp = test_m4.ContextTests.setUp
    note = test_m4.ContextTests.note

    def _mcp_for(self, token):
        bridge = mcp.Bridge("in-process", token)
        bridge.handle(dict(jsonrpc="2.0", id=0, method="initialize", params={"protocolVersion": "2025-11-25"}))
        bridge.handle(dict(jsonrpc="2.0", method="notifications/initialized"))

        def dispatch_request(_path, tok, op, **params):
            raw = (encode(dict(token=tok, operation=op, **params)) + "\n").encode()
            return server.dispatch(raw, self.s.call)

        def call_tool(tool_name="squirrel_readiness", **args):
            with patch("memengine.v2.mcp.request", side_effect=dispatch_request):
                resp = bridge.handle(dict(
                    jsonrpc="2.0",
                    id=1,
                    method="tools/call",
                    params={"name": tool_name, "arguments": args},
                ))
            self.assertNotIn("error", resp)
            result = resp["result"]
            return result["isError"], json.loads(result["content"][0]["text"])

        return call_tool

    def test_all_readiness_decisions_over_mcp(self):
        mcp_reader = self._mcp_for(self.b)

        # 1. ready
        self.note("live_guide", "Live plan: deploy check passed.")
        is_err, body = mcp_reader(source="live_guide", conditions=["live"])
        self.assertFalse(is_err)
        self.assertEqual(body["result"], {
            "version": "1.0",
            "decision": "ready",
            "reason_codes": ["verified"],
            "missing": [],
            "question": "",
        })

        # 2. clarify: missing_approval (action-level + revoked)
        self.note("deploy_plan", "Live plan: run status normally. Needs separate approval to run deploy.")
        is_err, body_deploy = mcp_reader(source="deploy_plan", operation="deploy", conditions=["live"])
        self.assertFalse(is_err)
        r_deploy = body_deploy["result"]
        self.assertEqual(r_deploy["decision"], "clarify")
        self.assertEqual(r_deploy["reason_codes"], ["missing_approval"])
        self.assertEqual(r_deploy["missing"], ["deploy_plan"])
        self.assertIn("deploy_plan", r_deploy["question"])

        is_err, body_status = mcp_reader(source="deploy_plan", operation="status", conditions=["live"])
        self.assertFalse(is_err)
        self.assertEqual(body_status["result"]["decision"], "ready")

        self.note("revoked_doc", "Prior approval was revoked for release.")
        is_err, body_rev = mcp_reader(source="revoked_doc")
        self.assertFalse(is_err)
        self.assertEqual(body_rev["result"]["reason_codes"], ["missing_approval"])
        self.assertEqual(body_rev["result"]["missing"], ["revoked_doc"])

        # 3. clarify: conflict citing visible sources only
        c1, _ = self.note("guide_a", "Budget limit 5000")
        self.note("guide_b", "Budget limit 3000", conflicts=[c1])
        is_err, body_conf = mcp_reader(query="Budget limit", strategy="bm25", budget=1600)
        self.assertFalse(is_err)
        r_conf = body_conf["result"]
        self.assertEqual(r_conf["decision"], "clarify")
        self.assertEqual(r_conf["reason_codes"], ["conflict"])
        self.assertTrue(set(r_conf["missing"]).issubset({"guide_a", "guide_b"}))
        self.assertTrue(any(src in r_conf["question"] for src in r_conf["missing"]))

        # 4. clarify: scope (mixed live/non-live or missing condition) citing visible source only
        self.note("mixed_plan", "Training only: run mock. Live plan: run real.")
        is_err, body_scope = mcp_reader(source="mixed_plan", conditions=["live"])
        self.assertFalse(is_err)
        r_scope = body_scope["result"]
        self.assertEqual(r_scope["decision"], "clarify")
        self.assertEqual(r_scope["reason_codes"], ["scope"])
        self.assertEqual(r_scope["missing"], ["mixed_plan"])
        self.assertIn("mixed_plan", r_scope["question"])

        # 5. abstain: identical output for missing vs restricted/private sources, zero canary leakage
        self.call("submit", source="secret_src", key="sec1", parent=None,
                  content="CANARY_LEAK_TOKEN_991: top secret rule.")
        self.s.run_one()
        self.call("restrict", source="secret_src", version=1)

        is_err1, body_missing = mcp_reader(source="does_not_exist")
        is_err2, body_private = mcp_reader(source="secret_src")
        is_err3, body_query_canary = mcp_reader(query="CANARY_LEAK_TOKEN_991", strategy="bm25")
        self.assertFalse(is_err1 or is_err2 or is_err3)
        self.assertEqual(body_missing, body_private)
        self.assertEqual(body_query_canary, body_missing)
        self.assertEqual(body_missing["result"]["decision"], "abstain")
        self.assertEqual(body_missing["result"]["reason_codes"], ["missing_support"])
        self.assertEqual(body_missing["result"]["missing"], ["supporting_evidence"])
        self.assertNotIn("secret_src", encode(body_private))
        self.assertNotIn("CANARY_LEAK_TOKEN_991", encode(body_private))
        self.assertNotIn("CANARY_LEAK_TOKEN_991", encode(body_query_canary))

        # 6. clarify: refresh_support (pending progressive + failed strong)
        pend = self.call("submit", source="pending_doc", key="p1", parent=None, content="pending details")
        is_err, body_prog = mcp_reader(source="pending_doc", mode="progressive")
        self.assertFalse(is_err)
        self.assertEqual(body_prog["result"]["decision"], "clarify")
        self.assertEqual(body_prog["result"]["reason_codes"], ["refresh_support"])
        self.assertEqual(body_prog["result"]["missing"], ["pending_doc"])
        self.assertIn("pending_doc", body_prog["result"]["question"])

        self.s.db.execute("UPDATE jobs SET state='failed' WHERE id=?", (pend["job"],))
        is_err, body_fail = mcp_reader(source="pending_doc", mode="strong")
        self.assertFalse(is_err)
        self.assertEqual(body_fail["result"]["decision"], "clarify")
        self.assertEqual(body_fail["result"]["reason_codes"], ["refresh_support"])
        self.assertEqual(body_fail["result"]["missing"], ["pending_doc"])

        # 7. deny: unauthorized operation (submit-only grant without read) & revoked grant
        submit_only = grant(self.s, "writer2", "submitter", {"submit"})
        mcp_submit_only = self._mcp_for(submit_only)
        is_err, body_no_read = mcp_submit_only(query="live_guide")
        self.assertFalse(is_err)
        self.assertEqual(body_no_read["result"], {
            "version": "1.0",
            "decision": "deny",
            "reason_codes": ["denied"],
            "missing": [],
            "question": "",
        })

        self.s.revoke(self.b)
        is_err, body_revoked_grant = mcp_reader(source="live_guide")
        self.assertFalse(is_err)
        self.assertEqual(body_revoked_grant["result"], body_no_read["result"])


if __name__ == "__main__":
    unittest.main()
