# Role B — Astra Audit 01 Response (`review/fixtures`)

Status: **LOCAL REPAIRS APPLIED — awaiting future independent Astra review (NOT self-approved).**
Historical `out_exp_*.json` artifacts preserved untouched byte-for-byte.

| Finding | Status | Fix Applied | Evidence |
|---|---|---|---|
| **S1** (stale receipt certifies edited note) | Repaired in code | `exp_g4_sqlite_unified_engine.py`: removed `max(file_rev)` blind overlay; bound `note_sha256` on write; require exact `file_rev` + `note_sha256` match or fail closed to `UNCONFIRMED`. | `RoleBHardeningTests.test_s1_stale_receipt_never_certifies_edited_note` (covers rev bump + same-rev tamper across both `sync` & `rebuild`) |
| **S2** (scope starvation & pre-`LIMIT` filter) | Repaired (scope) | `exp_g4_sqlite_unified_engine.py`: pushed `filter_by_scope` predicate inside `cand_seeds` CTE *before* `LIMIT`. | `test_s2_pre_limit_scope_filter_prevents_starvation` (`32` wrong-scope notes no longer starve `z`) |
| **S6** (receipt filename/ID mismatch) | Repaired in code | `exp_g4_sqlite_unified_engine.py`: `_read_receipts_map()` and `sync_incremental()` reject `stem != note_id` and duplicate `note_id` loudly. | `test_s6_mismatched_receipt_filename_and_note_id_rejected` |
| **G5** (permutation/rename-dependent `SUPERSEDES` & loose dedup) | Repaired in code | `exp_d_evolution.py`: simultaneous direct `SUPERSEDES` retirement set (`sup_dropped`); `reconcile_duplicates()` keys on `(summary, applies_when, branch, evidence_hashes)`. | `test_g5_supersedes_chain_permutation_and_rename_invariant` (all 6 permutations × 2 opposing naming schemes) & `test_g5_reconcile_duplicates_respects_scope_and_branch` |
| **B1** (distractor IDs leak case `kind`) | Repaired in code | `benchmarks/tools/distractors.py`: replaced `f"{case['id']}_dist_{seq:03d}"` with opaque SHA-256 `dist_<hash>`. | `test_b1_distractors_do_not_leak_case_kind_in_ids` |
| **B3** (closed manifest + blind Tier 6 predictor) | Repaired in code | `benchmarks/tools/report.py`: added `build_closed_manifest()` writing `MANIFEST_v2.json` covering all Tier 1/2/3/5/6 packs & rationales (explicitly labeling `tier2_logs_heldout_v1` as `in_tree_unexposed_dev_split_NOT_external_heldout`). `exp_f_tier6_scorer.py`: added `_project_blind_case()` stripping labels/rationale/requirements before calling predictors. | `test_b3_blind_projection_strips_tier6_labels`, `test_b3_closed_manifest_covers_all_drafts` |
| **B5** (`rigor_utils` dedup & locking) | Repaired in code | `experiments/antigravity/rigor_utils.py`: advisory `fcntl.flock` + `fsync` + dedup on `(exp_id, config_sha256, dataset_hashes_sha256)`. | `test_b5_ledger_dedup_includes_dataset_hashes` |
| **H1** (hardcoded architecture scorecard) | Repaired via new executable comparator | Added `experiments/antigravity/exp_h2_blackbox_arch.py` executing real queries for all 5 architectures (historical `exp_h_architectures.py` preserved for regression). | `test_h1_blackbox_architectures_executable` |
| **W2** (`exp_b4` stale `assert` crash) | Repaired (non-crashing drift notice) | `exp_b4_slot_abstention.py`: replaced hard `assert` with explicit drift notice comparing constructor (`0.9`) vs OOF fit (`0.8`) honestly. | Code updated; full re-run deferred to future Astra audit |

## Remaining Items Requiring Future Independent Astra Review / Policy Decision
- `S2` remaining policy items: unified `retrieve_verified()` parity, atomic conflict-companion rendering in SQL path, full `depends_on` scope match across SQL & E.
- `W1` (`exp_c3` claim-level span grading vs turn-ID proxy), `W3` (strictly nested inner Platt/temperature refit in `exp_b3`), `W4` (operation-cost accounting & unseen graph template holdouts), `W5` (common-cause verifier failure model).
- `B2` (note ingestion refusal separated from abstention), `B6` (rendered-string byte/unit parity across controls).
- Re-review all fixes in `tests/test_review_hardening.py` independently — **not self-approved**.
