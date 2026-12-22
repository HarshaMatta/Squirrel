import copy
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from eval.sweep import check_config, regressions, sweep


class Sweep(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)
        self.config = dict(version=1, split="engineering", seed=4, budgets=[0, 400],
                           distractor_tokens=[0, 400], arms=["oracle", "naive_full_share",
                                                            "hybrid_rerank", "human_handoff"])

    def test_resume_and_reproducibility(self):
        report = sweep(self.config, self.out)
        self.assertEqual(len(report["rows"]), 8)
        self.assertEqual(len(report["deferred"]), 2)
        self.assertEqual(report, json.loads((self.out / "report.json").read_bytes()))
        with patch("eval.sweep.measure", side_effect=AssertionError):
            self.assertEqual(report, sweep(self.config, self.out))
        with self.assertRaisesRegex(ValueError, "manifest"):
            sweep(dict(self.config, seed=5), self.out)
        part = self.out / "oracle-0-0.json"
        part.write_bytes(part.read_bytes().replace(b'"hit":false', b'"hit":true'))
        with self.assertRaisesRegex(ValueError, "checkpoint"):
            sweep(self.config, self.out)

    def test_resume_interrupted(self):
        from eval.controls import measure

        def interrupted(cases, arm, budget):
            if arm != "oracle":
                raise RuntimeError("interrupted")
            return measure(cases, arm, budget)

        with patch("eval.sweep.measure", side_effect=interrupted):
            with self.assertRaises(RuntimeError):
                sweep(self.config, self.out)
        self.assertFalse((self.out / "report.json").exists())
        with patch("eval.sweep.measure", wraps=measure) as run:
            sweep(self.config, self.out)
            self.assertEqual(run.call_count, 7)

    def test_paired_losses(self):
        old = sweep(self.config, self.out)
        new = copy.deepcopy(old)
        new["rows"][0]["observations"][0]["extra"] += 1
        self.assertEqual(len(regressions(old, new)), 1)
        new["manifest"]["tokenizer"] = "other"
        with self.assertRaises(ValueError):
            regressions(old, new)

    def test_invalid(self):
        for change in (dict(arms=["bogus"]), dict(budgets=[False]), dict(budgets=[1, 1]),
                       dict(split="heldout"), dict(seed="one"), dict(arms=["hybrid_rerank"])):
            with self.assertRaises(ValueError):
                check_config(self.config | change)

    def test_inconsistent_metrics_never_checkpoint(self):
        from eval.controls import measure

        def defective(*args):
            row = measure(*args)
            row["total_tokens"] = True
            return row

        with patch("eval.sweep.measure", side_effect=defective), self.assertRaises(ValueError):
            sweep(self.config, self.out)
        self.assertEqual([p.name for p in self.out.iterdir()], ["manifest.json"])

    def test_rehashed_bad_checkpoint(self):
        from eval.sweep import digest
        report = sweep(self.config, self.out)
        part = self.out / "oracle-400-0.json"
        data = json.loads(part.read_bytes())
        row = data["row"]
        row["observations"][0]["write_ms"] = -1
        key = {k: row[k] for k in ("arm", "noise", "budget")}
        data["checksum"] = digest([report["manifest"], key, row])
        part.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "duration"):
            sweep(self.config, self.out)

    def test_mixed_noise_is_paired_and_budgeted(self):
        from eval.runner import FIXTURES
        from eval.sweep import engineering_cases
        from memengine.baselines import count

        cases = json.loads(FIXTURES.read_bytes())
        mixed = engineering_cases(cases, 201, 19, "mixed")
        self.assertEqual(mixed[0]["events"], mixed[1]["events"])
        self.assertEqual(len(mixed[0]["events"]), 12)
        self.assertEqual(sum(count(e["text"]) for e in mixed[0]["events"]
                             if e["author"] == "synthetic"), 201)
        self.assertEqual(len(cases[0]["events"]), 1)

    def test_duplicate_pairs_fail(self):
        report = sweep(self.config, self.out)
        report["rows"].append(report["rows"][0])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            regressions(report, report)
