# Sprint 19b • `T3` cache-cap fix (`7.9×` speedup) & harder discriminating suite

26 December 2026 · Antigravity · Cache fix commit `71ca028` (detached `sprint19b-cache` from `6fcecb3`) · Pinned local Nomic (`0a109f422b47...`) · `$0` spend · [Full data JSON](sprint19b-results.json)

## 1. Experiment A — `T3` `Index.cache` Capacity A/B (`577 KB`, `2,204+` sources)

Made `Index(provider=None, *, max_cache=None)` configurable (validates `int` in `[64, 65536]`, reads optional `SQUIRREL_HYBRID_CACHE_MAX`, defaults to `2048` for backwards compatibility). Passed `8/8` cache tests (`0.080 s`).

| `max_cache` | Cache Size After | Cold ms | Warm Avg ms (3 runs) | Warm Embed Inputs / Query | Complete |
|---:|---:|---:|---:|---|---:|
| `2048` (old default) | `2,048` (evicting) | 16,798.5 | **1,397.16** | `[157, 158, 157]` | 1/1 |
| **`4096` (fix)** | **`2,205` (no eviction)** | 16,887.9 | **`176.53` (`7.9×` faster, `−87.4%`)** | **`[1, 1, 1]` (query only)** | **1/1** |

- **New profiling insight:** Even with `100%` document cache hit (`[1, 1, 1]` query-only embeds), warm latency at `2,205` × 768-dim docs is `176.5 ms` — the remaining cost is pure-Python exact cosine scan + per-query BM25 tokenization. (Relevant when scaling beyond `~1,500` docs.)

## 2. Experiment B — Harder Discriminating Suite (`T1` `32 KB` & `T2` `126 KB`, `10` tasks × `8` arms)

| Arm | Complete (`n=10`) | Recall@10 | nDCG@10 | MRR@10 | Stale |
|---|---:|---:|---:|---:|---:|
| `no_memory` | 0/10 (0%) | 0.00% | 0.0000 | 0.0000 | 0 |
| `raw_head` | 4/10 (40%) | 5.00% | 0.0218 | 0.0167 | **2** |
| `raw_tail` | 4/10 (40%) | 5.00% | 0.0218 | 0.0167 | 0 |
| `bm25` | 8/10 (80%) | 90.00% | 0.9226 | 1.0000 | 0 |
| `dense` | 8/10 (80%) | 90.00% | 0.9226 | 1.0000 | 0 |
| `rrf` | 8/10 (80%) | 90.00% | 0.9226 | 1.0000 | 0 |
| **`squirrel`** | **8/10 (80%)** | **90.00%** | **0.9226** | **1.0000** | **0** |
| `oracle` | 10/10 (100%) | 100.00% | 1.0000 | 1.0000 | 0 |

- **Repeated-record guard (`repeated_valid_pair`):** **`100%`** on both `T1` and `T2` (both identical legitimate records delivered — no `D`/`Q` collapse).
- **Real failure diagnosed (`hybrid_dual_fact`, missed at BOTH `T1` and `T2` by all 4 retrievers):**
  - Query: *"What is the backup retention duration and which bucket uses code KRM-5582?"*
  - `hp_dual_id` (`KRM-5582`): **`bm25` rank `1`**, **`dense` rank `1`**
  - `hp_dual_sem` (zero-overlap paraphrase `"three calendar weeks"`): **`bm25` rank `None`**, **`dense` rank `18`**
  - **Root cause:** A compound query containing a rare exact code anchors *both* BM25 and dense cosine onto the code, burying the paraphrased second clause outside top-10. This motivates testing **multi-part query decomposition** in Sprint 20 rather than ranking tweaks.

## Artifacts
- Cache fix commit: `71ca028a17720a91689de6ed3fa8f89b827ec572` (detached `SquirrelSprintWork/sprint19b-cache`; `12f5e9b` & `6fcecb3` untouched)
- Hard suite & runner: `SquirrelSprintWork/sprint19-qual/{hard_tasks.py,run_sprint19b.py}`
- Private manifest (`sprint19b-private/checksums.json`): `81d87b96d837939e02b71ac8b97e7050d0095bae3af831a7cc5e74caef547066`
