"""Tests for residual audit fixes, metrics instrumentation, and readiness evaluation."""
import os
import unittest
from unittest.mock import patch

from memengine.v2 import context, guard, hybrid, readiness
from memengine.v2.records import digest
from tests import test_m4, test_sprint


class ResidualAuditTests(unittest.TestCase):
    setUp = test_sprint.Sprint.setUp
    note = test_sprint.Sprint.note
    enable = test_sprint.Sprint.enable

    def test_ollama_config_loopback_and_remote_auth(self):
        with patch.dict(os.environ, {}, clear=True):
            cfg = hybrid.ollama_config()
            self.assertEqual((cfg["scheme"], cfg["host"], cfg["port"]), ("http", "127.0.0.1", 11434))
            self.assertNotIn("Authorization", cfg["headers"])

        with patch.dict(os.environ, {"SQUIRREL_OLLAMA_URL": "https://ollama.example.com:8443/proxy"}):
            with self.assertRaises(ValueError):
                hybrid.ollama_config()

        with patch.dict(os.environ, {
            "SQUIRREL_OLLAMA_URL": "https://ollama.example.com/proxy/",
            "SQUIRREL_OLLAMA_ALLOW_REMOTE": "1",
            "SQUIRREL_OLLAMA_TOKEN": "super-secret-token",
        }):
            cfg = hybrid.ollama_config()
            self.assertEqual((cfg["scheme"], cfg["host"], cfg["port"], cfg["base_path"]),
                             ("https", "ollama.example.com", 443, "/proxy"))
            self.assertEqual(cfg["headers"]["Authorization"], "Bearer super-secret-token")

        with patch.dict(os.environ, {"SQUIRREL_OLLAMA_URL": "http://user:pass@127.0.0.1:11434"}):
            with self.assertRaises(ValueError):
                hybrid.ollama_config()

        for host in ("localhost", "127.0.0.1", "[::1]"):
            with patch.dict(os.environ, {"SQUIRREL_OLLAMA_URL": f"http://{host}:11434"}):
                self.assertEqual(hybrid.ollama_config()["scheme"], "http")

    def test_search_fails_loudly_if_service_lock_already_held(self):
        self.enable()
        self.note("doc", "CSV export")
        with self.s.changed:
            with self.assertRaises(RuntimeError):
                self.s.call(self.b, "search", query="CSV", strategy="rerank")

    def test_hybrid_merge_limit_parameterized(self):
        self.enable()
        for i in range(12):
            self.note(f"doc{i:02d}", f"CSV export item {i}")
        items = {f"k{i}": context.Item(dict(
            source=f"doc{i:02d}", revision="r1", processing="complete",
            freshness="current", status="source", locator="whole", text=f"CSV export {i}"
        )) for i in range(12)}
        scores, _, route = self.s.hybrid.search(digest(self.b.encode()), "spreadsheet", items, strategy="union", limit=12)
        self.assertEqual(route, "hybrid")
        self.assertEqual(len(scores), 12)

        res = self.search(query="CSV", strategy="rerank", budget=3000, hybrid_limit=12)
        self.assertEqual(len(res["items"]), 12)
        with self.assertRaises(ValueError):
            self.search(query="CSV", hybrid_limit=0)
        with self.assertRaises(ValueError):
            self.search(query="CSV", hybrid_limit=65)

    def test_guard_exact_executed_sizing_and_malformed_record_resilience(self):
        claim, _ = self.note("permit", "ship")
        op = "op_" + ("sizing_" * 25)
        c = guard.LocalClient(self.s, self.b, {op: {"required": [claim]}})
        seen_payloads = []
        orig_count = guard.count

        def spy_count(payload):
            seen_payloads.append(payload)
            return orig_count(payload)

        with patch.object(guard, "count", side_effect=spy_count):
            full = c.attempt(op, source="permit", budget=1600)
        self.assertTrue(full["executed"])
        self.assertTrue(any('"executed":true' in p for p in seen_payloads))
        exact_true_cost = orig_count(context.encode(full))
        bounded = c.attempt(op, source="permit", budget=exact_true_cost - 1)
        self.assertEqual(bounded["decision"], "clarify")
        self.assertEqual(bounded["reason_codes"], ["budget"])
        self.assertFalse(bounded["executed"])

        # Malformed internal Item card missing keys returns missing_support rather than KeyError.
        rule = guard.Rule.parse({"required": ["c1"]})
        bad_items = {"c1": context.Item({"id": "c1", "freshness": "current"}, {"revision": "r1"})}
        self.assertEqual(guard.readiness(rule, bad_items, {"c1"})[:2], ("abstain", "missing_support"))

    def test_service_and_ollama_metrics_preserve_wire_and_budgets(self):
        self.enable()
        self.note("doc", "CSV export")
        tags = {"models": [{"name": hybrid.MODEL, "digest": hybrid.PIN}]}
        provider = hybrid.Ollama()
        self.s.hybrid = hybrid.Index(provider)
        with patch.object(provider, "request", side_effect=[
            tags,
            {"embeddings": [[1.0] * 768, [1.0] * 768], "prompt_eval_count": 9},
            tags,
        ]):
            res = self.search(query="spreadsheet", strategy="union", budget=650)
        self.assertNotIn("metrics", res)
        self.assertEqual(test_m4.units(res) + int(res["remaining"]), 650)
        self.assertEqual(self.s.metrics["search_calls"], 1)
        self.assertEqual(self.s.metrics["assembly_calls"], 1)
        self.assertGreater(self.s.metrics["search_ns"], 0)
        self.assertGreaterEqual(self.s.metrics["assembly_ns"], 0)
        self.assertEqual(provider.metrics["embedding_tokens"], 9)
        self.assertIn("embed_ms", provider.metrics)


class ReadinessTests(unittest.TestCase):
    setUp = test_sprint.Sprint.setUp
    note = test_sprint.Sprint.note
    enable = test_sprint.Sprint.enable

    def test_readiness_missing_and_private_sources_identical_abstain(self):
        self.call("submit", source="secret", key="priv", parent=None,
                  content="CANARY_SECRET_TEXT: run double.")
        self.s.run_one()
        self.call("restrict", source="secret", version=1)

        missing = self.s.call(self.b, "readiness", source="no_such_source")
        private = self.s.call(self.b, "readiness", source="secret")
        self.assertEqual(missing, private)
        self.assertEqual(missing["version"], "1.0")
        self.assertEqual(missing["decision"], "abstain")
        self.assertEqual(missing["reason_codes"], ["missing_support"])
        self.assertEqual(missing["missing"], ["supporting_evidence"])
        self.assertNotIn("secret", repr(private))
        self.assertNotIn("CANARY_SECRET_TEXT", repr(private))

        by_query = self.s.call(self.b, "readiness", query="CANARY_SECRET_TEXT", strategy="bm25")
        self.assertEqual(by_query, missing)

    def test_readiness_ready_conflict_approval_scope_and_freshness(self):
        self.enable()
        observed_locked = []
        orig_embed = self.provider.embed

        def check_unlocked(inputs):
            observed_locked.append(self.s.changed._is_owned())
            return orig_embed(inputs)

        self.provider.embed = check_unlocked

        # 1. Ready path (and lock is NOT held during hybrid.search).
        self.note("live_plan", "Live plan: CSV export ready.")
        ready = self.s.call(self.b, "readiness", query="spreadsheet", strategy="union", conditions=["live"])
        self.assertEqual(observed_locked, [False])
        self.assertEqual(ready, {
            "version": "1.0",
            "decision": "ready",
            "reason_codes": ["verified"],
            "missing": [],
            "question": "",
        })

        # 2. Approval clarify (action-level granularity).
        self.note("deploy_plan", "Live plan: needs separate approval to run deploy.")
        blocked = self.s.call(self.b, "readiness", source="deploy_plan", action="deploy")
        self.assertEqual(blocked["decision"], "clarify")
        self.assertEqual(blocked["reason_codes"], ["missing_approval"])
        self.assertEqual(blocked["missing"], ["deploy_plan"])
        self.assertIn("deploy_plan", blocked["question"])
        self.assertEqual(
            self.s._readiness(digest(self.b.encode()), source="deploy_plan", operation="deploy"),
            blocked,
        )
        ok_status = self.s.call(self.b, "readiness", source="deploy_plan", action="status")
        self.assertEqual(ok_status["decision"], "ready")

        # 3. Conflict clarify citing visible conflicting sources.
        c1, _ = self.note("guide_a", "CSV export via A")
        self.note("guide_b", "CSV export via B", conflicts=[c1])
        conf = self.s.call(self.b, "readiness", query="CSV export", strategy="bm25", budget=1600)
        self.assertEqual(conf["decision"], "clarify")
        self.assertEqual(conf["reason_codes"], ["conflict"])
        self.assertTrue(set(conf["missing"]).issubset({"guide_a", "guide_b"}))
        self.assertTrue(any(src in conf["question"] for src in conf["missing"]))

        # 4. Scope clarify citing mixed visible source.
        self.note("mixed_plan", "Training only: ship slow. Live plan: ship fast.")
        scoped = self.s.call(self.b, "readiness", source="mixed_plan", conditions=["live"])
        self.assertEqual(scoped["decision"], "clarify")
        self.assertEqual(scoped["reason_codes"], ["scope"])
        self.assertEqual(scoped["missing"], ["mixed_plan"])
        self.assertIn("mixed_plan", scoped["question"])

        # 5. Refresh support clarify for incomplete/failed dependency.
        pend = self.call("submit", source="pending_doc", key="pend", parent=None, content="pending checklist")
        prog = self.s.call(self.b, "readiness", source="pending_doc", mode="progressive")
        self.assertEqual(prog["decision"], "clarify")
        self.assertEqual(prog["reason_codes"], ["refresh_support"])
        self.assertEqual(prog["missing"], ["pending_doc"])
        self.assertIn("pending_doc", prog["question"])

        # Failed job under mode="strong" triggers refresh_support immediately without waiting.
        self.s.db.execute("UPDATE jobs SET state='failed' WHERE id=?", (pend["job"],))
        strong_fail = self.s.call(self.b, "readiness", source="pending_doc", mode="strong")
        self.assertEqual(strong_fail["decision"], "clarify")
        self.assertEqual(strong_fail["reason_codes"], ["refresh_support"])
        self.assertEqual(strong_fail["missing"], ["pending_doc"])

    def test_readiness_requires_query_or_source_and_enforces_auth(self):
        with self.assertRaises(ValueError):
            self.call("readiness")
        self.s.revoke(self.b)
        with self.assertRaises(PermissionError):
            self.s.call(self.b, "readiness", query="anything")
        self.assertEqual(readiness.deny_response()["decision"], "deny")


if __name__ == "__main__":
    unittest.main()
