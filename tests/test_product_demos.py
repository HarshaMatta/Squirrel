"""Run the shipped product demonstrations as real subprocesses."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

from tests.product_helpers import ROOT, clean_env

TEMP_ROOTS = (Path("/private/tmp"),)
DEMO_PREFIXES = ("squirrel-handoff-", "squirrel-project-demo-")


def leftover_dirs():
    names = set()
    for root in TEMP_ROOTS:
        if root.is_dir():
            for entry in root.iterdir():
                if entry.name.startswith(DEMO_PREFIXES):
                    names.add(str(entry))
    return names


def run_demo(module, *args):
    return subprocess.run([sys.executable, "-m", module, *args], cwd=str(ROOT),
                          capture_output=True, text=True, timeout=180, env=clean_env())


class DemoSubprocessTests(unittest.TestCase):
    maxDiff = None

    def test_handoff_demo_multi_process_and_cleanup(self):
        before = leftover_dirs()
        proc = run_demo("tools.handoff_demo")
        self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
        report = json.loads(proc.stdout)
        self.assertIs(report["ok"], True)
        self.assertEqual(report["demo"], "invoice_cross_process_handoff")
        self.assertIs(report["synthetic"], True)
        self.assertIs(report["network_used"], False)
        self.assertIs(report["hosted_inference_used"], False)
        self.assertIs(report["workspace_retained"], False)
        self.assertNotIn("failure", report)
        self.assertEqual(report["summary"], {"passed": 32, "failed": 0, "total": 32})
        self.assertTrue(all(item["ok"] for item in report["checks"]))
        stages = {item["stage"]: item for item in report["stages"]}
        self.assertEqual(set(stages), {"init", "sender", "receiver", "verifier",
                                       "restricted_receiver", "revision"})
        self.assertTrue(all(item["ok"] for item in report["stages"]))
        # Each operation runs in a fresh process; the scenario spans far more
        # processes than a single in-memory demo.
        self.assertGreaterEqual(sum(item["processes"] for item in report["stages"]), 30)
        for key in ("workspace_id", "requirements_revision", "evidence_revision",
                    "obsolete_decision_revision", "current_decision_revision",
                    "sender_progress_revision", "receiver_progress_revision",
                    "handoff_v1_revision", "handoff_v2_revision"):
            self.assertIn(key, report["artifacts"])
        self.assertNotEqual(report["artifacts"]["obsolete_decision_revision"],
                            report["artifacts"]["current_decision_revision"])
        self.assertNotEqual(report["artifacts"]["handoff_v1_revision"],
                            report["artifacts"]["handoff_v2_revision"])
        self.assertEqual(leftover_dirs(), before)

    def test_project_memory_demo_repeat_and_cleanup(self):
        before = leftover_dirs()
        proc = run_demo("tools.project_memory_demo", "--repeat", "2")
        self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
        output = json.loads(proc.stdout)
        self.assertIs(output["ok"], True)
        self.assertEqual(output["runs"], 2)
        self.assertEqual(output["passed_runs"], 2)
        reports = output["results"]
        self.assertEqual(len(reports), 2)
        for report in reports:
            self.assertIs(report["ok"], True)
            self.assertEqual(report["demo"], "project_memory_bugfix")
            self.assertIs(report["synthetic"], True)
            self.assertIs(report["llm_used"], False)
            self.assertIs(report["network_used"], False)
            self.assertIs(report["hosted_inference_used"], False)
            self.assertIs(report["workspace_retained"], False)
            self.assertIn("not an LLM reasoning result", report["note"])
            self.assertEqual(report["summary"], {"passed": 22, "failed": 0, "total": 22})
            self.assertTrue(all(item["ok"] for item in report["checks"]))
            stages = {item["stage"]: item for item in report["stages"]}
            self.assertEqual(set(stages), {"workspace_and_project", "developer_handoff_v1",
                                           "engineer_follow_up", "verifier"})
            self.assertTrue(all(item["ok"] for item in report["stages"]))
            self.assertEqual(report["observed"]["failing_summary"], "FAILED (failures=3)")
            self.assertEqual(report["observed"]["passing_summary"], "OK")
            self.assertEqual(report["observed"]["tests_discovered_before_fix"], 4)
            self.assertEqual(report["observed"]["tests_discovered_after_fix"], 4)
            self.assertEqual(report["observed"]["returncode_before_fix"], 1)
            self.assertEqual(report["observed"]["returncode_after_fix"], 0)
            self.assertNotEqual(report["artifacts"]["handoff_v1_revision"],
                                report["artifacts"]["handoff_v2_revision"])
            self.assertNotEqual(report["artifacts"]["obsolete_decision_revision"],
                                report["artifacts"]["current_decision_revision"])
        self.assertNotEqual(reports[0]["artifacts"]["handoff_v1_revision"],
                            reports[1]["artifacts"]["handoff_v1_revision"])
        self.assertEqual(leftover_dirs(), before)


class DemoKeepTests(unittest.TestCase):
    def test_keep_retains_disposable_directories_until_removed(self):
        from tools import project_memory_demo

        report = project_memory_demo.run_demo(keep=True)
        workspace = Path(report["workspace"])
        project = Path(report["project_directory"])
        temp_root = workspace.parent
        self.addCleanup(shutil.rmtree, temp_root, True)
        try:
            self.assertIs(report["ok"], True, report.get("failure"))
            self.assertIs(report["workspace_retained"], True)
            self.assertTrue((workspace / "workspace.json").is_file())
            self.assertTrue((workspace / "private" / "service.sqlite").is_file())
            self.assertTrue((project / "invoice.py").is_file())
            self.assertIn("integer cents", (project / "invoice.py").read_text(encoding="utf-8"))
            self.assertIn("duplicate invoice identifier",
                          (project / "invoice.py").read_text(encoding="utf-8"))
        finally:
            shutil.rmtree(temp_root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
