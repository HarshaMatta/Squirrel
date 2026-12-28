"""CLI regressions for repository replacement."""
from __future__ import annotations

import json

from tests.product_helpers import ProductCliCase


class RepositoryReplacementTests(ProductCliCase):
    maxDiff = 1000

    def setUp(self):
        super().setUp()
        self.init()
        self.path = self.inputs / "sample.txt"

    def remember_args(self, strategy, commit, *, replace=False):
        args = (
            "remember", "--source", "repo", "--kind", "repository",
            "--strategy", strategy, "--file", str(self.path), "--metadata",
            json.dumps({"path": self.path.name, "commit": commit * 40}),
        )
        return (*args, "--replace") if replace else args

    def test_invalid_changes_preserve_complete_head(self):
        def repository_content(value):
            return "".join(
                f"anchor {index:04d}\n{value} {index:04d}\n"
                for index in range(1100)
            )

        original = repository_content("original")
        self.path.write_text(original, encoding="utf-8")
        first = self.js(*self.remember_args("lines", "a"))
        before = self.js("sources")["sources"]
        self.assertEqual(len(before), 1)
        self.assertEqual(before[0]["revision"], first["revision"])
        self.assertEqual(before[0]["version"], 1)
        self.assertEqual(before[0]["processing"], "complete")

        self.path.write_text(repository_content("replacement"), encoding="utf-8")
        proc = self.cli(*self.remember_args("changes", "b", replace=True), "--json", expect=None)
        with self.subTest("exit and error"):
            self.assertEqual(proc.returncode, 2, proc.stdout)
            self.assertEqual(json.loads(proc.stdout)["error"]["code"], "invalid_input")
        with self.subTest("catalog head"):
            self.assertEqual(self.js("sources")["sources"], before)
        with self.subTest("head content"):
            content = self.js("show", "--source", "repo")["content"]
            self.assertEqual(content, original, "show did not return the original body")

    def test_valid_changes_advance_complete_head(self):
        self.path.write_text("first line\nold line\nlast line\n", encoding="utf-8")
        first = self.js(*self.remember_args("lines", "a"))

        replacement = "first line\nnew line\nlast line\n"
        self.path.write_text(replacement, encoding="utf-8")
        second = self.js(*self.remember_args("changes", "b", replace=True))
        self.assertEqual(second["parent"], first["revision"])
        self.assertNotEqual(second["revision"], first["revision"])
        self.assertEqual(self.js("sources")["sources"], [{
            "source": "repo",
            "revision": second["revision"],
            "version": 2,
            "processing": "complete",
            "freshness": "current",
            "kind": "repository",
            "strategy": "changes",
            "restricted": False,
        }])
        self.assertEqual(self.js("show", "--source", "repo")["content"], replacement)
