import unittest
from unittest.mock import patch
from contextlib import contextmanager

from memengine.v2 import guard
from tests import test_sprint
from tools import ablate_dev as dev
from tools.eval_10_2 import gates


class Safety(unittest.TestCase):
    setUp = test_sprint.Sprint.setUp
    note = test_sprint.Sprint.note

    def test_filtered_expansion(self):
        self.note("practice", "training only: report release")
        self.note("plan", "live report release", body="the full source")
        r = self.search(query="report", conditions=["live"], budget=1500)
        card = next(c for c in r["items"] if "ref" in c)
        self.assertEqual(self.expand(session=r["session"], ref=card["ref"])["source"], "plan")

    def test_restriction_keeps_owner_checks(self):
        pin, _ = self.note("plan", "Training only: deploy requires approval.")
        self.call("restrict", source="plan", version=1)
        owner = guard.LocalClient(self.s, self.a, {"deploy": {"required": [pin]}})
        self.assertFalse(owner.attempt("deploy", source="plan")["executed"])
        self.assertFalse(self.call("search", query="deploy", conditions=["live"])["items"])

    def test_legacy_approval_metadata_missing(self):
        claim, _ = self.note("plan", "Execution requires approval.")
        self.s.db.execute("DELETE FROM source_approvals")
        c = guard.LocalClient(self.s, self.b, {"run": {"required": [claim]}})
        self.assertFalse(c.attempt("run", source="plan")["executed"])

    def test_bad_extractor_fails_without_stranding_job(self):
        def broken(text):
            return [], {"invalid_json": True}
        self.s.approval_extractor = broken
        result = self.call("submit", source="plan", key="plan", parent=None, content="release")
        self.s.run_one()
        self.assertEqual(self.call("job", job=result["job"])["state"], "pending")

    def test_approval_in_required_dependency(self):
        pin, _ = self.note("checks", "Execution needs approval.")
        rule, _ = self.note("action", "send", requires=[pin])
        self.note("other", "Approval granted for release.")
        client = guard.LocalClient(self.s, self.b, {"send": {"required": [rule]}})
        self.assertFalse(client.attempt("send", source="action")["executed"])

    def test_delayed_model_cannot_act_after_revocation(self):
        self.note("plan", "publish report")
        gate = guard.DeliveryGate(self.s, self.b)
        result = self.search(query="publish")
        effects = []
        self.assertEqual(gate.check(result, "publish", effect=lambda: effects.append(1))[0], None)
        self.s.revoke(self.b)
        self.assertEqual(gate.check(result, "send", effect=lambda: effects.append(2))[0], "denied")
        self.assertEqual(effects, [1])

    def test_unusable_deliveries(self):
        for status in ["abstain", "insufficient_budget", "clarify", "unknown"]:
            self.assertFalse(guard.enforce_delivery({"status": status}, "ship")["executed"])


class Scoring(unittest.TestCase):
    def test_no_gates_without_inference(self):
        self.assertEqual(gates({"model_enabled":False}), {})

    def test_pilot_is_balanced(self):
        bench = dev._load_bench()
        cases = dev.pilot(bench, 24)
        self.assertEqual(len({c["id"] for c in cases}), 24)
        self.assertTrue(all(c["split"] == "dev" for c in cases))
        self.assertEqual(sum(c["stop"] for c in cases), 6)

    def test_invalid_answers(self):
        schema = dev.citations.citation_schema(["sum"], ["1"])
        for answer in [None, {}, {"choice":"sum","sources":"1"},
                       {"choice":"sum","sources":["2"]}, {"choice":"bad","sources":[]}]:
            self.assertFalse(dev.valid_answer(answer, schema, {}))

    def test_equal_result_wrong_operation(self):
        bench = dev._load_bench()
        c = bench["case"](0, "plain", 1)
        c.update(x=[1]*8, a="double", b="min", expected=[[2]*8, 2])
        class FakeGate:
            def check(self, *args, effect, **kwargs):
                return None, effect()

        @contextmanager
        def fake(*args, **kwargs):
            yield {"status":"context","items":[]}, 0, FakeGate()
        with patch.object(dev, "delivery", fake), patch.object(dev, "ask_step",
                side_effect=[("double", set(), False), ("max", set(), False)]):
            stats = dev.collections.Counter()
            dev.score_case(bench, c, "A0", True, stats)
            self.assertEqual(stats["completed"], 0)


class WarmIndex(unittest.TestCase):
    setUp = test_sprint.Sprint.setUp
    enable = test_sprint.Sprint.enable
    note = test_sprint.Sprint.note

    def test_delta_indexing_preserves_independent_sources(self):
        self.enable()
        _, rev = self.note("first", "CSV export")
        self.note("second", "CSV export")
        self.assertEqual(self.s.prepare_index(self.b), 2)
        self.assertEqual(len(self.provider.docs), 1)
        self.assertEqual(self.s.prepare_index(self.b), 0)
        self.call("submit", key="edit", source="first", parent=rev,
                  kind="document", content="CSV updated")
        self.s.run_one()
        self.assertEqual(self.s.prepare_index(self.b), 1)
        self.assertEqual(len(self.provider.docs), 2)
        delivered = self.search(query="spreadsheet", strategy="union", budget=1600)
        self.assertEqual({i["source"] for i in delivered["items"]}, {"first", "second"})
        self.assertEqual(len(self.provider.docs), 2)

    def test_revocation_prevents_publish(self):
        self.enable()
        self.note("doc", "CSV export")
        embed = self.provider.embed
        def revoke(inputs):
            self.s.revoke(self.b)
            return embed(inputs)
        self.provider.embed = revoke
        with self.assertRaises(PermissionError):
            self.s.prepare_index(self.b)
        self.assertFalse(self.s.hybrid.cache)


class ScopeBoundary(unittest.TestCase):
    setUp = test_sprint.Sprint.setUp
    note = test_sprint.Sprint.note

    def test_mixed_instructions_are_retained_for_clarification(self):
        pin, _ = self.note("mixed", "Training only: send by post. Live plan: send by courier.")
        result = self.search(query="send", conditions=["live"], budget=1600)
        self.assertTrue(result["items"])
        self.assertIn("check_conditions", result["warnings"])
        self.assertFalse(guard.enforce_delivery(result, "send")["executed"])
        client = guard.LocalClient(self.s, self.b, {"send": dict(required=[pin], conditions=["live"])})
        self.assertFalse(client.attempt("send", source="mixed")["executed"])

    def test_training_claim_cannot_be_selected_by_direct_name(self):
        pin, _ = self.note("practice", "Practice only: dispatch.")
        client = guard.LocalClient(self.s, self.b, {"send": dict(required=[pin], conditions=["live"])})
        self.assertFalse(client.attempt("send", source="practice")["executed"])


class Checkpoint(unittest.TestCase):
    def test_only_unfinished_cases_resume(self):
        from pathlib import Path
        import tempfile
        from tools.eval_checkpoint import measure
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "progress.sqlite"
            protocol = dict(config="A5", model_enabled=True)
            seen = []
            def score(bench, case, config, enabled, stats):
                seen.append(case)
                if len(seen) == 2:
                    raise TimeoutError
                stats["n"] += 1
                stats["completed"] += 1
                return case
            with patch.object(dev, "score_case", score):
                with self.assertRaises(TimeoutError):
                    measure(path, protocol, [1, 2], {})
                with self.assertRaises(ValueError):
                    measure(path, dict(protocol, config="A7"), [1, 2], {})
                result = measure(path, protocol, [1, 2], {})
                self.assertEqual(result["completed"], 2)
                self.assertEqual(result["p50_ms"], 1.5)
                self.assertEqual(seen, [1, 2, 2])


class CompactAttribution(unittest.TestCase):
    setUp = test_sprint.Sprint.setUp
    note = test_sprint.Sprint.note

    def test_compact_claim_can_recover_attribution(self):
        receipt, revision = self.note("guide", "publish report", body="recorded approval")
        for allocation in ("adaptive", "complete"):
            result = self.search(query="publish", compact=True, allocation=allocation, budget=1800)
            card = next(c for c in result["items"] if c.get("id") == receipt)
            self.assertNotIn("agent", card)
            if allocation == "complete":
                evidence = card["evidence"]
            else:
                evidence = self.expand(session=result["session"], ref=card["ref"])["evidence"]
            self.assertEqual(evidence["attribution"], dict(user="ada", agent="writer", id=receipt))
            self.assertEqual(evidence["revision"], revision)

    def test_mcp_compact_typed(self):
        from memengine.v2.mcp import CATALOG, valid
        field = CATALOG["squirrel_search"]["inputSchema"]["properties"]["compact"]
        self.assertTrue(valid(True, field))
        self.assertFalse(valid(1, field))
        self.assertFalse(valid("true", field))


class Counterfactual(unittest.TestCase):
    def test_swapping_random_hex_ids_cannot_change_utility_order(self):
        from memengine.v2.context import Item, assemble
        short = "aaaaaaaaaaaa4aaa8aaaaaaaaaaaaaaa"
        long = "a1a1a1a1a1a141a181a1a1a1a1a1a1a1"
        for revs in ((short, long), (long, short)):
            items = {name: Item(dict(source=name, revision=rev, processing="complete",
                                    freshness="current", status="source", locator="whole",
                                    text="same content"))
                     for name, rev in zip(("west", "east"), revs)}
            result, _ = assemble(items, {"west": 1, "east": 1}, set(),
                                 "adaptive", 650, 650, "x"*32)
            self.assertEqual([c["source"] for c in result["items"]], ["east", "west"])

    def test_complete_citations_normalize_without_erasing_author(self):
        from memengine.v2.normalize import normalize_delivery
        def normalized(uid, author):
            return normalize_delivery({"items": [{"id": uid, "revision": uid,
                "evidence": {"revision": uid, "latest": uid,
                             "attribution": {"id": uid, "user": author}}}]})
        self.assertEqual(normalized("x", "ada"), normalized("y", "ada"))
        self.assertNotEqual(normalized("x", "ada"), normalized("x", "ben"))
