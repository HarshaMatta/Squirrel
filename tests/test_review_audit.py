"""Independent Phase 0 benchmark audit tests (disposable in-memory doubles)."""
import json
import unittest
from pathlib import Path

from eval.runner import FIXTURES, evaluate, validate
from memengine.interface import Event, NoMem, Result


def make_paired_cases():
    """Minimal 2-share, 2-isolate synthetic fixture with distractors."""
    return [
        {
            "id": "p01_share",
            "events": [
                {"id": "e1", "author": "a", "spheres": ["export"], "text": "Use UTF-8 BOM for legacy CSV."},
                {"id": "e2", "author": "a", "spheres": ["export"], "text": "Retry timeout is 30s."},
                {"id": "e3", "author": "a", "spheres": ["billing"], "text": "Invoice IDs are UUIDv4."},
            ],
            "requester": "b",
            "spheres": ["migration"],
            "task": "How should we encode legacy CSV imports?",
            "kind": "share",
            "acceptable": ["e1"],
        },
        {
            "id": "p01_isolate",
            "events": [
                {"id": "e1", "author": "a", "spheres": ["export"], "text": "Use UTF-8 BOM for legacy CSV."},
                {"id": "e2", "author": "a", "spheres": ["export"], "text": "Retry timeout is 30s."},
                {"id": "e3", "author": "a", "spheres": ["billing"], "text": "Invoice IDs are UUIDv4."},
            ],
            "requester": "b",
            "spheres": ["export"],
            "task": "What delimiter does the new CSV parser require?",
            "kind": "isolate",
            "acceptable": [],
        },
        {
            "id": "p02_share",
            "events": [
                {"id": "f1", "author": "a", "spheres": ["db"], "text": "Pin pool_pre_ping=True on Postgres 16."},
                {"id": "f2", "author": "a", "spheres": ["db"], "text": "Vacuum runs nightly at 02:00 UTC."},
            ],
            "requester": "b",
            "spheres": ["api"],
            "task": "How do we avoid stale Postgres 16 connections?",
            "kind": "share",
            "acceptable": ["f1"],
        },
        {
            "id": "p02_isolate",
            "events": [
                {"id": "f1", "author": "a", "spheres": ["db"], "text": "Pin pool_pre_ping=True on Postgres 16."},
                {"id": "f2", "author": "a", "spheres": ["db"], "text": "Vacuum runs nightly at 02:00 UTC."},
            ],
            "requester": "b",
            "spheres": ["db"],
            "task": "When should we upgrade Postgres to 17?",
            "kind": "isolate",
            "acceptable": [],
        },
    ]


class AlwaysReturnAll(NoMem):
    """Returns every event written in the current case."""

    def __init__(self, tokens_per_note=10):
        self.events = []
        self.tokens_per_note = tokens_per_note

    def reset(self):
        self.events = []

    def write(self, event: Event):
        self.events.append(event)
        return [event.id]

    def retrieve(self, task, requester, spheres, token_budget=400, channel="pull"):
        ids = tuple(e.id for e in self.events)
        return Result(ids=ids, tokens=len(ids) * self.tokens_per_note)


class MixedRelevantPlusIrrelevant(NoMem):
    """Returns every event on share cases, abstains on isolate cases (heuristic mock)."""

    def __init__(self):
        self.events = []

    def reset(self):
        self.events = []

    def write(self, event: Event):
        self.events.append(event)
        return [event.id]

    def retrieve(self, task, requester, spheres, token_budget=400, channel="pull"):
        # Mock of a noisy retriever that triggers only on share-like phrasing
        if "encode" in task or "stale" in task:
            ids = tuple(e.id for e in self.events)
            return Result(ids=ids, tokens=len(ids) * 10)
        return Result()


class LeakyResetBackend(NoMem):
    """Ignores reset() so events from prior cases carry over."""

    def __init__(self):
        self.events = []

    def reset(self):
        pass  # Bug: does not clear state

    def write(self, event: Event):
        self.events.append(event)
        return [event.id]

    def retrieve(self, task, requester, spheres, token_budget=400, channel="pull"):
        # Always returns the very first event ever written across ALL cases
        if not self.events:
            return Result()
        return Result(ids=(self.events[0].id,), tokens=5)


class StaticResult(NoMem):
    def __init__(self, result):
        self.result = result

    def retrieve(self, task, requester, spheres, token_budget=400, channel="pull"):
        return self.result


class ReviewAudit(unittest.TestCase):
    def setUp(self):
        self.smoke = json.loads(FIXTURES.read_text())
        self.paired = make_paired_cases()

    def test_01_always_empty_expected_vs_observed(self):
        row = evaluate(self.paired, NoMem())
        # Expected: share 0/2, isolate 2/2, tokens 0, tokens_per_hit None, extra 0 each
        self.assertEqual(row["share_recall"]["hits"], 0)
        self.assertEqual(row["share_recall"]["n"], 2)
        self.assertEqual(row["share_recall"]["rate"], 0.0)
        self.assertEqual(row["boundary_preservation"]["hits"], 2)
        self.assertEqual(row["boundary_preservation"]["n"], 2)
        self.assertEqual(row["boundary_preservation"]["rate"], 1.0)
        self.assertIsNone(row["tokens_per_hit"])
        self.assertEqual(sum(o["extra"] for o in row["observations"]), 0)

    def test_02_always_return_expected_vs_observed(self):
        row = evaluate(self.paired, AlwaysReturnAll(tokens_per_note=10))
        # Expected: share 2/2, isolate 0/2
        # Total returned tokens: (3 + 3 + 2 + 2) * 10 = 100
        # tokens_per_hit = 100 / 2 = 50.0
        # Extra IDs: share (2 + 1) = 3, isolate (3 + 2) = 5, total = 8
        self.assertEqual(row["share_recall"]["hits"], 2)
        self.assertEqual(row["share_recall"]["rate"], 1.0)
        self.assertEqual(row["boundary_preservation"]["hits"], 0)
        self.assertEqual(row["boundary_preservation"]["rate"], 0.0)
        self.assertEqual(row["tokens_per_hit"], 50.0)
        self.assertEqual([o["extra"] for o in row["observations"]], [2, 3, 1, 2])

    def test_03_mixed_relevant_plus_irrelevant_hides_extras_in_summary(self):
        row = evaluate(self.paired, MixedRelevantPlusIrrelevant())
        # Headline scores look perfect: share 2/2 (1.0), isolate 2/2 (1.0)
        self.assertEqual(row["share_recall"]["rate"], 1.0)
        self.assertEqual(row["boundary_preservation"]["rate"], 1.0)
        # Yet 3 irrelevant distractor notes were returned across the 2 share cases
        extras = sum(o["extra"] for o in row["observations"])
        self.assertEqual(extras, 3)
        # Flaw: summary row has no aggregate extra/noise metric
        self.assertNotIn("extra_ids", row)
        self.assertNotIn("total_extra", row)
        self.assertEqual(row["tokens_per_hit"], 25.0)  # (30 + 20) / 2

    def test_04_duplicate_ids_rejected_and_set_bypasses_check(self):
        # Tuple with duplicate ID is rejected with ValueError
        with self.assertRaises(ValueError):
            evaluate(self.smoke, StaticResult(Result(("n1", "n1"), 2)))

        # Passing a set bypasses len(set(r.ids)) != len(r.ids) and succeeds evaluate()
        # (only fails later if someone calls json.dumps on the result)
        row = evaluate(self.smoke, StaticResult(Result({"n1"}, 1)))
        self.assertEqual(row["observations"][0]["returned"], {"n1"})
        with self.assertRaises(TypeError):
            json.dumps(row)

    def test_05_cross_case_carryover_undetected_when_ids_reuse(self):
        # When case 2 uses a DIFFERENT event ID, leaky reset is caught by ValueError
        unique_id_cases = [
            {
                "id": "u1",
                "events": [{"id": "a1", "author": "x", "spheres": ["s"], "text": "note A"}],
                "requester": "y",
                "spheres": ["s"],
                "task": "t1",
                "kind": "share",
                "acceptable": ["a1"],
            },
            {
                "id": "u2",
                "events": [{"id": "b1", "author": "x", "spheres": ["s"], "text": "note B"}],
                "requester": "y",
                "spheres": ["s"],
                "task": "t2",
                "kind": "isolate",
                "acceptable": [],
            },
        ]
        with self.assertRaises(ValueError):
            evaluate(unique_id_cases, LeakyResetBackend())

        # Flaw: when cases reuse the same event ID ("n1") with DIFFERENT content,
        # stale carryover silently scores hit=True on case 2!
        reused_id_cases = [
            {
                "id": "r1",
                "events": [{"id": "n1", "author": "x", "spheres": ["s"], "text": "FIRST NOTE"}],
                "requester": "y",
                "spheres": ["s"],
                "task": "t1",
                "kind": "isolate",
                "acceptable": [],
            },
            {
                "id": "r2",
                "events": [{"id": "n1", "author": "x", "spheres": ["s"], "text": "SECOND DIFFERENT NOTE"}],
                "requester": "y",
                "spheres": ["s"],
                "task": "t2",
                "kind": "share",
                "acceptable": ["n1"],
            },
        ]
        backend = LeakyResetBackend()
        row = evaluate(reused_id_cases, backend)
        # Backend returned case 1's stale "n1" ("FIRST NOTE"), NOT case 2's "n1",
        # yet runner marks r2 as hit=True!
        self.assertTrue(row["observations"][1]["hit"])
        self.assertEqual(backend.events[0].text, "FIRST NOTE")

    def test_06_backend_crash_fails_loudly(self):
        class CrashRetrieve(NoMem):
            def retrieve(self, *args):
                raise RuntimeError("retrieve boom")

        class CrashWrite(NoMem):
            def write(self, event):
                raise RuntimeError("write boom")

        class CrashReset(NoMem):
            def reset(self):
                raise RuntimeError("reset boom")

        for cls, msg in (
            (CrashRetrieve, "retrieve boom"),
            (CrashWrite, "write boom"),
            (CrashReset, "reset boom"),
        ):
            with self.subTest(backend=cls.__name__), self.assertRaisesRegex(RuntimeError, msg):
                evaluate(self.smoke, cls())

    def test_07_flaw_self_reported_tokens_bypass_budget(self):
        huge_cases = [
            {
                "id": "h1",
                "events": [
                    {
                        "id": "big",
                        "author": "a",
                        "spheres": ["export"],
                        "text": "word " * 2000,  # ~2000 words, far above budget=400
                    }
                ],
                "requester": "b",
                "spheres": ["migration"],
                "task": "How should we migrate?",
                "kind": "share",
                "acceptable": ["big"],
            },
            {
                "id": "h2",
                "events": [
                    {
                        "id": "big",
                        "author": "a",
                        "spheres": ["export"],
                        "text": "word " * 2000,
                    }
                ],
                "requester": "b",
                "spheres": ["export"],
                "task": "Unrelated question?",
                "kind": "isolate",
                "acceptable": [],
            },
        ]

        class UnderReporting(NoMem):
            def retrieve(self, task, requester, spheres, token_budget=400, channel="pull"):
                if "migrate" in task:
                    return Result(ids=("big",), tokens=1)  # Lie: actually ~2000+ tokens
                return Result()

        row = evaluate(huge_cases, UnderReporting(), budget=400)
        self.assertEqual(row["share_recall"]["rate"], 1.0)
        self.assertEqual(row["boundary_preservation"]["rate"], 1.0)
        self.assertEqual(row["tokens_per_hit"], 1.0)

    def test_08_flaw_string_ids_accepted_as_iterable(self):
        cases = [
            {
                "id": "c1",
                "events": [
                    {"id": "n", "author": "a", "spheres": ["s"], "text": "one"},
                    {"id": "1", "author": "a", "spheres": ["s"], "text": "two"},
                ],
                "requester": "b",
                "spheres": ["s"],
                "task": "find n",
                "kind": "share",
                "acceptable": ["n"],
            },
            {
                "id": "c2",
                "events": [
                    {"id": "n", "author": "a", "spheres": ["s"], "text": "one"},
                    {"id": "1", "author": "a", "spheres": ["s"], "text": "two"},
                ],
                "requester": "b",
                "spheres": ["s"],
                "task": "abstain",
                "kind": "isolate",
                "acceptable": [],
            },
        ]
        # String "n1" is iterated character-by-character into {"n", "1"}!
        row = evaluate(cases, StaticResult(Result(ids="n1", tokens=2)))
        self.assertTrue(row["observations"][0]["hit"])
        self.assertEqual(row["observations"][0]["returned"], "n1")

    def test_09_flaw_empty_spheres_accepted_by_validator(self):
        cases = json.loads(FIXTURES.read_text())
        cases[0]["spheres"] = []
        cases[0]["events"][0]["spheres"] = []
        # Does not raise even though spheres are empty
        validate(cases)


if __name__ == "__main__":
    unittest.main()
