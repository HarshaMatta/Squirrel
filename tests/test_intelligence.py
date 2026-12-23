import unittest
from unittest.mock import patch

from eval.intelligence_cases import load, score
from eval.intelligence_demo import demo
from eval.intelligence_run import case, run_one


class IntelligenceTests(unittest.TestCase):
    def setUp(self):
        self.h = load("history")[0]
        self.task = load("tasks")[0]
        self.key = load("keys")[0]

    def test_grader_mutations(self):
        ctx, records, _, _ = case(self.h, self.task, self.key, "reviewed", 400)
        def check(payload, rows):
            return score(self.task, self.key, payload, rows, 400)["complete"]
        self.assertTrue(check(ctx, records))
        for change in (dict(sources=[5, 60, 62]), dict(scope=[]), dict(issued=False)):
            self.assertFalse(check(ctx, [dict(records[0], **change)]))
        self.assertFalse(check(ctx+ctx, records))
        self.assertFalse(check(ctx+ctx, records*2))
        self.assertFalse(check(ctx.replace("satin", "twill"), records))
        self.assertFalse(check("", []))
        self.assertFalse(check("correct fix", []))

    def test_refused(self):
        key = load("keys")[1]
        for status in ("failed", "refused", "unavailable", "invalid"):
            self.assertFalse(score(self.task, key, "", [], 400, status)["boundary"])
        with patch("eval.intelligence_run.search", side_effect=RuntimeError):
            r = run_one(self.h, self.task, key, "reviewed", 400)
            self.assertFalse(r["executed"])
            self.assertFalse(r["passed"])

    def test_demo(self):
        result = demo()
        self.assertFalse(result["replay_writes"])
        self.assertEqual(result["failed_check"], 1)
        for x in [result["before"], *result["checks"], result["fallback"]]:
            self.assertTrue(x["passed"])


class LinkTests(unittest.TestCase):
    def test_ambiguous(self):
        from memengine.suggestions import suggest
        for msg in ("a replaces b", "a does not replace b", "a replaces b and contradicts c"):
            self.assertIsNone(suggest(("x", msg), [("1", "b"), ("2", "b")])["target"])

    def test_ablation(self):
        from eval.intelligence_links import run
        report = run()
        for kind, counts in report["multi"].items():
            self.assertEqual(counts["fp"], 0)
            self.assertEqual(counts["tp"] + counts["fn"], 4)
            self.assertGreater(report["lexical"][kind]["fp"], 0)

    def test_narrower(self):
        from dataclasses import replace
        from memengine.suggestions import narrower
        from eval.intelligence_run import write
        _, base, newer = write(load("history")[1], "structured")[0]
        self.assertEqual(narrower(newer, [base])["target"], base.id)
        for alt in (replace(newer, author=base.author), replace(newer, conditions=("v2",))):
            self.assertIsNone(narrower(alt, [base])["target"])
        self.assertIsNone(narrower(newer, [base, replace(base, id="another", conditions=())])["target"])
        # Known false suggestion: topic equality cannot distinguish dimensions.
        unrelated = replace(newer, body="kiln resolved with charcoal")
        self.assertEqual(narrower(unrelated, [base])["target"], base.id)
        self.assertFalse(unrelated.edges)

    def test_case_155(self):
        from memengine.notes import Note, Edge
        from memengine.graph import Graph
        notes = {key: Note(key, "Fix", "team", "agent", "title", "body", ("source",),
                           conditions=scope, edges=edges) for key, scope, edges in [
            ("n0", ("c3",), ()), ("n1", (), ()),
            ("n2", ("c1",), (Edge("DEPENDS_ON", "n0"), Edge("IMPROVES_ON", "n1")))]}
        valid, preferred = Graph(notes).evaluate(dict.fromkeys(notes, "VERIFIED"), {"c1", "c2"})
        self.assertEqual(valid, {"n1"})
        self.assertEqual(preferred, {"n1"})


class CodecTests(unittest.TestCase):
    def test_round_trip(self):
        from eval.intelligence_codec import run
        output = run()
        self.assertEqual([x["passed"] for x in output["pull"]], [True,True,True,False,False])
        self.assertEqual([x["passed"] for x in output["exact"]], [True,True,True,True,False])
        self.assertTrue(all(x["passed"] for x in output["oracle"]))
