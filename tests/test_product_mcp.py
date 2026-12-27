"""End-to-end tests for the existing MCP stdio bridge launched by the CLI.

Every test starts real child processes: ``memengine.cli mcp-bridge`` launches
``memengine.v2.server`` over a private Unix socket and passes a short-lived
grant to ``memengine.v2.mcp`` through descriptor 3.  JSON-RPC 2.0 travels over
stdin/stdout; no network port is opened.
"""
from __future__ import annotations

import json
import os
import select
import subprocess
import sys
import time
import unittest
from pathlib import Path

from tests.product_helpers import ROOT, ProductCliCase, clean_env

CANARY = "CANARY_RESTRICTED_VENDOR_7319"
TOOL_NAMES = {
    "squirrel_search", "squirrel_expand", "squirrel_retrieve", "squirrel_parts",
    "squirrel_inspect", "squirrel_shared", "squirrel_dependencies", "squirrel_job",
    "squirrel_submit", "squirrel_contribute", "squirrel_readiness",
}
FORBIDDEN_TOOLS = {"squirrel_delete", "squirrel_restrict", "squirrel_delegate",
                   "squirrel_rights", "squirrel_owner"}


class BridgeProcess:
    """Line-oriented JSON-RPC client for one real ``mcp-bridge`` process."""

    def __init__(self, workspace, user="owner", permissions="read", env=None):
        self.command = [sys.executable, "-m", "memengine.cli", "--workspace", str(workspace),
                        "mcp-bridge", "--as", user, "--permissions", permissions]
        self.proc = subprocess.Popen(self.command, cwd=str(ROOT), stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     env=env if env is not None else clean_env())
        self.buffer = b""
        self.next_id = 0
        self.closed = False
        self.returncode = None
        self.stderr = None

    def send_json(self, message):
        self.proc.stdin.write((json.dumps(message) + "\n").encode("utf-8"))
        self.proc.stdin.flush()

    def send_raw(self, data):
        self.proc.stdin.write(data)
        self.proc.stdin.flush()

    def read_line(self, timeout=20):
        deadline = time.monotonic() + timeout
        while b"\n" not in self.buffer:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(f"timed out waiting for MCP reply on {self.command}")
            readable, _, _ = select.select([self.proc.stdout], [], [], remaining)
            if not readable:
                raise TimeoutError(f"timed out waiting for MCP reply on {self.command}")
            chunk = os.read(self.proc.stdout.fileno(), 65536)
            if not chunk:
                raise EOFError(f"MCP bridge closed stdout unexpectedly; args={self.command}")
            self.buffer += chunk
        line, self.buffer = self.buffer.split(b"\n", 1)
        try:
            return json.loads(line.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise AssertionError(f"non-JSON line on MCP stdout: {line!r} ({exc})") from None

    def request(self, method, params=None):
        self.next_id += 1
        ident = self.next_id
        message = {"jsonrpc": "2.0", "id": ident, "method": method}
        if params is not None:
            message["params"] = params
        self.send_json(message)
        reply = self.read_line()
        if reply.get("id") != ident:
            raise AssertionError(f"reply id mismatch: expected {ident}, got {reply!r}")
        return reply

    def notify(self, method, params=None):
        message = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            message["params"] = params
        self.send_json(message)

    def initialize(self, version="2025-11-25"):
        reply = self.request("initialize", {
            "protocolVersion": version, "capabilities": {},
            "clientInfo": {"name": "product-test", "version": "1"},
        })
        self.notify("notifications/initialized")
        return reply

    def call(self, name, **arguments):
        reply = self.request("tools/call", {"name": name, "arguments": arguments})
        if "error" in reply:
            raise AssertionError(f"JSON-RPC error calling {name}: {reply!r}")
        result = reply["result"]
        if set(result) != {"content", "isError"}:
            raise AssertionError(f"unexpected tool result envelope: {result!r}")
        if len(result["content"]) != 1 or result["content"][0].get("type") != "text":
            raise AssertionError(f"unexpected tool content: {result!r}")
        payload = json.loads(result["content"][0]["text"])
        return result["isError"], payload

    def close(self, timeout=20):
        if self.closed:
            return self.returncode, self.stderr
        self.closed = True
        try:
            self.proc.stdin.close()
        except OSError:
            pass
        try:
            self.returncode = self.proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
            self.returncode = self.proc.returncode
            self.stderr = self.proc.stderr.read().decode("utf-8", "replace") + "\n[killed after timeout]"
        else:
            self.stderr = self.proc.stderr.read().decode("utf-8", "replace")
        try:
            self.proc.stdout.close()
        except OSError:
            pass
        try:
            self.proc.stderr.close()
        except OSError:
            pass
        return self.returncode, self.stderr

    def kill(self):
        if self.closed:
            return
        # Prefer a graceful close so the launcher can remove its socket
        # directory; only force-kill if it does not exit promptly.
        try:
            self.proc.stdin.close()
        except OSError:
            pass
        try:
            self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
        self.closed = True
        self.returncode = self.proc.returncode
        for stream in (self.proc.stdout, self.proc.stderr):
            try:
                stream.close()
            except OSError:
                pass


class McpCase(ProductCliCase):
    def bridge(self, **kwargs):
        bridge = BridgeProcess(self.workspace, **kwargs)
        self.addCleanup(bridge.kill)
        return bridge

    def handshaken(self, **kwargs):
        bridge = self.bridge(**kwargs)
        reply = bridge.initialize()
        self.assertIn("result", reply, reply)
        return bridge

    def wait_job(self, bridge, job, timeout=20):
        deadline = time.monotonic() + timeout
        while True:
            is_error, payload = bridge.call("squirrel_job", job=job)
            self.assertFalse(is_error, payload)
            state = payload["result"]
            if state["state"] in ("complete", "failed", "superseded"):
                return state
            if time.monotonic() >= deadline:
                self.fail(f"job {job} did not settle: {state}")
            time.sleep(0.02)


class McpBridgeTests(McpCase):
    def setUp(self):
        super().setUp()
        self.init()
        self.js("remember", "--source", "owner_policy",
                "Owner policy: exports preserve original invoice identifiers.")
        self.js("grant", "agent", "--permissions", "read,submit,contribute")
        self.js("grant", "reader", "--permissions", "read")

    def test_protocol_tool_surface_workflow_and_restart(self):
        socket_root = Path("/private/tmp")
        before_dirs = {entry.name for entry in socket_root.glob("sqm-*")} if socket_root.is_dir() else set()
        bridge = self.bridge(user="agent", permissions="read,submit,contribute")
        # Before initialize every request is rejected.
        early = bridge.request("tools/list")
        self.assertEqual(early["error"]["code"], -32002)
        # Missing protocolVersion is an invalid initialize; state stays new.
        bad_init = bridge.request("initialize", {"capabilities": {}})
        self.assertEqual(bad_init["error"]["code"], -32602)
        # Unknown protocol version negotiates to the newest supported version.
        init = bridge.request("initialize", {
            "protocolVersion": "1999-01-01", "capabilities": {},
            "clientInfo": {"name": "product-test", "version": "1"},
        })
        self.assertEqual(init["result"]["protocolVersion"], "2025-11-25")
        self.assertEqual(init["result"]["serverInfo"], {"name": "squirrel", "version": "0.1"})
        self.assertEqual(init["result"]["capabilities"], {"tools": {}})
        # Still not ready until the initialized notification arrives.
        self.assertEqual(bridge.request("tools/list")["error"]["code"], -32002)
        bridge.notify("notifications/initialized")
        self.assertEqual(bridge.request("ping"), {"jsonrpc": "2.0", "id": bridge.next_id, "result": {}})
        second_init = bridge.request("initialize", {"protocolVersion": "2025-11-25"})
        self.assertEqual(second_init["error"]["code"], -32601)

        listed = bridge.request("tools/list")["result"]["tools"]
        names = {tool["name"] for tool in listed}
        self.assertEqual(names, TOOL_NAMES)
        self.assertEqual(len(listed), 11)
        self.assertFalse(names & FORBIDDEN_TOOLS)
        by_name = {tool["name"]: tool for tool in listed}
        submit_schema = by_name["squirrel_submit"]["inputSchema"]
        self.assertEqual(submit_schema["required"], ["source", "key", "parent", "content"])
        self.assertEqual(submit_schema["properties"]["parent"], {"type": ["string", "null"]})
        self.assertIn("squirrel_contribute", by_name)
        self.assertEqual(by_name["squirrel_contribute"]["inputSchema"]["required"],
                         ["source", "key", "revision", "assertion", "conditions"])
        self.assertIn("strategy", by_name["squirrel_search"]["inputSchema"]["properties"])

        # Malformed JSON and invalid envelopes do not kill the stdio loop.
        bridge.send_raw(b"{not-json\n")
        parse_error = bridge.read_line()
        self.assertEqual(parse_error["error"]["code"], -32700)
        self.assertIsNone(parse_error["id"])
        bridge.send_raw(b'{"jsonrpc":"2.0","id":99,"method":"ping","params":{"x":NaN}}\n')
        self.assertEqual(bridge.read_line()["error"]["code"], -32700)
        bridge.send_json({"jsonrpc": "1.0", "id": 98, "method": "ping"})
        self.assertEqual(bridge.read_line()["error"]["code"], -32600)
        self.assertEqual(bridge.request("no/such/method")["error"]["code"], -32601)
        # Invalid tool calls are rejected before reaching the service.
        for name, arguments in (
            ("squirrel_unknown", {}),
            ("squirrel_submit", {"source": "x", "key": "k", "content": "missing parent"}),
            ("squirrel_submit", {"source": "x", "key": "k", "parent": 5, "content": "bad parent"}),
            ("squirrel_search", {"query": "x", "budget": "many"}),
            ("squirrel_search", {"query": "x", "budget": 1000, "extra": 1}),
            ("squirrel_readiness", {}),
        ):
            reply = bridge.request("tools/call", {"name": name, "arguments": arguments})
            self.assertEqual(reply["error"]["code"], -32602, (name, arguments))
        self.assertEqual(bridge.request("ping")["result"], {})

        # Submit idempotently, then process the source.
        content = "Agent observed that invoice currency uses integer cents."
        is_error, submitted = bridge.call("squirrel_submit", source="agent_notes", key="k1",
                                          parent=None, content=content)
        self.assertFalse(is_error, submitted)
        result = submitted["result"]
        self.assertEqual(result["version"], 1)
        self.assertRegex(result["revision"], r"^[a-z]{32}$")
        retry_error, retried = bridge.call("squirrel_submit", source="agent_notes", key="k1",
                                           parent=None, content=content)
        self.assertFalse(retry_error)
        self.assertEqual(retried, submitted)
        conflict_error, conflict = bridge.call("squirrel_submit", source="agent_notes", key="k1",
                                               parent=None, content="Different content.")
        self.assertTrue(conflict_error)
        self.assertEqual(conflict, {"error": "conflict"})
        completed = self.wait_job(bridge, result["job"])
        self.assertEqual(completed["state"], "complete")
        self.assertEqual(completed["error"], None)
        self.assertEqual(completed["revision"], result["revision"])
        first_revision = result["revision"]

        updated_error, updated = bridge.call(
            "squirrel_submit", source="agent_notes", key="k1-update", parent=first_revision,
            content="Agent observed that invoice currency uses integer cents with no rounding drift.",
        )
        self.assertFalse(updated_error, updated)
        second_revision = updated["result"]["revision"]
        self.assertNotEqual(second_revision, first_revision)
        self.assertEqual(updated["result"]["version"], 2)
        self.assertEqual(self.wait_job(bridge, updated["result"]["job"])["state"], "complete")
        stale_error, stale = bridge.call(
            "squirrel_submit", source="agent_notes", key="k1-stale", parent=first_revision,
            content="Stale parent must conflict.",
        )
        self.assertTrue(stale_error)
        self.assertEqual(stale, {"error": "conflict"})

        # Attributed contribution with applicability conditions.
        bad_revision_error, bad_revision = bridge.call(
            "squirrel_contribute", source="agent_notes", key="k2-old", revision=first_revision,
            assertion="Old revision cannot receive claims.", conditions=[],
        )
        self.assertTrue(bad_revision_error)
        self.assertEqual(bad_revision, {"error": "conflict"})
        claim_text = "Invoice currency uses integer cents in production."
        contribute_error, contributed = bridge.call(
            "squirrel_contribute", source="agent_notes", key="k2", revision=second_revision,
            assertion=claim_text, conditions=["production"],
        )
        self.assertFalse(contribute_error, contributed)
        self.assertEqual(contributed["result"]["status"], "attributed")
        self.assertEqual(contributed["result"]["revision"], second_revision)
        self.assertRegex(contributed["result"]["receipt"], r"^[a-z]{32}$")

        # Retrieve reports attribution and conditions.
        retrieve_error, retrieved = bridge.call(
            "squirrel_retrieve", source="agent_notes", query="integer cents", budget=2000, mode="strong",
        )
        self.assertFalse(retrieve_error, retrieved)
        source_state = retrieved["result"]
        self.assertEqual(source_state["source"], "agent_notes")
        self.assertEqual(source_state["revision"], second_revision)
        self.assertEqual(source_state["version"], 2)
        self.assertEqual(source_state["processing"], "complete")
        self.assertEqual(source_state["freshness"], "current")
        self.assertIs(source_state["truncated"], False)
        claims = source_state["claims"]
        self.assertTrue(any(
            claim["assertion"] == claim_text and claim["user"] == "agent"
            and claim["agent"] == "mcp-bridge" and claim["conditions"] == ["production"]
            and claim["freshness"] == "current" and claim["status"] == "attributed"
            and claim["revision"] == second_revision
            for claim in claims
        ), claims)
        missing_error, missing = bridge.call(
            "squirrel_retrieve", source="no_such_source", query="", budget=1000, mode="progressive",
        )
        self.assertTrue(missing_error)
        self.assertEqual(missing, {"error": "unavailable"})

        # Search without conditions asks for clarification and returns a claim
        # reference; expand reads the evidence once and cannot be replayed.
        clarify_error, clarified = bridge.call(
            "squirrel_search", query="invoice currency", mode="progressive", budget=2000,
        )
        self.assertFalse(clarify_error, clarified)
        search = clarified["result"]
        self.assertEqual(search["status"], "clarify")
        self.assertIn("check_conditions", search["warnings"])
        claim_cards = [item for item in search["items"] if "ref" in item]
        self.assertTrue(claim_cards, search["items"])
        card = next(item for item in claim_cards if item.get("id") == contributed["result"]["receipt"])
        self.assertEqual(card["source"], "agent_notes")
        self.assertEqual(card["conditions"], ["production"])
        self.assertEqual(card["user"], "agent")
        self.assertEqual(card["agent"], "mcp-bridge")
        self.assertEqual(card["freshness"], "current")
        self.assertEqual(card["status"], "attributed")

        expand_error, expanded = bridge.call(
            "squirrel_expand", session=search["session"], ref=card["ref"],
        )
        self.assertFalse(expand_error, expanded)
        evidence = expanded["result"]
        self.assertEqual(evidence["status"], "evidence")
        self.assertEqual(evidence["source"], "agent_notes")
        self.assertEqual(evidence["ref"], card["ref"])
        self.assertEqual(
            evidence["evidence"]["content"],
            "Agent observed that invoice currency uses integer cents with no rounding drift.",
        )
        replay_error, replay = bridge.call("squirrel_expand", session=search["session"], ref=card["ref"])
        self.assertTrue(replay_error)
        self.assertEqual(replay, {"error": "unavailable"})

        satisfied_error, satisfied = bridge.call(
            "squirrel_search", query="invoice currency", mode="strong", budget=2000,
            conditions=["production"],
        )
        self.assertFalse(satisfied_error, satisfied)
        self.assertEqual(satisfied["result"]["status"], "context")
        self.assertEqual(satisfied["result"]["warnings"], [])
        satisfied_sources = {item["source"] for item in satisfied["result"]["items"]}
        self.assertIn("agent_notes", satisfied_sources)
        self.assertIn("owner_policy", satisfied_sources)

        # Structural tools.
        parts_error, parts = bridge.call("squirrel_parts", source="agent_notes", revision=second_revision)
        self.assertFalse(parts_error, parts)
        parts_result = parts["result"]
        self.assertEqual(parts_result["kind"], "text")
        self.assertEqual(parts_result["strategy"], "whole")
        self.assertEqual(parts_result["revision"], second_revision)
        self.assertEqual(parts_result["freshness"], "current")
        self.assertEqual(parts_result["latest"], second_revision)
        self.assertIsNone(parts_result["next_offset"])
        self.assertEqual(parts_result["diagnostics"], [])
        self.assertEqual(len(parts_result["parts"]), 1)
        part = parts_result["parts"][0]
        self.assertEqual(part["start"], 0)
        self.assertEqual(part["end"], len("Agent observed that invoice currency uses integer cents with no rounding drift."))

        inspect_error, inspected = bridge.call("squirrel_inspect", source="agent_notes", revision=first_revision)
        self.assertFalse(inspect_error, inspected)
        self.assertEqual(inspected["result"]["revision"], first_revision)
        self.assertEqual(inspected["result"]["freshness"], "stale")
        self.assertEqual(inspected["result"]["latest"], second_revision)
        self.assertEqual(inspected["result"]["content"], content)
        latest_error, latest = bridge.call("squirrel_inspect", source="agent_notes", revision=second_revision)
        self.assertFalse(latest_error, latest)
        self.assertEqual(latest["result"]["freshness"], "current")
        self.assertIn("no rounding drift", latest["result"]["content"])
        for arguments in ({"source": "agent_notes", "revision": "missingrev"},
                          {"source": "missing-source", "revision": second_revision}):
            err, payload = bridge.call("squirrel_inspect", **arguments)
            self.assertTrue(err)
            self.assertEqual(payload, {"error": "unavailable"})

        shared_error, shared = bridge.call("squirrel_shared")
        self.assertFalse(shared_error)
        self.assertEqual(shared["result"], [])
        dep_error, deps = bridge.call("squirrel_dependencies", source="agent_notes")
        self.assertFalse(dep_error)
        self.assertEqual(deps["result"], [])

        readiness_error, readiness = bridge.call(
            "squirrel_readiness", query="invoice currency", conditions=["production"],
        )
        self.assertFalse(readiness_error, readiness)
        self.assertEqual(readiness["result"]["decision"], "ready")
        abstain_error, abstain = bridge.call("squirrel_readiness", source="missing_source")
        self.assertFalse(abstain_error, abstain)
        self.assertEqual(abstain["result"]["decision"], "abstain")
        self.assertEqual(abstain["result"]["missing"], ["supporting_evidence"])

        # While the bridge is running it holds the workspace lock.  A CLI
        # command and a second bridge fail cleanly with a workspace error.
        busy = self.error_of("status", expect=3)
        self.assertEqual(busy["code"], "workspace_busy")
        second = subprocess.run(
            [sys.executable, "-m", "memengine.cli", "--workspace", str(self.workspace),
             "mcp-bridge", "--as", "agent", "--permissions", "read"],
            cwd=str(ROOT), stdin=subprocess.DEVNULL, capture_output=True, text=True,
            timeout=30, env=clean_env(),
        )
        self.assertEqual(second.returncode, 3)
        self.assertEqual(second.stdout, "")
        self.assertIn("workspace", second.stderr)
        self.assertNotIn("Traceback", second.stderr)

        # Closing stdin shuts the bridge and its server down cleanly.
        rc, stderr = bridge.close()
        self.assertEqual(rc, 0, stderr)
        self.assertEqual(stderr, "")
        status = self.js("status")
        self.assertEqual(status["visible"]["sources"], 2)
        self.assertEqual(status["visible"]["pending_jobs"], 0)
        self.assertIs(status["ok"], True)

        # A restarted bridge sees everything persisted in the same workspace.
        restarted = self.handshaken(user="agent", permissions="read,contribute")
        retrieve_error, retrieved_again = restarted.call(
            "squirrel_retrieve", source="agent_notes", query="", budget=2000, mode="strong",
        )
        self.assertFalse(retrieve_error, retrieved_again)
        self.assertEqual(retrieved_again["result"]["version"], 2)
        self.assertEqual(retrieved_again["result"]["revision"], second_revision)
        self.assertEqual(len(retrieved_again["result"]["claims"]), 1)
        second_error = restarted.call("squirrel_submit", source="read_only_now", key="k3",
                                      parent=None, content="Contribute without submit must fail.")
        self.assertTrue(second_error[0])
        self.assertEqual(second_error[1], {"error": "denied"})
        rc, stderr = restarted.close()
        self.assertEqual(rc, 0, stderr)
        self.assertEqual(stderr, "")
        # The denied submit left no source behind.
        self.assertEqual(self.js("status")["visible"]["sources"], 2)
        # Both clean shutdowns removed the launcher's temporary socket directory.
        if socket_root.is_dir():
            self.assertEqual({entry.name for entry in socket_root.glob("sqm-*")}, before_dirs)

    def test_read_only_bridge_hides_restricted_sources(self):
        self.js("remember", "--source", "secret_terms",
                f"Restricted vendor terms. {CANARY}. Do not share.")
        restricted = self.js("restrict", "--source", "secret_terms")
        self.assertEqual(restricted["version"], 2)
        bridge = self.handshaken(user="reader", permissions="read")

        # Allowed read works.
        err, ok_search = bridge.call("squirrel_search", query="invoice identifiers immutable",
                                     mode="strong", budget=2000)
        self.assertFalse(err, ok_search)
        self.assertEqual(ok_search["result"]["status"], "context")
        self.assertIn("owner_policy", {item["source"] for item in ok_search["result"]["items"]})

        # Restricted content and metadata are invisible; missing and hidden
        # sources produce identical responses.
        err, hidden_search = bridge.call("squirrel_search", query="restricted vendor terms",
                                         mode="strong", budget=2000)
        self.assertFalse(err, hidden_search)
        self.assertEqual(hidden_search["result"]["status"], "abstain")
        self.assertEqual(hidden_search["result"]["items"], [])
        encoded = json.dumps(hidden_search)
        self.assertNotIn(CANARY, encoded)
        self.assertNotIn("secret_terms", encoded)

        err_hidden, hidden_retrieve = bridge.call("squirrel_retrieve", source="secret_terms",
                                                  query="", budget=1000, mode="progressive")
        err_missing, missing_retrieve = bridge.call("squirrel_retrieve", source="missing_source",
                                                    query="", budget=1000, mode="progressive")
        self.assertTrue(err_hidden and err_missing)
        self.assertEqual(hidden_retrieve, {"error": "unavailable"})
        self.assertEqual(hidden_retrieve, missing_retrieve)
        self.assertNotIn(CANARY, json.dumps(hidden_retrieve))
        self.assertNotIn("secret_terms", json.dumps(hidden_retrieve))

        err_hidden, hidden_inspect = bridge.call("squirrel_inspect", source="secret_terms",
                                                 revision="anyrevision")
        err_missing, missing_inspect = bridge.call("squirrel_inspect", source="missing_source",
                                                   revision="anyrevision")
        self.assertTrue(err_hidden and err_missing)
        self.assertEqual(hidden_inspect, {"error": "unavailable"})
        self.assertEqual(hidden_inspect, missing_inspect)

        err_hidden, hidden_ready = bridge.call("squirrel_readiness", source="secret_terms")
        err_missing, missing_ready = bridge.call("squirrel_readiness", source="missing_source")
        self.assertFalse(err_hidden or err_missing)
        self.assertEqual(hidden_ready, missing_ready)
        self.assertEqual(hidden_ready["result"]["decision"], "abstain")
        self.assertNotIn(CANARY, json.dumps(hidden_ready))
        self.assertNotIn("secret_terms", json.dumps(hidden_ready))

        err, shared = bridge.call("squirrel_shared")
        self.assertFalse(err)
        self.assertEqual(shared["result"], [])

        # The fixed catalog still lists write tools, but the service enforces
        # the read-only grant.
        listed = {tool["name"] for tool in bridge.request("tools/list")["result"]["tools"]}
        self.assertEqual(listed, TOOL_NAMES)
        err, denied_submit = bridge.call("squirrel_submit", source="reader_note", key="r1",
                                         parent=None, content="Reader must not submit.")
        self.assertTrue(err)
        self.assertEqual(denied_submit, {"error": "denied"})
        err, denied_contribute = bridge.call(
            "squirrel_contribute", source="owner_policy", key="r2", revision="anyrevision",
            assertion="Reader must not contribute.", conditions=[],
        )
        self.assertTrue(err)
        self.assertEqual(denied_contribute, {"error": "denied"})

        rc, stderr = bridge.close()
        self.assertEqual(rc, 0, stderr)
        self.assertEqual(stderr, "")
        self.assertEqual(self.js("status")["visible"]["sources"], 2)
        self.assertEqual(self.js("status", "--as", "reader")["visible"]["sources"], 1)

    def test_launch_failures_are_clean_and_release_the_workspace(self):
        def launch(*args, stdin=subprocess.DEVNULL, timeout=30):
            return subprocess.run(
                [sys.executable, "-m", "memengine.cli", *args],
                cwd=str(ROOT), stdin=stdin, capture_output=True, text=True,
                timeout=timeout, env=clean_env(),
            )

        missing = launch("--workspace", str(self.base / "absent"), "mcp-bridge")
        self.assertEqual(missing.returncode, 3)
        self.assertEqual(missing.stdout, "")
        self.assertIn("not initialized", missing.stderr)
        self.assertNotIn("Traceback", missing.stderr)

        unknown = launch("--workspace", str(self.workspace), "mcp-bridge", "--as", "ghost")
        self.assertEqual(unknown.returncode, 4)
        self.assertEqual(unknown.stdout, "")
        self.assertIn("ghost", unknown.stderr)
        self.assertNotIn("Traceback", unknown.stderr)

        # Missing read permission is a usage error before any server starts.
        no_read = launch("--workspace", str(self.workspace), "mcp-bridge", "--as", "reader",
                         "--permissions", "submit")
        self.assertEqual(no_read.returncode, 2)
        self.assertEqual(no_read.stdout, "")
        self.assertIn("must include read", no_read.stderr)

        # Asking for more than the identity holds is denied by the service.
        escalation = launch("--workspace", str(self.workspace), "mcp-bridge", "--as", "reader",
                            "--permissions", "read,submit")
        self.assertEqual(escalation.returncode, 4)
        self.assertEqual(escalation.stdout, "")
        self.assertIn("cannot delegate", escalation.stderr)
        self.assertIn("denied", escalation.stderr)
        self.assertNotIn("Traceback", escalation.stderr)

        # None of the failed launches leaves a server holding the lock or data.
        status = self.js("status")
        self.assertEqual(status["visible"]["sources"], 1)
        self.assertEqual(self.js("search", "reader must not submit")["items"], [])

        # A successful bridge can still be started afterwards and exits on EOF.
        bridge = self.handshaken(user="reader", permissions="read")
        self.assertFalse(bridge.call("squirrel_search", query="invoice identifiers",
                                     mode="strong", budget=2000)[0])
        rc, stderr = bridge.close()
        self.assertEqual(rc, 0, stderr)
        self.assertEqual(stderr, "")
        self.js("status")


if __name__ == "__main__":
    unittest.main()
