"""Track E2: Adversarial falsification of `ReceiptGatedLineage`.

Breaks the honest-receipt assumption from Track E by injecting:
- Bad/weak green receipts (tests that pass on WRONG fixes: 10%, 25%, 40%)
- Stale receipts invalidated by code drift (20% per 5 rounds)
Compares: ReceiptOnly vs ReceiptPlusReplication(k=2) vs ReceiptPlusFreshness.
"""
from __future__ import annotations

import json
import random
from collections import Counter
from pathlib import Path


def simulate_adv(
    policy: str,
    *,
    bad_receipt_rate: float,
    stale_rate_per_5r: float = 0.20,
    n_agents: int = 20,
    rounds: int = 25,
    seed: int = 0,
) -> dict:
    rng = random.Random(seed + int(bad_receipt_rate * 1000))
    topics = [f"t{i}" for i in range(5)]
    vault: list[dict] = []
    true_q = false_q = abs_q = 0

    for r in range(1, rounds + 1):
        # Code drift invalidates random verified notes every 5 rounds
        if r % 5 == 0 and stale_rate_per_5r > 0:
            for m in vault:
                if m["verified"] and rng.random() < stale_rate_per_5r:
                    m["fresh"] = False

        active = rng.sample(range(n_agents), 10)
        for aid in active:
            t = rng.choice(topics)
            if rng.random() < 0.30:
                # 70% true fix, 30% wrong fix
                is_true = rng.random() < 0.70
                # Bad/weak receipt can make a WRONG fix look green!
                has_green_receipt = is_true or (rng.random() < bad_receipt_rate)
                vault.append({
                    "topic": t,
                    "claim": "TRUE" if is_true else "WRONG",
                    "verified": has_green_receipt,
                    "fresh": True,
                    "author": f"a_{aid}",
                    "round": r,
                })

            cands = [m for m in vault if m["topic"] == t]
            if not cands:
                continue

            chosen = None
            if policy == "ReceiptOnly":
                pool = [m for m in cands if m["verified"]]
                if pool:
                    chosen = Counter(m["claim"] for m in pool).most_common(1)[0][0]
            elif policy == "ReceiptPlusFreshness":
                pool = [m for m in cands if m["verified"] and m["fresh"]]
                if pool:
                    chosen = Counter(m["claim"] for m in pool).most_common(1)[0][0]
            elif policy == "ReceiptPlusReplicationK2":
                # Require >= 2 distinct independent authors with fresh green receipts
                by_claim: dict[str, set[str]] = {}
                for m in cands:
                    if m["verified"] and m["fresh"]:
                        by_claim.setdefault(m["claim"], set()).add(m["author"])
                replicated = [(len(auths), cl) for cl, auths in by_claim.items() if len(auths) >= 2]
                if replicated:
                    replicated.sort(reverse=True)
                    chosen = replicated[0][1]

            if chosen == "TRUE":
                true_q += 1
            elif chosen == "WRONG":
                false_q += 1
            else:
                abs_q += 1

    tot = max(1, true_q + false_q + abs_q)
    return {
        "true_rate": round(true_q / tot, 3),
        "false_rate": round(false_q / tot, 3),
        "abstain_rate": round(abs_q / tot, 3),
    }


def run_all() -> dict:
    out = {}
    for br in (0.0, 0.10, 0.25, 0.40):
        key = f"bad_receipt_{int(br*100)}pct"
        out[key] = {}
        for pol in ("ReceiptOnly", "ReceiptPlusFreshness", "ReceiptPlusReplicationK2"):
            runs = [simulate_adv(pol, bad_receipt_rate=br, seed=s) for s in range(10)]
            out[key][pol] = {
                k: round(sum(r[k] for r in runs) / len(runs), 3)
                for k in ("true_rate", "false_rate", "abstain_rate")
            }
    return out


def main() -> int:
    res = run_all()
    print(json.dumps(res, indent=2))
    Path("experiments/antigravity/out_exp_e2_multiagent_adv.json").write_text(json.dumps(res, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
