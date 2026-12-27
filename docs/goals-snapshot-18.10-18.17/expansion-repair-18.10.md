# S18.10-P2 • Live confirmation of full-passage expansion repair

26 December 2026 · Antigravity self-check (independent reproduction pending) · Candidate **C** `12f5e9b5a4e8ec774699db1bec94ddee9d6a9524` · Phase II development only

[Data and digests](expansion-repair-18.10.json) · [Protocol](../reviews/protocol-18.10.md) · [Freeze](../reviews/freeze-18.10.md) · [Sprint review](../reviews/S18.10.md) · [Prior audit](fusion-expansion-audit.md)

## Summary

The live 48-search confirmation reproduced every expected ranking and delivery result from the S18.9 expansion audit with zero discrepancies, zero prior passage losses, zero failures, zero restricted exposures, and `$0` incremental spend.

- **Scope:** Evaluation-harness rendering repair only (`expansion_render.py`). Production `memengine/`, ranking, assembly, cache behavior, prompts, models, and budgets remain untouched.
- **Worktree:** `SquirrelSprintWork/expansion-18-10` (detached HEAD `12f5e9b5a4e8ec774699db1bec94ddee9d6a9524`, `git diff` empty).
- **Private directory (mode 700):** `SquirrelSprintWork/expansion-private-18-10`, manifest SHA-256 `15f235de5f43986ae5eb127b25b7045372244fa5f1f2b3d2fbb2d59ca2d6108d`.
- **Pre-implementation freeze:** `reviews/freeze-18.10.md` (`6372536f2f8b4ba2bb66fb0ed039bf34fea699e6ac07950eee9c435901083700`); `manifest-pre.json` (`ec05b51fab421c643fb0dc660ad802a085183c0a228132129b5c04ae232c39f5`).
- **Historical inputs preserved:** 9/9 `fusion-private/checksums.json` entries verified before and after the run; `reviews/transfer-18.9.json` (`40f6114227621425c0fd3eef51b6058c3142e1c9a30a30bdd36bcb9a236f76bd`); 8/8 pinned Git blobs and 34/34 newly derived paragraph SHA-256 digests matched.

## Live results (48/48 completed, 0 failed, 0 excluded)

| Measure | C (S18.9 frozen) | C (S18.10 live) | Weighted (S18.9 frozen) | Weighted (S18.10 live) |
|---|---:|---:|---:|---:|
| Direct full target delivered | 7/12 | **12/12** | 7/12 | **12/12** |
| Paraphrase full target delivered | 9/12 | **11/12** | 9/12 | **11/12** |
| Total full target delivered | 16/24 | **23/24** | 16/24 | **23/24** |
| Full raw rank-order parity | — | **24/24** | — | **24/24** |
| First-card (`ref == 0`) gains | — | **11** (7 target, 4 non-target) | — | **11** (7 target, 4 non-target) |
| Recovered targets (direct / paraphrase) | — | **7** (5 / 2) | — | **7** (5 / 2) |
| Prior passages lost | — | **0** | — | **0** |
| Direct MRR@10 | 0.958333 | **0.958333** | 0.958333 | **0.958333** |
| Paraphrase MRR@10 | 0.661111 | **0.661111** | 0.650794 | **0.650794** |
| Overall MRR@10 | 0.809722 | **0.809722** | 0.804563 | **0.804563** |
| Total expansions (`ref == 0` expanded) | — | 95 (11) | — | 101 (11) |
| Card statuses (`inline` / `evidence`) | — | 106 / 95 | — | 104 / 101 |
| Query embedding tokens | 509 | 509 | 509 | 509 |
| Warm P50 / P95 ms (search + expand) | 21.20 / 27.86 | 21.176 / 27.148 | 21.20 / 24.16 | 21.357 / 25.619 |
| Search-only P50 / P95 ms | — | 16.787 / 19.921 | — | 16.847 / 18.378 |
| Expand-only P50 / P95 ms | — | 4.464 / 7.374 | — | 4.555 / 7.729 |

- **Setup cost (separate):** 34 paragraphs ingested in `0.0585 s`; index prepare `C` `0.3692 s` / `2,822` tokens, `weighted` `0.2885 s` / `2,822` tokens.
- **Remaining miss:** Block 2 (1-based), `codex-v2-m1` snapshot paraphrase — rank 10 on `C`, rank 12 on `weighted` (outside the 8-item cap).
- **Paired comparisons (weighted − C, 5,000 draws, seed `1314`):**
  - Delivery (all 24): delta `0` (0 wins, 0 losses, 24 ties); question (12 clusters) `[0.0, 0.0]`, document (8 clusters) `[0.0, 0.0]`. (All-tie interval does not prove equivalence.)
  - MRR@10 (paraphrase 12): delta `−0.010317` (0 wins, 2 losses, 10 ties); question `[−0.026984, 0.0]`, document `[−0.033333, 0.0]`.
  - MRR@10 (all 24): delta `−0.005159` (0 wins, 2 losses, 22 ties); question `[−0.013492, 0.0]`, document `[−0.016667, 0.0]`.
- **Historical S18.9 weighting gate (retired):** `additional_delivery: False`, `mrr10_paraphrase: False` (`proceed: False`). Included solely for historical traceability.

## Controls, safety, and limits

- **Targeted unit suite:** 95/95 passed (`2.286 s`), including all 87 prior regressions plus 8 new tests in `test_expansion_repair.py` covering `ref == 0`, nonzero and inline cards, missing/bool/str/float/null/negative/duplicate/spent refs, cross-grant/revoked/edited sources, exhausted budget and incomplete/mismatched responses, equal-body distinct sources, malformed payload rejection, a reusable zero-ref permission regression with private canary, and the 48-row historical fixed-order replay against `fusion-audit/audit.json`.
- **Independent card-level verifier (`verify_expansion.py`):** Reconstructed every `delivered` list from per-card records and SHA-256 digests independently of `transfer_score.py`; confirmed 0 exposures, 0 unauthorized effects, 0 stale/mismatched/denied cards, and 0 duplicate session expansions.
- **Limits:** These 24 author-written known-passage probes do **not** replace the retained 833-history Phase II metrics (`77.27%` Recall@10, `0.658` nDCG@10, `0.723` MRR@10, `62.30%` complete delivery, `0.118%` stale, `32.872 ms` warm P95). Latency on 24 queries is descriptive only. No independent reproduction yet. Policy (`policy: null`) remains open.

## Reproduction

From `SquirrelSprintWork/expansion-18-10` with Python `3.12.12`, pinned loopback Ollama, and a fresh mode-700 output directory:

```sh
rtk python3.12 -B -m unittest test_expansion_repair test_fusion tests.test_pending_reuse tests.test_draft_order test_candidate test_lookup tests.test_service_union tests.test_cache_partition tests.test_approval_sprint_11 tests.test_m4 tests.test_approvals tests.test_conflict_guard tests.test_scope_filter tests.test_sprint_guard tests.test_graph tests.test_grounding_bridge tests.test_gate2_regressions
rtk python3.12 -B transfer.py check
rtk python3.12 -B transfer.py run
rtk python3.12 -B transfer_score.py
rtk python3.12 -B verify_expansion.py
```
