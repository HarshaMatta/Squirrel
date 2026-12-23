import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tools.m0 import PINS, trace_digest
from tools.m0_check import verify_pack


class Replay(unittest.TestCase):
    def test_trace_detects_cancelled_regression(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace"

            def write(tasks):
                path.write_text("".join(json.dumps(dict(arm="a", cap=400, trial=0,
                                                        task=i, passed=p, ms=t)) + "\n"
                                        for i, p, t in tasks))
                return trace_digest(path, 2)

            base = write([(1, True, 1), (2, False, 2)])
            self.assertEqual(base, write([(1, True, 5), (2, False, 3)]))
            self.assertNotEqual(base, write([(1, False, 1), (2, True, 2)]))
            with self.assertRaisesRegex(ValueError, "Duplicate"):
                write([(1, True, 1), (1, False, 2)])
            with self.assertRaisesRegex(ValueError, "Incomplete"):
                write([(1, True, 1)])

    def test_review_inputs(self):
        spec = json.loads((PINS.parent / "freeze.json").read_text())["development"]
        self.assertEqual(len(verify_pack(PINS.parent / "draft", spec)), 6)
        spec["hashes"]["inputs.json"] = "changed"
        with self.assertRaisesRegex(ValueError, "Fixture changed"):
            verify_pack(PINS.parent / "draft", spec)
