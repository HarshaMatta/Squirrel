# Memory Intelligence Readiness Assessment (Hardening 03)

**Scope:** Technical readiness assessment of the five core subsystems as of `Squirel@53d5f87` (`build/harness`) and `Squirel-review@30c593c` (`review/fixtures`).  
**Non-goal:** This document does **not** implement next-generation memory intelligence. All numbers below come directly from saved local experiment outputs and unit test runs (`$0` spend, offline, synthetic development data only).

---

## 1. Memory Admission System

- **Current algorithms:**
  - Schema and safety validation in `memengine/notes.py` (`Note.__post_init__`, `safe_key`, `text`, `SECRET` regex with narrow `_BENIGN_BEARER_PROSE` exemption, 250-token body limit, mandatory `sources`, distinct edges/conditions, `IMPROVES_ON` requires non-empty `conditions`).
  - Evidence-based state derivation in `memengine/vault.py` (`statuses()` derives `PROPOSED` / `UNCONFIRMED` / `VERIFIED` from append-only `receipts/*.json` bound to `note.digest()` and `revision`; late failing receipt overrides prior `VERIFIED` to `UNCONFIRMED`).
  - `Vault.issue_retrieval()` + `outcome(..., require_issued=True)` + `advice(..., require_issued=True)` bind outcomes to issued retrievals (`S5`).
- **Inputs / outputs:**
  - Input: `Note` JSON/Markdown + `receipt` (`key`, `revision`, `command`, `exit_code`, optional `expected_digest`).
  - Output: immutable `notes/<id>.md` (0700 private dir, `fsync` + hard-link `publish()` + dir `fsync`), `receipts/*.json`, derived status map.
- **Existing experimental evidence:**
  - `tests/test_durability_02.py` fault injection (`7/7` durability cases), `tests/test_contract_enforcement_03.py` (`S5` CLI binding), `out_exp_e5_common_cause.json` (`HarnessDisjointK2`: `false_rate=0.0` at 10%–100% shared-cause defect rate vs `AuthorDisjointK2` `false_rate=0.062` at 100%).
- **Known weaknesses:**
  - `receipt()` records caller-supplied command/exit code without executing or cryptographically attesting the runner.
  - Shared-cause defects across distinct authors can pass author-disjoint checks (`W5`: `AuthorDisjointK2` reaches `6.2%` false promotion at 100% common-cause defect).
  - Secret filtering is regex-based (`_BENIGN_BEARER_PROSE` only exempts specific phrases; bare `"bearer prefixes"` still raises `ValueError`, and novel secret formats can evade regexes).
- **Missing capabilities:**
  - Sandboxed receipt attestation / harness-disjoint provenance tracking (`HarnessDisjointK2` is experimental only).
  - Soft quarantine / taint propagation for suspected self-reinforcing notes in `E`.
- **Replaceable interfaces:**
  - `Vault.statuses()`, `Vault.receipt()`, `Vault.advice()`, and `notes.text()` credential scanner.
- **Promising competing algorithms:**
  - Harness-disjoint + artifact-hash-disjoint verification policies (`exp_e5_common_cause.py`).
  - Deterministic structured secret classifiers / entropy + prefix scanners with explicit allow-lists.

---

## 2. Compression System

- **Current algorithms:**
  - Production baseline `memengine/compression.py::propose()`: rule-based extractive selector over ordered turns using four regex families (`REJECTED`, `PIVOT`, `SCOPE`, `EVIDENCE`), ignoring `injected`/`memory`/`requester`/`user`/`system` roles and `?` questions, resetting state on `REJECTED` turns, emitting verbatim `Scratchpad` note with `#turn` provenance.
  - Research prototypes in `Squirel-review`: `exp_c2_condition_compression.py`, `exp_c3_paraphrase_compression.py`, and `exp_c4_span_grading.py` (span-level qualifier + late-failure revocation grading).
- **Inputs / outputs:**
  - Input: ordered turn log `{"log_id", "domain", "turns": [{"turn","speaker","role","text"}]}` (annotations strictly prohibited).
  - Output: candidate `Note` (`kind="Scratchpad"`, verbatim excerpt body, turn-level `sources`).
- **Existing experimental evidence:**
  - `out_exp_c3_paraphrase_compression.json`: `v1_clean` condition retention `1.0` (`13/13`), counterfactual retention `0.9545`, discarded kept `0`; `challenger_paraphrase` `1.0` (`8/8`); `challenger_smoke_trap` kept `0/4`; `adversarial_unseen` `1.0` (`6/6`), smoke kept `0`, discarded kept `0`.
  - `out_exp_c4_span_grading.json`: catches truncated qualifiers (`span_rate=0.5`, missing `"below 3 workers"` -> `passed=false`) and late-failure revocations (`[VERIFIED t2]` leaked -> `passed=false`).
- **Known weaknesses:**
  - Regex keyword matching is brittle to unseen phrasing and multi-pivot conversations (a single `REJECTED` keyword anywhere resets `pivot`, `evidence`, and `scope`, potentially dropping valid earlier constraints).
  - Production `propose()` only extracts one pivot + one evidence turn; it cannot synthesize multi-step causal chains or conditional branches.
- **Missing capabilities:**
  - Integration of `exp_c4` span-level qualifier + late-failure grading into automated compression evaluation.
  - Support for multi-resolution / reversible summaries linked to source spans.
- **Replaceable interfaces:**
  - `memengine.compression.propose(log, key, author, agent) -> Note` (CLI `propose` / `compress`).
- **Promising competing algorithms:**
  - State-machine / decision-transition extraction with independent qualifier scoping (does not wipe invariant constraints on local branch rejection).
  - Clause-level dependency-preserving extraction (tested against `exp_c4` span grading and paraphrase challengers).

---

## 3. Knowledge Organization System

- **Current algorithms:**
  - Authoritative store: immutable per-note Markdown files with single-line JSON front matter (`Squirel/memengine/notes.py`, `vault.py`).
  - Disposable index: `Vault.rebuild(full_text=...)` creates SQLite `notes` + optional `fts5` table verified on every `lookup()` against authoritative Markdown (`id`, `digest`, derived `content`, FTS5 parity — `S3`).
  - Typed DAG in `memengine/graph.py` (`SUPERSEDES`, `IMPROVES_ON`, `ALTERNATIVE_TO`, `DEPENDS_ON`, `CONTRADICTS`, `LINEAGE`), enforcing acyclicity and `SUPERSEDES` condition equality.
  - Experimental unified SQLite store: `UnifiedSQLiteVaultEngine` (`exp_g4`, WAL mode, incremental sync, tombstones, recursive CTE lineage).
- **Inputs / outputs:**
  - Input: `dict[str, Note]` (or vault directory); Output: topological order, `active` set, `mandatory_bundle`, `conflict_group`, `traverse()` hop distances.
- **Existing experimental evidence:**
  - `out_exp_g4_sqlite_unified_engine.json`: `10k` 1%-drift `sync=165.19ms` vs `rebuild=232.28ms` (parity `50/50`, stale `0`), `100k+100k` warm P50 `3.2855ms`, RSS `195.75MB`.
  - `out_exp_g5_sqlite_parity_1000.json`: `998/1,000` (`99.8%`) exact card-ID parity vs `Squirel@53d5f87`, `0` non-`VERIFIED` leaks, `0` budget breaches, `0` duplicates.
- **Known weaknesses:**
  - Production `Vault.lookup()` scans and re-hashes every Markdown file on every lookup (safe, `O(N)` disk I/O — bottleneck above ~10k notes).
  - Production `Graph` has no tombstones, temporal validity windows, or cycle-safe soft quarantine (rejects cyclic vaults outright).
  - Experimental SQLite engine is **not merge-eligible** (`2/1,000` semantic divergence on `IMPROVES_ON`+`DEPENDS_ON`+`CONTRADICTS`, schema divergence, unverified by Astra).
- **Missing capabilities:**
  - Shared canonical serialization format between Markdown and SQLite engines.
  - Formal multi-process concurrency protocol beyond POSIX `flock` on scoreboards and `O_EXCL`/hard-link note creation.
- **Replaceable interfaces:**
  - `Vault.rebuild()` / `Vault.lookup()` derived index backend; `Graph` traversal (`traverse()`).
- **Promising competing algorithms:**
  - Anti-hub degree-penalized traversal (`out_exp_a5_opcost_traversal.json`: budget `16`, `20` seeds, `120` reachable cases: recall `0.7667` vs BFS `0.4333`, 95% cluster-bootstrap diff `[0.2833, 0.3917]`, edge-reversal flips `2` vs `7`, at cost of `8.49` degree reads/case).
  - Incremental manifest-verified SQLite FTS5 + CTE index (`exp_g4`, pending semantic reconciliation).

---

## 4. Retrieval System

- **Current algorithms:**
  - Production `memengine/retrieval.py::search()`: query-term overlap over `active` notes (`len(query & doc_terms) / max(1, len(query))`), `0.9` sphere mismatch multiplier, channel-specific gate (`push=0.6`, `pull=0.25`), optional bounded graph expansion (`hops`, `width`, `limit`, `disabled`), atomic `DEPENDS_ON`+`CONTRADICTS` bundle assembly (`G3`), `delivered` deduplication, exact full-serialized `count(candidate) <= budget` enforcement (`B6`), and hard 3-card cap.
  - Research prototypes: `SlotGatedHybrid` (`exp_b4` / `exp_b5_slot_abstention_v2.py`) and nested calibration (`exp_b6_nested_calibration.py`).
- **Inputs / outputs:**
  - Input: `Vault | SearchSession`, `task`, `revision`, `conditions`, `spheres`, `budget`, `channel`, `threshold`, `hops`, `disabled`, `limit`, `width`.
  - Output: `cards`, `context`, `tokens`, `channel`, `threshold`, `scores`, `hops`, `skipped`, `oversize_conflicts`, `incomplete_bundles`, `deps_omitted`, `inactive`.
- **Existing experimental evidence:**
  - `out_exp_b5_slot_abstention_v2.json` (`DEVELOPMENT_ONLY`, `promotion_blocked: true`): recomputed 5-fold OOF threshold `0.8` (vs historical constructor `0.9` drift detected!) yields recall `0.6786` (`19/28`), boundary `0.8571` (`24/28`), balanced F1 `0.7575`; on `hard_traps_v2_opaque` at historical `0.9`, recall `0.8333` (`10/12`), boundary `0.5000` (`6/12`).
  - `out_exp_b6_nested_calibration.json` (`DEVELOPMENT_ONLY`, `n=56`, 5 folds): strictly nested calibration achieves `outer_label_leak_invariance="5/5"`, OOF Platt Brier `0.1594` / ECE `0.0437`, nested Platt+Temp Brier `0.1592` / ECE `0.0467`.
  - `tests/test_contract_enforcement_03.py`: `0` duplicate cards, `0` partial prerequisite deliveries, exact `tokens == count(context)`.
- **Known weaknesses:**
  - Pure lexical term-overlap cannot bridge low-overlap paraphrases and fails hard-trap high-overlap isolates (boundary drops to `0.50` on `hard_traps_v2_opaque` even with `SlotGatedHybrid`).
  - Hard 3-card cap interacts with atomic bundles (a 3-card conflict+dep bundle blocks all other relevant memories, or a 4-card bundle is entirely withheld).
  - Historical `exp_b4` threshold drift (`0.9` vs recomputed OOF `0.8`) remains documented and blocks promotion (`W2`).
- **Missing capabilities:**
  - Held-out non-synthetic evaluation set (all current results are `DEVELOPMENT_ONLY` on small synthetic banks, `n=24–56`).
  - Semantic candidate generation stage behind the existing `HybridRerank` protocol (`memengine/baselines.py`).
- **Replaceable interfaces:**
  - `memengine.baselines.HybridRerank` protocol (`semantic_candidates`, `fuse`, `filter_superseded`, `rerank`) and `REGISTRY`.
  - `memengine.retrieval.search()` ranking / selection stage (keeping verification, `G3` bundling, and `B6` budgeting invariant).
- **Promising competing algorithms:**
  - Two-stage slot-gated lexical + lightweight local semantic/embedding fusion (once explicitly authorized; excluded here under no-model-download constraint).
  - Strictly nested Platt/temperature abstention calibration (`exp_b6`) with larger independent family-disjoint corpora.

---

## 5. Knowledge Evolution System

- **Current algorithms:**
  - `Graph.active()` (`memengine/graph.py`) implements the `G2` owner decision in topological order: (1) permanent retirement via verified in-scope `SUPERSEDES` (enforcing equal condition scope); (2) `deps_ok` / `usable` over verified unretired nodes with satisfied `DEPENDS_ON`; (3) replacement preference via `IMPROVES_ON` strictly from usable (or verified deps-intact replaced) children, so an unusable upgrade falls back cleanly to its predecessor.
  - `Squirel-review/experiments/antigravity/exp_d_evolution.py` adds temporal windows, rollback flags, simultaneous `SUPERSEDES` (`G5`), and duplicate reconciliation.
- **Inputs / outputs:**
  - Input: `Graph`, `states: dict[str, str]`, `conditions: set[str]`.
  - Output: `active: set[str]`.
- **Existing experimental evidence:**
  - `tests/test_durability_02.py`: `Graph.active()` matches independent least-fixed-point mathematical specification `spec_active_lfp()` across `150/150` randomized DAGs, plus permutation, rename, and unrelated-note-addition invariance.
  - `out_exp_g5_sqlite_parity_1000.json`: `998/1,000` parity including `465` `G2` fallback structures and `177` `SUPERSEDES` scenarios.
- **Known weaknesses:**
  - `2/1,000` semantic ambiguity (`case=574`, `case=882`): when `n3` (`IMPROVES_ON n0`) replaces `n0`, a note `n1` (`DEPENDS_ON n0`) remains in `active` in `E`, so `n3 CONTRADICTS n1` drags `n1` into `mandatory_bundle`, triggering `missing_prereqs` withholding of `n3`.
  - `SUPERSEDES` forbids scope narrowing/widening in `E` (`ValueError: scope mismatch`), forcing conditional replacements through `IMPROVES_ON` without an explicit partial-retirement operator.
  - No automatic temporal decay or explicit `REVOKED` status distinct from `UNCONFIRMED` (failing receipt).
- **Missing capabilities:**
  - Formal owner decision on `IMPROVES_ON` + `DEPENDS_ON` + `CONTRADICTS` triangle semantics (`case=574`/`882`).
  - Explicit permanent `REVOKED` state and rollback audit trail in `E`.
- **Replaceable interfaces:**
  - `Graph.active()` (verified against `spec_active_lfp()`).
- **Promising competing algorithms:**
  - Unified LFP/Datalog evaluator over explicit `REVOKED` / `SUPERSEDES` / `IMPROVES_ON` / `DEPENDS_ON` predicates (already prototyped as recursive CTE in `exp_g4`).
