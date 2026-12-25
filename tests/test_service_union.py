"""Tests for Service-side union strategy, dense fallback on empty lexical, and compact cards."""
import os
import unittest
from unittest.mock import patch

from memengine.v2 import hybrid
from memengine.v2.context import cost
from tests import test_sprint


class ServiceUnionTests(unittest.TestCase):
    setUp = test_sprint.Sprint.setUp
    note = test_sprint.Sprint.note
    enable = test_sprint.Sprint.enable

    def test_union_preserves_atomic_linked_closure_and_visibility(self):
        self.enable()
        second, _ = self.note("checklist", "Checklist R9: use sum on tool output")
        self.note("plan", "CSV export plan: run keep_even. See checklist R9.", requires=[second])
        self.call("submit", source="secret", key="priv", parent=None, content="CSV secret")
        self.s.run_one()
        self.call("restrict", source="secret", version=1)
        res = self.search(query="spreadsheet", strategy="union", budget=1600)
        names = {it["source"] for it in res["items"]}
        self.assertIn("plan", names)
        self.assertIn("checklist", names)
        self.assertNotIn("secret", names)

    def test_union_dense_first_when_lexical_empty(self):
        self.enable()
        self.note("noise1", "unrelated memo one")
        self.note("target", "CSV export for older downloads")
        res = self.search(query="spreadsheet", strategy="union", budget=1600)
        self.assertEqual(res["items"][0]["source"], "target")

    def test_union_fallback_warning_on_provider_error(self):
        self.enable()
        self.note("sku", "SKU_729 exact hit")
        with patch.object(self.provider, "embed", side_effect=TimeoutError):
            res = self.search(query="SKU_729", strategy="union")
        self.assertIn("keyword_fallback", res["warnings"])
        self.assertEqual(res["items"][0]["source"], "sku")

    def test_compact_projection_reduces_card_cost_and_keeps_provenance(self):
        self.enable()
        for i in range(6):
            self.note(f"doc{i}", f"CSV export note {i}: run double then sum.")
        full = self.search(query="CSV", strategy="union", budget=650, compact=False)
        comp = self.search(query="CSV", strategy="union", budget=650, compact=True)
        self.assertGreaterEqual(len(comp["items"]), len(full["items"]))
        self.assertLessEqual(cost(dict(comp, remaining="000000")), 650)
        for item in comp["items"]:
            for required in ("source", "revision", "status", "text", "freshness"):
                self.assertIn(required, item)
            self.assertNotIn("agent", item)
            self.assertNotIn("user", item)

    def test_union_live_only_paraphrase_multi_source(self):
        # Multiple live sources with zero non-live tags: dense still recovers target.
        self.enable()
        for i in range(4):
            self.note(f"live_other_{i}", f"production schedule item {i}: unrelated task")
        self.note("live_target", "production CSV export instructions: run double then min")
        res = self.search(query="spreadsheet", strategy="union", conditions=["live"], budget=1600)
        self.assertEqual(res["items"][0]["source"], "live_target")


if __name__ == "__main__":
    unittest.main()
