import unittest

from recover import recover


class RecoverTests(unittest.TestCase):
    def test_preserves_top_three_and_tail_support(self):
        baseline = list("abcdefgh")
        heads = dict.fromkeys(baseline, "Irrelevant.")
        heads.update(h="Service owner: River", x="Release-window = Tuesday",
                     y="**deploy region** is defined as West",
                     z="Review period: Weekly")
        fields = dict.fromkeys(("release_window", "deploy-region", "review period",
                               "service_owner"), "")
        self.assertEqual(
            recover("question", fields, heads, baseline),
            list("abcdehxy"),
        )

    def test_ambiguous_negative_and_example_evidence(self):
        heads = {
            "a": "Irrelevant.",
            "b": "Release window: Tuesday",
            "c": "Release window: Friday",
            "d": "Deploy region is not West",
            "e": "# Example\nDeploy region: West",
            "f": "# Obsolete\nDeploy region: East",
            "deploy_region": "No field evidence",
        }
        fields = {"release_window": "", "deploy_region": ""}
        self.assertEqual(recover("deploy_region", fields, heads, ["a"]), ["a"])

    def test_rejects_normalized_field_collision(self):
        self.assertEqual(
            recover("", {"team_owner": "", "team owner": ""}, {"a": "Team owner: Lee"}, []),
            [],
        )

    def test_stale_baseline_fails_closed(self):
        self.assertEqual(recover("", {"owner": ""}, {"x": "Owner: A"}, ["stale"]), [])


if __name__ == "__main__":
    unittest.main()
