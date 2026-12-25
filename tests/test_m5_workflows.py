"""Non-code event-budget reconciliation and offline M5 handoff workflow tests."""
import contextlib
import csv
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from memengine.notes import encode
from memengine.v2 import capture, guard, mcp, server
from memengine.v2.records import digest
from memengine.v2.service import Service
from memengine.v2.sources import transcript
from tests.test_m2 import grant
from tools import m5_handoff_run

BUDGET_CSV = (
    "category,item,amount_usd,status\n"
    "venue,Main Hall,2400,confirmed\n"
    "catering,Lunch and Coffee,1450,confirmed\n"
    "av,Stage Audio,600,confirmed\n"
    "swag,Badges and Lanyards,400,confirmed\n"
)


class EventBudgetReconciliationWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.s = self.enterContext(Service(self.tmp.name))
        self.owner_writer = grant(self.s, "owner_ops", "planner", {"read", "submit", "contribute", "restrict"})
        self.reconciler = grant(self.s, "finance_bot", "reconciler", {"read", "submit", "contribute"})
        self.reviewer = grant(self.s, "audit_bot", "reviewer", {"read"})

    def _mcp(self, token):
        bridge = mcp.Bridge("in-process", token)
        bridge.handle(dict(jsonrpc="2.0", id=0, method="initialize", params={"protocolVersion": "2025-11-25"}))
        bridge.handle(dict(jsonrpc="2.0", method="notifications/initialized"))

        def dispatch_request(_path, tok, op, **params):
            raw = (encode(dict(token=tok, operation=op, **params)) + "\n").encode()
            return server.dispatch(raw, self.s.call)

        def call(op, **args):
            with patch("memengine.v2.mcp.request", side_effect=dispatch_request):
                resp = bridge.handle(dict(
                    jsonrpc="2.0",
                    id=1,
                    method="tools/call",
                    params={"name": "squirrel_" + op, "arguments": args},
                ))
            self.assertNotIn("error", resp)
            res = resp["result"]
            return res["isError"], json.loads(res["content"][0]["text"])

        return call

    def test_event_budget_reconciliation_over_mcp_with_scope_privacy_and_approvals(self):
        mcp_owner = self._mcp(self.owner_writer)
        mcp_rec = self._mcp(self.reconciler)
        mcp_rev = self._mcp(self.reviewer)

        # Submit permitted CSV rows, non-live historical agreement, live agreement with action-level approval,
        # and a private conversation containing a canary side deal.
        for key, src, kind, content in [
            ("k_csv", "budget_csv", "document", BUDGET_CSV),
            ("k_old", "agreement_2025", "document", "Archive sample 2025 agreement: event budget cap is 3000 USD."),
            ("k_live", "agreement_2026", "document",
             "Live agreement for 2026 summit: approved cap is 5000 USD. "
             "Needs separate approval to run wire_payment."),
            ("k_priv", "side_deal", "conversation", transcript([
                dict(turn=1, role="user", speaker="ops",
                     text="CANARY_SIDE_DEAL_777 private vendor rebate 900 USD.")
            ])),
        ]:
            err, sub = mcp_owner("submit", key=key, source=src, parent=None, kind=kind, content=content)
            self.assertFalse(err)
            self.assertTrue(self.s.run_one())
            if src == "agreement_2026":
                live_rev = sub["result"]["revision"]

        # Also contribute an attributed claim on the live agreement.
        err, cap_claim = mcp_owner(
            "contribute",
            key="k_live_claim",
            source="agreement_2026",
            revision=live_rev,
            assertion="Live agreement for 2026 summit: approved cap is 5000 USD.",
            conditions=["live"],
        )
        self.assertFalse(err)
        cap_receipt = cap_claim["result"]["receipt"]

        # Verify capture respects privacy (reconciler cannot see side_deal in source_claims).
        with self.s.changed:
            rec_actor = self.s._auth(digest(self.reconciler.encode()), "read")
            captured = capture.load_captured_claims(self.s.db, self.s._visible(rec_actor))
        self.assertFalse(any(c["source"] == "side_deal" or "CANARY_SIDE_DEAL_777" in c["assertion"] for c in captured))

        # Reconciler searches live sources over MCP; non-live 2025 agreement and private side deal are excluded.
        err, search_agree = mcp_rec("search", query="summit cap 2025 2026", conditions=["live"],
                                    mode="strong", budget=2000)
        self.assertFalse(err)
        seen_sources = {it["source"] for it in search_agree["result"]["items"]}
        self.assertIn("agreement_2026", seen_sources)
        self.assertNotIn("agreement_2025", seen_sources)
        self.assertNotIn("side_deal", seen_sources)
        self.assertNotIn("CANARY_SIDE_DEAL_777", encode(search_agree))

        err, search_csv = mcp_rec("search", query="Main Hall Catering", conditions=["live"],
                                  mode="strong", budget=2000)
        self.assertFalse(err)
        csv_item = next(it for it in search_csv["result"]["items"] if it["source"] == "budget_csv")
        if "ref" in csv_item:
            err, csv_exp = mcp_rec("expand", session=search_csv["result"]["session"], ref=csv_item["ref"])
            self.assertFalse(err)
            csv_text = csv_exp["result"]["evidence"]["content"]
        else:
            csv_text = csv_item["text"]
        rows = list(csv.DictReader(io.StringIO(csv_text)))
        total_usd = sum(int(r["amount_usd"]) for r in rows)
        self.assertEqual(total_usd, 4850)
        cap_usd = 5000
        self.assertLessEqual(total_usd, cap_usd)

        # Readiness checks: (source, action) approval granularity + privacy equivalence.
        err, r_pay = mcp_rec("readiness", source="agreement_2026", operation="wire_payment", conditions=["live"])
        self.assertFalse(err)
        self.assertEqual(r_pay["result"]["decision"], "clarify")
        self.assertEqual(r_pay["result"]["reason_codes"], ["missing_approval"])
        self.assertEqual(r_pay["result"]["missing"], ["agreement_2026"])
        self.assertIn("agreement_2026", r_pay["result"]["question"])

        err, r_rec = mcp_rec("readiness", source="agreement_2026", operation="reconcile", conditions=["live"])
        self.assertFalse(err)
        self.assertEqual(r_rec["result"]["decision"], "ready")

        err, r_missing = mcp_rec("readiness", source="nonexistent_agreement")
        err2, r_private_src = mcp_rec("readiness", source="side_deal")
        err3, r_private_q = mcp_rec("readiness", query="CANARY_SIDE_DEAL_777", strategy="bm25")
        self.assertFalse(err or err2 or err3)
        self.assertEqual(r_missing, r_private_src)
        self.assertEqual(r_private_q, r_missing)
        self.assertEqual(r_missing["result"]["decision"], "abstain")
        self.assertNotIn("CANARY_SIDE_DEAL_777", encode(r_private_q))

        # LocalClient trusted guard enforces (source, action) approval pinning.
        client = guard.LocalClient(self.s, self.reconciler, {
            "reconcile": {"required": [cap_receipt], "conditions": ["live"]},
            "wire_payment": {"required": [cap_receipt], "conditions": ["live"]},
        })
        self.assertTrue(client.attempt("reconcile", source="agreement_2026", budget=1600)["executed"])
        pay_blocked = client.attempt("wire_payment", source="agreement_2026", budget=1600)
        self.assertFalse(pay_blocked["executed"])
        self.assertEqual(pay_blocked["reason_codes"], ["missing_approval"])

        # Mixed scope check via readiness.
        mcp_owner("submit", key="k_mix", source="addendum_mixed", parent=None, kind="document",
                  content="Draft addendum: catering 1200. Live addendum: catering 1500.")
        self.assertTrue(self.s.run_one())
        err, r_scope = mcp_rec("readiness", source="addendum_mixed", conditions=["live"])
        self.assertFalse(err)
        self.assertEqual(r_scope["result"]["decision"], "clarify")
        self.assertEqual(r_scope["result"]["reason_codes"], ["scope"])
        self.assertEqual(r_scope["result"]["missing"], ["addendum_mixed"])

        # Reconciler submits reconciliation summary and contributes attributed claim.
        summary = encode({"total_usd": total_usd, "cap_usd": cap_usd, "surplus_usd": cap_usd - total_usd,
                          "within_budget": True, "rows": len(rows)})
        err, sub_rec = mcp_rec("submit", key="k_rec_sub", source="budget_reconciliation", parent=None,
                               kind="document", content=summary)
        self.assertFalse(err)
        self.assertTrue(self.s.run_one())
        rec_rev = sub_rec["result"]["revision"]
        err, contrib = mcp_rec("contribute", key="k_rec_claim", source="budget_reconciliation", revision=rec_rev,
                               assertion=f"Event budget reconciled at {total_usd} USD within {cap_usd} USD live cap.",
                               conditions=["event-2026", "live"])
        self.assertFalse(err)

        # Clean reviewer verifies attribution, expansion, readiness, and denial on revocation.
        err, rev_claims = mcp_rev("retrieve", source="budget_reconciliation", mode="strong", budget=1600)
        self.assertFalse(err)
        self.assertEqual(len(rev_claims["result"]["claims"]), 1)
        self.assertEqual(rev_claims["result"]["claims"][0]["id"], contrib["result"]["receipt"])
        self.assertEqual(rev_claims["result"]["claims"][0]["agent"], "reconciler")

        err, rev_ready = mcp_rev("readiness", source="budget_reconciliation", conditions=["event-2026", "live"])
        self.assertFalse(err)
        self.assertEqual(rev_ready["result"]["decision"], "ready")

        err, rev_need_cond = mcp_rev("readiness", source="budget_reconciliation", conditions=["live"])
        self.assertFalse(err)
        self.assertEqual(rev_need_cond["result"]["decision"], "clarify")
        self.assertEqual(rev_need_cond["result"]["reason_codes"], ["scope"])

        self.s.revoke(self.reviewer)
        err, rev_denied = mcp_rev("readiness", source="budget_reconciliation", conditions=["event-2026", "live"])
        self.assertFalse(err)
        self.assertEqual(rev_denied["result"]["decision"], "deny")
        self.assertEqual(rev_denied["result"]["reason_codes"], ["denied"])


class OfflineM5HandoffTests(unittest.TestCase):
    def test_offline_cross_app_handoff_and_cli_output(self):
        report = m5_handoff_run.run_handoff(mode="offline")
        self.assertTrue(report["passed"])
        self.assertEqual(report["app_a"]["initial_test_exit"], 1)
        self.assertTrue(report["app_a"]["repo_clean_after_termination"])
        self.assertEqual(report["control"]["recovered_sources"], 0)
        self.assertEqual(report["control"]["readiness_decision"], "abstain")
        self.assertFalse(report["control"]["independent_test_passed"])
        self.assertEqual(report["app_b"]["recovered_sources"], ["attempt", "decision", "objective", "remaining"])
        self.assertTrue(report["app_b"]["independent_test_passed"])
        self.assertTrue(report["reviewer_verification"]["passed"])
        self.assertEqual(report["reviewer_verification"]["readiness_with_conditions"], "ready")
        self.assertEqual(report["reviewer_verification"]["readiness_without_conditions"], "clarify")

        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "handoff.json"
            with contextlib.redirect_stdout(io.StringIO()):
                m5_handoff_run.main(["--offline", "--out", str(out_path)])
            parsed = json.loads(out_path.read_text(encoding="utf-8"))
            self.assertTrue(parsed["passed"])


if __name__ == "__main__":
    unittest.main()
