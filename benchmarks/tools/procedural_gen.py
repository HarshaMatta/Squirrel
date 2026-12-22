"""Procedural scenario generator (strictly separated from authored fixtures!).

Generates opaque, content-independent event IDs (no label-correlated IDs like
's_e' vs 'i_e'!) so generated scale sets cannot leak class labels.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
from pathlib import Path

TEMPLATES = [
    ("storage", "sqlite", "WAL mode with busy_timeout={ms} ms resolves lock contention on local disk only (not NFS)."),
    ("export", "csv", "Importer v{ver} preserves accented UTF-8 names when opened with encoding='utf-8-sig'."),
    ("auth", "oauth", "Single-flight mutex keyed by tenant_id stops duplicate refresh calls if Redis TTL >= {sec}s."),
    ("ops", "tls", "Container VM clock drift > {min} min causes certificate-not-yet-valid TLS handshake failures."),
    ("packaging", "wheel", "Pin codec<{ver}.0 on Python 3.11 legacy images; use >={ver}.1 on Python 3.12+."),
    ("web", "cors", "Emit Vary: Origin on dynamic-origin responses so proxy caches never poison subdomains."),
]


def _opaque_id(seed: int, idx: int, kind_unused: int) -> str:
    # Deliberately hashes ONLY (seed, idx, slot) — NEVER case kind!
    return "n_" + hashlib.sha256(f"{seed}:{idx}:{kind_unused}".encode("utf-8")).hexdigest()[:10]


def generate_pack(n_pairs: int, *, seed: int = 20261222, distractors_per_case: int = 4) -> list[dict]:
    rng = random.Random(seed)
    cases = []
    for p in range(n_pairs):
        sphere, kw, tmpl = rng.choice(TEMPLATES)
        ms = rng.choice([2000, 5000, 8000])
        ver = rng.choice([1, 2, 3])
        sec = rng.choice([5, 10, 15])
        mins = rng.choice([2, 5, 10])
        target_text = tmpl.format(ms=ms, ver=ver, sec=sec, min=mins)
        req_share_sphere = f"consumer_{p % 5}" if rng.random() < 0.65 else sphere
        req_iso_sphere = sphere if rng.random() < 0.65 else f"other_{p % 5}"

        for k_idx, kind in enumerate(("share", "isolate")):
            base_idx = p * 2 + k_idx
            evs = []
            # Create distractors with unrelated spheres/topics
            for d in range(distractors_per_case):
                evs.append({
                    "id": _opaque_id(seed, base_idx, d + 1),
                    "author": f"proc_a{(p + d) % 4}",
                    "spheres": [f"misc_{(p + d) % 6}"],
                    "text": f"Routine maintenance note {p}-{d}: archive check completed without errors.",
                })
            gold_id = _opaque_id(seed, base_idx, 0)
            evs.append({
                "id": gold_id,
                "author": f"proc_a{p % 4}",
                "spheres": [sphere],
                "text": target_text,
            })
            rng.shuffle(evs)
            task = (
                f"Which verified {sphere} setting solves the {kw} issue (case {p})?"
                if kind == "share"
                else f"Which UI color palette applies to the unrelated {kw} settings dialog (case {p})?"
            )
            cases.append({
                "id": f"proc_{seed}_{base_idx:04d}",
                "events": evs,
                "requester": "proc_req",
                "spheres": [req_share_sphere if kind == "share" else req_iso_sphere],
                "task": task,
                "kind": kind,
                "acceptable": [gold_id] if kind == "share" else [],
            })
    rng.shuffle(cases)
    return cases


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pairs", type=int, default=25)
    parser.add_argument("--seed", type=int, default=20261222)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    pack = generate_pack(args.pairs, seed=args.seed)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(pack, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {len(pack)} PROCEDURAL_SYNTHETIC cases to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
