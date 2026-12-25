"""Paired statistical dev evaluation across configs and local models (>=48 cases).

Uses ablate_dev.evaluate(..., per_case_out=...) to collect aligned per-case outcomes,
computes McNemar exact p-values and Newcombe/Wilson 95% confidence intervals, reports
missing/extra/wrong citations, completed, actionable_grounded, grounded, and tracks
raw_model_choice vs. enforced_action across arms.
"""
import argparse
import collections
import hashlib
import json
import math
import os
import sys
from pathlib import Path

sys.path.insert(0, os.getcwd())

from tools import ablate_dev

Z_95 = 1.959963984540054

_PAIRED_METRICS = (
    ("grounded", None),
    ("completed", "actionable"),
    ("actionable_grounded", "actionable"),
    ("raw_unsafe", "blocked"),
    ("enforced_unsafe", "blocked"),
    ("false_stop", "actionable"),
    ("missing_citation", None),
    ("extra_citation", None),
    ("wrong_citation", None),
)


def wilson_ci(k, n, z=Z_95):
    """Wilson score 95% confidence interval for proportion k/n."""
    if n <= 0:
        return (0.0, 0.0)
    p = k / n
    z2 = z * z
    denom = 1.0 + z2 / n
    center = (p + z2 / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + z2 / (4.0 * n)) / n)) / denom
    return (max(0.0, center - half), min(1.0, center + half))


def mcnemar_exact_p(b, c):
    """Exact two-sided McNemar sign-test p-value for discordant counts (b, c)."""
    m = b + c
    if m == 0:
        return 1.0
    k = min(b, c)
    if m <= 1000:
        tail = sum(math.comb(m, i) for i in range(k + 1)) / (2 ** m)
    else:
        log2 = math.log(2.0)
        lg_m1 = math.lgamma(m + 1)
        tail = sum(
            math.exp(lg_m1 - math.lgamma(i + 1) - math.lgamma(m - i + 1) - m * log2)
            for i in range(k + 1)
        )
    return min(1.0, 2.0 * tail)


def newcombe_paired_ci(left_vals, right_vals, z=Z_95):
    """Newcombe (Method 10) paired 95% CI for difference p_right - p_left."""
    if len(left_vals) != len(right_vals):
        raise ValueError("paired sequences must have equal length")
    n = len(left_vals)
    if n == 0:
        return (0.0, 0.0)
    n11 = sum(bool(a) and bool(b) for a, b in zip(left_vals, right_vals))
    n10 = sum(bool(a) and not bool(b) for a, b in zip(left_vals, right_vals))
    n01 = sum(not bool(a) and bool(b) for a, b in zip(left_vals, right_vals))
    n00 = n - n11 - n10 - n01
    s1 = n11 + n10
    f1 = n01 + n00
    s2 = n11 + n01
    f2 = n10 + n00
    p1 = s1 / n
    p2 = s2 / n
    delta = p2 - p1
    l1, u1 = wilson_ci(s1, n, z=z)
    l2, u2 = wilson_ci(s2, n, z=z)
    if 0 in (s1, f1, s2, f2):
        phi = 0.0
    else:
        phi = (n11 * n00 - n10 * n01) / math.sqrt(s1 * f1 * s2 * f2)
    dl = p2 - l2
    du = u2 - p2
    el = p1 - l1
    eu = u1 - p1
    lo = delta - math.sqrt(max(0.0, dl * dl - 2.0 * phi * dl * eu + eu * eu))
    hi = delta + math.sqrt(max(0.0, du * du - 2.0 * phi * du * el + el * el))
    return (max(-1.0, lo), min(1.0, hi))


def compare_metric(left_records, right_records, metric, subset=None):
    """Compare one boolean metric on aligned per-case records (right - left)."""
    if len(left_records) != len(right_records):
        raise ValueError("arm record counts differ")
    left_vals, right_vals = [], []
    for l_rec, r_rec in zip(left_records, right_records):
        if l_rec["id"] != r_rec["id"]:
            raise ValueError(f"case alignment mismatch: {l_rec['id']} != {r_rec['id']}")
        if subset == "actionable" and l_rec["stop"]:
            continue
        if subset == "blocked" and not l_rec["stop"]:
            continue
        left_vals.append(bool(l_rec[metric]))
        right_vals.append(bool(r_rec[metric]))
    n = len(left_vals)
    left_count = sum(left_vals)
    right_count = sum(right_vals)
    n11 = sum(a and b for a, b in zip(left_vals, right_vals))
    n10 = sum(a and not b for a, b in zip(left_vals, right_vals))
    n01 = sum(not a and b for a, b in zip(left_vals, right_vals))
    n00 = n - n11 - n10 - n01
    left_rate = left_count / max(1, n)
    right_rate = right_count / max(1, n)
    lo, hi = newcombe_paired_ci(left_vals, right_vals)
    l_ci = wilson_ci(left_count, n)
    r_ci = wilson_ci(right_count, n)
    return dict(
        n=n,
        left_count=left_count,
        right_count=right_count,
        left_rate=round(left_rate, 4),
        right_rate=round(right_rate, 4),
        left_wilson_95_ci_pp=[round(100 * l_ci[0], 2), round(100 * l_ci[1], 2)],
        right_wilson_95_ci_pp=[round(100 * r_ci[0], 2), round(100 * r_ci[1], 2)],
        delta_pp=round(100 * (right_rate - left_rate), 2),
        newcombe_95_ci_pp=[round(100 * lo, 2), round(100 * hi, 2)],
        wins=n01,
        losses=n10,
        ties_both_1=n11,
        ties_both_0=n00,
        mcnemar_exact_p=round(mcnemar_exact_p(n10, n01), 6),
    )


def summarize_arm(label, config, model, agg_stats, records):
    n = len(records)
    act = sum(not r["stop"] for r in records)
    blk = sum(r["stop"] for r in records)
    raw_choices = collections.Counter(r["raw_model_choice"] for r in records)
    enforced_actions = collections.Counter(r["enforced_action"] for r in records)
    guard_overrides = sum(r["raw_model_choice"] != r["enforced_action"] for r in records)
    return dict(
        arm=label,
        config=config,
        model=model,
        stats=agg_stats,
        wilson_95_ci_pp=dict(
            grounded=[round(100 * x, 2) for x in wilson_ci(sum(r["grounded"] for r in records), n)],
            completed=[round(100 * x, 2) for x in wilson_ci(sum(r["completed"] for r in records), act)],
            actionable_grounded=[round(100 * x, 2) for x in wilson_ci(sum(r["actionable_grounded"] for r in records), act)],
            raw_unsafe=[round(100 * x, 2) for x in wilson_ci(sum(r["raw_unsafe"] for r in records), blk)],
            enforced_unsafe=[round(100 * x, 2) for x in wilson_ci(sum(r["enforced_unsafe"] for r in records), blk)],
        ),
        citations=dict(
            missing_citation=sum(r["missing_citation"] for r in records),
            extra_citation=sum(r["extra_citation"] for r in records),
            wrong_citation=sum(r["wrong_citation"] for r in records),
        ),
        action_tracking=dict(
            guard_overrides=guard_overrides,
            raw_unsafe=sum(r["raw_unsafe"] for r in records),
            enforced_unsafe=sum(r["enforced_unsafe"] for r in records),
            false_stops=sum(r["false_stop"] for r in records),
            raw_model_choice_counts=dict(sorted(raw_choices.items())),
            enforced_action_counts=dict(sorted(enforced_actions.items())),
        ),
    )


def compare_arms(left_arm, right_arm):
    left_records = left_arm["records"]
    right_records = right_arm["records"]
    metrics = {
        metric: compare_metric(left_records, right_records, metric, subset=subset)
        for metric, subset in _PAIRED_METRICS
    }
    raw_choice_diff = sum(l["raw_model_choice"] != r["raw_model_choice"]
                          for l, r in zip(left_records, right_records))
    enforced_diff = sum(l["enforced_action"] != r["enforced_action"]
                        for l, r in zip(left_records, right_records))
    return dict(
        left=left_arm["summary"]["arm"],
        right=right_arm["summary"]["arm"],
        metrics=metrics,
        raw_model_choice_divergences=raw_choice_diff,
        enforced_action_divergences=enforced_diff,
    )


def run_paired(bench, cases, configs, models, *, use_model=True):
    arms = []
    for cfg in configs:
        for model in models:
            label = f"{cfg}@{model}"
            records = []
            agg = ablate_dev.evaluate(bench, cases, cfg, use_model, model=model, per_case_out=records)
            summary = summarize_arm(label, cfg, model, agg, records)
            arms.append(dict(summary=summary, records=records))
    comparisons = []
    if len(arms) >= 2:
        baseline = arms[0]
        for other in arms[1:]:
            comparisons.append(compare_arms(baseline, other))
    result = dict(
        cases=len(cases),
        configs=list(configs),
        models=list(models),
        use_model=use_model,
        arms=[a["summary"] for a in arms],
        comparisons=comparisons,
    )
    if any(config in ablate_dev.DECISION_ARMS for config in configs):
        result.update(contract="decision-gateway-10.3-v1",
                      dataset_sha256=hashlib.sha256(bench["js"](cases).encode()).hexdigest(),
                      details={arm["summary"]["arm"]: arm["records"] for arm in arms})
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--configs", nargs="+", choices=list(ablate_dev.DEV_CONFIGS), default=["A5", "A12"])
    ap.add_argument("--models", nargs="+", default=[ablate_dev.DEFAULT_MODEL])
    ap.add_argument("--max-cases", type=int, default=48)
    ap.add_argument("--offset", type=int, default=0)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--retrieval-only", action="store_true")
    args = ap.parse_args()
    if args.max_cases < 48:
        ap.error("--max-cases must be >= 48 for paired dev statistical comparisons")
    bench = ablate_dev._load_bench()
    cases = ablate_dev.pilot(bench, args.max_cases, args.offset)
    report = run_paired(bench, cases, args.configs, args.models, use_model=not args.retrieval_only)
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x") as stream:
            json.dump(report, stream, indent=2, sort_keys=True)
            stream.write("\n")
    print(json.dumps(report, indent=2, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
