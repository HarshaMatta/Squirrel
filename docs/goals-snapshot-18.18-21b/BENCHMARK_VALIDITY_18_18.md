# Benchmark Validity Analysis • Pre-Audit Draft (Sprint 18.18)

**Status:** Prepared by **Antigravity** (same agent as `c27e211`/`6fcecb3`) as input for **independent Astra review**. **This document is NOT an independent review or sign-off.**

## Core Question
Do the four missed Phase II numeric targets on retained **C** (`77.27%` Recall@10 vs `95%`, `0.658` nDCG@10 vs `0.90`, `0.723` MRR@10 vs `0.90`, `62.30%` complete delivery vs `90%`) represent genuine retrieval deficiencies, synthetic generator artifacts, or both?

**Answer: Both — and optimizing further against the 833-history benchmark now carries high overfitting risk.**

## Evidence Breakdown

| Factor | Measured Evidence | Artifact vs. Real Deficiency |
|---|---|---|
| **Boilerplate suppression (`D`/`Q`)** | Majority-header discounts (`S18.3`/`S18.4`) jumped macro Recall@10 `77.27% → 96.28%` and coverage `62.30% → 96.28%`, clearing both numeric targets — **yet demoted legitimate repeated ledger records (#1 → #13 under `D`, #2 → #14 under `Q`)**. | **Strong generator artifact.** Repeated synthetic headers dominate the miss pool, so suppressing them games the metric while breaking legitimate real-world records. |
| **Real-prose transfer (`S18.10`)** | On 24 author-written queries across 8 real project handoff documents, retained **C** delivered **23/24 (95.8%)** full target passages (`12/12` direct, `11/12` paraphrase; MRR@10 `0.810`). Only 1 paraphrase missed (rank `10`, outside cap `8`). | Shows `C`'s ranking works well on diverse non-boilerplate prose — though 24 author-written known-passage probes are a *small development check*, not population qualification. |
| **Artificial relevance correlations (`S18.8`)** | Across all 833 dev histories, **326/326 (100%)** public assertion events with a non-empty `requires` list were labeled relevant by construction (`module-provenance-review.md`). | **Confounded label structure.** Metadata-driven promotion would show inflated benchmark wins that do not transfer to real archives. |
| **Statistical independence** | The 833 blocks comprise **36 original scenarios + 797 generated variants of 76 mechanisms** across only **9 task families**. | Low effective cluster count; family-level 95% CIs frequently cross zero (e.g., Phase I oracle `+14.8 pp` had family CI `[0, +29.6]`). |
| **Genuine non-artifact retrieval gap** | Even outside distractors, **`onboarding` (`12.2%` complete), `continuation` (`29.0%`), `interrupted` (`35.0%`), and `permissions` (`44.4%`)** lose required facts before/at the 8-item cap (28/77 onboarding misses outside top 50). | **Genuine retrieval/context-assembly gap** on multi-source and indirect-reference queries — *not* solved by `D`/`Q`. |
| **Receiver model ceiling (`S18.5`–`S18.7`)** | On `interrupted` and `continuation`, `qwen3:4b` scored **`0/6` under oracle complete evidence** (Phase I) and **`1/22` (`0/22` grounded)** across S18.5 paired runs; post-write review (`0 pp`), pre-write prompt (`+4.55 pp`, `2.35×` tokens), and note planning (`inconclusive`) all failed utility gates. | **Receiver capability & task-spec gap**, distinct from retrieval. In `12/24` complete object-input tasks, at least one tested input key was absent verbatim from visible text. |
| **Delivery vs. ranking (`S18.10`)** | Repairing falsy `ref == 0` alone jumped transfer delivery **`16/24 → 23/24`** with zero ranking change (`24/24` parity). | Measurement bugs can easily masquerade as retrieval failures. |
| **Context-window scaling** | Existing 833-history "long" cohort still allowed raw chronology (`arm B`) to fit **1,478/1,478** gold facts (`268/833` verified vs `211/833` for `E`). | **Missing architectural proof.** The benchmark has not yet forced histories genuinely exceeding the receiver's context window. |

## Recommendation for Astra's Independent Review
**Stop tuning ranking algorithms on the 833-history set.** Preserve the 4 missed targets transparently in the Phase II record alongside the `D`/`Q` finding, and move next to **genuinely long-context (`>> receiver window`), non-boilerplate, multi-repository qualification** (Sprint 19) with a stronger second receiver alongside `qwen3:4b`.
