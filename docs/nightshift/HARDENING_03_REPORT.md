# Project Squirel — Hardening 03 Report
## Final Infrastructure and Contract Verification

**Mode:** Single-agent engineering verification (Codex Astra temporarily unavailable).  
**Branches (strictly separate, unmerged):**
- `Squirel` (`build/harness`): `41bcb87` -> **`53d5f87`**
- `Squirel-review` (`review/fixtures`): `408fb2e` -> `30c593c` -> `0a1e306` -> docs/mutation commit

**Approval status:** **NOT self-approved.** Formal phase gates remain pending independent Codex Astra review and human approval. Zero additional spend, zero model downloads, zero merges, zero remote pushes.

---

## 1. Executive Summary

Hardening 03 achieved four concrete verification milestones:

1. **1,000-scenario SQLite vs Markdown differential parity (`998/1,000`, `99.8%`)**:
   - Resolved the remaining `G2` conditional fallback discrepancy in `UnifiedSQLiteVaultEngine`, added dedicated verified delivery API `retrieve_verified()` (strictly separated from inspector `query()`), and eliminated SQLite's CTE nesting failure.
   - Differential testing against `Squirel@41bcb87` initially scored `760/1,000` (`240` mismatches) — and uncovered **two real production bugs in `Squirel`**: duplicate card emission (`["n0","n0","n1"]`) and `G3` omission of out-of-scope mandatory prerequisites into `deps_omitted` instead of withholding the bundle.
   - After fixing both in `Squirel@53d5f87`, parity jumped to **`998/1,000` (`0` non-`VERIFIED` leaks, `0` budget breaches, `0` duplicates, `242/242` tamper detection on both engines)**. The remaining `2/1,000` (`case=574`, `case=882`) are minimized and documented in [`SQLITE_PARITY_REPORT.md`](SQLITE_PARITY_REPORT.md).
2. **End-to-end contract enforcement audit & CLI wiring (`Squirel@53d5f87`)**:
   - Wired `S5` flags (`--record-retrieval`, `--requester`, `--revision`, `--require-issued`, `--expected-digest`) through `memengine/__main__.py` and `Vault.advice(..., require_issued=...)`.
   - Caught and fixed silent dropping of `--width` in `memengine/__main__.py`.
   - Caught and fixed `retrieval.py` duplicate-card + skipped-prerequisite leak (`delivered` separated from `attempted`) and `G3` out-of-scope prerequisite withholding.
3. **Mutation testing (`22/22` killed, `100.0%`, zero retained defects)**:
   - Tested 22 single-point semantic defects strictly in disposable `git archive` exports. Initial run killed `21/22` (`95.45%`), exposing one surviving mutant (`M20_sql_scope_match_bypass`). Added `test_subset_scope_excludes_partial_and_out_of_scope_notes` (`0a1e306`) and re-ran to **`22/22` killed**. Full details in [`MUTATION_TEST_REPORT.md`](MUTATION_TEST_REPORT.md).
4. **Architecture readiness assessment**:
   - Documented algorithms, I/O, empirical evidence, weaknesses, missing capabilities, replaceable interfaces, and competing algorithms across all five subsystems (NO next-gen implementation) in [`MEMORY_INTELLIGENCE_READINESS.md`](MEMORY_INTELLIGENCE_READINESS.md).

---

## 2. Test Counts (Before vs After)

| Repository (Branch) | Hardening 02 | Hardening 03 | Warnings |
|---|---:|---:|---|
| `Squirel` (`build/harness`) | `109 / 109` (`41bcb87`) | **`114 / 114`** (`53d5f87`, `-W error`) | `0` |
| `Squirel-review` (`review/fixtures`) | `88 / 88` (`408fb2e`) | **`93 / 93`** (`0a1e306`) | `0` |

*(Final `Squirel-review` count verified after adding `test_review_hardening_03.py` with 5 tests.)*

---

## 3. End-to-End Contract Enforcement Matrix

| Contract / Surface | Status | Guarantee vs Optional Diagnostic | Notes / Bypass Findings |
|---|---|---|---|
| `Vault.outcome(..., require_issued=True)` | Enforced when enabled | Opt-in flag on CLI (`--require-issued`) & API | Rejects unissued, wrong note, wrong requester, wrong revision, digest mismatch, and duplicates. Legacy `outcome()` without flag preserved for `eval/handoff.py` demo. |
| `Vault.advice(..., require_issued=True)` | Enforced when enabled | Opt-in flag on CLI (`--require-issued`) & API | Skips outcomes lacking matching issued retrieval, revision, requester, or note digest. Legacy `advice()` without flag remains an optional diagnostic. |
| `search/pull/push --record-retrieval --requester` | Enforced when enabled | CLI now persists `vault/retrievals/<id>.json` | Rejects `--record-retrieval` without `--requester`; binds exact revision, requester, channel, and card digests. |
| `Vault.receipt(..., expected_digest=...)` | Enforced when enabled | CLI now exposes `--expected-digest` | Rejects TOCTOU note edits before recording receipt. |
| `memengine/__main__.py` `--width` | Fixed (`53d5f87`) | Enforced | Previously parsed but silently omitted from `search()` call. |
| `search()` duplicate cards & skipped prereqs | Fixed (`53d5f87`) | **Always enforced** | Previously re-emitted `n0` in `["n0","n0","n1"]` and marked skipped bundles in `seen`. Now tracks `delivered` and `attempted` separately. |
| `search()` `G3` mandatory dep bundle | Fixed (`53d5f87`) | **Always enforced** | Previously omitted out-of-scope prerequisites into `deps_omitted` while delivering dependent note. Now withholds dependent bundle when any transitive prerequisite is outside `active`. |
| `search()` `B6` full serialized budget | Enforced | **Always enforced** | `count(candidate) <= budget` over full encoded JSON lines; verified `tokens == count(context)`. |
| `Vault.statuses()` & tamper invalidation | Enforced | **Always enforced** | Re-hashes Markdown bytes on every call; digest mismatch or late failing receipt revokes `VERIFIED`. |
| `Vault.lookup()` `S3` content & FTS5 parity | Enforced | **Always enforced** | Rejects stale digest, tampered derived `content`, or desynchronized FTS5 table. |
| `eval/controls.py::measure()` | Enforced | Production evaluation path | Strict ID/token recount, isolated backend per case, `ranking_trace` replay. |
| `eval/runner.py::evaluate()` | Legacy only | Documented test-double API | Does not apply `B2` error separation; production experiments use `eval/controls.py` or `benchmarks/tools/eval_contract_v2.py`. |
| `exp_b5_slot_abstention_v2.py` (`W2`) | Enforced | `promotion_blocked: true` | Preserves historical `0.9` vs recomputed OOF `0.8` drift; blocks promotion. |
| `exp_b6_nested_calibration.py` (`W3`) | Enforced | `DEVELOPMENT_ONLY` | `5/5` outer-label-flip invariance; no held-out claim. |
| `UnifiedSQLiteVaultEngine.retrieve_verified()` | Experimental | **Not merge-eligible** | Dedicated verified API distinct from inspector `query()`; `0` non-`VERIFIED` leaks in 1,000 scenarios. |

---

## 4. Deliverables

1. [`docs/nightshift/HARDENING_03_REPORT.md`](HARDENING_03_REPORT.md) (this report)
2. [`docs/nightshift/SQLITE_PARITY_REPORT.md`](SQLITE_PARITY_REPORT.md) (`998/1,000` parity, minimized counterexamples, `merge_eligible: false`)
3. [`docs/nightshift/MUTATION_TEST_REPORT.md`](MUTATION_TEST_REPORT.md) (`22/22` killed after fixing `M20` survivor)
4. [`docs/nightshift/MEMORY_INTELLIGENCE_READINESS.md`](MEMORY_INTELLIGENCE_READINESS.md) (5-subsystem technical readiness assessment)

Historical `out_exp_*.json` and `MANIFEST.json` artifacts were **preserved untouched**.

---

## 5. Commit Lineage (Hardening 03)

### `Squirel` (`build/harness`)
- `53d5f87` — `Hardening 03: fix duplicate cards, enforce G3 active deps, and wire S5 CLI flags` (`4` files, `+233/-15`)
- Prior baseline: `41bcb87` (Hardening 02), `9f9e555` (Hardening 01), `371a694` (Codex baseline)

### `Squirel-review` (`review/fixtures`)
- `30c593c` — `Hardening 03: SQLite retrieve_verified, G2 fallback CTE, and 1000-scenario parity (998/1000)`
- `0a1e306` — `Hardening 03: add subset scope regression test to kill M20 mutant`
- Final docs/results commit: this report set + `exp_m_mutation_testing.py` + `out_exp_m_mutation_testing.json`
- Prior baseline: `408fb2e` (Hardening 02), `3d95673` (Hardening 02 Role B), `8873434` / `1ee602e` (Hardening 01)

---

## 6. Changes Requiring Future Independent Astra Review

1. `Squirel/memengine/retrieval.py` (`53d5f87`): `delivered`/`attempted` split and `missing_prereqs` `G3` gate.
2. `Squirel/memengine/__main__.py` (`53d5f87`) & `memengine/vault.py` (`53d5f87`): CLI `S5` flags (`--record-retrieval`, `--requester`, `--revision`, `--require-issued`, `--expected-digest`), `--width` forwarding, and `Vault.advice(..., require_issued=...)`.
3. Owner/Astra semantic decision on **`case=574` / `case=882`**: when `n3` (`IMPROVES_ON n0`) replaces `n0`, should `n1` (`DEPENDS_ON n0`) still remain in `Graph.active()` and poison `n3` via `CONTRADICTS`?
4. Whether `outcome --require-issued` and `advice --require-issued` should become the *default* (breaking legacy `eval/handoff.py` line 34 until updated to pass `--record-retrieval`).
5. `Squirel-review/experiments/antigravity/exp_g4_sqlite_unified_engine.py`: `pre_rows` `broken_deps` CTE, `ctx_match_all`, and `retrieve_verified()`.
6. `Squirel-review/experiments/antigravity/exp_m_mutation_testing.py`: mutant selection validity and subsystem coverage.

---

## 7. Reproduction Commands

```bash
# 1. Production Markdown engine suite (clean tree, zero warnings)
cd /Users/harsha/Harsha/Code/squirrel/Squirel
python3 -W error -m unittest discover -s tests -q

# 2. Review/research suite (requires clean Squirel sibling tree)
cd /Users/harsha/Harsha/Code/squirrel/Squirel-review
python3 -m unittest discover -s tests -q

# 3. 1,000-scenario SQLite vs Markdown differential parity
python3 experiments/antigravity/exp_g5_sqlite_parity_1000.py --engine-ref 53d5f87

# 4. 22-mutant mutation testing (disposable git-archive exports only)
python3 experiments/antigravity/exp_m_mutation_testing.py --squirel-ref 53d5f87 --review-ref 0a1e306
```
