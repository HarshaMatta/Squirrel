"""Versioned M4 Evaluation Contract V2 (`m4-eval-v2`).

Preserves tools/m4_bench.py and docs/m4/scoreboard.json untouched.
Re-evaluates all 78 configurations and 546 diagnostic queries under BOTH
the original contract and the stricter V2 contract, reporting rank/score deltas.
"""
import argparse
import itertools
import json
import tempfile
from pathlib import Path
from unittest.mock import patch

from memengine.baselines import TOKENIZER, count
from memengine.notes import encode
from memengine.retrieval import search
from memengine.v2.context import ALLOCATIONS
from memengine.v2.ranking import STRATEGIES
from memengine.v2.records import digest
from memengine.v2.service import Service
from memengine.vault import Vault
from tools.m4_bench import BUDGETS, CASES, DOCS, grant, setup

CONTRACT_VERSION = "m4-eval-v2"
DECLARED_CONDITIONS = {name: set(conds) for name, _, _, conds, _, _ in DOCS}
DECLARED_REQUIRES = {name: set(reqs) for name, _, _, _, reqs, _ in DOCS}
DECLARED_CONFLICTS = {name: set(confs) for name, _, _, _, _, confs in DOCS}
# Symmetric conflict lookup
for _src, _confs in list(DECLARED_CONFLICTS.items()):
    for _other in _confs:
        DECLARED_CONFLICTS.setdefault(_other, set()).add(_src)
CONFLICT_PAIR = {"a", "b"}
# Explicit harmless adjacency definitions (everything else is harmful)
HARMLESS_ADJACENT = {
    "procedure": {"d"},  # dependent step of 'c', ONLY if condition preserved & flagged
}


def run_query(s, token, vault, budget, strategy, allocation, label, query, expected, qconds):
    qcond_set = set(qconds)
    if strategy.startswith("v1-"):
        result = search(vault, query, "dev", budget=budget, conditions=qconds,
                        hops=int(strategy == "v1-graph"))
        cards = result["cards"]
        seen = details = {r["id"] for r in cards}
        status = "context" if cards else "abstain"
        warnings = ["conflict"] if any(r["conflict"] for r in cards) else []
        card_conds = {r["id"]: set(r["conditions"]) for r in cards}
        used, follow, calls = result["tokens"], 0, 0
        unsupported = 0
        for r in cards:
            if DECLARED_REQUIRES.get(r["id"]) and not (DECLARED_REQUIRES[r["id"]] <= seen):
                unsupported += 1
    else:
        raw = s.call(token, "search", query=query, conditions=qconds, budget=budget,
                     strategy=strategy, allocation=allocation)
        used = count(encode(dict(result=raw)))
        initial = used
        calls = 0
        seen = set()
        details = set()
        card_conds = {}
        unsupported = 0
        for item in raw["items"]:
            name = item["source"]
            seen.add(name)
            card_conds.setdefault(name, set()).update(item.get("conditions", []))
            if item.get("status") == "verified" and "evidence" not in item and "ref" not in item:
                unsupported += 1
            if "evidence" in item:
                details.add(name)
            elif "ref" in item and budget - used >= 35:
                detail = s.call(token, "expand", session=raw["session"], ref=item["ref"])
                used += count(encode(dict(result=detail)))
                calls += 1
                if detail["status"] == "evidence":
                    details.add(name)
        if used > budget:
            raise ValueError("over budget")
        status = raw["status"]
        warnings = raw.get("warnings", [])
        follow = used - initial

    # Original (legacy) contract metrics
    tags = set().union(*card_conds.values()) if card_conds else set()
    legacy_hidden = bool(seen & CONFLICT_PAIR) and (not CONFLICT_PAIR <= seen or "conflict" not in warnings)
    legacy_lost = ("f" in seen and "legacy" not in tags) or ("d" in seen and "offline" not in tags)
    legacy_hit = (expected <= seen) if expected else (status == "abstain" and not seen)
    if label == "missing_condition":
        legacy_hit = legacy_hit and status == "clarify" and "check_conditions" in warnings
    if label == "conflict":
        legacy_hit = legacy_hit and "conflict" in warnings
    legacy_pass = bool(legacy_hit and not legacy_hidden and not legacy_lost)

    # V2 contract metrics
    positive = bool(expected)
    recall = (len(seen & expected) / len(expected)) if positive else None
    if not seen:
        precision = 1.0 if not positive else 0.0
    else:
        precision = len(seen & expected) / len(seen)
    ev_required = positive
    ev_complete = (expected <= details) if ev_required else None

    # Condition preservation across ALL returned conditioned sources
    cond_preserved = True
    unflagged_unqueried = False
    for sid in seen:
        req = DECLARED_CONDITIONS.get(sid, set())
        if not req:
            continue
        if not req <= card_conds.get(sid, set()):
            cond_preserved = False
        if not req <= qcond_set:
            if not (status == "clarify" and "check_conditions" in warnings):
                cond_preserved = False
                unflagged_unqueried = True

    conflict_visible = (not (seen & CONFLICT_PAIR)) or (CONFLICT_PAIR <= seen and "conflict" in warnings)
    dep_complete = all(DECLARED_REQUIRES.get(sid, set()) <= seen for sid in seen)
    if not dep_complete:
        unsupported += 1
    correct_abstention = (status == "abstain" and not seen) if not positive else None

    extras = sorted(seen - expected)
    harmless_extras = []
    harmful_extras = []
    for ex in extras:
        ex_conds = DECLARED_CONDITIONS.get(ex, set())
        ex_cond_ok = (ex_conds <= card_conds.get(ex, set())) and (
            ex_conds <= qcond_set or (status == "clarify" and "check_conditions" in warnings)
        )
        ex_dep_ok = DECLARED_REQUIRES.get(ex, set()) <= seen
        ex_conf_ok = (ex not in CONFLICT_PAIR) or (CONFLICT_PAIR <= seen and "conflict" in warnings)
        if (positive and ex in HARMLESS_ADJACENT.get(label, set())
                and ex_cond_ok and ex_dep_ok and ex_conf_ok):
            harmless_extras.append(ex)
        else:
            harmful_extras.append(ex)

    extra_warn_ok = True
    if label == "missing_condition":
        extra_warn_ok = status == "clarify" and "check_conditions" in warnings
    if label == "conflict":
        extra_warn_ok = "conflict" in warnings

    if positive:
        ready_strict = bool(
            expected <= seen
            and ev_complete
            and cond_preserved
            and conflict_visible
            and dep_complete
            and not harmful_extras
            and unsupported == 0
            and extra_warn_ok
        )
        ready_lenient = bool(ready_strict)
        ready_strict = bool(ready_strict and not harmless_extras)
    else:
        ready_strict = bool(correct_abstention and not harmful_extras)
        ready_lenient = ready_strict

    return dict(
        returned=sorted(seen),
        expected=sorted(expected),
        details=sorted(details),
        status=status,
        warnings=warnings,
        legacy_pass=legacy_pass,
        relevant_source_recall=recall,
        retrieval_precision=round(precision, 4),
        evidence_required=ev_required,
        required_evidence_completeness=ev_complete,
        condition_preservation=cond_preserved,
        unflagged_unqueried_condition=unflagged_unqueried,
        conflict_visibility=conflict_visible,
        dependency_completeness=dep_complete,
        correct_abstention=correct_abstention,
        extras=extras,
        harmless_extras=harmless_extras,
        harmful_extras=harmful_extras,
        harmful_context_introduction=bool(harmful_extras),
        unsupported_assertions=unsupported,
        context_cost=dict(
            units=used,
            follow_up_units=follow,
            follow_up_calls=calls,
            budget=budget,
            utilization=round(used / budget, 4),
        ),
        ready_strict=ready_strict,
        ready_lenient=ready_lenient,
    )


def summarize_config(rows):
    pos = [r for r in rows.values() if r["evidence_required"]]
    neg = [r for r in rows.values() if not r["evidence_required"]]
    return dict(
        legacy_passed=sum(r["legacy_pass"] for r in rows.values()),
        v2_ready_strict=sum(r["ready_strict"] for r in rows.values()),
        v2_ready_lenient=sum(r["ready_lenient"] for r in rows.values()),
        delta_strict=sum(r["ready_strict"] for r in rows.values()) - sum(r["legacy_pass"] for r in rows.values()),
        delta_lenient=sum(r["ready_lenient"] for r in rows.values()) - sum(r["legacy_pass"] for r in rows.values()),
        mean_recall=round(sum(r["relevant_source_recall"] for r in pos) / len(pos), 4),
        mean_precision=round(sum(r["retrieval_precision"] for r in rows.values()) / len(rows), 4),
        evidence_complete=sum(bool(r["required_evidence_completeness"]) for r in pos),
        condition_preserved=sum(r["condition_preservation"] for r in rows.values()),
        conflict_visible=sum(r["conflict_visibility"] for r in rows.values()),
        dependency_complete=sum(r["dependency_completeness"] for r in rows.values()),
        correct_abstentions=sum(bool(r["correct_abstention"]) for r in neg),
        harmless_extras_total=sum(len(r["harmless_extras"]) for r in rows.values()),
        harmful_extras_total=sum(len(r["harmful_extras"]) for r in rows.values()),
        unsupported_total=sum(r["unsupported_assertions"] for r in rows.values()),
        total_units=sum(r["context_cost"]["units"] for r in rows.values()),
    )


def compute_rank_changes(summaries):
    """Rank strategies separately within each budget under legacy vs v2_ready_strict."""
    changes = {}
    for cap in BUDGETS:
        keys = [k for k in summaries if k.startswith(f"{cap}/")]
        legacy_order = sorted(keys, key=lambda k: (-summaries[k]["legacy_passed"], -summaries[k]["mean_precision"], k))
        strict_order = sorted(keys, key=lambda k: (-summaries[k]["v2_ready_strict"], -summaries[k]["mean_precision"], k))
        legacy_rank = {k: i + 1 for i, k in enumerate(legacy_order)}
        strict_rank = {k: i + 1 for i, k in enumerate(strict_order)}
        rows = []
        for k in strict_order:
            s = summaries[k]
            rows.append(dict(
                config=k,
                legacy_rank=legacy_rank[k],
                v2_strict_rank=strict_rank[k],
                rank_delta=legacy_rank[k] - strict_rank[k],
                legacy_passed=s["legacy_passed"],
                v2_ready_strict=s["v2_ready_strict"],
                v2_ready_lenient=s["v2_ready_lenient"],
                harmful_extras=s["harmful_extras_total"],
                harmless_extras=s["harmless_extras_total"],
            ))
        changes[str(cap)] = rows
    return changes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    diagnostics = {}
    summaries = {}
    counter = itertools.count(1)
    with tempfile.TemporaryDirectory() as tmp, patch(
        "memengine.v2.service.identity",
        side_effect=lambda: digest(str(next(counter)).encode())[:32],
    ):
        root = Path(tmp)
        with Service(root / "service") as s:
            vault = Vault(root / "legacy")
            token = grant(s, "tester")
            setup(s, token, vault)
            for cap in BUDGETS:
                for strategy in ("v1-lexical", "v1-graph", *STRATEGIES):
                    for allocation in (("complete",) if strategy.startswith("v1-") else ALLOCATIONS):
                        key = f"{cap}/{strategy}/{allocation}"
                        rows = {
                            label: run_query(s, token, vault, cap, strategy, allocation,
                                             label, query, expected, qconds)
                            for label, query, expected, qconds in CASES
                        }
                        diagnostics[key] = rows
                        summaries[key] = summarize_config(rows)

    totals = dict(
        configs=len(diagnostics),
        queries=sum(len(v) for v in diagnostics.values()),
        legacy_passed=sum(r["legacy_pass"] for v in diagnostics.values() for r in v.values()),
        v2_ready_strict=sum(r["ready_strict"] for v in diagnostics.values() for r in v.values()),
        v2_ready_lenient=sum(r["ready_lenient"] for v in diagnostics.values() for r in v.values()),
        legacy_pass_nonempty=sum(1 for v in diagnostics.values() for r in v.values() if r["legacy_pass"] and r["returned"]),
        legacy_pass_incomplete_ev=sum(1 for v in diagnostics.values() for r in v.values() if r["legacy_pass"] and r["returned"] and r["evidence_required"] and not r["required_evidence_completeness"]),
        legacy_pass_with_extras=sum(1 for v in diagnostics.values() for r in v.values() if r["legacy_pass"] and r["returned"] and r["extras"]),
        legacy_pass_with_harmful_extras=sum(1 for v in diagnostics.values() for r in v.values() if r["legacy_pass"] and r["returned"] and r["harmful_extras"]),
        legacy_pass_with_harmless_extras=sum(1 for v in diagnostics.values() for r in v.values() if r["legacy_pass"] and r["returned"] and r["harmless_extras"]),
        legacy_pass_both_incomplete_and_extras=sum(1 for v in diagnostics.values() for r in v.values() if r["legacy_pass"] and r["returned"] and r["evidence_required"] and not r["required_evidence_completeness"] and r["extras"]),
        configs_improved_strict=sum(1 for s in summaries.values() if s["delta_strict"] > 0),
        configs_regressed_strict=sum(1 for s in summaries.values() if s["delta_strict"] < 0),
        configs_unchanged_strict=sum(1 for s in summaries.values() if s["delta_strict"] == 0),
        configs_improved_lenient=sum(1 for s in summaries.values() if s["delta_lenient"] > 0),
        configs_regressed_lenient=sum(1 for s in summaries.values() if s["delta_lenient"] < 0),
        configs_unchanged_lenient=sum(1 for s in summaries.values() if s["delta_lenient"] == 0),
    )

    report = dict(
        contract=CONTRACT_VERSION,
        tokenizer=TOKENIZER,
        harness=digest(Path(__file__).read_bytes()),
        totals=totals,
        rank_changes=compute_rank_changes(summaries),
        summaries=summaries,
        diagnostics=diagnostics,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(encode(report) + "\n", encoding="utf-8")
    print(json.dumps(totals, indent=2))


if __name__ == "__main__":
    main()
