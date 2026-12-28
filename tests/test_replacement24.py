"""Explicit-parent regressions for repository replacements."""
import json

from memengine.cli import authorized, load_workspace, open_service

from tests.product_helpers import ProductCliCase


class ExplicitParentReplacementTests(ProductCliCase):
    def setUp(self):
        super().setUp()
        self.init()
        self.path = self.inputs / "example.txt"

    def remember_args(self, content, strategy, commit, parent=None):
        self.path.write_text(content, encoding="utf-8")
        args = (
            "remember", "--source", "repo", "--kind", "repository",
            "--strategy", strategy, "--file", str(self.path), "--metadata",
            json.dumps({"path": self.path.name, "commit": commit * 40}),
        )
        return (*args, "--parent", parent) if parent else args

    @staticmethod
    def repository_content(value):
        return "".join(
            f"anchor {index:04d}\n{value} {index:04d}\n"
            for index in range(1100)
        )

    def test_invalid_current_parent_preserves_complete_head(self):
        original = self.repository_content("original")
        first = self.js(*self.remember_args(original, "lines", "a"))
        before = self.js("sources")["sources"]
        args = self.remember_args(
            self.repository_content("replacement"), "changes", "b", first["revision"]
        )
        proc = self.cli(*args, "--json", expect=None)
        with self.subTest("exit and error"):
            self.assertEqual(proc.returncode, 2, proc.stdout)
            self.assertEqual(json.loads(proc.stdout)["error"]["code"], "invalid_input")
        with self.subTest("head"):
            self.assertEqual(self.js("sources")["sources"], before)
            self.assertTrue(self.js("show", "--source", "repo")["content"] == original)

    def test_stale_oversized_parent_conflicts_after_valid_update(self):
        original = self.repository_content("original")
        first = self.js(*self.remember_args(original, "lines", "a"))
        replacement = original.replace("original 0000", "replacement 0000")
        args = self.remember_args(replacement, "changes", "b", first["revision"])
        second = self.js(*args)
        self.assertNotEqual(second["revision"], first["revision"])
        self.assertEqual(second["parent"], first["revision"])
        self.assertEqual(second["version"], 2)
        before = self.js("sources")["sources"]
        self.assertEqual(before[0]["revision"], second["revision"])
        self.assertEqual(before[0]["version"], 2)
        self.assertEqual(before[0]["processing"], "complete")

        stale = self.remember_args(
            self.repository_content("different"), "changes", "c", first["revision"]
        )
        proc = self.cli(*stale, "--json", expect=None)
        self.assertEqual(proc.returncode, 6, proc.stdout)
        self.assertEqual(json.loads(proc.stdout)["error"]["code"], "conflict")
        self.assertEqual(self.js("sources")["sources"], before)
        self.assertTrue(self.js("show", "--source", "repo")["content"] == replacement)

    def test_same_grant_retries_return_the_original_submission(self):
        original = "first line\nold line\nlast line\n"
        first = self.js(*self.remember_args(original, "lines", "a"))
        ws = load_workspace(self.workspace)
        with open_service(ws) as service:
            with authorized(service, ws, "owner", ["read", "submit"]) as token:
                params = dict(
                    source="repo", key="one-update", parent=first["revision"],
                    content="first line\nnew line\nlast line\n", kind="repository",
                    strategy="changes", metadata={"path": self.path.name, "commit": "b" * 40},
                )
                second = service.call(token, "submit", **params)
                self.assertEqual(service.call(token, "submit", **params), second)
        head, = self.js("sources")["sources"]
        self.assertEqual(head["revision"], second["revision"])
        self.assertEqual(head["version"], 2)

    def test_restricted_parent_is_unavailable_to_other_submitters(self):
        first = self.js(*self.remember_args(self.repository_content("original"), "lines", "a"))
        self.js("restrict", "--source", "repo")
        self.js("grant", "teammate", "--permissions", "read,submit")
        before = self.js("sources")["sources"]
        args = self.remember_args(
            self.repository_content("replacement"), "changes", "b", first["revision"]
        )
        error = self.error_of(*args, "--as", "teammate", expect=5)
        self.assertEqual(error["code"], "unavailable")
        self.assertEqual(self.js("sources")["sources"], before)
