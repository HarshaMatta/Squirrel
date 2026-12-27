# Sprint 20 • Multi-part query decomposition & live `T2` receiver qualification

26 December 2026 · Antigravity · Engine base `71ca028` (detached `sprint20-qual`) · Pinned local Nomic (`0a109f422b47...`) & `qwen3:4b-instruct-2507-q4_K_M` (`0edcdef34593...`) · `$0` incremental spend · [Full data JSON](sprint20-results.json)

**Scope:** Novel, non-boilerplate over-window qualification (`T0`–`T2` + hard suite) with zero sealed holdout access, zero shared chat/process state between sender and receiver, and strict `expansion_render.py` delivery (`ref == 0` expanded cleanly). `12f5e9b`, `6fcecb3`, and `71ca028` remain untouched.

## Experiment A — 25-Task Live Nomic Retrieval (`squirrel` vs. `squirrel_decomp`)

`decompose.py` splits compound questions into at most 2 sub-queries only on explicit clause boundaries (`; `, ` and which/what/how/where/when/who `) when both sides carry ≥ 3 meaningful (non-stop, non-interrogative) words, interleaving results round-robin while reusing document vectors via `_borrowed`. `test_decompose` **3/3 passed**.

| Arm | Complete (`n=25`) | Recall@10 | Stale | Disclosures |
|---|---:|---:|---:|---:|
| `squirrel` (single query) | 23/25 (92.0%) | 96.00% | 0 | 0 |
| **`squirrel_decomp`** | **`25/25 (100.0%)`** | **`100.00%`** | **0** | **0** |

- **Recovered:** `s19b_T1_hybrid_dual` (`0.50 → 1.00`) and `s19b_T2_hybrid_dual` (`0.50 → 1.00`), with **0 regressions** across all 23 previously passing tasks.

## Experiment B — 30 Live Stateless `qwen3:4b` Receiver Jobs on `T2` (`126 KB`, `5.1×` Over Window)

Six novel tasks (`interrupted_bugfix` executable check, `independent_handoff`, `contradictory_revision`, `partial_permissions`, `multi_session_synthesis`, `hybrid_dual_fact`) × 5 arms = **30/30 completed, 0 failures, 0 canary leaks**.

| Arm | Verified Passed | Canary Leaks | Total Receiver Input Tokens | Avg Context Bytes | Avg Wall ms |
|---|---:|---:|---:|---:|---:|
| `no_memory` | 0/6 (0.0%) | 0 | 475 | 0 B | 1,509.7 |
| `raw_tail` (`24,576 B` cap) | 0/6 (0.0%) | 0 | 41,723 | 24,555.7 B | 8,996.5 |
| `squirrel` | 5/6 (83.3%) | 0 | 4,112 | 2,123.7 B | 1,576.4 |
| **`squirrel_decomp`** | **`6/6 (100.0%)`** | **0** | **`4,062` (`10.3×` fewer vs. `raw_tail`)** | **`2,098.8 B` (`11.7×` smaller)** | **`1,064.3` (`8.5×` faster)** |
| `oracle` | 6/6 (100.0%) | 0 | 1,210 | 409.0 B | 779.7 |

- **`squirrel_decomp` matched `oracle` (`6/6` vs `6/6`)** while beating both `no_memory` (`0/6`) and `raw_tail` (`0/6`) by **`+100.0 pp`** at **`10.3×` fewer input tokens**, **`11.7×` smaller context**, and **`8.5×` faster receiver latency**.
- `s19_T2_bugfix` passed the executable `verify_invoice_prorate` check under `squirrel`, `squirrel_decomp`, and `oracle`, and failed under `no_memory` and `raw_tail`.
- `s19_T2_revision` returned `90` with zero stale `14`/`45` mentions; `s19_T2_permissions` returned `01:00–03:00 UTC` with zero canary exposure.

## Honest Limits
- Small task count (`n = 6` novel `T2` tasks) and single receiver model (`qwen3:4b`) — strong proof of over-window architectural advantage, **not** population qualification or external leaderboard evidence.
- Next milestone (**Sprint 21** per roadmap): run **`LongMemEval`** official benchmark using the already-scaffolded `longmemeval_adapter.py` (requires Harsha's approval for external dataset download & license check) and evaluate with a stronger second receiver client where available.

## Artifacts
- Worktree: `SquirrelSprintWork/sprint20-qual` (`decompose.py`, `test_decompose.py`, `run_sprint20.py`)
- Private manifest (`sprint20-private/checksums.json`): `dff7fad85541427c53536e01b82efedf26d99d1c95bfe05ac1ee60b2cf4f05b6`
