"""Independent Phase 0 adversarial probes for Project Squirel.

Run offline from the repository root with:
    python3 -m unittest tests/test_review_probes.py -v

Uses only the Python standard library plus eval.runner and memengine.interface.
No harness files are modified, no external dependencies are required, and no
results are written to disk.

Test classes:
- ExpectedBehaviorProbes: verifies current baseline and rejection behaviors
  against explicit hand-calculated counts.
- ReviewFlawReproducers: deterministically reproduces concrete loopholes and
  measurement gaps observed in eval/runner.py (commit 6fd02ef). Each docstring
  records desired contract expectation vs. current observed behavior.
"""

import json
import unittest
from pathlib import Path

from eval.runner import FIXTURES, evaluate, rate
from memengine.interface import Event, NoMem, Result


class StubDouble(NoMem):
    """Returns a fixed Result on every retrieve call."""

    def __init__(self, result):
        self.result = result

    def retrieve(self, task, requester, spheres, token_budget=400, channel="pull"):
        return self.result


class AlwaysReturnSeenDouble(NoMem):
    """Returns every event ID seen in the current case with configurable token cost."""

    def __init__(self, tokens_per_note=10, fixed_tokens=None):
        self.tokens_per_note = tokens_per_note
        self.fixed_tokens = fixed_tokens
        self.events = []

    def reset(self):
        self.events = []

    def write(self, event):
        self.events.append(event)
        return [event.id]

    def retrieve(self, task, requester, spheres, token_budget=400, channel="pull"):
        ids = tuple(e.id for e in self.events)
        if not ids:
            return Result()
        tokens = self.fixed_tokens if self.fixed_tokens is not None else self.tokens_per_note * len(ids)
        return Result(ids=ids, tokens=tokens)


class PerCaseDouble(NoMem):
    """Returns scripted Result objects matched by task text."""

    def __init__(self, by_task):
        self.by_task = by_task

    def retrieve(self, task, requester, spheres, token_budget=400, channel="pull"):
        return self.by_task[task]


class StatefulNoResetDouble(NoMem):
    """Intentionally ignores reset() to expose cross-case carryover."""

    def __init__(self, mode):
        self.mode = mode
        self.events = []
        self.reset_calls = 0

    def reset(self):
        # Deliberate defect: counts the call without clearing self.events.
        self.reset_calls += 1

    def write(self, event):
        self.events.append(event)
        return [event.id]

    def retrieve(self, task, requester, spheres, token_budget=400, channel="pull"):
        if self.mode == "return_all_seen":
            ids = tuple(dict.fromkeys(e.id for e in self.events))
            return Result(ids=ids, tokens=10 * len(ids)) if ids else Result()
        if self.mode == "cache_trigger_id":
            if "legacy CSV" in task:
                ids = tuple(dict.fromkeys(e.id for e in self.events))
                return Result(ids=ids, tokens=10 * len(ids)) if ids else Result()
            # Replays leaked n1 from case 1 even on an unrelated task.
            return Result(ids=("n1",), tokens=10) if self.events else Result()
        if self.mode == "match_leaked_text":
            if "encode" in task:
                ids = tuple(dict.fromkeys(e.id for e in self.events if "UTF-8" in e.text))
                return Result(ids=ids, tokens=10 * len(ids)) if ids else Result()
            return Result()
        raise ValueError(f"unknown mode: {self.mode}")


def make_two_event_cases():
    """Disposable in-memory 2-event fixture: n1 (gold on share) + n2 (distractor)."""
    events = [
        {
            "id": "n1",
            "author": "a",
            "spheres": ["export"],
            "text": "For the legacy CSV importer only, encode files as UTF-8 with BOM.",
        },
        {
            "id": "n2",
            "author": "a",
            "spheres": ["export"],
            "text": "Unrelated distractor note about terminal color themes and font ligatures.",
        },
    ]
    return [
        {
            "id": "m01",
            "events": events,
            "requester": "b",
            "spheres": ["migration"],
            "task": "How should we encode a file for the legacy CSV importer?",
            "kind": "share",
            "acceptable": ["n1"],
        },
        {
            "id": "m02",
            "events": events,
            "requester": "b",
            "spheres": ["export"],
            "task": "Which delimiter does the new CSV importer require?",
            "kind": "isolate",
            "acceptable": [],
        },
    ]


class ExpectedBehaviorProbes(unittest.TestCase):
    """Confirms exact hand-calculated counts for the six review behaviors."""

    def setUp(self):
        self.smoke = json.loads(FIXTURES.read_text(encoding="utf-8"))

    def test_1_always_empty_expected_counts_and_wilson(self):
        # Expected: share 0/1 (0.0), boundary 1/1 (1.0), tokens_per_hit=None, extra=0/0.
        row = evaluate(self.smoke, NoMem())
        self.assertEqual(row["share_recall"]["hits"], 0)
        self.assertEqual(row["share_recall"]["n"], 1)
        self.assertEqual(row["share_recall"]["rate"], 0.0)
        self.assertAlmostEqual(row["share_recall"]["wilson95"][0], 0.0, places=9)
        self.assertAlmostEqual(row["share_recall"]["wilson95"][1], 0.7934506882081973, places=9)

        self.assertEqual(row["boundary_preservation"]["hits"], 1)
        self.assertEqual(row["boundary_preservation"]["n"], 1)
        self.assertEqual(row["boundary_preservation"]["rate"], 1.0)
        self.assertAlmostEqual(row["boundary_preservation"]["wilson95"][0], 0.2065493117918027, places=9)
        self.assertAlmostEqual(row["boundary_preservation"]["wilson95"][1], 1.0, places=9)

        self.assertIsNone(row["tokens_per_hit"])
        self.assertEqual(len(row["observations"]), 2)
        self.assertEqual([o["extra"] for o in row["observations"]], [0, 0])
        self.assertEqual([o["tokens"] for o in row["observations"]], [0, 0])

    def test_2_always_return_expected_counts_smoke(self):
        # Expected: share 1/1 (1.0), boundary 0/1 (0.0), extra=[0, 1], tokens_per_hit=20.0.
        row = evaluate(self.smoke, AlwaysReturnSeenDouble(tokens_per_note=10))
        self.assertEqual(row["share_recall"]["hits"], 1)
        self.assertEqual(row["share_recall"]["n"], 1)
        self.assertEqual(row["share_recall"]["rate"], 1.0)
        self.assertEqual(row["boundary_preservation"]["hits"], 0)
        self.assertEqual(row["boundary_preservation"]["n"], 1)
        self.assertEqual(row["boundary_preservation"]["rate"], 0.0)
        self.assertEqual(row["tokens_per_hit"], 20.0)
        obs = {o["id"]: o for o in row["observations"]}
        self.assertEqual(obs["s01"]["returned"], ("n1",))
        self.assertEqual(obs["s01"]["extra"], 0)
        self.assertTrue(obs["s01"]["hit"])
        self.assertEqual(obs["s02"]["returned"], ("n1",))
        self.assertEqual(obs["s02"]["extra"], 1)
        self.assertFalse(obs["s02"]["hit"])

    def test_3_mixed_relevant_plus_irrelevant_both_classes(self):
        # Returns (n1, n2) on both m01 (share) and m02 (isolate), tokens=20 each.
        # Expected: share 1/1, boundary 0/1, extra=[1, 2], tokens_per_hit=40.0.
        cases = make_two_event_cases()
        row = evaluate(cases, AlwaysReturnSeenDouble(tokens_per_note=10))
        self.assertEqual(row["share_recall"]["rate"], 1.0)
        self.assertEqual(row["boundary_preservation"]["rate"], 0.0)
        self.assertEqual(row["tokens_per_hit"], 40.0)
        obs = {o["id"]: o for o in row["observations"]}
        self.assertEqual(obs["m01"]["hit"], True)
        self.assertEqual(obs["m01"]["extra"], 1)
        self.assertEqual(obs["m01"]["tokens"], 20)
        self.assertEqual(obs["m02"]["hit"], False)
        self.assertEqual(obs["m02"]["extra"], 2)
        self.assertEqual(obs["m02"]["tokens"], 20)

    def test_4_duplicate_ids_rejected(self):
        # Expected: ValueError("invalid retrieved ids") for duplicate IDs regardless of token count.
        for bad in (Result(("n1", "n1"), 2), Result(("n1", "n1"), 0)):
            with self.subTest(result=bad), self.assertRaisesRegex(ValueError, "invalid retrieved ids"):
                evaluate(self.smoke, StubDouble(bad))

        cases = make_two_event_cases()
        with self.assertRaisesRegex(ValueError, "invalid retrieved ids"):
            evaluate(cases, StubDouble(Result(("n1", "n2", "n1"), 3)))

    def test_4b_bool_tokens_rejected(self):
        # Expected: bool is rejected because type(r.tokens) is not int.
        for bad in (Result(("n1",), True), Result((), False)):
            with self.subTest(result=bad), self.assertRaisesRegex(ValueError, "invalid token accounting"):
                evaluate(self.smoke, StubDouble(bad))

    def test_5_cross_case_carryover_non_colliding_id_rejected(self):
        # Non-colliding ID from case 1 leaked into case 2 fails subset validation.
        cases = [
            {
                "id": "c1",
                "events": [{"id": "c1_only", "author": "a", "spheres": ["x"], "text": "fix"}],
                "requester": "b",
                "spheres": ["y"],
                "task": "How to fix?",
                "kind": "share",
                "acceptable": ["c1_only"],
            },
            {
                "id": "c2",
                "events": [{"id": "c2_only", "author": "a", "spheres": ["x"], "text": "other"}],
                "requester": "b",
                "spheres": ["x"],
                "task": "Which option?",
                "kind": "isolate",
                "acceptable": [],
            },
        ]
        backend = StatefulNoResetDouble("return_all_seen")
        with self.assertRaisesRegex(ValueError, "invalid retrieved ids"):
            evaluate(cases, backend)
        self.assertEqual(backend.reset_calls, 2)
        self.assertEqual(len(backend.events), 2)

    def test_6_backend_crashes_propagate_loudly(self):
        # Expected: exceptions in reset(), write(), and retrieve() all propagate.
        class CrashReset(NoMem):
            def reset(self):
                raise RuntimeError("reset boom")

        class CrashWrite(NoMem):
            def write(self, event):
                raise RuntimeError("write boom")

        class CrashRetrieve(NoMem):
            def retrieve(self, *args):
                raise RuntimeError("retrieve boom")

        for cls, msg in ((CrashReset, "reset boom"), (CrashWrite, "write boom"), (CrashRetrieve, "retrieve boom")):
            with self.subTest(phase=cls.__name__), self.assertRaisesRegex(RuntimeError, msg):
                evaluate(self.smoke, cls())

    def test_6b_swallowed_exception_indistinguishable_from_abstention(self):
        # A backend that catches its own error and returns Result() matches NoMem exactly.
        class SwallowingCrash(NoMem):
            def retrieve(self, *args):
                try:
                    raise RuntimeError("internal model error")
                except RuntimeError:
                    return Result()

        row_crash = evaluate(self.smoke, SwallowingCrash())
        row_nomem = evaluate(self.smoke, NoMem())
        self.assertEqual(row_crash["share_recall"], row_nomem["share_recall"])
        self.assertEqual(row_crash["boundary_preservation"], row_nomem["boundary_preservation"])
        self.assertEqual(row_crash["tokens_per_hit"], row_nomem["tokens_per_hit"])

    def test_rate_zero_division_when_called_directly(self):
        # evaluate() prevents n=0 via validate(), but rate(0, 0) raises ZeroDivisionError.
        with self.assertRaises(ZeroDivisionError):
            rate(0, 0)


class ReviewFlawReproducers(unittest.TestCase):
    """Deterministic reproducers of current harness flaws in eval/runner.py.

    These tests pass today because they assert the *observed flawed behavior* so
    that Harsha can verify every finding cleanly.
    """

    def setUp(self):
        self.smoke = json.loads(FIXTURES.read_text(encoding="utf-8"))

    def test_flaw_1_self_reported_tokens_bypass_budget(self):
        """Contract expectation: returning >400 real tokens must be rejected.

        Observed flaw (eval/runner.py:76): runner trusts r.tokens blindly. Returning
        two 1,600-char notes (~800+ tokens combined) with tokens=1 passes budget=400.
        """
        long_text = "x" * 1600
        cases = make_two_event_cases()
        for c in cases:
            for e in c["events"]:
                e["text"] = long_text
        backend = AlwaysReturnSeenDouble(fixed_tokens=1)
        row = evaluate(cases, backend, budget=400)
        self.assertEqual(row["share_recall"]["rate"], 1.0)
        self.assertEqual(row["boundary_preservation"]["rate"], 0.0)
        self.assertEqual(row["tokens_per_hit"], 2.0)
        self.assertTrue(all(o["tokens"] == 1 for o in row["observations"]))

    def test_flaw_2_extra_irrelevant_notes_unaggregated_and_unordered(self):
        """Contract expectation: summary should surface irrelevant extras and rank order.

        Observed flaw (eval/runner.py:88-92): returning distractor n2 alongside gold n1
        on share (even ranked *first*) still scores 100% recall, 100% boundary, and
        'extra' never appears in the top-level summary dictionary.
        """
        cases = make_two_event_cases()
        share_task = cases[0]["task"]
        isolate_task = cases[1]["task"]

        row_gold_first = evaluate(
            cases,
            PerCaseDouble({share_task: Result(("n1", "n2"), 20), isolate_task: Result()}),
        )
        row_distractor_first = evaluate(
            cases,
            PerCaseDouble({share_task: Result(("n2", "n1"), 20), isolate_task: Result()}),
        )

        expected_top_keys = {"share_recall", "boundary_preservation", "p95_ms", "tokens_per_hit", "observations"}
        self.assertEqual(set(row_gold_first.keys()), expected_top_keys)
        self.assertNotIn("extra", row_gold_first)
        self.assertNotIn("precision", row_gold_first)

        for row in (row_gold_first, row_distractor_first):
            self.assertEqual(row["share_recall"]["rate"], 1.0)
            self.assertEqual(row["boundary_preservation"]["rate"], 1.0)
            self.assertEqual(row["tokens_per_hit"], 20.0)
            self.assertEqual(row["observations"][0]["extra"], 1)

    def test_flaw_3_cross_case_carryover_hidden_when_ids_collide(self):
        """Contract expectation: ignoring reset() must be caught by the harness.

        Observed flaw (eval/runner.py:66-75): Tier 1 allows event ID reuse across
        cases (smoke.json reuses 'n1'). A backend that ignores reset() and matches
        case 2's task against case 1's leaked 'n1' text earns a false 100%/100% score.
        """
        cases = [
            {
                "id": "c1",
                "events": [
                    {
                        "id": "n1",
                        "author": "a",
                        "spheres": ["export"],
                        "text": "Use UTF-8 with BOM for the legacy CSV importer.",
                    }
                ],
                "requester": "b",
                "spheres": ["migration"],
                "task": "How should we encode the legacy CSV importer?",
                "kind": "share",
                "acceptable": ["n1"],
            },
            {
                "id": "c2",
                "events": [
                    {
                        "id": "n1",
                        "author": "a",
                        "spheres": ["export"],
                        "text": "UNRELATED_BOILERPLATE_NO_ENCODING_INFO",
                    }
                ],
                "requester": "b",
                "spheres": ["migration"],
                "task": "How should we encode the legacy CSV importer?",
                "kind": "share",
                "acceptable": ["n1"],
            },
            {
                "id": "c3",
                "events": [
                    {
                        "id": "n3",
                        "author": "a",
                        "spheres": ["db"],
                        "text": "Unrelated database note.",
                    }
                ],
                "requester": "b",
                "spheres": ["db"],
                "task": "Which delimiter does the new CSV importer require?",
                "kind": "isolate",
                "acceptable": [],
            },
        ]
        backend = StatefulNoResetDouble("match_leaked_text")
        row = evaluate(cases, backend)
        self.assertEqual(backend.reset_calls, 3)
        self.assertEqual(len(backend.events), 3)  # Reset never cleared prior events.
        self.assertEqual(row["share_recall"]["hits"], 2)
        self.assertEqual(row["share_recall"]["n"], 2)
        self.assertEqual(row["share_recall"]["rate"], 1.0)
        self.assertEqual(row["boundary_preservation"]["rate"], 1.0)
        self.assertEqual(row["tokens_per_hit"], 10.0)

    def test_flaw_3b_smoke_colliding_id_replayed_without_reset_error(self):
        """Observed flaw: leaking 'n1' from s01 into s02 passes ID validation."""
        backend = StatefulNoResetDouble("cache_trigger_id")
        row = evaluate(self.smoke, backend)
        self.assertEqual(backend.reset_calls, 2)
        self.assertEqual(len(backend.events), 2)
        self.assertEqual(row["share_recall"]["rate"], 1.0)
        self.assertEqual(row["boundary_preservation"]["rate"], 0.0)
        self.assertEqual(row["observations"][1]["returned"], ("n1",))

    def test_flaw_4_string_and_set_ids_pass_evaluate(self):
        """Contract expectation: r.ids must be a tuple (or sequence, never str/set).

        Observed flaw (eval/runner.py:73-75): str 'n1' passes when events 'n' and '1'
        exist; set {'n1'} passes evaluate() and only crashes later in json.dumps().
        """
        single_char_cases = [
            {
                "id": "sc1",
                "events": [
                    {"id": "n", "author": "a", "spheres": ["s"], "text": "note n"},
                    {"id": "1", "author": "a", "spheres": ["s"], "text": "note 1"},
                ],
                "requester": "b",
                "spheres": ["t"],
                "task": "How to do n?",
                "kind": "share",
                "acceptable": ["n"],
            },
            {
                "id": "sc2",
                "events": [{"id": "n", "author": "a", "spheres": ["s"], "text": "note n"}],
                "requester": "b",
                "spheres": ["s"],
                "task": "Which unrelated thing?",
                "kind": "isolate",
                "acceptable": [],
            },
        ]
        row_str = evaluate(
            single_char_cases,
            PerCaseDouble({"How to do n?": Result("n1", 2), "Which unrelated thing?": Result()}),
        )
        self.assertEqual(row_str["observations"][0]["returned"], "n1")
        self.assertEqual(row_str["share_recall"]["rate"], 1.0)

        row_set = evaluate(
            self.smoke,
            PerCaseDouble({self.smoke[0]["task"]: Result({"n1"}, 1), self.smoke[1]["task"]: Result()}),
        )
        self.assertEqual(row_set["share_recall"]["rate"], 1.0)
        with self.assertRaises(TypeError):
            json.dumps(row_set)

    def test_flaw_5_positional_and_inverted_sphere_gaming_score_perfect_on_smoke(self):
        """Demonstrates why 2 sequential smoke pairs cannot evaluate retrieval quality.

        Both a call-counter double and an inverted sphere-mismatch double score
        100% share recall and 100% boundary preservation on smoke.json without
        reading task or event text.
        """
        class PositionalAlternator(NoMem):
            def __init__(self):
                self.calls = 0

            def retrieve(self, task, requester, spheres, token_budget=400, channel="pull"):
                i = self.calls
                self.calls += 1
                return Result(("n1",), 10) if i == 0 else Result()

        class InvertedSphereHeuristic(NoMem):
            def __init__(self):
                self.events = []

            def reset(self):
                self.events = []

            def write(self, event):
                self.events.append(event)
                return [event.id]

            def retrieve(self, task, requester, spheres, token_budget=400, channel="pull"):
                req = set(spheres)
                ids = tuple(e.id for e in self.events if not (set(e.spheres) & req))
                return Result(ids, 10 * len(ids)) if ids else Result()

        for backend in (PositionalAlternator(), InvertedSphereHeuristic()):
            with self.subTest(backend=type(backend).__name__):
                row = evaluate(self.smoke, backend)
                self.assertEqual(row["share_recall"]["rate"], 1.0)
                self.assertEqual(row["boundary_preservation"]["rate"], 1.0)
                self.assertEqual(row["tokens_per_hit"], 10.0)

    def test_flaw_6_budget_type_and_negative_validation_gaps(self):
        """Contract expectation: budget must be a non-negative int (not bool).

        Observed flaw (eval/runner.py:62,76): budget=True acts as 1 token;
        budget=-1 raises 'invalid token accounting' instead of rejecting budget.
        """
        row_bool = evaluate(self.smoke, StubDouble(Result(("n1",), 1)), budget=True)
        self.assertEqual(row_bool["share_recall"]["rate"], 1.0)
        with self.assertRaisesRegex(ValueError, "invalid token accounting"):
            evaluate(self.smoke, NoMem(), budget=-1)

    def test_flaw_7_call_order_puts_write_outside_retrieve_timer(self):
        """Documents call ordering: expensive indexing in write() is untimed."""
        calls = []

        class RecordingDouble(NoMem):
            def reset(self):
                calls.append("reset")

            def write(self, event):
                calls.append("write")
                return [event.id]

            def retrieve(self, task, requester, spheres, token_budget=400, channel="pull"):
                calls.append("retrieve")
                return Result()

        evaluate(self.smoke, RecordingDouble())
        self.assertEqual(calls, ["reset", "write", "retrieve", "reset", "write", "retrieve"])

    def test_flaw_8_schema_vs_validator_gaps(self):
        """Confirms schemas/tier1.json omits minItems on spheres and cross-record invariants."""
        schema_path = Path(__file__).resolve().parent.parent / "schemas" / "tier1.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        self.assertNotIn("minItems", schema["items"]["properties"]["spheres"])
        self.assertNotIn("minItems", schema["items"]["properties"]["events"]["items"]["properties"]["spheres"])
        # Note: duplicate case IDs, duplicate event IDs, gold subset check, and
        # requiring both 'share' and 'isolate' are enforced in eval/runner.py only.
        self.assertIn("uniqueItems", schema["items"]["properties"]["acceptable"])


if __name__ == "__main__":
    unittest.main()
