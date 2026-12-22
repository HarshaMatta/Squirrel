"""W5 fix: Common-cause verifier failure suite.

Shows that K=2 replication across DISTINCT authors still propagates false beliefs
when both authors rely on the same defective test suite (common-cause failure!).
Compares author-disjoint K=2 vs test-suite-disjoint (verifier-disjoint) K=2.
"""
from __future__ import annotations

import json
import random
from pathlib import Path


def simulate_common_cause(policy: str, *, harness_defect_rate: float = 0.30, n_agents: int = 20, rounds: int = 20, seed: int = 0) -> dict:
    rng = random.Random(seed + int(harness_defect_rate * 1000))
    # Two test harnesses; harness_0 has a systemic blind spot (marks WRONG fixes green!)
    harnesses = ["harness_defective", "harness_sound"]
    topics = [f"t{i}" for i in range(5)]
    vault = []
    true_n = false_n = abs_n = 0

    for _r in range(rounds):
        for aid in rng.sample(range(n_agents), 10):
            t = rng.choice(topics)
            if rng.random() < 0.35:
                is_true = rng.random() < 0.65
                h = rng.choice(harnesses)
                # Common-cause defect: defective harness passes WRONG fixes with high prob
                green = is_true or (h == "harness_defective" and rng.random() < harness_defect_rate)
                if green:
                    vault.append({"topic": t, "claim": "TRUE" if is_true else "WRONG", "author": f"a{aid}", "harness": h})
            cands = [m for m in vault if m["topic"] == t]
            chosen = None
            if policy == "AuthorDisjointK2":
                by_c: dict[str, set[str]] = {}
                for m in cands:
                    by_c.setdefault(m["claim"], set()).add(m["author"])
                ok = sorted([(len(v), k) for k, v in by_c.items() if len(v) >= 2], reverse=True)
                chosen = ok[0][1] if ok else None
            elif policy == "HarnessDisjointK2":
                by_h: dict[str, set[str]] = {}
                for m in cands:
                    by_h.setdefault(m["claim"], set()).add(m["harness"])
                ok = sorted([(len(v), k) for k, v in by_h.items() if len(v) >= 2], reverse=True)
                chosen = ok[0][1] if ok else None

            if chosen == "TRUE":
                true_n += 1
            elif chosen == "WRONG":
                false_n += 1
            else:
                abs_n += 1

    tot = max(1, true_n + false_n + abs_n)
    return {"true_rate": round(true_n / tot, 3), "false_rate": round(false_n / tot, 3), "abstain_rate": round(abs_n / tot, 3)}


def run_all() -> dict:
    out = {}
    for hdr in (0.10, 0.30, 0.60, 1.00):
        key = f"defect_{int(hdr*100)}pct"
        out[key] = {}
        for pol in ("AuthorDisjointK2", "HarnessDisjointK2"):
            runs = [simulate_common_cause(pol, harness_defect_rate=hdr, seed=s) for s in range(10)]
            out[key][pol] = {k: round(sum(r[k] for r in runs) / len(runs), 3) for k in ("true_rate", "false_rate", "abstain_rate")}
    return out


def main() -> int:
    res = run_all()
    print(json.dumps(res, indent=2))
    Path("experiments/antigravity/out_exp_e5_common_cause.json").write_text(json.dumps(res, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
