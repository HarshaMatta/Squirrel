"""Score S18.10-P2 live confirmation against frozen S18.9 ranks and corrected replay."""
import random
from collections import defaultdict
from math import ceil
from statistics import mean

from transfer import D, F, G, load, rows, store

plan = load(D / "prior-plan.json")
sources = load(D / "sources.json")
targets = sources["targets"]
ledger = rows(D / "transfer.jsonl")
prior_ledger = rows(F / "transfer.jsonl")
prior_scores = load(F / "transfer-scores.json")

expected_schedule = [(k, v, a) for k, v, arms in plan["schedule"] for a in arms]
assert [(r["block"], r["variant"], r["arm"]) for r in ledger] == expected_schedule
assert [(r["block"], r["variant"], r["arm"]) for r in prior_ledger] == expected_schedule

prior_by_key = {(r["block"], r["variant"], r["arm"]): r for r in prior_ledger}

pairs = defaultdict(dict)
for row in ledger:
    assert len(row["ranked"]) == len(set(row["ranked"]))
    assert set(row["ranked"]) <= set(sources["locators"])
    key = targets[row["block"]]["key"]
    rank = row["ranked"].index(key) + 1 if key in row["ranked"] else None
    pairs[row["block"], row["variant"]][row["arm"]] = {
        "rank": rank,
        "mrr": 1 / rank if rank and rank <= 10 else 0,
        "delivered": int(key in row["delivered"]),
        "seconds": row["seconds"],
        "search_seconds": row["search_seconds"],
        "expansion_seconds": row["expansion_seconds"],
        "expansion_calls": row["expansion_calls"],
        "zero_ref_expanded": row["zero_ref_expanded"],
        "tokens": row["tokens"],
        "prefix": row["ranked"][:5],
        "ranked": row["ranked"],
        "delivered_list": row["delivered"],
    }


def bootstrap(values, cluster):
    groups = defaultdict(list)
    for (block, variant), value in sorted(values.items()):
        groups[block if cluster == "question" else targets[block]["document"]].append(value)
    buckets = [(sum(group), len(group)) for group in groups.values()]
    rng = random.Random(1314)
    estimates = []
    for _ in range(5000):
        a, b = zip(*rng.choices(buckets, k=len(buckets)))
        estimates.append(sum(a) / sum(b))
    estimates.sort()
    return dict(clusters=len(buckets), interval95=[estimates[125], estimates[-126]])


stats = {}
paired = []
for variant in ("direct", "paraphrase", "all"):
    scope = {k: v for k, v in pairs.items() if k[1] == variant or variant == "all"}
    out = {}
    for arm in ("C", "weighted"):
        observations = [pair[arm] for pair in scope.values()]
        times = sorted(1000 * r["seconds"] for r in observations)
        search_times = sorted(1000 * r["search_seconds"] for r in observations)
        expand_times = sorted(1000 * r["expansion_seconds"] for r in observations)
        out[arm] = dict(
            n=len(observations),
            delivered=sum(r["delivered"] for r in observations),
            mrr10=mean(r["mrr"] for r in observations),
            tokens=sum(r["tokens"] for r in observations),
            expansion_calls=sum(r["expansion_calls"] for r in observations),
            zero_ref_expanded=sum(r["zero_ref_expanded"] for r in observations),
            warm_ms=[times[ceil(q * len(times)) - 1] for q in (0.5, 0.95)],
            search_ms=[search_times[ceil(q * len(search_times)) - 1] for q in (0.5, 0.95)],
            expand_ms=[expand_times[ceil(q * len(expand_times)) - 1] for q in (0.5, 0.95)],
        )
    for name in ("delivered", "mrr"):
        diff = {key: pair["weighted"][name] - pair["C"][name] for key, pair in scope.items()}
        out[name] = dict(
            delta=mean(diff.values()),
            wins=sum(v > 0 for v in diff.values()),
            losses=sum(v < 0 for v in diff.values()),
            ties=sum(v == 0 for v in diff.values()),
            **{cluster: bootstrap(diff, cluster) for cluster in ("question", "document")},
        )
    stats[variant] = out

# Compare against historical S18.9 ranks and deliveries.
rank_parity = {"C": 0, "weighted": 0}
prior_losses = {"C": 0, "weighted": 0}
recovered_targets = {"C": {"direct": 0, "paraphrase": 0}, "weighted": {"direct": 0, "paraphrase": 0}}
passage_gains = {"C": 0, "weighted": 0}

for (k, v), pair in sorted(pairs.items()):
    assert pair["C"]["prefix"] == pair["weighted"]["prefix"]
    target_key = targets[k]["key"]
    entry = dict(block=k + 1, variant=v, document=targets[k]["document"])
    for arm in ("C", "weighted"):
        row = pair[arm]
        old = prior_by_key[(k, v, arm)]
        if row["ranked"] == old["ranked"]:
            rank_parity[arm] += 1
        old_set = set(old["delivered"])
        new_set = set(row["delivered_list"])
        prior_losses[arm] += len(old_set - new_set)
        passage_gains[arm] += len(new_set - old_set)
        if target_key not in old_set and target_key in new_set:
            recovered_targets[arm][v] += 1
        entry[arm] = dict(
            rank=row["rank"],
            old_rank=(old["ranked"].index(target_key) + 1 if target_key in old["ranked"] else None),
            delivered=row["delivered"],
            old_delivered=int(target_key in old_set),
            rank_match=row["ranked"] == old["ranked"],
            lost_passages=len(old_set - new_set),
            gained_passages=len(new_set - old_set),
        )
    paired.append(entry)

double_losses = sum(
    all(pairs[k, v]["C"]["delivered"] > pairs[k, v]["weighted"]["delivered"] for v in ("direct", "paraphrase"))
    for k in range(len(targets))
)

# Label the old S18.9 weighting gate explicitly as historical.
historical_s18_9_weighting_gate = dict(
    not_saturated=stats["all"]["C"]["delivered"] < 24,
    additional_delivery=stats["all"]["delivered"]["wins"] > stats["all"]["delivered"]["losses"],
    no_paraphrase_loss=stats["paraphrase"]["delivered"]["losses"] == 0,
    mrr10_direct=stats["direct"]["mrr"]["delta"] >= 0,
    mrr10_paraphrase=stats["paraphrase"]["mrr"]["delta"] >= 0,
    no_double_loss=double_losses == 0,
)

result = dict(
    sprint="Sprint 18.10",
    protocol="S18.10-P2",
    stats=stats,
    cases=paired,
    rank_parity=rank_parity,
    prior_losses=prior_losses,
    passage_gains=passage_gains,
    recovered_targets=recovered_targets,
    historical_s18_9_weighting_gate=historical_s18_9_weighting_gate,
    historical_s18_9_proceed=all(historical_s18_9_weighting_gate.values()),
    setup=load(D / "setup.json"),
    failures=0,
)
store(D / "transfer-scores.json", result)
print("Rank parity:", rank_parity)
print("Prior losses:", prior_losses)
print("Passage gains:", passage_gains)
print("Recovered targets:", recovered_targets)
print("Direct C/W:", stats["direct"]["C"]["delivered"], "/", stats["direct"]["weighted"]["delivered"])
print("Paraphrase C/W:", stats["paraphrase"]["C"]["delivered"], "/", stats["paraphrase"]["weighted"]["delivered"])
print("MRR@10 C/W:", round(stats["all"]["C"]["mrr10"], 6), "/", round(stats["all"]["weighted"]["mrr10"], 6))
print("Historical S18.9 weighting gate (retired):", historical_s18_9_weighting_gate)
