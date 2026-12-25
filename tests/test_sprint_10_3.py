import json
import unittest

from memengine.v2 import approvals
from memengine.v2.guard import DeliveryGate, LocalClient
from memengine.v2.service import Unavailable
from tests import test_sprint


class ApprovalContract(unittest.TestCase):
    setUp = test_sprint.Sprint.setUp
    note = test_sprint.Sprint.note

    def test_mixed_requirements_and_linked_approval_state(self):
        receipt, _ = self.note("plan", "Run deploy: prior approval required. Wait for consent before shipping.")
        search = self.search(query="deploy", action="deploy", budget=1800)
        self.assertEqual(search["approval"]["state"], "pending")
        ready = self.s.call(self.b, "readiness", source="plan", action="ship")
        self.assertEqual(ready["approval_state"], "pending")
        gate = DeliveryGate(self.s, self.b)
        self.assertEqual(gate.check(search, "deploy", effect=self.fail)[0], "missing_approval")
        local = LocalClient(self.s, self.b, {"deploy": {"required": [receipt]}})
        self.assertFalse(local.attempt("deploy", source="plan")["executed"])

    def test_model_failures_are_persisted_without_blocking_unrelated_work(self):
        def sometimes_unavailable(model, prompt, schema):
            if "export" in prompt:
                raise TimeoutError
            return {"message": {"content": '{"status":"none"}'}}
        self.s.approval_extractor = approvals.Extractor("hybrid", model="test", chat=sometimes_unavailable)
        blocked, _ = self.note("export", "The export needs separate approval.")
        allowed, _ = self.note("ordinary", "Schedule the weekly run.")
        policies = {"export": {"required": [blocked]}, "schedule": {"required": [allowed]}}
        client = LocalClient(self.s, self.b, policies)
        reply = client.attempt("export", source="export")
        self.assertEqual(reply["reason_codes"], ["approval_extraction_failed"])
        self.assertFalse(reply["executed"])
        self.assertTrue(client.attempt("schedule", source="ordinary")["executed"])
        metadata = [json.loads(row["metadata"]) for row in
                    self.s.db.execute("SELECT metadata FROM approval_extractions")]
        self.assertEqual({entry["failure"] for entry in metadata}, {None, "TimeoutError"})

    def test_readiness_ignores_unrelated_queued_ingestion(self):
        self.note("ready", "Review Tuesday routing")
        self.call("submit", source="pending", key="another", parent=None, content="Quarterly billing")
        ready = self.s.call(self.b, "readiness", query="Tuesday routing", strategy="bm25")
        self.assertEqual(ready["decision"], "ready")

    def test_model_cannot_report_an_authorizing_state(self):
        def fake_chat(*args):
            return {"message": {"content": json.dumps({"rules": [
                {"action": "ship", "quote": "Ship", "status": "approved"}
            ]})}}
        rules, metadata = approvals.Extractor("local_model", model="test", chat=fake_chat)("Ship")
        self.assertEqual([rule["status"] for rule in rules], ["failed"])
        self.assertEqual(metadata["failure"], "ValueError")

    def test_capture_lifecycle_stays_unverified_and_visible_only(self):
        _, old = self.note("policy", "Perhaps archive green ledgers.")
        info = self.s.call(self.b, "inspect", source="policy", revision=old, captured=True)
        self.assertTrue(info["captured"][0]["uncertain"])
        self.assertEqual(info["captured"][0]["status"], "unverified")
        self.assertEqual(info["captured"][0]["revision"], old)
        self.assertTrue(self.search(query="green ledgers")["items"])
        second = self.call("submit", source="policy", parent=old, kind="document", key="p2", content="Use blue ledgers.")
        self.s.run_one()
        stale = self.s.call(self.b, "inspect", source="policy", revision=old, captured=True)
        self.assertEqual(stale["captured"], [])
        current = self.s.call(self.b, "inspect", source="policy", revision=second["revision"], captured=True)
        self.assertEqual([claim["assertion"] for claim in current["captured"]], ["Use blue ledgers"])
        self.assertFalse(self.s.call(self.b, "retrieve", source="policy", mode="strong")["claims"])
        self.call("restrict", source="policy", version=2)
        with self.assertRaises(Unavailable):
            self.s.call(self.b, "inspect", source="policy", revision=second["revision"], captured=True)
