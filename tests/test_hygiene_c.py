"""Targeted regression tests for Candidate C hygiene fixes (hygiene-18-11)."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from candidate import LookupIndex, _request, search
from lookup import parse_request
from memengine.v2 import hybrid
from memengine.v2.context import Item
from memengine.v2.service import Service
from scoped import scoped_order


class _FlakyProvider:
    dimension = 3

    def __init__(self, fail_on=()):
        self.fail_on = set(fail_on)
        self.calls = 0

    def identity(self):
        return "flaky-test"

    def embed(self, inputs):
        self.calls += 1
        if self.calls in self.fail_on:
            raise OSError("simulated embedding outage")
        return [[1.0, 0.0, 0.0] for _ in inputs]


class HygieneCFixesTest(unittest.TestCase):
    def test_parse_request_single_pass_and_duplicates(self):
        key, data = parse_request('{"sku":"AB-12","region":"us-east-1"}')
        self.assertEqual(key, "ab-12")
        self.assertEqual(data["region"], "us-east-1")
        self.assertEqual(parse_request('{"sku":"AB-1","sku":"AB-2"}'), (None, None))
        self.assertEqual(parse_request('["AB-1"]'), (None, None))

    def test_scoped_order_supports_hyphen_and_digit_scopes(self):
        entries = {
            0: SimpleNamespace(searchable="ab-12 us-west-2 prod-1"),
            1: SimpleNamespace(searchable="ab-12 us-east-1 prod-2"),
            2: SimpleNamespace(searchable="ab-12 prod-2"),
        }
        before = {0: 1.0, 1: 0.5, 2: 0.25}
        req = '{"sku":"AB-12","region":"us-east-1","environment":"prod-2"}'
        order = list(scoped_order(before, entries, req))
        self.assertEqual(order[0], 1)
        self.assertEqual(order[1], 2)
        self.assertEqual(order[2], 0)
        # Non-scope duplicate IDs must still trip the ambiguity guard.
        self.assertEqual(parse_request('{"sku":"AB-12","alt":"XY-99"}')[0], None)
        # Scope-only fields never produce a synthetic lookup identifier.
        self.assertEqual(parse_request('{"region":"us-1","environment":"prod-2"}')[0], None)

    def test_candidates_signature_handles_missing_evidence(self):
        item = Item(
            card={
                "source": "s1",
                "revision": "r1",
                "status": "source",
                "freshness": "current",
                "detail": "expand_for_full_excerpt",
                "text": "fallback summary",
            },
            evidence=None,
        )
        pool = hybrid.candidates({"k1": item})
        self.assertIn("k1", pool)

    def test_cache_is_lru_not_fifo(self):
        provider = _FlakyProvider()
        index = hybrid.Index(provider)
        # Touch k0 so it moves to the MRU end before inserting a 2049th entry.
        item0 = Item(
            card={"source": "s0", "revision": "r0", "status": "source", "freshness": "current", "text": "hot"},
            evidence=None,
        )
        from memengine.v2.records import digest
        hot_key_real = ("actor", "flaky-test", 3, "nomic-v1", "s0", "r0", "k0", digest(b"hot"))
        index.cache.clear()
        index.publish({hot_key_real: (1.0, 0.0, 0.0)}, "hybrid")
        for i in range(1, 2048):
            index.publish({("actor", "flaky-test", 3, "nomic-v1", f"s{i}", f"r{i}", f"k{i}", f"d{i}"): (1.0, 0.0, 0.0)}, "hybrid")
        index.search("actor", "hot", {"k0": item0}, strategy="union")
        index.publish({("actor", "flaky-test", 3, "nomic-v1", "snew", "rnew", "knew", "dnew"): (1.0, 0.0, 0.0)}, "hybrid")
        self.assertIn(hot_key_real, index.cache)
        self.assertNotIn(("actor", "flaky-test", 3, "nomic-v1", "s1", "r1", "k1", "d1"), index.cache)

    def test_lookup_index_keyword_fallback_and_borrowed_signature(self):
        with tempfile.TemporaryDirectory(dir="/private/tmp") as tmp, patch.dict(os.environ, {"SQUIRREL_HYBRID": "1"}):
            with Service(Path(tmp) / "db") as svc:
                provider = _FlakyProvider(fail_on={1})
                svc.hybrid = LookupIndex(provider)
                scope = ("sp", "tasks", "rules")
                svc.set_rights("reader", *scope, {"read", "submit"})
                tok = svc.delegate("reader", "client", *scope, {"read", "submit"})
                svc.call(tok, "submit", source="cat", key="k1", parent=None, content="warehouse ab-12 us-east-1")
                self.assertTrue(svc.run_one())
                req = '{"sku":"ab-12","region":"us-east-1"}'
                # Direct service.call degrades cleanly with keyword_fallback warning.
                token = _request.set(("warehouse ab-12", "warehouse", req, "M"))
                try:
                    direct_reply = svc.call(tok, "search", query="warehouse ab-12", mode="strong", strategy="union", budget=3400, hybrid_limit=8, compact=True)
                finally:
                    _request.reset(token)
                self.assertIn("keyword_fallback", direct_reply.get("warnings", []))
                # candidate.search still enforces strict failure on keyword_fallback.
                provider2 = _FlakyProvider(fail_on={1})
                svc.hybrid = LookupIndex(provider2)
                with self.assertRaises(RuntimeError):
                    search(svc, tok, "warehouse", req, mode="M")
                # Second-query failure in mode="M" returns keyword_fallback cleanly without crashing RPC.
                provider3 = _FlakyProvider(fail_on={2})
                svc.hybrid = LookupIndex(provider3)
                token = _request.set(("warehouse ab-12", "warehouse", req, "M"))
                try:
                    second_fail = svc.call(tok, "search", query="warehouse ab-12", mode="strong", strategy="union", budget=3400, hybrid_limit=8, compact=True)
                finally:
                    _request.reset(token)
                self.assertIn("keyword_fallback", second_fail.get("warnings", []))
                # _borrowed kwarg is accepted on LookupIndex.search.
                item = Item(card={"source": "cat", "revision": "r", "status": "source", "freshness": "current", "text": "x"})
                scores, _, route = LookupIndex(_FlakyProvider()).search("actor", "x", {"u": item}, strategy="union", _borrowed={})
                self.assertEqual(route, "hybrid")
                self.assertIn("u", scores)


if __name__ == "__main__":
    unittest.main()
