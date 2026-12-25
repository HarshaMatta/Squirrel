"""Tests for short citation aliases and strict JSON enum schema."""
import unittest

from memengine.v2.citations import (
    assign_aliases,
    citation_schema,
    resolve_aliases,
    role_schema,
    truncate_citable,
    valid_roles,
)


class ShortCitationTests(unittest.TestCase):
    def test_round_trip_and_duplicates(self):
        rows = [["sf2d6e05", "live plan"], ["s7558304", "archive note"], ["sf2d6e05", "live plan copy"]]
        aliased, mapping = assign_aliases(rows)
        self.assertEqual(aliased, [["1", "live plan"], ["2", "archive note"], ["1", "live plan copy"]])
        self.assertEqual(mapping, {"1": "sf2d6e05", "2": "s7558304"})
        resolved, invalid = resolve_aliases(["1", "2", "1"], mapping)
        self.assertEqual(resolved, ["sf2d6e05", "s7558304"])
        self.assertEqual(invalid, [])

    def test_rejects_out_of_range_or_hex_tokens(self):
        _, mapping = assign_aliases([["sf2d6e05", "live"]])
        resolved, invalid = resolve_aliases(["1", "2", "sf2d6e05", 1], mapping)
        self.assertEqual(resolved, ["sf2d6e05"])
        self.assertEqual(invalid, ["2", "sf2d6e05", 1])

    def test_schema_enum_and_empty_context(self):
        s = citation_schema(["sum", "min"], ["1", "2"])
        self.assertEqual(s["properties"]["choice"]["enum"], ["sum", "min", "clarify"])
        self.assertEqual(s["properties"]["sources"]["items"], {"type": "string", "enum": ["1", "2"]})
        self.assertEqual(s["properties"]["sources"]["maxItems"], 4)

        empty = citation_schema(["sum"], [])
        self.assertEqual(empty["properties"]["sources"]["maxItems"], 0)

    def test_valid_roles_default_and_truncate_citable(self):
        six = {str(i): "plan" for i in range(1, 7)}
        schema = role_schema(six)
        self.assertTrue(valid_roles(six, schema))
        self.assertFalse(valid_roles(six, schema, max_citable=4))
        self.assertTrue(valid_roles(six, schema, max_citable=6))

        kept, truncated = truncate_citable(["s1", "s2", "s3", "s4", "s5"], 3)
        self.assertEqual(kept, ["s1", "s2", "s3"])
        self.assertEqual(truncated, 2)
        self.assertEqual(truncate_citable(["s1", "s2"], None), (["s1", "s2"], 0))
        self.assertEqual(truncate_citable(["s1", "s2"], 4), (["s1", "s2"], 0))


if __name__ == "__main__":
    unittest.main()
