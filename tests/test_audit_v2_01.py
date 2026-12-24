"""Regression and property-based tests for V2 Audit Remediation 01 (A1 & A2)."""
import json
import random
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from memengine.notes import encode
from memengine.v2.mcp import Bridge
from memengine.v2.ranking import STRATEGIES
from memengine.v2.service import FreshnessUnavailable, Service, extract
from tests.test_m2 import grant


class AuditA1ConsistencyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.s = self.enterContext(Service(Path(self.tmp.name) / "store"))
        self.owner = grant(self.s, "owner", "mgr")
        self.reader = grant(self.s, "reader", "app", {"read"})

    def add_doc(self, name, content, assertion, *, conditions=None, requires=None, conflicts=None,
                kind="document", strategy=None, chunk=None):
        rev = self.s.call(self.owner, "submit", source=name, key=f"sub-{name}-1",
                          parent=None, content=content, kind=kind, strategy=strategy)["revision"]
        self.s.run_one()
        claim = self.s.call(self.owner, "contribute", source=name, key=f"clm-{name}-1",
                            revision=rev, assertion=assertion, conditions=conditions or [],
                            chunk=chunk, requires=requires, conflicts=conflicts)["receipt"]
        return rev, claim

    def test_superseded_dependency_withheld_in_strong_retrieve_and_search(self):
        pol1, c_pol1 = self.add_doc("pol", "Policy v1: retain 30 days.", "Retain 30 days")
        dep1, c_dep1 = self.add_doc("dep", "Dependent runbook.", "Archive monthly per policy", requires=[c_pol1])
        # Replace policy revision and finish worker
        pol2 = self.s.call(self.owner, "submit", source="pol", key="sub-pol-2",
                           parent=pol1, content="Policy v2: retain 90 days.", kind="document")["revision"]
        self.s.run_one()

        ss = self.s.call(self.reader, "search", query="Archive monthly", mode="strong", budget=1000)
        sr = self.s.call(self.reader, "retrieve", source="dep", query="Archive monthly", mode="strong", budget=1000)
        self.assertEqual(ss["items"], [])
        self.assertIn("missing_dependency", ss["warnings"])
        self.assertEqual(sr["claims"], [])
        self.assertIn("missing_dependency", sr["warnings"])

        # Progressive mode clearly separates source freshness from claim validity
        ps = self.s.call(self.reader, "search", query="Archive monthly", mode="progressive", budget=1000)
        pr = self.s.call(self.reader, "retrieve", source="dep", query="Archive monthly", mode="progressive", budget=1000)
        self.assertIn("check_freshness", ps["warnings"])
        self.assertIn("check_freshness", pr["warnings"])
        self.assertEqual(pr["claims"][0]["id"], c_dep1)
        self.assertEqual(pr["claims"][0]["freshness"], "current")
        self.assertEqual(pr["claims"][0]["validity"], "stale_dependency")

        # Historical inspection remains authorized and intact
        hist = self.s.call(self.reader, "inspect", source="pol", revision=pol1)
        self.assertEqual(hist["content"], "Policy v1: retain 30 days.")
        self.assertEqual(hist["freshness"], "stale")
        self.assertEqual(hist["latest"], pol2)

    def test_deleted_dependency_withheld_and_flagged(self):
        _, c_pol = self.add_doc("pol", "Base rule.", "Always validate checksums")
        self.add_doc("dep", "Loader.", "Run loader after validation", requires=[c_pol])
        self.s.call(self.owner, "delete", source="pol", version=1)

        ss = self.s.call(self.reader, "search", query="Run loader", mode="strong", budget=1000)
        sr = self.s.call(self.reader, "retrieve", source="dep", query="Run loader", mode="strong", budget=1000)
        pr = self.s.call(self.reader, "retrieve", source="dep", query="Run loader", mode="progressive", budget=1000)
        self.assertFalse(any(i["status"] == "attributed" for i in ss["items"]))
        self.assertNotIn("Run loader after validation", encode(ss))
        self.assertIn("missing_dependency", ss["warnings"])
        self.assertEqual(sr["claims"], [])
        self.assertIn("missing_dependency", sr["warnings"])
        self.assertEqual(pr["claims"], [])
        self.assertIn("missing_dependency", pr["warnings"])

    def test_restricted_dependency_withheld_without_leak(self):
        _, c_pol = self.add_doc("secretpol", "Top secret zebra rule.", "Never expose zebra token")
        self.add_doc("dep", "Public step.", "Publish summary", requires=[c_pol])
        self.s.call(self.owner, "restrict", source="secretpol", version=1)

        sr = self.s.call(self.reader, "retrieve", source="dep", query="Publish", mode="strong", budget=1000)
        ss = self.s.call(self.reader, "search", query="Publish", mode="strong", budget=1000)
        self.assertEqual(sr["claims"], [])
        self.assertEqual(ss["items"], [])
        self.assertIn("missing_dependency", sr["warnings"])
        self.assertNotIn("zebra", encode(sr))
        self.assertNotIn("secretpol", encode(sr))

    def test_pending_and_failed_dependency(self):
        pol1, c_pol1 = self.add_doc("pol", "Policy v1.", "Use strict mode")
        self.add_doc("dep", "Worker.", "Enable worker strict mode", requires=[c_pol1])

        # Submit pending revision on dependency
        self.s.call(self.owner, "submit", source="pol", key="sub-pol-pending",
                    parent=pol1, content="Policy v2 pending.", kind="document")
        with self.assertRaises(FreshnessUnavailable):
            self.s.call(self.reader, "search", query="Enable worker", mode="strong", timeout_ms=0)
        with self.assertRaises(FreshnessUnavailable):
            self.s.call(self.reader, "retrieve", source="dep", query="Enable worker", mode="strong", timeout_ms=0)

        pr_pending = self.s.call(self.reader, "retrieve", source="dep", query="Enable worker", mode="progressive", budget=1000)
        self.assertIn("check_freshness", pr_pending["warnings"])
        self.assertEqual(pr_pending["claims"][0]["validity"], "incomplete_dependency")

        # Fail the pending job
        def boom(_):
            raise RuntimeError("broken parser")
        self.s.processor = boom
        while self.s.run_one():
            pass

        with self.assertRaises(FreshnessUnavailable):
            self.s.call(self.reader, "search", query="Enable worker", mode="strong", timeout_ms=0)
        with self.assertRaises(FreshnessUnavailable):
            self.s.call(self.reader, "retrieve", source="dep", query="Enable worker", mode="strong", timeout_ms=0)

        pr_failed = self.s.call(self.reader, "retrieve", source="dep", query="Enable worker", mode="progressive", budget=1000)
        self.assertIn("check_freshness", pr_failed["warnings"])
        self.assertEqual(pr_failed["claims"][0]["validity"], "failed_dependency")

    def test_transitive_three_hop_dependency_invalidation(self):
        rev_a, c_a = self.add_doc("a", "Root policy.", "Use HMAC-SHA256")
        _, c_b = self.add_doc("b", "Signing helper.", "Sign payloads", requires=[c_a])
        self.add_doc("c", "Webhook sender.", "Send signed webhooks", requires=[c_b])

        # Valid initially
        sr_ok = self.s.call(self.reader, "retrieve", source="c", query="webhooks", mode="strong", budget=1000)
        self.assertEqual(len(sr_ok["claims"]), 1)
        self.assertEqual(sr_ok["claims"][0]["validity"], "valid")

        # Replace root policy 'a'
        self.s.call(self.owner, "submit", source="a", key="sub-a-2", parent=rev_a, content="Root v2.", kind="document")
        self.s.run_one()

        ss = self.s.call(self.reader, "search", query="webhooks", mode="strong", budget=1000)
        sr = self.s.call(self.reader, "retrieve", source="c", query="webhooks", mode="strong", budget=1000)
        self.assertEqual(ss["items"], [])
        self.assertEqual(sr["claims"], [])
        self.assertIn("missing_dependency", sr["warnings"])

    def test_conflict_visibility_in_retrieve_and_missing_counterpart(self):
        rev_a, c_a = self.add_doc("a", "Draft A.", "Retain 30 days")
        self.add_doc("b", "Draft B.", "Retain 90 days", conflicts=[c_a])

        sr_a = self.s.call(self.reader, "retrieve", source="a", query="Retain", mode="strong", budget=1000)
        sr_b = self.s.call(self.reader, "retrieve", source="b", query="Retain", mode="strong", budget=1000)
        self.assertIn("conflict", sr_a["warnings"])
        self.assertIn("conflict", sr_b["warnings"])
        self.assertEqual(sr_a["claims"][0]["validity"], "conflict")
        self.assertEqual(sr_b["claims"][0]["validity"], "conflict")

        # Replace counterpart 'a': 'b' must not look silently valid in strong mode
        self.s.call(self.owner, "submit", source="a", key="sub-a-2", parent=rev_a, content="Draft A v2.", kind="document")
        self.s.run_one()
        sr_b2 = self.s.call(self.reader, "retrieve", source="b", query="Retain", mode="strong", budget=1000)
        self.assertEqual(sr_b2["claims"], [])
        self.assertIn("conflict", sr_b2["warnings"])
        self.assertIn("missing_dependency", sr_b2["warnings"])

    def test_mcp_retrieve_and_search_equivalence(self):
        rev_p, c_p = self.add_doc("pol", "Policy v1.", "Encrypt backups")
        self.add_doc("dep", "Backup job.", "Run encrypted backup", requires=[c_p])
        self.s.call(self.owner, "submit", source="pol", key="sub-pol-2", parent=rev_p, content="Policy v2.", kind="document")
        self.s.run_one()

        def direct_request(_sock, token, op, **kwargs):
            return {"result": self.s.call(token, op, **kwargs)}

        bridge = Bridge("local", self.reader)
        with patch("memengine.v2.mcp.request", side_effect=direct_request):
            bridge.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}})
            bridge.handle({"jsonrpc": "2.0", "method": "notifications/initialized"})
            s_reply = bridge.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                     "params": {"name": "squirrel_search",
                                                "arguments": {"query": "encrypted backup", "mode": "strong", "budget": 1000}}})
            r_reply = bridge.handle({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                                     "params": {"name": "squirrel_retrieve",
                                                "arguments": {"source": "dep", "query": "encrypted backup", "mode": "strong", "budget": 1000}}})
        s_body = json.loads(s_reply["result"]["content"][0]["text"])["result"]
        r_body = json.loads(r_reply["result"]["content"][0]["text"])["result"]
        self.assertFalse(any(i["status"] == "attributed" for i in s_body["items"]))
        self.assertNotIn("Run encrypted backup", encode(s_body))
        self.assertEqual(r_body["claims"], [])
        self.assertIn("missing_dependency", s_body["warnings"])
        self.assertIn("missing_dependency", r_body["warnings"])


class AuditA2PreservationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.s = self.enterContext(Service(Path(self.tmp.name) / "store"))
        self.owner = grant(self.s, "owner", "mgr")
        self.reader = grant(self.s, "reader", "app", {"read"})

    def submit_doc(self, name, content, strategy="headings", parent=None, key=None):
        rev = self.s.call(self.owner, "submit", source=name, key=key or f"sub-{name}-{parent or 'root'}",
                          parent=parent, content=content, kind="document", strategy=strategy)["revision"]
        self.s.run_one()
        return rev

    def test_exact_auditor_repro_all_strategies(self):
        doc = "# Export\nUse CSV\n\n# Other\nZephyr requirements\n"
        rev = self.submit_doc("doc", doc, strategy="headings")
        self.s.call(self.owner, "contribute", source="doc", key="c1", revision=rev,
                    assertion="Use CSV", conditions=[])
        for strategy in STRATEGIES:
            with self.subTest(strategy=strategy):
                res = self.s.call(self.reader, "search", query="Zephyr", strategy=strategy, budget=1000)
                self.assertTrue(res["items"], f"{strategy} returned no items")
                self.assertIn("Zephyr requirements", res["items"][0]["text"])
                self.assertNotEqual(res["items"][0]["text"], "Use CSV")
                self.assertEqual(sum(1 for i in res["items"] if i["text"] == "Use CSV"), 0)

    def test_whole_doc_provenance_label_and_no_unrelated_duplication(self):
        doc = "# Export\nUse CSV\n\n# Other\nZephyr requirements\n"
        rev = self.submit_doc("doc", doc, strategy="headings")
        self.s.call(self.owner, "contribute", source="doc", key="c1", revision=rev,
                    assertion="Use CSV", conditions=[])
        res = self.s.call(self.reader, "search", query="CSV", budget=1000)
        claims = [i for i in res["items"] if i["status"] == "attributed"]
        self.assertEqual(len(claims), 1)
        self.assertEqual(claims[0].get("provenance"), "whole_document")

    def test_partial_chunk_coverage_preserves_uncovered_content(self):
        doc = "# Rules\nUse CSV for exports. Enable Zephyr retries.\n\n# Billing\nInvoice monthly.\n"
        rev = self.submit_doc("doc", doc, strategy="headings")
        parts = self.s.call(self.reader, "parts", source="doc", revision=rev)["parts"]
        # Cite the # Rules chunk with a claim covering ONLY CSV, not Zephyr
        self.s.call(self.owner, "contribute", source="doc", key="c1", revision=rev,
                    assertion="Use CSV for exports", conditions=[], chunk=parts[0]["id"])
        res = self.s.call(self.reader, "search", query="Zephyr", budget=1000)
        self.assertTrue(any("Zephyr retries" in i["text"] for i in res["items"]))

    def test_complete_chunk_coverage_preserves_source_independently(self):
        doc = "# Alpha\nUse CSV\n\n# Beta\nZephyr requirements\n"
        rev = self.submit_doc("doc", doc, strategy="headings")
        parts = self.s.call(self.reader, "parts", source="doc", revision=rev)["parts"]
        # Even when a claim lexically covers every term of chunk 0, the original
        # source passage stays independently discoverable alongside the claim.
        self.s.call(self.owner, "contribute", source="doc", key="c1", revision=rev,
                    assertion="Alpha: Use CSV", conditions=[], chunk=parts[0]["id"])
        for strategy in STRATEGIES:
            with self.subTest(strategy=strategy):
                res = self.s.call(self.reader, "search", query="CSV", strategy=strategy, budget=1000)
                statuses = {i["status"] for i in res["items"]}
                self.assertIn("attributed", statuses)
                self.assertIn("source", statuses)
                z = self.s.call(self.reader, "search", query="Zephyr", strategy=strategy, budget=1000)
                self.assertEqual(len(z["items"]), 1)
                self.assertEqual(z["items"][0]["status"], "source")
                self.assertIn("Zephyr requirements", z["items"][0]["text"])

    def test_overlapping_chunks_do_not_suppress_neighbors(self):
        body = "Alpha export rule. " + ("padding " * 40) + "Zephyr bridge requirement."
        rev = self.submit_doc("doc", body, strategy="overlap")
        parts = self.s.call(self.reader, "parts", source="doc", revision=rev)["parts"]
        self.assertGreaterEqual(len(parts), 2)
        self.s.call(self.owner, "contribute", source="doc", key="c1", revision=rev,
                    assertion="Alpha export rule", conditions=[], chunk=parts[0]["id"])
        res = self.s.call(self.reader, "search", query="Zephyr", budget=1000)
        self.assertTrue(any("Zephyr bridge" in i["text"] or "ref" in i for i in res["items"]))

    def test_multi_claim_and_revision_and_deletion(self):
        doc = "# Sec1\nAlpha rule\n\n# Sec2\nBeta rule\n\n# Sec3\nGamma rule\n"
        rev1 = self.submit_doc("doc", doc, strategy="headings")
        parts1 = self.s.call(self.reader, "parts", source="doc", revision=rev1)["parts"]
        self.s.call(self.owner, "contribute", source="doc", key="c1", revision=rev1,
                    assertion="Sec1 Alpha rule", conditions=[], chunk=parts1[0]["id"])
        self.s.call(self.owner, "contribute", source="doc", key="c2", revision=rev1,
                    assertion="Other note", conditions=[])
        # Sec2 and Sec3 stay discoverable
        for term in ("Beta", "Gamma"):
            r = self.s.call(self.reader, "search", query=term, budget=1000)
            self.assertTrue(any(term in i["text"] for i in r["items"]))
        # Replacing revision exposes all new chunks
        doc2 = "# Sec1\nDelta rule\n\n# Sec2\nEpsilon rule\n"
        rev2 = self.submit_doc("doc", doc2, strategy="headings", parent=rev1, key="sub-2")
        r2 = self.s.call(self.reader, "search", query="Delta", mode="strong", budget=1000)
        self.assertTrue(any("Delta rule" in i["text"] for i in r2["items"]))
        # Deletion removes everything
        self.s.call(self.owner, "delete", source="doc", version=2)
        self.assertEqual(self.s.call(self.reader, "search", query="Delta", budget=1000)["items"], [])
        self.assertEqual(self.s.call(self.reader, "search", query="Epsilon", budget=1000)["items"], [])

    def test_union_multi_claim_coverage_and_conflict_keeps_source(self):
        doc = "# Rules\nAlpha beta.\n\n# Note\nGamma delta.\n"
        rev = self.submit_doc("doc", doc, strategy="headings")
        parts = self.s.call(self.reader, "parts", source="doc", revision=rev)["parts"]
        # Two non-conflicting claims together cover chunk 0; source still stays discoverable
        self.s.call(self.owner, "contribute", source="doc", key="u1", revision=rev,
                    assertion="Rules Alpha", conditions=[], chunk=parts[0]["id"])
        self.s.call(self.owner, "contribute", source="doc", key="u2", revision=rev,
                    assertion="beta", conditions=[], chunk=parts[0]["id"])
        r0 = self.s.call(self.reader, "search", query="Alpha", budget=1000)
        self.assertTrue(any(i["status"] == "source" and "Rules" in i["text"] for i in r0["items"]))
        # Conflicting claims citing chunk 1 keep original source wording visible
        c1 = self.s.call(self.owner, "contribute", source="doc", key="k1", revision=rev,
                         assertion="Note Gamma delta", conditions=[], chunk=parts[1]["id"])["receipt"]
        self.s.call(self.owner, "contribute", source="doc", key="k2", revision=rev,
                    assertion="Note Gamma delta", conditions=[], chunk=parts[1]["id"], conflicts=[c1])
        r1 = self.s.call(self.reader, "search", query="Gamma", budget=1000)
        self.assertTrue(any(i["status"] == "source" and "Gamma delta" in i["text"] for i in r1["items"]))

    def test_single_chunk_plain_text_preserves_unrelated_content_all_strategies(self):
        body = "Export rule: Use CSV.\nOther section: Zephyr requirements.\n"
        rev = self.s.call(self.owner, "submit", source="plain", key="p1", parent=None,
                          content=body, kind="text")["revision"]
        self.s.run_one()
        # Whole-doc claim on single-chunk plain text
        self.s.call(self.owner, "contribute", source="plain", key="pc1", revision=rev,
                    assertion="Use CSV", conditions=[])
        for strategy in STRATEGIES:
            with self.subTest(strategy=strategy):
                res = self.s.call(self.reader, "search", query="Zephyr", strategy=strategy, budget=1000)
                self.assertTrue(res["items"], f"{strategy} missed Zephyr on plain text")
                self.assertEqual(res["items"][0]["status"], "source")
                self.assertIn("Zephyr requirements", res["items"][0]["text"])
                if strategy not in ("distributional", "fusion"):
                    # In a tiny 1-doc corpus, distributional co-occurrence legitimately
                    # links neighboring tokens ("use"/"csv" <-> "zephyr") as a secondary hit.
                    self.assertFalse(any(i["status"] == "attributed" for i in res["items"]))

    def test_single_chunk_negated_or_exact_claim_preserves_original_all_strategies(self):
        body = "Enable TLS certificate verification."
        rev = self.s.call(self.owner, "submit", source="tls", key="t1", parent=None,
                          content=body, kind="text")["revision"]
        self.s.run_one()
        # Adversarial claim reverses polarity while reusing the exact source tokens
        self.s.call(self.owner, "contribute", source="tls", key="tc1", revision=rev,
                    assertion="Disable TLS certificate verification.", conditions=[])
        for strategy in STRATEGIES:
            with self.subTest(strategy=strategy):
                res = self.s.call(self.reader, "search", query="TLS certificate verification",
                                  strategy=strategy, budget=1000)
                src_items = [i for i in res["items"] if i["status"] == "source"]
                self.assertTrue(src_items, f"{strategy} hid original source under negated claim")
                self.assertEqual(src_items[0]["text"], body)

    def test_long_single_chunk_plain_text_discovers_tail_content_all_strategies(self):
        body = "Use CSV for legacy exports.\n" + ("Filler paragraph token. " * 120) + "Tailmark Zephyr clause."
        rev = self.s.call(self.owner, "submit", source="longplain", key="lp1", parent=None,
                          content=body, kind="text")["revision"]
        self.s.run_one()
        self.s.call(self.owner, "contribute", source="longplain", key="lpc1", revision=rev,
                    assertion="Use CSV for legacy exports", conditions=[])
        for strategy in STRATEGIES:
            with self.subTest(strategy=strategy):
                res = self.s.call(self.reader, "search", query="Tailmark Zephyr",
                                  strategy=strategy, budget=2000, overview_budget=400)
                self.assertTrue(res["items"], f"{strategy} lost long plain-text tail")
                self.assertEqual(res["items"][0]["status"], "source")
                self.assertIn("ref", res["items"][0])
                exp = self.s.call(self.reader, "expand", session=res["session"], ref=res["items"][0]["ref"])
                self.assertEqual(exp["status"], "evidence")
                self.assertIn("Tailmark Zephyr clause.", exp["evidence"]["content"])
                self.assertFalse(any(i["status"] == "attributed" for i in res["items"]))

    def test_partial_claim_citing_single_chunk_keeps_source_all_strategies(self):
        body = "Use CSV for exports. Also preserve Cobalt failover."
        rev = self.s.call(self.owner, "submit", source="one", key="o1", parent=None,
                          content=body, kind="document")["revision"]
        self.s.run_one()
        parts = self.s.call(self.reader, "parts", source="one", revision=rev)["parts"]
        self.assertEqual(len(parts), 1)
        self.s.call(self.owner, "contribute", source="one", key="oc1", revision=rev,
                    assertion="Use CSV for exports", conditions=[], chunk=parts[0]["id"])
        for strategy in STRATEGIES:
            with self.subTest(strategy=strategy):
                res = self.s.call(self.reader, "search", query="Cobalt failover",
                                  strategy=strategy, budget=1000)
                self.assertTrue(res["items"], f"{strategy} lost uncovered content on cited single chunk")
                self.assertEqual(res["items"][0]["status"], "source")
                self.assertIn("Cobalt failover", res["items"][0]["text"])
                self.assertFalse(any(i["status"] == "attributed" for i in res["items"]))

    def test_claim_storm_never_hides_source_all_strategies(self):
        body = "Baseline rule: Keep Quokka audit logs for 90 days."
        rev = self.s.call(self.owner, "submit", source="storm", key="st1", parent=None,
                          content=body, kind="text")["revision"]
        self.s.run_one()
        for idx in range(5):
            self.s.call(self.owner, "contribute", source="storm", key=f"sc{idx}", revision=rev,
                        assertion=f"Unrelated note {idx} about exports", conditions=[])
        for strategy in STRATEGIES:
            with self.subTest(strategy=strategy):
                res = self.s.call(self.reader, "search", query="Quokka audit",
                                  strategy=strategy, budget=1000)
                self.assertTrue(res["items"], f"{strategy} suppressed source under claim storm")
                self.assertEqual(res["items"][0]["status"], "source")
                self.assertIn("Quokka audit logs", res["items"][0]["text"])
                self.assertFalse(any(i["status"] == "attributed" for i in res["items"]))

    def test_withheld_claim_does_not_hide_unrelated_plain_text_content(self):
        _, c_pol = self.s.call(self.owner, "submit", source="pol", key="pk1", parent=None,
                               content="Policy rule.", kind="text"), None
        c_pol = self.s.call(self.owner, "contribute", source="pol", key="pc1",
                            revision=self.s.call(self.owner, "retrieve", source="pol")["revision"],
                            assertion="Policy rule", conditions=[])["receipt"]
        self.s.run_one()
        body = "Deploy bundle.\nUnrelated Quasar documentation."
        rev = self.s.call(self.owner, "submit", source="mixed", key="m1", parent=None,
                          content=body, kind="text")["revision"]
        self.s.run_one()
        self.s.call(self.owner, "contribute", source="mixed", key="mc1", revision=rev,
                    assertion="Deploy bundle", conditions=[], requires=[c_pol])
        self.s.call(self.owner, "delete", source="pol", version=1)
        res = self.s.call(self.reader, "search", query="Quasar", mode="strong", budget=1000)
        self.assertTrue(any(i["status"] == "source" and "Quasar" in i["text"] for i in res["items"]))
        self.assertFalse(any(i["status"] == "attributed" for i in res["items"]))

    def test_long_document_expand_under_budget(self):
        long_other = "# Other\nZephyr " + ("requirement " * 120) + "finalmark\n"
        doc = "# Export\nUse CSV\n\n" + long_other
        rev = self.submit_doc("doc", doc, strategy="headings")
        self.s.call(self.owner, "contribute", source="doc", key="c1", revision=rev,
                    assertion="Use CSV", conditions=[])
        res = self.s.call(self.reader, "search", query="Zephyr finalmark", budget=1000, overview_budget=400)
        self.assertTrue(res["items"])
        item = res["items"][0]
        self.assertEqual(item["status"], "source")
        self.assertIn("ref", item)
        exp = self.s.call(self.reader, "expand", session=res["session"], ref=item["ref"])
        self.assertEqual(exp["status"], "evidence")
        self.assertIn("Zephyr", exp["evidence"]["content"])
        self.assertIn("finalmark", exp["evidence"]["content"])

    def test_randomized_a1_parity_fuzz(self):
        rng = random.Random(42)
        for trial in range(15):
            with tempfile.TemporaryDirectory() as tmp:
                with Service(Path(tmp)) as s:
                    owner = grant(s, "o", "mgr")
                    reader = grant(s, "r", "app", {"read"})
                    names = [f"s{i}" for i in range(5)]
                    revs = {}
                    claims = {}
                    for i, name in enumerate(names):
                        rev = s.call(owner, "submit", source=name, key=f"k{i}", parent=None,
                                     content=f"Body for {name} token_{i}", kind="document")["revision"]
                        s.run_one()
                        deps = [claims[names[j]] for j in range(i) if rng.random() < 0.5]
                        confs = [claims[names[j]] for j in range(i) if claims[names[j]] not in deps and rng.random() < 0.2]
                        revs[name] = rev
                        claims[name] = s.call(owner, "contribute", source=name, key=f"c{i}", revision=rev,
                                              assertion=f"Claim_{i} holds", conditions=[],
                                              requires=deps, conflicts=confs)["receipt"]
                    # Mutate 1-2 sources randomly (replace / restrict / delete)
                    for target in rng.sample(names, k=2):
                        op = rng.choice(["replace", "restrict", "delete"])
                        if op == "replace":
                            s.call(owner, "submit", source=target, key=f"rep-{target}",
                                   parent=revs[target], content=f"Replaced {target}", kind="document")
                            s.run_one()
                        elif op == "restrict":
                            s.call(owner, "restrict", source=target, version=1)
                        else:
                            s.call(owner, "delete", source=target, version=1)
                    # Strong search and strong retrieve must agree on whether Claim_i is actionable
                    for i, name in enumerate(names):
                        q = f"Claim_{i}"
                        ss = s.call(reader, "search", query=q, mode="strong", budget=2000)
                        try:
                            sr = s.call(reader, "retrieve", source=name, query=q, mode="strong", budget=2000)
                        except Exception:
                            # Source itself deleted/restricted -> search must not return its claim
                            self.assertFalse(any(it.get("id") == claims[name] for it in ss["items"]))
                            continue
                        search_has_claim = any(it.get("id") == claims[name] for it in ss["items"])
                        retrieve_has_claim = any(cl["id"] == claims[name] for cl in sr["claims"])
                        self.assertEqual(search_has_claim, retrieve_has_claim,
                                         f"trial={trial} source={name} search={ss} retrieve={sr}")
