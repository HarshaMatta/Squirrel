import unittest

from aggregate21l import full, metrics, paired
from screen21l import ARMS, check_natural_missing, select


class Screen21lTests(unittest.TestCase):
    def test_paired_family_and_metrics(self):
        r = dict(
            kind="natural",
            family="fam1",
            gold=["a", "b"],
            arms={a: dict(ids=["x", "a"], tokens=50, evidence=10, ns=1) for a in ARMS},
        )
        m = metrics([r], "context_hardened_sentence")
        self.assertEqual((m["precision10"], m["recall10"], m["mrr10"], m["map10"]), (0.1, 0.5, 0.5, 0.25))
        self.assertEqual(full(r, "context_hardened_sentence"), 0)
        r["arms"]["context_hardened_sentence"]["ids"] = ["a", "b"]
        p = paired([r], "context_hardened", "context_hardened_sentence", use_family=True)
        self.assertEqual((p["wins"], p["losses"], p["clusters"]), (1, 0, 1))

    def test_natural_missing_guard(self):
        good = dict(
            fields={"tide_datum": "str", "poll_seconds": "int"},
            baseline=["a", "b", "c", "d", "e", "f", "g", "h"],
            heads={"a": "datum", "i": "The buoy reports heights every thirty seconds."},
            gold=["a", "i"],
        )
        check_natural_missing(good)
        bad = dict(good, heads={"a": "datum", "i": "poll_seconds: 30"})
        with self.assertRaises(ValueError):
            check_natural_missing(bad)
        self.assertEqual(select("punctuation", "", {"max_depth": "int"}, {"a": "Report | max_depth: 3 |"}, []), ["a"])


if __name__ == "__main__":
    unittest.main()
