import io
import json
import unittest
from unittest.mock import patch

from memengine.v2.mcp import Bridge, LIMIT, serve
from tools.m5_probe import simulate


class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.bridge = Bridge("socket", "private-grant")
        mock = patch("memengine.v2.mcp.request", return_value={"result": "ok"})
        self.request = mock.start()
        self.addCleanup(mock.stop)

    def rpc(self, method, **params):
        return self.bridge.handle(dict(jsonrpc="2.0", id=0, method=method, params=params))

    def start(self):
        self.rpc("initialize", protocolVersion="2025-06-18")
        self.assertIsNone(self.bridge.handle(dict(jsonrpc="2.0", method="notifications/initialized")))

    def call(self, op, **args):
        return self.rpc("tools/call", name="squirrel_"+op, arguments=args)

    def test_handshake_required(self):
        self.assertIn("error", self.call("shared"))
        reply = self.rpc("initialize", protocolVersion="unknown")
        self.assertEqual(reply["result"]["protocolVersion"], "2025-11-25")
        self.assertIn("error", self.call("shared"))
        self.request.assert_not_called()

    def test_only_scoped_tools(self):
        self.start()
        tools = self.rpc("tools/list")["result"]["tools"]
        self.assertEqual(len(tools), 11)
        self.assertTrue(all(t["inputSchema"]["additionalProperties"] is False for t in tools))
        for op in ("rights", "delete", "restrict", "delegate", "revoke", "snapshot", "disclosure_rule"):
            self.assertIn("error", self.call(op))
        self.request.assert_not_called()

    def test_cannot_override_scope(self):
        self.start()
        for key in ("token", "operation", "space", "user", "task", "policy", "path"):
            self.assertIn("error", self.call("search", query="x", **{key:"other"}))
        self.request.assert_not_called()

    def test_type_errors(self):
        self.start()
        for args in ({}, {"query":"x","budget":True}, {"query":"x","conditions":[1]}, {"query":None}):
            self.assertIn("error", self.call("search", **args))
        self.request.assert_not_called()

    def test_grant_bound(self):
        self.start()
        args = dict(source="report", key="first", parent=None, content="Café")
        reply = self.call("submit", **args)
        self.request.assert_called_once_with("socket", "private-grant", "submit", **args)
        self.assertNotIn("private-grant", str(reply))
        self.assertFalse(reply["result"]["isError"])

    def test_service_denial(self):
        self.start()
        self.request.return_value = {"error":"denied"}
        result = self.call("shared")["result"]
        self.assertTrue(result["isError"])
        self.assertEqual(json.loads(result["content"][0]["text"]), {"error":"denied"})

    def test_disconnected(self):
        self.start()
        self.request.side_effect = OSError("private-grant")
        reply = self.call("shared")
        self.assertNotIn("private-grant", str(reply))
        self.assertIn("transport_unavailable", str(reply))

    def test_notifications_never_write(self):
        self.start()
        self.assertIsNone(self.bridge.handle(dict(jsonrpc="2.0", method="tools/call",
            params=dict(name="squirrel_submit", arguments=dict(source="x",key="x",parent=None,content="x")))))
        self.request.assert_not_called()

    def test_bad_frames_resynchronize(self):
        out = io.StringIO()
        serve(self.bridge, io.BytesIO(b'x'*(LIMIT+12)+b'\n{"id":1,"id":2}\nNaN\n'
              b'{"id":"\\ud800"}\n{"jsonrpc":"2.0","id":1,"method":"ping"}\n'), out)
        rows = list(map(json.loads, out.getvalue().splitlines()))
        self.assertEqual([r["error"]["code"] for r in rows[:-1]], [-32700]*4)
        self.assertEqual(rows[-1]["result"], {})

    def test_reader_matrix(self):
        self.assertEqual(simulate(), {"utf-8":["fail","pass"], "utf-8-sig":["pass","fail"]})
