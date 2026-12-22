import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from memengine.graph import Graph
from memengine.notes import Edge
from memengine.retrieval import search
from memengine.vault import Vault
from tests.test_vault import example


class Knowledge(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.v = Vault(Path(tmp.name))
        self.add(example())

    def add(self, note):
        self.v.write(note)
        self.v.receipt(note.id, "r", "synthetic", 0)

    def ids(self, task="CSV", **options):
        return [c["id"] for c in search(self.v, task, "r", **options)["cards"]]

    def test_conditional_improvement(self):
        self.add(example("next", conditions=("v3",), edges=(Edge("IMPROVES_ON", "base"),)))
        self.assertEqual(self.ids(), ["base"])
        self.assertEqual(self.ids(conditions=["v2"]), ["base"])
        self.assertEqual(self.ids(conditions=["v3"]), ["next"])
        self.assertEqual(self.ids(conditions=["v3"], disabled=["IMPROVES_ON"]), ["next"])

    def test_supersession_requires_evidence(self):
        self.v.write(example("new", edges=(Edge("SUPERSEDES", "base"),)))
        self.assertEqual(self.ids(), ["base"])
        self.v.receipt("new", "r", "synthetic", 0)
        self.assertEqual(self.ids(), ["new"])
        self.assertEqual(search(self.v, "csv", "other")["cards"], [])

    def test_contradictions_atomic(self):
        one = search(self.v, "csv", "r")["tokens"]
        self.add(example("other", edges=(Edge("CONTRADICTS", "base"),)))
        self.assertEqual(self.ids(budget=one), [])
        cards = search(self.v, "csv", "r")["cards"]
        self.assertEqual(len(cards), 2)
        self.assertTrue(all(c["conflict"] for c in cards))

    def test_cycle_and_traversal(self):
        with self.assertRaisesRegex(ValueError, "cycle"):
            Graph({"a": example("a", derived_from=("b",)), "b": example("b", derived_from=("a",))})
        self.add(example("b", derived_from=("base",)))
        self.add(example("c", edges=(Edge("DEPENDS_ON", "b"),)))
        graph = Graph(self.v.notes())
        self.assertEqual(graph.traverse(["base"]), {"base": 0, "b": 1, "c": 2})
        self.assertEqual(graph.traverse(["base"], disabled=["LINEAGE"]), {"base": 0})
        self.assertEqual(graph.traverse(["base"], limit=2), {"base": 0, "b": 1})

    def test_gates(self):
        self.assertEqual(self.ids("csv xyz", channel="push"), [])
        self.assertEqual(self.ids("csv xyz", channel="pull"), ["base"])
        self.assertEqual(self.ids("csv xyz", threshold=0.51), [])
        self.assertEqual(self.ids("unrelated", threshold=0), [])
        self.assertEqual(self.ids(budget=0), [])
        for i in range(4):
            self.add(example("n" + str(i)))
        self.assertEqual(len(self.ids()), 3)
        for bad in (float("nan"), -0.1, True, 1.1):
            with self.assertRaises(ValueError):
                self.ids(threshold=bad)
