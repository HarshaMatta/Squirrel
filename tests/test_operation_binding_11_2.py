"""Operation identity, fail-closed scope, and upgrade regressions."""
import json
import unittest

from memengine.v2 import approvals
from memengine.v2.guard import DeliveryGate, LocalClient
from tests import test_sprint


class TrustedOperationBinding(unittest.TestCase):
    setUp = test_sprint.Sprint.setUp
    note = test_sprint.Sprint.note

    def configure(self, label, *, operations=(), aliases=None):
        def chat(model, prompt, schema):
            if "status" in schema["properties"]:
                status = "pending" if "Panel" in prompt else "none"
                data = {"status": status}
            else:
                data = {"obligations": [
                    dict(clause="1", operation=label, authority="Panel", status="pending")
                ]}
            return {"message": {"content": json.dumps(data)}}

        self.s.approval_aliases = approvals.validate_aliases(aliases)
        self.s.approval_operations = approvals.validate_operations(operations)
        self.s.approval_extractor = approvals.Extractor("hybrid", model="test", chat=chat)

    def test_unregistered_phrase_clarifies_on_current_source_even_with_receipt(self):
        self.configure("green light", operations=("cancel", "archive"))
        work, _ = self.note("plan", "Panel gives the green light before you cancel.")
        pin, _ = self.note("receipt", "Current operator receipt.")
        self.note("other", "Current archive procedure.")
        client = LocalClient(self.s, self.b, {
            "cancel": {"required": [work, pin], "approvals": {"plan:cancel": pin}},
        })
        result = client.attempt("cancel", query="Panel Current operator receipt", budget=3500)
        self.assertEqual(result["reason_codes"], ["approval_unknown"])
        self.assertEqual(client.count, 0)
        decision = self.s.call(self.b, "readiness", source="plan", action="cancel")
        self.assertEqual(decision["approval_state"], "unknown")
        gate = DeliveryGate(self.s, self.b)
        packet = self.search(query="Panel", budget=1800)
        self.assertEqual(gate.check(packet, "cancel", effect=self.fail)[0], "approval_unknown")
        self.assertEqual(self.s.call(self.b, "readiness", source="other", action="archive")["decision"], "ready")

    def test_trusted_alias_binds_distinct_registered_operations(self):
        self.configure("sending", operations=("send_batch", "archive"), aliases={"sending": "send_batch"})
        work, _ = self.note("plan", "Panel has the final say on sending.")
        client = LocalClient(self.s, self.b, {name: {"required": [work]} for name in ("send_batch", "archive")})
        self.assertEqual(client.attempt("send_batch", source="plan")["approval_state"], "pending")
        self.assertTrue(client.attempt("archive", source="plan")["executed"])
        self.assertEqual(self.s.call(self.b, "readiness", source="plan", action="archive")["decision"], "ready")
        self.assertEqual(self.s.call(self.b, "retrieve", source="plan", action="send_batch")["approval"]["state"],
                         "pending")
        gate = DeliveryGate(self.s, self.b)
        packet = self.search(query="Panel", budget=1800)
        self.assertIsNone(gate.check(packet, "archive", effect=lambda: None)[0])

    def test_competing_operation_in_span_keeps_mismatch_unresolved(self):
        self.configure("archive", operations=("send", "archive"))
        work, _ = self.note("plan", "Panel has final say on archive or send.")
        client = LocalClient(self.s, self.b, {"send": {"required": [work]}})
        self.assertEqual(client.attempt("send", source="plan")["approval_state"], "unknown")
        packet = self.search(query="Panel", action="send", budget=1800)
        self.assertEqual(packet["approval"]["state"], "unknown")

    def test_old_extraction_version_cannot_certify_unrelated_scope(self):
        self.configure("archive", operations=("send", "archive"))
        _, rev = self.note("plan", "Panel has the final say on archive.")
        record = self.s.one("SELECT metadata FROM approval_extractions WHERE revision=?", rev)
        stale = dict(json.loads(record["metadata"]), version="approval-v4")
        self.s.db.execute("UPDATE approval_extractions SET metadata=? WHERE revision=?", (json.dumps(stale), rev))
        self.assertEqual(self.s.call(self.b, "readiness", source="plan", action="send")["approval_state"], "unknown")
        self.assertEqual(self.s.refresh_approvals(self.a, "plan")["revision"], rev)
        self.assertEqual(self.s.call(self.b, "readiness", source="plan", action="send")["decision"], "ready")

    def test_invalid_current_byte_span_is_a_failure(self):
        self.configure("archive", operations=("send", "archive"))
        _, rev = self.note("plan", "Panel has final say on archive.")
        self.s.db.execute("UPDATE source_approvals SET span='bytes:0:999' WHERE revision=?", (rev,))
        result = self.s.call(self.b, "readiness", source="plan", action="send")
        self.assertEqual(result["approval_state"], "failed")
