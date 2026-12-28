import unittest

from sentence21k import context_sentence


class SentenceProposalTest(unittest.TestCase):
    def test_recovers_ordinary_sentence_with_entity_and_type(self):
        heads = {
            "a": "The coolant manifold uses a ceramic gasket.",
            "b": "The bypass manifold switches off at 55 kPa.",
            "c": "The coolant manifold is painted gray.",
            "d": "The coolant manifold shuts down automatically when suction falls to 30 kPa.",
        }
        diag = {}
        out = context_sentence(
            "Which gasket does the coolant manifold use, and what suction pressure in kPa shuts it down?",
            {"gasket_material": "str", "shutdown_pressure": "int"},
            heads,
            ["a", "b", "c"],
            diagnostics=diag,
        )
        self.assertEqual(out, ["a", "b", "c", "d"])
        self.assertEqual(diag["field_proposed"]["shutdown pressure"], 1)
        self.assertEqual(diag["selected"], 1)
        self.assertEqual(diag["delivered"], 1)

    def test_abstains_on_competing_entity_tie_and_negation(self):
        heads = {
            "a": "The north hopper uses a brass liner.",
            "b": "The north hopper dry-weather gate opens at 40 degrees.",
            "c": "The north hopper rain gate opens at 15 degrees.",
            "d": "The north hopper gate does not open at 90 degrees.",
            "e": "# Obsolete\nThe north hopper gate opens at 60 degrees.",
        }
        diag = {}
        out = context_sentence(
            "Which liner does the north hopper use, and at what angle in degrees does the gate open?",
            {"liner_type": "str", "gate_angle": "int"},
            heads,
            ["a"],
            diagnostics=diag,
        )
        self.assertEqual(out, ["a"])
        self.assertEqual(diag["rejected"]["competing_entity_tie"], 1)
        self.assertGreaterEqual(diag["rejected"]["negated_or_outdated"], 2)

    def test_abstains_on_wrong_entity_and_type_mismatch(self):
        heads = {
            "a": "The harbor winch runs on a 24V battery.",
            "b": "The dockside winch reaches peak load at 450 kg.",
            "c": "The harbor winch load limiter is checked during service.",
        }
        diag = {}
        out = context_sentence(
            "What battery runs the harbor winch, and at what load in kg does it trigger?",
            {"battery_spec": "str", "load_limit": "int"},
            heads,
            ["a"],
            diagnostics=diag,
        )
        self.assertEqual(out, ["a"])
        self.assertEqual(diag["delivered"], 0)
        self.assertEqual(diag["field_proposed"]["load limit"], 0)

    def test_does_not_override_tied_assignments(self):
        heads = {
            "a": "Winter demo — kit_count: 18",
            "b": "Winter demo A — collector: Asha",
            "c": "Winter demo B — collector: Ben",
            "d": "The Winter demo collector picks up the kits on Friday.",
        }
        diag = {}
        out = context_sentence(
            "How many kits for the Winter demo, and who is the collector?",
            {"kit_count": "int", "collector": "str"},
            heads,
            ["a"],
            diagnostics=diag,
        )
        self.assertEqual(out, ["a"])
        self.assertEqual(diag["fields"]["collector"], "already_assigned")

    def test_preserves_top_three_and_budget_limits(self):
        baseline = list("abcdefgh")
        heads = dict.fromkeys(baseline, "Unrelated maintenance log.")
        heads["h"] = "The alpha pump uses a nitrile seal."
        heads["i"] = "The alpha pump shuts down automatically when inlet pressure drops to 22 kPa."
        out = context_sentence(
            "Which seal does the alpha pump use, and what inlet pressure in kPa shuts it down?",
            {"seal_type": "str", "pressure_trip": "int"},
            heads,
            baseline,
        )
        self.assertEqual(out[:3], baseline[:3])
        self.assertEqual(len(out), 8)
        self.assertIn("i", out)
        self.assertEqual(len(set(out) - set(baseline)), 1)
        self.assertEqual(context_sentence("Q?", {"x": "int"}, heads, ["missing"]), [])
        self.assertEqual(context_sentence("Q?", {"x": "int"}, heads, ["a", "a"]), [])

    def test_abstains_on_hedged_multiple_ints_in_one_sentence(self):
        heads = {
            "a": "The belt dryer uses a ceramic heater.",
            "b": "The belt dryer shuts off after 10 or 12 minutes of idle time.",
        }
        diag = {}
        out = context_sentence(
            "What heater does the belt dryer use, and how many minutes of idle time shut it off?",
            {"heater_type": "str", "idle_cutoff": "int"},
            heads,
            ["a"],
            diagnostics=diag,
        )
        self.assertEqual(out, ["a"])
        self.assertEqual(diag["rejected"]["type_mismatch"], 1)


if __name__ == "__main__":
    unittest.main()
