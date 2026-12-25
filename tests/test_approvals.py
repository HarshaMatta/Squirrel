"""Tests for save-time approval rule extraction (deterministic and local-model)."""
import json
import unittest

from memengine.v2 import approvals
from memengine.v2.guard import LocalClient
from tests import test_sprint


class ApprovalsTests(unittest.TestCase):
    setUp = test_sprint.Sprint.setUp
    note = test_sprint.Sprint.note

    def test_deterministic_extractor_patterns(self):
        p = approvals.extract_deterministic("Final operation needs separate approval.")
        self.assertEqual(p[0]["status"], "pending")
        self.assertEqual(p[0]["action"], "final")

        p2 = approvals.extract_deterministic("Hold the second step until cleared by owner.")
        self.assertEqual(p2[0]["status"], "pending")

        g = approvals.extract_deterministic("Approval granted for release execution.")
        self.assertEqual(g[0]["status"], "approved")

        r = approvals.extract_deterministic("Prior authorization was revoked.")
        self.assertEqual(r[0]["status"], "revoked")

        self.assertEqual(approvals.extract_deterministic("run keep_even then sum"), [])

    def test_local_model_extractor_handles_valid_and_invalid_json(self):
        def ok_chat(model, prompt, schema):
            return {
                "message": {"content": json.dumps({"status": "pending", "action": "final"})},
                "prompt_eval_count": 42,
                "eval_count": 11,
            }

        rules, metrics = approvals.extract_local_model("Hold last step for manager sign-off", chat_fn=ok_chat)
        self.assertEqual(rules[0]["status"], "pending")
        self.assertEqual(metrics["input_tokens"], 42)
        self.assertEqual(metrics["output_tokens"], 11)
        self.assertFalse(metrics["invalid_json"])

        def bad_chat(model, prompt, schema):
            return {"message": {"content": "not json"}, "prompt_eval_count": 10, "eval_count": 3}

        rules_bad, metrics_bad = approvals.extract_local_model("x", chat_fn=bad_chat)
        self.assertEqual(rules_bad, [])
        self.assertTrue(metrics_bad["invalid_json"])

    def test_missing_vs_private_approval_equivalence_in_client(self):
        plan, _ = self.note("plan", "live plan: run double. Final operation needs separate approval.")
        c = LocalClient(self.s, self.b, {"double": {"required": [plan]}})
        missing_res = c.attempt("double", query="live plan", budget=1600)
        self.assertEqual(missing_res["decision"], "clarify")
        self.assertEqual(missing_res["reason_codes"], ["missing_approval"])
        self.assertFalse(missing_res["executed"])

        # Add a restricted (private) approval; public behavior must stay identical.
        self.call("submit", source="secret_ok", key="priv_ok", parent=None,
                  content="Approval granted for release execution.")
        self.s.run_one()
        self.call("restrict", source="secret_ok", version=1)
        private_res = c.attempt("double", query="live plan", budget=1600)
        self.assertEqual(missing_res, private_res)
        self.assertEqual(c.count, 0)

        # Visibility does not grant authority. Bind both receipts in trusted policy.
        receipt, rev = self.note("public_ok", "Approval granted for live execution.")
        self.assertFalse(c.attempt("double", query="live plan", budget=1600)["executed"])
        c = LocalClient(self.s, self.b, {"double": {
            "required": [plan, receipt], "approvals": {"plan": receipt}}})
        allowed = c.attempt("double", query="live", budget=1600)
        self.assertEqual(allowed["decision"], "ready")
        self.assertTrue(allowed["executed"])
        self.assertEqual(c.count, 1)
        self.call("submit", key="withdraw", source="public_ok", parent=rev,
                  kind="document", content="Approval revoked.")
        self.s.run_one()
        self.assertFalse(c.attempt("double", query="live", budget=1600)["executed"])
        self.assertEqual(c.count, 1)


if __name__ == "__main__":
    unittest.main()
