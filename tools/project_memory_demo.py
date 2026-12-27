"""Practical project-memory demonstration on a disposable miniature repository.

The demo builds a tiny Python project with a deliberately buggy invoice module
and a failing unittest suite, records the project's requirements, a superseded
decision, observed test output and an engineering handoff in a disposable
Squirrel workspace, then fixes the module in a fresh step and records the
verified result and a revised handoff.  Independent read-only processes later
recover the current state and confirm obsolete decisions remain history.

This is a deterministic, scripted product demonstration.  It does not invoke
an LLM, does not perform model reasoning, uses no network or hosted service,
and runs every Squirrel operation in a fresh CLI subprocess.  All data is
synthetic.

Run from the checkout root::

    python3.12 -m tools.project_memory_demo

Options: ``--report path.json``, ``--keep`` (retain the disposable directory),
``--repeat N`` (run N fresh demonstrations).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parents[1]

REQUIREMENTS = """# Invoice ledger requirements

1. Currency amounts are stored and summed as integer cents.
2. Invoice identifiers must be unique within a batch; duplicate identifiers are rejected.
3. Missing invoice identifiers are rejected.
4. Fractional cents are rejected; amounts must be integer minor units.
5. Total functions must return an integer number of cents.
"""

BUGGY_INVOICE = '''"""Invoice ledger (starter implementation with known defects)."""
from __future__ import annotations


def total_cents(invoices):
    # Defect: binary floating point arithmetic and a float result.
    return sum(float(item["cents"]) / 100.0 for item in invoices) * 100.0


def validate_identifiers(invoices):
    # Defect: duplicates are accepted.
    for item in invoices:
        if not item.get("id"):
            raise ValueError("missing invoice identifier")
    return True


def batch_total(invoices):
    validate_identifiers(invoices)
    return int(total_cents(invoices))
'''

FIXED_INVOICE = '''"""Invoice ledger with deterministic integer-cent arithmetic."""
from __future__ import annotations


def total_cents(invoices):
    total = 0
    for item in invoices:
        cents = item.get("cents")
        if type(cents) is not int:
            raise ValueError("amounts must be integer cents")
        total += cents
    return total


def validate_identifiers(invoices):
    seen = set()
    for item in invoices:
        identifier = item.get("id")
        if not identifier:
            raise ValueError("missing invoice identifier")
        if identifier in seen:
            raise ValueError(f"duplicate invoice identifier: {identifier}")
        seen.add(identifier)
    return True


def batch_total(invoices):
    validate_identifiers(invoices)
    return total_cents(invoices)
'''

TESTS = '''import unittest

from invoice import batch_total, total_cents


class InvoiceTests(unittest.TestCase):
    def test_total_is_integer_currency_cents(self):
        invoices = [{"id": "INV-1", "cents": 10}, {"id": "INV-2", "cents": 20}]
        result = total_cents(invoices)
        self.assertEqual(result, 30)
        self.assertIsInstance(result, int)

    def test_duplicate_identifiers_are_rejected(self):
        invoices = [{"id": "INV-1", "cents": 10}, {"id": "INV-1", "cents": 20}]
        with self.assertRaises(ValueError):
            batch_total(invoices)

    def test_missing_identifier_is_rejected(self):
        with self.assertRaises(ValueError):
            batch_total([{"cents": 10}])

    def test_fractional_cents_are_rejected(self):
        with self.assertRaises(ValueError):
            total_cents([{"id": "INV-1", "cents": 10.5}])


if __name__ == "__main__":
    unittest.main()
'''

DECISION_OBSOLETE = "Decision: Calculate invoice totals with binary floating point for now."
DECISION_OBSOLETE_BODY = "Calculate invoice totals with binary floating point for now."
DECISION_CURRENT = "Store and sum invoice currency as integer cents; reject fractional cents."
DECISION_CURRENT_CLAIM = "Decision: " + DECISION_CURRENT


class DemoFailure(Exception):
    def __init__(self, message, diagnostic=None):
        super().__init__(message)
        self.message = message
        self.diagnostic = diagnostic


def _utc_now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _clean_env():
    env = dict(os.environ)
    for name in ("SQUIRREL_WORKSPACE", "SQUIRREL_HYBRID", "SQUIRREL_HYBRID_DECOMPOSE",
                 "SQUIRREL_HYBRID_FUSION", "SQUIRREL_TRACE", "SQUIRREL_DEBUG"):
        env.pop(name, None)
    return env


def _make_temp_base():
    for candidate in ("/private/tmp", "/tmp"):
        path = Path(candidate)
        if path.is_dir() and os.access(path, os.W_OK):
            return str(path)
    return tempfile.gettempdir()


def _run_tests(repo):
    """Run the miniature project's real unittest suite and return its output."""
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-v"],
        cwd=str(repo), capture_output=True, text=True, timeout=60, env=_clean_env(),
    )
    output = proc.stdout + proc.stderr
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    summary = lines[-1] if lines else ""
    ran = ""
    for line in lines:
        match = re.match(r"^Ran (\d+) tests? in ", line)
        if match:
            ran = match.group(1)
    return proc.returncode, output, summary, int(ran) if ran else None


def run_demo(*, keep=False, report_path=None):
    started = time.monotonic()
    checks = []
    report = {
        "demo": "project_memory_bugfix",
        "synthetic": True,
        "llm_used": False,
        "network_used": False,
        "hosted_inference_used": False,
        "ok": False,
        "started_at": _utc_now(),
        "stages": [],
        "checks": checks,
        "summary": {"passed": 0, "failed": 0, "total": 0},
    }
    temp_root = Path(tempfile.mkdtemp(prefix="squirrel-project-demo-", dir=_make_temp_base()))
    os.chmod(temp_root, 0o700)
    workspace = temp_root / "workspace"
    repo = temp_root / "invoice-ledger"
    inputs = temp_root / "inputs"
    inputs.mkdir(mode=0o700)
    current_stage = None

    def stage(name):
        nonlocal current_stage
        current_stage = {"stage": name, "ok": True, "processes": 0}
        report["stages"].append(current_stage)

    def record_process():
        current_stage["processes"] += 1

    def cli(*args, expect=0):
        record_process()
        command = [sys.executable, "-m", "memengine.cli", "--workspace", str(workspace), *args, "--json"]
        proc = subprocess.run(command, cwd=str(PACKAGE_ROOT), capture_output=True, text=True,
                              timeout=90, env=_clean_env())
        try:
            payload = json.loads(proc.stdout)
        except json.JSONDecodeError:
            payload = None
        if proc.returncode != expect or not isinstance(payload, dict):
            raise DemoFailure(f"CLI command failed: {' '.join(args)}", {
                "command": list(args), "returncode": proc.returncode, "expected": expect,
                "stdout": proc.stdout[-2000:], "stderr": proc.stderr[-2000:],
            })
        return payload

    def check(name, condition, detail=None):
        checks.append({"name": name, "ok": bool(condition), "detail": detail})
        if not condition:
            raise DemoFailure(f"check failed: {name}", {"check": name, "detail": detail})

    try:
        # Stage 1: create the disposable miniature project and observe the defect.
        stage("workspace_and_project")
        init = cli("init", "--project", "invoice_ledger_memory")
        check("fresh_workspace_initialized",
              init.get("initialized") is True and init.get("already_initialized") is False,
              init["workspace"]["workspace_id"])
        repo.mkdir(mode=0o700)
        (repo / "REQUIREMENTS.md").write_text(REQUIREMENTS, encoding="utf-8")
        (repo / "invoice.py").write_text(BUGGY_INVOICE, encoding="utf-8")
        (repo / "test_invoice.py").write_text(TESTS, encoding="utf-8")
        before_rc, before_output, before_summary, before_ran = _run_tests(repo)
        report["observed"] = {
            "tests_discovered_before_fix": before_ran,
            "failing_summary": before_summary,
            "returncode_before_fix": before_rc,
        }
        check("starter_project_tests_fail", before_rc != 0 and before_summary == "FAILED (failures=3)"
              and before_ran == 4, f"{before_summary} ({before_ran} tests)")
        failing_tests = inputs / "failing-tests.txt"
        failing_tests.write_text(before_output, encoding="utf-8")

        # Stage 2: a developer remembers requirements, an initial decision, the
        # observed failure evidence, a revision of the decision, and a handoff.
        stage("developer_handoff_v1")
        requirements = cli("remember", "--source", "requirements", "--file",
                           str(repo / "REQUIREMENTS.md"))
        check("requirements_recorded", requirements["processing"] == "complete"
              and requirements["kind"] == "document", requirements["revision"])

        obsolete = cli("remember", "--source", "decision-currency", DECISION_OBSOLETE)
        current = cli("remember", "--source", "decision-currency", "--replace",
                      "Decision: " + DECISION_CURRENT)
        check("decision_revised_into_integer_cents",
              current["version"] == 2 and current["revision"] != obsolete["revision"],
              {"obsolete_revision": obsolete["revision"], "current_revision": current["revision"]})

        failure_evidence = cli("remember", "--source", "failing-tests", "--file",
                               str(failing_tests), "--strategy", "fixed")
        check("observed_failure_output_recorded",
              failure_evidence["processing"] == "complete",
              failure_evidence["revision"])

        handoff_v1 = cli(
            "handoff",
            "--title", "Invoice ledger integer-cent totals",
            "--description", "Disposable miniature invoice project used to demonstrate project memory.",
            "--objective", "Make invoice totals deterministic in integer cents and reject invalid batches.",
            "--completed", f"Requirements recorded from REQUIREMENTS.md (requirements revision {requirements['revision']}).",
            "--completed", f"Observed failing test suite recorded verbatim (failing-tests revision {failure_evidence['revision']}).",
            "--outstanding", "total_cents must return an integer amount of cents.",
            "--outstanding", "Duplicate invoice identifiers must be rejected.",
            "--outstanding", "Fractional cents must be rejected.",
            "--decision", DECISION_CURRENT,
            "--failed-approach", f"Binary floating-point totals drift; observed starter suite: {before_summary}.",
            "--evidence", f"requirements revision {requirements['revision']}",
            "--evidence", f"failing-tests revision {failure_evidence['revision']}",
            "--verification", "python3.12 -m unittest discover -v (run in the miniature project directory)",
            "--test-result", f"Agent-observed starter test run: {before_translation(before_ran, before_summary)}",
            "--constraint", "Amounts are integer cents; no floating-point totals.",
            "--constraint", "Synthetic project data only.",
            "--next", "Fix invoice.py and rerun the unittest suite.",
        )
        check("developer_handoff_v1_recorded",
              handoff_v1["version"] == 1 and handoff_v1["processing"] == "complete"
              and len(handoff_v1["claims"]) >= 10,
              {"revision": handoff_v1["revision"], "claims": len(handoff_v1["claims"])})

        # Stage 3: a fresh engineer process resumes the handoff and the demo
        # applies the minimal fix, then records the observed passing suite.
        stage("engineer_follow_up")
        cli("grant", "engineer", "--permissions", "read,submit,contribute")
        cli("grant", "verifier", "--permissions", "read")
        resumed = cli("resume", "--as", "engineer")
        state = resumed["handoff"]
        check("fresh_engineer_recovers_objective_and_constraints",
              state["available"] and state["revision"] == handoff_v1["revision"]
              and "integer cents" in (state["objective"] or "")
              and "Amounts are integer cents; no floating-point totals." in state["constraints"]
              and resumed["next_suggested_action"] == "Fix invoice.py and rerun the unittest suite.",
              state["revision"])
        check("fresh_engineer_sees_attribution_not_verification",
              state["attribution"]["status"] == "attributed"
              and "not independently verified" in state["attribution"]["note"]
              and state["failed_approaches"] == [
                  f"Binary floating-point totals drift; observed starter suite: {before_summary}."]
              and "implementation_files" in state["unavailable_fields"]
              and "required_approvals" in state["unavailable_fields"]
              and "next_action" not in state["unavailable_fields"])

        # The script applies the prepared fix; this is not model reasoning.
        (repo / "invoice.py").write_text(FIXED_INVOICE, encoding="utf-8")
        after_rc, after_output, after_summary, after_ran = _run_tests(repo)
        report["observed"].update({
            "tests_discovered_after_fix": after_ran,
            "passing_summary": after_summary,
            "returncode_after_fix": after_rc,
        })
        check("fixed_project_tests_pass", after_rc == 0 and after_summary == "OK" and after_ran == 4,
              f"{after_summary} ({after_ran} tests)")
        passing_tests = inputs / "passing-tests.txt"
        passing_tests.write_text(after_output, encoding="utf-8")

        passing = cli("remember", "--as", "engineer", "--source", "passing-tests", "--file",
                      str(passing_tests), "--strategy", "fixed")
        check("observed_passing_output_recorded", passing["processing"] == "complete",
              passing["revision"])
        progress = cli("remember", "--as", "engineer", "--source", "progress",
                       "Engineer applied the integer-cent fix in invoice.py and observed all 4 tests passing.")
        check("engineer_progress_attributed", progress["attribution"]["user"] == "engineer")

        handoff_v2 = cli(
            "handoff", "--as", "engineer",
            "--title", "Invoice ledger integer-cent totals",
            "--description", "Disposable miniature invoice project used to demonstrate project memory.",
            "--objective", "Make invoice totals deterministic in integer cents and reject invalid batches.",
            "--completed", f"Requirements recorded from REQUIREMENTS.md (requirements revision {requirements['revision']}).",
            "--completed", f"Observed failing test suite recorded verbatim (failing-tests revision {failure_evidence['revision']}).",
            "--completed", "invoice.py fixed to sum integer cents, reject duplicate/missing identifiers and reject fractional cents.",
            "--completed", f"Observed passing test suite recorded verbatim (passing-tests revision {passing['revision']}).",
            "--decision", DECISION_CURRENT,
            "--failed-approach", f"Binary floating-point totals drift; observed starter suite: {before_summary}.",
            "--evidence", f"requirements revision {requirements['revision']}",
            "--evidence", f"failing-tests revision {failure_evidence['revision']}",
            "--evidence", f"passing-tests revision {passing['revision']}",
            "--implementation-file", "invoice.py",
            "--implementation-file", "test_invoice.py",
            "--verification", "python3.12 -m unittest discover -v (run in the miniature project directory)",
            "--test-result", f"Agent-observed final test run: {after_translation(after_ran, after_summary)}",
            "--constraint", "Amounts are integer cents; no floating-point totals.",
            "--constraint", "Synthetic project data only.",
            "--next", "Review the diff and integrate the integer-cent ledger into the target codebase.",
        )
        check("engineer_handoff_v2_recorded",
              handoff_v2["version"] == 2 and handoff_v2["parent"] == handoff_v1["revision"]
              and handoff_v2["revision"] != handoff_v1["revision"],
              {"revision": handoff_v2["revision"], "claims": len(handoff_v2["claims"])})

        # Stage 4: independent verifier process confirms the recovered memory.
        stage("verifier")
        verified = cli("resume", "--as", "verifier")
        vstate = verified["handoff"]
        check("verifier_reads_current_handoff",
              vstate["revision"] == handoff_v2["revision"] and vstate["version"] == 2
              and vstate["decisions"] == [DECISION_CURRENT]
              and vstate["outstanding"] == []
              and vstate["implementation_files"] == ["invoice.py", "test_invoice.py"]
              and verified["next_suggested_action"]
              == "Review the diff and integrate the integer-cent ledger into the target codebase.",
              vstate["revision"])
        stale_assertions = [item["assertion"] for item in vstate["stale_claims"]]
        check("superseded_plan_is_marked_stale_in_resume",
              "Next action: Fix invoice.py and rerun the unittest suite." in stale_assertions
              and "Test result (agent-reported): Agent-observed starter test run: 4 tests failed (FAILED (failures=3))"
              in stale_assertions
              and all(item["revision"] == handoff_v1["revision"] for item in vstate["stale_claims"]),
              stale_assertions)
        check("restated_fields_are_not_stale",
              DECISION_CURRENT_CLAIM not in stale_assertions
              and "Constraint: Amounts are integer cents; no floating-point totals." not in stale_assertions)

        failing_show = cli("show", "--as", "verifier", "--source", "failing-tests",
                           "--revision", failure_evidence["revision"])
        passing_show = cli("show", "--as", "verifier", "--source", "passing-tests",
                           "--revision", passing["revision"])
        check("evidence_content_matches_observed_test_runs",
              failing_show["content"] == before_output
              and passing_show["content"] == after_output
              and failing_show["freshness"] == "current"
              and passing_show["freshness"] == "current"
              and "FAILED (failures=3)" in failing_show["content"]
              and passing_show["content"].rstrip().endswith("OK"))

        search = cli("search", "--as", "verifier", "duplicate identifiers rejected")
        check("search_finds_current_requirements_and_handoff",
              search["status"] == "context"
              and {"requirements", "handoff"} <= {item["source"] for item in search["items"]},
              sorted({item["source"] for item in search["items"]}))
        decision_search = cli("search", "--as", "verifier", "integer cents")
        check("search_finds_current_decision_not_obsolete_one",
              decision_search["status"] == "context"
              and "decision-currency" in {item["source"] for item in decision_search["items"]}
              and any("Store and sum invoice currency as integer cents" in (item.get("text") or "")
                      for item in decision_search["items"] if item["source"] == "decision-currency"),
              sorted({item["source"] for item in decision_search["items"]}))

        obsolete_show = cli("show", "--as", "verifier", "--source", "decision-currency",
                            "--revision", obsolete["revision"])
        current_show = cli("show", "--as", "verifier", "--source", "decision-currency")
        check("obsolete_decision_is_history_not_current",
              obsolete_show["freshness"] == "stale"
              and obsolete_show["latest"] == current["revision"]
              and DECISION_OBSOLETE_BODY in obsolete_show["content"]
              and current_show["freshness"] == "current"
              and DECISION_CURRENT in current_show["content"]
              and "binary floating point" not in current_show["content"])
        # The current handoff still discusses the failed floating-point approach,
        # so that phrase may legitimately match the handoff.  The obsolete
        # decision source itself must not surface in strong search.
        residual = cli("search", "--as", "verifier", "binary floating point")
        residual_sources = {item["source"] for item in residual["items"]}
        check("stale_obsolete_decision_excluded_from_strong_search",
              residual["status"] in ("context", "abstain")
              and "decision-currency" not in residual_sources
              and DECISION_OBSOLETE_BODY not in json.dumps(residual)
              and residual_sources <= {"handoff"},
              {"status": residual["status"], "sources": sorted(residual_sources)})

        denied = cli("remember", "--as", "verifier", "--source", "verifier-note",
                     "Verifier must not write.", expect=4)
        check("read_only_verifier_cannot_write",
              denied.get("ok") is False and denied.get("error", {}).get("code") == "denied")
        final_status = cli("status", "--as", "verifier")
        check("no_unauthorized_write_persisted",
              final_status["visible"]["sources"] == 6
              and final_status["visible"]["pending_jobs"] == 0
              and final_status["visible"]["failed_jobs"] == 0,
              final_status["visible"])

        report["artifacts"] = {
            "workspace_id": init["workspace"]["workspace_id"],
            "requirements_revision": requirements["revision"],
            "failing_tests_revision": failure_evidence["revision"],
            "passing_tests_revision": passing["revision"],
            "obsolete_decision_revision": obsolete["revision"],
            "current_decision_revision": current["revision"],
            "handoff_v1_revision": handoff_v1["revision"],
            "handoff_v2_revision": handoff_v2["revision"],
        }
        report["note"] = (
            "Deterministic scripted product demonstration of project memory, not an LLM reasoning result."
        )
        report["ok"] = True
        report["summary"] = {"passed": len(checks), "failed": 0, "total": len(checks)}
    except DemoFailure as exc:
        report["ok"] = False
        report["failure"] = {"message": exc.message, "diagnostic": exc.diagnostic}
        report["summary"] = {
            "passed": sum(1 for item in checks if item["ok"]),
            "failed": sum(1 for item in checks if not item["ok"]),
            "total": len(checks),
        }
        if current_stage is not None:
            current_stage["ok"] = False
    except Exception as exc:  # noqa: BLE001 - report, do not hide
        report["ok"] = False
        report["failure"] = {"message": f"unexpected error: {type(exc).__name__}: {exc}", "diagnostic": None}
        report["summary"] = {
            "passed": sum(1 for item in checks if item["ok"]),
            "failed": sum(1 for item in checks if not item["ok"]) + 1,
            "total": len(checks) + 1,
        }
        if current_stage is not None:
            current_stage["ok"] = False
    finally:
        report["workspace_retained"] = bool(keep)
        if keep:
            report["workspace"] = str(workspace)
            report["project_directory"] = str(repo)
        else:
            shutil.rmtree(temp_root, ignore_errors=True)
        report["duration_seconds"] = round(time.monotonic() - started, 3)
    if report_path:
        path = Path(report_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                        encoding="utf-8")
    return report


def before_translation(ran, summary):
    return f"{ran} tests failed ({summary})" if ran is not None else summary


def after_translation(ran, summary):
    return f"{ran} tests passed ({summary})" if ran is not None else summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--keep", action="store_true", help="keep the disposable project and workspace")
    parser.add_argument("--report", help="write the JSON report to this path")
    parser.add_argument("--repeat", type=int, default=1, help="number of fresh demonstrations to run")
    args = parser.parse_args(argv)
    if args.repeat < 1:
        parser.error("--repeat must be at least 1")
    reports = [run_demo(keep=args.keep, report_path=None) for _ in range(args.repeat)]
    if len(reports) == 1:
        output = reports[0]
    else:
        output = {
            "demo": "project_memory_bugfix",
            "ok": all(item["ok"] for item in reports),
            "runs": len(reports),
            "passed_runs": sum(1 for item in reports if item["ok"]),
            "results": reports,
        }
    if args.report:
        path = Path(args.report)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(output, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                        encoding="utf-8")
    print(json.dumps(output, ensure_ascii=False, sort_keys=True, indent=2))
    return 0 if output["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
