"""Unit and boundary tests for Sprint 21c integrated opt-in decomposition & A-D configs."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from memengine.v2 import approvals, decompose, hybrid
from memengine.v2.context import Item
from memengine.v2.service import Service


class _FakeProvider:
    dimension = 2

    def __init__(self, fail_on_substring: str | None = None):
        self.calls: list[list[str]] = []
        self.fail_on_substring = fail_on_substring

    def identity(self) -> str:
        return "fake-v1"

    def embed(self, inputs: list[str]) -> list[list[float]]:
        self.calls.append(list(inputs))
        if self.fail_on_substring and any(self.fail_on_substring in x for x in inputs):
            raise OSError("simulated embed failure")
        out = []
        for text in inputs:
            low = text.casefold()
            if "retention" in low or "backup" in low:
                out.append([1.0, 0.05])
            elif "krm-5582" in low or "bucket" in low:
                out.append([0.05, 1.0])
            else:
                out.append([0.5, 0.5])
        return out


def _make_item(key: str, text: str, *, source: str | None = None, rev: str = "r1") -> Item:
    src = source or key
    return Item(
        card={"source": src, "revision": rev, "freshness": "current", "status": "source", "text": text, "locator": "L1"},
        evidence=None,
    )


class DecomposeIntegrationTests(unittest.TestCase):
    def test_split_query_bounds_and_passthrough(self):
        # Single-clause unchanged.
        q1 = "What is the backup retention duration?"
        self.assertEqual(decompose.split_query(q1), (q1,))
        # Too-short second clause unchanged.
        q2 = "What is the backup retention duration and which bucket?"
        self.assertEqual(decompose.split_query(q2), (q2,))
        # Valid compound splits into at most 2 sub-queries.
        q3 = "What is the backup retention duration and which bucket uses code KRM-5582?"
        self.assertEqual(
            decompose.split_query(q3),
            ("What is the backup retention duration", "which bucket uses code KRM-5582"),
        )
        # Multi-semicolon bounded to MAX_SUBQUERIES == 2.
        q4 = "alpha beta gamma delta; epsilon zeta eta theta; iota kappa lambda mu"
        self.assertEqual(len(decompose.split_query(q4)), decompose.MAX_SUBQUERIES)

    def test_interleave_deduplicates_and_respects_limit(self):
        streams = [["a", "b", "c"], ["b", "d", "a", "e"]]
        self.assertEqual(decompose.interleave_streams(streams, limit=4), ["a", "b", "c", "d"])
        self.assertEqual(decompose.interleave_streams(streams, limit=2), ["a", "b"])

    def test_single_clause_does_zero_extra_embeds(self):
        items = {"k1": _make_item("k1", "backup retention is three weeks")}
        p_off = _FakeProvider()
        p_on = _FakeProvider()
        i_off = hybrid.Index(p_off, fusion="interleave", decompose=False)
        i_on = hybrid.Index(p_on, fusion="interleave", decompose=True)
        q = "What is the backup retention duration?"
        s_off, _, r_off = i_off.search("a", q, items, strategy="union", limit=8)
        s_on, _, r_on = i_on.search("a", q, items, strategy="union", limit=8)
        self.assertEqual(s_off, s_on)
        self.assertEqual(r_off, r_on)
        self.assertEqual(len(p_off.calls), len(p_on.calls))

    def test_doc_embeddings_borrowed_across_subqueries(self):
        items = {
            "d1": _make_item("d1", "backup retention duration is three weeks"),
            "d2": _make_item("d2", "archive bucket uses code KRM-5582"),
            "d3": _make_item("d3", "unrelated office supplies inventory"),
        }
        p = _FakeProvider()
        idx = hybrid.Index(p, fusion="rrf", decompose=True)
        q = "What is the backup retention duration and which bucket uses code KRM-5582?"
        scores, pending, route = idx.search("actor", q, items, strategy="union", limit=2)
        self.assertEqual(route, "hybrid")
        self.assertEqual(len(scores), 2)
        self.assertEqual(set(scores), {"d1", "d2"})
        doc_inputs = [t for batch in p.calls for t in batch if t.startswith("search_document: ")]
        q_inputs = [t for batch in p.calls for t in batch if t.startswith("search_query: ")]
        self.assertEqual(len(doc_inputs), 3)  # each doc embedded exactly once
        self.assertEqual(len(q_inputs), 2)    # exactly 2 sub-query embeds
        self.assertEqual(len(pending), 3)

    def test_borrowed_keys_not_republished(self):
        items = {
            "d1": _make_item("d1", "backup retention duration is three weeks"),
            "d2": _make_item("d2", "archive bucket uses code KRM-5582"),
        }
        p = _FakeProvider()
        idx = hybrid.Index(p, fusion="rrf", decompose=True)
        # First call returns pending keys without publishing.
        _, first_pending, _ = idx.search("actor", "backup retention duration", items, strategy="union", limit=2)
        q = "What is the backup retention duration and which bucket uses code KRM-5582?"
        _, second_pending, _ = idx.search("actor", q, items, strategy="union", limit=2, _borrowed=first_pending)
        self.assertEqual(second_pending, {})

    def test_fallback_route_propagated_on_subquery_error(self):
        items = {
            "d1": _make_item("d1", "backup retention duration is three weeks"),
            "d2": _make_item("d2", "archive bucket uses code KRM-5582"),
        }
        p = _FakeProvider(fail_on_substring="KRM-5582")
        idx = hybrid.Index(p, fusion="rrf", decompose=True)
        q = "What is the backup retention duration and which bucket uses code KRM-5582?"
        scores, _, route = idx.search("actor", q, items, strategy="union", limit=8)
        self.assertEqual(route, "keyword_fallback")
        self.assertIn("d1", scores)
        self.assertIn("d2", scores)

    def test_four_configs_and_validation(self):
        items = {
            "d1": _make_item("d1", "backup retention duration is three weeks"),
            "d2": _make_item("d2", "archive bucket uses code KRM-5582"),
        }
        configs = [
            ("interleave", False),
            ("interleave", True),
            ("rrf", False),
            ("rrf", True),
        ]
        for fusion, decomp in configs:
            idx = hybrid.Index(_FakeProvider(), fusion=fusion, decompose=decomp)
            scores, _, route = idx.search(
                "actor",
                "What is the backup retention duration and which bucket uses code KRM-5582?",
                items,
                strategy="union",
                limit=8,
            )
            self.assertEqual(route, "hybrid")
            self.assertEqual(set(scores), {"d1", "d2"})
        with self.assertRaises(ValueError):
            hybrid.Index(_FakeProvider(), fusion="bogus")
        with self.assertRaises(ValueError):
            hybrid.Index(_FakeProvider(), decompose="yes")  # type: ignore[arg-type]

    def test_rerank_does_not_decompose(self):
        items = {
            "d1": _make_item("d1", "backup retention duration is three weeks"),
            "d2": _make_item("d2", "archive bucket uses code KRM-5582"),
        }
        p = _FakeProvider()
        idx = hybrid.Index(p, fusion="rrf", decompose=True)
        q = "What is the backup retention duration and which bucket uses code KRM-5582?"
        idx.search("actor", q, items, strategy="rerank", limit=8)
        q_inputs = [t for batch in p.calls for t in batch if t.startswith("search_query: ")]
        self.assertEqual(len(q_inputs), 1)

    def test_service_permission_budget_and_invalidation(self):
        canary = "CANARY_SECRET_S21C_9911"
        with tempfile.TemporaryDirectory(dir="/private/tmp") as tmp, patch.dict(
            os.environ, {"SQUIRREL_HYBRID": "1", "SQUIRREL_HYBRID_FUSION": "rrf", "SQUIRREL_HYBRID_DECOMPOSE": "1"}
        ):
            with Service(Path(tmp) / "db", approval_extractor=approvals.Extractor("deterministic")) as svc:
                svc.hybrid = hybrid.Index(_FakeProvider())
                pub, priv = ("ws", "pub", "p"), ("ws", "priv", "p")
                svc.set_rights("wp", *pub, {"submit", "read"})
                svc.set_rights("r", *pub, {"read"})
                svc.set_rights("wv", *priv, {"submit", "read"})
                wp = svc.delegate("wp", "wp", *pub, {"submit", "read"})
                rd = svc.delegate("r", "r", *pub, {"read"})
                wv = svc.delegate("wv", "wv", *priv, {"submit", "read"})
                r1 = svc.call(wp, "submit", key="k1", source="src_ret", parent=None, content="backup retention duration is three weeks")
                assert svc.run_one()
                svc.call(wp, "submit", key="k2", source="src_bkt", parent=None, content="archive bucket uses code KRM-5582")
                assert svc.run_one()
                svc.call(wv, "submit", key="k3", source="src_priv", parent=None, content=f"backup retention secret {canary}")
                assert svc.run_one()

                q = "What is the backup retention duration and which bucket uses code KRM-5582?"
                rep = svc.call(rd, "search", query=q, mode="strong", strategy="union", budget=180, hybrid_limit=8, compact=True)
                self.assertNotIn(canary, repr(rep))
                self.assertNotIn(canary, repr(list(svc.hybrid.cache)))
                self.assertLessEqual(len(repr(rep["items"])), 2000)
                # Verify source attribution intact.
                sources = {item.get("source") for item in rep["items"] if item.get("source")}
                self.assertTrue(sources <= {"src_ret", "src_bkt"})
                # Revision invalidation drops old revision from cache.
                svc.call(wp, "submit", key="k1_v2", source="src_ret", parent=r1["revision"], content="backup retention duration is four weeks")
                assert svc.run_one()
                self.assertFalse(any(k[5] == r1["revision"] for k in svc.hybrid.cache))


if __name__ == "__main__":
    unittest.main()
