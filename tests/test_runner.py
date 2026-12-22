import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from eval.runner import FIXTURES, evaluate, run, validate
from memengine.interface import NoMem, Result


class Stub(NoMem):
    def __init__(self, result):
        self.result = result

    def retrieve(self, *args):
        return self.result


class Harness(unittest.TestCase):
    def setUp(self):
        self.cases = json.loads(FIXTURES.read_text())

    def test_abstention(self):
        row = evaluate(self.cases, NoMem())
        self.assertEqual(row["share_recall"]["rate"], 0)
        self.assertEqual(row["boundary_preservation"]["rate"], 1)
        self.assertIsNone(row["tokens_per_hit"])

    def test_over_sharing(self):
        row = evaluate(self.cases, Stub(Result(("n1",), 10)))
        self.assertEqual(row["share_recall"]["rate"], 1)
        self.assertEqual(row["boundary_preservation"]["rate"], 0)
        self.assertEqual(row["tokens_per_hit"], 20)

    def test_refuse_invalid_results(self):
        for r in (Result(("n1",), 401), Result(("x",), 1), Result(("n1", "n1"), 2),
                  Result(("n1",), 0), Result((), -1)):
            with self.subTest(result=r), self.assertRaises(ValueError):
                evaluate(self.cases, Stub(r))

    def test_duplicate_case(self):
        with self.assertRaises(ValueError):
            validate(self.cases * 2)

    def test_unreachable_gold(self):
        self.cases[0]["acceptable"] = ["unknown"]
        with self.assertRaises(ValueError):
            validate(self.cases)

    def test_label_leak(self):
        self.cases[0]["events"][0]["gold"] = True
        with self.assertRaises(ValueError):
            validate(self.cases)

    def test_missing_group(self):
        with self.assertRaises(ValueError):
            validate(self.cases[:1])

    def test_backend_failure(self):
        class Broken(NoMem):
            def retrieve(self, *args):
                raise RuntimeError("failed")
        with self.assertRaises(RuntimeError):
            evaluate(self.cases, Broken())

    def test_append(self):
        with TemporaryDirectory() as d:
            out = Path(d) / "runs.jsonl"
            run(out)
            run(out)
            rows = [json.loads(line) for line in out.read_text().splitlines()]
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0]["fixture_sha256"], rows[1]["fixture_sha256"])
            self.assertFalse(rows[0]["approved"])
