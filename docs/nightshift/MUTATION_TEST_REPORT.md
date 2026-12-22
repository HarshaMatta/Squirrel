# Mutation Testing Report (Hardening 03)

**Runner:** `Squirel-review/experiments/antigravity/exp_m_mutation_testing.py`  
**Saved Output:** `Squirel-review/experiments/antigravity/out_exp_m_mutation_testing.json`  
**Targets:** `Squirel` (`build/harness` @ `53d5f87`) and `Squirel-review` (`review/fixtures` @ `0a1e306`, initial run `30c593c`).

> **Safety invariant:** Zero mutations were ever written to either working branch. Every mutant was applied to a fresh `git archive` export inside a disposable `TemporaryDirectory()`, verified to match its target snippet exactly once (`occurrences == 1`), tested, and immediately deleted.

---

## 1. Before & After Summary

| Run | `Squirel` Ref | `Squirel-review` Ref | Valid Mutants | Killed | Survived | Kill Rate | Elapsed |
|---|---|---|---:|---:|---:|---:|---:|
| Initial 22-mutant run | `53d5f87` | `30c593c` | `22` | `21` | `1` (`M20`) | `95.45%` | `33.030s` |
| After strengthening `M20` test | `53d5f87` | `0a1e306` | `22` | **`22`** | **`0`** | **`100.0%`** | `33.326s` |

### Surviving Mutant Found & Addressed

- **`M20_sql_scope_match_bypass`** (`experiments/antigravity/exp_g4_sqlite_unified_engine.py`, `en.ctx_match_all AS scope_match` -> `1 AS scope_match`):
  - **Initial result:** `SURVIVED` against `tests.test_review_hardening_03` (`30c593c`), because no unit test asserted that a note requiring `["c1", "c2"]` is excluded when `context={"c1"}` (partial overlap vs full subset).
  - **Fix (`0a1e306`):** Added `TestSQLiteRetrieveVerified03.test_subset_scope_excludes_partial_and_out_of_scope_notes` in `Squirel-review/tests/test_review_hardening_03.py`.
  - **Re-run result:** `KILLED` (`FAIL: test_subset_scope_excludes_partial_and_out_of_scope_notes`).

---

## 2. Kill Rates by Subsystem (Final Run: `0a1e306`)

| Subsystem | Killed | Survived | Invalid | Kill Rate |
|---|---:|---:|---:|---:|
| `applicability` | `1` | `0` | `0` | `100.0%` |
| `benchmark_b2` | `1` | `0` | `0` | `100.0%` |
| `budget_b6` | `1` | `0` | `0` | `100.0%` |
| `cli_contract` | `2` | `0` | `0` | `100.0%` |
| `context_g3` | `3` | `0` | `0` | `100.0%` |
| `evolution_g2` | `2` | `0` | `0` | `100.0%` |
| `evolution_g5` | `1` | `0` | `0` | `100.0%` |
| `graph_verification` | `1` | `0` | `0` | `100.0%` |
| `outcomes_s5` | `2` | `0` | `0` | `100.0%` |
| `retrieval` | `1` | `0` | `0` | `100.0%` |
| `sqlite_s1_g2` | `4` | `0` | `0` | `100.0%` |
| `storage_s3_s4` | `3` | `0` | `0` | `100.0%` |
| **Total** | **`22`** | **`0`** | **`0`** | **`100.0%`** |

---

## 3. Complete Mutant Table

| Mutant ID | Repo | File | Controlled Defect | Status | Killing Test |
|---|---|---|---|---|---|
| `M01_verification_gate` | `squirel` | `memengine/graph.py` | Remove `states[key] == "VERIFIED"` in `Graph.active()` | `KILLED` | `test_handoff` (`test_cli`) |
| `M02_g2_fallback_broken` | `squirel` | `memengine/graph.py` | Allow unusable `IMPROVES_ON` child to retire predecessor | `KILLED` | `test_paired_matrix` (`test_ablation`) |
| `M03_condition_scope` | `squirel` | `memengine/graph.py` | Ignore applicability conditions in `Graph.active()` | `KILLED` | `test_paired_matrix` (`test_ablation`) |
| `M04_supersedes_precedence` | `squirel` | `memengine/graph.py` | Disable `SUPERSEDES` permanent retirement | `KILLED` | `test_g2_property_matches_independent_lfp_spec` (`test_durability_02`) |
| `M05_dep_bundle_closure` | `squirel` | `memengine/graph.py` | Disable `DEPENDS_ON` closure in `mandatory_bundle()` | `KILLED` | `test_g3_prereq_ranked_first_with_oversize_conflict_does_not_leak_dependent` (`test_contract_enforcement_03`) |
| `M06_duplicate_card_filter` | `squirel` | `memengine/retrieval.py` | Re-introduce duplicate card emission (`missing = list(group)`) | `KILLED` | `test_no_duplicate_cards_when_prereq_ranked_before_dependent` (`test_contract_enforcement_03`) |
| `M07_g3_missing_prereqs` | `squirel` | `memengine/retrieval.py` | Disable `G3` withholding for out-of-scope prerequisites | `KILLED` | `test_g3_withholds_dependent_when_prereq_out_of_scope` (`test_contract_enforcement_03`) |
| `M08_g3_skipped_prereq_leak` | `squirel` | `memengine/retrieval.py` | Mark bundle delivered before cap check (exact premature `seen.update` bug) | `KILLED` | `test_g3_prereq_ranked_first_with_oversize_conflict_does_not_leak_dependent` (`test_contract_enforcement_03`) |
| `M09_b6_budget_overhead` | `squirel` | `memengine/retrieval.py` | Exclude JSON serialization overhead from `B6` budget check | `KILLED` | `test_g3_and_b6_mandatory_dep_bundle_atomic_and_full_budget` (`test_durability_02`) |
| `M10_s5_require_issued` | `squirel` | `memengine/vault.py` | Bypass `require_issued=True` in `Vault.outcome()` | `KILLED` | `test_cli_record_retrieval_and_require_issued_outcome_and_advice` (`test_contract_enforcement_03`) |
| `M11_s5_advice_require_issued` | `squirel` | `memengine/vault.py` | Bypass `require_issued=True` in `Vault.advice()` | `KILLED` | `test_cli_record_retrieval_and_require_issued_outcome_and_advice` (`test_contract_enforcement_03`) |
| `M12_s3_derived_content` | `squirel` | `memengine/vault.py` | Skip derived `content` comparison in `Vault.lookup()` | `KILLED` | `test_s3_logical_content_tamper_and_fts_corruption_detected` (`test_hardening_01`) |
| `M13_s3_fts_parity` | `squirel` | `memengine/vault.py` | Skip FTS5 parity comparison in `Vault.lookup()` | `KILLED` | `test_s3_logical_content_tamper_and_fts_corruption_detected` (`test_hardening_01`) |
| `M14_s4_expected_digest` | `squirel` | `memengine/vault.py` | Disable `expected_digest` TOCTOU guard in `Vault.receipt()` | `KILLED` | `test_cli_record_retrieval_and_require_issued_outcome_and_advice` (`test_contract_enforcement_03`) |
| `M15_b2_error_as_abstention` | `review` | `benchmarks/tools/eval_contract_v2.py` | Credit isolate exceptions as abstentions (`B2`) | `KILLED` | `test_b2_error_separation_never_credits_exceptions_as_abstention` (`test_review_hardening_02`) |
| `M16_s1_sqlite_note_sha256` | `review` | `exp_g4_sqlite_unified_engine.py` | Force `sha_matches = True` in `_apply_receipt_overlay` (`S1`) | `KILLED` | `test_s1_stale_receipt_never_certifies_edited_note` (`test_review_hardening`) |
| `M17_sql_retrieve_verified_leak` | `review` | `exp_g4_sqlite_unified_engine.py` | Remove `eff_status != "VERIFIED"` gate in `retrieve_verified()` | `KILLED` | `test_zero_proposed_or_unconfirmed_leakage` (`test_review_hardening_03`) |
| `M18_g5_simultaneous_supersedes` | `review` | `exp_d_evolution.py` | Mutate `dropped` in loop instead of simultaneous `sup_dropped` (`G5`) | `KILLED` | `test_g5_supersedes_chain_permutation_and_rename_invariant` (`test_review_hardening`) |
| `M19_sql_g2_broken_deps_omitted` | `review` | `exp_g4_sqlite_unified_engine.py` | Remove `broken_deps` exclusion from `improves_closure` (`G2`) | `KILLED` | `test_g2_fallback_unusable_upgrade_preserves_predecessor` (`test_review_hardening_03`) |
| `M20_sql_scope_match_bypass` | `review` | `exp_g4_sqlite_unified_engine.py` | Bypass exact subset `scope_match` in SQLite `query()` | `KILLED` | `test_subset_scope_excludes_partial_and_out_of_scope_notes` (`test_review_hardening_03`) |
| `M21_cli_width_dropped` | `squirel` | `memengine/__main__.py` | Silently drop CLI `--width` before `search()` | `KILLED` | `test_cli_width_is_forwarded_to_search` (`test_contract_enforcement_03`) |
| `M22_m2_str_tag_split` | `squirel` | `memengine/retrieval.py` | Allow bare `str`/`bytes` in `_tag_set()` (`M2`) | `KILLED` | `test_m2_reject_string_conditions_and_spheres` (`test_hardening_01`) |

---

## 4. Limitations

- Targeted hand-crafted mutation testing (22 high-value semantic mutants), **not** exhaustive AST mutation across every line of the codebase.
- `100%` kill rate on these 22 mutants demonstrates strong coverage of the audited correctness invariants; it does **not** prove the absence of untested defects (e.g., `case=574`/`case=882` triangle semantics, or untargeted error-handling paths).
- Note that `M01`–`M22` are self-authored against our own test suites and require independent Astra review.

## 5. Reproduction Command

```bash
cd /Users/harsha/Harsha/Code/squirrel/Squirel-review
python3 experiments/antigravity/exp_m_mutation_testing.py --squirel-ref 53d5f87 --review-ref 0a1e306
```
