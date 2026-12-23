"""Unit tests for Project Squirel Memory Intelligence 05 (Relationship Discovery)."""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

from experiments.antigravity import exp_mi05_dataset as ds05
from experiments.antigravity import exp_mi05_relationship_discovery as rd05

OUT_PATH = Path(__file__).resolve().parents[1] / "experiments/antigravity/out_exp_mi05_relationship_discovery.json"


class TestMemoryIntelligence05(unittest.TestCase):
    def setUp(self):
        self.ds = ds05.build_mi05_dataset()

    def test_frozen_dataset_hash_and_no_mi04_shortcuts(self):
        self.assertEqual(self.ds["dataset_sha256"], "54dab2fc5ac3ecc1")
        for conv in self.ds["conversations"]:
            ei = conv["engine_input"]
            self.assertNotIn("gold_edges", ei)
            self.assertNotIn("tasks", ei)
            self.assertNotIn("eval_only", ei)
            scopes = [t["scope"] for t in ei["turns"]]
            # Must contain missing (None) and ambiguous ("general") scopes
            self.assertIn(None, scopes)
            self.assertIn("general", scopes)
            # Zero synthetic rule_xxx_001 numeric identifiers in turn text
            for t in ei["turns"]:
                self.assertIsNone(re.search(r"\b(?:rule|env|smoke_bad)_[a-z]+_\d{3}\b", t["text"]))

    def test_linkers_are_deterministic_and_do_not_mutate_input(self):
        ei = self.ds["conversations"][0]["engine_input"]
        snap = json.dumps(ei, sort_keys=True)
        for name, fn in rd05.LINKERS.items():
            r1 = fn(json.loads(snap))
            r2 = fn(json.loads(snap))
            self.assertEqual(r1, r2, f"{name} is non-deterministic")
        self.assertEqual(json.dumps(ei, sort_keys=True), snap)

    def test_saved_results_confirm_mi04_drop_and_multi_signal_gain(self):
        self.assertTrue(OUT_PATH.is_file())
        out = json.loads(OUT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(out["dataset_sha256"], self.ds["dataset_sha256"])
        res = out["results"]
        self.assertEqual(res["no_relationships"]["micro"]["f1"], 0.0)
        self.assertLess(res["discourse_graph_mi04"]["micro"]["recall"], 0.15)
        self.assertGreater(res["multi_signal_typed_linker"]["micro"]["f1"], res["lexical_cue_linker"]["micro"]["f1"])
        self.assertGreater(res["multi_signal_typed_linker"]["downstream"]["net_utility"], res["no_relationships"]["downstream"]["net_utility"])


if __name__ == "__main__":
    unittest.main()
