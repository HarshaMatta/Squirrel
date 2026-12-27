# Phase II closeout & target-disposition brief

26 December 2026 · Antigravity · Prepared for Harsha & Astra · Retained candidate **C** `12f5e9b5a4e8ec774699db1bec94ddee9d6a9524` · Phase III remains on hold

## 1. Where Phase II stands

Retained candidate **C** (`12f5e9b`) is clean, reproducible, safe in measured scopes (`0` restricted disclosures, `0` unauthorized effects), and fixes both the random draft-order nondeterminism (S18.1) and cold dual-query embedding cost (S18.2, −45.4% cold P95). However, Phase II ends with **one mandatory gate open (`policy: null`)** and **four missed numeric research targets** on the 833-history development benchmark.

| Metric (retained C, S18.2-P2) | Measured | Phase II Goal | Status |
|---|---:|---:|---|
| Macro Recall@10 | 77.27% | ≥ 95% | Miss (−17.73 pp) |
| Mean nDCG@10 | 0.658 | ≥ 0.90 | Miss (−0.242) |
| MRR@10 | 0.723 | ≥ 0.90 | Miss (−0.177) |
| Complete delivered sets | 62.30% (519/833) | ≥ 90% | Miss (−27.70 pp) |
| Stale delivered passages | 0.118% (8/6,789) | ≤ 1% | Met |
| Warm retrieval P95 | 32.87 ms | ≤ 100 ms | Met |
| Disclosures / unauthorized effects | 0 / 0 | 0 / 0 | Met |
| Approval `policy` (Sprint 11.2) | `null` | review | **Open (blocks promotion)** |

## 2. Summary of all closed Phase II experiments (S18.1–S18.10)

| Sprint | Change | Outcome | Disposition |
|---|---|---|---|
| S18.1 (`0cf1c89`) | Stable draft ordering via `content_key` | 11/11 repeatable across 3 rebuilds; +1 grounded on 24 | **Kept** (in C) |
| S18.2 (`12f5e9b`) | Request-local pending vector reuse | −45.4% cold P95, identical bodies on 24 + 2 padded | **Kept (Candidate C)** |
| S18.3 (`eb8576c`) | Majority-header discount `D` | **96.28%** Recall@10 & coverage (+19.01 pp), but demoted repeated ledger record #1 → #13 | **Rejected** |
| S18.4 (`49a1825`) | Leader-protected discount `Q` | **96.28%** Recall@10 & coverage, restored #1, but demoted second necessary record #2 → #14 | **Rejected** |
| S18.5 | Post-write self-review checklist | 0 pp verified, 0 pp grounded (22/22 tied), +8.75% tokens | **Retired** |
| S18.6 | Pre-write planning prompt | +4.55 pp verified, 0 pp grounded, 2.35× tokens | **Retired** |
| S18.7 | Explicit planning note step | Inconclusive; max upside +4.55 pp even under optimal control | **Retired** |
| S18.8 | Onboarding module/link promotion | Failed protected control; all 326/326 public `requires` claims relevant by construction | **Retired** |
| S18.9 | Lexical/dense slot weighting | 0 delivery delta (24 ties), −0.0103 paraphrase MRR@10 | **Retired** |
| S18.10 | Transfer harness `ref == 0` repair | **Confirmed live** (`48/48` searches, `24/24` rank parity, `23/24` delivery per arm, `7` recoveries per arm, `0` losses) and **reproduced in a clean sibling worktree** (`48/48` identical) | **Confirmed** |

## 3. Two structural truths exposed by Phase II

1. **The `D`/`Q` vs. `C` target gap reflects synthetic boilerplate, not missing capability:**
   Suppressing majority headers (`D`/`Q`) immediately jumped macro Recall@10 from `77.27%` to **`96.28%`** and complete delivery from `62.30%` to **`96.28%`**, surpassing both Phase II targets — *yet broke legitimate repeated records*. Conversely, on the real project-prose handoff transfer (`S18.10`), **C already achieved 23/24 exact full-passage delivery (12/12 direct, 11/12 paraphrase, MRR@10 0.810)**. Tuning `C` further to crush generated boilerplate risks overfitting and degrading real handoffs.
2. **Sprint 11.2 `policy` is a binding-scope problem, not a missing-gate problem:**
   See [policy-audit-11.2.md](policy-audit-11.2.md). All `16/16` `frozen-hybrid` false stops returned `approval_unknown` caused by a secondary `unresolved` operation binding (8 `*-unrelated` with `('confirmed_unrelated', 'unresolved')`, 8 `*-cross-source` with `('confirmed_applicable', 'unresolved')`), while `30/30` `experiment11-deterministic` unsafe allows returned `verified` with empty `operation_bindings`. Semantic modes already achieved **`0/60` unsafe allows** on both banks.

## 4. Candidate C hygiene worktree (`hygiene-18-11`)

Non-ranking hygiene fixes identified in code review were staged on a separate detached worktree (`SquirrelSprintWork/hygiene-18-11` from `12f5e9b`, leaving `12f5e9b` completely untouched):
1. `lookup.py`: single-pass `parse_request()` rejecting duplicate JSON keys.
2. `scoped.py`: reuses `parse_request()` and allows digits/hyphens in region/environment values (e.g., `us-east-1`, `prod-2`).
3. `candidate.py`: restores `_borrowed=None` on `LookupIndex.search` and degrades cleanly to `keyword_fallback` for direct `service.call` callers (preserving `candidate.search`'s strict failure).
4. `memengine/v2/hybrid.py`: guards `candidates.signature` with `and node.evidence`, and makes `Index.cache` true LRU (`move_to_end` on hit).
5. `tests/test_hygiene_c.py`: targeted unit tests for all five fixes. **New finding:** environment/region values matching `LETTERS-DIGITS` (e.g., `"prod-2"`) collide with `lookup.parse_request`'s conservative single-identifier scan across all top-level JSON values and silently disable query expansion; left unchanged in `hygiene-18-11` pending owner decision and explicitly covered by a regression test.
6. **Verification & live parity:** `tests/` discovery **365/365 passed** (`10.015 s`), targeted S18.10/candidate/hygiene suite **22/22 passed** (`1.098 s`), and `transfer.py run` reproduced **48/48 identical** ranked lists and delivered lists vs. S18.10.

## 5. Recommended decisions for Harsha & Astra

1. **Resolve Sprint 11.2 `policy` first (highest priority, always-on gate):**
   Authorize a bounded Sprint 11.3/policy-binding experiment targeting clause-to-operation scope separation (registered target vs. unrelated secondary clause) with `0` unsafe executions and an explicit false-stop target, and deprecate `deterministic` as a standalone enforcement mode.
2. **Adopt `hygiene-18-11` as a clean patch commit on top of `12f5e9b`** (pending Harsha review; zero ranking changes, 48/48 S18.10 parity — exact run results attached upon suite completion).
3. **Record an explicit target disposition for the 4 missed Phase II metrics on the 833-history development set** before authorizing Phase III (`ROADMAP.md` allows scoped prospective revision while preserving scores against the original targets):
   - *Option A (Recommended):* Freeze `C` (plus hygiene fixes) for **Phase III fresh-qualification testing** on *new, non-boilerplate* tasks & real repositories, preserving the 833-history misses explicitly in the record alongside the `D`/`Q` boilerplate finding.
   - *Option B:* Fund one more retrieval experiment specifically targeting `interrupted` (`50.0%` R@10) / `continuation` (`62.7%` R@10) / `permissions` (`68.3%` R@10) — though S18.5–18.7 already showed the 4B receiver fails `0/6` on interrupted/continuation even with *oracle* complete evidence.
4. **Independent reproduction & Phase III boundary:**
   Both S18.10 and the clean-worktree reproduction ran on the same host/agent (`Antigravity`). A separate agent/human sign-off (e.g., Codex/Astra on return) and explicit Harsha approval remain required before closing `policy` or opening Phase III / holdout access.
