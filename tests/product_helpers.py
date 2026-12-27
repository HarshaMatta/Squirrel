"""Shared helpers for product-level CLI and MCP tests (stdlib only)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

_SCRUB = (
    "SQUIRREL_WORKSPACE",
    "SQUIRREL_HYBRID",
    "SQUIRREL_HYBRID_DECOMPOSE",
    "SQUIRREL_HYBRID_FUSION",
    "SQUIRREL_TRACE",
    "SQUIRREL_DEBUG",
    "SQUIRREL_OLLAMA_URL",
    "SQUIRREL_OLLAMA_TOKEN",
    "SQUIRREL_OLLAMA_ALLOW_REMOTE",
    "SQUIRREL_APPROVAL_METHOD",
    "SQUIRREL_APPROVAL_MODEL",
)


def clean_env(**extra):
    env = dict(os.environ)
    for name in _SCRUB:
        env.pop(name, None)
    env.update({key: str(value) for key, value in extra.items()})
    return env


def run_cli_raw(*args, workspace=None, env=None, timeout=90):
    command = [sys.executable, "-m", "memengine.cli"]
    if workspace is not None:
        command += ["--workspace", str(workspace)]
    command += [str(arg) for arg in args]
    return subprocess.run(command, cwd=str(ROOT), capture_output=True, text=True,
                          timeout=timeout, env=env if env is not None else clean_env())


class ProductCliCase(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="sq-product-")
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        self.workspace = self.base / "ws"
        self.inputs = self.base / "inputs"
        self.inputs.mkdir()

    def cli(self, *args, workspace=None, env=None, expect=0, timeout=90):
        target = self.workspace if workspace is None else workspace
        proc = run_cli_raw(*args, workspace=target, env=env, timeout=timeout)
        if expect is not None and proc.returncode != expect:
            self.fail(
                f"command {args!r} returned {proc.returncode}, expected {expect}\n"
                f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
            )
        return proc

    def js(self, *args, workspace=None, env=None, expect=0, timeout=90):
        proc = self.cli(*args, "--json", workspace=workspace, env=env, expect=expect, timeout=timeout)
        try:
            return json.loads(proc.stdout)
        except json.JSONDecodeError as exc:
            self.fail(f"stdout was not one JSON object: {exc}\n{proc.stdout!r}\nstderr: {proc.stderr!r}")

    def init(self, project="invoice_demo", workspace=None, expect=0):
        return self.js("init", "--project", project, workspace=workspace, expect=expect)

    def error_of(self, *args, expect, workspace=None, env=None):
        payload = self.js(*args, workspace=workspace, env=env, expect=expect)
        self.assertIs(payload["ok"], False)
        self.assertIn("error", payload)
        return payload["error"]
