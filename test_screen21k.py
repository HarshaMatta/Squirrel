import unittest

from aggregate21k import full, metrics, paired
from screen21k import ARMS, check_natural_missing, select


class Screen21kTests(unittest.TestCase):
    def test_missing_slots_and_family_bootstrap(self):
        r1 = dict(
            kind="natural",
            family="fam_a",
            gold=["a", "b"],
            arms={a: dict(ids=["x", "a"], tokens=50, evidence=10, ns=1) for a in ARMS},
        )
        m = metrics([r1], "context_sentence")
        self.assertEqual((m["precision10"], m["recall10"], m["mrr10"], m["map10"]), (0.1, 0.5, 0.5, 0.25))
        self.assertEqual(full(r1, "context_sentence"), 0)
        r1["arms"]["context_sentence"]["ids"] = ["a", "b"]
        p = paired([r1], "context", "context_sentence", use_family=True)
        self.assertEqual((p["wins"], p["losses"], p["clusters"]), (1, 0, 1))

    def test_punctuation_and_natural_audit(self):
        heads = {"a": "Report | max_depth: 3 |"}
        self.assertEqual(select("exact", "", {"max_depth": "int"}, heads, []), [])
        self.assertEqual(select("punctuation", "", {"max_depth": "int"}, heads, []), ["a"])
        good = dict(
            fields={"mount_type": "str", "averaging_count": "int"},
            baseline=["a", "b", "c", "d", "e", "f", "g", "h"],
            heads={"a": "Mount info", "i": "The tool computes the mean of twelve samples."},
            gold=["a", "i"],
        )
        check_natural_missing(good)
        bad = dict(good, heads={"a": "Mount info", "i": "averaging count: 12"})
        with self.assertRaises(ValueError):
            check_natural_missing(bad)


if __name__ == "__main__":
    unittest.main()
