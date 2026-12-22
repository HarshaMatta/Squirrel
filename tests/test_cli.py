import json
import subprocess
import sys
import unittest
from tempfile import TemporaryDirectory

from eval.handoff import demo


class CommandLine(unittest.TestCase):
    def test_handoff(self):
        self.assertEqual(demo(), dict(proposed=[], handoff=["legacy"], v2=["legacy"], v3=["v3"],
                                      unknown=["legacy"], unrelated=[], index={"indexed": 2},
                                      lookup=["legacy"]))

    def test_bad_input_is_not_written(self):
        with TemporaryDirectory() as root:
            cli = [sys.executable, "-m", "memengine", "--vault", root]
            proc = subprocess.run([*cli, "write"], input=b'{"id":"a","id":"b"}', capture_output=True)
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn(b"duplicate key", proc.stderr)
            self.assertEqual(json.loads(subprocess.check_output(
                [*cli, "status", "--revision", "r"])), {})
