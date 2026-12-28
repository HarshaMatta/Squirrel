import json
import sys
import unittest

from memengine.cli_metadata import parse_metadata
from tests.product_helpers import ProductCliCase


class MetadataParserTests(unittest.TestCase):
    def test_utf8_byte_limits_are_inclusive(self):
        raw = '{"name":"é"}'
        size = len(raw.encode("utf-8"))
        self.assertEqual(parse_metadata(raw, size), {"name": "é"})
        with self.assertRaisesRegex(ValueError, "metadata exceeds"):
            parse_metadata(raw, size - 1)
        with self.assertRaisesRegex(ValueError, "canonical metadata exceeds"):
            parse_metadata('{"n":1e5}', 9)

    def test_unicode_pairs_decode_and_lone_surrogates_fail(self):
        self.assertEqual(parse_metadata(r'{"name":"\ud83d\udc3f"}', 100), {"name": "🐿"})
        for raw in ('{"name":"\ud800"}', r'{"\ud800":1}', r'{"name":"\ud800"}'):
            with self.subTest(raw=raw), self.assertRaisesRegex(ValueError, "valid UTF-8"):
                parse_metadata(raw, 100)


class RememberMetadataTests(ProductCliCase):
    def setUp(self):
        super().setUp()
        self.init()

    def test_invalid_metadata_exits_with_no_source(self):
        depth = sys.getrecursionlimit() + 100
        cases = {
            "invalid JSON": '{"ranges":',
            "non-object": '[]',
            "duplicate key": '{"ranges":[{"start":0,"end":3,"locator":"one","locator":"two"}]}',
            "NaN": '{"value":NaN}',
            "infinity": '{"value":Infinity}',
            "negative infinity": '{"value":-Infinity}',
            "overflow": '{"value":1e999}',
            "surrogate": r'{"ranges":[{"start":0,"end":3,"locator":"\ud800"}]}',
            "raw size": '{"value":"' + 'é' * 32768 + '"}',
            "canonical size": '{"values":[' + '1e5,' * 10000 + '1e5]}',
            "recursion": '{"value":' + '[' * depth + '0' + ']' * depth + '}',
        }
        for name, raw in cases.items():
            with self.subTest(name=name):
                proc = self.cli("remember", "abc", "--source", "metadata-test",
                                "--kind", "ranges", "--metadata", raw, "--json", expect=2)
                self.assertEqual(proc.stderr, "")
                payload = json.loads(proc.stdout)
                self.assertIs(payload["ok"], False)
                self.assertEqual(payload["error"]["code"], "invalid_input")
                self.assertEqual(self.js("status")["visible"]["sources"], 0)

    def test_valid_metadata_creates_readable_source(self):
        metadata = {"ranges": [{"start": 0, "end": 3, "locator": "démo"}]}
        saved = self.js("remember", "abc", "--source", "metadata-test", "--kind", "ranges",
                        "--metadata", json.dumps(metadata, ensure_ascii=False))
        self.assertEqual(saved["metadata"], metadata)
        self.assertEqual(saved["processing"], "complete")
        self.assertEqual(self.js("show", "--source", "metadata-test")["content"], "abc")
