# Project Squirel — Engineering Hardening 02 Report

- **Date:** `2026-12-22`
- **Branches kept strictly separate & unmerged:**
  - `Squirel` (`build/harness`): `371a694` → `9f9e555` → **`41bcb87`** (**109/109 tests passing, 0 warnings**)
  - `Squirel-review` (`review/fixtures`): `ac7261d` → `1ee602e` → `8873434` → `3d95673` → **final report commit** (**88/88 tests passing**)
- **Approval status:** **NOT self-approved.** No formal phase gates advanced. `$0` spend, zero model downloads, zero merges, zero remote pushes. Historical `out_exp_*.json` and `MANIFEST.json` artifacts preserved untouched byte-for-byte.

---

## 1. Executive Summary

Hardening 02 implemented every authorized owner decision from `AUDIT.md` (`G2`, `S5`, `G3`, `B6`, `S2`, `W3`), resolved outstanding research methodology defects (`W1`, `W2`, `W4`, `W5`, `B2`), added a full durability & fault-injection suite plus an independent mathematical LFP graph specification, and ran a 6-scenario differential SQLite vs Markdown parity suite on disposable `git archive` exports.

---

## 2. Complete Astra Audit 01 Finding-by-Finding Matrix

| ID | Area | Classification | Evidence / Notes |
|---|---|---|---|
| **S1** | Stale receipt certifies edited note in SQL prototype | **Implemented · Regression tested · Awaiting independent verification** | `review/fixtures@1ee602e`: removed `max(file_rev)` overlay, bound `note_sha256` on write, fail closed to `UNCONFIRMED`. Tested rev bump + same-rev tamper. |
| **S2** | SQLite behavioral parity with authoritative Markdown | **Partially resolved · Unresolved gaps documented · Awaiting independent verification** | Pre-`LIMIT` scope filter added (`1ee602e`). Differential suite caught **2 remaining divergences**: SQL returns `PROPOSED` as inspector (no `require_verified` delivery mode) and SQL returns `[]` instead of `["base"]` on `G2` fallback. **Do NOT merge SQLite into production.** |
| **S3** | Derived content / FTS5 integrity check in `Vault.lookup` | **Implemented · Regression tested · Awaiting independent verification** | `build/harness@9f9e555`: compares `(id, digest, content)` + FTS5 `(id, content)` exact parity; interrupted `os.replace` preserves prior index. |
| **S4** | Storage durability, orphan `KeyError`, TOCTOU | **Implemented · Regression tested · Awaiting independent verification** | `build/harness@9f9e555` + `41bcb87`: parent-dir `fsync`, typed orphan `ValueError`, `expected_digest` guard, 8-thread write race, fault-injection suite. Multi-writer transactions across note+receipt remain documented single-writer scope. |
| **S5** | Outcome-to-issued-retrieval binding | **Implemented · Regression tested · Awaiting independent verification** | `build/harness@41bcb87`: `vault/retrievals/` immutable issued records; `outcome(..., require_issued=True)` rejects unissued, wrong-note, wrong-requester, wrong-revision, wrong-digest, and duplicate outcomes. |
| **S6** | Receipt filename/`note_id` mismatch in SQL prototype | **Implemented · Regression tested · Awaiting independent verification** | `review/fixtures@1ee602e`: `_read_receipts_map()` & `sync_incremental()` reject `stem != note_id` and duplicates loudly. |
| **G1** | Tier 3 mapping / batch import / wildcard `all` | **Reproduced · Partially resolved** | Documented conceptual distinction in `ASTRA_AUDIT_RESPONSE.md`; batch all-or-none import still open. |
| **G2** | Conditional fallback when upgrade's dependency retired | **Implemented · Regression tested · Awaiting independent verification** | `build/harness@41bcb87`: `Graph.active()` separates permanent `SUPERSEDES` retirement from `IMPROVES_ON` preference gated by `deps_ok`/`usable`; matches independent LFP spec on **150/150 random DAGs** + exact 4-node Astra counterexample (`["base"]`). |
| **G3** | Mandatory `DEPENDS_ON` & `CONTRADICTS` atomic delivery | **Implemented · Regression tested · Awaiting independent verification** | `build/harness@41bcb87`: `Graph.mandatory_bundle()` enforces atomic transitive `DEPENDS_ON` + `CONTRADICTS` bundles; withholds entire bundle when over 3-card cap or budget, recording `incomplete_bundles` / `oversize_conflicts`. |
| **G4** | Ablation limitations (small graph, default opt-in) | **Unresolved (deferred by scope)** | Expansion remains off by default until approved matched low-overlap/hard-negative families exist. |
| **G5** | Permutation/rename-dependent `SUPERSEDES` & loose dedup | **Implemented · Regression tested · Awaiting independent verification** | `review/fixtures@1ee602e`: simultaneous `sup_dropped` retirement (`12/12` perms × opposing renames); `reconcile_duplicates()` keys on `(summary, applies_when, branch, evidence_hashes)`. |
| **B1** | Label leakage in distractor IDs & metadata priors | **Partially resolved · Regression tested** | `review/fixtures@1ee602e`: opaque distractor IDs (`dist_<hash>`). Authored `even=share` ordering & `agent_a` priors remain documented benchmark limits pending approved v3 split. |
| **B2** | Benign `"redact bearer prefixes"` FP + exception scoring | **Implemented · Regression tested · Awaiting independent verification** | `build/harness@9f9e555`: `_BENIGN_BEARER_PROSE` allows exact prose while keeping `"Bearer example"`, JWTs, and `"redact Bearer sk_live_..."` blocked (`72/72` `hard_traps_v2` ingest). `review/fixtures@3d95673`: `eval_contract_v2.py` separates errors from abstentions and yields `None` for all-invalid arms. |
| **B3** | Closed manifest & blind Tier 6 predictor input | **Implemented · Regression tested · Awaiting independent verification** | `review/fixtures@1ee602e`: `MANIFEST_v2.json` hashes all packs/rationales/T2 annotations (historical `MANIFEST.json` untouched); `_project_blind_case()` strips labels/rationale/requirements. |
| **B4** | Strict evaluator / loose legacy runner | **Reproduced · Partially resolved** | `Squirel` strict evaluator remains primary; `Squirel-review` legacy runner retained only for historical probes. |
| **B5** | Ledger dedup/locking & prior-report revalidation | **Partially resolved · Regression tested** | `review/fixtures@1ee602e`: `rigor_utils.py` adds `flock` + `fsync` + `(exp_id, config_sha256, dataset_hashes_sha256)` dedup. `Squirel` `eval/sweep.py` prior-report revalidation remains open. |
| **B6** | Budget equivalence across full serialized payloads | **Implemented (E) · Partially resolved (R)** | `build/harness@41bcb87`: `search()` counts entire serialized context (`count(context)` including IDs, headers, conditions, conflict flags, deps, body). Harmonizing `exp_f` simple controls remains open. |
| **C1** | Late `failed` turn leaves prior `resolution` | **Implemented · Regression tested · Awaiting independent verification** | `build/harness@9f9e555`: `compress()` clears `chosen = None` on `role == "failed"`. Role-assisted raw `propose()` limitations remain documented. |
| **W1** | Turn-ID overlap proxy hides truncated qualifiers | **Implemented (new grader) · Awaiting independent verification** | `review/fixtures@3d95673`: `exp_c4_span_grading.py` verifies exact rendered spans & flags revoked claims left tagged `[VERIFIED]`. |
| **W2** | `exp_b4` stale `0.9` vs `0.8` calibration assertion | **Preserved historical + versioned v2 (`promotion_blocked: true`)** | Historical `exp_b4` / `out_exp_b4` preserved; new `exp_b5_slot_abstention_v2.py` pins code/fold/dataset SHA-256 + Python `3.14.5`, reports `0.9` vs `0.8` drift, marks `DEVELOPMENT_ONLY`, sets `promotion_blocked: true`. |
| **W3** | Nested calibration label leakage via inner logits | **Implemented · Regression tested · Awaiting independent verification** | `review/fixtures@3d95673`: `exp_b6_nested_calibration.py` achieves **`5/5` bit-identical invariance** when every outer validation label is flipped (`oof_platt`: Brier `0.1594`/ECE `0.0437`; `nested_platt_temp`: Brier `0.1592`/ECE `0.0467`). |
| **W4** | Op-cost & adjacency reversal in traversal | **Implemented · Regression tested · Awaiting independent verification** | `review/fixtures@3d95673`: `exp_a5_opcost_traversal.py` reports `degree_reads=8.49` for `anti_hub` vs `0.0` for `bfs`, reversed flips (`2` vs `7`), cluster bootstrap 95% CI `[0.2833, 0.3917]`. |
| **W5** | Common-cause verifier failure in multi-agent sim | **Implemented · Regression tested · Awaiting independent verification** | `review/fixtures@3d95673`: `exp_e5_common_cause.py` shows `AuthorDisjointK2` leaks **`6.2%`** false beliefs at `100%` defective harness rate vs **`0.0%`** for `HarnessDisjointK2`. |
| **H1** | Hardcoded booleans in architecture comparison | **Implemented (new comparator) · Historical preserved** | `review/fixtures@1ee602e`: `exp_h2_blackbox_arch.py` executes real queries for all 5 architectures. |
| **P1** | Performance comparability caveats | **Documented (no production SQL migration)** | Benchmarks kept strictly separated; SQLite remains experimental pending `S2` parity. |
| **M1** | Contract debt across `Event`/`Note`/`Vault`/SQL | **Documented · Partially resolved** | `Event`/`Result`, `Note`/`Vault`, and SQL prototype remain cleanly separated; unified adapter protocol deferred. |
| **M2** | Bare `str` splits into character tags in `search()` | **Implemented · Regression tested · Awaiting independent verification** | `build/harness@9f9e555`: `_tag_set()` rejects `str`/`bytes`/`bytearray` and non-iterables. |

---

## 3. Before & After Test Results

| Repository / Branch | Before Hardening 01 | After Hardening 01 | After Hardening 02 |
|---|---|---|---|
| `Squirel` (`build/harness`) | `87/87` (`371a694`) | `97/97` (`9f9e555`) | **`109/109`, 0 warnings** (`41bcb87`, `1.816s`) |
| `Squirel-review` (`review/fixtures`) | `72/72` (`ac7261d`) | `82/82` (`1ee602e`) | **`88/88`** (after fixing brittle live-sibling HEAD pin in `test_review_wave3.py`) |

---

## 4. Durability & Fault-Injection Results (`Squirel/tests/test_durability_02.py`)

- Interrupted note write (`os.fsync` `OSError`): zero note files left, clean temp cleanup.
- Interrupted receipt publish (`os.link` `OSError`): note stays `PROPOSED`, zero partial receipts.
- Interrupted `rebuild` (`os.replace` `OSError`): zero stray temp files, previous `index.sqlite` intact & readable.
- Corrupted garbage `index.sqlite`: fails loudly (`DatabaseError`), recovers cleanly on `rebuild(full_text=True)`.
- Concurrent 6 writers + 12 readers (`SearchSession`): zero corrupt files, consistent `VERIFIED` state on restart.
- Invalid truncated historical receipt JSON: rejected loudly (`ValueError`).
- External receipt failure invalidates warm `SearchSession` immediately.
- **Supported concurrency model:** single logical writer (multi-process concurrent same-key writes fail cleanly with `FileExistsError`; no cross-file multi-note/receipt transaction).

---

## 5. Graph Property-Testing Results (`G2` + `G5`)

- **`Squirel` `Graph.active()` vs independent `spec_active_lfp()`:** **`150/150` random DAGs matched exactly** (3–8 nodes, random `SUPERSEDES`/`IMPROVES_ON`/`DEPENDS_ON`, random `VERIFIED`/`PROPOSED`/`UNCONFIRMED`, random condition contexts) AND invariant under unrelated note addition.
- **`Squirel` `Graph.active()` permutation & bijective rename invariance:** `50/50` random DAGs invariant (`test_hardening_01.py`).
- **`Squirel-review` `exp_d_evolution.resolve_lineage()` vs `Squirel` `Graph.active()`:** **`12/12`** exact match across 6 permutations × 2 opposing naming schemes (`[newest]`).

---

## 6. SQLite Differential Parity Results (`S2`, Disposable Exports)

| Scenario | `E` (Authoritative Markdown) | `R` (SQLite Prototype) | Verdict |
|---|---|---|---|
| `G2` conditional fallback (`dep2 SUPERSEDES dep`) | `["base"]` | `[]` | **FAIL (SQL lacks `deps_ok`-gated fallback)** |
| Standalone `PROPOSED` note | `[]` | `[("p1", "PROPOSED")]` | **Policy gap (SQL acts as inspector)** |
| Tampered note with stale receipt | `[]` | `[("t1", "PROPOSED")]` | Both non-`VERIFIED` |
| 3-node `SUPERSEDES` chain | `["c"]` | `["c"]` | **MATCH** |
| `G3` mandatory `DEPENDS_ON` bundle (`hops=0`) | `["dep", "par"]` | `["dep", "par"]` | **MATCH** |
| `B2` benign `"redact bearer prefixes"` | `["sec1"]` | n/a (E screen) | **OK** |

**Decision:** SQLite prototype **stays isolated** — NOT eligible for production integration until `G2` fallback and strict `require_verified` delivery mode match `E` 100%.

---

## 7. Retrieval & Calibration Methodology Results (`W1–W5`)

- **`W3` (`exp_b6_nested_calibration.py`):** **`5/5` outer-label-flip bit-identical invariance**; `oof_platt`: `Brier=0.1594, ECE=0.0437` · `oof_nested_platt_temp`: `Brier=0.1592, ECE=0.0467`.
- **`W2` (`exp_b5_slot_abstention_v2.py`):** `historical_drift_detected=true` (`0.9` vs `0.8`), `promotion_blocked=true`, `hard_traps`: `10/12` recall / `6/12` boundary (`balanced_f1=0.625`).
- **`W1` (`exp_c4_span_grading.py`):** Catches truncated qualifiers (`"below 3 workers"`) and prior `[VERIFIED]` claims revoked by later failure.
- **`W4` (`exp_a5_opcost_traversal.py`):** `anti_hub` `0.7667` vs `bfs` `0.4333` (cluster bootstrap 95% CI `[0.2833, 0.3917]`), `degree_reads=8.49` vs `0.0`, reversed edge flips `2` vs `7`.
- **`W5` (`exp_e5_common_cause.py`):** At `100%` defective harness, `AuthorDisjointK2` leaks `6.2%` false beliefs vs **`0.0%`** for `HarnessDisjointK2`.

---

## 8. Outstanding Architectural Weaknesses & Next Priorities

1. Implement `G2` `deps_ok`-gated fallback and strict `require_verified=True` delivery mode in `exp_g4_sqlite_unified_engine.py`, then re-run the `S2` differential suite to 100% parity.
2. Add `Squirel` `eval/sweep.py` prior-report observation revalidation (`B5`) and `Vault` batch all-or-none import (`G1`).
3. Harmonize `exp_f` simple-control byte/token payloads (`B6`) and finish claim-level compression evaluation across all 12 Tier 2 logs (`W1`).
4. Build truly external (out-of-tree) `>=60`-case held-out isolate split for `>=95%` one-sided Wilson bounds.
5. **Independent Astra Review Queue:** Review `Squirel@9f9e555` + `41bcb87` (`memengine/notes.py`, `retrieval.py`, `vault.py`, `graph.py`, `tests/test_hardening_01.py`, `tests/test_durability_02.py`) and `Squirel-review@1ee602e` + `3d95673` + final report commit (`exp_g4`, `exp_d`, `exp_f`, `exp_b4`/`b5`/`b6`, `exp_c4`, `exp_a5`, `exp_e5`, `exp_h2`, `rigor_utils.py`, `distractors.py`, `report.py`, `eval_contract_v2.py`, `test_review_hardening*.py`, `test_review_wave3.py`).

## 9. Exact Reproduction Commands

```sh
# Role A (Squirel @ build/harness)
cd /Users/harsha/Harsha/Code/squirrel/Squirel && python3 -m unittest -v

# Role B (Squirel-review @ review/fixtures)
cd /Users/harsha/Harsha/Code/squirrel/Squirel-review && python3 -m unittest -v
python3 -m experiments.antigravity.exp_b6_nested_calibration
python3 -m experiments.antigravity.exp_b5_slot_abstention_v2
python3 -m experiments.antigravity.exp_c4_span_grading
python3 -m experiments.antigravity.exp_a5_opcost_traversal
python3 -m experiments.antigravity.exp_e5_common_cause
python3 -m experiments.antigravity.exp_h2_blackbox_arch
```
