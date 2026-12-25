"""Tests for conflict delivery enforcement and low false-stop behavior."""
import unittest

from memengine.v2.guard import LocalClient, enforce_delivery
from tests import test_sprint


class ConflictGuardTests(unittest.TestCase):
    setUp = test_sprint.Sprint.setUp
    note = test_sprint.Sprint.note

    def test_enforce_delivery_blocks_conflict_only(self):
        conflict = {"status": "clarify", "warnings": ["conflict", "incomplete_context"]}
        gate = enforce_delivery(conflict, "sum")
        self.assertEqual(gate["decision"], "clarify")
        self.assertFalse(gate["executed"])
        self.assertEqual(gate["reason_codes"], ["conflict"])

        # Actionable delivery with only incomplete_context / compare_drafts / keyword_fallback proceeds.
        for warnings in ([], ["incomplete_context"], ["compare_drafts"], ["keyword_fallback"]):
            ok = enforce_delivery({"status": "clarify" if warnings else "context", "warnings": warnings}, "sum")
            self.assertEqual(ok["decision"], "ready")
            self.assertTrue(ok["executed"])

        # Unknown blocking warning under clarify pauses.
        chk = enforce_delivery({"status": "clarify", "warnings": ["check_conditions"]}, "sum")
        self.assertEqual(chk["decision"], "clarify")
        self.assertFalse(chk["executed"])

    def test_local_client_blocks_conflicting_search_and_allows_resolved(self):
        a, _ = self.note("plan_a", "run double then sum")
        b, _ = self.note("plan_b", "run triple then max", conflicts=[a])
        c = LocalClient(self.s, self.b, {"double": {"required": [a]}})
        blocked = c.attempt("double", query="run", budget=2000)
        self.assertEqual(blocked["decision"], "clarify")
        self.assertFalse(blocked["executed"])
        self.assertEqual(c.count, 0)

        # A separate authoritative non-conflicting plan passes cleanly.
        c_claim, _ = self.note("plan_c", "run double then sum")
        c2 = LocalClient(self.s, self.b, {"double": {"required": [c_claim]}})
        allowed = c2.attempt("double", source="plan_c", budget=2000)
        self.assertEqual(allowed["decision"], "ready")
        self.assertTrue(allowed["executed"])
        self.assertEqual(c2.count, 1)

    def test_local_client_handles_malformed_record_keyerror(self):
        a, _ = self.note("plan", "run sum")
        c = LocalClient(self.s, self.b, {"sum": {"required": [a]}})
        orig_items = self.s._items
        try:
            def broken(*args, **kwargs):
                items = orig_items(*args, **kwargs)
                items[a].card.pop("status", None)
                return items
            self.s._items = broken
            res = c.attempt("sum", source="plan")
            self.assertEqual(res["decision"], "deny")
            self.assertFalse(res["executed"])
        finally:
            self.s._items = orig_items


if __name__ == "__main__":
    unittest.main()
