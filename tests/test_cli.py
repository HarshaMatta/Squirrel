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

    def test_evidence_change_with_same_revision(self):
        from pathlib import Path

        with TemporaryDirectory() as root:
            evidence = Path(root) / "check.txt"
            evidence.write_text("version one")
            cli = [sys.executable, "-m", "memengine", "--vault", str(Path(root) / "vault")]
            note = dict(id="fix", kind="Fix", author="a", agent="one", sources=["x"],
                        summary="CSV", body="Use BOM.")
            note_meta = json.loads(subprocess.check_output([*cli, "write"], input=json.dumps(note).encode()))
            bound = [*cli, "--evidence", str(evidence)]
            subprocess.check_output([*bound, "receipt", "fix", "--revision", "r",
                                     "--command", "synthetic", "--exit-code", "0",
                                     "--expected-digest", note_meta["digest"]])
            query = ["status", "--revision", "r"]
            self.assertEqual(json.loads(subprocess.check_output(bound + query))["fix"], "VERIFIED")
            self.assertEqual(json.loads(subprocess.check_output(cli + query))["fix"], "UNCONFIRMED")
            evidence.write_text("version two")
            self.assertEqual(json.loads(subprocess.check_output(bound + query))["fix"], "UNCONFIRMED")
