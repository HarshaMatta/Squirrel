"""Track B3 (Wave 3 Milestone W3-4): RRF Magnitude-Gated Rescue,
Asymmetric Cost Calibration, and L1 vs L2 Downstream Efficiency.

Strictly uses opaque v2 datasets (`tier1_dev_v2_opaque.json`,
`tier1_expanded_v2_opaque.json`, `tier1_hard_traps_v2_opaque.json`),
`procedural_scale_50.json` (synthetic OOD), `tier6_composite_v1.json`, and
`tier2_logs_v1` without train/eval leakage.
"""
from __future__ import annotations

import copy
import json
import math
import random
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from benchmarks.tools.distractors import POOL, approx_ws_tokens, inject_distractors
from eval.runner import evaluate
from experiments.antigravity.exp_b_retrieval import (
    HybridCovMargin,
    QueryCov,
    RawBM25,
    SizeAwareBM25,
    _Base,
    _terms,
    best_f1_point,
    sweep_pareto,
)
from experiments.antigravity.exp_c_compression import (
    RE_COND,
    RE_EVIDENCE,
    RE_PIVOT,
    RE_REJECT,
    _lengthen_with_noise,
)
from experiments.antigravity.rigor_utils import (
    mean_std_ci,
    paired_bootstrap_diff,
    record_experiment,
    sha256_file,
    wilson_ci,
)
from memengine.interface import Event
from research.tokenizer import TOKENIZER_ID, count_tokens, tokenizer_fingerprint

DRAFTS_DIR = Path("benchmarks/drafts")
OUT_PATH = Path("experiments/antigravity/out_exp_b3_calibration_rrf_cost.json")

SEED = 20261222
COST_RATIOS = [0.1, 0.25, 0.5, 0.75, 0.9]
BUDGETS = [80, 140, 240, 400]
RRF_K = 5.0


# ---------------------------------------------------------------------------
# Experiment 1 Retrievers: RRF Raw vs Magnitude-Gated RRF vs Baselines
# ---------------------------------------------------------------------------

def _rrf_rank_events(bm_ranked: list[tuple[float, Event]], events: list[Event], task: str, k: float = RRF_K) -> list[tuple[float, Event]]:
    """Compute Reciprocal Rank Fusion of BM25 + QueryCoverage ranks."""
    q = set(_terms(task))
    if q:
        cov_list = sorted(
            ((len(q & set(_terms(e.text))) / len(q), e) for e in events),
            key=lambda x: (x[0], x[1].id),
            reverse=True,
        )
    else:
        cov_list = [(0.0, e) for e in sorted(events, key=lambda x: x.id, reverse=True)]
    bm_rank = {e.id: i + 1 for i, (_, e) in enumerate(bm_ranked)}
    cov_rank = {e.id: i + 1 for i, (_, e) in enumerate(cov_list)}
    fused = [
        (1.0 / (k + bm_rank[e.id]) + 1.0 / (k + cov_rank[e.id]), e)
        for e in events
    ]
    fused.sort(key=lambda x: (x[0], x[1].id), reverse=True)
    return fused


class RRF_Raw(_Base):
    """Reciprocal Rank Fusion of BM25 + QueryCoverage ranks (no magnitude gate)."""

    def _score_events(self, task: str) -> list[tuple[float, Event]]:
        if not self.events:
            return []
        bm_ranked = self._bm25(task)
        return _rrf_rank_events(bm_ranked, self.events, task, k=RRF_K)


class RRF_SizeAwareGate(_Base):
    """RRF (BM25 + QueryCoverage) ranking gated by SizeAwareBM25 magnitude."""

    def _score_events(self, task: str) -> list[tuple[float, Event]]:
        if not self.events:
            return []
        bm_ranked = self._bm25(task)
        bm_map = {e.id: s for s, e in bm_ranked}
        rrf_ranked = _rrf_rank_events(bm_ranked, self.events, task, k=RRF_K)
        top_ev = rrf_ranked[0][1]
        scale = math.log(1 + max(2, len(self.events)))
        gate_score = bm_map[top_ev.id] / scale
        return [(gate_score, top_ev)]


class RRF_CovMarginGate(_Base):
    """RRF (BM25 + QueryCoverage) ranking gated by HybridCovMargin confidence."""

    def _score_events(self, task: str) -> list[tuple[float, Event]]:
        q = set(_terms(task))
        if not q or not self.events:
            return []
        bm_ranked = self._bm25(task)
        bm_map = {e.id: s for s, e in bm_ranked}
        rrf_ranked = _rrf_rank_events(bm_ranked, self.events, task, k=RRF_K)
        top_ev = rrf_ranked[0][1]
        s_top = bm_map[top_ev.id]
        if s_top <= 0.0:
            return []
        others = [s for eid, s in bm_map.items() if eid != top_ev.id]
        s_other = max(others) if others else 0.0
        margin = max(0.0, (s_top - s_other) / (s_top + 1e-9))
        cov = len(q & set(_terms(top_ev.text))) / len(q)
        gate_score = cov * (0.5 + 0.5 * margin)
        return [(gate_score, top_ev)]


# ---------------------------------------------------------------------------
# Stratified 5-fold CV builder on tier1_expanded_v2_opaque
# ---------------------------------------------------------------------------

def _load_expanded_categories() -> dict[str, str]:
    rat = json.loads((DRAFTS_DIR / "tier1_expanded_v1_rationale.json").read_text(encoding="utf-8"))
    mapping: dict[str, str] = {}
    for p in rat["pairs"]:
        mapping[p["share_id"]] = p["category"]
        mapping[p["isolate_id"]] = p["category"]
    return mapping


def build_category_stratified_folds(
    cases: list[dict],
    n_folds: int = 5,
    seed: int = SEED,
) -> list[list[dict]]:
    """Group paired share/isolate cases by pair_id and stratify across folds by category."""
    cat_map = _load_expanded_categories()
    pairs_by_id: dict[str, list[dict]] = defaultdict(list)
    for c in cases:
        pair_id = c["id"].split("_")[0]
        pairs_by_id[pair_id].append(c)

    by_cat: dict[str, list[str]] = defaultdict(list)
    for pair_id, items in sorted(pairs_by_id.items()):
        cat = cat_map.get(items[0]["id"], "unknown")
        by_cat[cat].append(pair_id)

    rng = random.Random(seed)
    ordered_pairs: list[str] = []
    for cat in sorted(by_cat):
        pids = sorted(by_cat[cat])
        rng.shuffle(pids)
        ordered_pairs.extend(pids)

    folds: list[list[dict]] = [[] for _ in range(n_folds)]
    for idx, pid in enumerate(ordered_pairs):
        folds[idx % n_folds].extend(pairs_by_id[pid])
    return folds


def _eval_with_ci(cases: list[dict], cls, threshold: float) -> dict[str, Any]:
    r = evaluate(cases, cls(threshold))
    s_hits = int(r["share_recall"]["hits"])
    s_tot = int(r["share_recall"]["n"])
    i_hits = int(r["boundary_preservation"]["hits"])
    i_tot = int(r["boundary_preservation"]["n"])
    rec = s_hits / s_tot if s_tot else 0.0
    bnd = i_hits / i_tot if i_tot else 0.0
    f1 = (2.0 * rec * bnd / (rec + bnd)) if (rec + bnd) > 0 else 0.0
    return {
        "threshold": round(threshold, 4),
        "recall": wilson_ci(s_hits, s_tot),
        "boundary": wilson_ci(i_hits, i_tot),
        "balanced_f1": round(f1, 4),
    }


def _select_best_threshold(cases: list[dict], cls, grid: list[float]) -> float:
    best_score = (-1.0, -1.0, -1.0)
    best_t = grid[0]
    for t in grid:
        r = evaluate(cases, cls(t))
        rec = r["share_recall"]["rate"]
        bnd = r["boundary_preservation"]["rate"]
        f1 = (2.0 * rec * bnd / (rec + bnd)) if (rec + bnd) > 0 else 0.0
        key = (round(f1, 9), round(bnd, 9), round(rec, 9))
        if key > best_score:
            best_score = key
            best_t = t
    return best_t


def _pareto_from_grid(cases: list[dict], cls, grid: list[float]) -> list[dict[str, Any]]:
    pts = []
    for t in grid:
        r = evaluate(cases, cls(t))
        s_h, s_n = int(r["share_recall"]["hits"]), int(r["share_recall"]["n"])
        i_h, i_n = int(r["boundary_preservation"]["hits"]), int(r["boundary_preservation"]["n"])
        pts.append({
            "t": round(t, 4),
            "recall": round(s_h / s_n, 4),
            "boundary": round(i_h / i_n, 4),
            "recall_ci95": [wilson_ci(s_h, s_n)["ci_low"], wilson_ci(s_h, s_n)["ci_high"]],
            "boundary_ci95": [wilson_ci(i_h, i_n)["ci_low"], wilson_ci(i_h, i_n)["ci_high"]],
        })
    pareto = []
    for p in pts:
        if not any(
            (q["recall"] >= p["recall"] and q["boundary"] >= p["boundary"])
            and (q["recall"] > p["recall"] or q["boundary"] > p["boundary"])
            for q in pts
        ):
            pareto.append(p)
    seen = set()
    uniq = []
    for p in sorted(pareto, key=lambda x: (x["recall"], x["boundary"])):
        key = (p["recall"], p["boundary"])
        if key not in seen:
            seen.add(key)
            uniq.append(p)
    return uniq


def _compute_global_dominance(frontiers_by_method: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    all_pts = []
    for m, pts in frontiers_by_method.items():
        for p in pts:
            all_pts.append({"method": m, **p})
    nondom = []
    for p in all_pts:
        dominated = any(
            (q["recall"] >= p["recall"] and q["boundary"] >= p["boundary"])
            and (q["recall"] > p["recall"] or q["boundary"] > p["boundary"])
            for q in all_pts
        )
        if not dominated:
            nondom.append(p)
    by_method = Counter(p["method"] for p in nondom)
    return {
        "nondominated_frontier": sorted(nondom, key=lambda x: (x["recall"], x["boundary"], x["method"])),
        "nondominated_counts_by_method": dict(sorted(by_method.items())),
    }


def run_experiment_1(
    dev: list[dict],
    exp: list[dict],
    hard: list[dict],
    exp1600: list[dict],
    folds: list[list[dict]],
) -> dict[str, Any]:
    algos: list[tuple[str, Any, list[float]]] = [
        ("RRF_Raw", RRF_Raw, [0.15, 0.20, 0.24, 0.26, 0.28, 0.30, 0.32, 0.33, 0.34]),
        ("RRF_SizeAwareGate", RRF_SizeAwareGate, [0.2, 0.4, 0.6, 0.8, 1.0, 1.2, 1.4, 1.6, 1.8, 2.0, 2.5]),
        ("RRF_CovMarginGate", RRF_CovMarginGate, [0.05, 0.10, 0.15, 0.20, 0.25, 0.30, 0.35, 0.40, 0.50]),
        ("SizeAwareBM25", SizeAwareBM25, [0.2, 0.4, 0.6, 0.8, 1.0, 1.2, 1.4, 1.6, 1.8, 2.0, 2.5]),
        ("HybridCovMargin", HybridCovMargin, [0.05, 0.10, 0.15, 0.20, 0.25, 0.30, 0.35, 0.40, 0.50]),
    ]

    methods_out: dict[str, Any] = {}
    frontiers_exp: dict[str, list[dict[str, Any]]] = {}
    frontiers_dev: dict[str, list[dict[str, Any]]] = {}
    frontiers_hard: dict[str, list[dict[str, Any]]] = {}
    frontiers_1600: dict[str, list[dict[str, Any]]] = {}

    for name, cls, grid in algos:
        # 5-fold OOF threshold selection on expanded_v2_opaque
        oof_s_hit = oof_s_tot = oof_i_hit = oof_i_tot = 0
        fold_thresholds = []
        for k in range(len(folds)):
            val_cases = folds[k]
            train_cases = [c for j, f in enumerate(folds) if j != k for c in f]
            t_k = _select_best_threshold(train_cases, cls, grid)
            fold_thresholds.append(round(t_k, 4))
            r_val = evaluate(val_cases, cls(t_k))
            oof_s_hit += int(r_val["share_recall"]["hits"])
            oof_s_tot += int(r_val["share_recall"]["n"])
            oof_i_hit += int(r_val["boundary_preservation"]["hits"])
            oof_i_tot += int(r_val["boundary_preservation"]["n"])

        oof_rec = oof_s_hit / oof_s_tot
        oof_bnd = oof_i_hit / oof_i_tot
        oof_f1 = (2.0 * oof_rec * oof_bnd / (oof_rec + oof_bnd)) if (oof_rec + oof_bnd) > 0 else 0.0

        # Freeze single threshold on full expanded_v2_opaque ONLY for zero-tuning transfer
        frozen_t = _select_best_threshold(exp, cls, grid)
        transfer = {
            "dev_v2_opaque": _eval_with_ci(dev, cls, frozen_t),
            "hard_traps_v2_opaque": _eval_with_ci(hard, cls, frozen_t),
            "expanded_1600d": _eval_with_ci(exp1600, cls, frozen_t),
        }

        frontiers_exp[name] = _pareto_from_grid(exp, cls, grid)
        frontiers_dev[name] = _pareto_from_grid(dev, cls, grid)
        frontiers_hard[name] = _pareto_from_grid(hard, cls, grid)
        frontiers_1600[name] = _pareto_from_grid(exp1600, cls, grid)

        methods_out[name] = {
            "oof_expanded_v2_opaque": {
                "fold_thresholds": fold_thresholds,
                "recall": wilson_ci(oof_s_hit, oof_s_tot),
                "boundary": wilson_ci(oof_i_hit, oof_i_tot),
                "balanced_f1": round(oof_f1, 4),
            },
            "frozen_threshold_from_expanded": round(frozen_t, 4),
            "zero_tuning_transfer": transfer,
            "pareto_frontiers": {
                "expanded_v2_opaque": frontiers_exp[name],
                "dev_v2_opaque": frontiers_dev[name],
                "hard_traps_v2_opaque": frontiers_hard[name],
                "expanded_1600d": frontiers_1600[name],
            },
        }

    return {
        "rrf_k": RRF_K,
        "cv_folds": len(folds),
        "methods": methods_out,
        "pareto_dominance": {
            "expanded_v2_opaque": _compute_global_dominance(frontiers_exp),
            "dev_v2_opaque": _compute_global_dominance(frontiers_dev),
            "hard_traps_v2_opaque": _compute_global_dominance(frontiers_hard),
            "expanded_1600d": _compute_global_dominance(frontiers_1600),
        },
    }


# ---------------------------------------------------------------------------
# Experiment 2: Asymmetric Cost Calibration & Temperature Scaling
# ---------------------------------------------------------------------------

def _extract_case_scores(cases: list[dict], cls) -> list[dict[str, Any]]:
    rows = []
    for c in cases:
        eng = cls(threshold=-1e9)
        for e in c["events"]:
            eng.write(Event(e["id"], e["author"], e["text"], tuple(e["spheres"])))
        ranked = eng._score_events(c["task"])
        s = float(ranked[0][0]) if ranked else 0.0
        top_id = ranked[0][1].id if ranked else None
        gold = set(c["acceptable"])
        y = 1 if (c["kind"] == "share" and top_id is not None and top_id in gold) else 0
        rows.append({
            "case_id": c["id"],
            "kind": c["kind"],
            "score": s,
            "top_id": top_id,
            "gold": gold,
            "y": y,
        })
    return rows


def _sigmoid(z: float) -> float:
    zc = max(-30.0, min(30.0, z))
    return 1.0 / (1.0 + math.exp(-zc))


def _fit_platt(samples: list[tuple[float, int]], lr: float = 0.2, steps: int = 1500, l2: float = 0.01) -> tuple[float, float]:
    a, b = 1.0, -0.5
    n = len(samples)
    if n == 0:
        return a, b
    for _ in range(steps):
        ga = gb = 0.0
        for s, y in samples:
            p = _sigmoid(a * s + b)
            err = p - y
            ga += err * s
            gb += err
        a -= lr * (ga / n + l2 * a)
        b -= lr * (gb / n)
    return a, b


def _nll(logit_y_pairs: list[tuple[float, int]], temp: float) -> float:
    total = 0.0
    for z, y in logit_y_pairs:
        p = _sigmoid(z / temp)
        p = max(1e-12, min(1.0 - 1e-12, p))
        total += -math.log(p) if y == 1 else -math.log(1.0 - p)
    return total / max(1, len(logit_y_pairs))


def _fit_temperature(logit_y_pairs: list[tuple[float, int]]) -> float:
    """1D deterministic temperature search minimizing NLL on OOF logits."""
    best_t = 1.0
    best_loss = _nll(logit_y_pairs, 1.0)
    # Log-uniform grid from 0.25 to 5.0 (200 steps) + local refinement
    for i in range(201):
        t = 0.25 * ((5.0 / 0.25) ** (i / 200.0))
        loss = _nll(logit_y_pairs, t)
        if loss < best_loss:
            best_loss = loss
            best_t = t
    lo = max(0.15, best_t * 0.85)
    hi = min(6.0, best_t * 1.15)
    for i in range(101):
        t = lo + (hi - lo) * (i / 100.0)
        loss = _nll(logit_y_pairs, t)
        if loss < best_loss:
            best_loss = loss
            best_t = t
    return best_t


def _calibration_metrics(probs_and_y: list[tuple[float, int]], bins: int = 5) -> dict[str, float]:
    n = len(probs_and_y)
    brier = sum((p - y) ** 2 for p, y in probs_and_y) / n
    nll = sum(
        -math.log(max(1e-12, min(1.0 - 1e-12, p))) if y == 1 else -math.log(max(1e-12, min(1.0 - 1e-12, 1.0 - p)))
        for p, y in probs_and_y
    ) / n
    ece = 0.0
    for bi in range(bins):
        lo, hi = bi / bins, (bi + 1) / bins
        bucket = [(p, y) for p, y in probs_and_y if lo <= p < hi or (bi == bins - 1 and p == 1.0)]
        if not bucket:
            continue
        mp = sum(p for p, _ in bucket) / len(bucket)
        my = sum(y for _, y in bucket) / len(bucket)
        ece += (len(bucket) / n) * abs(mp - my)
    return {
        "brier": round(brier, 4),
        "ece": round(ece, 4),
        "nll": round(nll, 4),
    }


def _cost_eval(rows: list[dict[str, Any]], probs: list[float], ratios: list[float]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    n_total = len(rows)
    for r in ratios:
        p_star = r  # Bayes-optimal threshold p* = c/(b+c) = r
        s_hit = s_tot = i_hit = i_tot = 0
        fp = fn = 0
        for row, p in zip(rows, probs):
            pred_share = p >= p_star
            if row["kind"] == "share":
                s_tot += 1
                if pred_share and row["top_id"] is not None and row["top_id"] in row["gold"]:
                    s_hit += 1
                else:
                    fn += 1
            else:
                i_tot += 1
                if not pred_share:
                    i_hit += 1
                else:
                    fp += 1
        expected_cost = (r * fp + (1.0 - r) * fn) / n_total
        fp_rate = fp / i_tot if i_tot else 0.0
        fn_rate = fn / s_tot if s_tot else 0.0
        out[f"r={r}"] = {
            "p_star": r,
            "fp": fp,
            "fn": fn,
            "fp_rate": round(fp_rate, 4),
            "fn_rate": round(fn_rate, 4),
            "expected_cost": round(expected_cost, 4),
            "recall": wilson_ci(s_hit, s_tot),
            "boundary": wilson_ci(i_hit, i_tot),
        }
    return out


def run_experiment_2(
    dev: list[dict],
    exp: list[dict],
    hard: list[dict],
    exp1600: list[dict],
    proc: list[dict],
    folds: list[list[dict]],
) -> dict[str, Any]:
    models = [
        ("RawBM25", RawBM25),
        ("SizeAwareBM25", SizeAwareBM25),
        ("HybridCovMargin", HybridCovMargin),
        ("RRF_SizeAwareGate", RRF_SizeAwareGate),
        ("RRF_CovMarginGate", RRF_CovMarginGate),
    ]

    datasets = {
        "dev_v2_opaque": dev,
        "hard_traps_v2_opaque": hard,
        "expanded_1600d_stress": exp1600,
        "procedural_scale_50_ood": proc,
    }

    fold_case_ids = [{c["id"] for c in f} for f in folds]
    out_models: dict[str, Any] = {}

    for name, cls in models:
        exp_rows = _extract_case_scores(exp, cls)
        row_by_id = {r["case_id"]: r for r in exp_rows}

        # 5-fold Platt fit on expanded_v2_opaque
        fold_ab: list[tuple[float, float]] = []
        oof_logits_by_fold: list[list[tuple[str, float, int]]] = []
        for k in range(len(folds)):
            val_ids = fold_case_ids[k]
            train_samples = [(r["score"], r["y"]) for r in exp_rows if r["case_id"] not in val_ids]
            a_k, b_k = _fit_platt(train_samples)
            fold_ab.append((a_k, b_k))
            val_logits = []
            for c in folds[k]:
                r = row_by_id[c["id"]]
                val_logits.append((c["id"], a_k * r["score"] + b_k, r["y"]))
            oof_logits_by_fold.append(val_logits)

        # Nested OOF temperature T_k fit strictly on other 4 folds' OOF logits
        raw_prob_map: dict[str, float] = {}
        temp_prob_map: dict[str, float] = {}
        fold_temps: list[float] = []
        all_oof_logits: list[tuple[float, int]] = []
        for k in range(len(folds)):
            other_logits = [
                (z, y)
                for j, fl in enumerate(oof_logits_by_fold)
                if j != k
                for _, z, y in fl
            ]
            t_k = _fit_temperature(other_logits)
            fold_temps.append(round(t_k, 4))
            for cid, z, y in oof_logits_by_fold[k]:
                raw_prob_map[cid] = _sigmoid(z)
                temp_prob_map[cid] = _sigmoid(z / t_k)
                all_oof_logits.append((z, y))

        oof_raw_probs = [raw_prob_map[r["case_id"]] for r in exp_rows]
        oof_temp_probs = [temp_prob_map[r["case_id"]] for r in exp_rows]

        # Full expanded fit (n=56) + OOF-tuned T for zero-tuning transfer
        a_full, b_full = _fit_platt([(r["score"], r["y"]) for r in exp_rows])
        t_oof_full = _fit_temperature(all_oof_logits)

        eval_sets: dict[str, Any] = {
            "expanded_v2_opaque_oof": {
                "n": len(exp_rows),
                "raw_platt": {
                    **_calibration_metrics([(p, r["y"]) for p, r in zip(oof_raw_probs, exp_rows)]),
                    "by_cost_ratio": _cost_eval(exp_rows, oof_raw_probs, COST_RATIOS),
                },
                "temp_scaled_oof": {
                    **_calibration_metrics([(p, r["y"]) for p, r in zip(oof_temp_probs, exp_rows)]),
                    "by_cost_ratio": _cost_eval(exp_rows, oof_temp_probs, COST_RATIOS),
                },
            }
        }

        for dname, ds in datasets.items():
            d_rows = _extract_case_scores(ds, cls)
            d_raw_probs = [_sigmoid(a_full * r["score"] + b_full) for r in d_rows]
            d_temp_probs = [_sigmoid((a_full * r["score"] + b_full) / t_oof_full) for r in d_rows]
            eval_sets[dname] = {
                "n": len(d_rows),
                "raw_platt": {
                    **_calibration_metrics([(p, r["y"]) for p, r in zip(d_raw_probs, d_rows)]),
                    "by_cost_ratio": _cost_eval(d_rows, d_raw_probs, COST_RATIOS),
                },
                "temp_scaled_oof": {
                    **_calibration_metrics([(p, r["y"]) for p, r in zip(d_temp_probs, d_rows)]),
                    "by_cost_ratio": _cost_eval(d_rows, d_temp_probs, COST_RATIOS),
                },
            }

        out_models[name] = {
            "platt_full_expanded": {"a": round(a_full, 4), "b": round(b_full, 4)},
            "platt_fold_params": [{"a": round(a, 4), "b": round(b, 4)} for a, b in fold_ab],
            "temperature_oof_full": round(t_oof_full, 4),
            "temperature_nested_folds": fold_temps,
            "datasets": eval_sets,
        }

    return {
        "cost_ratios": COST_RATIOS,
        "calibration_train_dataset": "tier1_expanded_v2_opaque.json (n=56, 5-fold category-stratified OOF)",
        "statistical_power_note": {
            "dev_v2_opaque_n": len(dev),
            "dev_per_class_n": len(dev) // 2,
            "wilson_ci_10_of_10": wilson_ci(10, 10),
            "wilson_ci_8_of_10": wilson_ci(8, 10),
            "explanation": (
                "Fitting redundant 1D Platt (a, b) + temperature T on n=20 dev (10 share / 10 isolate) "
                "is avoided because 1D temperature T merely rescales (a/T, b/T) and n=10 per class has "
                "Wilson 95% CI widths of 28-45pp; calibration is fit on n=56 expanded_v2_opaque OOF instead."
            ),
        },
        "models": out_models,
    }


# ---------------------------------------------------------------------------
# Experiment 3: L1 (Card-Only) vs L2 (Full-Note) Downstream Efficiency
# ---------------------------------------------------------------------------

def _bm25_rank_docs(query: str, docs: list[tuple[str, str]]) -> list[tuple[float, str, str]]:
    toks = [_terms(txt) for _, txt in docs]
    n = len(toks)
    if n == 0:
        return []
    avgdl = sum(len(d) for d in toks) / n or 1.0
    df: Counter[str] = Counter()
    for d in toks:
        for t in set(d):
            df[t] += 1
    q = _terms(query)
    out: list[tuple[float, str, str]] = []
    for (did, txt), d in zip(docs, toks):
        tf = Counter(d)
        s = 0.0
        for t in q:
            if t in tf:
                idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
                s += idf * (tf[t] * 2.5) / (tf[t] + 1.5 * (0.25 + 0.75 * len(d) / avgdl))
        out.append((s, did, txt))
    out.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return out


def _make_l1_card(item_id: str, text: str) -> str:
    """Deterministic compact structured summary card: ID + tags + 1-line snippet."""
    tags: list[str] = []
    if RE_REJECT.search(text):
        tags.append("NEG")
    if RE_EVIDENCE.search(text):
        tags.append("VER")
    if RE_PIVOT.search(text):
        tags.append("PIV")
    if RE_COND.search(text):
        tags.append("COND")
    tag = "+".join(tags) if tags else "INF"

    norm = " ".join(text.split())
    if len(norm) <= 55:
        snippet = norm
    else:
        # Prefer clause containing condition/evidence markers if present past start
        clauses = [c.strip() for c in re.split(r"[.;]", norm) if c.strip()]
        picked = norm
        for cl in clauses:
            if RE_COND.search(cl) or RE_EVIDENCE.search(cl) or RE_PIVOT.search(cl):
                picked = cl
                break
        snippet = picked[:52].rstrip() + "..." if len(picked) > 55 else picked
    return f"{item_id}|{tag}:{snippet}"


def _augment_tier6_distractors(cases: list[dict], extra_tokens: int = 600, seed: int = SEED) -> list[dict]:
    rng = random.Random(seed)
    out = copy.deepcopy(cases)
    for c in out:
        added = 0
        seq = 1
        q_terms = _terms(c["query"])
        while added < extra_tokens:
            _, base_text = rng.choice(POOL)
            echo = f" Related archive note on {rng.choice(q_terms)} review." if q_terms and rng.random() < 0.30 else ""
            txt = f"{base_text}{echo} [ref-{seq:03d}]"
            c["notes"].append({"id": f"{c['id']}_dist_{seq:03d}", "text": txt})
            added += approx_ws_tokens(txt)
            seq += 1
    return out


def _eval_pack_budgets(
    pack_items: list[dict[str, Any]],
    budgets: list[int],
    *,
    min_score: float = 0.0,
    stop_on_overflow: bool = True,
) -> dict[str, Any]:
    """Evaluate L1_Card vs L2_FullNote across token budgets on a prepared pack."""
    out: dict[str, Any] = {}
    for budget in budgets:
        b_key = f"budget_{budget}"
        mode_results: dict[str, Any] = {}
        per_case_recalls: dict[str, list[float]] = {}
        per_case_tokens: dict[str, list[float]] = {}

        for mode in ("L1_Card", "L2_FullNote"):
            g_hits = g_tot = pred_tot = trunc_cases = total_tokens = 0
            cond_tok_hits = cond_tok_tot = 0
            rec_list: list[float] = []
            tok_list: list[float] = []

            for item in pack_items:
                gold: set[str] = item["gold"]
                scored: list[tuple[float, str, str]] = item["ranked"]
                gold_terms: set[str] = item["gold_terms"]

                packed_ids: list[str] = []
                cur_lines: list[str] = []
                truncated = False
                for score, did, txt in scored:
                    if score <= min_score:
                        continue
                    rendered = _make_l1_card(did, txt) if mode == "L1_Card" else f"[{did}] {txt}"
                    cand = "\n".join(cur_lines + [rendered])
                    if count_tokens(cand) <= budget:
                        cur_lines.append(rendered)
                        packed_ids.append(did)
                    else:
                        truncated = True
                        if stop_on_overflow:
                            break

                used_tok = count_tokens("\n".join(cur_lines)) if cur_lines else 0
                hits = len(set(packed_ids) & gold)
                g_hits += hits
                g_tot += len(gold)
                pred_tot += len(packed_ids)
                trunc_cases += int(truncated)
                total_tokens += used_tok

                if gold:
                    rec_list.append(hits / len(gold))
                tok_list.append(float(used_tok))

                packed_terms = set(_terms("\n".join(cur_lines)))
                cond_tok_hits += len(packed_terms & gold_terms)
                cond_tok_tot += len(gold_terms)

            per_case_recalls[mode] = rec_list
            per_case_tokens[mode] = tok_list

            mode_results[mode] = {
                "micro_recall": wilson_ci(g_hits, g_tot) if g_tot else None,
                "micro_precision": wilson_ci(g_hits, pred_tot) if pred_tot else {"hits": 0, "total": 0, "rate": 0.0, "ci_low": 0.0, "ci_high": 1.0},
                "macro_recall": mean_std_ci(rec_list),
                "truncation_rate": wilson_ci(trunc_cases, len(pack_items)),
                "total_tokens": total_tokens,
                "mean_tokens_per_case": mean_std_ci(tok_list),
                "tokens_per_gold_hit": round(total_tokens / g_hits, 2) if g_hits else None,
                "gold_term_retention": round(cond_tok_hits / cond_tok_tot, 4) if cond_tok_tot else None,
            }

        mode_results["paired_delta_L1_minus_L2"] = {
            "recall_diff": paired_bootstrap_diff(per_case_recalls["L1_Card"], per_case_recalls["L2_FullNote"]),
            "tokens_diff": paired_bootstrap_diff(per_case_tokens["L1_Card"], per_case_tokens["L2_FullNote"]),
        }
        out[b_key] = mode_results
    return out


def run_experiment_3(
    size_aware_threshold: float,
    size_aware_platt_ab: tuple[float, float] | None = None,
) -> dict[str, Any]:
    # (a) tier6_composite_v2_opaque (n=30, primary) + tier6_composite_v1 (reference)
    t6_v2_raw = json.loads((DRAFTS_DIR / "tier6_composite_v2_opaque.json").read_text(encoding="utf-8"))["cases"]
    t6_v2_aug = _augment_tier6_distractors(t6_v2_raw, extra_tokens=600, seed=SEED)
    t6_v1_raw = json.loads((DRAFTS_DIR / "tier6_composite_v1.json").read_text(encoding="utf-8"))["cases"]
    t6_v1_aug = _augment_tier6_distractors(t6_v1_raw, extra_tokens=600, seed=SEED)

    # Binding multi-note gate derived from expanded_v2_opaque Platt calibration at p*=0.15
    if size_aware_platt_ab is None:
        exp_cases = json.loads((DRAFTS_DIR / "tier1_expanded_v2_opaque.json").read_text(encoding="utf-8"))
        exp_rows = _extract_case_scores(exp_cases, SizeAwareBM25)
        a_sa, b_sa = _fit_platt([(r["score"], r["y"]) for r in exp_rows])
    else:
        a_sa, b_sa = size_aware_platt_ab
    platt_p15_threshold = (math.log(0.15 / 0.85) - b_sa) / a_sa

    def _prep_t6(cases: list[dict], scale_by_n: bool = False) -> list[dict[str, Any]]:
        prepared = []
        for c in cases:
            gold = set(c.get("require_all", []) or c.get("require_any", []) or c.get("require_ordered", []))
            docs = [(n["id"], n["text"]) for n in c["notes"]]
            ranked = _bm25_rank_docs(c["query"], docs)
            if scale_by_n:
                scale = math.log(1 + max(2, len(docs)))
                ranked = [(s / scale, did, txt) for s, did, txt in ranked]
            gold_terms = set()
            for n in c["notes"]:
                if n["id"] in gold:
                    gold_terms.update(_terms(n["text"]))
            prepared.append({"id": c["id"], "gold": gold, "ranked": ranked, "gold_terms": gold_terms})
        return prepared

    # (b) tier2_logs_v1 turn retrieval (30-36t clean + 75t noisy)
    t2_dir = DRAFTS_DIR / "tier2_logs_v1"
    t2_clean_pairs = []
    t2_noisy_pairs = []
    for i, p in enumerate(sorted((t2_dir / "inputs").glob("*.json"))):
        inp = json.loads(p.read_text(encoding="utf-8"))
        ann = json.loads((t2_dir / "annotations" / p.name).read_text(encoding="utf-8"))
        t2_clean_pairs.append((inp, ann))
        t2_noisy_pairs.append(_lengthen_with_noise(inp, ann, target_turns=75, seed=500 + i))

    def _prep_t2(pairs: list[tuple[dict, dict]]) -> list[dict[str, Any]]:
        prepared = []
        for inp, ann in pairs:
            query = inp["turns"][0]["text"]
            cf_turns = {t for cf in ann["critical_facts"] for t in cf["source_turns"]}
            cd_turns = {t for cd in ann["applicability_conditions"] for t in cd["source_turns"]}
            gold_nums = cf_turns | cd_turns | {ann["pivot_turn"], ann["evidence"]["turn"]}
            gold = {f"t{x}" for x in gold_nums}
            docs = [(f"t{t['turn']}", t["text"]) for t in inp["turns"][1:]]
            ranked_bm = _bm25_rank_docs(query, docs)
            # Combine query BM25 + structural turn-salience cue (pivot/evidence/condition)
            scored = []
            for s, did, txt in ranked_bm:
                cue = 0.0
                if RE_PIVOT.search(txt) or RE_EVIDENCE.search(txt):
                    cue += 1.0
                if RE_COND.search(txt):
                    cue += 0.5
                scored.append((s + cue, did, txt))
            scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
            gold_terms = set()
            for t in inp["turns"]:
                if f"t{t['turn']}" in gold:
                    gold_terms.update(_terms(t["text"]))
            prepared.append({"id": inp["log_id"], "gold": gold, "ranked": scored, "gold_terms": gold_terms})
        return prepared

    return {
        "tokenizer_id": TOKENIZER_ID,
        "tokenizer_fingerprint": tokenizer_fingerprint(),
        "budgets": BUDGETS,
        "gate_thresholds": {
            "binding_platt_p15_from_expanded": round(platt_p15_threshold, 4),
            "overstrict_single_note_f1_from_expanded": round(size_aware_threshold, 4),
        },
        "packs": {
            "tier6_composite_v2_opaque_clean": _eval_pack_budgets(_prep_t6(t6_v2_raw), BUDGETS, min_score=0.0, stop_on_overflow=False),
            "tier6_composite_v2_opaque_600d_unfiltered": _eval_pack_budgets(_prep_t6(t6_v2_aug), BUDGETS, min_score=0.0, stop_on_overflow=True),
            "tier6_composite_v2_opaque_600d_platt_p15_gated": _eval_pack_budgets(
                _prep_t6(t6_v2_aug, scale_by_n=True),
                BUDGETS,
                min_score=platt_p15_threshold,
                stop_on_overflow=True,
            ),
            "tier6_composite_v2_opaque_600d_overstrict_f1_gated": _eval_pack_budgets(
                _prep_t6(t6_v2_aug, scale_by_n=True),
                BUDGETS,
                min_score=size_aware_threshold,
                stop_on_overflow=True,
            ),
            "tier6_composite_v1_600d_unfiltered": _eval_pack_budgets(_prep_t6(t6_v1_aug), BUDGETS, min_score=0.0, stop_on_overflow=True),
            "tier2_logs_v1_clean_30_36t": _eval_pack_budgets(_prep_t2(t2_clean_pairs), BUDGETS, min_score=0.0, stop_on_overflow=False),
            "tier2_logs_v1_noisy_75t": _eval_pack_budgets(_prep_t2(t2_noisy_pairs), BUDGETS, min_score=0.0, stop_on_overflow=False),
        },
    }


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------

def run_all() -> dict[str, Any]:
    dev = json.loads((DRAFTS_DIR / "tier1_dev_v2_opaque.json").read_text(encoding="utf-8"))
    exp = json.loads((DRAFTS_DIR / "tier1_expanded_v2_opaque.json").read_text(encoding="utf-8"))
    hard = json.loads((DRAFTS_DIR / "tier1_hard_traps_v2_opaque.json").read_text(encoding="utf-8"))
    proc = json.loads((DRAFTS_DIR / "procedural_scale_50.json").read_text(encoding="utf-8"))
    exp1600 = inject_distractors(exp, extra_tokens=1600, seed=SEED)

    folds = build_category_stratified_folds(exp, n_folds=5, seed=SEED)

    exp1 = run_experiment_1(dev, exp, hard, exp1600, folds)
    exp2 = run_experiment_2(dev, exp, hard, exp1600, proc, folds)
    size_aware_thr = exp1["methods"]["SizeAwareBM25"]["frozen_threshold_from_expanded"]
    sa_platt = exp2["models"]["SizeAwareBM25"]["platt_full_expanded"]
    exp3 = run_experiment_3(
        size_aware_threshold=size_aware_thr,
        size_aware_platt_ab=(sa_platt["a"], sa_platt["b"]),
    )

    return {
        "seed": SEED,
        "tokenizer_id": TOKENIZER_ID,
        "datasets_used": {
            "tier1_dev_v2_opaque": len(dev),
            "tier1_expanded_v2_opaque": len(exp),
            "tier1_hard_traps_v2_opaque": len(hard),
            "procedural_scale_50": len(proc),
            "tier6_composite_v2_opaque": 30,
            "tier6_composite_v1": 10,
            "tier2_logs_v1": 8,
        },
        "experiment_1_rrf_magnitude_gate": exp1,
        "experiment_2_asymmetric_cost_calibration": exp2,
        "experiment_3_l1_vs_l2_efficiency": exp3,
    }


def _dataset_hashes() -> dict[str, str]:
    files = [
        "tier1_dev_v2_opaque.json",
        "tier1_expanded_v2_opaque.json",
        "tier1_hard_traps_v2_opaque.json",
        "procedural_scale_50.json",
        "tier1_expanded_v1_rationale.json",
        "tier6_composite_v2_opaque.json",
        "tier6_composite_v1.json",
    ]
    hashes = {f: sha256_file(DRAFTS_DIR / f) for f in files}
    for p in sorted((DRAFTS_DIR / "tier2_logs_v1" / "inputs").glob("*.json")):
        hashes[f"tier2_logs_v1/inputs/{p.name}"] = sha256_file(p)
    for p in sorted((DRAFTS_DIR / "tier2_logs_v1" / "annotations").glob("*.json")):
        hashes[f"tier2_logs_v1/annotations/{p.name}"] = sha256_file(p)
    return hashes


def main() -> int:
    res = run_all()
    config = {
        "seed": SEED,
        "rrf_k": RRF_K,
        "cv_folds": 5,
        "cv_stratification": "pair_grouped_category_stratified",
        "cost_ratios": COST_RATIOS,
        "budgets": BUDGETS,
        "tokenizer_id": TOKENIZER_ID,
        "distractor_extra_tokens_t1": 1600,
        "distractor_extra_tokens_t6": 600,
    }

    e1_m = res["experiment_1_rrf_magnitude_gate"]["methods"]
    e2_m = res["experiment_2_asymmetric_cost_calibration"]["models"]
    e3_t2n = res["experiment_3_l1_vs_l2_efficiency"]["packs"]["tier2_logs_v1_noisy_75t"]

    summary = (
        f"Exp1 OOF F1: RRF_Raw={e1_m['RRF_Raw']['oof_expanded_v2_opaque']['balanced_f1']}, "
        f"RRF_SizeAwareGate={e1_m['RRF_SizeAwareGate']['oof_expanded_v2_opaque']['balanced_f1']}, "
        f"RRF_CovMarginGate={e1_m['RRF_CovMarginGate']['oof_expanded_v2_opaque']['balanced_f1']}, "
        f"SizeAwareBM25={e1_m['SizeAwareBM25']['oof_expanded_v2_opaque']['balanced_f1']}, "
        f"HybridCovMargin={e1_m['HybridCovMargin']['oof_expanded_v2_opaque']['balanced_f1']}. "
        f"Exp2 SizeAwareBM25 OOF Brier raw/temp="
        f"{e2_m['SizeAwareBM25']['datasets']['expanded_v2_opaque_oof']['raw_platt']['brier']}/"
        f"{e2_m['SizeAwareBM25']['datasets']['expanded_v2_opaque_oof']['temp_scaled_oof']['brier']}. "
        f"Exp3 Tier2-75t B=140 L1 vs L2 recall="
        f"{e3_t2n['budget_140']['L1_Card']['micro_recall']['rate']} vs "
        f"{e3_t2n['budget_140']['L2_FullNote']['micro_recall']['rate']}."
    )

    record = record_experiment(
        exp_id="exp_b3_calibration_rrf_cost",
        track="B3",
        script="experiments/antigravity/exp_b3_calibration_rrf_cost.py",
        config=config,
        dataset_hashes=_dataset_hashes(),
        metrics=res,
        summary=summary,
        repro_cmd="python3 -m experiments.antigravity.exp_b3_calibration_rrf_cost",
        out_path=OUT_PATH,
        ledger_path=None,
    )
    print(summary)
    print(f"Wrote {OUT_PATH} (config_sha256={record['config_sha256'][:12]})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
