import unittest

from eval.ablation import run_matrix, table


class Interventions(unittest.TestCase):
    def test_paired_matrix(self):
        report = run_matrix()
        self.assertFalse(report["approved"])
        self.assertEqual(len(report["rows"]), 60)
        self.assertIn("without_LINEAGE", table(report))
        rows = {r["arm"]: r for r in report["rows"]
                if r["channel"] == "pull" and r["threshold"] == 0.6}
        self.assertEqual(rows["two_hops"]["share_recall"]["hits"], 4)
        self.assertEqual(rows["without_LINEAGE"]["share_recall"]["hits"], 3)
        self.assertGreater(rows["two_hops"]["extras"], rows["lexical"]["extras"])
        for row in report["rows"]:
            self.assertEqual([o["id"] for o in row["observations"]],
                             ["old", "new", "unknown", "bridge", "unrelated", "overlap"])
            self.assertNotIn("modern", row["observations"][0]["returned"])
            self.assertNotIn("legacy", row["observations"][1]["returned"])
