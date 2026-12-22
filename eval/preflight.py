"""Read-only structural checks on unapproved Tier 1 drafts. Never score an arm."""
import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

from .runner import decode, validate
from .sweep import digest


def audit(cases):
    validate(cases)
    tag_counts = Counter()
    suffixes = Counter()
    shared_spheres = Counter()
    same_history = Counter()
    for case in cases:
        kind = case["kind"]
        tag = "s" if kind == "share" else "i"
        if all(re.search(rf"{tag}_e[0-9]+$", e["id"]) for e in case["events"]):
            tag_counts[kind] += 1
        for key in case["acceptable"]:
            suffixes[key.rsplit("_", 1)[-1]] += 1
        same = any(set(e["spheres"]) & set(case["spheres"]) for e in case["events"])
        shared_spheres[f"{kind}_{'overlap' if same else 'disjoint'}"] += 1
        history = sorted(digest({k: v for k, v in e.items() if k != "id"}) for e in case["events"])
        same_history[tuple(history), kind] += 1
    pairs = sum(min(n, same_history[history, "isolate"])
                for (history, kind), n in same_history.items() if kind == "share")
    return dict(cases=len(cases), label_correlated_ids=dict(tag_counts),
                acceptable_suffixes=dict(suffixes), any_sphere_overlap=dict(shared_spheres),
                matched_event_sets=pairs)


def semantic_digest(cases):
    """Check ID-only revisions without discarding event order or gold membership."""
    normalized = []
    for case in cases:
        events = [dict(e, id=i) for i, e in enumerate(case["events"])]
        positions = {e["id"]: i for i, e in enumerate(case["events"])}
        normalized.append(dict(case, events=events,
                               acceptable=[positions[k] for k in case["acceptable"]]))
    return digest(normalized)


def preflight(root):
    manifest = decode((root / "MANIFEST.json").read_bytes())
    if manifest["status"] != "DRAFT_UNAPPROVED":
        raise ValueError("expected unapproved drafts")
    checked = {}
    for path in sorted(root.glob("tier1_*_v*.json")):
        if path.name.endswith("_rationale.json"):
            continue
        raw = path.read_bytes()
        cases = decode(raw)
        expected = manifest["datasets"].get(path.name)
        if expected and (expected["sha256"] != digest(cases) or expected["cases"] != len(cases)):
            raise ValueError(f"draft drift: {path.name}")
        result = dict(**audit(cases), canonical_sha256=digest(cases),
                      manifested=expected is not None, raw_sha256=hashlib.sha256(raw).hexdigest())
        if path.name.endswith("_v2_opaque.json"):
            prior = path.with_name(path.name.replace("_v2_opaque.json", "_v1.json"))
            if semantic_digest(cases) != semantic_digest(decode(prior.read_bytes())):
                raise ValueError(f"opaque draft changed content or labels: {path.name}")
            result["id_only_revision"] = True
        checked[path.name] = result
    listed = {k for k in manifest["datasets"] if k.startswith("tier1_")}
    if not listed or not listed <= checked.keys():
        raise ValueError("incomplete draft coverage")
    return dict(approved=False, datasets=checked)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    print(json.dumps(preflight(parser.parse_args().root), indent=2))
