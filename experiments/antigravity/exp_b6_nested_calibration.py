"""W3 fix: Strictly nested outer/inner Platt + temperature calibration.

Zero outer-validation labels influence ANY inner Platt or temperature parameter.
Explicitly verifies invariance by perturbing every outer validation label and
asserting fitted outer parameters are BIT-IDENTICAL.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

from experiments.antigravity.exp_b2_cross_dataset import _brier_and_ece, _extract_scores, _fit_platt
from experiments.antigravity.exp_b_retrieval import SizeAwareBM25


def _fit_temperature(logits_y: list[tuple[float, int]], lr: float = 0.05, steps: int = 300) -> float:
    """Fit scalar temperature T > 0 on strictly inner OOF logits via log-loss GD."""
    log_t = 0.0  # T = exp(log_t)
    n = len(logits_y)
    if n == 0:
        return 1.0
    for _ in range(steps):
        t = math.exp(max(-3.0, min(3.0, log_t)))
        grad = 0.0
        for z, y in logits_y:
            scaled = max(-30.0, min(30.0, z / t))
            p = 1.0 / (1.0 + math.exp(-scaled))
            grad += (p - y) * (-z / t)
        log_t -= lr * (grad / n)
    return math.exp(max(-3.0, min(3.0, log_t)))


def _make_pair_folds(cases: list[dict], n_folds: int = 5) -> list[list[int]]:
    """Group consecutive share/isolate pairs together so no pair splits across folds."""
    n_pairs = len(cases) // 2
    folds: list[list[int]] = [[] for _ in range(n_folds)]
    for p in range(n_pairs):
        f = p % n_folds
        folds[f].extend([2 * p, 2 * p + 1])
    return folds


def _fit_outer_fold(samples: list[tuple[float, int]], inner_folds: list[list[int]]) -> tuple[float, float, float]:
    """Fit (a, b, T) strictly using ONLY the inner_folds indices (zero outer val access!)."""
    # 1. Inner-OOF logits: each inner fold j gets Platt fit ONLY on union(inner_folds \ {j})
    inner_logits: list[tuple[float, int]] = []
    all_inner_idx: list[int] = []
    for j in range(len(inner_folds)):
        val_j = inner_folds[j]
        trn_j = [samples[i] for jj, fl in enumerate(inner_folds) if jj != j for i in fl]
        aj, bj = _fit_platt(trn_j)
        for i in val_j:
            s, y = samples[i]
            inner_logits.append((aj * s + bj, y))
        all_inner_idx.extend(val_j)
    # 2. Temperature fit on strictly inner-OOF logits
    temp = _fit_temperature(inner_logits)
    # 3. Outer model (a, b) fit on full inner training set
    a, b = _fit_platt([samples[i] for i in all_inner_idx])
    return a, b, temp


def run_nested(cases: list[dict], *, cls=SizeAwareBM25, n_folds: int = 5) -> dict:
    samples = _extract_scores(cases, cls)
    folds = _make_pair_folds(cases, n_folds=n_folds)

    oof_preds: list[tuple[float, int]] = []
    oof_raw_platt: list[tuple[float, int]] = []
    params = []
    leak_checks_passed = 0

    for k in range(n_folds):
        val_k = folds[k]
        inner = [folds[j] for j in range(n_folds) if j != k]
        a, b, temp = _fit_outer_fold(samples, inner)

        # Invariance proof: flip EVERY label in outer val_k and refit -> MUST be bit-identical!
        perturbed = list(samples)
        for i in val_k:
            s, y = perturbed[i]
            perturbed[i] = (s, 1 - y)
        a2, b2, t2 = _fit_outer_fold(perturbed, inner)
        if (a, b, temp) == (a2, b2, t2):
            leak_checks_passed += 1

        params.append({"fold": k, "a": round(a, 5), "b": round(b, 5), "temp": round(temp, 5)})
        for i in val_k:
            s, y = samples[i]
            z = max(-30.0, min(30.0, a * s + b))
            zt = max(-30.0, min(30.0, z / temp))
            oof_raw_platt.append((1.0 / (1.0 + math.exp(-z)), y))
            oof_preds.append((1.0 / (1.0 + math.exp(-zt)), y))

    def _brier_ece_from_probs(probs_y: list[tuple[float, int]], bins: int = 5) -> dict:
        brier = sum((p - y) ** 2 for p, y in probs_y) / len(probs_y)
        ece = 0.0
        for bi in range(bins):
            lo, hi = bi / bins, (bi + 1) / bins
            bkt = [(p, y) for p, y in probs_y if lo <= p < hi or (bi == bins - 1 and p == 1.0)]
            if bkt:
                ece += (len(bkt) / len(probs_y)) * abs(sum(p for p, _ in bkt) / len(bkt) - sum(y for _, y in bkt) / len(bkt))
        return {"brier": round(brier, 4), "ece": round(ece, 4)}

    return {
        "status": "DEVELOPMENT_ONLY",
        "n_cases": len(cases),
        "n_folds": n_folds,
        "dataset_sha256": hashlib.sha256(json.dumps(cases, sort_keys=True).encode()).hexdigest()[:16],
        "outer_label_leak_invariance": f"{leak_checks_passed}/{n_folds}",
        "oof_platt": _brier_ece_from_probs(oof_raw_platt),
        "oof_nested_platt_temp": _brier_ece_from_probs(oof_preds),
        "fold_params": params,
    }


def main() -> int:
    exp = json.loads(Path("benchmarks/drafts/tier1_expanded_v2_opaque.json").read_text())
    res = run_nested(exp)
    print(json.dumps(res, indent=2))
    Path("experiments/antigravity/out_exp_b6_nested_calibration.json").write_text(json.dumps(res, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
