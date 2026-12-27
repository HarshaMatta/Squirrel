import unittest

from hardened21l import context_hardened
from sentence21l import context_hardened_sentence


class HardenedAndSentence21lTests(unittest.TestCase):
    def test_preserves_prefix_across_comma_split_and_blocks_competitor(self):
        heads = {
            "a": "OvenLine B9 active sheet: belt_width_cm: 120.",
            "b": "OvenLine B9 active sheet: ignition_type: direct spark.",
            "c": "OvenLine B7 active sheet: belt_width_cm: 95, ignition_type: standing pilot.",
        }
        out = context_hardened(
            "On OvenLine B9, what belt width and ignition type are used?",
            {"belt_width_cm": "int", "ignition_type": "str"},
            heads,
            ["a", "b"],
        )
        self.assertEqual(out, ["a", "b"])

    def test_skips_pending_is_predicate(self):
        heads = {
            "a": "Relay R4 live profile: trip_delay_ms = 160.",
            "b": "Relay R4 comms_protocol selection is still pending sign-off between A and B.",
        }
        out = context_hardened(
            "For Relay R4, what trip delay and comms protocol are used?",
            {"trip_delay_ms": "int", "comms_protocol": "str"},
            heads,
            ["a"],
        )
        self.assertEqual(out, ["a"])

    def test_handles_bracket_pipe_and_arrow_prefixes(self):
        heads = {
            "a": "Gimbal G5 spec | mass_g: 500",
            "b": "Gimbal G3 profile -> rate_hz := 200",
            "c": "Gimbal G5 profile -> rate_hz := 400",
            "d": "[Turntable T1 sheet]\nbearing_type: roller",
            "e": "[Turntable T2 sheet]\nbearing_type: air-pad",
        }
        self.assertEqual(
            context_hardened(
                "For Gimbal G5, what mass and rate are set?",
                {"mass_g": "int", "rate_hz": "int"},
                heads,
                ["a"],
            ),
            ["a", "c"],
        )
        self.assertEqual(
            context_hardened(
                "On Turntable T2, which bearing type is fitted?",
                {"bearing_type": "str"},
                heads,
                [],
            ),
            ["e"],
        )

    def test_hyphenated_entity_and_compound_number_and_secondary_percent(self):
        heads = {
            "a": "Kestrel-5X mill card: coolant = EP46.",
            "b": "Osprey-3X mill bypass valve lifts at 510 kilopascals.",
            "c": "When hot on the Kestrel-5X mill, its bypass valve lifts once pressure passes three hundred kilopascals.",
        }
        diag = {}
        out = context_hardened_sentence(
            "For the Kestrel-5X mill, what coolant and bypass valve pressure in kPa are used?",
            {"coolant": "str", "relief_pressure": "int"},
            heads,
            ["a"],
            diagnostics=diag,
        )
        self.assertEqual(out, ["a", "c"])
        self.assertEqual(diag["delivered"], 1)

        heads2 = {
            "a": "Dock North-3 spec: alloy = copper.",
            "b": "Once a cart latches onto Dock North-3, the charger holds ninety-five amps until cells hit eighty percent.",
        }
        out2 = context_hardened_sentence(
            "At Dock North-3, what alloy and steady current in amps during charging?",
            {"alloy": "str", "charge_current": "int"},
            heads2,
            ["a"],
        )
        self.assertEqual(out2, ["a", "b"])

    def test_rejects_generic_result_and_bare_one_false_positive(self):
        heads = {
            "a": "The bore gauge uses a dovetail mount.",
            "b": "The bore gauge rounds the displayed result to one decimal place.",
            "c": "Each number shown by the bore gauge is the mean of twelve samples.",
        }
        out = context_hardened_sentence(
            "Which mount does the bore gauge use and how many readings does it average for a result?",
            {"mount_type": "str", "averaging_count": "int"},
            heads,
            ["a"],
        )
        self.assertEqual(out, ["a"])

    def test_hardened_does_not_fire_sentence_proposals(self):
        heads = {
            "a": "Kestrel-5X mill card: coolant = EP46.",
            "b": "When hot on the Kestrel-5X mill, its bypass valve lifts once pressure passes 300 kilopascals.",
        }
        self.assertEqual(
            context_hardened(
                "For the Kestrel-5X mill, what coolant and bypass valve pressure in kPa are used?",
                {"coolant": "str", "relief_pressure": "int"},
                heads,
                ["a"],
            ),
            ["a"],
        )


if __name__ == "__main__":
    unittest.main()
