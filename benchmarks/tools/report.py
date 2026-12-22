"""Generate reproducible benchmark manifest and versioning metadata."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from benchmarks.tools.audit_quality import audit_tier1
from benchmarks.tools.validate_fixtures import canonical_sha256, validate_tier1, validate_tier2_dir


def build_manifest(root: Path) -> dict:
    drafts = root / "benchmarks/drafts"
    manifest = {
        "schema_version": "1.0.0",
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "status": "DRAFT_UNAPPROVED",
        "datasets": {},
    }
    for name in ("tier1_dev_v1.json", "tier1_expanded_v1.json", "tier1_hard_traps_v1.json"):
        p = drafts / name
        if p.exists():
            data = json.loads(p.read_text(encoding="utf-8"))
            errs = validate_tier1(data, require_global_unique_event_ids=True)
            manifest["datasets"][name] = {
                "sha256": canonical_sha256(data),
                "cases": len(data),
                "validation_errors": len(errs),
                "coverage": audit_tier1(data),
            }
    t2 = drafts / "tier2_logs_v1"
    if t2.is_dir():
        errs = validate_tier2_dir(t2)
        inputs = sorted((t2 / "inputs").glob("*.json"))
        turn_counts = {
            p.stem: len(json.loads(p.read_text(encoding="utf-8"))["turns"]) for p in inputs
        }
        manifest["datasets"]["tier2_logs_v1"] = {
            "logs": len(inputs),
            "turn_counts": turn_counts,
            "validation_errors": len(errs),
        }
    return manifest


def main() -> int:
    root = Path(__file__).resolve().parent.parent.parent
    manifest = build_manifest(root)
    out = root / "benchmarks/drafts/MANIFEST.json"
    out.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
