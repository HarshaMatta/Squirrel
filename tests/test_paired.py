import unittest

from eval.paired import paired


class PairedChecks(unittest.TestCase):
    def setUp(self):
        self.data = dict(benchmark="synthetic", revision="r", evaluator="checks-v1",
                         license="synthetic", arm="mock", tasks=[
                             dict(id=str(i), competency="a", no_memory=a, memory=b, unavailable=None)
                             for i, (a, b) in enumerate([(True, False), (True, True), (False, True)])
                         ] + [dict(id="skip", competency="b", no_memory=None, memory=None,
                                   unavailable="missing dependency")])

    def test_regressions_despite_equal_totals(self):
        rows = paired(self.data)["competencies"]
        self.assertEqual(rows["a"]["silent_regression_rate"], 0.5)
        self.assertEqual(rows["a"]["lost"], ["0"])
        self.assertEqual(rows["a"]["gained"], ["2"])
        self.assertEqual(rows["b"]["evaluated"], 0)
        self.assertIsNone(rows["b"]["silent_regression_rate"])
        self.assertIn("skip", rows["b"]["unavailable"])

    def test_unpaired_and_duplicate_results(self):
        for delta in (dict(memory=0), dict(memory=None), dict(unavailable="missing"), dict(id="1")):
            with self.assertRaises(ValueError):
                paired(dict(self.data, tasks=[self.data["tasks"][0] | delta, *self.data["tasks"][1:]]))
