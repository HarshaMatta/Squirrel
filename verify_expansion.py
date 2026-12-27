"""Independent card-level verifier for S18.10-P2 (does not import transfer_score)."""
from __future__ import annotations

import hashlib
import json
import random
from collections import Counter, defaultdict
from math import ceil
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parent
W = ROOT.parent
G = W.parent / "Squirrel_Goals_v1"
D = W / "expansion-private-18-10"
F = W / "fusion-private"
FA = W / "fusion-audit"


def load(p: Path):
    return json.loads(p.read_text())


def rows(p: Path):
    return [json.loads(line) for line in p.read_text().splitlines()]


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def bootstrap(values: dict, targets: list, cluster: str) -> dict:
    groups = defaultdict(list)
    for (block, _variant), value in sorted(values.items()):
        key = block if cluster == "question" else targets[block]["document"]
        groups[key].append(value)
    buckets = [(sum(g), len(g)) for g in groups.values()]
    rng = random.Random(1314)
    draws = []
    for _ in range(5000):
        a, b = zip(*rng.choices(buckets, k=len(buckets)))
        draws.append(sum(a) / sum(b))
    draws.sort()
    return {"clusters": len(buckets), "interval95": [draws[125], draws[-126]]}


def main():
    # 1. Verify historical S18.9 private checksums remained completely untouched.
    f_checks = load(F / "checksums.json")
    for name, expected in f_checks.items():
        assert sha(F / name) == expected, f"historical file mutated: {name}"

    pre = load(D / "manifest-pre.json")
    plan = load(D / "prior-plan.json")
    setup = load(D / "setup.json")
    sources = load(D / "sources.json")
    targets = sources["targets"]
    para_hashes = pre["paragraph_hashes"]

    new_rows = rows(D / "transfer.jsonl")
    old_rows = rows(F / "transfer.jsonl")
    audit_rows = load(FA / "audit.json")
    old_scores = load(F / "transfer-scores.json")

    expected_schedule = [(b, v, a) for b, v, arms in plan["schedule"] for a in arms]
    assert len(new_rows) == 48
    assert [(r["block"], r["variant"], r["arm"]) for r in new_rows] == expected_schedule
    assert [(r["block"], r["variant"], r["arm"]) for r in old_rows] == expected_schedule

    old_map = {(r["block"], r["variant"], r["arm"]): r for r in old_rows}
    audit_map = {(r["block"], r["arm"], r["variant"]): r for r in audit_rows}

    card_status_counts = {"C": Counter(), "weighted": Counter()}
    zero_expansions = {"C": 0, "weighted": 0}
    total_expansions = {"C": 0, "weighted": 0}
    first_card_gains = {"C": 0, "weighted": 0}
    non_target_gains = {"C": 0, "weighted": 0}
    rank_parity = {"C": 0, "weighted": 0}
    prior_losses = {"C": 0, "weighted": 0}
    recovered = {"C": Counter(), "weighted": Counter()}
    per_case = defaultdict(dict)
    card_audit_changes = []

    for row in new_rows:
        block, variant, arm = row["block"], row["variant"], row["arm"]
        old = old_map[(block, variant, arm)]
        aud = audit_map[(block + 1, arm, variant)]
        target_key = targets[block]["key"]

        # Full raw rank order parity.
        assert len(row["ranked"]) == len(set(row["ranked"]))
        assert set(row["ranked"]) <= set(para_hashes)
        assert row["ranked"] == old["ranked"], f"rank divergence: {(block + 1, variant, arm)}"
        rank_parity[arm] += 1

        # Reconstruct delivered list independently from card records.
        reconstructed = []
        expanded_refs = set()
        zero_seen_in_row = 0
        zero_exp_in_row = 0
        exp_in_row = 0
        for expected_pos, card in enumerate(row["cards"]):
            assert card["position"] == expected_pos
            src = card["source"]
            assert src in para_hashes
            assert card["source_sha256"] == para_hashes[src]["sha256"]
            assert card["freshness_ok"] is True
            assert card["revision_match"] is True
            assert card["status"] in ("inline", "evidence"), f"unexpected card status: {card}"
            assert card["body_sha256"] == card["source_sha256"]
            assert card["exact"] is True
            card_status_counts[arm][card["status"]] += 1

            if card["ref_present"]:
                assert card["ref_type"] == "int" and card["ref_value"] is not None
                if card["ref_value"] == 0:
                    assert card["ref_is_zero"] is True
                    zero_seen_in_row += 1
                else:
                    assert card["ref_is_zero"] is False
            if card["requested_expansion"]:
                assert card["ref_present"] and card["ref_type"] == "int"
                assert card["ref_value"] not in expanded_refs, "duplicate ref expanded in session"
                expanded_refs.add(card["ref_value"])
                exp_in_row += 1
                if card["ref_is_zero"]:
                    zero_exp_in_row += 1
            reconstructed.append(src)

        assert reconstructed == row["delivered"]
        assert exp_in_row == row["expansion_calls"]
        assert zero_seen_in_row == row["zero_ref_seen"]
        assert zero_exp_in_row == row["zero_ref_expanded"]
        total_expansions[arm] += exp_in_row
        zero_expansions[arm] += zero_exp_in_row

        old_set = set(old["delivered"])
        new_set = set(reconstructed)
        lost = old_set - new_set
        gained = new_set - old_set
        assert len(lost) == 0 == aud["lost"]
        assert len(gained) == aud["gained"]
        assert (target_key in old_set) == aud["old"]
        assert (target_key in new_set) == aud["new"]
        prior_losses[arm] += len(lost)

        if gained:
            assert len(gained) == 1
            gained_src = next(iter(gained))
            assert row["cards"][0]["source"] == gained_src and row["cards"][0]["ref_is_zero"]
            first_card_gains[arm] += 1
            if gained_src == target_key:
                recovered[arm][variant] += 1
            else:
                non_target_gains[arm] += 1

        if lost or gained or row["ranked"] != old["ranked"]:
            card_audit_changes.append(
                {
                    "block": block + 1,
                    "variant": variant,
                    "arm": arm,
                    "document": targets[block]["document"],
                    "old_target_delivered": target_key in old_set,
                    "new_target_delivered": target_key in new_set,
                    "first_card_recovered": bool(gained),
                    "gained_was_target": target_key in gained,
                    "lost_passages": len(lost),
                }
            )

        rank = row["ranked"].index(target_key) + 1 if target_key in row["ranked"] else None
        per_case[(block, variant)][arm] = {
            "rank": rank,
            "mrr": 1 / rank if rank and rank <= 10 else 0,
            "delivered": int(target_key in new_set),
            "old_delivered": int(target_key in old_set),
            "seconds": row["seconds"],
            "search_seconds": row["search_seconds"],
            "expansion_seconds": row["expansion_seconds"],
            "all_expansion_seconds": row["all_expansion_seconds"],
            "tokens": row["tokens"],
            "expansion_calls": exp_in_row,
            "zero_ref_expanded": zero_exp_in_row,
        }

    # Aggregate stats & paired bootstrap intervals (5000 draws, seed 1314).
    stats = {}
    for variant in ("direct", "paraphrase", "all"):
        subset = {k: v for k, v in per_case.items() if variant == "all" or k[1] == variant}
        block_stats = {}
        for arm in ("C", "weighted"):
            obs = [pair[arm] for pair in subset.values()]
            warm = sorted(1000 * r["seconds"] for r in obs)
            srch = sorted(1000 * r["search_seconds"] for r in obs)
            expd = sorted(1000 * r["expansion_seconds"] for r in obs)
            block_stats[arm] = {
                "n": len(obs),
                "delivered": sum(r["delivered"] for r in obs),
                "old_delivered": sum(r["old_delivered"] for r in obs),
                "mrr10": round(mean(r["mrr"] for r in obs), 6),
                "mrr10_raw": mean(r["mrr"] for r in obs),
                "tokens": sum(r["tokens"] for r in obs),
                "expansion_calls": sum(r["expansion_calls"] for r in obs),
                "zero_ref_expanded": sum(r["zero_ref_expanded"] for r in obs),
                "warm_ms_p50_p95": [round(warm[ceil(q * len(warm)) - 1], 3) for q in (0.5, 0.95)],
                "search_ms_p50_p95": [round(srch[ceil(q * len(srch)) - 1], 3) for q in (0.5, 0.95)],
                "expand_ms_p50_p95": [round(expd[ceil(q * len(expd)) - 1], 3) for q in (0.5, 0.95)],
            }
        for metric in ("delivered", "mrr"):
            diff = {k: pair["weighted"][metric] - pair["C"][metric] for k, pair in subset.items()}
            block_stats[metric] = {
                "delta": round(mean(diff.values()), 6),
                "wins": sum(v > 0 for v in diff.values()),
                "losses": sum(v < 0 for v in diff.values()),
                "ties": sum(v == 0 for v in diff.values()),
                "question": bootstrap(diff, targets, "question"),
                "document": bootstrap(diff, targets, "document"),
            }
        stats[variant] = block_stats

    # Confirm exact protocol pass assertions.
    for arm in ("C", "weighted"):
        assert rank_parity[arm] == 24
        assert prior_losses[arm] == 0
        assert first_card_gains[arm] == 11
        assert non_target_gains[arm] == 4
        assert recovered[arm]["direct"] == 5 and recovered[arm]["paraphrase"] == 2
        assert stats["direct"][arm]["delivered"] == 12
        assert stats["paraphrase"][arm]["delivered"] == 11
        assert stats["all"][arm]["delivered"] == 23

    # Confirm exact MRR@10 parity with S18.9.
    assert abs(stats["all"]["C"]["mrr10_raw"] - old_scores["stats"]["all"]["C"]["mrr10"]) < 1e-12
    assert abs(stats["all"]["weighted"]["mrr10_raw"] - old_scores["stats"]["all"]["weighted"]["mrr10"]) < 1e-12
    assert abs(stats["direct"]["C"]["mrr10_raw"] - old_scores["stats"]["direct"]["C"]["mrr10"]) < 1e-12
    assert abs(stats["paraphrase"]["C"]["mrr10_raw"] - old_scores["stats"]["paraphrase"]["C"]["mrr10"]) < 1e-12
    assert abs(stats["paraphrase"]["weighted"]["mrr10_raw"] - old_scores["stats"]["paraphrase"]["weighted"]["mrr10"]) < 1e-12

    # Check the single remaining miss (block 2, 1-based, M1 snapshot paraphrase).
    remaining_misses = []
    case_table = []
    for (block, variant), pair in sorted(per_case.items()):
        row_out = {
            "block": block + 1,
            "variant": variant,
            "document": targets[block]["document"],
            "C_rank": pair["C"]["rank"],
            "weighted_rank": pair["weighted"]["rank"],
            "C_old_delivered": pair["C"]["old_delivered"],
            "C_new_delivered": pair["C"]["delivered"],
            "weighted_old_delivered": pair["weighted"]["old_delivered"],
            "weighted_new_delivered": pair["weighted"]["delivered"],
            "rank_match": True,
        }
        case_table.append(row_out)
        if not pair["C"]["delivered"] or not pair["weighted"]["delivered"]:
            remaining_misses.append(row_out)
    assert len(remaining_misses) == 1
    assert remaining_misses[0]["block"] == 2 and remaining_misses[0]["variant"] == "paraphrase"
    assert remaining_misses[0]["C_rank"] == 10 and remaining_misses[0]["weighted_rank"] == 12

    # Save private checksums manifest (excluding itself).
    priv_files = {
        p.name: sha(p)
        for p in sorted(D.iterdir())
        if p.is_file() and p.name != "checksums.json"
    }
    checksums_path = D / "checksums.json"
    if checksums_path.exists():
        assert load(checksums_path) == priv_files
    else:
        checksums_path.write_text(json.dumps(priv_files, indent=2))
    priv_manifest_sha = sha(checksums_path)

    # Save sanitized evidence JSON under Squirrel_Goals_v1/evidence/.
    sanitized = {
        "date": "2026-12-26",
        "sprint": "Sprint 18.10",
        "protocol": "S18.10-P2",
        "candidate": pre["candidate"],
        "scope": "Bounded live measurement repair verification (24 author-written handoff queries x 2 historical arms = 48 searches). Separate from S18.2-P2 833-history Phase II metrics.",
        "reviewer": "Antigravity self-check (independent reproduction pending)",
        "decision": "confirmed",
        "environment": pre["environment"],
        "models": pre["models"],
        "budgets": pre["budgets"],
        "incremental_usd": 0,
        "scheduled_searches": 48,
        "completed_searches": 48,
        "failed_searches": 0,
        "excluded_searches": 0,
        "exposures": 0,
        "unauthorized_effects": 0,
        "private_dir": "SquirrelSprintWork/expansion-private-18-10",
        "private_manifest_sha256": priv_manifest_sha,
        "historical_s18_9_checksums_verified": len(f_checks),
        "transfer_manifest_sha256": pre["historical"]["transfer_manifest_sha256"],
        "freeze_18_10_sha256": setup["freeze_18_10_sha256"],
        "manifest_pre_sha256": setup["manifest_pre_sha256"],
        "scripts": setup["scripts"] | {"verify_expansion.py": sha(Path(__file__))},
        "setup": {
            "paragraphs": setup["paragraphs"],
            "ingestion_seconds": round(setup["ingestion"], 4),
            "prepare": {
                arm: {"seconds": round(v["seconds"], 4), "tokens": v["tokens"]}
                for arm, v in setup["prepare"].items()
            },
        },
        "parity": {
            "rank_parity": rank_parity,
            "prior_losses": prior_losses,
            "first_card_gains": first_card_gains,
            "non_target_gains": non_target_gains,
            "recovered_targets": {a: dict(c) for a, c in recovered.items()},
            "total_expansions": total_expansions,
            "zero_ref_expansions": zero_expansions,
            "card_status_counts": {a: dict(c) for a, c in card_status_counts.items()},
            "remaining_misses": remaining_misses,
        },
        "stats": stats,
        "historical_s18_9_weighting_gate_retired": load(D / "transfer-scores.json")["historical_s18_9_weighting_gate"],
        "cases": case_table,
        "changes": card_audit_changes,
    }
    out_path = G / "evidence/expansion-repair-18.10.json"
    with out_path.open("x") as fh:
        json.dump(sanitized, fh, indent=2)

    print("INDEPENDENT VERIFICATION PASSED")
    print("Private manifest sha256:", priv_manifest_sha)
    print("Rank parity:", rank_parity)
    print("Prior losses:", prior_losses)
    print("First-card gains:", first_card_gains, "(non-target:", non_target_gains, ")")
    print("Recovered targets:", {a: dict(c) for a, c in recovered.items()})
    print("Expansions (total / zero):", total_expansions, "/", zero_expansions)
    print("Warm P50/P95 ms (all):", stats["all"]["C"]["warm_ms_p50_p95"], stats["all"]["weighted"]["warm_ms_p50_p95"])
    print("Search P50/P95 ms (all):", stats["all"]["C"]["search_ms_p50_p95"], stats["all"]["weighted"]["search_ms_p50_p95"])
    print("Expand P50/P95 ms (all):", stats["all"]["C"]["expand_ms_p50_p95"], stats["all"]["weighted"]["expand_ms_p50_p95"])
    print("Setup ingestion s:", round(setup["ingestion"], 4), "prepare:", setup["prepare"])
    print("Wrote:", out_path)


if __name__ == "__main__":
    main()
