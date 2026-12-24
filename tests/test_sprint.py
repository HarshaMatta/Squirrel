"""Development fixtures only. No local model needed."""
import os
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from tests import test_m4
from memengine.v2 import hybrid
from memengine.v2.service import FreshnessUnavailable


class Fake:
    def __init__(self):
        self.docs = []
        self.tag = "dev"

    def identity(self):
        return self.tag

    def embed(self, inputs):
        self.docs.extend(x for x in inputs if x.startswith("search_document: "))
        return [[1, 0] if "spreadsheet" in x or "CSV" in x else [0, 1] for x in inputs]


class Sprint(unittest.TestCase):
    setUp = test_m4.ContextTests.setUp
    note = test_m4.ContextTests.note

    def enable(self):
        self.enterContext(patch.dict(os.environ, SQUIRREL_HYBRID="1"))
        self.provider = Fake()
        self.s.hybrid = hybrid.Index(self.provider)

    def find(self, query="spreadsheet", **args):
        return self.search(query=query, strategy="rerank", **args)

    def test_paraphrase_and_identifier(self):
        self.note("old", "CSV export")
        self.note("sku", "SKU_729")
        with patch.dict(os.environ, SQUIRREL_HYBRID="0"):
            self.assertFalse(self.find()["items"])
        self.enable()
        items = self.find("spreadsheet SKU_729", budget=1500)["items"]
        self.assertEqual([i["source"] for i in items], ["sku", "old"])
        self.assertEqual(len(self.provider.docs), 2)
        self.find()
        self.assertEqual(len(self.provider.docs), 2)

    def test_degraded_budget(self):
        self.enable()
        self.note("item", "CSV export")
        for bad in ([[0, 0]], [[float("nan")]], [[1], [1, 2]], [], [[1, 2], [0, 0]]):
            with patch.object(self.provider, "embed", return_value=bad):
                result = self.find("CSV")
                self.assertIn("keyword_fallback", result["warnings"])
                self.assertEqual(test_m4.units(result) + int(result["remaining"]), 400)
        with patch.object(self.provider, "embed", side_effect=TimeoutError):
            self.assertIn("keyword_fallback", self.find("CSV")["warnings"])

    def test_cache_scope_and_drift(self):
        self.enable()
        self.note("data", "CSV export")
        self.find()
        self.call("search", query="spreadsheet", strategy="rerank")
        self.assertEqual(len(self.provider.docs), 2)
        self.provider.tag = "different"
        self.assertIn("keyword_fallback", self.find("CSV")["warnings"])

    def test_unlocked_and_revalidated(self):
        for action in ("edit", "revoke"):
            self.enable()
            _, rev = self.note(action, "CSV export")
            entered, resume = threading.Event(), threading.Event()
            embed = self.provider.embed

            def slow(inputs):
                entered.set()
                self.assertTrue(resume.wait(4))
                return embed(inputs)

            self.provider.embed = slow
            with ThreadPoolExecutor(2) as pool:
                pending = pool.submit(self.find)
                self.assertTrue(entered.wait(2))
                try:
                    if action == "edit":
                        pool.submit(self.call, "submit", source=action, key="replace",
                                    parent=rev, kind="document", content="new").result(2)
                    else:
                        pool.submit(self.s.revoke, self.b).result(2)
                finally:
                    resume.set()
                with self.assertRaises(FreshnessUnavailable if action == "edit" else PermissionError):
                    pending.result()
            self.assertFalse(self.s.hybrid.cache)

    def test_scope_and_dependencies(self):
        self.enable()
        rule, _ = self.note("scope", "Training only", conditions=["training"])
        self.note("pos", "CSV allowed", requires=[rule])
        self.note("neg", "CSV forbidden")
        reply = self.find(budget=1600)
        self.assertIn("check_conditions", reply["warnings"])
        self.assertEqual({c["source"] for c in reply["items"]}, {"scope", "pos", "neg"})
        self.call("restrict", source="scope", version=1)
        self.assertEqual([c["source"] for c in self.find()["items"]], ["neg"])

    def test_expansion(self):
        self.enable()
        self.call("submit", source="manual", key="manual", parent=None, content="a " * 110+"CSV")
        self.s.run_one()
        r = self.find(budget=1500)
        ref = r["items"][0]["ref"]
        self.assertTrue(self.expand(session=r["session"], ref=ref)["evidence"]["content"].endswith("CSV"))

    def test_long_exact_duplicate_cannot_bypass_group(self):
        self.enable()
        approval, _ = self.note("approval", "review " * 120)
        self.note("rule", "CSV export " * 80, requires=[approval])
        result = self.find("CSV", budget=360)
        self.assertFalse(any(c["source"] == "rule" for c in result["items"]))

    def test_stable_merge_and_refill(self):
        self.assertEqual(list(hybrid.merge("abcdefgh", "abcijklm")), list("abcdefgh")[:3]+list("idjek"))
        self.assertEqual(list(hybrid.merge("123456789", [])), list("12345678"))

    def test_fallback_does_not_suppress_exact_match(self):
        self.enable()
        self.note("sku", "SKU_729")
        with patch.object(self.provider, "embed", side_effect=TimeoutError):
            result = self.find("SKU_729")
        self.assertEqual(result["items"][0]["source"], "sku")
        self.assertEqual(result["warnings"], ["keyword_fallback"])

    def test_purge_on_restriction_and_revocation(self):
        self.enable()
        self.note("item", "CSV export")
        self.find()
        self.assertTrue(self.s.hybrid.cache)
        self.call("restrict", source="item", version=1)
        self.assertFalse(self.s.hybrid.cache)
        self.call("search", query="CSV", strategy="rerank")
        self.assertTrue(self.s.hybrid.cache)
        self.s.revoke(self.a)
        self.assertFalse(self.s.hybrid.cache)

    def test_multibatch_and_failed_second_batch(self):
        self.enable()
        for i in range(33):
            self.note(f"record{i}", f"CSV {i}")
        embed = self.provider.embed
        with patch.object(self.provider, "embed", side_effect=[embed(["test"]*32), TimeoutError()]):
            self.assertIn("keyword_fallback", self.find("CSV")["warnings"])
        self.assertFalse(self.s.hybrid.cache)
        self.find("CSV")
        self.assertEqual(len(self.s.hybrid.cache), 33)

    def test_local_provider_rejects_truncation(self):
        self.enable()
        self.note("doc", "CSV record")
        provider = hybrid.Ollama()
        self.s.hybrid = hybrid.Index(provider)
        tags = {"models": [{"name": hybrid.MODEL, "digest": hybrid.PIN}]}
        with patch.object(provider, "request", side_effect=[tags, ValueError("too long")]) as request:
            result = self.find("CSV")
            self.assertFalse(request.call_args.args[1]["truncate"])
        self.assertEqual(result["warnings"], ["keyword_fallback"])
