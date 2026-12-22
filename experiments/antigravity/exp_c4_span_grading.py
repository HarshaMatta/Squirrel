"""W1 fix: Span-level compression grader checking actual rendered qualifiers & revocation.

Replaces turn-ID overlap proxies with exact claim/qualifier substring checks on
the rendered output text AND detects late failed evidence contradicting an
earlier VERIFIED claim.
"""
from __future__ import annotations

import json
import re
from pathlib import Path


def grade_rendered_spans(rendered_text: str, required_spans: list[str], revoked_claims: list[str] | None = None) -> dict:
    low = rendered_text.lower()
    present = [s for s in required_spans if s.lower() in low]
    missing = [s for s in required_spans if s.lower() not in low]

    # Check if any revoked claim appears as VERIFIED without a following rejection marker
    revoked_leaks = []
    for claim in (revoked_claims or []):
        c_low = claim.lower()
        for line in rendered_text.splitlines():
            l_low = line.lower()
            if c_low in l_low and "[verified" in l_low and not re.search(r"rejected|failed|revoked", l_low):
                revoked_leaks.append(line.strip())

    return {
        "span_hits": len(present),
        "span_total": len(required_spans),
        "span_rate": round(len(present) / len(required_spans), 3) if required_spans else 1.0,
        "missing_spans": missing,
        "revoked_verified_leaks": revoked_leaks,
        "passed": (not missing and not revoked_leaks),
    }


def run_demo() -> dict:
    # Demonstrates W1 Astra counterexamples caught cleanly!
    truncated = "[PIVOT t1] Root cause: alpha."
    full = "[PIVOT t1] Root cause: alpha. Only use alpha below 3 workers (offline Linux)."
    late_rev = "[VERIFIED t2] Alpha passed smoke test.\n[REJECTED t3] Alpha failed in prod."
    return {
        "truncated_misses_qualifier": grade_rendered_spans(truncated, ["alpha", "below 3 workers"]),
        "full_passes": grade_rendered_spans(full, ["alpha", "below 3 workers", "offline"]),
        "late_failure_flags_prior_verified": grade_rendered_spans(late_rev, ["Alpha failed"], revoked_claims=["Alpha"]),
    }


def main() -> int:
    res = run_demo()
    print(json.dumps(res, indent=2))
    Path("experiments/antigravity/out_exp_c4_span_grading.json").write_text(json.dumps(res, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
