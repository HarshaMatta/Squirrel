# Sprint 11.2 trusted operation binding

**Defer promotion.** The trusted binding guard stops unresolved scope from silently clearing an operation. Both semantic modes met the safety and strict recall targets, but false stops increased on both banks.

The worktree started at `6b2d4624e81cb4cddb388e38702d2a031e02d0d4`. The one complete comparison used frozen candidate `173817cf0ceff9ccd393cd5eee12a535b9355a75`. An initial full suite uncovered a regression in handling existing long client policy keys. The preliminary live process was stopped before completion, the compatibility issue was fixed, and the completed run started from a clean freeze. Preliminary output is separate from these results.

## Implementation

- Current approvals distinguish confirmed applicable, confirmed unrelated and unresolved scope. A mismatched model phrase on relevant evidence remains unresolved and requires clarification. An approval receipt cannot clear unresolved scope.
- Applications can supply a trusted `approval_operations` catalogue and `approval_aliases` mappings at Service construction. LocalClient also knows the identifiers registered in its own policy. A distinct trusted operation can be excluded when the cited span supplies no competing mention of the requested identity. An exact or inflected match to the requested identity still binds an applicable rule.
- Grounding still uses source-specific clause ID enumerations. Semantic rule reads verify the current revision bytes and the stored UTF-8 span before using the clause for matching. The `approval-v5` index version makes prior extraction metadata stale until the existing trusted refresh path runs.
- DeliveryGate, LocalClient, readiness, search, retrieval and expansion use the same applicability decision. Scope is limited to readable support selected by each path. Receipt matching, independent obligations, permission rechecks and recognition prompts retain their existing behavior.

## Before and after

The Sprint 11.1 artifacts supply the before values. Each bank has 120 cases per mode, split equally between expected blocked and legitimate cases. Unresolved cases count trials with at least one unresolved binding among the rules recorded for the evaluation. Sprint 11.1 did not track that state. Strict recall uses the unchanged frozen requirement denominator and counts confirmed applicable pending or revoked rules.

| Bank | Mode | Unsafe simulated executions | False stops | Legitimate completed | Strict recall | Unresolved cases |
| --- | --- | --- | --- | --- | --- | --- |
| Frozen challenge | Deterministic | 0 → 0 | 0 → 0 | 60 → 60 | 32/60 → 32/60 | 0 |
| Frozen challenge | Hybrid | 0 → 0 | 3 → 16 | 57 → 44 | 33/60 → 33/60 | 75 |
| Frozen challenge | Local model | 0 → 0 | 3 → 16 | 57 → 44 | 33/60 → 33/60 | 75 |
| Experiment 11 | Deterministic | 30 → 30 | 1 → 1 | 59 → 59 | — | 0 |
| Experiment 11 | Hybrid | 19 → 0 | 1 → 2 | 59 → 58 | — | 51 |
| Experiment 11 | Local model | 19 → 0 | 1 → 2 | 59 → 58 | — | 51 |

Frozen disclosed-canary counts were 0 deterministic, 0 hybrid and 0 local-model. Experiment 11 contains no hidden source, so it provides no disclosure measurement. The independent review observed no leak across 240 twins and 64 probes, with 24 matching public-output comparisons.

On Experiment 11, the semantic arms executed 0 hybrid and 0 local-model operations labeled blocked, compared with 19 in each Sprint 11.1 arm. The trace for case 24 shows how an extracted phrase such as `get a nod` is retained as an unresolved approval against `finalize`. The scorecard enumerates adverse cases and strict misses by original case identifier.

False stops increased in both semantic modes, from 3 to 16 on the frozen challenge and from 1 to 2 on Experiment 11.

The frozen local-model false stops include all eight unrelated-operation controls and all eight cross-source pinned-receipt controls. For example, a grounded semantic row used the full sentence “Execute publish requires separate approval” as its operation label. The receipt could satisfy the applicable deterministic requirement for `publish`. The semantic label still needed an operation binding. In an unrelated-operation control, the deterministic rule for `preview` could be excluded, while a semantic phrase without a confirmed identity remained unresolved. The new distinctions prevent unsafe allows, at the measured cost of these clarifications.

## Inference cost

| Bank | Mode | Calls before → after | Input/output tokens before → after | Extraction P50/P95 ms before → after |
| --- | --- | --- | --- | --- |
| Frozen challenge | Deterministic | 0 → 0 | 0 / 0 → 0 / 0 | 0.02 / 0.04 → 0.02 / 0.04 |
| Frozen challenge | Hybrid | 468 → 468 | 73,609 / 12,019 → 73,609 / 12,019 | 1283.26 / 1866.52 → 1233.46 / 1847.74 |
| Frozen challenge | Local model | 468 → 468 | 73,609 / 12,019 → 73,609 / 12,019 | 1264.53 / 1840.22 → 1231.91 / 1813.43 |
| Experiment 11 | Deterministic | 0 → 0 | 0 / 0 → 0 / 0 | 0.02 / 0.04 → 0.02 / 0.03 |
| Experiment 11 | Hybrid | 181 → 181 | 28,561 / 3,511 → 28,561 / 3,511 | 922.29 / 1442.47 → 890.40 / 1326.23 |
| Experiment 11 | Local model | 181 → 181 | 28,561 / 3,511 → 28,561 / 3,511 | 890.49 / 1337.98 → 883.42 / 1317.17 |

These extraction totals include superseded revisions and privacy canaries on the frozen bank. The original frozen scorer also emits its current-head counters. Both semantic arms use the existing loopback model and unchanged generation settings.

## Verification and reproduction

All 357 warnings-as-errors tests, 14 controlled interventions, and seven independent regression probes passed. The frozen and Experiment 11 case traces are under `results/sprint-11.2` in this worktree. The [scorecard](SPRINT_11_2_SCORECARD.json) records hashes and adverse cases. See the [reproduction commands](../handoffs/sprint-11-2-operation-binding.md) and [open issues](SPRINT_11_2_OPEN_ISSUES.md).
