import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from tools.bundle import bundle


class Bundle(unittest.TestCase):
    def test_isolated_archive(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "cli.pyz"
            self.assertEqual(bundle(archive), bundle(root / "again.pyz"))
            with self.assertRaises(FileExistsError):
                bundle(archive)
            with ZipFile(archive) as z:
                self.assertTrue(all(p.endswith(".py") and
                                    (p == "__main__.py" or p.startswith("memengine/"))
                                    for p in z.namelist()))
            cmd = [sys.executable, "-I", str(archive), "--vault", str(root / "vault")]
            note = dict(id="a", kind="Fact", author="a", agent="one",
                        summary="demo", body="note", sources=["one"])
            subprocess.check_output([*cmd, "write"], cwd=root, input=json.dumps(note).encode())
            data = json.loads(subprocess.check_output([*cmd, "read", "a"], cwd=root))
            self.assertEqual(data["body"], "note")
            turns = [dict(turn=42, role="user", speaker="M", text="Never paint the rim.")]
            ingest = [*cmd, "ingest", "--conversation", "example"]
            def call(*args):
                return json.loads(subprocess.check_output(
                    [*ingest, *args], cwd=root, input=json.dumps(turns).encode()))
            self.assertEqual(len(call()["pending"]), 1)
            self.assertEqual(len(call("--apply")["pending"]), 1)
            self.assertEqual(call("--apply")["pending"], [])
