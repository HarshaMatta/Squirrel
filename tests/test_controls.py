import json
import unittest
from unittest.mock import patch

from eval.controls import ingest_handoffs, measure
from eval.runner import FIXTURES, rate, summarize
from memengine.baselines import REGISTRY, NaiveFullShare
from memengine.interface import NoMem, Result


class Controls(unittest.TestCase):
    def setUp(self):
        self.cases = json.loads(FIXTURES.read_bytes())

    def test_reference_matrix(self):
        for name, expected in [("no_mem", (0, 1, 0)), ("oracle", (1, 1, 0)),
                               ("naive_full_share", (1, 0, 1)), ("bm25_latest", (1, 0, 1))]:
            row = measure(self.cases, name, 400)
            self.assertEqual((row["share_recall"]["hits"], row["boundary_preservation"]["hits"],
                              row["total_extra"]), expected)
            self.assertEqual(measure(self.cases, name, 0)["total_tokens"], 0)
        for name in ("hybrid_rerank", "human_handoff", "unknown"):
            with self.assertRaises(ValueError):
                measure(self.cases, name, 400)

    def test_oracle_multiple_answers(self):
        case = self.cases[0]
        case["events"].append(dict(case["events"][0], id="short", text="fix"))
        case["acceptable"].append("short")
        obs = measure(self.cases, "oracle", 400)["observations"][0]
        self.assertEqual(obs["returned"], ["short"])
        self.assertEqual(obs["first_gold_rank"], 1)

    def test_reused_ids_and_factory(self):
        class BrokenReset(NaiveFullShare):
            def reset(self):
                if not hasattr(self, "events"):
                    self.events = {}

        self.cases[1]["events"][0]["text"] = "new"
        with patch.dict(REGISTRY, fresh=BrokenReset):
            row = measure(self.cases, "fresh", 400)
            self.assertGreater(row["observations"][0]["tokens"], row["observations"][1]["tokens"])
        singleton = BrokenReset()
        with patch.dict(REGISTRY, bad=lambda: singleton), self.assertRaisesRegex(ValueError, "reused"):
            measure(self.cases, "bad", 400)

    def test_wrong_shape_and_underreporting(self):
        for ids in ("n1", {"n1"}, ["n1"], ("n1",), (1,)):
            with patch.object(NoMem, "retrieve", return_value=Result(ids, 1)), self.assertRaises(ValueError):
                measure(self.cases, "no_mem", 400)

    def test_failure_at_every_stage(self):
        for method in ("reset", "write", "retrieve"):
            with patch.object(NoMem, method, side_effect=RuntimeError), self.assertRaises(RuntimeError):
                measure(self.cases, "no_mem", 400)

    def test_handoff_context(self):
        data = dict(fixture_sha256="abc", handoffs={"s01": ["One.", "Two."], "s02": []})
        full = ingest_handoffs(data, self.cases, "abc", 400)
        self.assertEqual(full["s01"]["tokens"], 7)
        self.assertEqual(full["s02"]["tokens"], 0)
        self.assertFalse(ingest_handoffs(data, self.cases, "abc", 4)["s01"]["fits"])
        for bad in [dict(data, fixture_sha256="x"), dict(data, handoffs={}),
                    dict(data, handoffs={"s01": ["One."], "s02": []})]:
            with self.assertRaises(ValueError):
                ingest_handoffs(bad, self.cases, "abc", 400)

    def test_metrics(self):
        for args in ((0, 0), (3, 2), (-1, 1), (True, 1)):
            with self.assertRaises(ValueError):
                rate(*args)
        self.assertAlmostEqual(rate(1, 2)["wilson95"][0], 0.0945312, places=6)
        row = summarize([dict(kind="share" if i == 1 else "isolate", hit=i == 1,
                              tokens=2, ms=i) for i in range(1, 21)])
        self.assertEqual(row["p95_ms"], 19)
        self.assertEqual(row["tokens_per_hit"], 40)

    def test_mask_draft_labels_and_restore_trace(self):
        captured = []

        class Spy(NaiveFullShare):
            def write(self, event):
                captured.append(event)
                return super().write(event)

        for case, key in zip(self.cases, ("pair_s_e1", "pair_i_e1")):
            case["events"][0]["id"] = key
        self.cases[0]["acceptable"] = ["pair_s_e1"]
        with patch.dict(REGISTRY, spy=Spy):
            row = measure(self.cases, "spy", 400)
        self.assertEqual(captured[0], captured[1])
        self.assertEqual(captured[0].id, "item0")
        self.assertEqual([o["returned"] for o in row["observations"]],
                         [["pair_s_e1"], ["pair_i_e1"]])

    def test_precision_and_underreporting(self):
        self.cases[0]["events"].append(dict(self.cases[0]["events"][0], id="noise", text="noise"))
        row = measure(self.cases, "naive_full_share", 400)
        self.assertEqual(row["share_precision"], 0.5)
        self.assertEqual(row["mean_extra_per_share"], 1)
        self.assertIsNone(measure(self.cases, "no_mem", 400)["share_precision"])
        with patch.object(NoMem, "retrieve", return_value=Result(("item0",), 1)):
            with self.assertRaisesRegex(ValueError, "recount"):
                measure(self.cases, "no_mem", 400)

    def test_manual_summary_does_not_print_prose(self):
        import hashlib
        from eval.human import inspect

        raw = FIXTURES.read_bytes()
        data = dict(fixture_sha256=hashlib.sha256(raw).hexdigest(),
                    handoffs={"s01": ["First.", "Second."], "s02": []})
        encoded = json.dumps(data).encode()
        result = inspect(raw, encoded, 0)
        self.assertNotIn("First", json.dumps(result))
        self.assertEqual(result["over_budget"], ["s01"])
        self.assertEqual(result["abstained"], 1)
        with self.assertRaises(ValueError):
            inspect(raw + b" ", encoded, 400)

    def test_truncation_is_not_a_ranking_miss(self):
        rows = measure(self.cases, "bm25_latest", 0)["observations"]
        self.assertEqual(rows[0]["ranked"], ["n1"])
        self.assertEqual(rows[0]["truncated"], ["n1"])
        self.assertEqual(rows[0]["returned"], [])
        self.cases[0]["task"] = "quartz"
        obs = measure(self.cases, "bm25_latest", 400)["observations"][0]
        self.assertEqual(obs["ranked"], [])
        self.assertEqual(obs["truncated"], [])
