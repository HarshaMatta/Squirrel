# Project Squirel — Nightshift 03 Final Report (Waves 1–3)

## 1. Executive Summary

During Nightshift 03 (autonomous research mode on branch `review/fixtures`), we completed **Waves 1, 2, and 3 (Tracks A–I, `exp_a`–`exp_i`)**, added opaque v2 and composite Tier 6 benchmarks, pinned a deterministic offline tokenizer (`squirel_offline_tok_v1`), audited Codex's `build/harness` (`371a694`, read-only), and verified **72/72 tests passing** (`python3 -m unittest -v`, including 9 Wave 3 regression tests):

- **Strongest positive findings:**
  - **SQLite 3.54.1 FTS5 + `WITH RECURSIVE` CTE engine (`exp_g3`)**: Matches Python `resolve_lineage` **`65/65`** (including cyclic comma/quote node IDs and `SUPERSEDES` vs `IMPROVES_ON` `applies_when` defaults), runs **100k-edge transitive closure cold-start in `0.419 ms`** (**`233×` faster** than Python BFS `97.745 ms`), prevents **`50/50`** post-`LIMIT` tombstone truncation bugs via pre-`LIMIT` `NOT EXISTS`/`LEFT JOIN` (`0.3145 ms` P50 at 100k notes, `0` leaks), and uses **`157.67 MB` real OS peak RSS** (`35.10 MB` on disk) for 100k notes + 100k edges (vs `189.86 MB` Python).
  - **Executable Tier 6 scorer + Atomic Contradiction Renderer (`exp_f`)**: On opaque `tier6_composite_v2_opaque` (`n=30`, `label_id_leak=False`, `MI=0.0`), `ContradictionAwareHybrid` scores **`26/30` (`0.867`)** vs `BM25` `14/30`, `SizeAwareBM25` `13/30`, `HybridCovMargin` `9/30`, and `NaiveLexical` `8/30`, with **`0` partial conflict-group violations** across 49 tight-budget checks (`0..160` tokens).
  - **Magnitude-Gated RRF Rescue & L1 Card Efficiency (`exp_b3`)**: `RRF_SizeAwareGate` rescues `RRF_Raw` from `0.1314` → **`0.7125` OOF balanced F1** on `tier1_expanded_v2_opaque` (`n=56`). Under tight token budgets (`80–400`), L1 card-only retrieval beats L2 full-note on multi-turn logs (`0.5233` vs `0.2791` micro-recall at `B=240` on `tier2_logs_v1_clean`).
  - **Label-ID Leakage Linter (`audit_quality.py`)**: `audit_label_id_correlation` and `audit_tier6_composite` catch `100%` of `v1` ID leaks (`MI=1.0–3.23 bits`) and verify `0.000` ID-label leakage across all `v2_opaque` packs (`MI=0.0`).
- **Strongest falsifications & negative results (Waves 1–3):**
  - Shift 02's `dfs_walker` `12/12` collapsed to **`35%`** on randomized `branching_cyclic_60_5hop` (`62.5%` overall); `anti_hub_best_first` collapsed to `15%` on hub-target (`b=8`) and `0%` on dead chains (`exp_a2`), and **static interleaved/portfolio traversal (`0.6448`) lost to pure `anti_hub_best_first` (`0.7542`, paired `-0.1094`)** under strict shared expansion budgets (`exp_a3`).
  - **0/8** model-free methods hit `(recall>=0.75, boundary>=0.90)` on `tier1_hard_traps`; `ContradictionAwareHybrid` itself gets **`0.083` boundary** on `tier1_hard_traps_v2_opaque` (confirming card rendering ≠ abstention gating), and OOF Platt + temp scaling stays miscalibrated on hard traps (`ECE=0.4706`).
  - **`ConditionPreservingExtractor` (`exp_c2`)** achieved `1.000` explicit condition retention on `tier2_v1` (`13/13`) and `tier2_logs_heldout_v1` (`8/8`, an *unexposed in-tree dev split*, NOT a true external held-out set), **but collapsed to `0.125` (`1/8`) on paraphrased conditions and leaked `4/4` smoke-test traps**.
  - **Multi-agent collusion & partial glossaries (`exp_e3`)**: `DigestBoundPlusTrustedReplicationK2` hits `0.000` false beliefs against non-colluding attacks, **but suffers `0.017` false beliefs under `colluding_compromised`** (`5%` bad trusted + `k_sybil=2`); `AliasGlossaryBridge` lifts cross-team recall `0.265 -> 0.916`, **but partial `75%` glossary coverage raises false beliefs to `0.085`**.

---

## 2. Actual Elapsed Working Time

- **Nightshift 03 Start (system clock):** `2026-12-22T00:14:32-05:00` (`2026-12-22T05:14:32Z`)
- **Waves 1–2 (`f7a04d4`):** `05:14:32Z` → `05:19:00Z` (~4.5 min active wall-clock)
- **Wave 3 Initial Build & Gate 1 (`05:22Z–05:37Z`):** ~15 min active wall-clock before HTTP 429 quota pause
- **Wave 3 Gen-2 Gate 2 Audit, Bug Fixes, Verification & Consolidation (`10:17:42Z` → present):** ~12 min active wall-clock (continuing autonomously into Wave 4+ per user instruction until credits exhaust)
- **Total active execution time through Wave 3:** ~31.5 minutes wall-clock (all timestamps from system clock, zero padding).

---

## 3. Complete Experiment Inventory

Raw outputs saved in `experiments/antigravity/out_exp_*.json` and indexed in [EXPERIMENT_LEDGER.jsonl](file:///Users/harsha/Harsha/Code/squirrel/Squirel-review/research/EXPERIMENT_LEDGER.jsonl):

| ID | Script | Scope | Key Outcome |
|---|---|---|---|
| `N03-A-TRAV` | `exp_a_traversal.py` | 10 algos × 8 topologies × 20 seeds (`budget=16`) | `dfs_walker` falsified (`62.5%`); `anti_hub_best_first` won blind forward (`80.0%`). |
| `N03-A2-ADV` | `exp_a2_traversal_adversarial.py` | Hub-target & dead-end chains (`budget=8..32`, 20 seeds) | `anti_hub_best_first` broke on hub-target (`15%` at `b=8`) & dead chains (`0%`). |
| `N03-W3-A3-PORTFOLIO` | `exp_a3_portfolio_traversal.py` | 10 topologies × 30 seeds × 4 shared budgets `{8,12,16,24}` | Portfolio (`0.6448`) beats `bfs` (`0.5542`, `+0.0906`) but loses to `anti_hub_best_first` (`0.7542`, `-0.1094`). |
| `N03-B-RETR` | `exp_b_retrieval.py` | 8 model-free algos, Pareto frontier, `0..1600` distractors | `0/8` hit `(r>=0.75, b>=0.90)` on `hard_traps`. `SizeAwareBM25` cut drop `-0.893→-0.179`; `HybridCovMargin` `delta=0.000`. |
| `N03-B2-CAL` | `exp_b2_cross_dataset.py` | Train-on-`dev` Platt + Brier/ECE across 4 OOD sets | `SizeAwareBM25` held `0.536/0.964` on `+1600d` (`ECE=0.057`); failed `hard_traps_ood` (`0.000` boundary). |
| `N03-W3-B3-RRF-COST` | `exp_b3_calibration_rrf_cost.py` | 5-fold OOF (`n=56`) RRF gate, asymmetric cost `r=0.1..0.9`, L1 vs L2 (`80..400` tok) | `RRF_SizeAwareGate` rescues RRF (`0.1314→0.7125` F1); L1 beats L2 at `B=240` (`0.5233` vs `0.2791`); `hard_traps` `ECE=0.4706`. |
| `N03-C-COMP` | `exp_c_compression.py` | 7 compressors on 8 clean & 8 noisy (`75t`) logs | `TailWindow(8)` `0.0` CF on `75t`; `HierarchicalL1L2` `0.692` cond, `1/22` leak. |
| `N03-W3-C2-COMPRESS` | `exp_c2_condition_compression.py` | `tier2_v1` (clean/75t/120t) + `tier2_logs_heldout_v1` (in-tree dev split) + challengers | `ConditionPreservingExtractor`: `1.000` cond (`13/13`, `8/8`), `1` de_leak, **but `0.125` on paraphrase & `4/4` smoke-trap leaks**. |
| `N03-D-EVO` | `exp_d_evolution.py` | 11 evolution invariants on `tier3_evolution_v2` & synthetic graphs | Transitive `IMPROVES_ON` + barriers + cycle/rollback/hash/3-strike demotion all `True`. |
| `N03-W3-D2-EVOL-ORDER` | `exp_d2_evolution_order.py` | 50 randomized insertion/ts orders × 4 graphs × 2 shuffle modes | Canonical `resolve_lineage` `1` exact JSON variant (`50/50` rollback); raw `cycles` (`11`/`12`) & `reasons` (`2`) vary. |
| `N03-E-MA` | `exp_e_multiagent.py` | `2..100` agents × 5 seeds, 3 governance policies | `MajorityVote` worse than `Open` at 5 agents (`0.508` vs `0.393`); `ReceiptGatedLineage` `98.1%` true, `0.0%` false at 100 agents. |
| `N03-E2-ADV` | `exp_e2_multiagent_adv.py` | Bad receipts (`0–40%`) + `20%` stale drift | `ReceiptPlusReplicationK2` cut false belief `3.0%→0.8%` at `25%` bad receipts (`~18%` abstention). |
| `N03-W3-E3-MA-ADV` | `exp_e3_multiagent_forged_vocab.py` | 3 attacks × `non_colluding`/`colluding`, `AliasGlossaryBridge`, `FairReverifyQueue` (10 seeds) | `K2` `0.000` non-colluding vs **`0.017` colluding**; `AliasGlossaryBridge` `0.265→0.916` (`cov=0.75` `0.085` false); `FairReverifyQueue` `0.960` cold true. |
| `N03-F-BENCH` | `tier6_composite_v1.json`, `procedural_gen.py`, `sanitize_ids.py` | 10 composite + 50 procedural + 3 opaque v2 packs | Opaque v2 packs drop `LabelIdLeakExploit` recall to `0.000`. |
| `N03-W3-F-TIER6` | `exp_f_tier6_scorer.py`, `tier6_composite_v2_opaque.json` | 30 v2-opaque + 10 v1 + 6 challenger + 24 `hard_traps_v2` | `ContradictionAwareHybrid` **`26/30` (`0.867`)** vs `BM25` `14/30`, **`0/49` atomic violations**; `4/6` challenger (`0/2` ordered), `0.083` `hard_traps` boundary. |
| `N03-G-SCALE` | `exp_g_scale.py` | `10 → 100,000` notes (`linear`, `inverted_py`, `sqlite_fts5`) | SQLite FTS5 `10×` faster build at `100k` (`146.85 ms` vs `1,470.71 ms`). |
| `N03-G2-RSS` | `exp_g2_rss_sqlite.py` | Subprocess OS `ru_maxrss` at `100,000` notes | Disk SQLite FTS5: `57.41 MB` RSS, `29.14 MB` disk, `0.193 ms` P95. |
| `N03-W3-G3-FTS-CTE` | `exp_g3_fts_cte_lineage.py` | SQLite 3.54.1 FTS5 + pre-`LIMIT` tombstones + recursive CTE (100k notes/edges) | **`65/65` lineage eq**, `50/50` naive post-`LIMIT` truncation avoided (`0.3145 ms` P50), `0.419 ms` 100k cold-start (`233×` vs Python `97.7 ms`), `157.67 MB` RSS. |
| `N03-H-ARCH` | `exp_h_architectures.py` | 5 architectures × 10 competencies | `FlatSearch 1/10`, `EventSourced 4/10`, `TemporalKG 7/10`, `ReceiptFlatNoGraph 7/10`, `TypedLineageHybrid 10/10`. |
| `N03-W3-I-AUDIT` | `exp_i_codex_audit.py`, `antigravity-codex-diff.md` | Read-only differential audit vs Codex `build/harness` `371a694` | `Squirel/` unmodified; graph parity `0/12` (scope/condition/cycle rules), composite oracle `10/10`, compression `propose` `3/8`, `notes.SECRET` `"redact bearer"` FP. |

---

## 4. Most Consequential Discoveries

1. **SQLite 3.54.1 FTS5 + Recursive-CTE settles both lexical and lineage scaling up to 100k notes/edges (`exp_g3`):** `0.419 ms` cold-start (`233×` faster than Python graph loading), `0.3145 ms` P50 pre-`LIMIT` tombstone search, `157.67 MB` OS peak RSS, and exact `65/65` lineage equivalence — with zero non-stdlib dependencies.
2. **Post-`LIMIT` tombstone filtering is a silent correctness bug (`exp_g3`):** Deleting top-ranked notes causes `50/50` query truncations unless soft-delete filtering occurs *before* `LIMIT` via `NOT EXISTS` / `LEFT JOIN`.
3. **Opaque IDs + `audit_label_id_correlation` eliminate ID-leakage (`exp_b`, `exp_f`, `W3-1`):** `v1` drafts had `1.0–3.23 bits` of ID-label mutual information; `v2_opaque` & `tier6_composite_v2_opaque` achieve `0.0 bits`.
4. **Atomic contradiction rendering works (`26/30`, `0` violations) — but is NOT an abstention gate (`exp_f`):** `ContradictionAwareHybrid` preserves conditional conflicts cleanly (`0/49` partial-group violations) while failing `tier1_hard_traps_v2_opaque` boundary (`0.083`) and same-day chronology packing (`0/2` challenger `ordered_evidence`).
5. **Magnitude-gated RRF (`RRF_SizeAwareGate`) rescues RRF (`0.1314 → 0.7125` OOF F1, `exp_b3`),** and **L1 cards consistently outperform L2 full notes under tight budgets (`80–400` tokens)**.
6. **Thin-lineage architecture (`exp_h`) + Codex drift/recovery (`4157155`/`0e9944d`, `exp_i`):** `ReceiptFlatNoGraph` covers `7/10` competencies; typed graph edges uniquely add supersession, transitive `IMPROVES_ON`, and `DEPENDS_ON`.

---

## 5. Best-Performing Algorithms by Competency

| Competency | Winner (Offline Model-Free) | Key Metric | Major Caveat |
|---|---|---|---|
| Unified lexical + lineage engine (100k) | SQLite 3.54.1 FTS5 + pre-`LIMIT` tombstone + CTE | `0.419 ms` 100k cold-start, `0.315 ms` P50 FTS, `157.7 MB` RSS, `65/65` eq | Lexical only; requires explicit `json_quote` path decoding for cycles. |
| Composite reasoning & conflict rendering | `ContradictionAwareHybrid` (`exp_f`) | `26/30` (`0.867`) on `tier6_v2_opaque`, `0/49` atomic violations | `0.083` boundary on `hard_traps_v2`; `0/2` challenger `ordered_evidence`. |
| Vault-growth-stable retrieval + abstention | `RRF_SizeAwareGate` / `SizeAwareBM25` / `HybridCovMargin` | `0.7125` OOF F1 / `delta=0.000` across `+1600d` | High-overlap attribute traps still break (`ECE=0.4706`). |
| Blind graph traversal (equal budget) | `anti_hub_best_first` | `0.7542` (`724/960`, `8.75` avg expansions) | Fails hub-target (`15%` at `b=8`) & dead chains (`0%`). |
| Compression (explicit conditions) | `ConditionPreservingExtractor` (`exp_c2`) | `1.000` (`13/13` v1, `8/8` in-tree split), `8/8` budget | Fails paraphrased conditions (`0.125`) & smoke-test traps (`4/4` leaks). |
| Multi-agent governance | `DigestBoundPlusTrustedReplicationK2` + `FairReverifyQueue` | `0.000` false (non-colluding), `0.960` cold true (skewed) | `0.017` false under `colluding_compromised`; `0.085` at `75%` glossary cov. |

---

## 6. Failed Hypotheses

1. **Rejected:** `dfs_walker` generalizes (`62.5%` overall, `35%` cyclic 5-hop).
2. **Rejected:** Static `adaptive_frontier` (`44.2%`) or equal-budget `portfolio_anti_hub_bfs_sem` (`0.6448`) beats `anti_hub_best_first` (`0.7542`).
3. **Rejected:** Raw RRF rank scores can gate abstention (`0.1314` OOF F1).
4. **Rejected:** Model-free lexical retrieval alone handles high-overlap attribute traps (`0/8` hit target; OOF Platt `ECE=0.4706`; `ContradictionAwareHybrid` `0.083` boundary).
5. **Rejected:** Majority voting improves small-team truth (`0.508` vs `0.393` false belief at 5 agents).
6. **Rejected:** Naive freshness invalidation always reduces false beliefs (`5.8% → 7.9%` at `40%` bad receipts).
7. **Rejected:** `K=2` replication eliminates all forged/sybil false beliefs under collusion (`0.017` false rate when `5%` trusted nodes collude with `k_sybil=2`).
8. **Rejected:** Keyword-anchored `ConditionPreservingExtractor` generalizes to paraphrased conditions (`0.125`) or smoke-test traps (`4/4` leaks).

---

## 7. Architectural Recommendations

- **Adopt SQLite 3.54.1 FTS5 + pre-`LIMIT` tombstones + `WITH RECURSIVE` CTE** as the unified local index/lineage engine behind the immutable Markdown vault, incorporating Codex `4157155` file/revision drift detection and `0e9944d` FTS5 corruption recovery.
- **Keep typed lineage thin** (`SUPERSEDES`, `IMPROVES_ON` with branch/unverified barriers, `DEPENDS_ON`, `CONTRADICTS`) and canonicalize outputs (`active`, `dropped`, sorted `cycles`) for byte-level order invariance.
- **Pair `RRF_SizeAwareGate` / `SizeAwareBM25` with structured slot/negation guards** rather than letting a card renderer (`ContradictionAwareHybrid`) make abstention decisions.
- **Enforce `audit_label_id_correlation` & `audit_tier6_composite` in CI** on all benchmark packs (`label_id_leak == False`).
- **Require provenance-disjoint replication (`K>=2` across distinct causal lineages)** and receipt-gated cross-team glossary bridges to prevent Sybil/partial-alias false infection.

---

## 8. Statistical Limitations

- Authored Tier 1/6 sets (`n=20..56`, `n=30`) have wide Wilson 95% CIs; `>=60` independent isolate cases are needed for `>=95%` one-sided lower bounds (`0.05^(1/60) ≈ 95.13%`).
- `benchmarks/drafts/tier2_logs_heldout_v1/` is an **unexposed freshly-authored Tier 2 development split inside the agent tree**, NOT an independent external held-out benchmark.
- Multi-agent simulations (`exp_e*`) and traversal topologies (`exp_a*`) test relative failure modes under synthetic parameterization, not empirical human-team baselines.

---

## 9. Benchmark Weaknesses

1. Existing `tier1_*_v1.json` and `tier6_composite_v1.json` retain label-correlated IDs (`MI=1.0–3.23 bits`) — migrate all downstream evals to `*_v2_opaque.json`.
2. `benchmarks/drafts/MANIFEST.json` still needs updating for `v2_opaque`, `tier6_composite_v2_opaque`, and `tier2_logs_heldout_v1` (Codex `eval.preflight` notes `manifested=False`).
3. No dense embeddings / cross-encoder reranker evaluated (offline `$0` / no model-download boundary).
4. `procedural_gen.py` uses repetitive templates — valid for scaling/wiring, never for semantic quality claims.
5. `exp_f`'s `ContradictionAwareHybrid` fails `0/2` same-day chronology cases (`challenger_stress_v1` `ch_05`/`ch_06`) and `exp_c2` fails paraphrased conditions (`0.125`) — both motivate Wave 4 work.

---

## 10. Integration-Ready Prototypes

- `experiments/antigravity/rigor_utils.py` — canonical hashing, `wilson_ci`, `mean_std_ci`, `paired_bootstrap_diff`, guarded `record_experiment`
- `benchmarks/tools/audit_quality.py` — `audit_label_id_correlation` + `audit_tier6_composite`
- `experiments/antigravity/exp_g3_fts_cte_lineage.py` — SQLite 3.54.1 FTS5 + pre-`LIMIT` tombstones + recursive-CTE lineage (`65/65` parity)
- `experiments/antigravity/exp_f_tier6_scorer.py` — `eval/composite.py`-compatible scorer + atomic contradiction renderer (`0/49` violations)
- `research/tokenizer.py`, `benchmarks/tools/sanitize_ids.py`, `benchmarks/tools/validate_fixtures.py`, `benchmarks/tools/procedural_gen.py`

---

## 11. Reproduction Commands

```sh
python3 -m unittest -v
python3 -m experiments.antigravity.exp_a_traversal
python3 -m experiments.antigravity.exp_a2_traversal_adversarial
python3 -m experiments.antigravity.exp_a3_portfolio_traversal
python3 -m experiments.antigravity.exp_b_retrieval
python3 -m experiments.antigravity.exp_b2_cross_dataset
python3 -m experiments.antigravity.exp_b3_calibration_rrf_cost
python3 -m experiments.antigravity.exp_c_compression
python3 -m experiments.antigravity.exp_c2_condition_compression
python3 -m experiments.antigravity.exp_d_evolution
python3 -m experiments.antigravity.exp_d2_evolution_order
python3 -m experiments.antigravity.exp_e_multiagent
python3 -m experiments.antigravity.exp_e2_multiagent_adv
python3 -m experiments.antigravity.exp_e3_multiagent_forged_vocab
python3 -m experiments.antigravity.exp_f_tier6_scorer
python3 -m experiments.antigravity.exp_g_scale
python3 -m experiments.antigravity.exp_g2_rss_sqlite
python3 -m experiments.antigravity.exp_g3_fts_cte_lineage
python3 -m experiments.antigravity.exp_h_architectures
python3 -m experiments.antigravity.exp_i_codex_audit
```

---

## 12. Commit History (`review/fixtures`)

Run `git log --oneline 6fd02ef..HEAD` for full lineage (`f867704`, `2c9351b`, `c7fe296`, `3992bf3`, `b939af7`, `11fcf17`, `1ba4ec0`, `6827f24`, `f7a04d4`, plus Wave 3 commit).

---

## 13. Remaining Research Backlog

See [RESEARCH_BACKLOG.md](file:///Users/harsha/Harsha/Code/squirrel/Squirel-review/research/RESEARCH_BACKLOG.md) (`13` active Wave 4+ items `R16–R28`). Top active targets for Wave 4 (starting immediately):
- Fixing `exp_f` ordered-evidence chronology + coupling `ContradictionAwareHybrid` with `RRF_SizeAwareGate`/slot abstention (`R16`, `R17`).
- Structured slot/negation-mismatch model-free abstention on `tier1_hard_traps_v2_opaque` (`R17`).
- Unified SQLite 3.54.1 engine with Codex-style file-revision drift checks & FTS5 corruption recovery (`R18`).
- Disjoint-lineage collusion defense + receipt-gated glossary bridging (`R19`).
- Stagnation-triggered dynamic `anti_hub -> sem_best_first` traversal (`R20`).
- Paraphrase-generalized condition compression & smoke-trap suppression (`R21`).

---

## 14. Recommended Next 20 Experiments

1. **Wave 4 (`R16+R17`):** Unified `AbstentionGatedContradictionHybrid` combining `RRF_SizeAwareGate` + structured slot/negation checks + timestamp-priority packing on `tier6_v2_opaque`, `challenger_stress_v1`, and `tier1_hard_traps_v2_opaque`.
2. **Wave 4 (`R18`):** End-to-end SQLite 3.54.1 unified engine prototype adding Codex `4157155` `file_rev`/SHA-256 drift checks + `0e9944d` FTS5 corruption detection/rebuild + 10/10 competency evaluation up to 100k–250k notes.
3. **Wave 4 (`R19`):** Multi-agent collusion & partial-glossary mitigation (independent causal-lineage replication `K>=2` + dual-receipt alias bridge).
4. **Wave 4 (`R20`):** Stagnation-triggered dynamic `anti_hub -> sem_best_first` / `bfs` switch vs pure `anti_hub` and static `portfolio` under equal budget.
5. **Wave 4 (`R21`):** Paraphrase-generalized condition extractor + negative-outcome scope filter against `challenger_paraphrase_4` and `challenger_smoke_trap_4`.
6. **Wave 4 (`R22`):** End-to-end counterfactual utility simulation (`no_note` vs `retrieved_note` vs `gold_note`) across asymmetric error costs.
7. Update `benchmarks/drafts/MANIFEST.json` parity for `v2_opaque`, `tier6_composite_v2_opaque`, and `tier2_logs_heldout_v1` (flagged in-tree split).
8. Author 30+ more opaque `tier1_hard_traps` isolate cases to reach `n >= 60` (`>=95%` one-sided Wilson bound).
9. Author 10 external-style anonymized planning↔coding handoff pairs outside template phrasing.
10. Evaluate local open-weight embedding + cross-encoder reranker on `tier1_hard_traps_v2_opaque` (when download authorized).
11. Stress-test 500k–1M note SQLite FTS5 + CTE disk footprint, WAL checkpoints, and `PRAGMA mmap_size`.
12. Measure real `tiktoken` vs `squirel_offline_tok_v1` divergence distribution once `tiktoken` wheel is available offline.
13. Run independent human/external semantic grading on 15 multi-turn logs stored outside agent trees.
14. Pilot one external benchmark domain (`CoMemBench` / `COLLABMEM`) once download/Docker scope approved.
15. Test differential `Vault.write` batch/topological ingestion of `tier3_evolution_v2` against Codex `memengine`.
16. Benchmark multi-process SQLite WAL contention under 8–16 concurrent writer/reader processes with crash injection.
17. Test hierarchical L1/L2 token budgeting with dynamic per-note summary fallback when L2 exceeds budget.
18. Evaluate conflict-group detection on 3-way and 4-way conditional contradictions (not just pairs).
19. Run Python 3.12 parity check across all Wave 1–4 tools and experiments.
20. Produce final merged `docs/handoffs/antigravity-codex-diff.md` integration checklist for `Squirel` + `Squirel-review`.

---

## 15. What I Would Do With Another Eight Hours

1. Execute **Wave 4** (`R16–R22`) to resolve every Wave 3 failure mode exposed by our challengers (`ordered_evidence` `0/2`, `hard_traps` `0.083` boundary, `colluding_compromised` `0.017`, `cov=0.75` `0.085` false beliefs, `paraphrase` `0.125`, and unified SQLite drift/corruption recovery).
2. Expand opaque hard-trap isolate fixtures to `n >= 60` so one-sided 95% generalization bounds become statistically meaningful (`>95%` lower bound).
3. Update `benchmarks/drafts/MANIFEST.json` cleanly and verify 100% `eval.preflight` compatibility with Codex's `build/harness` `371a694`.
4. Benchmark 500k-note unified SQLite FTS5 + CTE scaling under bounded RAM/disk.

---

## Addendum — Wave 4 Snapshot & Final Wrap-Up (`2026-12-22 09:58 EST`)

Wrapped up cleanly on user `"Finish"` command (teamwork subagent terminated cleanly; Wave 3 committed at `bac3bd9` with **72/72 tests passing**; Wave 4 scripts and provenance-hashed JSON outputs saved below — note Wave 4 outputs passed JSON parsing & recorded `config_sha256`/`dataset_hashes`, pending independent Gate 2 code review and unit tests if integrated):

- **`exp_a4_dynamic_traversal.py`** (`out_exp_a4_dynamic_traversal.json`, `2026-12-22T10:38:20Z`): Across 8 reachable topologies × 30 seeds × 4 budgets `{8,12,16,24}` (`n=960`, `sem_acc=0.75`), `dynamic_anti_hub_to_sem` achieved `0.7958` recall and `dynamic_anti_hub_adaptive` `0.7865` (`dynamic_anti_hub_to_bfs` `0.7615`), beating static `portfolio_anti_hub_bfs_sem` (`0.6448`, paired diff `+0.1510`, 95% CI `[0.1260, 0.1771]`) and `anti_hub_best_first` (`0.7542`, paired diff `+0.0417`, 95% CI `[0.0260, 0.0583]`), with `240/240` unreachable stops.
- **`exp_b4_slot_abstention.py`** (`out_exp_b4_slot_abstention.json`, `2026-12-22T10:44:25Z`): `SlotGatedHybrid` (`frozen_t=0.9`) achieved `expanded_v2_opaque` 5-fold OOF `F1=0.7475` (`rec=0.6429`, `bnd=0.8929`), `hard_traps_v2_opaque` transfer `rec=0.8333` (`10/12`), `bnd=0.4167` (`5/12`) vs `ContradictionAwareHybrid` `bnd=0.0833`, `tier6_composite_v2_opaque=22/30` (`0.7333`), `challenger_stress_v1=6/6`, `unseen_slot_traps_v4 rec=0.8750`, `bnd=1.0000`, `unseen_tier6_probes_v4=6/8`.
- **`exp_c3_paraphrase_compression.py`** (`out_exp_c3_paraphrase_compression.json`, `2026-12-22T10:38:49Z`): `v1_clean cond_ret=1.0 (13/13)`, `cf_ret=0.9545`, `disc_kept=0`; `tier2_in_tree_dev_split` (in-tree dev split, **not** external held-out) `cond_ret=1.0 (8/8)`, `de_leaks=0`; `challenger_paraphrase cond_ret=1.0 (8/8)`; `adversarial_unseen cond_ret=1.0 (6/6)`, `smoke_kept=0`, `disc_kept=0`.
- **`exp_e4_collusion_lineage_bridge.py`** (`out_exp_e4_collusion_lineage_bridge.json`, `2026-12-22T10:41:21Z`): Under `untrusted_self_signed` (`25%` malicious, `agents=20`), `CausalLineageDisjointK2` cut Sybil false infection from `0.017`/`0.023` (`k_sybil=2`/`3`) → **`0.000`** (`sybil=0.000`, `true=0.822`); `ReceiptGatedTwoWayBridge` cut cross-team alias false rate from `0.085`/`0.113` (`10%`/`25%` bad) → **`0.000`** (`cross_recall=0.868` vs `LexicalOnly=0.299`).
- **`exp_g4_sqlite_unified_engine.py`** (`out_exp_g4_sqlite_unified_engine.json`, `2026-12-22T10:42:51Z`): `UnifiedSQLiteVaultEngine` (SQLite `3.54.1`) passed `exp_h=10/10`, `lineage_eq=67/67`, `10k` 1%-drift incremental sync `165.19 ms` vs rebuild `232.28 ms` (`parity=50/50`, `stale=0`), corruption recovery `3/3`, `100k` notes + `100k` edges warm P50 **`3.2855 ms`**, `0` leaks, `0` truncations, **`195.75 MB` RSS**.

### Final Wrap-Up Verification
- `python3 -m unittest -v` → **72/72 passed in `2.951s`** (prior to Wave 4 commit; no existing code or tests modified by Wave 4).
- All work remains local on `review/fixtures`; Codex's `build/harness` worktree untouched; `$0` incremental spend.
