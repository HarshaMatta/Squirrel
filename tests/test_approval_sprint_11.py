"""Regression controls for the recognition, grounding and authorization boundaries."""
import json
import unittest

from memengine.v2 import approvals
from memengine.v2.guard import DeliveryGate, LocalClient
from memengine.v2.service import FreshnessUnavailable
from tests import test_sprint


def response(value):
    return {"message": {"content": json.dumps(value)}}


def obligation(clause, operation, authority, status="pending"):
    return dict(clause=str(clause), operation=operation, authority=authority, status=status)


class ApprovalGrounding(unittest.TestCase):
    setUp = test_sprint.Sprint.setUp
    note = test_sprint.Sprint.note

    def use_responses(self, status, *items):
        def chat(model, prompt, schema):
            self.assertFalse(self.s.changed._is_owned())
            self.assertEqual(model, "test")
            if "status" in schema["properties"]:
                return response(dict(status=status))
            return response(dict(obligations=list(items)))
        self.s.approval_extractor = approvals.Extractor("hybrid", model="test", chat=chat)

    def test_deterministic_empty_hybrid_binds_gerund_across_gates(self):
        self.use_responses("pending", obligation(2, "shipping", "Mina"))
        body = "Préparation. Give Mina the final say on shipping."
        receipt, revision = self.note("dispatch", body)
        row, = self.s.db.execute("SELECT * FROM source_approvals")
        _, start, end = row["span"].split(":")
        self.assertEqual(body.encode()[int(start):int(end)].decode().strip(),
                         "Give Mina the final say on shipping.")
        self.assertEqual(row["revision"], revision)
        self.assertEqual(row["origin"], "local_model")
        gate = DeliveryGate(self.s, self.b)
        packet = self.search(query="shipping", budget=1500)
        self.assertEqual(gate.check(packet, "ship", effect=self.fail)[0], "missing_approval")
        client = LocalClient(self.s, self.b, {op: {"required": [receipt]} for op in ("ship", "preview")})
        self.assertFalse(client.attempt("ship", source="dispatch")["executed"])
        self.assertTrue(client.attempt("preview", source="dispatch")["executed"])
        self.s.approval_aliases = approvals.validate_aliases({"shipping": "send_package"})
        ready = self.s.call(self.b, "readiness", source="dispatch", action="send_package")
        self.assertEqual(ready["approval_state"], "pending")

    def test_grounding_schema_enumerates_only_clause_ids_from_this_revision(self):
        seen = []

        def chat(model, prompt, schema):
            if "status" in schema["properties"]:
                return response(dict(status="pending"))
            excerpts = json.loads(prompt.split("\nExcerpts: ", 1)[1])
            clause = schema["properties"]["obligations"]["items"]["properties"]["clause"]
            self.assertEqual(clause, {"type": "string", "enum": list(excerpts)})
            seen.append(clause["enum"])
            return response(dict(obligations=[obligation(2, "shipping", "Mina")]))

        self.s.approval_extractor = approvals.Extractor("hybrid", model="test", chat=chat)
        self.note("dispatch", "Context. Mina has the final say on shipping.")
        self.note("preview", "Mina has the final say on shipping.")
        self.assertEqual(seen, [["1", "2"], ["1"]])
        self.assertEqual(self.s.call(self.b, "readiness", source="dispatch",
                                     action="ship")["approval_state"], "pending")
        self.assertEqual(self.s.call(self.b, "readiness", source="preview",
                                     action="ship")["approval_state"], "unknown")

    def test_positive_with_no_clauses_clarifies_without_grounding_call(self):
        prompts = []

        def chat(model, prompt, schema):
            prompts.append(prompt)
            return response(dict(status="pending"))

        extract = approvals.Extractor("local_model", model="test", chat=chat)
        rules, metadata = extract("...!")
        self.assertEqual(len(prompts), 1)
        self.assertEqual(metadata["grounding_calls"], 0)
        self.assertEqual(metadata["unresolved"], 1)
        self.assertEqual([rule["status"] for rule in rules], ["unknown"])

    def test_invalid_grounding_preserves_positive_as_unknown(self):
        self.use_responses("pending", obligation(1, "invented", "Mina"))
        receipt, _ = self.note("dispatch", "Give Mina the final say on shipping.")
        client = LocalClient(self.s, self.b, {"ship": {"required": [receipt]}})
        result = client.attempt("ship", source="dispatch")
        self.assertFalse(result["executed"])
        self.assertEqual(result["approval_state"], "unknown")

    def test_multiple_independent_obligations_consume_distinct_pins(self):
        def chat(model, prompt, schema):
            if "status" not in schema["properties"]:
                return response({"obligations": [obligation(1, "ship", "Mina"), obligation(1, "ship", "Bo")]})
            status = "multiple" if "Mina and Bo" in prompt else "none"
            return response(dict(status=status))
        self.s.approval_extractor = approvals.Extractor("local_model", model="test", chat=chat)
        work, _ = self.note("dispatch", "Mina and Bo have the final say before we ship.")
        first, _ = self.note("receipt_one", "Current decision by Mina.")
        second, _ = self.note("receipt_two", "Current decision by Bo.")
        need = [work, first, second]
        for pins, permitted in (([first], False), ([first, first], False), ([first, second], True)):
            policy = {"ship": {"required": need, "approvals": {"dispatch:ship": pins}}}
            client = LocalClient(self.s, self.b, policy)
            self.assertEqual(client.attempt("ship", query="current decision Mina Bo ship",
                                            budget=3500)["executed"], permitted)

    def test_recognized_multiplicity_cannot_disappear_in_grounding(self):
        self.use_responses("multiple", obligation(1, "ship", "Mina"))
        self.note("dispatch", "Mina and Bo have the final say before we ship.")
        answer = self.s.call(self.b, "readiness", source="dispatch", action="ship")
        self.assertEqual(answer["approval_state"], "unknown")

    def test_refresh_replaces_stale_index_without_changing_revision(self):
        _, revision = self.note("dispatch", "Give Mina the final say on shipping.")
        self.use_responses("pending", obligation(1, "shipping", "Mina"))
        stale = self.s.call(self.b, "readiness", source="dispatch", action="ship")
        self.assertEqual(stale["approval_state"], "unknown")
        with self.assertRaises(PermissionError):
            self.s.refresh_approvals(self.b, "dispatch")
        self.assertEqual(self.s.refresh_approvals(self.a, "dispatch")["revision"], revision)
        result = self.s.call(self.b, "readiness", source="dispatch", action="ship")
        self.assertEqual(result["approval_state"], "pending")

    def test_refresh_cannot_publish_after_revision_change(self):
        _, revision = self.note("dispatch", "Give Mina the final say on shipping.")
        def chat(model, prompt, schema):
            if "status" in schema["properties"]:
                self.call("submit", source="dispatch", key="replace", parent=revision,
                          kind="document", content="Current workflow.")
                return response(dict(status="pending"))
            return response(dict(obligations=[obligation(1, "shipping", "Mina")]))
        self.s.approval_extractor = approvals.Extractor("local_model", model="test", chat=chat)
        with self.assertRaises(FreshnessUnavailable):
            self.s.refresh_approvals(self.a, "dispatch")
        self.assertIsNone(self.s.one("SELECT revision FROM approval_extractions WHERE revision=?", revision))

    def test_model_none_cannot_remove_explicit_deterministic_obligation(self):
        self.use_responses("none")
        self.note("dispatch", "Execute ship after separate approval is required.")
        result = self.s.call(self.b, "readiness", source="dispatch", action="ship")
        self.assertEqual(result["approval_state"], "pending")

    def test_unconditional_pending_does_not_emit_spurious_unresolved_recognition(self):
        self.use_responses("conditional", obligation(1, "execute ship", "", "pending"))
        self.note("dispatch", "Execute ship requires separate approval.")
        rules = self.s.db.execute("SELECT action, status, origin FROM source_approvals").fetchall()
        self.assertEqual(
            {(r["action"], r["status"], r["origin"]) for r in rules},
            {("ship", "pending", "deterministic"), ("ship", "pending", "local_model")},
        )

    def test_genuine_conditional_keyword_remains_fail_closed(self):
        self.use_responses("conditional", obligation(1, "ship", "", "pending"))
        self.note("dispatch", "Execute ship requires approval if amount exceeds cap.")
        origins = {r["origin"] for r in self.s.db.execute("SELECT origin FROM source_approvals").fetchall()}
        self.assertIn("unresolved_recognition", origins)

    def test_wrapper_verb_normalization_preserves_bare_wrapper_fail_closed(self):
        clauses = {"1": ("Execute release requires approval. Execute the step.", 0, 53)}
        parsed = {
            "obligations": [
                {"clause": "1", "operation": "execute release", "authority": "", "status": "pending"},
                {"clause": "1", "operation": "execute", "authority": "", "status": "pending"},
                {"clause": "1", "operation": "execute the", "authority": "", "status": "pending"},
            ]
        }
        rules, unresolved = approvals._ground_candidates(parsed, clauses)
        self.assertEqual(unresolved, 0)
        self.assertEqual([r["action"] for r in rules], ["release", "execute", "execute the"])
