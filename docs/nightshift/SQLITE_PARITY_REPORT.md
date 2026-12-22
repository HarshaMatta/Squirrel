# SQLite Behavioral Parity Report (Hardening 03)

**Status:** Experimental — **NOT eligible for merge** into `Squirel` (`build/harness`).  
**Authoritative Engine:** `Squirel` Markdown vault (`build/harness` @ `53d5f87`, previously `41bcb87`).  
**Experimental Engine:** `Squirel-review/experiments/antigravity/exp_g4_sqlite_unified_engine.py` (`UnifiedSQLiteVaultEngine.retrieve_verified()`, SQLite `3.54.1`).  
**Differential Suite:** `Squirel-review/experiments/antigravity/exp_g5_sqlite_parity_1000.py` -> `out_exp_g5_sqlite_parity_1000.json`.

> **Owner Decision S2:** The Markdown engine remains authoritative. The experimental SQLite engine is retained strictly as an isolated research prototype until parity, independent audit, and future merge approval are complete.

---

## 1. Summary of Changes Made

1. **`G2` conditional fallback in SQLite CTE (`exp_g4_sqlite_unified_engine.py`)**:
   - Extracted `step12 + broken_deps` recursive CTE into a standalone `pre_rows` query and passed `broken_json` via `json_each(?)` into `query()`'s `lineage_sql`, eliminating SQLite's `VIEWs and/or subqueries nested too deep` error.
   - Replaced overlap-based scope checks (`ctx_match_improves` / `ctx_match_supersedes`) inside `query()` with exact subset semantics (`ctx_match_all`: every tag in `applies_when` except `'all'` must appear in `context`).
   - Simplified `improves_closure` and `step3_dropped` so only usable (`VERIFIED`, in-scope, non-retired, dependency-intact) `IMPROVES_ON` descendants retire their ancestors, matching `Graph.active()`'s replacement preference semantics.
   - Verified `exp_g4`'s own lineage equivalence suite remained **`67/67` (`all_equivalent: true`)**.
2. **Dedicated verified delivery API (`UnifiedSQLiteVaultEngine.retrieve_verified()`)**:
   - Explicitly separated verified context delivery (`retrieve_verified()`) from the unrestricted diagnostic inspector (`query()`).
   - Hard post-CTE gate guarantees `PROPOSED`, `UNCONFIRMED`, and `ROLLED_BACK` notes never enter returned cards.
   - Atomic `DEPENDS_ON` + `CONTRADICTS` closure over eligible verified notes only, with full serialized JSON budget enforcement (`count_tokens(candidate_ctx) <= budget`).
   - Fixed duplicate card emission when a prerequisite ranks before its dependent (`delivered` tracked separately from `attempted`, matching `Squirel`'s fix).
3. **Production Markdown bugs uncovered by differential testing and fixed in `Squirel` (`53d5f87`)**:
   - **Duplicate card emission (`memengine/retrieval.py`)**: Against `Squirel@41bcb87`, when `n0` ranked before `n1` (`DEPENDS_ON n0`), `search()` emitted `["n0", "n0", "n1"]`, double-charged context tokens and 3-card-cap slots, and broke `issue_retrieval()` (which rejects duplicate IDs). Fixed by tracking `delivered` separately from `attempted` and emitting only undelivered bundle members.
   - **`G3` out-of-scope prerequisite omission (`memengine/retrieval.py`)**: Against `Squirel@41bcb87`, when `n4` (unconditional) had `DEPENDS_ON n0` (`conditions=['c1','c3']`) and `ctx=[]`, `E` delivered `["n4"]` without `n0` and placed `n0` in `deps_omitted` (violating `G3`: diagnostics alone are insufficient). Fixed by checking the transitive `graph.requires` closure against `active` and withholding dependent bundles when any prerequisite is outside `active`.

---

## 2. 1,000-Scenario Differential Parity Progression

Both runs use fixed seed `20260303`, `n_cases=1000`, randomized 3–8 node acyclic DAGs, mixed `VERIFIED`/`PROPOSED`/`UNCONFIRMED` statuses, `pull`/`push` channels, and budgets `{120, 200, 400}`.

| Metric | vs `Squirel@41bcb87` (before `E` fixes) | vs `Squirel@53d5f87` (after `E` fixes) |
|---|---:|---:|
| Exact card-ID matches | `760 / 1,000` (`76.0%`) | **`998 / 1,000` (`99.8%`)** |
| Mismatch count | `240` | **`2`** |
| `sql_missing_cards` | `169` | `0` |
| `sql_extra_cards` | `31` | `1` |
| `symmetric_diff` | `40` | `1` |
| Non-`VERIFIED` leaks in SQLite | `0` | **`0`** |
| Budget breaches in SQLite | `0` | **`0`** |
| Duplicate cards in SQLite | `0` | **`0`** |
| Tampered receipt detected (`E`) | `242 / 242` | **`242 / 242`** |
| Tampered receipt detected (`R_sql`) | `242 / 242` | **`242 / 242`** |
| Duplicate write rejected (`E`) | `134 / 134` | **`134 / 134`** |
| Elapsed time | `14.579s` | `14.398s` |

### Category Coverage (`seed=20260303`, 1,000 cases)

| Category | Count |
|---|---:|
| Conditional `IMPROVES_ON` edges | `1,360` |
| `SUPERSEDES` edges / chains | `177` |
| Missing/unverified `DEPENDS_ON` edges | `431` |
| `G2` fallback structures | `465` |
| Invalidated / tampered receipts | `242` |
| `CONTRADICTS` edges | `593` |
| `SUPERSEDES` scope mismatches encountered | `762` |
| Incremental updates (`sync_incremental()`) | `253` |
| Duplicate write attempts | `134` |
| Mid-scenario index reconstructions (`index.sqlite` deleted + rebuilt) | `195` |
| `pull` / `push` channel split | `813` / `187` |

---

## 3. Minimized Counterexamples

### Resolved During Hardening 03 (Found by `exp_g5`)

1. **Case 14 / 19 — Duplicate card in `E@41bcb87`**:
   - `n0` (`VERIFIED`, `cond=[]`), `n2` (`VERIFIED`, `cond=[]`, `DEPENDS_ON n0`), query `"guidance gamma"`.
   - `E@41bcb87`: `["n0", "n0", "n2"]` | `R_sql`: `["n0", "n2"]`.
   - Fixed in `Squirel@53d5f87`.
2. **Cases 21, 25, 31 — Out-of-scope mandatory prerequisite omitted in `E@41bcb87`**:
   - `n0` (`VERIFIED`, `cond=['c1','c3']`), `n4` (`VERIFIED`, `cond=[]`, `DEPENDS_ON n0`), `ctx=[]`.
   - `E@41bcb87`: `["n4"]` (`deps_omitted={"n4":["n0"]}`) | `R_sql`: `[]`.
   - Fixed in `Squirel@53d5f87`.
3. **Case 40 (early probe) — Conditional `IMPROVES_ON` child vs `'all'` ancestor in SQLite**:
   - Fixed via `ctx_match_all` + simplified `step3_dropped` in `exp_g4_sqlite_unified_engine.py`. Covered by `tests/test_review_hardening_03.py`.
4. **Case 49 (early probe) — Duplicate card in `R_sql.retrieve_verified()`**:
   - Fixed via `ordered = [mid for mid in sorted(bundle) if mid not in delivered]`. Covered by `tests/test_review_hardening_03.py`.

### Remaining Unresolved Semantic Divergence (`2 / 1,000`)

Both remaining mismatches (`case=574` and `case=882`) share the **exact same minimized 3-node topology**:

- **`case=574`** (`ctx=["c1", "c3"]`, `query="guidance alpha"`, `budget=400`, `channel="pull"`):
  - `n0` (`VERIFIED`, `cond=[]`)
  - `n1` (`VERIFIED`, `cond=[]`, `DEPENDS_ON n0`)
  - `n3` (`VERIFIED`, `cond=["c3"]`, `IMPROVES_ON n0`, `CONTRADICTS n1`)
  - **`E@53d5f87`**: `[]` | **`R_sql`**: `["n3"]`
- **`case=882`** (`ctx=["c1"]`, `query="guidance alpha"`, `budget=120`, `channel="pull"`):
  - `n0` (`VERIFIED`, `cond=["c3"]`)
  - `n1` (`VERIFIED`, `cond=[]`, `DEPENDS_ON n0`)
  - `n2` (`VERIFIED`, `cond=["c1"]`, `IMPROVES_ON n0`, `CONTRADICTS n1`)
  - **`E@53d5f87`**: `[]` | **`R_sql`**: `["n2"]`

**Root cause:** `n3`/`n2` replaces `n0` via `IMPROVES_ON`, removing `n0` from `active`. `n1` still has `DEPENDS_ON n0`:
- `E` keeps `n1` in `Graph.active()` (because `n0` is in `deps_ok`, even though replaced), so `mandatory_bundle("n3", active)` pulls in `n1` via `CONTRADICTS`, and then `retrieval.py`'s `missing_prereqs` check rejects the *entire* `{n1, n3}` bundle because `n0` is not active.
- `R_sql` drops `n1` from `eligible` (because `n1`'s prerequisite `n0` is no longer active), so `n3` has no active conflict partner and is returned cleanly.

**Owner judgment required (for future Astra review):** Should a note `n1` whose `DEPENDS_ON` prerequisite `n0` was replaced by `IMPROVES_ON` still block a valid note `n3` via `CONTRADICTS`? Until resolved explicitly, `R_sql` and `E` disagree on this 0.2% edge case.

---

## 4. Merge Eligibility & Remaining Limitations

- **`merge_eligible: false`** (explicitly enforced in `out_exp_g5_sqlite_parity_1000.json`).
- Remaining differences before any future merge consideration:
  1. Resolve the `2/1,000` `IMPROVES_ON` + `DEPENDS_ON` + `CONTRADICTS` triangle semantics (`case=574`, `case=882`).
  2. `exp_g4` uses `research.tokenizer.count_tokens` and `re.findall(r"[a-z0-9]+", ...)`, whereas `E` uses `memengine.baselines.count` and `memengine.baselines.terms` (verify Unicode/tokenization parity on non-ASCII corpora).
  3. `exp_g4` has its own JSON-frontmatter schema and `tombstones` / `branch` / `valid_from_day` / `expires_day` features not present in `E`; a production integration would require one shared canonical schema and independent Astra review.
  4. `resolve_all_lineage()` retains its pre-Hardening-03 overlap-based `step3_dropped` semantics to preserve historical `exp_g4` equivalence checks; only `query()` and `retrieve_verified()` enforce exact subset semantics and `G2` fallback.

---

## 5. Reproduction Commands

```bash
cd /Users/harsha/Harsha/Code/squirrel/Squirel-review
python3 experiments/antigravity/exp_g5_sqlite_parity_1000.py --engine-ref 53d5f87
python3 -m unittest tests.test_review_hardening_03 -v
```
