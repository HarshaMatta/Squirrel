"""Score closed Sprint 21k selections. No selector invocation or model access."""
from collections import defaultdict
import json
import math
import random
import statistics

from screen21k import ARMS, COHORTS, OUT, PIN_I, PIN_J, SEED, hashes, load, require, sha


def hits(row, arm):
    return set(row["gold"]) & set(row["arms"][arm]["ids"])


def full(row, arm):
    return int(len(hits(row, arm)) == len(row["gold"]))


def diff(row, arm, base="initial"):
    return set(row["arms"][arm]["ids"]) - set(row["arms"][base]["ids"])


def paired(rows, ref, target="context_sentence", use_family=True):
    groups = defaultdict(list)
    for i, r in enumerate(rows):
        cluster_key = r.get("family", r["kind"]) if use_family else i
        groups[cluster_key].append(full(r, target) - full(r, ref))
    blocks = list(groups.values())
    rng = random.Random(SEED)
    ds = [x for b in blocks for x in b]
    samples = sorted(
        statistics.mean(x for b in rng.choices(blocks, k=len(blocks)) for x in b)
        for _ in range(10000)
    )
    return dict(
        wins=ds.count(1),
        losses=ds.count(-1),
        ties=ds.count(0),
        clusters=len(blocks),
        delta=statistics.mean(ds),
        ci95=[samples[249], samples[9749]],
    )


def stage_totals(rows):
    proposed = selected = delivered = 0
    rejected = defaultdict(int)
    field_statuses = defaultdict(int)
    by_kind = defaultdict(lambda: dict(proposed=0, selected=0, delivered=0))
    for row in rows:
        diag = row["arms"]["context_sentence"].get("diag", {})
        p = diag.get("proposed", 0)
        s = diag.get("selected", 0)
        d = diag.get("delivered", 0)
        proposed += p
        selected += s
        delivered += d
        by_kind[row["kind"]]["proposed"] += p
        by_kind[row["kind"]]["selected"] += s
        by_kind[row["kind"]]["delivered"] += d
        for k, v in diag.get("rejected", {}).items():
            rejected[k] += v
        for status in diag.get("fields", {}).values():
            field_statuses[status] += 1
    return dict(
        proposed=proposed,
        selected=selected,
        delivered=delivered,
        rejected=dict(sorted(rejected.items())),
        field_statuses=dict(sorted(field_statuses.items())),
        by_kind={k: dict(v) for k, v in sorted(by_kind.items())},
    )


def metrics(rows, arm):
    n = len(rows)
    scores = defaultdict(float)
    by_kind = defaultdict(lambda: dict(n=0, complete=0, changed=0))
    times = []
    for row in rows:
        armrow = row["arms"][arm]
        ids = armrow["ids"]
        gold = set(row["gold"])
        ranks = [i for i, k in enumerate(ids, 1) if k in gold]
        require(len(gold) > 0 and len(set(ids)) == len(ids) <= 8 and armrow["tokens"] <= 1536)
        by_kind[row["kind"]]["n"] += 1
        by_kind[row["kind"]]["complete"] += full(row, arm)
        by_kind[row["kind"]]["changed"] += int(ids != row["arms"]["initial"]["ids"])
        times.append(armrow["ns"] / 1e6)
        scores["mrr10"] += 1 / ranks[0] if ranks else 0
        scores["map10"] += sum(i / r for i, r in enumerate(ranks, 1)) / len(gold)
        dcg = lambda rr: sum(1 / math.log2(1 + r) for r in rr)
        scores["ndcg10"] += dcg(ranks) / dcg(range(1, min(10, len(gold)) + 1))
        for k in (1, 5, 10, 20, 50):
            h = sum(r <= k for r in ranks)
            scores[f"hits{k}"] += h
            scores[f"recall{k}"] += h / len(gold)
            scores[f"precision{k}"] += h / k
            scores[f"ceiling{k}"] += min(k, 8, len(gold)) / len(gold)
    tokens = sum(r["arms"][arm]["evidence"] for r in rows)
    return dict(
        n=n,
        complete=sum(full(r, arm) for r in rows),
        by_kind={k: dict(v) for k, v in sorted(by_kind.items())},
        wrong_added=sum(len(diff(r, arm) - set(r["gold"])) for r in rows),
        added=sum(len(diff(r, arm)) for r in rows),
        gold=sum(len(r["gold"]) for r in rows),
        input_tokens=sum(r["arms"][arm]["tokens"] for r in rows),
        evidence_tokens=tokens,
        hits_per_1k=1000 * scores["hits10"] / tokens,
        selection_ms=[statistics.median(times), sorted(times)[math.ceil(n * 0.95) - 1]],
        **{k: v if k.startswith("hits") else v / n for k, v in scores.items()},
    )


def report():
    closed = load(OUT / "closed.json")
    require(set(closed) == {"freeze.json", "rows.json"} and all(sha(OUT / k) == v for k, v in closed.items()))
    manifest = load(OUT / "freeze.json")
    require(hashes() == manifest["hashes"] and manifest["prior_j"] == PIN_J and manifest["prior_i"] == PIN_I)
    data = load(OUT / "rows.json")
    require([len(data[k]) for k in COHORTS] == [24, 18, 12, 6, 18])

    amb_k = [r for r in data["fresh21k"] if r["kind"] == "ambiguous"]
    data["fresh21k"] = [r for r in data["fresh21k"] if r["kind"] != "ambiguous"]
    require(len(amb_k) == 4 and len(data["fresh21k"]) == 20)

    amb_j = [r for r in data["fresh21j"] if r["kind"] == "ambiguous"]
    data["fresh21j"] = [r for r in data["fresh21j"] if r["kind"] != "ambiguous"]
    require(len(amb_j) == 4 and len(data["fresh21j"]) == 14)

    ambiguous_changes = {
        "fresh21k": {arm: sum(r["arms"][arm]["ids"] != r["arms"]["initial"]["ids"] for r in amb_k) for arm in ARMS},
        "fresh21j": {arm: sum(r["arms"][arm]["ids"] != r["arms"]["initial"]["ids"] for r in amb_j) for arm in ARMS},
    }
    control_changes = {
        "fresh21k": {
            arm: sum(
                r["arms"][arm]["ids"] != r["arms"]["initial"]["ids"]
                for r in data["fresh21k"] if r["kind"] == "control"
            )
            for arm in ARMS
        },
        "fresh21j": {
            arm: sum(
                r["arms"][arm]["ids"] != r["arms"]["initial"]["ids"]
                for r in data["fresh21j"] if r["kind"] == "control"
            )
            for arm in ARMS
        },
    }

    result = {}
    for key, rows in data.items():
        use_family = key in ("fresh21k", "replay")
        result[key] = dict(
            arms={a: metrics(rows, a) for a in ARMS},
            paired={a: paired(rows, a, "context_sentence", use_family=use_family) for a in ARMS[:-1]},
            stage_diagnostics=stage_totals(rows),
        )

    amb_diag = {
        "fresh21k": stage_totals(amb_k),
        "fresh21j": stage_totals(amb_j),
    }

    fk = result["fresh21k"]
    cs_fk = fk["arms"]["context_sentence"]
    gate = dict(
        natural_min_4_of_8=cs_fk["by_kind"]["natural"]["complete"] >= 4,
        net_plus3_vs_context=cs_fk["complete"] - fk["arms"]["context"]["complete"] >= 3,
        net_plus3_vs_punctuation=cs_fk["complete"] - fk["arms"]["punctuation"]["complete"] >= 3,
        no_losses_vs_context=all(s["paired"]["context"]["losses"] == 0 for s in result.values()),
        zero_wrong_added=all(s["arms"]["context_sentence"]["wrong_added"] == 0 for s in result.values()),
        ambiguous_unchanged=(
            ambiguous_changes["fresh21k"]["context_sentence"] == 0
            and ambiguous_changes["fresh21j"]["context_sentence"] == 0
        ),
        control_unchanged=control_changes["fresh21k"]["context_sentence"] == 0,
        changed_executable_vs_exact=any(
            r["arms"]["exact"]["ids"] != r["arms"]["context_sentence"]["ids"] for r in data["replay"]
        ),
        changed_executable_vs_context=any(
            r["arms"]["context"]["ids"] != r["arms"]["context_sentence"]["ids"] for r in data["replay"]
        ),
    )
    screen_passed = all(
        gate[k]
        for k in (
            "natural_min_4_of_8",
            "net_plus3_vs_context",
            "net_plus3_vs_punctuation",
            "no_losses_vs_context",
            "zero_wrong_added",
            "ambiguous_unchanged",
            "control_unchanged",
        )
    )
    total_tasks = 24 + 18 + 12 + 6 + 18
    return dict(
        run_id="sprint21k",
        protocol="S21k-dev-v1",
        date="2026-12-27",
        reviewer="Antigravity",
        candidate="12f5e9b5a4e8ec774699db1bec94ddee9d6a9524",
        research_base="814e55d6fd506b6f36779b9febd0fe68856eafc2",
        scope="development only, authorized current synthetic heads, 78 per arm (24 fresh21k incl 4 ambiguous, 54 regression)",
        command="python3.12 -B screen21k.py && python3.12 -B aggregate21k.py",
        manifest=manifest,
        closed=closed,
        close_digest=sha(OUT / "closed.json"),
        results=result,
        ambiguous_changes=ambiguous_changes,
        control_changes=control_changes,
        ambiguous_diagnostics=amb_diag,
        planned=total_tasks * len(ARMS),
        completed=total_tasks * len(ARMS),
        failed=0,
        excluded=0,
        gate=gate,
        screen_passed=screen_passed,
        eligible_for_generation_proposal=screen_passed and gate["changed_executable_vs_exact"],
        bootstrap_draws=10000,
    )


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, sort_keys=True))
