# Sprint 21b • Opt-In RRF Fusion (`SQUIRREL_HYBRID_FUSION=rrf`) A/B Test

26 December 2026 · Antigravity · Commit: `4f414306d6d209772d617d83d9902f4b37d31856` (detached `sprint21b-rrf` on `71ca028a17720a91689de6ed3fa8f89b827ec572`) · Pinned local Nomic (`0a109f422b47...`) · `$0` spend · [Full data JSON](sprint21b-rrf-ab.json)

> **Scope & Design:** Added opt-in `rrf_merge(lexical, semantic, *, limit=8, c=60)` to `memengine/v2/hybrid.py` gated by `SQUIRREL_HYBRID_FUSION=rrf`. When unset or empty, default alternating `hybrid.merge` is unchanged. Deduplicates within each stream, preserves single-stream fallback, and breaks exact score ties deterministically by best semantic rank, then lexical rank, then key. Default `12f5e9b5` and all historical worktrees remain untouched.

## Verification

- **Unit tests (`sprint21b-rrf`):** `373/373` passed (`9.929 s`), including `11/11` targeted (`test_rrf_optin`, `test_cache_capacity`, `test_pending_reuse`, `test_service_union`, `0.079 s`).
- **Safety:** `0` stale deliveries and `0` restricted disclosures across all `Sprint 20` arms (`interleave`, `rrf`, `rrf_decomp`).

## A/B Results Across Three Suites

### 1. `S18.10` Real-Prose Handoff Transfer (`48` Live Searches, Strict `expansion_render.py`)

| Slice | `interleave` Deliv / MRR@10 | `rrf` (`c=60`) Deliv / MRR@10 | Delivered W / L / T | MRR@10 Δ (W / L / T) |
|---|---:|---:|---:|---:|
| Direct (`n=12`) | `12/12` / `0.958333` | `12/12` / `0.958333` | `0 / 0 / 12` | `0.000000` (`1 / 1 / 10`) |
| Paraphrase (`n=12`) | `11/12` / `0.661111` | **`12/12` / `0.763194`** | **`1 / 0 / 11`** | **`+0.102083` (`4 / 0 / 8`)** |
| **All (`n=24`)** | `23/24` / `0.809722` | **`24/24` / `0.860764`** | **`1 / 0 / 23`** | **`+0.051042` (`5 / 1 / 18`)** |

- Recovered the sole remaining `S18.10` paraphrase miss (`block 2 codex-v2-m1`), achieving **`24/24` exact target delivery** with **`0` prior losses**.
- **Timing note (do not claim a speedup):** In `run_s18_10_ab`, `interleave` always ran before `rrf` against a shared `_CachedProvider`, so `rrf`'s lower `avg_ms` (`18.12 ms` vs `31.79 ms`) reflects query-embedding cache hits, not fusion latency.

### 2. `Sprint 20` Over-Window + Hard Discriminating Suite (`25` Tasks, `T0`–`T2` + Hard)

| Arm | Complete | `R@10` | `nDCG@10` | `MRR@10` | Stale | Disclosures |
|---|---:|---:|---:|---:|---:|---:|
| `interleave` | `23/25` | `96.0%` | `0.9691` | `1.0000` | `0` | `0` |
| `rrf` (`c=60`) | `23/25` | `96.0%` | `0.9691` | `1.0000` | `0` | `0` |
| **`rrf_decomp`** | **`25/25`** | **`100.0%`** | **`0.9936`** | **`1.0000`** | **`0`** | **`0`** |

Exact tie between `interleave` and `rrf` without decomposition (both miss the two `hybrid_dual_fact` anchor-buried queries); **`rrf_decomp` reaches `25/25` (`R@10 100.0%`, `nDCG@10 0.9936`, `MRR@10 1.0000`, `0` stale, `0` disclosures)**.

### 3. Reference Comparison: Official `LongMemEval-S` (`n=60` Stratified, `40,161` Chunks, Sprint 21)

| Slice | `interleave` (`hybrid.merge`) | `rrf` (`c=60`) | Delta |
|---|---:|---:|---:|
| Overall `R@10` / `Cov@10` | `97.50%` / `96.67%` | **`99.58%` / `98.33%`** | **`+2.08 pp` / `+1.66 pp`** |
| Overall `nDCG@10` / `MRR@10` | `0.9205` / `0.9139` | **`0.9512` / `0.9472`** | **`+0.0307` / `+0.0333`** |
| `single-session-preference` `nDCG@10` / `MRR@10` | `0.6655` / `0.5833` | **`0.7974` / `0.7333`** | **`+0.1319` / `+0.1500`** |

## Recommendation & Provenance

- **Recommendation:** `SQUIRREL_HYBRID_FUSION=rrf` (`c=60`) improved or tied every measured suite with **zero delivery or safety regressions** (`S18.10` `23/24 → 24/24`, `MRR@10 +0.051042`; `Sprint 20` exact tie `23/25` and `25/25` with `decompose.py`; `LongMemEval-S` `n=60` `+2.08 pp` R@10 / `+0.0307` nDCG). Include `4f41430` in the next integrated candidate branch (with `6fcecb3`, `71ca028`, and `decompose.py`) and consider flipping RRF to the default pending Harsha's review.
- **Provenance & limits:** Same-agent local run; no sealed holdout access; no push, merge, promotion, or policy flip. `progress.json` retains `phase: "2"`, `candidate: "12f5e9b"`, and `policy: null`.
- **Private manifest (`sprint21b-private/checksums.json`):** `d54153344fe946a5284c1a3bc1adfcb65c77f16dfe09b6d63abb7773e01df463`.
