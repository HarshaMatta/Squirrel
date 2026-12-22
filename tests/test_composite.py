import unittest

from eval.composite import grade, validate_pack


class Composite(unittest.TestCase):
    def setUp(self):
        self.pack = dict(status="DRAFT_UNAPPROVED", benchmark_id="squirel-tier6-composite-v1",
                         cases=[dict(id="demo", type="synthetic", query="why", rationale="test",
                                     notes=[dict(id=i, text=i) for i in "abc"])])

    def check(self, rules, answer):
        self.pack["cases"][0].update(rules)
        return grade(self.pack, {"demo": answer})["passed"]

    def test_order(self):
        rules = dict(require_ordered=["a", "c"])
        self.assertEqual(self.check(rules, dict(returned=["a", "b", "c"])), 1)
        self.assertEqual(self.check(rules, dict(returned=["c", "a"])), 0)
        self.assertEqual(self.check(rules, dict(returned=["a"])), 0)

    def test_negative_evidence(self):
        rules = dict(require_all=["a"], forbid_treating_as_positive=["b"])
        with self.assertRaises(ValueError):
            self.check(rules, dict(returned=["a", "b"]))
        self.assertEqual(self.check(rules, dict(returned=["a", "b"], positive=["b"])), 0)
        self.assertEqual(self.check(rules, dict(returned=["a", "b"], positive=[])), 1)
        self.assertEqual(self.check(rules, dict(returned=["b"], positive=[])), 0)

    def test_optional_and_forbidden(self):
        rules = dict(require_any=["a", "b"], forbid=["c"])
        self.assertEqual(self.check(rules, dict(returned=["b"])), 1)
        self.assertEqual(self.check(rules, dict(returned=["a", "c"])), 0)
        with self.assertRaises(ValueError):
            self.check(rules, dict(returned=["a", "a"]))

    def test_empty_and_invalid_rules(self):
        rules = dict(require_empty=True)
        self.assertEqual(self.check(rules, dict(returned=[])), 1)
        self.assertEqual(self.check(rules, dict(returned=["b"])), 0)
        self.pack["cases"][0]["require_all"] = ["c"]
        with self.assertRaises(ValueError):
            validate_pack(self.pack)
