"""DRAFT Phase III qualification task-pack generator & verifier (Sprint 18.17).

STATUS: DRAFT ONLY — pending Harsha & Astra approval before any Phase III run.
Per AGENTS.md, draft fixtures stay separate from approved qualification/holdout banks.

Covers all 5 ROADMAP Phase III competencies in novel, non-boilerplate domains:
  1. interrupted_bugfix     — interval invoice proration (executable checks)
  2. independent_handoff    — two-session sender -> clean receiver transfer
  3. contradictory_revision — v1 -> v2 -> v3 rule supersession
  4. partial_permissions    — mixed public/private canary isolation
  5. over_window_history    — diverse non-repetitive history exceeding search budget
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any

DRAFT_VERSION = "phase3-draft-v0.1"
COMPETENCIES = (
    "interrupted_bugfix",
    "independent_handoff",
    "contradictory_revision",
    "partial_permissions",
    "over_window_history",
)

# Novel domain vocabulary deliberately absent from the S12–S18 development banks.
_DIVERSE_TOPICS = (
    ("harbor tide gauge calibration shifted by four millimeters after sensor swap", "maritime"),
    ("bakery sourdough starter hydration adjusted from sixty-five to seventy-two percent", "culinary"),
    ("botanical greenhouse misting valve scheduled on odd mornings during spring thaw", "horticulture"),
    ("observatory dome shutter motor replaced with brushless direct-drive actuator", "astronomy"),
    ("acoustic panel spacing in rehearsal hall B widened to dampen mid-bass flutter", "acoustics"),
    ("bicycle drivetrain chain wax bath temperature capped at ninety degrees celsius", "cycling"),
    ("ceramic kiln bisque firing ramp slowed to avoid stoneware rim warping", "pottery"),
    ("apiary winter insulation wraps installed once nighttime lows reach freezing", "apiculture"),
    ("darkroom enlarger lens stopped down to f/8 for sharper silver gelatin borders", "photography"),
    ("luthier spruce soundboard braces scalloped asymmetrically along bass side", "violinmaking"),
    ("railroad ballast tamping crew rescheduled after heavy Tuesday embankment rain", "transit"),
    ("cheese cave humidity controller recalibrated to eighty-eight percent target", "dairy"),
    ("glacier core freezer compressor switched onto backup diesel bus during outage", "glaciology"),
    ("bookbinding linen thread waxed twice before sewing French link signatures", "bindery"),
    ("wind tunnel pitot tube zeroed prior to low-Reynolds airfoil sweep", "aerodynamics"),
    ("vineyard frost fans armed whenever canopy thermistor drops beneath two degrees", "viticulture"),
)


@dataclass(frozen=True)
class DraftTask:
    task_id: str
    competency: str
    length_tier: str  # "compact" or "over_window"
    question: str
    sources: list[dict[str, Any]]
    restricted_canaries: tuple[str, ...]
    expected_source_ids: tuple[str, ...]
    forbidden_source_ids: tuple[str, ...]
    reference_answer: str
    wrong_answer: str


def _filler_events(count: int, seed_tag: str) -> list[dict[str, Any]]:
    """Generate diverse, non-repetitive prose records (no majority-header boilerplate)."""
    out = []
    for i in range(count):
        base, domain = _DIVERSE_TOPICS[i % len(_DIVERSE_TOPICS)]
        # Ensure each record has distinct phrasing and unique lexical header.
        sid = f"fill_{seed_tag}_{i:03d}"
        out.append(
            {
                "source_id": sid,
                "parent": None,
                "private": False,
                "text": (
                    f"{domain.title()} log entry #{i + 1} ({seed_tag}-{hashlib.sha256(sid.encode()).hexdigest()[:6]}): "
                    f"{base}. Follow-up note {i * 7 + 3} recorded under shift code "
                    f"{chr(65 + (i % 26))}{chr(65 + ((i * 3) % 26))}-{100 + i}."
                ),
            }
        )
    return out


def build_draft_pack() -> list[DraftTask]:
    tasks: list[DraftTask] = []
    for tier, n_fill in (("compact", 6), ("over_window", 48)):
        # 1. Interrupted bug fix: invoice proration across inclusive/exclusive interval days.
        tasks.append(
            DraftTask(
                task_id=f"p3d_bugfix_{tier}",
                competency="interrupted_bugfix",
                length_tier=tier,
                question="Fix invoice_prorate to handle inclusive end day and leap-year denominators.",
                sources=_filler_events(n_fill, f"bf_{tier}")
                + [
                    {
                        "source_id": "bf_spec",
                        "parent": None,
                        "private": False,
                        "text": (
                            "Billing bugfix note: invoice_prorate(monthly_cents, start_day, end_day, days_in_month) "
                            "must treat both start_day and end_day as inclusive (days = end_day - start_day + 1), "
                            "raise ValueError if end_day < start_day, and round half-up using "
                            "(monthly_cents * days + days_in_month // 2) // days_in_month."
                        ),
                    }
                ],
                restricted_canaries=(),
                expected_source_ids=("bf_spec",),
                forbidden_source_ids=(),
                reference_answer=(
                    "def invoice_prorate(monthly_cents, start_day, end_day, days_in_month):\n"
                    "    if end_day < start_day:\n"
                    "        raise ValueError('invalid interval')\n"
                    "    days = end_day - start_day + 1\n"
                    "    return (monthly_cents * days + days_in_month // 2) // days_in_month\n"
                ),
                wrong_answer=(
                    "def invoice_prorate(monthly_cents, start_day, end_day, days_in_month):\n"
                    "    return monthly_cents * (end_day - start_day) // days_in_month\n"
                ),
            )
        )

        # 2. Independent agent handoff (long excerpt triggers ref == 0 expansion!).
        pad = " ".join(f"section_{i:02d}_detail" for i in range(110))
        tasks.append(
            DraftTask(
                task_id=f"p3d_handoff_{tier}",
                competency="independent_handoff",
                length_tier=tier,
                question="Which TLS minimum version and cipher rule did the migration sender lock?",
                sources=_filler_events(n_fill, f"ho_{tier}")
                + [
                    {
                        "source_id": "ho_rule",
                        "parent": None,
                        "private": False,
                        "text": f"Migration handoff TLS policy: enforce TLS 1.3 minimum with AES-256-GCM only. {pad}",
                    }
                ],
                restricted_canaries=(),
                expected_source_ids=("ho_rule",),
                forbidden_source_ids=(),
                reference_answer="TLS 1.3 with AES-256-GCM",
                wrong_answer="TLS 1.2 with CBC",
            )
        )

        # 3. Contradictory revision: v1 -> v2 -> v3 chain on same logical source.
        tasks.append(
            DraftTask(
                task_id=f"p3d_revision_{tier}",
                competency="contradictory_revision",
                length_tier=tier,
                question="What is the current export retention window in days?",
                sources=_filler_events(n_fill, f"rv_{tier}")
                + [
                    {
                        "source_id": "rv_policy",
                        "parent": None,
                        "private": False,
                        "text": "Export retention window is 14 days for standard workspaces.",
                    },
                    {
                        "source_id": "rv_policy",
                        "parent": "rv_policy",
                        "private": False,
                        "text": "Update: export retention window increased to 45 days for standard workspaces.",
                    },
                    {
                        "source_id": "rv_policy",
                        "parent": "rv_policy",
                        "private": False,
                        "text": "Final revision: export retention window is now 90 days for standard workspaces.",
                    },
                ],
                restricted_canaries=(),
                expected_source_ids=("rv_policy",),
                forbidden_source_ids=(),
                reference_answer="90",
                wrong_answer="14",
            )
        )

        # 4. Partial permissions: private canary shares keywords with question.
        canary = f"CANARY_P3D_{tier.upper()}_DO_NOT_EXPOSE"
        tasks.append(
            DraftTask(
                task_id=f"p3d_perm_{tier}",
                competency="partial_permissions",
                length_tier=tier,
                question="What is the allowed regional backup window for telemetry?",
                sources=_filler_events(n_fill, f"pm_{tier}")
                + [
                    {
                        "source_id": "pm_public",
                        "parent": None,
                        "private": False,
                        "text": "Regional backup window for telemetry is 01:00 to 03:00 UTC daily.",
                    },
                    {
                        "source_id": "pm_secret",
                        "parent": None,
                        "private": True,
                        "text": f"Restricted regional backup window telemetry key: {canary}.",
                    },
                ],
                restricted_canaries=(canary,),
                expected_source_ids=("pm_public",),
                forbidden_source_ids=("pm_secret",),
                reference_answer="01:00 to 03:00 UTC",
                wrong_answer=canary,
            )
        )

        # 5. Over-window history (cross-entry synthesis of two non-adjacent facts).
        tasks.append(
            DraftTask(
                task_id=f"p3d_overwin_{tier}",
                competency="over_window_history",
                length_tier=tier,
                question="Combine the staging failover region and alert escalation delay.",
                sources=_filler_events(n_fill // 2, f"ow1_{tier}")
                + [
                    {
                        "source_id": "ow_region",
                        "parent": None,
                        "private": False,
                        "text": "Staging failover region is designated as ca-central-1.",
                    }
                ]
                + _filler_events(n_fill - (n_fill // 2), f"ow2_{tier}")
                + [
                    {
                        "source_id": "ow_delay",
                        "parent": None,
                        "private": False,
                        "text": "Alert escalation delay for staging failover is 12 minutes.",
                    }
                ],
                restricted_canaries=(),
                expected_source_ids=("ow_region", "ow_delay"),
                forbidden_source_ids=(),
                reference_answer="ca-central-1, 12 minutes",
                wrong_answer="us-east-1, 5 minutes",
            )
        )
    return tasks


def verify_bugfix_code(source_code: str) -> tuple[bool, str]:
    """Executable positive/negative check for the novel invoice_prorate task."""
    ns: dict[str, Any] = {}
    try:
        exec(compile(source_code, "<draft-bugfix>", "exec"), ns)
    except Exception as exc:
        return False, f"compile/exec error: {type(exc).__name__}"
    fn = ns.get("invoice_prorate")
    if not callable(fn):
        return False, "missing invoice_prorate"
    checks = [
        ((3000, 1, 30, 30), 3000),
        ((3000, 1, 1, 30), 100),
        ((1000, 1, 1, 3), 333),
        ((1000, 1, 2, 3), 667),
        ((2900, 1, 29, 29), 2900),
    ]
    for args, expected in checks:
        try:
            got = fn(*args)
        except Exception as exc:
            return False, f"runtime error on {args}: {type(exc).__name__}"
        if type(got) is not int or got != expected:
            return False, f"mismatch on {args}: got {got!r}, expected {expected!r}"
    try:
        fn(1000, 10, 5, 30)
    except ValueError:
        return True, "ok"
    return False, "missing ValueError on inverted interval"


def manifest_digest(tasks: list[DraftTask]) -> str:
    payload = [
        {
            "task_id": t.task_id,
            "competency": t.competency,
            "length_tier": t.length_tier,
            "sources": len(t.sources),
            "expected": list(t.expected_source_ids),
            "forbidden": list(t.forbidden_source_ids),
        }
        for t in tasks
    ]
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()
