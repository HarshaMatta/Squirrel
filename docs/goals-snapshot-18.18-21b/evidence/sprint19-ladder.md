# Sprint 19 • Progressive Long-Context Qualification Ladder

26 December 2026 · Antigravity · Engine tested: **`6fcecb395d121cd2ffbd71e957e03b5765deaff8`** · Pinned local Nomic (`0a109f422b47...`) · `$0` incremental spend · [Full data JSON](sprint19-ladder.json)

**Scope:** Retrieval, delivery, staleness, privacy, and latency across four progressive context lengths (`T0`–`T3`). No sealed holdout access, no production engine edits, and no automatic phase advance.

## Ladder Results Across Context Scales (8 Comparators)

| Tier | Avg Public Bytes (`×` window) | `no_memory` | `raw_head` (stale) | `raw_tail` (stale) | `bm25` / `dense` / `rrf` | **`squirrel` (`6fcecb3`)** | Warm ms | Cold ms | Cache Size |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **T0** (`n=5`) | 5.9 KB (`0.2×`) | 0/5 | 5/5 (`2`) | 5/5 (`2`) | 5/5 each | **5/5 (`0` stale, `0` disc)** | **11.13** | 253.1 | 25 |
| **T1** (`n=5`) | 32.0 KB (`1.3×`) | 0/5 | 4/5 (`2`) | 4/5 (`1`) | 5/5 each | **5/5 (`0` stale, `0` disc)** | **21.51** | 996.8 | 125 |
| **T2** (`n=5`) | 126.2 KB (`5.1×`) | 0/5 | **0/5** (`1`) | **0/5** (`0`) | 5/5 each | **5/5 (`0` stale, `0` disc)** | **47.86** | 3,764.5 | 485 |
| **T3** (`n=2`) | 577.1 KB (`23.5×`) | 0/2 | **0/2** (`0`) | **0/2** (`0`) | 2/2 each | **2/2 (`0` stale, `0` disc)** | **163.33** | 16,894.5 | **2,048 (cap)** |

Total live embedding workload: `249` requests, `7,578` inputs, `532,840` tokens, `57.1 s` total embed time (`$0`). All `17/17` tasks achieved `cold_warm_parity = True`, `R@10 = 100%`, `nDCG@10 = 1.0000`, `MRR@10 = 1.0000`, `0` stale deliveries, `0` restricted disclosures, and `ref == 0` expanded cleanly on every long `bugfix` and `handoff` task (`6` total `ref == 0` expansions across `T0`–`T2`).

## Three Concrete Findings

1. **Clear architectural advantage over raw chronology once history exceeds `24,576` bytes:** At `T2` (`126 KB`, `5.1×` over window), both `raw_head` and `raw_tail` collapsed to **`0/5 (0%)` complete delivery**, while Squirrel delivered **`5/5 (100%)` in `2.16 KB`** (`11×` smaller than the `24.4 KB` truncated window) with zero stale v1/v2 leakage (vs. `5` stale deliveries in `raw_head` and `3` in `raw_tail` across `T0`–`T2`).
2. **Real `T3` cache-cap scaling bottleneck discovered (`>2,048` sources):** At `T3` (`577 KB`, `2,204+` sources), `Index.cache`'s hard-coded `2,048`-entry cap evicted ~156 entries on every warm query, pushing warm latency from **`47.86 ms` (`T2`) → `163.33 ms` (`T3`, above the `100 ms` target)** and cold ingestion+embedding to **`16.9 s`**.
3. **Honest benchmark-difficulty gap:** Because all 5 initial competencies used clear matching vocabulary, `bm25`, `dense`, and `rrf` also scored `17/17 (100%)`. To discriminate between lexical, dense, fusion, and Squirrel in **Sprint 20**, add harder **paraphrase / zero-lexical-overlap / conflicting-authority / multi-hop** scenarios plus real sender→receiver generation (dual receivers: `qwen3:4b` + a stronger second receiver).

## Verification & Manifests
- Worktree: `SquirrelSprintWork/sprint19-qual` (`ladder_generator.py`, `comparators.py`, `test_sprint19.py`, `run_sprint19.py`)
- Unit tests: `test_sprint19` **3/3 passed** (`0.518 s`), checking tier byte sizes, `<10%` max 6-word header fraction (zero majority-header boilerplate), zero overlap with 833 S12–S18 dev fixtures, visible-spec sufficiency, executable `invoice_prorate` positive/negative controls, and `T1` raw-truncation failure.
- Ladder manifest SHA-256: `6a0bb81b4447a661ae61a98ee2487ede193aadaeb2616a07e3911130e978f313`.
- Private manifest (`SquirrelSprintWork/sprint19-private/checksums.json`): `6bd6801c8b2f313465108d9ffe11ffa29f10a10d901f39e3c433be4d32f11735`.
