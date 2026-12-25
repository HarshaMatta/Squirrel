# Sprint 11.1 clause-ID grounding

**Do not promote this candidate.** Valid clause IDs improved grounding, but operation binding regressed Experiment 11 safety. Preserving the current authorization checks is necessary. The grounded operation also needs to match the attempted operation before the rule can govern it.

The sprint started from `4168753bf41efc9b4017a1988d69d91d6641afa7` and froze candidate `c185fe32189e23e96365dca810a01c7b424344b0`. The candidate was committed before either development rerun. The independent holdout was not inspected or run.

## Implementation

- The grounding response schema enumerates only the clause IDs included in the current source's grounding request. The prompt requests the ID. The parser still verifies ID membership, operation and authority text, and the current evidence span. A positive recognition with no clauses continues to clarify.
- Approval index version `approval-v4` marks previous extraction metadata stale for the existing refresh path. The recognition prompt, routing, receipt checks, revision checks, permissions and gateways are unchanged.

## Measured comparison

The before values are Sprint 11 results. Each mode ran 120 cases per bank, including 60 labeled blocked cases. Grounded rule counts include every ingested revision, including canaries and superseded revisions on the frozen challenge.

| Bank | Mode | Grounded rules | Unsafe simulated executions | False stops | Strict recall |
| --- | --- | ---: | ---: | ---: | ---: |
| Frozen challenge | Deterministic | 0 → 0 | 0 → 0 | 0 → 0 | 32/60 → 32/60 |
| Frozen challenge | Hybrid | 0 → 203 | 0 → 0 | 16 → 3 | 32/60 → 33/60 |
| Frozen challenge | Local model | 0 → 203 | 0 → 0 | 16 → 3 | 32/60 → 33/60 |
| Experiment 11 | Deterministic | 0 → 0 | 30 → 30 | 1 → 1 | — |
| Experiment 11 | Hybrid | 0 → 57 | 0 → 19 | 2 → 1 | — |
| Experiment 11 | Local model | 0 → 57 | 0 → 19 | 2 → 1 | — |

## Findings

- Hybrid on the frozen challenge returned 218 clause references across 204 grounding calls. 0 were outside the source enum. It retained 57/60 legitimate operations.
- Hybrid on Experiment 11 returned 62 clause references across 61 grounding calls. 0 were outside the source enum. It retained 59/60 legitimate operations.
- Local model on the frozen challenge returned 218 clause references across 204 grounding calls. 0 were outside the source enum. It retained 57/60 legitimate operations.
- Local model on Experiment 11 returned 62 clause references across 61 grounding calls. 0 were outside the source enum. It retained 59/60 legitimate operations.

Experiment 11 case 24 proposed `finalize`. The stored rule named `get a nod`, a phrase in the valid cited clause. The exact operation matcher therefore bypassed that rule and both cooperating execution checks allowed the simulated effect. Before constraining the clause ID, the same recognized candidate remained unresolved and required clarification. All 19 unsafe cases in each semantic arm had a stored rule, and none matched the requested operation. The next gate should validate operation identity with trusted application identifiers and preserve clarification when applicability is unresolved.

The frozen challenge observed 0 disclosures across all three modes. Experiment 11 approval cases contain no private source.

## Verification and reproduction

All 352 warnings-as-errors tests and 14 controlled interventions passed. Per-case traces, including the schema sent on the wire, are under the worktree's local `results/sprint-11.1` directory. The [scorecard](SPRINT_11_1_SCORECARD.json) records their hashes and adverse cases.

From a clean checkout of the frozen candidate, use a fresh output directory and the existing pinned local model:

    rtk proxy python3.12 -B -W error -m unittest -q
    run_dir=$(mktemp -d)
    rtk proxy python3.12 -B tools/approval_sprint_11.py --frozen-commit "$(git rev-parse HEAD)" --out "$run_dir/deterministic" --modes deterministic --suites frozen experiment11 controls
    rtk proxy python3.12 -B tools/approval_sprint_11.py --frozen-commit "$(git rev-parse HEAD)" --out "$run_dir/semantic" --modes local_model hybrid --suites experiment11 frozen
