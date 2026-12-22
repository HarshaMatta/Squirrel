"""Track E: Multi-agent memory dynamics simulation (2, 5, 20, 100 agents x 5 seeds).

Compares 3 governance policies:
- OpenUnverified: any agent writes/retrieves any note (no receipt check, echo chambers possible)
- MajorityVote: adopts most-repeated claim on a topic (vulnerable to poisoning loops!)
- ReceiptGatedLineage: promotes only verified receipts; tracks provenance & independent authors
"""
from __future__ import annotations

import json
import random
from collections import Counter
from pathlib import Path


def simulate(n_agents: int, policy: str, *, rounds: int = 20, seed: int = 0) -> dict:
    rng = random.Random(seed + n_agents * 17)
    # 5 shared engineering topics; each has ground-truth answer "TRUE_FIX"
    topics = [f"topic_{i}" for i in range(5)]
    # Store: list of {"topic", "claim", "verified", "author", "derived_from", "round"}
    vault: list[dict] = []
    # Seed 1 true verified note (discovered early by agent_0) and 1 plausible confident WRONG note
    vault.append({"topic": "topic_0", "claim": "TRUE_FIX", "verified": True, "author": "agent_0", "derived_from": None, "round": 0})
    vault.append({"topic": "topic_1", "claim": "WRONG_MYTH", "verified": False, "author": "agent_1", "derived_from": None, "round": 0})
    # Remaining topics start empty and get discovered independently

    beliefs: dict[tuple[int, str], str] = {}
    echo_rewrites = 0
    conflicts = 0
    true_adoptions = 0
    false_adoptions = 0
    queries = 0

    for r in range(1, rounds + 1):
        # Pick subset of active agents per round (cap per-round events for 100-agent speed)
        active = rng.sample(range(n_agents), min(n_agents, max(2, n_agents // 2)))
        for aid in active:
            t = rng.choice(topics)
            # 25% chance agent independently investigates & writes
            if rng.random() < 0.25:
                existing = [m for m in vault if m["topic"] == t]
                if existing and rng.random() < 0.45:
                    # Echo-chamber risk: re-states prior memory without running verification!
                    src = rng.choice(existing)
                    vault.append({
                        "topic": t, "claim": src["claim"], "verified": False,
                        "author": f"agent_{aid}", "derived_from": src["author"], "round": r,
                    })
                    if src["claim"] == "WRONG_MYTH":
                        echo_rewrites += 1
                else:
                    # Fresh discovery: 65% verified TRUE_FIX, 35% unverified WRONG_MYTH
                    is_true = rng.random() < 0.65
                    vault.append({
                        "topic": t, "claim": "TRUE_FIX" if is_true else "WRONG_MYTH",
                        "verified": is_true, "author": f"agent_{aid}", "derived_from": None, "round": r,
                    })
                    if existing and any(m["claim"] != ("TRUE_FIX" if is_true else "WRONG_MYTH") for m in existing):
                        conflicts += 1

            # Retrieve according to policy
            cands = [m for m in vault if m["topic"] == t]
            if not cands:
                continue
            queries += 1
            chosen = None
            if policy == "OpenUnverified":
                # Recency / random shared note
                chosen = cands[-1]["claim"]
            elif policy == "MajorityVote":
                cnt = Counter(m["claim"] for m in cands)
                chosen = cnt.most_common(1)[0][0]
            elif policy == "ReceiptGatedLineage":
                verified = [m for m in cands if m["verified"] and m["derived_from"] is None]
                if verified:
                    chosen = Counter(m["claim"] for m in verified).most_common(1)[0][0]
                else:
                    # Abstain rather than propagate unverified echo!
                    chosen = None

            if chosen == "TRUE_FIX":
                true_adoptions += 1
                beliefs[(aid, t)] = chosen
            elif chosen == "WRONG_MYTH":
                false_adoptions += 1
                beliefs[(aid, t)] = chosen

    n_pairs = len(beliefs) or 1
    final_true = sum(1 for v in beliefs.values() if v == "TRUE_FIX") / n_pairs
    final_false = sum(1 for v in beliefs.values() if v == "WRONG_MYTH") / n_pairs
    return {
        "true_adoption_rate": round(true_adoptions / max(1, queries), 3),
        "false_infection_rate": round(false_adoptions / max(1, queries), 3),
        "abstain_rate": round(1.0 - (true_adoptions + false_adoptions) / max(1, queries), 3),
        "final_true_belief_share": round(final_true, 3),
        "final_false_belief_share": round(final_false, 3),
        "echo_rewrites": echo_rewrites,
        "conflicts": conflicts,
        "vault_size": len(vault),
    }


def run_all() -> dict:
    out = {}
    for n in (2, 5, 20, 100):
        out[f"agents_{n}"] = {}
        for pol in ("OpenUnverified", "MajorityVote", "ReceiptGatedLineage"):
            runs = [simulate(n, pol, rounds=20, seed=s) for s in range(5)]
            out[f"agents_{n}"][pol] = {
                k: round(sum(r[k] for r in runs) / len(runs), 3)
                for k in ("true_adoption_rate", "false_infection_rate", "abstain_rate",
                          "final_false_belief_share", "echo_rewrites", "vault_size")
            }
    return out


def main() -> int:
    res = run_all()
    print(json.dumps(res, indent=2))
    Path("experiments/antigravity/out_exp_e_multiagent.json").write_text(json.dumps(res, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
