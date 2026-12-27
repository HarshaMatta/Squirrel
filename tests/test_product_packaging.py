"""Local, offline packaging tests for the dependency-free PEP 517 backend.

These tests build a wheel from the checkout, validate its metadata and
``RECORD`` and install it into a disposable target directory to run the real
``squirrel`` and ``squirrel-mcp`` console scripts.  Nothing is published and no
network access or package index is used.
"""
from __future__ import annotations

import base64
import csv
import hashlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path

from tests.product_helpers import ROOT, clean_env

WHEEL_NAME = "project_squirel-0.0.1-py3-none-any.whl"
DIST_INFO = "project_squirel-0.0.1.dist-info"


@unittest.skipUnless(importlib.util.find_spec("pip") is not None,
                     "pip is required for local packaging tests")
class PackagingTests(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="sq-package-")
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        self.env = clean_env(PIP_NO_INPUT="1", PIP_DISABLE_PIP_VERSION_CHECK="1")
        home = self.base / "home"
        home.mkdir()
        self.home = home

    def _pip(self, *args):
        proc = subprocess.run(
            [sys.executable, "-m", "pip", *args],
            cwd=str(ROOT), capture_output=True, text=True, timeout=180, env=self.env,
        )
        self.assertEqual(proc.returncode, 0, f"pip {args} failed\nstdout:\n{proc.stdout}\nstderr:\n{proc.stderr}")
        return proc

    def _build_wheel(self):
        dist = self.base / "dist"
        dist.mkdir()
        self._pip("wheel", "--no-deps", "--no-build-isolation", "--no-cache-dir",
                  "--no-index", "--disable-pip-version-check", "--wheel-dir", str(dist), str(ROOT))
        wheels = sorted(dist.glob("*.whl"))
        self.assertEqual([path.name for path in wheels], [WHEEL_NAME])
        self.assertFalse((ROOT / "project_squirel.egg-info").exists())
        return wheels[0]

    def _assert_wheel_contents(self, wheel):
        with zipfile.ZipFile(wheel) as archive:
            names = archive.namelist()
            self.assertEqual(len(names), len(set(names)))
            self.assertIsNone(archive.testzip())
            for required in ("memengine/__init__.py", "memengine/cli.py", "memengine/backup.py",
                             "memengine/v2/service.py", "memengine/v2/mcp.py"):
                self.assertIn(required, names)
            for member in (
                f"{DIST_INFO}/METADATA",
                f"{DIST_INFO}/WHEEL",
                f"{DIST_INFO}/entry_points.txt",
                f"{DIST_INFO}/top_level.txt",
                f"{DIST_INFO}/RECORD",
            ):
                self.assertIn(member, names)

            metadata = archive.read(f"{DIST_INFO}/METADATA").decode("utf-8")
            self.assertIn("Name: project-squirel\n", metadata)
            self.assertIn("Version: 0.0.1\n", metadata)
            self.assertIn("Requires-Python: >=3.11\n", metadata)
            self.assertIn("Summary: ", metadata)
            self.assertNotIn("Requires-Dist:", metadata)

            wheel_metadata = archive.read(f"{DIST_INFO}/WHEEL").decode("utf-8")
            self.assertIn("Wheel-Version: 1.0\n", wheel_metadata)
            self.assertIn("Root-Is-Purelib: true\n", wheel_metadata)
            self.assertIn("Tag: py3-none-any\n", wheel_metadata)

            entry_points = archive.read(f"{DIST_INFO}/entry_points.txt").decode("utf-8")
            self.assertEqual(entry_points.splitlines(), [
                "[console_scripts]",
                "squirrel = memengine.cli:console_main",
                "squirrel-mcp = memengine.cli:mcp_console_main",
            ])
            self.assertEqual(archive.read(f"{DIST_INFO}/top_level.txt"), b"memengine\n")

            rows = list(csv.reader(io.StringIO(archive.read(f"{DIST_INFO}/RECORD").decode("utf-8"))))
            self.assertEqual(len(rows), len(names))
            recorded = set()
            for name, digest, size in rows:
                recorded.add(name)
                if name == f"{DIST_INFO}/RECORD":
                    self.assertEqual((digest, size), ("", ""))
                    continue
                data = archive.read(name)
                expected = "sha256=" + base64.urlsafe_b64encode(
                    hashlib.sha256(data).digest()).rstrip(b"=").decode("ascii")
                self.assertEqual(digest, expected, name)
                self.assertEqual(int(size), len(data), name)
            self.assertEqual(recorded, set(names))

    def test_wheel_console_scripts_work_when_installed_to_target(self):
        wheel = self._build_wheel()
        self._assert_wheel_contents(wheel)

        site = self.base / "site"
        self._pip("install", "--no-deps", "--no-index", "--disable-pip-version-check",
                  "--no-compile", "--target", str(site), str(wheel))
        squirrel = site / "bin" / "squirrel"
        squirrel_mcp = site / "bin" / "squirrel-mcp"
        self.assertTrue(squirrel.is_file())
        self.assertTrue(squirrel_mcp.is_file())
        self.assertTrue(os.access(squirrel, os.X_OK))
        self.assertTrue(os.access(squirrel_mcp, os.X_OK))

        env = clean_env(PYTHONPATH=str(site), HOME=str(self.home))
        imported = subprocess.run(
            [sys.executable, "-c", "import memengine; print(memengine.__file__)"],
            cwd=str(self.base), capture_output=True, text=True, env=env, timeout=60,
        )
        self.assertEqual(imported.returncode, 0, imported.stderr)
        self.assertTrue(imported.stdout.strip().startswith(str(site)), imported.stdout)

        version = subprocess.run([str(squirrel), "--version"], cwd=str(self.base),
                                 capture_output=True, text=True, env=env, timeout=60)
        self.assertEqual(version.returncode, 0, version.stderr)
        self.assertEqual(version.stdout.strip(), "squirrel 0.1")

        listing = subprocess.run([str(squirrel), "--help"], cwd=str(self.base),
                                 capture_output=True, text=True, env=env, timeout=60)
        self.assertEqual(listing.returncode, 0, listing.stderr)
        for command in ("delete", "export", "verify", "restore", "remember", "mcp-bridge"):
            self.assertIn(command, listing.stdout)

        mcp_help = subprocess.run([str(squirrel_mcp), "--help"], cwd=str(self.base),
                                  capture_output=True, text=True, env=env, timeout=60)
        self.assertEqual(mcp_help.returncode, 0, mcp_help.stderr)
        self.assertIn("squirrel-mcp mcp-bridge", mcp_help.stdout)
        self.assertIn("--permissions", mcp_help.stdout)

        workspace = self.base / "packaged-ws"
        init = subprocess.run(
            [str(squirrel), "--workspace", str(workspace), "--json", "init", "--project", "packaged"],
            cwd=str(self.base), capture_output=True, text=True, env=env, timeout=60,
        )
        self.assertEqual(init.returncode, 0, init.stderr)
        self.assertEqual(json.loads(init.stdout)["command"], "init")
        remember = subprocess.run(
            [str(squirrel), "--workspace", str(workspace), "--json", "remember",
             "--source", "note", "Packaged console script writes memory."],
            cwd=str(self.base), capture_output=True, text=True, env=env, timeout=60,
        )
        self.assertEqual(remember.returncode, 0, remember.stderr)
        status = subprocess.run(
            [str(squirrel), "--workspace", str(workspace), "--json", "status"],
            cwd=str(self.base), capture_output=True, text=True, env=env, timeout=60,
        )
        self.assertEqual(status.returncode, 0, status.stderr)
        payload = json.loads(status.stdout)
        self.assertEqual(payload["command"], "status")
        self.assertEqual(payload["visible"]["sources"], 1)

    def test_sdist_is_complete_and_rebuilds_a_wheel(self):
        spec = importlib.util.spec_from_file_location(
            "squirrel_build_under_test", ROOT / "tools" / "squirrel_build.py")
        backend = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(backend)
        dist = self.base / "sdist"
        dist.mkdir()
        filename = backend.build_sdist(str(dist))
        self.assertEqual(filename, "project_squirel-0.0.1.tar.gz")
        prefix = "project_squirel-0.0.1/"
        with tarfile.open(dist / filename, "r:gz") as archive:
            names = archive.getnames()
            for required in ("pyproject.toml", "README.md", "tools/squirrel_build.py",
                             "memengine/__init__.py", "memengine/cli.py", "memengine/backup.py",
                             "memengine/v2/service.py", "memengine/v2/mcp.py"):
                self.assertIn(prefix + required, names)
            package_files = sorted(
                path.relative_to(ROOT).as_posix()
                for path in (ROOT / "memengine").rglob("*.py")
                if "__pycache__" not in path.parts
            )
            archived_package = sorted(
                name[len(prefix):] for name in names
                if name.startswith(prefix + "memengine/") and name.endswith(".py")
            )
            self.assertEqual(archived_package, package_files)
            self.assertFalse(any("__pycache__" in name or name.endswith(".pyc") for name in names))
            pyproject = archive.extractfile(prefix + "pyproject.toml").read().decode("utf-8")
            self.assertIn('build-backend = "squirrel_build"', pyproject)
            self.assertIn('squirrel = "memengine.cli:console_main"', pyproject)

        rebuilt = self.base / "rebuilt"
        rebuilt.mkdir()
        self._pip("wheel", "--no-deps", "--no-build-isolation", "--no-cache-dir",
                  "--no-index", "--disable-pip-version-check", "--wheel-dir", str(rebuilt),
                  str(dist / filename))
        wheels = sorted(rebuilt.glob("*.whl"))
        self.assertEqual([path.name for path in wheels], [WHEEL_NAME])
        self._assert_wheel_contents(wheels[0])


if __name__ == "__main__":
    unittest.main()
