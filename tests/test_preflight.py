import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from eval.preflight import audit, preflight
from eval.runner import FIXTURES
from eval.sweep import digest


class DraftPreflight(unittest.TestCase):
    def test_detects_shortcuts_without_changing_labels(self):
        cases = json.loads(FIXTURES.read_bytes())
        cases[0]["events"][0]["id"] = "xs_e1"
        cases[0]["acceptable"] = ["xs_e1"]
        cases[1]["events"][0]["id"] = "xi_e1"
        result = audit(cases)
        self.assertEqual(result["label_correlated_ids"], {"share": 1, "isolate": 1})
        self.assertEqual(result["matched_event_sets"], 1)
        self.assertEqual(result["acceptable_suffixes"], {"e1": 1})
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            name = "tier1_synthetic_v1.json"
            manifest = dict(status="DRAFT_UNAPPROVED", datasets={name: dict(cases=2, sha256=digest(cases))})
            (root / "MANIFEST.json").write_text(json.dumps(manifest))
            (root / name).write_text(json.dumps(cases, indent=4))
            self.assertFalse(preflight(root)["approved"])
            (root / name).write_bytes(FIXTURES.read_bytes())
            with self.assertRaisesRegex(ValueError, "drift"):
                preflight(root)

    def test_id_only_revision(self):
        from eval.preflight import semantic_digest
        original = json.loads(FIXTURES.read_bytes())
        new = json.loads(FIXTURES.read_bytes())
        new[0]["events"][0]["id"] = "opaque"
        new[0]["acceptable"] = ["opaque"]
        self.assertEqual(semantic_digest(original), semantic_digest(new))
        new[0]["events"][0]["text"] = "Changed"
        self.assertNotEqual(semantic_digest(original), semantic_digest(new))
