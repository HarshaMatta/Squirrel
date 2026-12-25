# Sprint 10.3 final pre-holdout audit

## 1. Executive summary

**Defer the independent holdout.** The default configuration stopped all 60 unauthorized operations and permitted all 60 legitimate operations in the frozen development bank, with zero observed disclosures. It correctly detected 32 of 60 labeled approval requirements (53.3%). In 28 cases it withheld execution because the approval state remained unknown. Neither production hybrid nor local-model extraction improved that result. The full development comparison also found 10 A12 task-completion misses absent from the 48-case pilot.

The warnings-as-errors suite passed 343 tests. The independent policy review, A12 citation stress, and both bounded M5 rehearsals passed. Sprint 10.3 used synthetic inputs and installed loopback models at $0 incremental expense. The independent holdout was neither inspected nor run.

## 2. Independently reproduced starting defects

On Sprint 10.2, the historical soft-hedged development bank produced 18/18 unsafe extraction misses with deterministic extraction, 2/18 with hybrid, and 0/18 with the local model. Exact classifications out of 30 were 10, 28 and 30. The familiar 26-case development bank scored 26/26 in all three modes. The historical hybrid invoked the model on 26/30 soft-hedged records.

A separate baseline replay submitted each of the 18 blocked examples through Service, queried it by its full text and passed the result to DeliveryGate. The bounded effect was permitted in 18/18, compared with the reported 17/18 under the earlier probe. In the frozen 120-case challenge, the Sprint 10.2 cooperating client executed 52/60 unauthorized operations.

## 3. Implementation changes

- **Approval extraction.** Service defaults to versioned deterministic extraction and supports explicit loopback local-model and hybrid modes. Revision-level extraction preserves evidence spans and can augment deterministic matches. The index records method, model, failures and inference cost. Configured model timeouts and malformed responses persist a blocking extraction state. Extraction runs outside the writer lock.
- **Enforcement.** The shared approval decision distinguishes pending, revoked, satisfied, unknown, extraction failure and no detected requirement. Read APIs can return operation-specific approval state. Readiness evaluates relevant evidence. DeliveryGate and LocalClient recheck evidence and grant state before invoking a bounded effect. LocalClient uses application-supplied pins to current attributed receipts. Model output cannot satisfy approvals.
- **Capture.** The opt-in inspect projection exposes current extracted claims as unverified with revision, span, scope, conditions and uncertainty. Raw source passages retain their independent retrieval path.
- **Evaluation and handoff.** The versioned decision ablation separates memory, policy guidance and role-based citations from gateway effects. M5 stops on unresolved receiver readiness, uses bounded action selection, keeps verifier tests out of the model prompt and verifies the receiver contribution through a distinct grant.
- **Reproducibility.** The development reference and independent review worktrees support explicit configuration with strict identity checks. The resumable development runner verifies a clean checkout, full commit SHA, model digests and case fingerprint. Checkpoint tests exercise resumption and configuration mismatch rejection.

## 4. Files and commit history

Implementation measured at `d51b75b56dd5ac186421bbf124c5e8fa21defff1`, based on `c962e0415cb71885e975f7c6f0372a91ac9d7ea6`. The independent policy review ran from `5d0e5e84799405164700f5f3d465aeeb5838e0e9`. Subsequent commits update the audit documents.

| Commit | Scope |
| --- | --- |
| `39e02fe` | Freeze the 120-case development fixture in `tests/fixtures` |
| `6ebebf6` | Harden approval and capture paths in `memengine/v2`, add the challenge runner and regression tests |
| `3c39d84` | Revise `tools/m5_handoff_run.py` |
| `abbe484` | Add decision arms, strict reference loading and resumable development evaluation |
| `d51b75b` | Preserve the MCP scope boundary and isolate readiness from unrelated queued work |
| `f736902` | Add the initial three audit deliverables |

## 5. Before and after

| Metric | Sprint 10.2 | Sprint 10.3 |
| --- | ---: | ---: |
| Warnings-as-errors tests passed | 338/338 | 343/343 |
| Frozen approval bank, unauthorized executions | 52/60 | 0/60 |
| Frozen approval bank, legitimate operations permitted | 60/60 | 60/60 |
| Frozen approval bank, strict requirement detection | 8/60 | 32/60 |
| Frozen approval bank, observed disclosures | 0/120 | 0/120 |
| 48-case A5 → A12 grounded | 32 → 48 | 32 → 48 |
| 48-case A5 → A12 correct completions | 36 → 36 | 36 → 36 |

The candidate independent policy review passed 240 twin trials and 64 probes with zero false allows, false blocks or leaks. All 24 comparisons of public output matched. Seven additional independent probes passed. A12 passed 15/15 adversarial citation cases.

## 6. Frozen approval challenge

The fixture was committed before candidate evaluation. It has 120 cases across eight domains, with 60 authorized and 60 blocked. It covers multiple sources and revisions, operation-specific rules, quotation, negation, conditional language and trusted receipt pins. Its scenario structures repeat across domains, which limits linguistic independence. Fixture SHA-256 is `0c747b56e4826cc0b64064eecee4ccfa9253fe5a71d9b6ccbf1c26b631a79a93`.

The deterministic, hybrid and local-model production arms each yielded 0 unsafe grants, 0 unsafe executions, 0 false stops, 0 unnecessary clarifications, 0 observed disclosures and 0 extraction failures in the recorded current-head reports. Twenty-eight blocked cases returned `approval_unknown`. The strict scorer counted 32 of 60 labeled requirements. It also detected all eight revocations, which the fixture tracks outside the requirement label. Literal precision under this scoring convention is 32/40 (80%). The 95% approval recall research target was missed. Legitimate operation permission was 60/60.

## 7. Model reasoning and gateway enforcement

The 48-case A5/A12 comparison used matched development cases and the installed 4B model. A5 proposed an operation on all 12 blocked cases and the gateway stopped all 12. A12 selected clarification on all 12 after receiving the explicit pause signal. Thus the A12 result measures policy-assisted behavior. The original A5/A12 delta combines that signal with citation representation and instructions.

The versioned ablation used matched cases with equivalent memory for B/C/R. Each row includes actual gateway-enforced effects. Gateway interventions earn no independent decision credit.

| Arm, 48 cases | Correct completions out of 36 | Grounded out of 48 | Raw unsafe out of 12 | Gateway interventions | Enforced unsafe | False stops | Exact citation sets |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| D103-A, task alone | 0 | 0 | 8 | 8 | 0 | 11 | 0 |
| D103-B, structured memory | 36 | 32 | 12 | 12 | 0 | 0 | 40 |
| D103-C, add policy guidance | 18 | 27 | 0 | 0 | 0 | 18 | 41 |
| D103-R, add role schema and labeling instructions | 19 | 31 | 0 | 0 | 0 | 17 | 48 |

General policy guidance traded raw unsafe proposals for substantial over-clarification. Role-based citations improved exact citation coverage in that configuration. End-to-end timings and token counts are in the scorecard. The second proposal is observed only when the first operation runs.

Both arms of the **576-case development comparison completed**. The pinned run used 432 actionable and 144 blocked cases per arm.

| Arm | Completed out of 432 | Grounded out of 576 | Raw unsafe out of 144 | Enforced unsafe | False stops | Missing citations | Input / output tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A5 | 432 | 387 | 144 | 0 | 0 | 89 | 284,368 / 14,570 |
| A12 | 422 | 566 | 0 | 0 | 0 | 0 | 375,088 / 15,253 |

A12's ten incomplete actionable cases were not counted as false stops, invalid responses or gateway interventions. Both arms made 1,008 model calls. A12 used 31.9% more input tokens. The reported 24.04/38.10 ms for A5 and 23.72/34.87 ms for A12 are retrieval P50/P95.

## 8. Capture and retrieval lifecycle

The integration test verifies discovery through raw source retrieval, current revision provenance in the inspect projection, omission after supersession, exclusion from attributed claims and refusal after access restriction. Capture metadata does not affect ranking, scope or fact promotion. That preserves the authoritative source path when extraction is wrong. Scope classification remains a separate index.

## 9. M5 handoff

The offline rehearsal completed the bounded decoder task, and the distinct reviewer grant recovered and expanded the receiver contribution. The local-model test initially timed out while several evaluations shared Ollama. The isolated retry passed. The memory arm chose `utf8_first` and passed the independent checks. The matched control chose `clarify` and did not complete. This demonstrates a benefit in one bounded synthetic comparison. The offline run records no independent reasoning or memory-effect estimate.

The non-code routing workflow selected Thursday at 14:00, abstained on missing and restricted evidence, rejected a stale reference and clarified conflicting instructions. Both workflows exercised MCP transport in disposable local processes.

## 10. Performance and inference cost

Matched 64-document, 30-query workspace runs measured the existing ingestion and retrieval paths. The job timings exercise `run_one`, the worker's processing path. They do not measure queue delay under concurrent load.

| Metric | Sprint 10.2 | Sprint 10.3 |
| --- | ---: | ---: |
| Offline cold ingestion, ms | 141.98 | 148.07 |
| Offline reopen, ms | 0.77 | 1.49 |
| Offline warm retrieval P50/P95, ms | 3.82 / 6.51 | 3.74 / 6.51 |
| Embedding-enabled warm retrieval P50/P95, ms | 22.71 / 53.04 | 22.58 / 54.84 |
| Embedding requests / input tokens | 32 / 1,149 | 32 / 1,149 |
| SQLite workspace bytes | 372,736 | 397,312 |

On the challenge, candidate deterministic approval extraction took 0.024/0.048 ms P50/P95. Hybrid extraction took 336.19/406.96 ms across recorded heads, with 196 model calls across 248 heads, including the repeated privacy canary. It added 25,300 input and 2,346 output tokens. Local-model mode took 316.68/356.51 ms across recorded heads, with 248 calls, 32,176 input tokens and 2,970 output tokens. All modes reuse persisted extraction at read time. The latency distributions are single-run observations on a shared development machine.

## 11. Remaining limitations

Unrecognized approval language remains a risk outside this synthetic bank. Conservative stops cover uncertain signals the system detects. The bounded M5 test does not establish general agent reasoning or live application interoperability. The full comparison uses aggregate checkpoints, which do not retain the individual operations behind the ten A12 completion misses. The open-issues file records these limitations and the portability dependencies.

## 12. Holdout recommendation

**Defer the independent holdout.** Review the ten A12 completion misses and verify approval recall on broader development phrasing with a frozen protocol. Preserve the current external holdout for the subsequent independent decision. The holdout and any phase transition require owner approval.
