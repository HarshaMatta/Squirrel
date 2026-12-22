import unittest
from unittest.mock import patch

from memengine.baselines import BM25Latest, NaiveFullShare, REGISTRY, count, pack, register, serialize
from memengine.interface import Event, NoMem, Result


def note(key, text):
    return Event(key, "a", text, ("test",))


class Baselines(unittest.TestCase):
    def test_registry(self):
        with patch.dict(REGISTRY):
            register("example", NoMem)
            self.assertIsNot(REGISTRY["example"](), REGISTRY["example"]())
            for name in ("example", "oracle", "hybrid_rerank", "human_handoff", "../bad"):
                with self.assertRaises(ValueError):
                    register(name, NoMem)

    def test_exact_fit(self):
        first, second = note("one", "ü\n🌍 !"), note("two", "x")
        self.assertEqual(count("ü 🌍 !"), 3)
        cost = count(serialize(first))
        self.assertGreater(cost, count(first.text))
        self.assertEqual(pack([first, second], cost - 1), Result())
        self.assertEqual(pack([first, second], cost), Result(("one",), cost))
        self.assertEqual(pack([first], 0), Result())
        self.assertEqual(pack([first, second], 400).tokens, count(serialize(first) + serialize(second)))

    def test_order_and_reset(self):
        for cls in (NaiveFullShare, BM25Latest):
            arm = cls()
            arm.write(note("a", "fix"))
            self.assertEqual(arm.retrieve("FIX", "b", ()).ids, ("a",))
            arm.write(note("z", "fix"))
            order = ("z", "a") if cls is BM25Latest else ("a", "z")
            self.assertEqual(arm.retrieve("FIX", "b", ()).ids, order)
            self.assertEqual(arm.read("z").text, "fix")
            with self.assertRaises(ValueError):
                arm.write(note("z", "other"))
            with self.assertRaises(ValueError):
                arm.retrieve("fix", "b", (), channel="push")
            arm.reset()
            self.assertEqual(arm.retrieve("fix", "b", ()), Result())

    def test_bm25_term_frequency_and_length(self):
        arm = BM25Latest()
        for key, text in [("a", "fix fix"), ("b", "fix one two three"), ("c", "!!!")]:
            arm.write(note(key, text))
        self.assertEqual(arm.retrieve("fix fix", "b", ()).ids, ("a", "b"))
        self.assertEqual(arm.retrieve("unseen", "b", ()), Result())
        self.assertEqual(arm.retrieve("!!!", "b", ()), Result())

    def test_long_tokens_and_numbers(self):
        self.assertEqual(count("x" * 1600), 320)
        self.assertEqual(count("1234567"), 3)
        self.assertEqual(count("abc_DEF-7"), 5)
        huge = [note("a", "x" * 1600), note("b", "y" * 1600)]
        self.assertEqual(pack(huge, 400).ids, ("a",))

    def test_direct_budget_contract(self):
        for cls in REGISTRY.values():
            with self.assertRaises(ValueError):
                cls().retrieve("task", "b", (), True)
