"""Cross-process invoice handoff demonstration for the Squirrel product CLI.

Every operation runs as a fresh Python process through ``memengine.cli`` in a
disposable workspace outside Git.  The scenario is synthetic: no real
invoices, personal data, network services, or hosted inference are used.

Run from the checkout root::

    python3.12 -m tools.handoff_demo

Add ``--report path.json`` to save the machine-readable report and ``--keep``
to retain the disposable workspace for inspection.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parents[1]

REQUIREMENTS = (
    "Invoice currency values must be represented in integer cents. "
    "Invoice records must preserve their original identifiers. "
    "Duplicate invoice identifiers must be rejected. "
    "A previous implementation used floating-point arithmetic and has a known rounding issue."
)
DECISION_OBSOLETE = (
    "Calculate invoice totals using binary floating-point arithmetic for now."
)
DECISION_CURRENT = (
    "Calculate invoice totals using integer-cent arithmetic so rounding is deterministic."
)
DECISION_REVISED = (
    "Calculate invoice totals with explicit integer-cent arithmetic and reject non-integer minor units."
)
DECISION_RECORD = "Decision: " + DECISION_CURRENT
DECISION_OBSOLETE_RECORD = "Decision: " + DECISION_OBSOLETE
EVIDENCE = (
    "# Rounding evidence\n\n"
    "Synthetic check: binary floating point produced 0.1 + 0.2 = 0.30000000000000004.\n"
    "Expected invoice INV-0001 total: 300 integer cents.\n"
    "Duplicate invoice identifiers must be rejected before calculation.\n"
)
PROGRESS_SENDER = (
    "Progress: requirements, currency decision, rounding evidence and outstanding work recorded; "
    "total calculation not yet implemented."
)
PROGRESS_RECEIVER = (
    "Progress (receiver): deterministic total calculation started; integer-cent helper drafted; "
    "duplicate identifier check pending."
)
PROGRESS_REVISED_HANDOFF = (
    "Progress: deterministic integer-cent total calculation implemented for INV-0001; "
    "duplicate identifier rejection still outstanding."
)
PRIVATE_CANARY = "CANARY_RESTRICTED_VENDOR_RATE_7319"
PRIVATE_SOURCE = "private-vendor-terms"
PRIVATE_CONTENT = (
    f"Confidential vendor terms. {PRIVATE_CANARY}: vendor rebate is 900 cents per invoice. "
    "Do not share outside the owner identity."
)


class DemoFailure(Exception):
    def __init__(self, message, diagnostic=None):
        super().__init__(message)
        self.message = message
        self.diagnostic = diagnostic


def _clean_env():
    env = dict(os.environ)
    for name in ("SQUIRREL_WORKSPACE", "SQUIRREL_HYBRID", "SQUIRREL_HYBRID_DECOMPOSE",
                 "SQUIRREL_HYBRID_FUSION", "SQUIRREL_TRACE"):
        env.pop(name, None)
    return env


def run_cli(workspace, *args, expect=0, timeout=60):
    """Run one independent CLI process and return its parsed JSON result."""
    command = [sys.executable, "-m", "memengine.cli", "--workspace", str(workspace), *args, "--json"]
    proc = subprocess.run(command, cwd=str(PACKAGE_ROOT), capture_output=True, text=True,
                          timeout=timeout, env=_clean_env())
    parsed = None
    try:
        parsed = json.loads(proc.stdout)
    except json.JSONDecodeError:
        parsed = None
    if proc.returncode != expect or not isinstance(parsed, dict):
        diagnostic = {
            "command": list(args),
            "returncode": proc.returncode,
            "expected_returncode": expect,
            "stdout": proc.stdout[-2000:],
            "stderr": proc.stderr[-2000:],
        }
        raise DemoFailure(f"CLI command failed: {' '.join(args)}", diagnostic)
    return parsed


def check_record(checks, name, condition, detail=None):
    checks.append({"name": name, "ok": bool(condition), "detail": detail})
    if not condition:
        raise DemoFailure(f"check failed: {name}", {"check": name, "detail": detail})


def _make_temp_base():
    for candidate in ("/private/tmp", "/tmp"):
        path = Path(candidate)
        if path.is_dir() and os.access(path, os.W_OK):
            return str(path)
    return tempfile.gettempdir()


def run_demo(*, keep=False, report_path=None):
    started = time.monotonic()
    report = {
        "demo": "invoice_cross_process_handoff",
        "synthetic": True,
        "ok": False,
        "started_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "stages": [],
        "checks": [],
        "summary": {"passed": 0, "failed": 0, "total": 0},
        "network_used": False,
        "hosted_inference_used": False,
    }
    temp_root = Path(tempfile.mkdtemp(prefix="squirrel-handoff-", dir=_make_temp_base()))
    os.chmod(temp_root, 0o700)
    workspace = temp_root / "workspace"
    inputs = temp_root / "inputs"
    inputs.mkdir(mode=0o700)
    checks = report["checks"]
    current_stage = None

    def stage(name):
        nonlocal current_stage
        current_stage = {"stage": name, "ok": True, "processes": 0}
        report["stages"].append(current_stage)

    def record_process():
        current_stage["processes"] += 1

    def cli(*args, expect=0):
        record_process()
        return run_cli(workspace, *args, expect=expect)

    try:
        # Stage 1: fresh workspace initialization.
        stage("init")
        init = cli("init", "--project", "invoice_handoff")
        check_record(checks, "init_creates_workspace",
                     init.get("ok") and init.get("initialized") and not init.get("already_initialized"),
                     f"workspace_id={init.get('workspace', {}).get('workspace_id')}")
        again = cli("init", "--project", "invoice_handoff")
        check_record(checks, "init_is_idempotent",
                     again.get("already_initialized") is True
                     and again["workspace"]["workspace_id"] == init["workspace"]["workspace_id"])

        # Stage 2: sender records requirements, decision, evidence, progress,
        # an operational restriction, and the initial handoff.
        stage("sender")
        requirements = cli("remember", "--source", "requirements", REQUIREMENTS)
        requirements_revision = requirements["revision"]
        check_record(checks, "requirements_processed",
                     requirements["processing"] == "complete", requirements_revision)

        obsolete = cli("remember", "--source", "decision-currency", DECISION_OBSOLETE_RECORD)
        obsolete_revision = obsolete["revision"]
        current = cli("remember", "--source", "decision-currency", DECISION_RECORD,
                      "--replace")
        current_revision = current["revision"]
        check_record(checks, "decision_source_revised",
                     current_revision != obsolete_revision and current["version"] == 2)

        evidence_file = inputs / "evidence-rounding.md"
        evidence_file.write_text(EVIDENCE, encoding="utf-8")
        evidence = cli("remember", "--source", "evidence-rounding", "--file", str(evidence_file))
        evidence_revision = evidence["revision"]
        check_record(checks, "evidence_file_ingested",
                     evidence["processing"] == "complete" and evidence["kind"] == "document",
                     evidence_revision)

        progress = cli("remember", "--source", "progress", PROGRESS_SENDER)
        sender_progress_revision = progress["revision"]

        private = cli("remember", "--source", PRIVATE_SOURCE, PRIVATE_CONTENT)
        restricted = cli("restrict", "--source", PRIVATE_SOURCE)
        check_record(checks, "private_source_recorded_and_restricted",
                     private["processing"] == "complete" and restricted["version"] == 2)
        owner_private = cli("show", "--source", PRIVATE_SOURCE)
        check_record(checks, "owner_can_read_restricted_source",
                     PRIVATE_CANARY in owner_private["content"])

        cli("grant", "receiver", "--permissions", "read,submit,contribute")
        cli("grant", "verifier", "--permissions", "read")
        cli("grant", "contractor", "--permissions", "read")

        handoff_v1 = cli(
            "handoff",
            "--title", "Invoice deterministic totals",
            "--description", "Synthetic invoice processing project for the cross-process handoff demonstration.",
            "--objective", "Implement a deterministic invoice total calculation that preserves original identifiers.",
            "--completed", f"Requirements recorded in source requirements revision {requirements_revision}.",
            "--completed", f"Rounding evidence recorded in source evidence-rounding revision {evidence_revision}.",
            "--completed", f"Sender progress recorded in source progress revision {sender_progress_revision}.",
            "--outstanding", "Implement deterministic total calculation in integer cents.",
            "--outstanding", "Reject duplicate invoice identifiers before calculation.",
            "--decision", DECISION_CURRENT,
            "--evidence", f"source evidence-rounding revision {evidence_revision}",
            "--evidence", f"source requirements revision {requirements_revision}",
            "--failed-approach", "Binary floating-point arithmetic for currency totals caused rounding drift.",
            "--constraint", "Publication requires explicit owner approval.",
            "--constraint", "Preserve original invoice identifiers and reject duplicates.",
            "--approval", "Owner approval before publication.",
            "--uncertainty", "No test suite exists yet for the new total calculation.",
            "--next", "Implement the deterministic integer-cent total calculation and add a failing-first unit test.",
        )
        handoff_v1_revision = handoff_v1["revision"]
        check_record(checks, "sender_handoff_recorded",
                     handoff_v1["processing"] == "complete" and handoff_v1["version"] == 1
                     and len(handoff_v1["claims"]) >= 8,
                     f"{handoff_v1_revision} ({len(handoff_v1['claims'])} claims)")

        # Stage 3: a fresh receiver process recovers state and records progress.
        stage("receiver")
        resumed = cli("resume", "--as", "receiver")
        handoff = resumed["handoff"]
        check_record(checks, "receiver_recovers_handoff",
                     handoff["available"] and handoff["revision"] == handoff_v1_revision
                     and resumed["state"] == "handoff_found")
        check_record(checks, "receiver_recovers_active_requirement",
                     "deterministic invoice total calculation" in (handoff["objective"] or "")
                     and any("integer cents" in item for item in handoff["outstanding"]
                             + handoff["decisions"] + [handoff["objective"] or ""]))
        check_record(checks, "receiver_recovers_current_decision",
                     handoff["decisions"] == [DECISION_CURRENT], str(handoff["decisions"]))
        check_record(checks, "receiver_recovers_outstanding_task",
                     "Reject duplicate invoice identifiers before calculation." in handoff["outstanding"]
                     and "Implement deterministic total calculation in integer cents." in handoff["outstanding"])
        check_record(checks, "receiver_recovers_correct_evidence_source",
                     f"source evidence-rounding revision {evidence_revision}" in handoff["evidence"]
                     and f"source requirements revision {requirements_revision}" in handoff["evidence"])
        check_record(checks, "receiver_recovers_operational_restriction",
                     "Publication requires explicit owner approval." in handoff["constraints"]
                     and "Owner approval before publication." in handoff["required_approvals"])
        check_record(checks, "receiver_sees_attribution_and_no_stale_claims",
                     handoff["attribution"]["status"] == "attributed"
                     and handoff["stale_claims"] == []
                     and "objective" not in handoff["unavailable_fields"]
                     and "constraints" not in handoff["unavailable_fields"]
                     and resumed["next_suggested_action"].startswith("Implement the deterministic integer-cent"))

        receiver_progress = cli("remember", "--as", "receiver", "--source", "progress",
                                "--replace", PROGRESS_RECEIVER)
        receiver_progress_revision = receiver_progress["revision"]
        check_record(checks, "receiver_records_progress",
                     receiver_progress["processing"] == "complete"
                     and receiver_progress_revision != sender_progress_revision
                     and receiver_progress["version"] == 2)

        # Stage 4: an independent verifier checks persistence and attribution.
        stage("verifier")
        shown_progress = cli("show", "--as", "verifier", "--source", "progress",
                             "--revision", receiver_progress_revision)
        check_record(checks, "verifier_confirms_receiver_progress_persists",
                     shown_progress["freshness"] == "current"
                     and shown_progress["latest"] == receiver_progress_revision
                     and "Progress (receiver)" in shown_progress["content"])
        shown_evidence = cli("show", "--as", "verifier", "--source", "evidence-rounding",
                             "--revision", evidence_revision)
        check_record(checks, "verifier_confirms_evidence_attributable",
                     shown_evidence["freshness"] == "current"
                     and shown_evidence["content"] == EVIDENCE
                     and shown_evidence["revision"] == evidence_revision)
        old_decision = cli("show", "--as", "verifier", "--source", "decision-currency",
                           "--revision", obsolete_revision)
        new_decision = cli("show", "--as", "verifier", "--source", "decision-currency",
                           "--revision", current_revision)
        check_record(checks, "current_and_obsolete_decisions_distinguishable",
                     old_decision["freshness"] == "stale"
                     and DECISION_OBSOLETE in old_decision["content"]
                     and new_decision["freshness"] == "current"
                     and DECISION_CURRENT in new_decision["content"]
                     and new_decision["latest"] == current_revision)
        verifier_resume = cli("resume", "--as", "verifier")
        check_record(checks, "verifier_reads_same_handoff",
                     verifier_resume["handoff"]["revision"] == handoff_v1_revision)
        denied = cli("remember", "--as", "verifier", "--source", "unauthorized-verifier-note",
                     "Verifier must not write.", expect=4)
        check_record(checks, "read_only_verifier_cannot_write",
                     denied.get("ok") is False and denied.get("error", {}).get("code") == "denied")

        # Stage 5: a restricted receiver cannot see restricted content or metadata.
        stage("restricted_receiver")
        restricted_search = cli("search", "vendor terms rebate confidential", "--as", "contractor")
        check_record(checks, "restricted_search_exposes_nothing",
                     restricted_search["items"] == []
                     and restricted_search["status"] == "abstain"
                     and PRIVATE_CANARY not in json.dumps(restricted_search)
                     and PRIVATE_SOURCE not in json.dumps(restricted_search))
        restricted_resume = cli("resume", "--as", "contractor")
        check_record(checks, "restricted_resume_exposes_nothing",
                     PRIVATE_CANARY not in json.dumps(restricted_resume)
                     and PRIVATE_SOURCE not in json.dumps(restricted_resume))
        hidden = cli("show", "--as", "contractor", "--source", PRIVATE_SOURCE, expect=5)
        missing = cli("show", "--as", "contractor", "--source", "no-such-source", expect=5)
        check_record(checks, "restricted_metadata_boundary",
                     hidden == missing
                     and PRIVATE_CANARY not in json.dumps(hidden)
                     and PRIVATE_SOURCE not in json.dumps(hidden))
        denied_restricted = cli("remember", "--as", "contractor", "--source", "contractor-note",
                                "Attempted unauthorized contribution.", expect=4)
        check_record(checks, "restricted_identity_cannot_write",
                     denied_restricted.get("error", {}).get("code") == "denied")
        after_denied = cli("search", "Attempted unauthorized contribution")
        check_record(checks, "denied_write_left_no_data",
                     after_denied["items"] == [])
        owner_status = cli("status")
        restricted_status = cli("status", "--as", "contractor")
        check_record(checks, "restricted_status_hides_source_counts",
                     restricted_status["visible"]["sources"] < owner_status["visible"]["sources"]
                     and PRIVATE_SOURCE not in json.dumps(restricted_status)
                     and PRIVATE_CANARY not in json.dumps(restricted_status))

        # Stage 6: revise the recorded decision and verify a fresh receiver keeps
        # the current decision distinct from its stale predecessor.
        stage("revision")
        handoff_v2 = cli(
            "handoff",
            "--title", "Invoice deterministic totals",
            "--description", "Synthetic invoice processing project for the cross-process handoff demonstration.",
            "--objective", "Implement a deterministic invoice total calculation that preserves original identifiers.",
            "--completed", f"Requirements recorded in source requirements revision {requirements_revision}.",
            "--completed", f"Rounding evidence recorded in source evidence-rounding revision {evidence_revision}.",
            "--completed", f"Receiver progress recorded in source progress revision {receiver_progress_revision}.",
            "--outstanding", "Reject duplicate invoice identifiers before calculation.",
            "--decision", DECISION_REVISED,
            "--evidence", f"source evidence-rounding revision {evidence_revision}",
            "--evidence", f"source requirements revision {requirements_revision}",
            "--failed-approach", "Binary floating-point arithmetic for currency totals caused rounding drift.",
            "--constraint", "Publication requires explicit owner approval.",
            "--constraint", "Preserve original invoice identifiers and reject duplicates.",
            "--approval", "Owner approval before publication.",
            "--uncertainty", "No test suite exists yet for the new total calculation.",
            "--next", "Add duplicate-identifier rejection tests and request owner approval to publish.",
        )
        handoff_v2_revision = handoff_v2["revision"]
        check_record(checks, "revised_handoff_is_new_version",
                     handoff_v2_revision != handoff_v1_revision and handoff_v2["version"] == 2)
        fresh = cli("resume", "--as", "receiver")
        revised = fresh["handoff"]
        stale_assertions = [item["assertion"] for item in revised["stale_claims"]]
        check_record(checks, "fresh_receiver_gets_revised_decision",
                     fresh["state"] == "handoff_found"
                     and revised["revision"] == handoff_v2_revision
                     and revised["decisions"] == [DECISION_REVISED]
                     and DECISION_CURRENT not in revised["decisions"])
        check_record(checks, "obsolete_decision_is_marked_stale",
                     f"Decision: {DECISION_CURRENT}" in stale_assertions
                     and all(item["revision"] == handoff_v1_revision
                             for item in revised["stale_claims"]))
        check_record(checks, "revised_handoff_retains_evidence_and_constraints",
                     f"source evidence-rounding revision {evidence_revision}" in revised["evidence"]
                     and "Publication requires explicit owner approval." in revised["constraints"]
                     and "Add duplicate-identifier rejection tests and request owner approval to publish."
                     == fresh["next_suggested_action"])
        historical = cli("show", "--as", "receiver", "--source", "handoff",
                         "--revision", handoff_v1_revision)
        check_record(checks, "historical_handoff_still_attributable",
                     historical["freshness"] == "stale"
                     and historical["latest"] == handoff_v2_revision
                     and DECISION_CURRENT in historical["content"])

        report["artifacts"] = {
            "requirements_revision": requirements_revision,
            "evidence_revision": evidence_revision,
            "obsolete_decision_revision": obsolete_revision,
            "current_decision_revision": current_revision,
            "sender_progress_revision": sender_progress_revision,
            "receiver_progress_revision": receiver_progress_revision,
            "handoff_v1_revision": handoff_v1_revision,
            "handoff_v2_revision": handoff_v2_revision,
            "workspace_id": init["workspace"]["workspace_id"],
        }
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
    except Exception as exc:  # noqa: BLE001 - report diagnostic instead of hiding it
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
        else:
            shutil.rmtree(temp_root, ignore_errors=True)
        report["duration_seconds"] = round(time.monotonic() - started, 3)
    if report_path:
        path = Path(report_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                        encoding="utf-8")
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keep", action="store_true", help="keep the disposable workspace")
    parser.add_argument("--report", help="write the JSON report to this path")
    parser.add_argument("--repeat", type=int, default=1, help="run this many fresh demonstrations")
    args = parser.parse_args(argv)
    if args.repeat < 1:
        parser.error("--repeat must be at least 1")
    reports = []
    for _ in range(args.repeat):
        reports.append(run_demo(keep=args.keep, report_path=None))
    if len(reports) == 1:
        output = reports[0]
    else:
        output = {
            "demo": "invoice_cross_process_handoff",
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
