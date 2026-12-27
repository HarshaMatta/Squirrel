# Sprint 21 • Official `LongMemEval-S` Local Retrieval Evaluation

26 December 2026 · Antigravity · Upstream: `xiaowu0162/LongMemEval` (**MIT**, `9e0b455f4ef0e2ab8f2e582289761153549043fc`), HF `xiaowu0162/longmemeval-cleaned` (`98d7416c24c778c2fee6e6f3006e7a073259d48f`) · Dataset SHA-256: `d6f21ea9d60a0d56f34a05b609c79c88a451d2ae03597821ea3d5a9678c3a442` · Pinned local Nomic (`0a109f422b47...`) · `$0` spend · [Full data JSON](sprint21-longmemeval.json)

> **Scope & Honesty Label:** **Local retrieval-only evaluation** on a pre-frozen stratified **`n = 60`** sample (`10` per each of the 6 official non-abstention question types, `Random(21001)`, deterministic `1,200`-char turn-pair chunking, `40,161` chunks, `7,453,214` embedding tokens, `423.8 s`). **NOT** an end-to-end QA rank and **NOT** the full 500-question split. Abstention questions (`_abs`) are excluded from recall denominators per `MEASUREMENT.md`. `answer` and `answer_session_ids` never enter chunking, embedding, or ranking.

## Overall Results (`n = 60`, `40,161` Chunks, `avg = 669.4` Chunks / Question)

| Arm | `R@1` | `R@5` | `R@10` | `Cov@10` | `nDCG@10` | `MRR@10` |
|---|---:|---:|---:|---:|---:|---:|
| `bm25` | 60.67% | 87.61% | 95.36% | 91.67% | 0.8853 | 0.8832 |
| `dense` (pinned Nomic) | **67.89%** | **96.67%** | 98.75% | 96.67% | **0.9593** | **0.9611** |
| **`rrf` (`c = 60`)** | 66.22% | 95.00% | **`99.58%`** | **`98.33%`** | 0.9512 | 0.9472 |
| `squirrel` (`hybrid.merge`) | 60.67% | 95.58% | **97.50%** | 96.67% | **0.9205** | **0.9139** |

## Per-Category Breakdown (`n = 10` per Category)

| Category | `bm25` R@10 / nDCG / MRR | `dense` R@10 / nDCG / MRR | `rrf` R@10 / nDCG / MRR | `squirrel` R@10 / nDCG / MRR |
|---|---:|---:|---:|---:|
| `knowledge-update` | 1.000 / 0.9920 / 1.0000 | 1.000 / **1.0000** / 1.0000 | 1.000 / 0.9920 / 1.0000 | 1.000 / 0.9920 / 1.0000 |
| `multi-session` | 0.955 / 0.8885 / 0.9333 | 0.950 / 0.9490 / 1.0000 | **1.000 / 0.9818 / 1.0000** | 0.950 / 0.9196 / 0.9500 |
| `single-session-assistant` | 1.000 / 1.0000 / 1.0000 | 1.000 / 1.0000 / 1.0000 | 1.000 / 1.0000 / 1.0000 | 1.000 / 1.0000 / 1.0000 |
| **`single-session-preference`** | 0.800 / 0.5184 / 0.4326 | **1.000 / 0.8987 / 0.8667** | **1.000** / 0.7974 / 0.7333 | 0.900 / 0.6655 / 0.5833 |
| `single-session-user` | 1.000 / 1.0000 / 1.0000 | 1.000 / 0.9631 / 0.9500 | **1.000 / 1.0000 / 1.0000** | **1.000 / 1.0000 / 1.0000** |
| `temporal-reasoning` | 0.967 / 0.9127 / 0.9333 | 0.975 / 0.9448 / 0.9500 | 0.975 / 0.9358 / 0.9500 | **1.000 / 0.9459 / 0.9500** |

## Three Concrete Takeaways

1. **Real-world benchmark clears all Phase II retrieval targets:** Even current `squirrel` (`hybrid.merge`) hit **`97.50%` Recall@10** (target `≥95%`), **`0.9205` nDCG@10** (`≥0.90`), and **`0.9139` MRR@10** (`≥0.90`) on unseen official `LongMemEval-S` conversations — confirming Sprint 18.18's finding that the 833-history misses reflected synthetic boilerplate rather than core retrieval inability.
2. **Actionable engine discovery (`rrf` beats `hybrid.merge` on real conversations):** Because `hybrid.merge` always puts `BM25 #1` in slot 1, it mirrors `bm25`'s weak `R@1` (`30%`) on **`single-session-preference`**. **`rrf` (`c=60`)** lifts `single-session-preference` by **`+0.1319` nDCG / `+0.1500` MRR**, lifts `multi-session` `Cov@10` to **`100%`**, and lifts overall `R@10` to **`99.58%` (`+2.08 pp`), `Cov@10` to `98.33%`, `nDCG@10` to `0.9512`, and `MRR@10` to `0.9472`**.
3. **Full `Service` boundary smoke check passed:** Question `8fb83627` (4 chunks through `Service` + `expansion_render.py`): `4/4` delivered, `3` expansions (`1` at `ref == 0`), `answer_leaked = False`.

## Limitations & Next Step
- Retrieval-only on `n = 60` stratified (`10`/type); full 500-question split + 30 `_abs` abstention questions + end-to-end QA remain unrun.
- **Recommended next step:** Test **`rrf` (`c=60`)** as an opt-in replacement for `hybrid.merge` against `S18.10` + `Sprint 20` + `LongMemEval-S`, and verify **full 500-question `LongMemEval-S`** or proceed to **Sprint 22 (`COLLABMEM`)** once approved.
- Private manifest (`sprint21-private/checksums.json`): `d68486065b7b64b30db9df4d9ea837fa38bb6a65ca99f392eb40def4db5974fb` (raw 265 MB JSON stays local-only, never committed).
