"""Product tests for the source catalog API/command and CLI ingestion kinds.

These tests exercise both the public Service.visibility_sources API directly
and the `sources` / `remember --kind` CLI paths as fresh subprocesses.
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from memengine.v2.service import Service
from tests.product_helpers import ProductCliCase
from tests.test_m2 import grant

CANARY = "CANARY_SOURCE_LIST_PRIVATE_7529"
COMMIT = "a" * 40
SOURCE_FIELDS = {"source", "revision", "version", "processing", "freshness",
                 "kind", "strategy", "restricted"}


class VisibilitySourcesApiTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="sq-sources-api-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "store"
        self.s = self.enterContext(Service(self.root))
        self.ana = grant(self.s, "ana", "author")
        self.ben = grant(self.s, "ben", "reader", {"read"})
        self.s.set_rights("carol", "demo", "export", "team", {"submit"})
        self.carol = self.s.delegate("carol", "submitter", "demo", "export", "team", {"submit"})

    def submit(self, source="doc", key="one", content="Invoice identifiers are immutable.",
               kind="text", **kwargs):
        return self.s.call(self.ana, "submit", source=source, key=key, parent=None,
                           content=content, kind=kind, **kwargs)

    def drain(self):
        while self.s.run_one():
            pass

    def test_requires_read_is_read_only_and_returns_metadata_only(self):
        self.assertEqual(self.s.visibility_sources(self.ben), [])
        before = self.s.one("SELECT count(*) FROM audit")[0]
        for bad in ("fake-token", None, 123):
            with self.assertRaises(PermissionError):
                self.s.visibility_sources(bad)
        with self.assertRaises(PermissionError):
            self.s.visibility_sources(self.carol)
        self.assertEqual(self.s.one("SELECT count(*) FROM audit")[0], before)

        submitted = self.submit(content=f"Private body {CANARY} must not appear in metadata.")
        self.assertEqual(self.s.visibility_sources(self.ben)[0]["processing"], "pending")
        self.assertTrue(self.s.run_one())
        before = self.s.one("SELECT count(*) FROM audit")[0]
        for token in (self.ana, self.ben):
            rows = self.s.visibility_sources(token)
            self.assertEqual(len(rows), 1)
            self.assertEqual(set(rows[0]), SOURCE_FIELDS)
            self.assertEqual(rows[0], {
                "source": "doc",
                "revision": submitted["revision"],
                "version": 1,
                "processing": "complete",
                "freshness": "current",
                "kind": "text",
                "strategy": "whole",
                "restricted": False,
            })
            rendered = str(rows)
            self.assertNotIn(CANARY, rendered)
            self.assertNotIn("Invoice identifiers", rendered)
        self.assertEqual(self.s.one("SELECT count(*) FROM audit")[0], before)

    def test_visibility_order_metadata_states_and_restriction(self):
        zeta = self.submit(source="zeta", key="z", content="Zeta note.")
        alpha = self.submit(source="alpha", key="a", content="# Alpha\n\nAlpha note.\n",
                            kind="document")
        self.drain()
        rows = self.s.visibility_counts(self.ben)
        self.assertEqual(rows["visible"]["sources"], 2)
        listed = self.s.visibility_sources(self.ben)
        self.assertEqual([row["source"] for row in listed], ["alpha", "zeta"])
        self.assertEqual(listed[0]["kind"], "document")
        self.assertEqual(listed[0]["strategy"], "headings")
        self.assertEqual(listed[0]["revision"], alpha["revision"])
        self.assertEqual(listed[1]["revision"], zeta["revision"])
        self.assertTrue(all(row["freshness"] == "current" for row in listed))

        # Restriction hides a source from other identities while the owner sees its flag.
        self.s.call(self.ana, "restrict", source="alpha", version=1)
        owner = self.s.visibility_sources(self.ana)
        self.assertEqual([row["source"] for row in owner], ["alpha", "zeta"])
        self.assertIs(owner[0]["restricted"], True)
        self.assertEqual(owner[0]["version"], 2)
        self.assertEqual([row["source"] for row in self.s.visibility_sources(self.ben)], ["zeta"])

        # Private event sources are visible only to the submitting live grant.
        private = self.submit(
            source="conversation", key="c", kind="conversation",
            content=json.dumps({"turn": 0, "role": "user", "speaker": "ana",
                                "text": f"Owner-only note {CANARY}."}) + "\n")
        pending = {row["source"]: row for row in self.s.visibility_sources(self.ana)}
        self.assertEqual(pending["conversation"]["processing"], "pending")
        self.assertEqual(pending["conversation"]["freshness"], "incomplete")
        self.drain()
        owner = self.s.visibility_sources(self.ana)
        self.assertEqual([row["source"] for row in owner], ["alpha", "conversation", "zeta"])
        self.assertEqual(owner[1]["kind"], "conversation")
        self.assertNotIn(CANARY, str(owner))
        self.assertNotIn("conversation", str(self.s.visibility_sources(self.ben)))

        # Deleted tombstones disappear from the listing.
        self.s.call(self.ana, "delete", source="zeta", version=1)
        self.assertEqual([row["source"] for row in self.s.visibility_sources(self.ana)],
                         ["alpha", "conversation"])
        self.assertEqual(self.s.visibility_sources(self.ana)[1]["revision"], private["revision"])


class SourcesCliTests(ProductCliCase):
    def setUp(self):
        super().setUp()
        self.init()

    def test_help_status_empty_listing_and_validation(self):
        empty = self.js("sources")
        self.assertEqual(empty["command"], "sources")
        self.assertEqual(empty["identity"], "owner")
        self.assertEqual(empty["total"], 0)
        self.assertEqual(empty["returned"], 0)
        self.assertEqual(empty["offset"], 0)
        self.assertEqual(empty["limit"], 50)
        self.assertIs(empty["truncated"], False)
        self.assertEqual(empty["sources"], [])
        self.assertIn("sources", self.js("status")["capabilities"])
        self.assertIn("--limit", self.cli("sources", "--help").stdout)
        human = self.cli("sources")
        self.assertIn("no visible sources as owner", human.stdout)
        self.assertEqual(human.stderr, "")

        for args in (("sources", "--limit", "0"), ("sources", "--limit", "201"),
                     ("sources", "--offset", "-1")):
            err = self.error_of(*args, expect=2)
            self.assertEqual(err["code"], "invalid_input")
            self.assertEqual(self.js("status")["visible"]["sources"], 0)
        err = self.error_of("sources", "--as", "ghost", expect=4)
        self.assertEqual(err["code"], "denied")

    def test_sources_order_pagination_and_metadata(self):
        alpha = self.js("remember", "--source", "alpha", "Alpha note.")
        alpha2 = self.js("remember", "--source", "alpha", "--replace", "Alpha note updated.")
        doc = self.inputs / "middle.md"
        doc.write_text("# Middle\n\nMiddle document.\n", encoding="utf-8")
        middle = self.js("remember", "--source", "middle", "--file", str(doc), "--strategy", "fixed")
        zeta = self.js("remember", "--source", "zeta", "Zeta note.")

        page1 = self.js("sources", "--limit", "2", "--offset", "0")
        self.assertEqual(page1["total"], 3)
        self.assertEqual(page1["returned"], 2)
        self.assertEqual(page1["sources"], [
            {"source": "alpha", "revision": alpha2["revision"], "version": 2,
             "processing": "complete", "freshness": "current", "kind": "text",
             "strategy": "whole", "restricted": False},
            {"source": "middle", "revision": middle["revision"], "version": 1,
             "processing": "complete", "freshness": "current", "kind": "document",
             "strategy": "fixed", "restricted": False},
        ])
        self.assertIs(page1["truncated"], True)
        self.assertNotEqual(alpha["revision"], alpha2["revision"])
        self.assertNotEqual(middle["kind"], "text")

        page2 = self.js("sources", "--limit", "2", "--offset", "2")
        self.assertEqual([row["source"] for row in page2["sources"]], ["zeta"])
        self.assertEqual(page2["sources"][0]["revision"], zeta["revision"])
        self.assertEqual(page2["returned"], 1)
        self.assertIs(page2["truncated"], False)
        beyond = self.js("sources", "--offset", "4")
        self.assertEqual(beyond["sources"], [])
        self.assertEqual(beyond["total"], 3)
        self.assertIs(beyond["truncated"], False)
        self.assertIn("no sources at offset 4", self.cli("sources", "--offset", "4").stdout)

        human = self.cli("sources", "--limit", "2").stdout
        self.assertIn("visible sources 1-2 of 3 as owner", human)
        self.assertIn("alpha @", human)
        self.assertIn("text/whole, v2", human)
        self.assertIn("document/fixed", human)
        self.assertIn("more sources exist", human)
        self.assertNotIn("zeta", human)

    def test_sources_visibility_permissions_restriction_and_delete(self):
        self.js("remember", "--source", "shared-note", "Shared policy: identifiers are immutable.")
        self.js("remember", "--source", "private-vault", f"Owner-only terms. {CANARY}.")
        self.js("restrict", "--source", "private-vault")
        self.js("grant", "reader", "--permissions", "read")

        owner = self.js("sources")
        self.assertEqual(owner["total"], 2)
        by_name = {row["source"]: row for row in owner["sources"]}
        self.assertIs(by_name["private-vault"]["restricted"], True)
        self.assertEqual(by_name["private-vault"]["version"], 2)
        self.assertIs(by_name["shared-note"]["restricted"], False)
        owner_human = self.cli("sources").stdout
        self.assertIn("private-vault", owner_human)
        self.assertIn("restricted", owner_human)
        self.assertNotIn(CANARY, owner_human)

        reader = self.js("sources", "--as", "reader")
        self.assertEqual(reader["identity"], "reader")
        self.assertEqual([row["source"] for row in reader["sources"]], ["shared-note"])
        rendered = json.dumps(reader)
        self.assertNotIn("private-vault", rendered)
        self.assertNotIn(CANARY, rendered)

        self.js("grant", "reader", "--permissions", "none")
        self.assertEqual(self.error_of("sources", "--as", "reader", expect=4)["code"], "denied")

        self.js("delete", "--source", "shared-note", "--yes")
        self.assertEqual([row["source"] for row in self.js("sources")["sources"]],
                         ["private-vault"])

    def test_remember_supports_repository_and_ranges_kinds(self):
        repo_file = self.inputs / "sample.py"
        repo_file.write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
        metadata = json.dumps({"path": "sample.py", "commit": COMMIT})
        first = self.js("remember", "--source", "repo", "--kind", "repository",
                        "--file", str(repo_file), "--metadata", metadata)
        self.assertEqual(first["kind"], "repository")
        self.assertEqual(first["strategy"], "syntax")
        self.assertEqual(first["metadata"], {"path": "sample.py", "commit": COMMIT})
        self.assertEqual(first["processing"], "complete")

        repo_file.write_text("def add(a, b):\n    return a + b + 1\n", encoding="utf-8")
        second = self.js("remember", "--source", "repo", "--replace", "--kind", "repository",
                         "--strategy", "changes", "--file", str(repo_file),
                         "--metadata", metadata)
        self.assertEqual(second["version"], 2)
        self.assertEqual(second["strategy"], "changes")
        self.assertEqual(second["parent"], first["revision"])
        self.assertEqual(self.js("show", "--source", "repo")["content"], repo_file.read_text())

        ranges = self.js("remember", "--source", "ranges", "--kind", "ranges",
                         "--metadata", '{"ranges":[{"start":2,"end":5,"locator":"letters"}]}',
                         "éABC")
        self.assertEqual(ranges["kind"], "ranges")
        self.assertEqual(ranges["strategy"], "explicit")
        self.assertEqual(ranges["processing"], "complete")
        self.assertEqual(self.js("show", "--source", "ranges")["content"], "éABC")

        listed = self.js("sources")
        by_name = {row["source"]: row for row in listed["sources"]}
        self.assertEqual(by_name["repo"]["kind"], "repository")
        self.assertEqual(by_name["repo"]["strategy"], "changes")
        self.assertEqual(by_name["ranges"]["kind"], "ranges")
        self.assertEqual(by_name["ranges"]["strategy"], "explicit")
        found = self.js("search", "return a + b + 1", "--source", "repo")
        self.assertEqual(found["status"], "context")
        self.assertTrue(found["items"])

    def test_remember_rejects_bad_kind_metadata_and_content_without_writing(self):
        path = self.inputs / "data.txt"
        path.write_text("data", encoding="utf-8")
        oversized = json.dumps({"path": "x.py", "commit": COMMIT, "pad": "x" * 70000})
        cases = [
            ("--kind", "conversation", "--file", str(path)),
            ("--kind", "activity", "--file", str(path)),
            ("--kind", "bogus", "text"),
            ("--kind", "text", "--metadata", '{"path": "x.py"}', "text"),
            ("--kind", "document", "--strategy", "turns", "text"),
            ("--kind", "repository", "--strategy", "headings", "--file", str(path),
             "--metadata", json.dumps({"path": "data.txt", "commit": COMMIT})),
            ("--kind", "repository", "--file", str(path), "--metadata", '{"path": "data.txt"}'),
            ("--kind", "repository", "--file", str(path), "--metadata", "[]"),
            ("--kind", "repository", "--file", str(path), "--metadata", "{broken"),
            ("--kind", "repository", "--file", str(path), "--metadata", oversized),
            ("--kind", "ranges", "--metadata", '{"ranges":[{"start":1,"end":99,"locator":"bad"}]}',
             "text"),
            ("--kind", "ranges", "--metadata", '{"ranges":[{"start":0,"end":4,"locator":"dup"},'
             '{"start":0,"end":4,"locator":"dup"}]}', "text"),
        ]
        for args in cases:
            err = self.error_of("remember", *args, expect=2)
            self.assertIn(err["code"], ("invalid_input", "invalid_arguments"), args)
            self.assertNotIn("Traceback", err["message"])
        self.assertEqual(self.js("status")["visible"]["sources"], 0)
        self.assertEqual(self.js("sources")["total"], 0)


if __name__ == "__main__":
    unittest.main()
