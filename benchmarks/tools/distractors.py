"""Deterministic seeded distractor generator for token-budget sweeps."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import random
from pathlib import Path

POOL = [
    ("ops", "Updated weekly backup rotation checklist to verify archive checksums every Sunday."),
    ("frontend", "Adjusted secondary button padding from 8px to 10px for mobile viewport alignment."),
    ("docs", "Fixed broken relative link in contributor onboarding FAQ section three."),
    ("analytics", "Renamed monthly retention cohort chart legend label for clarity."),
    ("storage", "Vacuum job completed in 14 minutes with zero table bloat alerts triggered."),
    ("auth", "Reviewed staging SSO metadata XML expiration reminder scheduled for next quarter."),
    ("payments", "Formatted receipt PDF footer currency symbol alignment for multi-page invoices."),
    ("packaging", "Refreshed offline mirror index timestamp after routine maintenance window."),
    ("runner", "Tuned terminal spinner interval to avoid noisy CI log output in batch mode."),
    ("security", "Rotated sandbox API key documentation example to use obvious placeholder prefix."),
    ("migration", "Archived dry-run row count summary CSV for historical audit reference."),
    ("testing", "Enabled randomized test seed printing in verbose local unittest invocation."),
]


def approx_ws_tokens(text: str) -> int:
    """Rough whitespace/punctuation proxy ONLY — NOT a pinned production tokenizer."""
    return len(text.split())


def inject_distractors(
    cases: list[dict], *, extra_tokens: int, seed: int = 20261222
) -> list[dict]:
    """Return deep copy with synthetic distractors appended up to ~extra_tokens per case."""
    rng = random.Random(seed)
    out = copy.deepcopy(cases)
    if extra_tokens <= 0:
        return out

    for case in out:
        added_tokens = 0
        seq = 1
        while added_tokens < extra_tokens:
            base_sphere, base_text = rng.choice(POOL)
            # Mix 50% same-sphere and 50% cross-sphere noise to stress filtering
            sphere = rng.choice(case["spheres"]) if rng.random() < 0.5 else base_sphere
            # Add a subtle topic word echo from task with 30% chance (lexical-trap distractor)
            task_words = [w.strip("?.,:;()") for w in case["task"].split() if len(w) > 5]
            echo = f" Related archive note on {rng.choice(task_words)} review." if task_words and rng.random() < 0.3 else ""
            text = f"{base_text}{echo} [ref-{seq:03d}]"
            opaque_dist_id = "dist_" + hashlib.sha256(f"{seed}:{seq}:{text}".encode("utf-8")).hexdigest()[:10]
            case["events"].append({
                "id": opaque_dist_id,
                "author": f"dist_agent_{seq % 3}",
                "spheres": [sphere],
                "text": text,
            })
            added_tokens += approx_ws_tokens(text)
            seq += 1
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--extra-tokens", type=int, default=400, choices=[0, 200, 400, 800, 1600])
    parser.add_argument("--seed", type=int, default=20261222)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    cases = json.loads(args.input.read_text(encoding="utf-8"))
    swept = inject_distractors(cases, extra_tokens=args.extra_tokens, seed=args.seed)
    text = json.dumps(swept, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
