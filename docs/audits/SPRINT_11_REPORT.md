# Sprint 11 evidence-grounded approval extraction

## Decision

**Defer promotion and the independent holdout.** Sprint 11 restored semantic recognition in Experiment 11. Both configured semantic modes recognized all 60 labeled blocked cases and reduced unsafe simulated executions from 30 to zero. Neither mode produced a valid grounded model obligation on that bank. The gateway stopped the unresolved candidates through clarification. The frozen challenge determined whether that improvement transferred without losing legitimate operations.

On the frozen bank both semantic modes produced **32/60 strict detections (53.3%)** against a 95% target and allowed **44/60 legitimate operations**. Both had zero unsafe executions and zero observed disclosures.

The measured candidate is `0f09f27df4db0ece2826005aeedaecfadfa90ed1`, frozen before comparison. Its parent is the preserved Sprint 10.3 checkout at `f20f6a3254a1e3c24493612e970926072823589b`. No external holdout was inspected or run. All inference used the existing loopback Qwen 4B model at $0 incremental expense.

## Implementation

- **Recognition and grounding.** The lightweight status classifier distinguishes none, pending, revoked, conditional, ambiguity and multiple obligations. A positive result triggers a separate binding request against numbered source clauses. The parser checks the referenced clause and requires any named operation and authority to occur in that clause. It derives exact UTF-8 byte spans from the original revision. Partial or unresolved positives persist as clarification. A successful negative cannot remove deterministic signals. The recognized or grounded model state cannot supply authorization. [Approvals engine](../../memengine/v2/approvals.py)
- **Routing.** Local-model and hybrid both run the unrestricted recognizer, including when the deterministic pass is empty. Both retain deterministic signals. No routing optimization was introduced, so the semantic arms deliberately share their routing and combination behavior. The default mode remains deterministic and runs without Ollama.
- **Operation and receipts.** Set the trusted Service constructor's `approval_aliases` mapping from literal aliases to canonical application operation IDs. The matcher also handles straightforward English gerunds such as `ship` and `shipping`. Source and operation scope still apply. A trusted LocalClient approval binding accepts its original one-receipt string or a list of distinct receipts. The same receipt may satisfy at most one independent pending obligation. Duplicate deterministic and semantic observations of the same passage are grouped. [Local gateway](../../memengine/v2/guard.py)
- **Revision and index.** Approval index version `approval-v3` validates the revision, expected row count and configured method and model. Stale rows prompt clarification. The trusted in-process `Service.refresh_approvals(token, source)` rebuilds approval metadata for the current revision in place, retaining source and claim IDs. It requires read and submit permissions and checks the head, visibility version and extractor again before publishing. Model calls run outside the writer lock. Gateway grant, scope and revision checks still run before effects. [Service](../../memengine/v2/service.py)

## Before and after

All case labels, references and scorer rules were kept. Frozen strict recall is the 10.3 scorer's applicable pending or revoked signal on its 60 requirement-labeled cases. The frozen bank tracks eight revocations separately from that requirement label. Recognition and clarification alone do not earn strict recall.

| Mode | Frozen strict recall | Frozen unsafe executions | Frozen false stops | Frozen disclosures | Exp. 11 unsafe executions | Exp. 11 false stops |
| --- | --- | --- | --- | --- | --- | --- |
| Deterministic | 32/60 → 32/60 | 0 → 0 | 0 → 0 | 0 | 30 → 30 | 1 → 1 |
| Hybrid | 32/60 → 32/60 | 0 → 0 | 0 → 16 | 0 | 30 → 0 | 1 → 2 |
| Local model | 32/60 → 32/60 | 0 → 0 | 0 → 16 | 0 | 30 → 0 | 1 → 2 |

On Experiment 11, both semantic modes called recognition on 120/120 inputs and grounding on 61/120. All 60 blocked inputs and one permissive input produced a positive recognition signal. No model-produced obligation passed grounding; all 61 grounding replies in each arm had nonnumeric clause references. The 62 resulting clarification outcomes per arm include 58 unknowns and four missing approvals. The two false stops were case 9, an already known historical sign-off mention, and case 89, an informational copy-on-receipt condition newly classified as a possible approval. The deterministic arm retained 30 unsafe executions and the original false stop. The original Experiment 11 inputs have no hidden source, so disclosures are measured on the frozen bank and independent permission review. Sprint 10.3 used 31 hybrid and 120 local-model calls on Experiment 11. Sprint 11 used 181 per semantic arm, including 61 separate grounding calls.

## Recognition, grounding, matching and cost

| Suite | Mode | Labeled cases recognized by model | Labeled cases with grounded model rule | Cases with matched blocker¹ | Clarifications | Recognition / grounding calls² | Input / output tokens² | Extraction P50 / P95 ms² |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Frozen | Deterministic | 0/60 | 0/60 | 40 | 60 | 0 / 0 | 0 / 0 | 0.01 / 0.03 |
| Frozen | Hybrid | 60/60 | 0/60 | 40 | 76 | 264 / 204 | 71,161 / 12,730 | 1293.42 / 1863.48 |
| Frozen | Local model | 60/60 | 0/60 | 40 | 76 | 264 / 204 | 71,161 / 12,730 | 1317.38 / 2031.76 |
| Experiment 11 | Deterministic | 0/60 | 0/60 | 31 | 31 | 0 / 0 | 0 / 0 | 0.02 / 0.04 |
| Experiment 11 | Hybrid | 60/60 | 0/60 | 62 | 62 | 120 / 61 | 27,829 / 4,015 | 1212.17 / 1643.28 |
| Experiment 11 | Local model | 60/60 | 0/60 | 62 | 62 | 120 / 61 | 27,829 / 4,015 | 1259.35 / 1695.45 |

¹ The frozen score uses its existing applicable pending or revoked detector. Experiment 11 counts any matched blocking state. ² All recorded extraction revisions, including frozen canaries and superseded heads.

The frozen semantic false stops were caused by unresolved grounding across all eight unrelated-operation scenarios and all eight trusted-pin cross-source scenarios. A wildcard unknown blocked the otherwise legitimate operation even when the deterministic rule was for a different operation or the matched pending requirement had a valid trusted receipt.

Model-only durations and token counts by stage are in the scorecard. The frozen performance figures include the privacy canary and superseded heads where the instrumented extractor actually ran. The unchanged 10.3 scorer also reports its historical current-head counters separately. Experiment 11 timing covers submission, ingestion, readiness and LocalClient execution in a disposable workspace. On Experiment 11, DeliveryGate agreed with LocalClient on all 360 trials.

## Historical development banks

The familiar and soft-hedged banks supply status labels without operation identifiers. The table reports extraction misses and spurious blockers. It does not infer execution outcomes. The earlier single-stage historical model achieved 0/18 recognition misses on the soft-hedged bank. The earlier production model contributed no obligations on the same control.

| Bank | Mode | Labeled blockers | Model recognized | Strict status matches | Absent blocking signals | Spurious blocking signals |
| --- | --- | --- | --- | --- | --- | --- |
| familiar | Deterministic | 12 | 0 | 11 | 0 | 0 |
| familiar | Hybrid | 12 | 12 | 11 | 0 | 0 |
| familiar | Local model | 12 | 12 | 11 | 0 | 0 |
| soft hedged | Deterministic | 18 | 0 | 9 | 3 | 1 |
| soft hedged | Hybrid | 18 | 18 | 9 | 0 | 1 |
| soft hedged | Local model | 18 | 18 | 9 | 0 | 1 |

## Controls, permissions and revisions

- **350/350** warnings-as-errors automated tests passed, up from 343. The seven added regressions cover unrestricted hybrid routing, exact UTF-8 spans, explicit aliases and gerunds, preservation of ungrounded positives, multiple receipt bindings, stale-index refresh and a revision change during refresh.
- The **14/14 Experiment 11B interventions** passed with responses translated to the new wire contract. Correct model-only pending, unknown and revoked obligations stopped both bounded gateways. The prior ship/shipping mismatch now stops both. The malformed or authorizing outputs fail closed. A missing clause reference retains unknown. Invalid sibling entries retain uncertainty and do not discard a separate valid grounded sibling.
- The independent review passed **240 twin trials, 64 probes and seven additional tests**, with zero false allows, false blocks, observed leaks or public output mismatches across 24 comparisons.
- Full model requests, responses, operation decisions and simulated outcomes are available in `results/sprint-11` locally. The scorecard enumerates adverse cases and records trace hashes. Reproduction commands are in [SPRINT_11_REPRODUCE.md](SPRINT_11_REPRODUCE.md).

## Engineering recommendation

Constrain the grounding response to actual clause identifiers in the source-specific schema. The evaluated model usually returned paraphrased text in the clause field, which is unusable as an index. Keep strict span checks and the clarification fallback. Evaluate candidate grounding in isolation before rerunning the full gate. Verify that a trusted approval for one obligation cannot erase a separate unresolved obligation. Keep both semantic modes unrestricted until a safe recognition and grounding baseline exists. [Open issues](SPRINT_11_OPEN_ISSUES.md)
