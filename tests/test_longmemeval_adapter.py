"""Synthetic offline validation tests for the LongMemEval adapter scaffold."""
from __future__ import annotations

import unittest

from longmemeval_adapter import (
    build_ingestable_sources,
    retrieve_for_example,
    score_retrieval,
)


class _DeterministicProvider:
    dimension = 4

    def __init__(self):
        self.inputs = []

    def identity(self):
        return "synthetic-offline-4d"

    def embed(self, inputs):
        self.inputs.extend(inputs)
        # Simple deterministic bag-of-keywords embedding for offline testing only.
        vocab = ("espresso", "seattle", "train", "release")
        out = []
        for text in inputs:
            low = text.lower()
            vec = [float(low.count(w) + 0.01) for w in vocab]
            out.append(vec)
        return out


def _turn(role: str, content: str) -> dict:
    return {"role": role, "content": content}


class LongMemEvalAdapterTest(unittest.TestCase):
    def test_label_isolation_and_categories(self):
        long_pad = " ".join(f"detail_{i:02d}_note" for i in range(110))
        examples = [
            {
                "question_id": "q_ext",
                "question_type": "extraction",
                "question": "Which espresso grinder did I buy?",
                "answer": "SECRET_ANSWER_GRINDER_CANARY",
                "answer_session_ids": ["s_ext_1"],
                "haystack_session_ids": ["s_ext_1", "s_ext_2"],
                "haystack_dates": ["2026-01-01", "2026-01-02"],
                "haystack_sessions": [
                    [_turn("user", f"I bought a conical espresso grinder. {long_pad}")],
                    [_turn("user", "The weather was sunny today.")],
                ],
            },
            {
                "question_id": "q_upd",
                "question_type": "update",
                "question": "Which train line do I take to Seattle?",
                "answer": "SECRET_ANSWER_TRAIN_CANARY",
                "answer_session_ids": ["s_upd_v2"],
                "session_updates": {"s_upd_v2": "s_upd_v1"},
                "haystack_session_ids": ["s_upd_v1", "s_upd_v2"],
                "haystack_dates": ["2026-02-01", "2026-02-10"],
                "haystack_sessions": [
                    [_turn("user", "I take the old red train line to Seattle.")],
                    [_turn("user", "Update: I now take the new blue train line to Seattle.")],
                ],
            },
            {
                "question_id": "q_multi",
                "question_type": "multi-session",
                "question": "What are both parts of the release checklist?",
                "answer": "SECRET_ANSWER_MULTI_CANARY",
                "answer_session_ids": ["s_m1", "s_m2"],
                "haystack_session_ids": ["s_m1", "s_m2", "s_m3"],
                "haystack_dates": ["2026-03-01", "2026-03-02", "2026-03-03"],
                "haystack_sessions": [
                    [_turn("user", "First release step: freeze schema.")],
                    [_turn("user", "Second release step: verify rollback.")],
                    [_turn("assistant", "Unrelated note about lunch.")],
                ],
            },
            {
                "question_id": "q_abs",
                "question_type": "abstention",
                "question": "What is my favorite submarine movie?",
                "answer": "SECRET_ANSWER_ABSTENTION_CANARY",
                "answer_session_ids": [],
                "haystack_session_ids": ["s_a1"],
                "haystack_dates": ["2026-04-01"],
                "haystack_sessions": [
                    [_turn("user", "I prefer espresso in the morning.")],
                ],
            },
        ]

        results = []
        provider = _DeterministicProvider()
        for ex in examples:
            sources = build_ingestable_sources(ex)
            joined_sources = " ".join(s.content + " " + s.source_id for s in sources)
            self.assertNotIn("SECRET_ANSWER_", joined_sources)
            self.assertNotIn(ex["answer"], joined_sources)

            res = retrieve_for_example(sources, ex["question"], provider=provider)
            results.append(res)

            # Canary must never enter provider inputs or cache keys.
            self.assertNotIn(ex["answer"], " ".join(provider.inputs))
            self.assertNotIn(ex["answer"], " ".join(res["cache_keys"]))

        # Long first session expands ref == 0 cleanly via expansion_render.py.
        self.assertIn("s_ext_1", results[0]["delivered_sessions"])
        self.assertEqual(results[0]["zero_ref_expanded"], 1)
        self.assertIn("evidence", results[0]["card_statuses"])

        # Update supersedes s_upd_v1 with s_upd_v2 on the same logical source.
        self.assertEqual(results[1]["delivered_sessions"], ["s_upd_v2"])
        self.assertNotIn("s_upd_v1", results[1]["delivered_sessions"])

        # Multi-session recovers both required sessions.
        self.assertTrue({"s_m1", "s_m2"} <= set(results[2]["delivered_sessions"]))

        scores = score_retrieval(examples, results, k=10)
        self.assertEqual(scores["overall_non_empty"]["n"], 3)
        self.assertEqual(scores["overall_non_empty"]["recall_k"], 1.0)
        self.assertEqual(scores["overall_non_empty"]["complete_delivery"], 1.0)
        # Abstention is reported separately — never folded into recall denominator.
        self.assertEqual(scores["abstention"]["n"], 1)
        self.assertEqual(scores["by_category"]["extraction"]["n"], 1)
        self.assertEqual(scores["by_category"]["update"]["n"], 1)
        self.assertEqual(scores["by_category"]["multi-session"]["n"], 1)

    def test_malformed_example_and_roles_fail_loudly(self):
        with self.assertRaises(ValueError):
            build_ingestable_sources({"haystack_sessions": [], "haystack_dates": ["d"], "haystack_session_ids": []})
        with self.assertRaises(ValueError):
            build_ingestable_sources(
                {
                    "haystack_sessions": [[_turn("hacker", "hi")]],
                    "haystack_dates": ["2026-01-01"],
                    "haystack_session_ids": ["s1"],
                }
            )


if __name__ == "__main__":
    unittest.main()
