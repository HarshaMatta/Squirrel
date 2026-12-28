"""Local integration test for one shared server and independent MCP clients."""
from __future__ import annotations

import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

from tests.product_helpers import ROOT, ProductCliCase, clean_env
from tests.test_product_mcp import BridgeProcess


class CliProcess(BridgeProcess):
    """Use the existing JSON-line test client with a chosen CLI command."""

    def __init__(self, *args, stdin=subprocess.PIPE):
        self.command = [sys.executable, "-m", "memengine.cli", *map(str, args)]
        self.proc = subprocess.Popen(
            self.command, cwd=ROOT, stdin=stdin, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, env=clean_env(),
        )
        self.buffer = b""
        self.next_id = 0
        self.closed = False
        self.returncode = None
        self.stderr = None


class SharedServerTests(ProductCliCase):
    @contextmanager
    def server(self, runtime):
        self.assertFalse(runtime.exists())
        server = CliProcess(
            "--workspace", self.workspace, "serve", "--runtime", runtime,
            "--client", "owner:read,submit", "--client", "reader:read",
            stdin=subprocess.DEVNULL,
        )
        try:
            try:
                ready = server.read_line(timeout=10)
            except EOFError:
                _, stderr = server.proc.communicate(timeout=5)
                self.fail(f"serve stopped before readiness: {stderr.decode(errors='replace')}")
            self.assertIs(ready["ready"], True, ready)
            yield
        finally:
            if server.proc.poll() is None:
                server.proc.terminate()
            try:
                stdout, stderr = server.proc.communicate(timeout=10)
            except subprocess.TimeoutExpired:
                server.proc.kill()
                server.proc.communicate()
                self.fail("serve did not shut down on SIGTERM")
        self.assertEqual(server.proc.returncode, 0, stderr)
        self.assertEqual(server.buffer + stdout, b"")
        self.assertFalse(runtime.exists())

    @contextmanager
    def client(self, runtime, user):
        client = CliProcess("connect", "--runtime", runtime, "--user", user)
        try:
            reply = client.initialize()
            self.assertIn("result", reply, reply)
            yield client
        finally:
            returncode, stderr = client.close(timeout=5)
        self.assertEqual(returncode, 0, stderr)

    def test_scoped_handoff_persists_on_shared_server_restart(self):
        self.init()
        self.js("grant", "reader", "--permissions", "read")
        self.js("remember", "--source", "owner_only", "Synthetic owner-only calibration.")
        self.js("restrict", "--source", "owner_only")
        content = "The brass fixture uses a 17 millimeter spacer."

        # A short socket path fits the Unix-domain path limit on macOS.
        with tempfile.TemporaryDirectory(dir="/tmp", prefix="sq22-") as temp:
            runtime = Path(temp) / "run"
            with self.server(runtime):
                with self.client(runtime, "owner") as owner, self.client(runtime, "reader") as reader:
                    error, submitted = owner.call(
                        "squirrel_submit", source="shared_fixture", key="setup", parent=None,
                        content=content,
                    )
                    self.assertFalse(error, submitted)
                    revision = submitted["result"]["revision"]
                    query = {"source": "shared_fixture", "revision": revision}
                    self.assert_shared_content(reader, query, content)
                    self.assertEqual(
                        reader.call("squirrel_submit", source="denied_fixture", key="denied",
                                    parent=None, content="This submission must be denied."),
                        (True, {"error": "denied"}),
                    )
                    self.assertEqual(
                        owner.call("squirrel_retrieve", source="denied_fixture"),
                        (True, {"error": "unavailable"}),
                    )
                    owner_error, owner_only = owner.call("squirrel_retrieve", source="owner_only")
                    self.assertFalse(owner_error, owner_only)
                    self.assertEqual(
                        reader.call("squirrel_retrieve", source="owner_only"),
                        (True, {"error": "unavailable"}),
                    )
            with self.server(runtime):
                with self.client(runtime, "reader") as reader:
                    self.assert_shared_content(reader, query, content)

    def assert_shared_content(self, client, query, content):
        error, response = client.call("squirrel_inspect", **query)
        self.assertFalse(error, response)
        self.assertEqual(response["result"]["revision"], query["revision"])
        self.assertEqual(response["result"]["content"], content)

    def test_invalid_profiles_never_publish_a_socket(self):
        self.init()
        with tempfile.TemporaryDirectory(dir="/tmp") as temp:
            runtime = Path(temp) / "run"
            for profile, code in (("owner:read", 2), ("reader:read", 4),
                                  ("admin:read,delete", 2), ("owner:submit", 2)):
                with self.subTest(profile=profile):
                    self.cli("serve", "--runtime", runtime, "--client", "owner:read",
                             "--client", profile, expect=code, timeout=5)
                    self.assertFalse(runtime.exists())
            runtime.mkdir(mode=0o700)
            marker = runtime / "keep"
            marker.write_text("untouched")
            self.cli("serve", "--runtime", runtime, "--client", "owner:read", expect=3)
            self.assertEqual(marker.read_text(), "untouched")

    def test_endpoint_permissions_and_unconfigured_user(self):
        from memengine.v2.server import request
        self.init()
        self.js("grant", "reader", "--permissions", "read")
        with tempfile.TemporaryDirectory(dir="/tmp") as temp:
            runtime = Path(temp) / "run"
            with self.server(runtime):
                self.assertEqual(runtime.stat().st_mode & 0o777, 0o700)
                sockets = list(runtime.iterdir())
                self.assertEqual(len(sockets), 2)
                for path in sockets:
                    self.assertTrue(path.is_socket())
                    self.assertEqual(path.stat().st_mode & 0o777, 0o600)
                    self.assertEqual(request(path, "local", "delete", source="x"), {"error": "denied"})
                self.cli("connect", "--runtime", runtime, "--user", "unknown", expect=4)

    def test_old_bridge_does_not_follow_restarted_server(self):
        self.init()
        self.js("grant", "reader", "--permissions", "read")
        from contextlib import ExitStack
        with tempfile.TemporaryDirectory(dir="/tmp") as temp, ExitStack() as stack:
            runtime = Path(temp) / "run"
            with self.server(runtime):
                stale = stack.enter_context(self.client(runtime, "reader"))
            with self.server(runtime):
                self.assertEqual(stale.call("squirrel_retrieve", source="x"),
                                 (True, {"error": "transport_unavailable"}))

    def test_repository_rejection_and_corrected_retry_across_clients(self):
        import time

        def wait_complete(writer, job):
            deadline = time.monotonic() + 8
            while time.monotonic() < deadline:
                error, reply = writer.call("squirrel_job", job=job)
                self.assertFalse(error, reply)
                state = reply["result"]["state"]
                if state == "complete":
                    return
                self.assertIn(state, ("running", "pending"))
                time.sleep(.02)
            self.fail("processing stalled")

        self.init()
        self.js("grant", "reader", "--permissions", "read")
        old = "".join(f"anchor {i}\nold {i}\n" for i in range(1100))
        info = dict(source="repo", kind="repository", metadata={"path": "file.txt", "commit": "a"*40})
        with tempfile.TemporaryDirectory(dir="/tmp") as temp:
            runtime = Path(temp) / "run"
            with self.server(runtime), self.client(runtime, "owner") as writer, self.client(runtime, "reader") as reader:
                err, first = writer.call("squirrel_submit", **info, strategy="lines", parent=None,
                                         key="start", content=old)
                self.assertFalse(err, first)
                wait_complete(writer, first["result"]["job"])
                parent = first["result"]["revision"]
                update = dict(info, strategy="changes", key="change", parent=parent)
                rejected = old.replace("old ", "new ")
                self.assertEqual(reader.call("squirrel_submit", **update, content=rejected),
                                 (True, {"error": "denied"}))
                self.assertEqual(writer.call("squirrel_submit", **update, content=rejected),
                                 (True, {"error": "invalid"}))
                err, head = reader.call("squirrel_inspect", source="repo", revision=parent)
                self.assertFalse(err, head)
                self.assertEqual(head["result"]["latest"], parent)
                self.assertEqual(head["result"]["content"], old)
                valid = old.replace("old 0\n", "new 0\n")
                err, second = writer.call("squirrel_submit", **update, content=valid)
                self.assertFalse(err, second)
                self.assertEqual(second["result"]["version"], 2)
                wait_complete(writer, second["result"]["job"])
                self.assertEqual(writer.call("squirrel_submit", **update, content=valid), (False, second))
            with self.server(runtime), self.client(runtime, "reader") as reader:
                self.assert_shared_content(reader, dict(source="repo",revision=second["result"]["revision"]), valid)
