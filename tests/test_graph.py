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
        self.v.receipt(note.id, "r", "synthetic", 0, expected_digest=note.digest())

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
        self.v.receipt("new", "r", "synthetic", 0, expected_digest=self.v.read("new").digest())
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

    def test_beam_and_limit_prefer_relevant_candidates(self):
        for key in ("a", "b", "c"):
            self.add(example(key, derived_from=("base",)))
        graph = Graph(self.v.notes())
        self.assertEqual(graph.traverse(["base"], width=2, scores={"c": 1}),
                         {"base": 0, "c": 1, "a": 1})
        self.assertEqual(graph.traverse(["a", "c"], limit=1, scores={"c": 1}), {"c": 0})
        self.assertEqual(graph.traverse(["base"], limit=0), {})
        with self.assertRaises(ValueError):
            graph.traverse(["base"], width=0)

    def test_dependency_cannot_bypass_retirement(self):
        self.add(example("dependent", edges=(Edge("DEPENDS_ON", "base"),)))
        self.add(example("current", edges=(Edge("SUPERSEDES", "base"),)))
        self.assertEqual(self.ids(hops=2), ["current"])

    def test_no_expansion_through_unverified_bridge(self):
        from dataclasses import replace
        self.v.write(example("bridge", derived_from=("base",)))
        self.add(replace(example("remote", derived_from=("bridge",)), summary="one", body="two"))
        self.assertEqual(self.ids(hops=2), ["base"])

    def test_ablate_expansion_without_bypassing_push(self):
        from dataclasses import replace
        self.add(replace(example("remote", derived_from=("base",)), summary="one", body="two"))
        self.assertEqual(self.ids(hops=1), ["base", "remote"])
        self.assertEqual(self.ids(hops=1, disabled=["LINEAGE"]), ["base"])
        self.assertEqual(self.ids(hops=1, channel="push"), ["base"])

    def test_version_specific_chain(self):
        self.add(example("v2", conditions=("v2",), edges=(Edge("IMPROVES_ON", "base"),)))
        self.add(example("v3", conditions=("v3",), edges=(Edge("IMPROVES_ON", "v2"),)))
        self.assertEqual(self.ids(conditions=["v1"], hops=3), ["base"])
        self.assertEqual(self.ids(conditions=["v2"], hops=3), ["v2"])
        self.assertEqual(self.ids(conditions=["v3"], hops=3), ["v3"])
        self.assertEqual(self.ids(hops=3), ["base"])

    def test_distinct_condition_scopes(self):
        nodes = {k: example(k, conditions=(k,), edges=edges)
                 for k, edges in [("v1", ()), ("v2", (Edge("IMPROVES_ON", "v1"),)),
                                  ("v3", (Edge("IMPROVES_ON", "v2"),))]}
        graph = Graph(nodes)
        states = dict.fromkeys(nodes, "VERIFIED")
        for version in nodes:
            self.assertEqual(graph.active(states, {version}), {version})
        self.assertFalse(graph.active(states, set()))

    def test_session_tracks_external_mutation_and_receipts(self):
        from memengine.retrieval import SearchSession
        session = SearchSession(self.v)
        other = Vault(self.v.root)
        for rev in ("r", "r", "other", "r"):
            self.assertEqual(search(session, "csv", rev), search(self.v, "csv", rev))
        other.receipt("base", "r", "failing check", 1, expected_digest=other.read("base").digest())
        self.assertEqual(search(session, "csv", "r")["cards"], [])
        self.add(example("next"))
        self.assertEqual(search(session, "csv", "r")["cards"][0]["id"], "next")
        path = self.v.root / "notes/next.md"
        path.write_bytes(path.read_bytes().replace(b"BOM", b"XYZ"))
        self.assertEqual(search(session, "csv", "r")["cards"], [])

    def test_session_detects_inconsistent_snapshot(self):
        from unittest.mock import patch
        from memengine.retrieval import SearchSession
        session = SearchSession(self.v)
        with patch.object(session, "_fingerprint", side_effect=[1, 2]), self.assertRaises(RuntimeError):
            search(session, "csv", "r")
