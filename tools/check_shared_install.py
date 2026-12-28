"""Build offline, then run the shared MCP integration against installed console scripts."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tests import test_shared22 as probe
from tests.product_helpers import clean_env


def main():
    with tempfile.TemporaryDirectory(prefix="sq-install-") as tmp:
        env = clean_env(PIP_NO_INDEX="1", PIP_DISABLE_PIP_VERSION_CHECK="1")
        site = Path(tmp) / 'site'
        subprocess.run([sys.executable, "-m", "pip", "wheel", "--no-deps", "--no-cache-dir",
                        "--no-build-isolation", "--no-index", "-q", "-w", tmp, str(ROOT)],
                       cwd=tmp, env=env, check=True)
        wheel, = Path(tmp).glob("*.whl")
        print("Local wheel SHA256", hashlib.sha256(wheel.read_bytes()).hexdigest(), flush=True)
        subprocess.run([sys.executable, "-m", "pip", "install", "--no-deps", "--no-index",
                        "--no-compile", "-q", "--target", str(site), str(wheel)],
                       cwd=tmp, env=env, check=True)
        command = site / "bin/squirrel"
        env["PYTHONPATH"] = str(site)
        real_popen = subprocess.Popen

        def installed(argv, **kwargs):
            if argv[:3] != [sys.executable, "-m", "memengine.cli"]:
                raise RuntimeError("unexpected probe subprocess")
            kwargs.update(cwd=tmp, env=env)
            return real_popen([os.fspath(command), *argv[3:]], **kwargs)

        with patch.object(subprocess, 'Popen', installed):
            suite = unittest.defaultTestLoader.loadTestsFromTestCase(probe.SharedServerTests)
            return int(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())


if __name__ == "__main__":
    sys.exit(main())
