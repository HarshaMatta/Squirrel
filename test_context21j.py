import unittest

from context21j import context


class ContextRecoveryTest(unittest.TestCase):
    def test_scoped_paraphrase(self):
        heads = {
            "a": "# South dock\nArrival window: dusk",
            "b": "# North dock\nArrival window: dawn",
            "c": "Arrival window: midday",
        }
        self.assertEqual(
            context("What is the arrival window for North dock?", {"delivery_window": ""}, heads, ["a"]),
            ["a", "b"],
        )

    def test_exact_label_with_entity_collision(self):
        heads = {
            "a": "# Cedar\nContact owner: Jo",
            "b": "# Maple\nContact owner: Val",
        }
        self.assertEqual(context("Who is Maple's owner?", {"contact_owner": ""}, heads, []), ["b"])
        self.assertEqual(context("Who is the owner?", {"contact_owner": ""}, heads, []), [])

    def test_explicit_qualifier_and_inline_colon(self):
        heads = {
            "a": "State: ready, Owner for Cedar: Jo",
            "b": "State: ready, Owner for Maple: Val",
        }
        self.assertEqual(context("Who owns Maple?", {"owner": ""}, heads, []), ["b"])
        self.assertEqual(context("Who owns Birch?", {"owner": ""}, heads, []), [])

    def test_partial_label_requires_independent_scope(self):
        heads = {"a": "Arrival window: midday", "b": "# Birch\nService window: dawn"}
        self.assertEqual(
            context("What is the arrival window for Birch?", {"delivery_window": ""}, heads, []),
            [],
        )

    def test_keeps_unique_inline_equals_in_prose(self):
        heads = {"a": "The new release uses max-depth = 3 levels."}
        self.assertEqual(context("How deep?", {"max_depth": ""}, heads, []), ["a"])
        heads["b"] = "The other release uses max-depth = 5 levels."
        self.assertEqual(context("How deep?", {"max_depth": ""}, heads, []), [])

    def test_preserves_complete_evidence_and_abstains_on_conflicts(self):
        heads = {
            "a": "# Cedar\nOwner: Jo",
            "b": "# Maple\nOwner: Val\nOwner: Xi",
            "c": "# Example\n## Maple\nOwner: No",
        }
        self.assertEqual(context("Who owns Cedar?", {"owner": ""}, heads, ["a"]), ["a"])
        self.assertEqual(context("Who owns Maple?", {"owner": ""}, heads, ["a"]), ["a"])

    def test_bounded_recovery_preserves_prefix_and_existing_support(self):
        baseline = list("abcdefgh")
        heads = dict.fromkeys(baseline, "Unrelated text")
        heads.update({"h": "Owner: Jo", "i": "Color: mauve", "j": "Height: tall", "k": "Width: wide"})
        self.assertEqual(
            context("Which settings?", dict.fromkeys(("owner", "color", "height", "width")), heads, baseline),
            list("abcdehij"),
        )
        self.assertEqual(context("Which settings?", {"owner": ""}, heads, ["stale"]), [])
        self.assertEqual(context("Which settings?", {"owner": ""}, heads, ["h", "h"]), [])


if __name__ == "__main__":
    unittest.main()
