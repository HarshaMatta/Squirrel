"""Track B2: Train-on-dev, test-unseen calibration (Platt logistic + ECE + Brier).

Strictly freezes all thresholds and logistic weights on `tier1_dev_v1` ONLY,
then evaluates zero-tuning generalization on `tier1_expanded_v1`,
`tier1_hard_traps_v1`, `procedural_scale_50`, and +1600 distractors!
"""
from __future__ import annotations

import json
import math
from pathlib import Path

from benchmarks.tools.distractors import inject_distractors
from experiments.antigravity.exp_b_retrieval import HybridCovMargin, QueryCov, RawBM25, SizeAwareBM25


def _extract_scores(cases: list[dict], cls) -> list[tuple[float, int]]:
    """Return (top_score, y_true_should_return) pairs without cheating."""
    pairs = []
    for c in cases:
        eng = cls(threshold=-1e9)
        for e in c["events"]:
            from memengine.interface import Event
            eng.write(Event(e["id"], e["author"], e["text"], tuple(e["spheres"])))
        ranked = eng._score_events(c["task"])
        s = ranked[0][0] if ranked else 0.0
        # Target for calibration: 1 if share AND top hit is actually gold; 0 otherwise
        gold = set(c["acceptable"])
        y = 1 if (gold and ranked and ranked[0][1].id in gold) else 0
        pairs.append((s, y))
    return pairs


def _fit_platt(samples: list[tuple[float, int]], lr: float = 0.2, steps: int = 800) -> tuple[float, float]:
    """Pure-stdlib logistic regression P(y=1|s) = sigmoid(a*s + b) with L2 reg."""
    a, b = 1.0, -0.5
    n = len(samples)
    for _ in range(steps):
        ga = gb = 0.0
        for s, y in samples:
            z = max(-30.0, min(30.0, a * s + b))
            p = 1.0 / (1.0 + math.exp(-z))
            err = p - y
            ga += err * s
            gb += err
        a -= lr * (ga / n + 0.01 * a)
        b -= lr * (gb / n)
    return a, b


def _brier_and_ece(samples: list[tuple[float, int]], a: float, b: float, bins: int = 5) -> tuple[float, float]:
    preds = []
    for s, y in samples:
        z = max(-30.0, min(30.0, a * s + b))
        p = 1.0 / (1.0 + math.exp(-z))
        preds.append((p, y))
    brier = sum((p - y) ** 2 for p, y in preds) / len(preds)
    ece = 0.0
    for bi in range(bins):
        lo, hi = bi / bins, (bi + 1) / bins
        bucket = [(p, y) for p, y in preds if lo <= p < hi or (bi == bins - 1 and p == 1.0)]
        if not bucket:
            continue
        mp = sum(p for p, _ in bucket) / len(bucket)
        my = sum(y for _, y in bucket) / len(bucket)
        ece += (len(bucket) / len(preds)) * abs(mp - my)
    return round(brier, 4), round(ece, 4)


def _eval_prob_threshold(cases: list[dict], cls, a: float, b: float, p_thr: float = 0.5) -> dict:
    s_hit = s_tot = i_hit = i_tot = 0
    for c in cases:
        eng = cls(threshold=-1e9)
        for e in c["events"]:
            from memengine.interface import Event
            eng.write(Event(e["id"], e["author"], e["text"], tuple(e["spheres"])))
        ranked = eng._score_events(c["task"])
        s = ranked[0][0] if ranked else 0.0
        z = max(-30.0, min(30.0, a * s + b))
        p = 1.0 / (1.0 + math.exp(-z))
        pred_id = ranked[0][1].id if (ranked and p >= p_thr) else None
        gold = set(c["acceptable"])
        if c["kind"] == "share":
            s_tot += 1
            if pred_id and pred_id in gold:
                s_hit += 1
        else:
            i_tot += 1
            if pred_id is None:
                i_hit += 1
    return {
        "recall": round(s_hit / s_tot, 3),
        "boundary": round(i_hit / i_tot, 3),
    }


def run_all() -> dict:
    dev = json.loads(Path("benchmarks/drafts/tier1_dev_v1.json").read_text())
    exp = json.loads(Path("benchmarks/drafts/tier1_expanded_v1.json").read_text())
    hard = json.loads(Path("benchmarks/drafts/tier1_hard_traps_v1.json").read_text())
    proc = json.loads(Path("benchmarks/drafts/procedural_scale_50.json").read_text())
    exp1600 = inject_distractors(exp, extra_tokens=1600, seed=20261222)

    out = {}
    for name, cls in (
        ("RawBM25", RawBM25),
        ("SizeAwareBM25", SizeAwareBM25),
        ("QueryCov", QueryCov),
        ("HybridCovMargin", HybridCovMargin),
    ):
        train = _extract_scores(dev, cls)
        a, b = _fit_platt(train)
        row = {"platt_params": {"a": round(a, 3), "b": round(b, 3)}, "eval_at_p0.5": {}}
        for dname, ds in (("dev_in_sample", dev), ("expanded_ood", exp), ("expanded_1600d_ood", exp1600), ("hard_traps_ood", hard), ("procedural_50_ood", proc)):
            samples = _extract_scores(ds, cls)
            brier, ece = _brier_and_ece(samples, a, b)
            perf = _eval_prob_threshold(ds, cls, a, b, p_thr=0.5)
            row["eval_at_p0.5"][dname] = {**perf, "brier": brier, "ece": ece}
        out[name] = row
    return out


def main() -> int:
    res = run_all()
    print(json.dumps(res, indent=2))
    Path("experiments/antigravity/out_exp_b2_cross_dataset.json").write_text(json.dumps(res, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
