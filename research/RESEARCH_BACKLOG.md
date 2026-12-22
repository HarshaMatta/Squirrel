# Project Squirel — Dynamic Research Backlog (Nightshift 03, Wave 3 → Wave 4+)

- **Start:** `2026-12-22T00:14:32-05:00` (`2026-12-22T05:14:32Z`)
- **Stop Condition:** Updated per user instruction (`2026-12-22T05:22:47Z`) — continuous autonomous research across Wave 3, Wave 4, Wave 5+ with incremental local commits until available usage/credits are exhausted.
- **Branch:** `review/fixtures` (`f7a04d4` → Wave 3)
- **Rule:** Maintain >= 10 meaningful unresolved opportunities in `research/RESEARCH_BACKLOG.md` and prioritize information gained per experiment without duplicating Waves 1–3.

## Completed (Waves 1–3)
- **R01–R03 (Wave 1–3 A/A2/A3):** Traversal falsification (`dfs_walker` 62.5%, `anti_hub` hub-target/dead-chain failure, equal-budget `exp_a3` portfolio vs `anti_hub_best_first` 0.6448 vs 0.7542).
- **R04–R06 (Wave 1–3 B/B2/B3):** Hard-trap ceiling (`0/8`), label-ID leak (`audit_label_id_correlation`), RRF magnitude gate rescue (`0.1314 -> 0.7125` OOF F1), OOF asymmetric cost calibration, L1 vs L2 downstream efficiency.
- **R07–R08 (Wave 1–3 C/C2):** `ConditionPreservingExtractor` (`1.000` explicit condition retention on `tier2_v1` + freshly authored in-tree split `tier2_logs_heldout_v1`, failing `0.125` on paraphrased conditions & `4/4` on smoke-test traps).
- **R09–R10 (Wave 1–3 D/D2/G3):** Transitive `IMPROVES_ON` closure + barriers, canonical set/byte order invariance across 50 seeds (`1` variant vs `11` raw cycle variants), SQLite 3.54.1 recursive-CTE equivalence (`65/65`).
- **R11 (Wave 1–3 E/E2/E3):** 2–100 agent sims across tampered/self-signed/prompt-injected threats, `colluding_compromised` (`0.017` residual false rate), `AliasGlossaryBridge` (`0.265->0.916` recall, `0.085` false rate at `75%` cov), `ReceiptPlusFairReverifyQueue`.
- **R12 (Wave 1–3 F):** `tier6_composite_v2_opaque.json` (`n=30`), `exp_f` scorer (`26/30` `ContradictionAwareHybrid`), atomic conflict-group budgeting (`0` violations).
- **R13–R15 (Wave 1–3 G/G2/G3/H/I):** SQLite FTS5 + tombstone pre-`LIMIT` (`0.3145 ms` P50, `157.67 MB` RSS at 100k notes + 100k edges), Codex `371a694` read-only differential audit (`exp_i`).

## Active Backlog (Wave 4+ High-Value Opportunities, >= 10 Items)

| ID | Track | Question / Hypothesis | Status | Priority |
|---|---|---|---|---|
| R16 | F • Tier 6 / Ordered | Why did `ContradictionAwareHybrid` fail `0/2` `challenger_stress_v1` `ordered_evidence` (`ch_05`, `ch_06`) and `4/30` `tier6_composite_v2_opaque` cases (`c_d46fa7237e`, `c_a4375a70c6`, `c_360c90e040`, `c_7ce3758d19`), and does a unified abstention-gated + chronological-budgeted renderer fix both without hurting `tier1_hard_traps_v2_opaque` (`0.083` boundary)? | Pending (Wave 4) | High |
| R17 | B • Abstention / Traps | Can deterministic **structured slot-mismatch / negation-polarity extraction** (version, scope, polarity, entity-attribute binding) break the `0/8` model-free ceiling on `tier1_hard_traps_v2_opaque` (`boundary >= 0.85` at `recall >= 0.75`) where lexical BM25/RRF fails (`ECE=0.47`)? | Pending (Wave 4) | High |
| R18 | G • SQLite Unified Engine | Does a **single unified SQLite 3.54.1 engine** (FTS5 + pre-`LIMIT` tombstones + recursive-CTE lineage + `file_rev`/content-hash drift check + FTS5 corruption recovery modeled after Codex `4157155`/`0e9944d`) achieve full 10/10 competency parity with zero Python in-memory graph overhead up to 100k–250k notes? | Pending (Wave 4) | High |
| R19 | E • Multi-Agent Collusion | Under `colluding_compromised` (`5%` bad trusted + `k_sybil=2`, `0.017` false rate) and partial glossary (`cov=0.75`, `0.085` false rate), do **disjoint-lineage/provenance independence checks + dual-receipt cross-team bridge gates** eliminate residual false beliefs without collapsing cross-team recall? | Pending (Wave 4) | High |
| R20 | A • Dynamic Traversal | Since static `portfolio` lost to `anti_hub_best_first` (`0.6448` vs `0.7542`), can a **two-phase bandit / stagnation-triggered switch** (`anti_hub` first, switching to `sem_best_first` or `bfs` only upon dead-chain/hub-trap signals) beat both on combined Wave 1 + Wave 2 adversarial topologies under strict equal budget? | Pending (Wave 4) | High |
| R21 | C • Compression / Traps | Can a **paraphrase-generalized condition linker + outcome-scope smoke-test filter** break the `0.125` paraphrase condition-retention collapse and `4/4` smoke-trap leak exposed by `exp_c2` challengers while preserving `1.000` on `tier2_v1` & `tier2_logs_heldout_v1`? | Pending (Wave 4) | High |
| R22 | H • End-to-End Counterfactual | On a counterfactual simulation (`no_note` vs `retrieved_note` vs `gold_note` across Tier 1 hard traps, Tier 2 logs, and Tier 6 composite), how often does **wrong/unqualified retrieval (`boundary` miss) hurt more than empty abstention** as a function of asymmetric error cost? | Pending (Wave 4) | High |
| R23 | F • Benchmark / Manifest | Update / validate `benchmarks/drafts/MANIFEST.json` parity for `v2_opaque`, `tier6_composite_v2_opaque`, and `tier2_logs_heldout_v1` (explicitly marked in-tree dev split) and author external-style multi-turn planning↔coding handoff fixtures. | Pending | Medium |
| R24 | B • Dense / Cross-Encoder | Evaluate local open-weight dense embedding + cross-encoder reranker on `tier1_hard_traps_v2_opaque` and `tier6_composite_v2_opaque` once model downloads are authorized. | Blocked (`$0` / no model download) | High |
| R25 | C • Human Semantic Grading | Run independent human/external semantic grading on 15 held-out multi-turn logs stored outside agent repositories (fixing synthetic proxy bias). | Blocked (external data) | High |
| R26 | G • 500k–1M FTS5 Stress | Measure 500k–1M note SQLite FTS5 + CTE disk footprint, WAL checkpoint latency, and `PRAGMA mmap_size` cold-start behavior within safe RAM/disk caps. | Pending | Medium |
| R27 | B • Tokenizer Parity | Measure `tiktoken` (`cl100k_base`) vs `squirel_offline_tok_v1` token-count divergence distribution across Tier 1/2/6 packs once `tiktoken` wheel is available offline. | Blocked (offline env) | Low |
| R28 | F • External Pilot | Pilot one external domain benchmark (`CoMemBench` / `COLLABMEM`) once external download/Docker scope is authorized. | Blocked (external download) | Medium |
