# Project Squirel — Hardening 01 Engineering Report (Role B + Role A)

- **Date:** `2026-12-22`
- **Mode:** Temporary single-agent engineering mode executing Role B (`review/fixtures`) then Role A (`build/harness`) sequentially against `Squirel-Astra-Audit-01/AUDIT.md`.
- **Branches kept strictly separate & unmerged:**
  - `Squirel-review` (`review/fixtures`): `ac7261d` → **`1ee602e`** (**82/82 tests passing**)
  - `Squirel` (`build/harness`): `371a694` → **`9f9e555`** (**97/97 tests passing, 0 warnings**)
- **Approval status:** **NOT self-approved.** Every fix below is queued for future independent Astra review. No formal phase gate advanced. `$0` incremental spend, zero model downloads, all historical experimental `out_exp_*.json` artifacts preserved untouched byte-for-byte.

> **Note:** `Squirel_Hardening_01.md` was not present on disk; Role B and Role A were derived directly from `Squirel-Astra-Audit-01/AUDIT.md` and `EVIDENCE.md`.

---

## 1. Role B Summary — `Squirel-review` (`review/fixtures` @ `1ee602e`)

Details in [ASTRA_AUDIT_RESPONSE.md](file:///Users/harsha/Harsha/Code/squirrel/Squirel-review/review/ASTRA_AUDIT_RESPONSE.md).

| Finding | Fix Applied | Verification |
|---|---|---|
| **S1** | `exp_g4_sqlite_unified_engine.py`: removed blind `max(file_rev)` overlay; bound `note_sha256` on receipt write; require exact `file_rev` + `note_sha256` match or fail closed to `UNCONFIRMED`. | `test_s1_stale_receipt_never_certifies_edited_note` (rev bump + same-rev tamper across both `sync` & `rebuild`) |
| **S2** | `exp_g4_sqlite_unified_engine.py`: pushed `filter_by_scope` inside `cand_seeds` CTE *before* `LIMIT`. | `test_s2_pre_limit_scope_filter_prevents_starvation` |
| **S6** | `exp_g4_sqlite_unified_engine.py`: reject `stem != note_id` and duplicate `note_id` in both `_read_receipts_map()` and `sync_incremental()`. | `test_s6_mismatched_receipt_filename_and_note_id_rejected` |
| **G5** | `exp_d_evolution.py`: simultaneous `sup_dropped` retirement set (permutation & rename invariant); `reconcile_duplicates()` keys on `(summary, applies_when, branch, evidence_hashes)`. | `test_g5_supersedes_chain_permutation_and_rename_invariant` (12/12), `test_g5_reconcile_duplicates_respects_scope_and_branch` |
| **B1** | `benchmarks/tools/distractors.py`: replaced `case['id']`-derived distractor IDs with opaque SHA-256 `dist_<hash>`. | `test_b1_distractors_do_not_leak_case_kind_in_ids` |
| **B3** | `benchmarks/tools/report.py`: added `build_closed_manifest()` writing `MANIFEST_v2.json` covering all Tier 1/2/3/5/6 packs & rationales (labeling `tier2_logs_heldout_v1` explicitly as `in_tree_unexposed_dev_split_NOT_external_heldout`). `exp_f_tier6_scorer.py`: added `_project_blind_case()`. | `test_b3_blind_projection_strips_tier6_labels`, `test_b3_closed_manifest_covers_all_drafts` |
| **B5** | `experiments/antigravity/rigor_utils.py`: advisory `fcntl.flock` + `fsync` + dedup on `(exp_id, config_sha256, dataset_hashes_sha256)`. | `test_b5_ledger_dedup_includes_dataset_hashes` |
| **H1** | Added executable black-box comparator `experiments/antigravity/exp_h2_blackbox_arch.py` (preserving historical `exp_h_architectures.py`). | `test_h1_blackbox_architectures_executable` |
| **W2** | `exp_b4_slot_abstention.py`: replaced stale `assert` crash with explicit drift notice (`0.9` constructor vs `0.8` OOF fit). | Code updated; full re-run queued for Astra |

Historical `benchmarks/drafts/MANIFEST.json` was restored untouched after generating `MANIFEST_v2.json`.

---

## 2. Role A Summary — `Squirel` (`build/harness` @ `9f9e555`)

Details in [role-a-hardening-01.md](file:///Users/harsha/Harsha/Code/squirrel/Squirel/docs/handoffs/role-a-hardening-01.md).

| Finding | Fix Applied | Verification |
|---|---|---|
| **M2** | `memengine/retrieval.py`: `_tag_set()` rejects bare `str`/`bytes`/`bytearray` and non-iterables; validates each tag with `text()`. | `test_m2_reject_string_conditions_and_spheres` |
| **S3** | `memengine/vault.py`: `lookup()` verifies exact `(id, digest, content)` equality on `notes` AND exact `(id, content)` parity on FTS5 `search`. | `test_s3_logical_content_tamper_and_fts_corruption_detected` |
| **S4** | `memengine/vault.py`: parent-directory `fsync` after `os.link()` and `os.replace()`; typed `ValueError` for orphan receipts/outcomes; optional `expected_digest` TOCTOU guard on `receipt()`. | `test_s4_orphan_receipt_and_outcome_typed_errors`, `test_s4_expected_digest_toctou_guard`, `test_s4_concurrent_same_key_writes_one_winner` |
| **G3** | `memengine/retrieval.py`: added `oversize_conflicts` and `deps_omitted` structured diagnostics on `search()`. | `test_g3_oversize_conflict_and_deps_omitted_diagnostics` |
| **B2** | `memengine/notes.py`: `_BENIGN_BEARER_PROSE` strips only unambiguous `(redact|strip|mask|remove) bearer prefix(es)/header(s)` before `SECRET` scan — `"Bearer example"`, JWTs, and `"redact Bearer sk_live_..."` remain blocked. | `test_b2_benign_bearer_prose_vs_real_credentials` |
| **C1** | `memengine/notes.py`: `compress()` clears `chosen = None` on `role == "failed"`. | `test_c1_late_failed_turn_invalidates_prior_resolution` |
| **Property & schema** | Added 50-trial randomized DAG permutation & bijective renaming invariance test + unsupported version / duplicate JSON / NUL tests. | `test_property_dag_permutation_and_rename_invariance`, `test_schema_version_and_malformed_front_matter` |

---

## 3. Cross-Branch Compatibility Experiments (Disposable `git archive` Exports)

Exported `Squirel@9f9e555` (`E`) and `Squirel-review@1ee602e` (`R`) into a disposable scratch directory (deleted after run; zero merges, zero cross-branch edits):

| Check | Result |
|---|---|
| `E` `eval.runner.validate()` on `R` opaque v2 packs + `procedural_scale_50.json` | **4/4 OK** (`20`, `56`, `24`, `50` cases) |
| `E` `Vault` ingestion of all `R` `tier1_hard_traps_v2_opaque.json` events (incl. `"redact bearer prefixes"`) | **`72/72` OK** (fixed `B2` refusal!) |
| `G5` parity (`E` `Graph.active` vs `R` `resolve_lineage`, 6 perms × 2 opposing naming schemes) | **`12/12` exact match** (`[newest]`) |
| `S1` parity (tampered note with stale receipt) | `E`: **`UNCONFIRMED`**, `R`: **`PROPOSED`** (**both non-`VERIFIED`**) |

---

## 4. Separate List of Changes Requiring Future Independent Astra Review

**In `Squirel-review` (`1ee602e`):**
- `experiments/antigravity/exp_g4_sqlite_unified_engine.py` (`S1`, `S2` scope pre-`LIMIT`, `S6`)
- `experiments/antigravity/exp_d_evolution.py` (`G5` simultaneous `SUPERSEDES` + scoped `reconcile_duplicates`)
- `experiments/antigravity/exp_f_tier6_scorer.py` (`B3` `_project_blind_case`)
- `experiments/antigravity/exp_b4_slot_abstention.py` (`W2` non-crashing drift notice — full rerun pending)
- `experiments/antigravity/exp_h2_blackbox_arch.py` (`H1` executable black-box architecture comparison)
- `experiments/antigravity/rigor_utils.py` (`B5` flock + dataset-hash dedup)
- `benchmarks/tools/distractors.py` (`B1` opaque distractor IDs) & `benchmarks/tools/report.py` (`B3` `MANIFEST_v2.json`)
- `tests/test_review_hardening.py`

**In `Squirel` (`9f9e555`):**
- `memengine/retrieval.py` (`M2` `_tag_set`, `G3` `oversize_conflicts` & `deps_omitted`)
- `memengine/vault.py` (`S3` derived content + FTS5 parity check, `S4` dir `fsync`, orphan `ValueError`, `expected_digest`)
- `memengine/notes.py` (`B2` `_BENIGN_BEARER_PROSE`, `C1` late `failed` invalidation)
- `tests/test_hardening_01.py`

**Deferred policy decisions still requiring Harsha + Astra:**
- `G2` fallback semantics (`upgrade` invalidated by retired `dep`: withhold vs restore `base`).
- `S5` binding outcomes to issued retrieval payloads/revisions.
- `W1` claim-level span retention grading (`exp_c3`), `W3` strictly nested inner calibration (`exp_b3`), `W4` op-cost accounting & unseen graph template holdouts, `W5` common-cause verifier failure suite.
- `S2` full `retrieve_verified()` parity & atomic conflict companions in the SQL prototype.
- `B6` rendered-string byte/token parity across all Tier 6 controls.
