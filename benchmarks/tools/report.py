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


def build_closed_manifest(root: Path) -> dict:
    """B3 fix: closed corpus manifest hashing EVERY draft input, rationale, annotation, and pack."""
    drafts = root / "benchmarks/drafts"
    manifest: dict = {
        "schema_version": "2.0.0",
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "status": "DRAFT_UNAPPROVED",
        "tier1_packs": {},
        "tier2_dirs": {},
        "structured_packs": {},
        "rationales": {},
    }
    for p in sorted(drafts.glob("*.json")):
        if p.name.startswith("MANIFEST"):
            continue
        data = json.loads(p.read_text(encoding="utf-8"))
        sha = canonical_sha256(data)
        raw_sha = _sha256_file(p)
        if p.name.endswith("_rationale.json"):
            manifest["rationales"][p.name] = {"sha256": sha, "raw_sha256": raw_sha}
        elif p.name.startswith(("tier1_", "procedural_")):
            errs = validate_tier1(data, require_global_unique_event_ids=True)
            manifest["tier1_packs"][p.name] = {
                "sha256": sha,
                "raw_sha256": raw_sha,
                "cases": len(data),
                "validation_errors": len(errs),
                "provenance": "PROCEDURAL_SYNTHETIC" if p.name.startswith("procedural_") else "AUTHORED_DRAFT",
            }
        else:
            manifest["structured_packs"][p.name] = {"sha256": sha, "raw_sha256": raw_sha}

    for dirname, note in (
        ("tier2_logs_v1", "dev_draft"),
        ("tier2_logs_heldout_v1", "in_tree_unexposed_dev_split_NOT_external_heldout"),
    ):
        t2 = drafts / dirname
        if not t2.is_dir():
            continue
        errs = validate_tier2_dir(t2)
        inputs = {p.name: _sha256_file(p) for p in sorted((t2 / "inputs").glob("*.json"))}
        anns = {p.name: _sha256_file(p) for p in sorted((t2 / "annotations").glob("*.json"))}
        manifest["tier2_dirs"][dirname] = {
            "split_label": note,
            "logs": len(inputs),
            "validation_errors": len(errs),
            "input_raw_sha256": inputs,
            "annotation_raw_sha256": anns,
        }
    return manifest


def _sha256_file(path: Path) -> str:
    import hashlib
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    root = Path(__file__).resolve().parent.parent.parent
    manifest = build_manifest(root)
    out = root / "benchmarks/drafts/MANIFEST.json"
    out.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    closed = build_closed_manifest(root)
    out_v2 = root / "benchmarks/drafts/MANIFEST_v2.json"
    out_v2.write_text(json.dumps(closed, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {out} and {out_v2}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
