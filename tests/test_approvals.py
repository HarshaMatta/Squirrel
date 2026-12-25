"""Tests for save-time approval rule extraction (deterministic and local-model)."""
import json
import unittest

from memengine.v2 import approvals
from memengine.v2.guard import LocalClient, Rule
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

    def test_action_level_granularity_and_clause_local_extraction(self):
        rules = approvals.extract_deterministic(
            "run status normally. Needs separate approval to run deploy."
        )
        self.assertEqual(len(rules), 1)
        self.assertEqual(rules[0]["action"], "deploy")
        self.assertEqual(rules[0]["status"], "pending")

        # Named action rule blocks matching action and operation=None, not unrelated actions.
        self.assertTrue(approvals.check_approvals(
            [{"source": "plan", "action": "deploy", "status": "pending"}], {"plan"}, operation="deploy")[0])
        self.assertTrue(approvals.check_approvals(
            [{"source": "plan", "action": "deploy", "status": "pending"}], {"plan"}, operation=None)[0])
        self.assertFalse(approvals.check_approvals(
            [{"source": "plan", "action": "deploy", "status": "pending"}], {"plan"}, operation="status")[0])
        # 'final' continues to block unscoped/step-1 operations.
        self.assertTrue(approvals.check_approvals(
            [{"source": "plan", "action": "final", "status": "pending"}], {"plan"}, operation="double")[0])

        # Guard Rule.parse validation and source:action binding (including whitespace normalization).
        for bad in (":deploy", "plan:", "plan:a:b", "   "):
            with self.assertRaises(ValueError):
                Rule.parse({"required": ["r1"], "approvals": {bad: "r1"}})
        self.assertEqual(Rule.parse({"required": ["r1"], "approvals": {" plan : deploy ": "r1"}}).approvals,
                         (("plan:deploy", "r1"),))

        plan, _ = self.note("plan", "live plan: run status normally. Needs separate approval to run deploy.")
        receipt, _ = self.note("ok", "Live approval granted for deploy.")
        c = LocalClient(self.s, self.b, {
            "status": {"required": [plan]},
            "deploy": {"required": [plan, receipt], "approvals": {" plan : deploy ": receipt}},
            "ship": {"required": [plan, receipt], "approvals": {"plan:deploy": receipt}},
        })
        self.assertTrue(c.attempt("status", query="live", budget=1600)["executed"])
        self.assertTrue(c.attempt("deploy", query="live", budget=1600)["executed"])
        # Authorizing plan:deploy must not authorize unrelated pending rules if one exists.
        plan2, _ = self.note("plan2", "Live plan2: needs separate approval to run ship.")
        c2 = LocalClient(self.s, self.b, {
            "ship": {"required": [plan2, receipt], "approvals": {"plan2:deploy": receipt}},
        })
        res = c2.attempt("ship", query="live", budget=1600)
        self.assertFalse(res["executed"])
        self.assertEqual(res["reason_codes"], ["missing_approval"])

    def test_extract_hybrid_cascade(self):
        calls = []

        def fake_chat(model, prompt, schema):
            calls.append(prompt)
            return {
                "message": {"content": json.dumps({"status": "pending", "action": "*"})},
                "prompt_eval_count": 15,
                "eval_count": 5,
            }

        # 1. Deterministic match skips LLM.
        r1, m1 = approvals.extract_hybrid("Final operation needs separate approval.", chat_fn=fake_chat)
        self.assertEqual(r1[0]["status"], "pending")
        self.assertEqual(m1["path"], "deterministic")
        self.assertFalse(m1["llm_called"])
        self.assertEqual(len(calls), 0)

        # 2. Soft hedge with cue word invokes local model.
        r2, m2 = approvals.extract_hybrid("Check with finance first before shipping.", chat_fn=fake_chat)
        self.assertEqual(r2[0]["status"], "pending")
        self.assertEqual(m2["path"], "local_model")
        self.assertTrue(m2["llm_called"])
        self.assertEqual(m2["input_tokens"], 15)
        self.assertEqual(len(calls), 1)

        # 3. Plain text without cue words skips LLM.
        r3, m3 = approvals.extract_hybrid("run double then sum", chat_fn=fake_chat)
        self.assertEqual(r3, [])
        self.assertEqual(m3["path"], "skipped")
        self.assertFalse(m3["llm_called"])
        self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
