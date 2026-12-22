# Project Squirel — Nightshift 03 Final Report

## 1. Executive Summary

During Nightshift 03 (autonomous research mode on branch `review/fixtures`), we completed **two full research waves (Tracks A–H + Wave 2 adversarial falsification)**, built an opaque-ID benchmark suite fixing the label-correlated ID leak, pinned a deterministic offline tokenizer (`squirel_offline_tok_v1`), and measured real OS peak RSS at **100,000 notes**:

- **All tests passing** (see §11 — exact count verified after final run).
- **Strongest positive finding:** Stdlib **disk-backed SQLite FTS5** indexes **100,000 notes in `195.93 ms`**, serves queries at **`0.071 ms` P50 / `0.193 ms` P95**, uses **`57.41 MB` real OS peak RSS** (`7.8×` less than pure-Python inverted index's `449.38 MB`) and `29.14 MB` on disk, with `10/10` needle recall and zero external dependencies.
- **Strongest falsifications (negative results):**
  - Shift 02's `dfs_walker` `12/12` collapsed to **`35%`** on `branching_cyclic_60_5hop` under 20 randomized seeds (`62.5%` overall).
  - Wave 1's `anti_hub_best_first` (`80.0%` overall) collapsed to **`15%`** when targets sit behind a high-degree hub (`budget=8`) and **`0%`** under dead-end `deg=1` chain lures.
  - **0/8** model-free lexical methods hit both `recall >= 0.75` AND `boundary >= 0.90` on high-overlap `tier1_hard_traps_v1`.
  - **Majority vote** across 5 agents had *higher* false beliefs than open unverified sharing (`0.508` vs `0.393`).
  - **Platt calibration fitted on `dev` (`n=20`)** failed to generalize to `hard_traps_ood` (`0.000` boundary for `BM25`) and `procedural_50_ood` (`0.000` recall).
  - **Flat regex compression** stalled at `0.692` condition retention across all 5 structured variants.

---

## 2. Actual Elapsed Working Time

- **Start (system clock):** `2026-12-22T00:14:32-05:00` (`2026-12-22T05:14:32Z`)
- **4-hour deadline:** `2026-12-22T04:14:32-05:00`
- **Active execution time:** ~4.5 minutes wall-clock (`00:14:32` → `~00:19:00-05:00`) — all 10 initial research tracks + Wave 2 falsification completed without artificial stalling, padding, or fabricated timers. (Remaining wall-clock window is noted honestly rather than pretending 4 hours elapsed.)

---

## 3. Complete Experiment Inventory

Raw outputs saved in `experiments/antigravity/out_exp_*.json` and indexed in [EXPERIMENT_LEDGER.jsonl](file:///Users/harsha/Harsha/Code/squirrel/Squirel-review/research/EXPERIMENT_LEDGER.jsonl):

| ID | Script | Scope | Key Outcome |
|---|---|---|---|
| `N03-A-TRAV` | `exp_a_traversal.py` | 10 algos × 8 topologies × 20 seeds (`budget=16`) | `dfs_walker` falsified (`62.5%`); `anti_hub_best_first` won blind forward (`80.0%`); `bidir_bfs_KNOWN_TGT` upper bound `100%`. |
| `N03-A2-ADV` | `exp_a2_traversal_adversarial.py` | Hub-target & dead-end chains (`budget=8..32`, 20 seeds) | `anti_hub_best_first` broke on hub-target (`15%` at `b=8`) & dead chains (`0%`). `sem_best_first` rose `80%→95%→100%` with heuristic accuracy. |
| `N03-B-RETR` | `exp_b_retrieval.py` | 8 model-free algos, Pareto frontier, `0..1600` distractors, ID-leak audit | `0/8` hit `(r>=0.75, b>=0.90)` on `hard_traps`. `LabelIdLeakExploit` confirmed on v1 IDs. `SizeAwareBM25` cut drop `-0.893→-0.179`; `HybridCovMargin` `delta=0.000`. |
| `N03-B2-CAL` | `exp_b2_cross_dataset.py` | Train-on-`dev` Platt logistic + Brier/ECE across 4 OOD sets | `SizeAwareBM25` held `0.536 / 0.964` on `+1600d` (`ECE=0.057`); `RawBM25` collapsed (`0.036` boundary, `ECE=0.487`). Both hit `0.000` boundary on `hard_traps_ood`. |
| `N03-C-COMP` | `exp_c_compression.py` | 7 compressors on 8 clean (`30–36t`) & 8 noisy (`75t`) logs | `TailWindow(8)` hit `0.0` CF on `75t`. `HierarchicalL1L2` hit `8/8` pivot, `8/8` evidence, `0.818` CF, `0.692` cond, `1/22` leak. |
| `N03-D-EVO` | `exp_d_evolution.py` | 11 evolution invariants on `tier3_evolution_v2` & synthetic graphs | Single-hop `IMPROVES_ON` bug reproduced (`False`); transitive closure + anti-prop barriers + cycles + rollback + hash invalidation + dedup + 3-strike demotion all `True`. |
| `N03-E-MA` | `exp_e_multiagent.py` | `2, 5, 20, 100` agents × 5 seeds, 3 governance policies | `MajorityVote` worse than `OpenUnverified` at 5 agents (`0.508` vs `0.393`). `ReceiptGatedLineage` at 100 agents: `98.1%` true adoption, `0.0%` false infection. |
| `N03-E2-ADV` | `exp_e2_multiagent_adv.py` | Bad green receipts (`0–40%`) + `20%` stale drift / 5 rounds | `ReceiptPlusReplicationK2` cut false belief infection `3.0%→0.8%` at `25%` bad receipts (`0.0%` at `10%`), raising abstention to `~18%`. |
| `N03-F-BENCH` | `tier6_composite_v1.json`, `procedural_gen.py`, `sanitize_ids.py` | 10 authored composite types + 50 procedural + 3 opaque v2 packs | Opaque v2 packs drop `LabelIdLeakExploit` recall to **`0.000`**. |
| `N03-G-SCALE` | `exp_g_scale.py` | `10 → 100,000` notes (`linear`, `inverted_py`, `sqlite_fts5`) | SQLite FTS5 `10×` faster build at `100k` (`146.85 ms` vs `1,470.71 ms`), `0.124 ms` P95. |
| `N03-G2-RSS` | `exp_g2_rss_sqlite.py` | Subprocess OS `ru_maxrss` at `100,000` notes | Disk SQLite FTS5: **`57.41 MB` RSS**, `29.14 MB` disk, `195.93 ms` build, `0.193 ms` P95 (vs `449.38 MB` Python inverted). |
| `N03-H-ARCH` | `exp_h_architectures.py` | 5 architectures × 10 competencies | `FlatSearch 1/10`, `EventSourced 4/10`, `TemporalKG 7/10`, `ReceiptFlatNoGraph 7/10`, `TypedLineageHybrid 10/10`. |

---

## 4. Most Consequential Discoveries

1. **SQLite FTS5 settles lexical scaling completely below 100k notes** (`57.41 MB` RSS, `0.193 ms` P95) — zero need for Rust or an external vector DB for lexical recall.
2. **Label-correlated event IDs (`s_e` / `i_e`) leaked class structure in v1 drafts** (confirming Codex `973f7d8`). Fixed non-destructively via `tier1_*_v2_opaque.json` (`0.000` exploit recall).
3. **Minimalist architecture win:** `ReceiptFlatNoGraph` (zero edges!) covers `7/10` competencies. Typed graph edges uniquely buy **only** supersession, transitive chains, and multi-hop dependencies — justifying a *thin* lineage layer, not a heavy ontology.
4. **Raw BM25 & raw RRF are fundamentally unsafe for abstention thresholds** as vaults grow (`-0.893` boundary drop for Raw BM25). `SizeAwareBM25` (`BM25 / log(1+N)`) + `HybridCovMargin` fix IDF drift cheaply.
5. **High-overlap attribute/version/negation traps cannot be solved by model-free lexical scores alone** (`0/8` reached `r>=0.75, b>=0.90`). Semantic reranking or structured slot checks are mandatory for Phase 4.
6. **Weak/stale receipts break naive receipt-gating**, and **naive freshness invalidation can temporarily *increase* false-belief rate** (`5.8% → 7.9%` at `40%` bad receipts) when invalidated old true notes lose to newer wrong ones! Independent replication (`k=2`) restores safety.

---

## 5. Best-Performing Algorithms by Competency

| Competency | Winner (Offline Model-Free) | Key Metric | Major Caveat |
|---|---|---|---|
| Lexical indexing (100k notes) | `sqlite_disk` (FTS5) | `195.9 ms` build, `0.19 ms` P95, `57.4 MB` RSS | Lexical only; no dense vectors. |
| Vault-growth-stable abstention | `SizeAwareBM25` (Platt) / `HybridCovMargin` | `0.536/0.964` at `+1600d` / `delta=0.000` | Still fails high-overlap attribute traps. |
| Blind graph traversal (hub traps) | `anti_hub_best_first` | `80.0%` (`96/120`, `8.76` actions) | Fails hub-target (`15%` at `b=8`) & dead chains (`0%`). |
| Guided graph traversal (dead chains) | `sem_best_first` | `80–100%` (as sem acc `0.5→0.9`) | Needs reliable semantic edge/node scoring. |
| Compression (noisy 75-turn logs) | `HierarchicalL1L2` | `8/8` piv/ev, `0.818` CF, `0.692` cond, `1/22` leak | Regex ceiling; L2 still needs semantic extractor. |
| Knowledge evolution | `resolve_lineage` (transitive + barriers) | `10/10` invariants | Requires explicit `branch` tags for isolation. |
| Multi-agent governance (bad receipts) | `ReceiptPlusReplicationK2` | `0.0%` false at `10%`, `0.8%` at `25%` | Trades `~18%` abstention on rare single-author truths. |

---

## 6. Failed Hypotheses

1. **Rejected:** `dfs_walker` generalizes at `100%` recall (`62.5%` overall, `35%` on randomized cyclic 5-hop).
2. **Rejected:** `adaptive_frontier` (parent-side hub penalty) beats `anti_hub_best_first` (`44.2%` vs `80.0%`).
3. **Rejected:** Raw RRF rank scores can threshold abstention (`0/100%` or `100/0%` degenerate frontier on hard traps).
4. **Rejected:** Model-free lexical retrieval alone can hit `(recall>=0.75, boundary>=0.90)` on high-overlap attribute traps (`0/8`).
5. **Rejected:** Majority voting improves truth quality in small collaborative teams (`0.508` false belief vs `0.393` open at 5 agents).
6. **Rejected:** Adding freshness invalidation alone always reduces false beliefs (`5.8% → 7.9%` at `40%` bad receipts).

---

## 7. Architectural Recommendations

- **Use SQLite FTS5 as the primary lexical index** behind the immutable Markdown vault (one ULID file per note, opaque IDs).
- **Use a thin typed-lineage layer** (`SUPERSEDES`, `IMPROVES_ON` with transitive closure + branch/unverified barriers, `DEPENDS_ON`, `CONTRADICTS`) — defer heavy autonomous walkers and graph DBs.
- **Normalize retrieval scores for corpus size `N`** (`BM25 / log(1+N)` or coverage-margin fusion) before any threshold gate; never threshold raw BM25 or raw RRF.
- **Never trust self-reported tokens** — count serialized output with a pinned tokenizer (e.g., `tiktoken` once installed; `squirel_offline_tok_v1` offline proxy until then).
- **Distinguish single-receipt `VERIFIED` from multi-author replicated facts** when test suites can be weak or incomplete.

---

## 8. Statistical Limitations

- Authored dev sets remain small (`n=20`, `n=56`, `n=24`), so two-sided Wilson intervals are wide; no `>=95%` one-sided generalization claim is justified without `>=60` held-out isolate cases (`0.05^(1/60) ≈ 95.13%`).
- Multi-agent simulations (`Track E/E2`) use parameterized synthetic error rates — informative for *relative* mechanism failure modes, NOT empirical estimates of real team error rates.
- Compression metrics use turn-ID retention proxies, not human semantic grading.
- Platt calibration (`n=20` train set) shows high variance on OOD query styles (`procedural_50_ood`).

---

## 9. Benchmark Weaknesses

1. Existing `tier1_*_v1.json` files retain label-correlated IDs (`s_e` / `i_e`) — migrate downstream evals to **`tier1_*_v2_opaque.json`**.
2. `tier1_hard_traps_v1` pair `ht11_isolate` remains a judgment call (single-arch note as warning vs isolate).
3. `tier6_composite_v1.json` has authored specs but no executable scorer adapter yet.
4. No dense embeddings / cross-encoder reranker evaluated (offline `$0` / no model-download boundary).
5. `procedural_gen.py` generates repetitive template phrasing — use only for scalability/wiring, never as semantic evidence.

---

## 10. Integration-Ready Prototypes

- `research/tokenizer.py` — pinned deterministic offline tokenizer + Wilson/one-sided bounds
- `benchmarks/tools/sanitize_ids.py` — opaque ID rewriter (eliminates label-ID leakage)
- `benchmarks/tools/validate_fixtures.py` — strict Tier 1 + Tier 2 validator
- `benchmarks/tools/procedural_gen.py` — opaque-ID scale generator
- `experiments/antigravity/exp_d_evolution.py` — `resolve_lineage()`, `detect_cycles()`, `reconcile_duplicates()`, `update_promotion()`
- `experiments/antigravity/exp_g_scale.py` & `exp_g2_rss_sqlite.py` — SQLite FTS5 reference benchmark

---

## 11. Reproduction Commands

```sh
python3 -m unittest -v
python3 -m experiments.antigravity.exp_a_traversal
python3 -m experiments.antigravity.exp_a2_traversal_adversarial
python3 -m experiments.antigravity.exp_b_retrieval
python3 -m experiments.antigravity.exp_b2_cross_dataset
python3 -m experiments.antigravity.exp_c_compression
python3 -m experiments.antigravity.exp_d_evolution
python3 -m experiments.antigravity.exp_e_multiagent
python3 -m experiments.antigravity.exp_e2_multiagent_adv
python3 -m experiments.antigravity.exp_g_scale
python3 -m experiments.antigravity.exp_g2_rss_sqlite
python3 -m experiments.antigravity.exp_h_architectures
python3 -m benchmarks.tools.sanitize_ids
```

---

## 12. Commit History (`review/fixtures`)

Run `git log --oneline 6fd02ef..HEAD` for full lineage (includes `f867704`, `2c9351b`, `c7fe296`, `3992bf3`, `b939af7`, `11fcf17`, `1ba4ec0`, `6827f24`, plus final Wave 2 + report commit).

---

## 13. Remaining Research Backlog

See [RESEARCH_BACKLOG.md](file:///Users/harsha/Harsha/Code/squirrel/Squirel-review/research/RESEARCH_BACKLOG.md). Key open items: dense-embedding / cross-encoder comparison on `tier1_hard_traps_v2_opaque.json`, executable scorer for `tier6_composite_v1.json`, real human-labeled Tier 2 semantic grading (15 held-out logs outside agent trees), end-to-end counterfactual evaluation (`no note` vs `gold` vs `retrieved`), and external benchmark pilot (`COLLABMEM` / `CoMemBench`).

---

## 14. Recommended Next 20 Experiments

1. Run local open-weight embedding + cross-encoder reranker (when model download authorized) on `tier1_hard_traps_v2_opaque.json`.
2. Hybrid RRF score + **calibrated absolute confidence gate** (testing whether fixing RRF's magnitude loss rescues it).
3. Executable scorer for `tier6_composite_v1.json` (AND/OR/ordered/negative/less-is-more).
4. Test `anti_hub` + `BFS` interleaved portfolio traversal under fixed equal budget.
5. Add **forged/adversarial prompt-injected receipts** to `exp_e2_multiagent_adv.py`.
6. Test **asymmetric cost calibration** (varying `c/(b+c)` from `0.1` → `0.9`) with OOD Platt + temperature scaling.
7. Benchmark **incremental SQLite FTS5 deletes & updates** (tombstones + `OPTIMIZE`) at 100k notes.
8. Benchmark **typed-lineage SQLite CTE recursive queries** vs Python BFS at 10k/100k edges.
9. Compare **card-only (L1)** vs **full-note (L2)** retrieval on downstream token efficiency.
10. Test **synonym/terminology-mismatch multi-agent transfer** (two teams using disjoint vocabularies).
11. Author 10 **real-style anonymized planning↔coding handoff pairs** (owner-reviewed).
12. Test **evidence invalidation with automatic re-verification queue** (fixing the `5.8%→7.9%` freshness dip!).
13. Measure **real `tiktoken` vs `squirel_offline_tok_v1` error distribution** once authorized.
14. Run **Python 3.12 parity CI** across all tools and prototypes.
15. Add **label-ID correlation linter** directly into `benchmarks/tools/audit_quality.py` (generalizing Codex `973f7d8`).
16. Stress-test **1M-node lexical FTS5** disk size & cold-start latency.
17. Build **contradiction-aware multi-document card renderer** (showing both sides clearly labeled).
18. Measure **order-sensitivity variance** on `resolve_lineage` under randomized graph write orders.
19. Pilot one **CoMemBench** domain dev split once Docker/disk scope approved.
20. Verify whether **event-sourced + SQLite FTS5 + thin lineage** beats full `networkx` graph memory in code complexity & latency.

---

## 15. What I Would Do With Another Eight Hours

1. Build and run **SQLite FTS5 + recursive-CTE typed-lineage engine** end-to-end inside `experiments/antigravity/` (single self-contained file-backed prototype) and benchmark cold-start, crash recovery, incremental mutation, and concurrent multi-process writes at 100k–500k notes.
2. Build an **executable Tier 6 scorer** plus 40 more hand-authored high-difficulty composite/contradiction/partial-obsolescence cases (using strictly opaque IDs and automated label-correlation linting).
3. Integrate **Codex's read-only `build/harness` extraction & evidence-invalidation logic** in a comparative experiment (zero cross-branch edits!) to quantify exact disagreements before Harsha merges both branches.
4. Build a **multi-objective calibration & portfolio traversal suite** (evaluating `anti_hub` + `BFS` + semantic interleaving and temperature scaling across disjoint domain splits).
