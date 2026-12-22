"""W2 fix: Separately versioned SlotGatedHybrid calibration check (DEVELOPMENT_ONLY).

Preserves historical `exp_b4_slot_abstention.py` / `out_exp_b4_slot_abstention.json`
untouched while pinning code SHA-256, fold hashes, Python version, and reporting the
exact historical 0.9 vs recomputed 0.8 OOF threshold discrepancy cleanly.
"""
from __future__ import annotations

import hashlib
import json
import platform
from pathlib import Path

from experiments.antigravity.exp_b4_slot_abstention import (
    FROZEN_SLOT_THRESHOLD,
    SEED,
    SlotGatedHybrid,
    _eval_oof_expanded,
    _eval_tier1_nomem,
    build_category_stratified_folds,
)

GRID = [0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.2, 1.4]


def run() -> dict:
    exp_path = Path("benchmarks/drafts/tier1_expanded_v2_opaque.json")
    hard_path = Path("benchmarks/drafts/tier1_hard_traps_v2_opaque.json")
    src_path = Path("experiments/antigravity/exp_b4_slot_abstention.py")
    exp = json.loads(exp_path.read_text(encoding="utf-8"))
    hard = json.loads(hard_path.read_text(encoding="utf-8"))
    folds = build_category_stratified_folds(exp, n_folds=5, seed=SEED)
    fold_sha = hashlib.sha256(json.dumps(folds, sort_keys=True).encode()).hexdigest()[:16]
    oof = _eval_oof_expanded(exp, folds, SlotGatedHybrid, GRID)
    oof.pop("hit_vector", None)

    recomp_thr = oof["frozen_threshold_from_expanded"]
    # Evaluate BOTH historical 0.9 and recomputed OOF threshold explicitly
    eval_hist = _eval_tier1_nomem(hard, SlotGatedHybrid(threshold=FROZEN_SLOT_THRESHOLD))
    eval_hist.pop("hit_vector", None)
    eval_recomp = _eval_tier1_nomem(hard, SlotGatedHybrid(threshold=recomp_thr))
    eval_recomp.pop("hit_vector", None)

    return {
        "exp_id": "exp_b5_slot_abstention_v2",
        "status": "DEVELOPMENT_ONLY",
        "python": platform.python_version(),
        "b4_source_sha256": hashlib.sha256(src_path.read_bytes()).hexdigest()[:16],
        "exp_dataset_sha256": hashlib.sha256(exp_path.read_bytes()).hexdigest()[:16],
        "hard_dataset_sha256": hashlib.sha256(hard_path.read_bytes()).hexdigest()[:16],
        "fold_sha256": fold_sha,
        "historical_constructor_threshold": FROZEN_SLOT_THRESHOLD,
        "recomputed_oof_threshold": recomp_thr,
        "historical_drift_detected": (abs(FROZEN_SLOT_THRESHOLD - recomp_thr) >= 1e-9),
        "oof_summary": oof,
        "hard_traps_at_historical_0_9": eval_hist,
        "hard_traps_at_recomputed_oof": eval_recomp,
        "promotion_blocked": (abs(FROZEN_SLOT_THRESHOLD - recomp_thr) >= 1e-9),
    }


def main() -> int:
    res = run()
    print(json.dumps(res, indent=2))
    Path("experiments/antigravity/out_exp_b5_slot_abstention_v2.json").write_text(json.dumps(res, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
