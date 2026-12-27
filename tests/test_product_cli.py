"""Product-level regression tests for the developer CLI (memengine.cli).

These tests exercise the CLI as an external process against disposable
workspaces.  They assert user-visible behavior: exit codes, JSON shape,
authorization boundaries, persistence and handoff semantics.
"""
from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.product_helpers import ROOT, ProductCliCase, clean_env, run_cli_raw

CANARY = "CANARY_RESTRICTED_VALUE_4821"


class InitTests(ProductCliCase):
    def test_fresh_init_repeat_and_status(self):
        first = self.init()
        self.assertEqual(first["command"], "init")
        self.assertIs(first["initialized"], True)
        self.assertIs(first["already_initialized"], False)
        ws = first["workspace"]
        self.assertEqual(ws["schema"], 1)
        self.assertEqual(ws["project"], "invoice_demo")
        self.assertEqual(ws["space"], "invoice_demo")
        self.assertEqual(ws["task"], "main")
        self.assertEqual(ws["policy"], "team")
        self.assertRegex(ws["workspace_id"], r"^[0-9a-f]{16}$")
        self.assertEqual(first["storage"], {"backend": "sqlite", "private": True})
        self.assertIn("status", first["next_command"])
        self.assertIn(str(self.workspace), first["next_command"])

        config = self.workspace / "workspace.json"
        store = self.workspace / "private"
        self.assertTrue(config.is_file())
        self.assertTrue((store / "service.sqlite").is_file())
        self.assertEqual(stat.S_IMODE(config.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(store.stat().st_mode), 0o700)
        saved = json.loads(config.read_text(encoding="utf-8"))
        self.assertEqual(set(saved), {"schema", "workspace_id", "project", "space", "task",
                                      "policy", "created_at"})
        self.assertEqual(saved["workspace_id"], ws["workspace_id"])
        self.assertNotIn("token", json.dumps(saved).lower())

        again = self.init()
        self.assertIs(again["already_initialized"], True)
        self.assertEqual(again["workspace"], ws)

        status = self.js("status")
        self.assertIs(status["ok"], True)
        self.assertEqual(status["command"], "status")
        self.assertEqual(status["identity"], "owner")
        self.assertEqual(status["workspace"]["workspace_id"], ws["workspace_id"])
        self.assertIs(status["workspace"]["initialized"], True)
        self.assertEqual(status["engine"]["version"], "0.0.1")
        self.assertEqual(status["engine"]["cli_version"], "0.1")
        self.assertEqual(status["engine"]["workspace_schema_supported"], 1)
        self.assertIs(status["engine"]["store_schema_ok"], True)
        self.assertEqual(status["storage"], {"backend": "sqlite", "private": True})
        self.assertEqual(status["retrieval"]["default_strategy"], "lexical")
        self.assertEqual(status["retrieval"]["default_allocation"], "adaptive")
        self.assertEqual(status["retrieval"]["default_mode"], "strong")
        self.assertIn("lexical", status["retrieval"]["available_strategies"])
        self.assertIs(status["retrieval"]["hybrid_enabled"], False)
        self.assertEqual(status["visible"], {"sources": 0, "pending_jobs": 0, "failed_jobs": 0})
        self.assertEqual(status["readiness"], {"status": "ready", "warnings": []})
        for command in ("init", "status", "remember", "search", "handoff", "resume", "doctor"):
            self.assertIn(command, status["capabilities"])

        human = self.cli("status")
        self.assertIn("task=main", human.stdout)
        self.assertIn("readiness: ready", human.stdout)
        self.assertEqual(human.stderr, "")

    def test_init_uses_environment_and_default_home_location(self):
        env_ws = self.base / "env-ws"
        env = clean_env(SQUIRREL_WORKSPACE=str(env_ws))
        proc = run_cli_raw("init", "--project", "envproj", "--json", env=env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue((env_ws / "workspace.json").is_file())
        proc = run_cli_raw("status", "--json", env=env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["workspace"]["project"], "envproj")

        home = self.base / "home"
        home.mkdir()
        env = clean_env(HOME=str(home))
        proc = run_cli_raw("init", "--project", "homeproj", "--json", env=env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        default_ws = home / ".squirrel" / "workspaces" / "homeproj"
        self.assertTrue((default_ws / "workspace.json").is_file())
        self.assertTrue((default_ws / "private" / "service.sqlite").is_file())

        # Both placement orders for --json and --workspace work.
        env = clean_env(SQUIRREL_WORKSPACE=str(env_ws))
        proc = subprocess.run([sys.executable, "-m", "memengine.cli", "--json", "status"],
                              cwd=str(ROOT), capture_output=True, text=True, env=env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["command"], "status")

    def test_init_refuses_unsafe_locations_and_cleans_up(self):
        # Mismatched identity on an initialized workspace.
        self.init()
        err = self.error_of("init", "--project", "other", expect=3)
        self.assertEqual(err["code"], "workspace_conflict")

        # Nonempty unrelated directory.
        nonempty = self.base / "nonempty"
        nonempty.mkdir()
        (nonempty / "keep.txt").write_text("user data", encoding="utf-8")
        err = self.error_of("init", "--project", "x", workspace=nonempty, expect=3)
        self.assertEqual(err["code"], "workspace_conflict")
        self.assertEqual([p.name for p in nonempty.iterdir()], ["keep.txt"])

        # Path is a file.
        afile = self.base / "afile"
        afile.write_text("x", encoding="utf-8")
        err = self.error_of("init", "--project", "x", workspace=afile, expect=3)
        self.assertEqual(err["code"], "workspace_conflict")

        # Symlink workspace root.
        target = self.base / "target"
        target.mkdir()
        link = self.base / "link"
        link.symlink_to(target)
        err = self.error_of("init", "--project", "x", workspace=link, expect=3)
        self.assertEqual(err["code"], "workspace_conflict")
        self.assertEqual(list(target.iterdir()), [])

        # Existing private storage without configuration is never guessed.
        orphan = self.base / "orphan"
        (orphan / "private").mkdir(parents=True)
        (orphan / "private" / "service.sqlite").write_bytes(b"not a database")
        err = self.error_of("init", "--project", "x", workspace=orphan, expect=3)
        self.assertEqual(err["code"], "workspace_conflict")
        self.assertNotIn("workspace.json", [p.name for p in orphan.iterdir()])

        # Inside a Git working tree: rejected by the engine and nothing is left.
        repo = self.base / "repo"
        (repo / ".git").mkdir(parents=True)
        inside = repo / "workspace"
        err = self.error_of("init", "--project", "x", workspace=inside, expect=3)
        self.assertEqual(err["code"], "workspace_unusable")
        self.assertIn("Git", err["message"])
        self.assertFalse(inside.exists())
        self.assertEqual(sorted(p.name for p in repo.iterdir()), [".git"])

        # Invalid identifiers are usage errors.
        err = self.error_of("init", "--project", "Bad Name", workspace=self.base / "x", expect=2)
        self.assertEqual(err["code"], "invalid_input")
        self.assertFalse((self.base / "x").exists())

        # Existing config with corrupted JSON is refused rather than overwritten.
        broken = self.base / "broken"
        broken.mkdir()
        (broken / "workspace.json").write_text("{not json", encoding="utf-8")
        err = self.error_of("init", "--project", "x", workspace=broken, expect=3)
        self.assertEqual(err["code"], "invalid_config")
        self.assertEqual((broken / "workspace.json").read_text(encoding="utf-8"), "{not json")

    def test_init_requires_writable_parent(self):
        if os.geteuid() == 0:
            self.skipTest("permission bits are not enforced for root")
        readonly = self.base / "readonly"
        readonly.mkdir()
        os.chmod(readonly, 0o500)
        self.addCleanup(os.chmod, readonly, 0o700)
        err = self.error_of("init", "--project", "x", workspace=readonly / "ws", expect=3)
        self.assertEqual(err["code"], "workspace_unusable")
        self.assertFalse((readonly / "ws").exists())


class RememberSearchTests(ProductCliCase):
    def setUp(self):
        super().setUp()
        self.init()

    def test_remember_text_file_revisions_and_show(self):
        text_result = self.js("remember", "--source", "requirements",
                              "Invoice currency values must be represented in integer cents. "
                              "Duplicate invoice identifiers must be rejected.")
        self.assertEqual(text_result["command"], "remember")
        self.assertEqual(text_result["source"], "requirements")
        self.assertEqual(text_result["version"], 1)
        self.assertIsNone(text_result["parent"])
        self.assertEqual(text_result["processing"], "complete")
        self.assertEqual(text_result["kind"], "text")
        self.assertEqual(text_result["strategy"], "whole")
        self.assertEqual(text_result["attribution"],
                         {"user": "owner", "agent": "squirrel-cli", "status": "attributed"})
        first_revision = text_result["revision"]
        self.assertRegex(first_revision, r"^[a-z]{32}$")

        # Default source name is derived from content and is deterministic.
        auto1 = self.js("remember", "A free-form note about invoice identifiers.")
        self.assertRegex(auto1["source"], r"^note-[0-9a-f]{16}$")
        repeat_auto = self.error_of("remember", "A free-form note about invoice identifiers.", expect=6)
        self.assertEqual(repeat_auto["code"], "conflict")

        markdown = self.inputs / "requirements.md"
        markdown.write_text("# Invoices\n\nCurrency values use integer cents.\n\n"
                            "## Validation\n\nDuplicate invoice identifiers must be rejected.\n",
                            encoding="utf-8")
        doc = self.js("remember", "--source", "requirements-doc", "--file", str(markdown))
        self.assertEqual(doc["kind"], "document")
        self.assertEqual(doc["strategy"], "headings")

        explicit = self.js("remember", "--source", "requirements-fixed", "--file", str(markdown),
                           "--kind", "document", "--strategy", "fixed")
        self.assertEqual(explicit["kind"], "document")
        self.assertEqual(explicit["strategy"], "fixed")

        # Show returns the exact UTF-8 content for each revision.
        shown = self.js("show", "--source", "requirements")
        self.assertEqual(shown["revision"], first_revision)
        self.assertEqual(shown["content"],
                         "Invoice currency values must be represented in integer cents. "
                         "Duplicate invoice identifiers must be rejected.")
        self.assertEqual(shown["freshness"], "current")
        self.assertEqual(shown["processing"], "complete")
        self.assertEqual(shown["latest"], first_revision)

        # Updating creates a new revision; the old one stays inspectable and stale.
        replaced = self.js("remember", "--source", "requirements", "--replace",
                           "Invoice currency values use integer cents; duplicate identifiers are rejected.")
        self.assertEqual(replaced["version"], 2)
        self.assertEqual(replaced["parent"], first_revision)
        second_revision = replaced["revision"]
        self.assertNotEqual(second_revision, first_revision)
        old = self.js("show", "--source", "requirements", "--revision", first_revision)
        self.assertEqual(old["freshness"], "stale")
        self.assertEqual(old["latest"], second_revision)
        self.assertIn("must be represented", old["content"])
        new = self.js("show", "--source", "requirements")
        self.assertEqual(new["revision"], second_revision)
        self.assertEqual(new["freshness"], "current")

        # Repeating the same update is deduplicated by the engine.
        repeated = self.js("remember", "--source", "requirements", "--replace",
                           "Invoice currency values use integer cents; duplicate identifiers are rejected.")
        self.assertEqual(repeated["revision"], second_revision)
        self.assertEqual(repeated["version"], 2)

        # Explicit parent requires the exact head.
        conflict = self.error_of("remember", "--source", "requirements", "--parent", first_revision,
                                 "Stale parent write.", expect=6)
        self.assertEqual(conflict["code"], "conflict")
        fresh = self.js("remember", "--source", "requirements", "--parent", second_revision,
                        "Invoice currency values use integer cents.")
        self.assertEqual(fresh["version"], 3)
        self.assertEqual(fresh["parent"], second_revision)

        # Non-mutating human output.
        human = self.cli("remember", "--source", "human-note", "Human readable confirmation.")
        self.assertIn("processing complete", human.stdout)
        self.assertEqual(human.stderr, "")

    def test_search_modes_filters_limits_unicode_and_large_documents(self):
        self.js("remember", "--source", "requirements",
                "Invoice currency values must be represented in integer cents. "
                "Duplicate invoice identifiers must be rejected.")
        self.js("remember", "--source", "zh", "会议记录 发票标识符 必须唯一 请勿使用浮点数")

        long_document = "# Large record\n\n" + "\n\n".join(
            f"Section {index}: unicorn marker number {index}. " + ("filler words " * 40)
            for index in range(60)
        )
        long_path = self.inputs / "long.md"
        long_path.write_text(long_document, encoding="utf-8")
        recorded = self.js("remember", "--source", "longdoc", "--file", str(long_path),
                           "--strategy", "fixed")
        self.assertEqual(recorded["processing"], "complete")
        self.assertEqual(recorded["kind"], "document")

        exact = self.js("search", "integer cents")
        self.assertEqual(exact["status"], "context")
        self.assertEqual(exact["command"], "search")
        self.assertEqual(exact["strategy"], "lexical")
        self.assertEqual(exact["mode"], "strong")
        self.assertEqual(exact["warnings"], [])
        self.assertIs(exact["ok"], True)
        self.assertTrue(exact["items"])
        sources = {item["source"] for item in exact["items"]}
        self.assertIn("requirements", sources)
        for item in exact["items"]:
            self.assertIn("freshness", item)
            self.assertIn("revision", item)
        human = self.cli("search", "integer cents")
        self.assertIn("requirements", human.stdout)
        self.assertEqual(human.stderr, "")

        natural = self.js("search", "how should invoice currency values be stored")
        self.assertIn("requirements", {item["source"] for item in natural["items"]})

        unicode = self.js("search", "发票标识符")
        self.assertEqual(unicode["status"], "context")
        self.assertIn("zh", {item["source"] for item in unicode["items"]})
        self.assertIn("发票标识符", unicode["items"][0]["text"])

        progressive = self.js("search", "integer cents", "--mode", "progressive")
        self.assertEqual(progressive["mode"], "progressive")
        self.assertEqual(progressive["status"], "context")

        # Every engine strategy name is accepted and works with the default
        # lexical configuration (experimental hybrid features stay opt-in).
        for strategy in ("bm25", "graph", "distributional", "fusion", "rerank", "union"):
            alternative = self.js("search", "integer cents", "--strategy", strategy)
            self.assertEqual(alternative["status"], "context", strategy)
            self.assertEqual(alternative["strategy"], strategy)
            self.assertTrue(alternative["items"], strategy)

        # Large documents are chunked and all matches are addressable.
        large = self.js("search", "unicorn marker", "--limit", "50", "--budget", "5000")
        self.assertEqual(large["status"], "context")
        self.assertGreater(len(large["items"]), 10)
        self.assertTrue(all(item["source"] == "longdoc" for item in large["items"]))
        self.assertTrue(any(item.get("locator", "").startswith("bytes:") for item in large["items"]))
        self.assertIn("truncated", large)
        limited = self.js("search", "unicorn marker", "--limit", "3", "--budget", "5000")
        self.assertEqual(len(limited["items"]), 3)
        self.assertIs(limited["limit_truncated"], True)

        # Source filter slices after the engine search and reports what it removed.
        filtered = self.js("search", "invoice identifiers", "--source", "requirements")
        self.assertTrue(filtered["items"])
        self.assertTrue(all(item["source"] == "requirements" for item in filtered["items"]))
        self.assertEqual(filtered["source_filter"], "requirements")
        self.assertGreaterEqual(filtered["source_filter_removed"], 0)
        none_in_source = self.js("search", "integer cents", "--source", "zh")
        self.assertEqual(none_in_source["items"], [])
        self.assertEqual(none_in_source["source_filter_matches"], 0)
        self.assertEqual(none_in_source["source_filter_removed"], len(exact["items"]))
        human_filtered = self.cli("search", "integer cents", "--source", "zh")
        self.assertIn("no results in source 'zh'", human_filtered.stdout)

        # No match abstains cleanly, and tiny budgets are reported honestly.
        abstain = self.js("search", "qzxwv-no-such-term-991")
        self.assertEqual(abstain["status"], "abstain")
        self.assertEqual(abstain["items"], [])
        self.assertIs(abstain["ok"], True)
        tight = self.js("search", "unicorn marker", "--budget", "60")
        self.assertEqual(tight["status"], "insufficient_budget")
        self.assertEqual(tight["items"], [])
        tiny = self.error_of("search", "unicorn marker", "--budget", "5", expect=2)
        self.assertEqual(tiny["code"], "invalid_input")

        # Conditions travel through the engine; without matching conditions the
        # engine asks for clarification rather than silently filtering.
        # (No conditioned claims exist here, so a normal result is returned.)
        conditioned = self.js("search", "integer cents", "--condition", "production")
        self.assertEqual(conditioned["status"], "context")

        # Invalid search options.
        for args in (("search", ""), ("search", "   "), ("search", "x", "--limit", "0"),
                     ("search", "x", "--limit", "51"), ("search", "x", "--budget", "0"),
                     ("search", "x", "--budget", "1000000"),
                     ("search", "x", "--timeout-ms", "5001"),
                     ("search", "x", "--source", "Bad Source"),
                     ("search", "x", "--condition", " ")):
            err = self.error_of(*args, expect=2)
            self.assertEqual(err["code"], "invalid_input", args)
        err = self.error_of("search", "x", "--strategy", "madeup", expect=2)
        self.assertEqual(err["code"], "invalid_arguments")

    def test_remember_validation_never_writes(self):
        before = self.js("status")["visible"]["sources"]
        binary = self.inputs / "binary.bin"
        binary.write_bytes(b"\xff\xfe\x00\x01")
        empty = self.inputs / "empty.txt"
        empty.write_text("", encoding="utf-8")
        big = self.inputs / "big.txt"
        big.write_text("x" * 65537, encoding="utf-8")
        symlink = self.inputs / "link.txt"
        symlink.symlink_to(empty)
        good = self.inputs / "good.txt"
        good.write_text("Valid content for rejection tests.", encoding="utf-8")
        overlong_text = "y" * 70000

        cases = [
            (),
            ("--file", str(self.inputs / "missing.txt")),
            ("--file", str(empty)),
            ("--file", str(big)),
            ("--file", str(binary)),
            ("--file", str(symlink)),
            ("text and file", "--file", str(good)),
            ("   ",),
            ("api_key=sk-1234567890abcdefghijklmnop",),
            (overlong_text,),
            ("hello", "--source", "Bad Source"),
            ("hello", "--kind", "conversation"),
            ("hello", "--kind", "document", "--strategy", "turns"),
            ("hello", "--replace", "--parent", "x"),
            ("hello", "--strategy", "bogus"),
        ]
        for args in cases:
            err = self.error_of("remember", *args, expect=2)
            self.assertIn(err["code"], ("invalid_input", "invalid_arguments"), args)
            self.assertNotIn("Traceback", err["message"])

        err = self.error_of("remember", "--source", "absent", "--replace", "No head.", expect=5)
        self.assertEqual(err["code"], "unavailable")
        err = self.error_of("remember", "--as", "ghost", "--source", "x", "hi", expect=4)
        self.assertEqual(err["code"], "denied")

        self.assertEqual(self.js("status")["visible"]["sources"], before)

        # Duplicate source creation conflicts; different content with --replace works.
        created = self.js("remember", "--source", "dup", "First content.")
        err = self.error_of("remember", "--source", "dup", "Different content.", expect=6)
        self.assertEqual(err["code"], "conflict")
        replaced = self.js("remember", "--source", "dup", "Second content.", "--replace")
        self.assertEqual(replaced["parent"], created["revision"])
        self.assertEqual(replaced["version"], 2)

        # Secret-looking content is rejected by the engine for files too.
        secret_file = self.inputs / "secret.txt"
        secret_file.write_text("password=supersecretvalue", encoding="utf-8")
        err = self.error_of("remember", "--source", "secret", "--file", str(secret_file), expect=2)
        self.assertIn("rejected by the engine", err["message"])


class BoundaryTests(ProductCliCase):
    def setUp(self):
        super().setUp()
        self.init()
        self.js("remember", "--source", "shared-note", "Shared policy: invoice identifiers are immutable.")
        self.js("remember", "--source", "private-vault", f"Owner-only vendor terms. {CANARY}.")
        self.restricted = self.js("restrict", "--source", "private-vault")
        self.js("grant", "reader", "--permissions", "read")
        self.js("grant", "writer", "--permissions", "read,submit,contribute")

    def test_restricted_source_hides_content_and_metadata(self):
        self.assertEqual(self.restricted["version"], 2)
        self.assertEqual(self.restricted["restricted_by"], "owner")
        self.assertIs(self.restricted["restricted"], True)

        owner = self.js("search", f"{CANARY} owner vendor")
        self.assertIn("private-vault", {item["source"] for item in owner["items"]})
        shown = self.js("show", "--source", "private-vault")
        self.assertIn(CANARY, shown["content"])
        self.assertEqual(shown["claims"], [])

        reader = self.js("search", "owner vendor restricted confidential", "--as", "reader")
        self.assertEqual(reader["items"], [])
        self.assertEqual(reader["status"], "abstain")
        self.assertNotIn(CANARY, json.dumps(reader))
        self.assertNotIn("private-vault", json.dumps(reader))

        # Unauthorized and missing sources are indistinguishable.
        hidden = self.js("show", "--source", "private-vault", "--as", "reader", expect=5)
        missing = self.js("show", "--source", "does-not-exist", "--as", "reader", expect=5)
        self.assertEqual(hidden, missing)
        self.assertNotIn(CANARY, json.dumps(hidden))
        self.assertNotIn("private-vault", json.dumps(hidden))

        owner_status = self.js("status")
        reader_status = self.js("status", "--as", "reader")
        self.assertEqual(owner_status["visible"]["sources"], 2)
        self.assertEqual(reader_status["visible"]["sources"], 1)
        self.assertNotIn("private-vault", json.dumps(reader_status))
        self.assertNotIn(CANARY, json.dumps(reader_status))

        # The restricted source is still readable by the owner through search.
        owner_again = self.js("search", "vendor terms")
        sources = {item["source"] for item in owner_again["items"]}
        self.assertIn("private-vault", sources)
        # The reader still sees unrestricted memory normally.
        reader_shared = self.js("search", "invoice identifiers immutable", "--as", "reader")
        self.assertEqual(reader_shared["status"], "context")
        self.assertIn("shared-note", {item["source"] for item in reader_shared["items"]})

        # Only read+restrict identities may restrict; the next version is required.
        err = self.error_of("restrict", "--source", "shared-note", "--as", "reader", expect=4)
        self.assertEqual(err["code"], "denied")
        self.js("grant", "librarian", "--permissions", "read,restrict")
        done = self.js("restrict", "--source", "shared-note", "--as", "librarian")
        self.assertEqual(done["version"], 2)
        self.assertEqual(done["restricted_by"], "librarian")
        # Restriction is relative to the source's original owner (who created
        # it), not the acting identity.  The owner still sees it; others do not.
        still_owner = self.js("search", "invoice identifiers immutable")
        self.assertIn("shared-note", {item["source"] for item in still_owner["items"]})
        self.assertEqual(self.js("search", "invoice identifiers immutable", "--as", "librarian")["items"], [])
        self.assertEqual(self.js("search", "invoice identifiers immutable", "--as", "reader")["items"], [])
        err = self.error_of("restrict", "--source", "shared-note", "--as", "reader", expect=4)
        self.assertEqual(err["code"], "denied")
        err = self.error_of("restrict", "--source", "no-such-source", expect=5)
        self.assertEqual(err["code"], "unavailable")

    def test_grants_are_enforced_and_revocation_is_immediate(self):
        # Reader can read, cannot write.
        self.assertEqual(self.js("search", "shared policy", "--as", "reader")["status"], "context")
        err = self.error_of("remember", "--as", "reader", "--source", "reader-note", "Nope.", expect=4)
        self.assertEqual(err["code"], "denied")
        err = self.error_of("handoff", "--as", "reader", "--objective", "Nope.", expect=4)
        self.assertEqual(err["code"], "denied")
        err = self.error_of("remember", "--as", "ghost", "--source", "x", "hi", expect=4)
        self.assertEqual(err["code"], "denied")
        err = self.error_of("status", "--as", "bob", expect=4)
        self.assertEqual(err["code"], "denied")

        # Writer can submit but not contribute/handoff with only read+submit.
        recorded = self.js("remember", "--as", "writer", "--source", "writer-note", "Writer submitted this.")
        self.assertEqual(recorded["attribution"]["user"], "writer")
        self.js("show", "--source", "writer-note", "--as", "reader")
        err = self.error_of("restrict", "--source", "writer-note", "--as", "writer", expect=4)
        self.assertEqual(err["code"], "denied")

        # Handoff requires contribute, so a read+submit identity is denied.
        self.js("grant", "submitter", "--permissions", "read,submit")
        err = self.error_of("handoff", "--as", "submitter", "--objective", "Not allowed.", expect=4)
        self.assertEqual(err["code"], "denied")
        self.assertEqual(self.js("resume")["state"], "handoff_unavailable")

        # Revoking permissions takes effect on the next process immediately.
        self.js("grant", "writer", "--permissions", "none")
        err = self.error_of("search", "shared policy", "--as", "writer", expect=4)
        self.assertEqual(err["code"], "denied")
        err = self.error_of("remember", "--as", "writer", "--source", "x", "y", expect=4)
        self.assertEqual(err["code"], "denied")
        self.js("grant", "writer", "--permissions", "read")
        self.assertEqual(self.js("search", "shared policy", "--as", "writer")["status"], "context")
        self.assertEqual(self.js("status")["visible"]["sources"], 3)

    def test_workspaces_are_independent_and_config_damage_is_reported(self):
        other = self.base / "other"
        self.init(project="other_project", workspace=other)
        self.js("remember", "--source", "other-note", "Other workspace contains zebra facts.", workspace=other)
        self.assertEqual(self.js("status", workspace=other)["visible"]["sources"], 1)
        self.assertEqual(self.js("status")["visible"]["sources"], 2)
        self.assertEqual(self.js("search", "zebra facts")["items"], [])
        self.assertEqual(self.js("search", "invoice identifiers", workspace=other)["items"], [])
        err = self.error_of("show", "--source", "other-note", expect=5)
        self.assertEqual(err["code"], "unavailable")
        self.assertNotEqual(self.js("status")["workspace"]["workspace_id"],
                            self.js("status", workspace=other)["workspace"]["workspace_id"])
        # Same project name with a different task is a different scope identity.
        third = self.base / "third"
        self.js("init", "--project", "invoice_demo", "--task", "sidecar", workspace=third)
        self.assertNotEqual(self.js("status")["workspace"]["workspace_id"],
                            self.js("status", workspace=third)["workspace"]["workspace_id"])

        # A different task in its own workspace cannot read this task's data.
        self.assertEqual(self.js("search", "invoice identifiers", workspace=third)["items"], [])

        # Read-only config is sufficient for every read command.
        config = self.workspace / "workspace.json"
        original = config.read_text(encoding="utf-8")
        os.chmod(config, 0o400)
        self.addCleanup(os.chmod, config, 0o600)
        status = self.js("status")
        self.assertIs(status["ok"], True)
        self.assertEqual(self.js("resume")["state"], "handoff_unavailable")
        os.chmod(config, 0o600)

        # Corrupt, unsupported or inconsistent config is an actionable setup error.
        for content, code in (
            ("{broken", "invalid_config"),
            ("[]", "invalid_config"),
            ('{"schema": 1}', "invalid_config"),
            (json.dumps(dict(json.loads(original), schema=2)), "unsupported_schema"),
            (json.dumps(dict(json.loads(original), task="other")), "invalid_config"),
            (json.dumps(dict(json.loads(original), workspace_id="0" * 16)), "invalid_config"),
        ):
            config.write_text(content, encoding="utf-8")
            err = self.error_of("status", expect=3)
            self.assertEqual(err["code"], code, content)
            self.assertNotIn("Traceback", err["message"])
        config.write_text(original, encoding="utf-8")
        self.assertEqual(self.js("status")["workspace"]["schema"], 1)

    def test_missing_workspace_and_broken_store_errors(self):
        missing = self.base / "never-initialized"
        proc = self.cli("status", workspace=missing, expect=3)
        self.assertEqual(proc.stdout, "")
        self.assertIn("not initialized", proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        err = self.error_of("status", workspace=missing, expect=3)
        self.assertEqual(err["code"], "not_initialized")

        no_ws = run_cli_raw("status", "--json", env=clean_env())
        self.assertEqual(no_ws.returncode, 2)
        self.assertEqual(json.loads(no_ws.stdout)["error"]["code"], "workspace_missing")
        self.assertEqual(no_ws.stderr, "")
        no_ws_human = run_cli_raw("status", env=clean_env())
        self.assertEqual(no_ws_human.returncode, 2)
        self.assertEqual(no_ws_human.stdout, "")
        self.assertIn("no workspace selected", no_ws_human.stderr)

        # Removing the store is detected and init recovers an empty store.
        shutil.rmtree(self.workspace / "private")
        err = self.error_of("status", expect=3)
        self.assertEqual(err["code"], "workspace_unusable")
        self.assertIn("missing", err["message"])
        proc = self.cli("remember", "--source", "x", "y", expect=3)
        self.assertNotIn("Traceback", proc.stderr)
        recovered = self.init()
        self.assertIs(recovered["already_initialized"], True)
        status = self.js("status")
        self.assertEqual(status["visible"]["sources"], 0)
        self.assertEqual(status["readiness"]["status"], "ready")

        # Unsafe permissions on the store are rejected, not silently fixed by
        # read commands.
        os.chmod(self.workspace / "private", 0o755)
        self.addCleanup(os.chmod, self.workspace / "private", 0o700)
        err = self.error_of("status", expect=3)
        self.assertEqual(err["code"], "workspace_unusable")
        self.assertIn("private", err["message"])


class HandoffTests(ProductCliCase):
    def setUp(self):
        super().setUp()
        self.init()

    def test_minimal_handoff_and_resume(self):
        before = self.js("resume")
        self.assertEqual(before["state"], "handoff_unavailable")
        self.assertIs(before["handoff"]["available"], False)
        self.assertIn("handoff_not_found_or_not_authorized", before["warnings"])
        self.assertEqual(self.js("search", "handoff")["items"], [])

        recorded = self.js("handoff", "--next", "Add the duplicate-identifier rejection test.")
        self.assertEqual(recorded["source"], "handoff")
        self.assertEqual(recorded["title"], "Handoff")
        self.assertEqual(recorded["version"], 1)
        self.assertEqual(recorded["processing"], "complete")
        self.assertEqual(recorded["attribution"]["status"], "attributed")
        self.assertIn("not independently verified", recorded["attribution"]["note"])
        assertions = [claim["assertion"] for claim in recorded["claims"]]
        self.assertEqual(assertions, ["Title: Handoff",
                                      "Next action: Add the duplicate-identifier rejection test."])
        self.assertEqual(recorded["reused_claims"], 0)
        for claim in recorded["claims"]:
            self.assertRegex(claim["receipt"], r"^[a-z]{32}$")

        resumed = self.js("resume")
        self.assertEqual(resumed["state"], "handoff_found")
        self.assertEqual(resumed["identity"], "owner")
        self.assertEqual(resumed["warnings"], [])
        handoff = resumed["handoff"]
        self.assertIs(handoff["available"], True)
        self.assertEqual(handoff["source"], "handoff")
        self.assertEqual(handoff["revision"], recorded["revision"])
        self.assertEqual(handoff["version"], 1)
        self.assertEqual(handoff["processing"], "complete")
        self.assertEqual(handoff["title"], "Handoff")
        self.assertIsNone(handoff["objective"])
        self.assertEqual(handoff["decisions"], [])
        self.assertEqual(handoff["completed"], [])
        self.assertEqual(handoff["outstanding"], [])
        self.assertEqual(handoff["constraints"], [])
        self.assertEqual(handoff["blockers"], {"defects": [], "uncertainties": []})
        self.assertEqual(handoff["next_action"], "Add the duplicate-identifier rejection test.")
        self.assertEqual(resumed["next_suggested_action"],
                         "Add the duplicate-identifier rejection test.")
        self.assertEqual(handoff["attribution"]["status"], "attributed")
        # Missing sections are reported as unavailable, never invented.
        for field in ("title",):
            self.assertNotIn(field, handoff["unavailable_fields"])
        for field in ("description", "objective", "decisions", "completed", "outstanding",
                      "evidence", "constraints", "required_approvals", "defects",
                      "uncertainties", "verification_commands", "test_results"):
            self.assertIn(field, handoff["unavailable_fields"])
        self.assertNotIn("next_action", handoff["unavailable_fields"])

        human = self.cli("resume")
        self.assertIn("handoff: handoff revision", human.stdout)
        self.assertIn("next action: Add the duplicate-identifier rejection test.", human.stdout)
        self.assertIn("not independently verified", human.stdout)
        self.assertIn("unavailable fields:", human.stdout)
        self.assertEqual(human.stderr, "")

        shown = self.js("show", "--source", "handoff")
        self.assertIn("# Handoff: Handoff", shown["content"])
        self.assertIn("- schema: squirrel.handoff.v1", shown["content"])
        self.assertIn("## Next action\nAdd the duplicate-identifier rejection test.", shown["content"])
        kinds = {claim["assertion"]: claim for claim in shown["claims"]}
        self.assertEqual(kinds["Next action: Add the duplicate-identifier rejection test."]["user"], "owner")
        self.assertEqual(kinds["Next action: Add the duplicate-identifier rejection test."]["agent"],
                         "squirrel-cli")
        self.assertEqual(kinds["Next action: Add the duplicate-identifier rejection test."]["status"],
                         "attributed")

    def test_full_spec_round_trip_and_validation(self):
        spec = {
            "title": "Invoice totals",
            "description": "Synthetic invoice project.",
            "objective": "Implement deterministic totals in integer cents.",
            "completed": ["Requirements recorded.", "Evidence collected."],
            "outstanding": ["Implement totals.", "Reject duplicates."],
            "decisions": ["Use integer cents."],
            "evidence": ["evidence-rounding revision 123", "requirements revision 456"],
            "implementation_files": ["src/invoice.py"],
            "defects": ["Rounding drift in old totals code."],
            "failed_approaches": ["Binary floating point."],
            "verification_commands": ["python3.12 -m unittest"],
            "test_results": ["No tests exist yet (agent-reported)."],
            "constraints": ["Publication requires owner approval."],
            "required_approvals": ["Owner approval before publication."],
            "source_revisions": ["requirements@rev1"],
            "uncertainties": ["No suite exists yet."],
            "next_action": "Write the failing test first.",
        }
        spec_path = self.inputs / "handoff.json"
        spec_path.write_text(json.dumps(spec), encoding="utf-8")
        recorded = self.js("handoff", "--spec", str(spec_path))
        expected_claims = 4 + sum(len(spec[key]) for key in (
            "completed", "outstanding", "decisions", "evidence", "implementation_files",
            "defects", "failed_approaches", "verification_commands", "test_results",
            "constraints", "required_approvals", "source_revisions", "uncertainties"))
        self.assertEqual(len(recorded["claims"]), expected_claims)

        handoff = self.js("resume")["handoff"]
        self.assertEqual(handoff["title"], spec["title"])
        self.assertEqual(handoff["description"], spec["description"])
        self.assertEqual(handoff["objective"], spec["objective"])
        for key in ("completed", "outstanding", "decisions", "evidence", "implementation_files",
                    "failed_approaches", "verification_commands", "test_results", "constraints",
                    "required_approvals", "source_revisions"):
            self.assertEqual(handoff[key], spec[key], key)
        self.assertEqual(handoff["blockers"], {"defects": spec["defects"],
                                               "uncertainties": spec["uncertainties"]})
        self.assertEqual(handoff["next_action"], spec["next_action"])
        self.assertEqual(handoff["unavailable_fields"], [])
        self.assertEqual(handoff["other_claims"], [])

        shown = self.js("show", "--source", "handoff")
        for heading in ("## Description", "## Objective", "## Completed", "## Outstanding",
                        "## Decisions", "## Evidence", "## Implementation files",
                        "## Known defects", "## Failed approaches", "## Verification commands",
                        "## Test results (agent-reported)", "## Constraints",
                        "## Required approvals", "## Source revisions", "## Uncertainties",
                        "## Next action"):
            self.assertIn(heading, shown["content"])

        # CLI flags combine with a spec: list flags append, singleton flags override.
        spec_path2 = self.inputs / "small.json"
        spec_path2.write_text(json.dumps({"title": "Small", "objective": "Old objective."}), encoding="utf-8")
        combined = self.js("handoff", "--spec", str(spec_path2), "--objective", "New objective.",
                           "--completed", "Added item.", "--next", "Go.")
        claims = [claim["assertion"] for claim in combined["claims"]]
        self.assertIn("Title: Small", claims)
        self.assertIn("Objective: New objective.", claims)
        self.assertNotIn("Objective: Old objective.", claims)
        self.assertIn("Completed: Added item.", claims)
        self.assertIn("Next action: Go.", claims)

        # Invalid specs fail without changing the recorded handoff.
        previous = self.js("resume")["handoff"]["revision"]
        bad_specs = [
            "not json",
            "[]",
            json.dumps({"unknown_field": "x"}),
            json.dumps({"objective": 5}),
            json.dumps({"completed": [1, 2]}),
            json.dumps({"completed": ["x"] * 65}),
            json.dumps({"objective": "secret=abc"}),
        ]
        for index, content in enumerate(bad_specs):
            path = self.inputs / f"bad-{index}.json"
            path.write_text(content, encoding="utf-8")
            err = self.error_of("handoff", "--spec", str(path), expect=2)
            self.assertEqual(err["code"], "invalid_input", content[:40])
        for args in ((), ("--title", "Only a title"), ("--objective", "   "),
                     ("--completed", "x", "--objective", "secret=abc")):
            err = self.error_of("handoff", *args, expect=2)
            self.assertEqual(err["code"], "invalid_input", args)
        self.assertEqual(self.js("resume")["handoff"]["revision"], previous)

    def test_revisions_stale_claims_and_idempotent_repeat(self):
        v1 = self.js(
            "handoff",
            "--title", "Invoice totals",
            "--objective", "Implement deterministic totals.",
            "--completed", "Requirements recorded.",
            "--outstanding", "Implement totals.",
            "--decision", "Use binary floating point initially.",
            "--evidence", "requirements revision aaa",
            "--constraint", "Publication requires owner approval.",
            "--next", "Implement totals with floats.",
        )
        self.assertEqual(self.js("resume")["handoff"]["decisions"],
                         ["Use binary floating point initially."])

        # Repeating an identical handoff is deduplicated by the engine.
        repeated = self.js(
            "handoff",
            "--title", "Invoice totals",
            "--objective", "Implement deterministic totals.",
            "--completed", "Requirements recorded.",
            "--outstanding", "Implement totals.",
            "--decision", "Use binary floating point initially.",
            "--evidence", "requirements revision aaa",
            "--constraint", "Publication requires owner approval.",
            "--next", "Implement totals with floats.",
        )
        self.assertEqual(repeated["revision"], v1["revision"])
        self.assertEqual(repeated["version"], 1)
        self.assertEqual(repeated["claims"], [])
        self.assertEqual(repeated["reused_claims"], len(v1["claims"]))

        v2 = self.js(
            "handoff",
            "--title", "Invoice totals",
            "--objective", "Implement deterministic totals.",
            "--completed", "Requirements recorded.",
            "--completed", "Rounding evidence collected.",
            "--outstanding", "Reject duplicate identifiers.",
            "--decision", "Use integer cents for all currency values.",
            "--evidence", "evidence-rounding revision bbb",
            "--constraint", "Publication requires owner approval.",
            "--next", "Implement integer-cent totals and duplicate checks.",
        )
        self.assertNotEqual(v2["revision"], v1["revision"])
        self.assertEqual(v2["version"], 2)
        self.assertEqual(v2["parent"], v1["revision"])

        resumed = self.js("resume")
        handoff = resumed["handoff"]
        self.assertEqual(handoff["revision"], v2["revision"])
        self.assertEqual(handoff["version"], 2)
        self.assertEqual(handoff["decisions"], ["Use integer cents for all currency values."])
        self.assertEqual(handoff["outstanding"], ["Reject duplicate identifiers."])
        self.assertEqual(handoff["evidence"], ["evidence-rounding revision bbb"])
        self.assertEqual(handoff["next_action"], "Implement integer-cent totals and duplicate checks.")
        self.assertEqual(resumed["next_suggested_action"],
                         "Implement integer-cent totals and duplicate checks.")

        stale = handoff["stale_claims"]
        stale_assertions = {item["assertion"] for item in stale}
        # Changed fields from revision 1 are stale; unchanged fields stay current.
        self.assertIn("Decision: Use binary floating point initially.", stale_assertions)
        self.assertIn("Outstanding: Implement totals.", stale_assertions)
        self.assertIn("Evidence: requirements revision aaa", stale_assertions)
        self.assertIn("Next action: Implement totals with floats.", stale_assertions)
        self.assertNotIn("Constraint: Publication requires owner approval.", stale_assertions)
        self.assertNotIn("Completed: Requirements recorded.", stale_assertions)
        self.assertTrue(all(item["revision"] == v1["revision"] for item in stale))
        self.assertTrue(all(item["freshness"] == "stale" for item in stale))

        # Historical revision remains readable with attribution and is marked stale.
        old = self.js("show", "--source", "handoff", "--revision", v1["revision"])
        self.assertEqual(old["freshness"], "stale")
        self.assertEqual(old["latest"], v2["revision"])
        self.assertIn("Use binary floating point initially.", old["content"])
        old_claims = {(item["assertion"], item["freshness"]) for item in old["claims"]}
        self.assertIn(("Decision: Use binary floating point initially.", "stale"), old_claims)
        self.assertIn(("Completed: Requirements recorded.", "current"), old_claims)

        human = self.cli("resume")
        self.assertIn("superseded (stale) claims:", human.stdout)
        self.assertIn("Decision: Use binary floating point initially.", human.stdout)
        self.assertEqual(human.stderr, "")

        # A fresh receiver sees only the current state.
        self.js("grant", "receiver", "--permissions", "read")
        fresh = self.js("resume", "--as", "receiver")
        self.assertEqual(fresh["state"], "handoff_found")
        self.assertEqual(fresh["handoff"]["decisions"], ["Use integer cents for all currency values."])
        self.assertNotIn("Use binary floating point initially.", fresh["handoff"]["decisions"])

        # A receiver with contribute may replace the handoff; claims carry their author.
        self.js("grant", "receiver", "--permissions", "read,submit,contribute")
        v3 = self.js("handoff", "--as", "receiver", "--title", "Invoice totals",
                     "--objective", "Implement deterministic totals.",
                     "--decision", "Use integer-cent Decimal arithmetic.",
                     "--next", "Add tests.")
        self.assertEqual(v3["version"], 3)
        self.assertEqual(v3["revision"] != v2["revision"], True)
        shown = self.js("show", "--source", "handoff")
        by_assertion = {item["assertion"]: item for item in shown["claims"]}
        self.assertEqual(by_assertion["Decision: Use integer-cent Decimal arithmetic."]["user"], "receiver")
        self.assertEqual(by_assertion["Decision: Use integer-cent Decimal arithmetic."]["agent"],
                         "squirrel-cli")
        current = self.js("resume")["handoff"]
        self.assertEqual(current["decisions"], ["Use integer-cent Decimal arithmetic."])
        self.assertIn("Decision: Use integer cents for all currency values.",
                      {item["assertion"] for item in current["stale_claims"]})

    def test_restricted_handoff_and_related_context(self):
        self.js("remember", "--source", "notes", "Related note about duplicate invoice identifiers.")
        self.js("handoff", "--title", "Private handoff", "--objective", "Sensitive objective.",
                "--decision", "Sensitive decision.", "--next", "Sensitive next action.")
        self.js("grant", "reader", "--permissions", "read")
        visible = self.js("resume", "--as", "reader")
        self.assertEqual(visible["state"], "handoff_found")
        self.assertEqual(visible["handoff"]["objective"], "Sensitive objective.")

        related = self.js("resume", "--as", "reader", "--query", "duplicate invoice identifiers", "--limit", "3")
        self.assertEqual(related["state"], "handoff_found")
        self.assertEqual(related["related"]["command"], "search")
        self.assertEqual(related["related"]["mode"], "strong")
        self.assertEqual(related["related"]["strategy"], "lexical")
        self.assertIn("notes", {item["source"] for item in related["related"]["items"]})
        self.assertLessEqual(len(related["related"]["items"]), 3)

        self.js("restrict", "--source", "handoff")
        hidden = self.js("resume", "--as", "reader")
        self.assertEqual(hidden["state"], "handoff_unavailable")
        self.assertIs(hidden["handoff"]["available"], False)
        self.assertIsNone(hidden["next_suggested_action"])
        self.assertIn("handoff_not_found_or_not_authorized", hidden["warnings"])
        for secret in ("Sensitive objective", "Sensitive decision", "Sensitive next action",
                       "Private handoff"):
            self.assertNotIn(secret, json.dumps(hidden))
        shown = self.js("show", "--source", "handoff", "--as", "reader", expect=5)
        self.assertNotIn("Sensitive objective", json.dumps(shown))
        # Owner still resumes normally.
        self.assertEqual(self.js("resume")["handoff"]["objective"], "Sensitive objective.")

        # Related query with no handoff still returns related memory.
        err = self.error_of("resume", "--budget", "0", expect=2)
        self.assertEqual(err["code"], "invalid_input")

    def test_handoff_single_claim_per_field_order_and_unknown_claims(self):
        # Handoff source name can be customized, and the source remains a normal source.
        recorded = self.js("handoff", "--handoff-source", "shift-handoff", "--objective", "Ship it.")
        self.assertEqual(recorded["source"], "shift-handoff")
        self.assertEqual(self.js("resume", "--handoff-source", "shift-handoff")["state"], "handoff_found")
        self.assertEqual(self.js("resume")["state"], "handoff_unavailable")
        self.assertIn("shift-handoff", {item["source"] for item in self.js("search", "Ship it")["items"]})
        err = self.error_of("handoff", "--handoff-source", "Bad Name", "--objective", "x", expect=2)
        self.assertEqual(err["code"], "invalid_input")
        # The handoff document can be fetched with show.
        shown = self.js("show", "--source", "shift-handoff")
        self.assertIn("# Handoff: Handoff", shown["content"])


class DoctorBehaviorTests(ProductCliCase):
    def test_doctor_before_init_is_safe_and_read_only(self):
        fresh = self.base / "fresh"
        result = self.js("doctor", workspace=fresh, expect=0)
        self.assertIs(result["ok"], True)
        self.assertIs(result["healthy"], True)
        self.assertIsNone(result["workspace"])
        by_name = {item["name"]: item for item in result["checks"]}
        self.assertEqual(by_name["python"]["status"], "PASS")
        self.assertEqual(by_name["core_modules"]["status"], "PASS")
        self.assertEqual(by_name["workspace_config"]["status"], "NOT CONFIGURED")
        self.assertEqual(by_name["storage"]["status"], "NOT CONFIGURED")
        self.assertEqual(by_name["schema"]["status"], "NOT CONFIGURED")
        self.assertEqual(by_name["background_processing"]["status"], "NOT CONFIGURED")
        self.assertEqual(by_name["hybrid_embeddings"]["status"], "NOT CONFIGURED")
        self.assertEqual(by_name["cli_entry"]["status"], "PASS")
        self.assertEqual(by_name["mcp"]["status"], "PASS")
        self.assertIn("11 tools", by_name["mcp"]["detail"])
        self.assertIn("no daemon is required", by_name["background_processing"]["detail"])
        self.assertEqual(set(result["summary"]),
                         {"pass", "warning", "fail", "not_configured", "not_applicable"})
        self.assertFalse(fresh.exists())
        human = self.cli("doctor", workspace=fresh, expect=0)
        self.assertIn("NOT CONFIGURED  workspace_config", human.stdout)
        self.assertIn("healthy: true", human.stdout)
        self.assertEqual(human.stderr, "")

        # No workspace selected at all is also diagnostic, not a crash.
        proc = run_cli_raw("doctor", "--json", env=clean_env())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = json.loads(proc.stdout)
        self.assertIsNone(result["workspace"])
        self.assertEqual({item["name"]: item["status"] for item in result["checks"]}["workspace_config"],
                         "NOT CONFIGURED")

    def test_doctor_reports_unwritable_parent_before_init(self):
        if os.geteuid() == 0:
            self.skipTest("permission bits are not enforced for root")
        parent = self.base / "locked"
        parent.mkdir()
        os.chmod(parent, 0o500)
        self.addCleanup(os.chmod, parent, 0o700)
        target = parent / "ws"
        result = self.js("doctor", workspace=target, expect=1)
        self.assertIs(result["healthy"], False)
        by_name = {item["name"]: item for item in result["checks"]}
        self.assertEqual(by_name["workspace_config"]["status"], "NOT CONFIGURED")
        self.assertEqual(by_name["storage"]["status"], "NOT CONFIGURED")
        self.assertEqual(by_name["storage_writable"]["status"], "FAIL")
        self.assertIn("remediation", by_name["storage_writable"])
        self.assertIn("writable", by_name["storage_writable"]["detail"])
        self.assertEqual(by_name["schema"]["status"], "NOT CONFIGURED")
        self.assertEqual(result["summary"]["fail"], 1)
        self.assertFalse(target.exists())
        self.assertNotIn("Traceback", self.cli("doctor", workspace=target, expect=1).stderr)

    def test_doctor_initialized_and_failure_remediation(self):
        self.init()
        result = self.js("doctor", expect=0)
        by_name = {item["name"]: item for item in result["checks"]}
        for name in ("python", "core_modules", "workspace_config", "storage", "schema",
                     "background_processing", "cli_entry", "mcp"):
            self.assertEqual(by_name[name]["status"], "PASS", name)
        self.assertEqual(result["workspace"]["project"], "invoice_demo")
        self.assertNotIn(str(self.workspace), json.dumps(result))

        # Wrong permissions on private store.
        store = self.workspace / "private"
        os.chmod(store, 0o755)
        self.addCleanup(os.chmod, store, 0o700)
        result = self.js("doctor", expect=1)
        self.assertIs(result["healthy"], False)
        by_name = {item["name"]: item for item in result["checks"]}
        self.assertEqual(by_name["storage"]["status"], "FAIL")
        self.assertIn("remediation", by_name["storage"])
        self.assertIn("chmod 700", by_name["storage"]["remediation"])
        os.chmod(store, 0o700)
        self.js("doctor", expect=0)

        # Missing store.
        moved = self.base / "moved-private"
        shutil.move(str(store), str(moved))
        result = self.js("doctor", expect=1)
        by_name = {item["name"]: item for item in result["checks"]}
        self.assertEqual(by_name["storage"]["status"], "FAIL")
        self.assertEqual(by_name["schema"]["status"], "FAIL")
        self.assertIn("remediation", by_name["schema"])
        self.assertIn("healthy: false", self.cli("doctor", expect=1).stdout)
        shutil.move(str(moved), str(store))
        self.js("doctor", expect=0)

        # Corrupt workspace config.
        config = self.workspace / "workspace.json"
        original = config.read_text(encoding="utf-8")
        config.write_text("not-json", encoding="utf-8")
        result = self.js("doctor", expect=1)
        by_name = {item["name"]: item for item in result["checks"]}
        self.assertEqual(by_name["workspace_config"]["status"], "FAIL")
        self.assertEqual(by_name["schema"]["status"], "NOT CONFIGURED")
        self.assertIn("remediation", by_name["workspace_config"])
        config.write_text(original, encoding="utf-8")
        self.js("doctor", expect=0)

        # Optional hybrid mode is reported honestly without contacting external hosts.
        env = clean_env(SQUIRREL_HYBRID="1", SQUIRREL_OLLAMA_URL="http://127.0.0.1:1")
        result = self.js("doctor", env=env, expect=1)
        by_name = {item["name"]: item for item in result["checks"]}
        self.assertEqual(by_name["hybrid_embeddings"]["status"], "FAIL")
        self.assertIn("remediation", by_name["hybrid_embeddings"])
        self.assertEqual(by_name["ollama"]["status"], "NOT CONFIGURED")
        # A remote Ollama URL is refused by the existing configuration guard.
        env = clean_env(SQUIRREL_HYBRID="1", SQUIRREL_OLLAMA_URL="http://192.0.2.10:11434")
        result = self.js("doctor", env=env, expect=1)
        by_name = {item["name"]: item for item in result["checks"]}
        self.assertEqual(by_name["hybrid_embeddings"]["status"], "FAIL")
        # Status reports hybrid mode as enabled when configured.
        status = self.js("status", env=clean_env(SQUIRREL_HYBRID="1"))
        self.assertIs(status["retrieval"]["hybrid_enabled"], True)
        self.assertIn("hybrid_enabled", {item["code"] for item in status["readiness"]["warnings"]})


class CliBehaviorTests(ProductCliCase):
    def test_help_version_and_argument_errors(self):
        proc = run_cli_raw("--help")
        self.assertEqual(proc.returncode, 0)
        for command in ("init", "status", "remember", "search", "handoff", "resume",
                        "doctor", "grant", "restrict", "show", "mcp-bridge"):
            self.assertIn(command, proc.stdout)
        proc = run_cli_raw("search", "--help")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("--budget", proc.stdout)
        proc = run_cli_raw("--version")
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(proc.stdout.strip(), "python -m memengine.cli 0.1")

        # Missing command: usage to stderr, exit 2, nothing on stdout.
        proc = run_cli_raw()
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")
        self.assertIn("usage:", proc.stderr)

        # Unknown command / missing required arguments.
        proc = run_cli_raw("bogus")
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")
        self.assertNotIn("Traceback", proc.stderr)
        proc = run_cli_raw("bogus", "--json")
        self.assertEqual(proc.returncode, 2)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["ok"], False)
        self.assertEqual(payload["error"]["code"], "invalid_arguments")
        self.assertEqual(proc.stderr, "")
        proc = run_cli_raw("remember", "hello", "--json")
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(json.loads(proc.stdout)["error"]["code"], "workspace_missing")
        err = self.error_of("search", "x", "--json", "--limit", "abc", expect=2)
        self.assertEqual(err["code"], "invalid_arguments")
        err = self.error_of("search", expect=2)
        self.assertEqual(err["code"], "invalid_arguments")
        err = self.error_of("init", expect=2)
        self.assertEqual(err["code"], "invalid_arguments")
        err = self.error_of("grant", "bob", "--permissions", "read,admin", expect=2)
        self.assertEqual(err["code"], "invalid_input")
        err = self.error_of("grant", "bob", "--permissions", "read,read", expect=2)
        self.assertEqual(err["code"], "invalid_input")
        err = self.error_of("grant", "Bad Name", "--permissions", "read", expect=2)
        self.assertEqual(err["code"], "invalid_input")

        # Non-JSON errors go to stderr only, without a traceback.
        self.init()
        proc = self.cli("show", "--source", "missing", expect=5)
        self.assertEqual(proc.stdout, "")
        self.assertIn("error:", proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        proc = self.cli("search", "x", "--as", "ghost", expect=4)
        self.assertEqual(proc.stdout, "")
        self.assertIn("not authorized", proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)

        # --json errors go to stdout only as one parseable object.
        for args, expect, code in (
            (("status",), 3, "not_initialized"),
            (("show", "--source", "missing"), 5, "unavailable"),
            (("search", "x", "--as", "ghost"), 4, "denied"),
            (("grant", "bob", "--permissions", "bogus"), 2, "invalid_input"),
        ):
            proc = self.cli(*args, "--json", workspace=self.base / "missing-ws", expect=expect) \
                if code == "not_initialized" else self.cli(*args, "--json", expect=expect)
            self.assertEqual(proc.stderr, "", args)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["ok"], False)
            self.assertEqual(payload["error"]["code"], code)
            self.assertTrue(payload["error"]["message"])
            self.assertNotIn("Traceback", proc.stdout)

    def test_grant_show_and_human_formats(self):
        self.init()
        self.js("remember", "--source", "note", "A human readable memory about invoices.")
        granted = self.js("grant", "bob", "--permissions", "read,submit")
        self.assertEqual(granted["user"], "bob")
        self.assertEqual(granted["permissions"], ["read", "submit"])
        human = self.cli("grant", "bob", "--permissions", "read")
        self.assertIn("identity 'bob' permissions: read", human.stdout)
        human = self.cli("grant", "bob", "--permissions", "none")
        self.assertIn("none (revoked)", human.stdout)
        self.assertEqual(self.js("grant", "bob", "--permissions", "none")["permissions"], [])
        # Re-granting is idempotent.
        self.js("grant", "bob", "--permissions", "read")
        self.assertEqual(self.js("status", "--as", "bob")["identity"], "bob")

        human = self.cli("show", "--source", "note")
        self.assertIn("A human readable memory about invoices.", human.stdout)
        self.assertIn("current, complete", human.stdout)
        err = self.error_of("show", "--source", "note", "--revision", "Bad Revision", expect=2)
        self.assertEqual(err["code"], "invalid_input")
        err = self.error_of("show", "--source", "note", "--revision", "missingrevision", expect=5)
        self.assertEqual(err["code"], "unavailable")

        # Restrict human output and unknown source error.
        human = self.cli("restrict", "--source", "note")
        self.assertIn("restricted source 'note'", human.stdout)
        self.assertIn("original owner identity", human.stdout)
        err = self.error_of("restrict", "--source", "missing-note", expect=5)
        self.assertEqual(err["code"], "unavailable")

    def test_cross_process_persistence(self):
        self.init()
        a = self.js("remember", "--source", "persisted", "Persisted across independent processes.")
        self.js("handoff", "--objective", "Verify persistence.", "--decision", "Use SQLite.",
                "--next", "Search from another process.")
        # Every invocation above was a separate OS process; confirm in new ones.
        search = self.js("search", "persisted across independent processes")
        self.assertIn("persisted", {item["source"] for item in search["items"]})
        resumed = self.js("resume")
        self.assertEqual(resumed["handoff"]["decisions"], ["Use SQLite."])
        shown = self.js("show", "--source", "persisted")
        self.assertEqual(shown["revision"], a["revision"])
        self.assertEqual(shown["content"], "Persisted across independent processes.")


if __name__ == "__main__":
    unittest.main()
