# M0 · Reproducible controls and review gate

The offline baseline reproduced twice. Harsha approved the baseline and the frozen evaluation criteria for M1. No live agent or held-out quality result is claimed.

## Reproduce locally

Use the V1.1 worktree with the seven [pinned Git objects](revisions.json) available locally. The measured environment was Python 3.12.12, macOS 27.3 arm64, Apple M6, 12 CPUs and 16 GiB RAM. No third-party Python packages, inference, downloads or network services are needed. Use a fresh output directory for each run. Only run trusted revisions.

```sh
rtk proxy python3.12 tools/m0.py results/m0-replay
rtk proxy python3.12 -m tools.m0_check results/m0-replay/manifest.json
rtk proxy python3.12 -m tools.m0_writer
rtk proxy python3.12 -m unittest
```

The replay extracts each commit twice with separate temporary homes and vaults outside the source tree. It runs unittest discovery, the exact NoMem fast command, then the handoff and offline intelligence demos where present. See [runner](../../tools/m0.py) for arguments. The initial harness attempt put temporary vaults inside the source tree. Its rejection was correct. The corrected layout required no engine or expectation changes.

[Recorded manifest](baseline.json) includes fixture hashes, test ID digests, scores and a digest over 3,600 ordered development observations per run. Hash seeds 17 and 83 exercise Python ordering, not independent datasets. The comparison excludes clocks, memory high water marks and machine metadata. Raw timings and traces remain in ignored results directories. A changed baseline requires investigation. Never regenerate expected results just to clear a failure.

| Pinned source | Tests in each run | NoMem recall | Correct silence | Decision |
| --- | ---: | ---: | ---: | --- |
| main 6fd02ef | 9 | 0/1 | 1/1 | Preserve as bootstrap control only. |
| build/harness acbfcb4 | 117 | 0/1 | 1/1 | Keep scoreboard validation, receipt binding and retrieval regressions. |
| feat/memory-intelligence-v1.1 000c656 | 148 | 0/1 | 1/1 | Use as the V2 comparison point. Preserve immutable notes, rebuild and recovery tests. |

The V1.1 count matches the last status entry. Earlier 87-test and 131-test entries describe other revisions. Two additional tests cover M0 tooling in the working tree. Both build/harness and V1.1 withheld the proposal before verification, selected legacy for v2 and v3 for v3, returned nothing unrelated, rebuilt two records and found legacy by BOM. V1.1 also recovered both notes after simulated process death. This covers a POSIX note batch. It does not prove atomic updates across receipts, jobs and indexes.

## Interpret the measurements

At 400 units each of the three scripted trials used the same 48 tasks. No memory passed 16/48, structured proposals 44/48, and synthetic review 48/48. The three-trial totals were 48, 132 and 144 out of 144 respectively. The old reader harness uses scripted annotations and V1 extraction. Its results cannot establish V1.1 conversational accuracy or real continuation.

The [writer replay](../../tools/m0_writer.py) confirmed identical engine files between the baseline and audit/writer-v11-01 e0676c6. It reproduced both raw reports and the summary twice in disposable archives. [Counts and fixture hashes](writer.json) show 34/80 active claims extracted, 15/80 admitted, 1/11 applicable conditions preserved in admitted scope and three polarity errors among admitted claims. The original audit identifies two automated forbidden matches as false positives in valid negative policies. Keep the parser as a challenger. Do not allow it to publish autonomously on this evidence.

| Remaining reference | What to reuse | Limit |
| --- | --- | --- |
| feat/memory-intelligence-v1 d6b9ce1 | Structured proposals, paired reader and synthetic reviewer controls | Legacy extraction and scripted preferences. V1.1 replays these controls. |
| review/fixtures 51bff26 | MI04 condition, evidence and invalidation ideas. Compare graph and SQL experiments separately. | Diverged from main. Revalidate receipt binding, schema compatibility and rankings before any port. |
| audit/astra-01 502e58d | Counterexamples for changed evidence, fixture leakage and dropped qualifiers | Historical branch findings need fresh reproduction against each candidate. |

## Approved evaluation criteria

[Review the development inputs](draft/inputs.json) and [expected actions](draft/rubric.json). Each case is independent. The fixture driver should apply events in order, then give the requester only the query and permitted results. Never use the rubric as model input. For delete and revoke cases, warm the cache before the final event and check direct access as well as retrieval. For a revoked grant, the owner must still have access.

Six development cases cover export compatibility. Six held-out cases cover booking eligibility in a separate project. Both use opaque IDs, distinct family splits and separate rubrics. These approved scenarios still require an executable policy test driver. The original draft directory remains unchanged for reproducibility. The [freeze](freeze.json) records their hashes. Keep held-out material outside Git and out of tuning. The owner can check integrity without running any candidate.

```sh
rtk proxy python3.12 -m tools.m0_check results/m0-final/manifest.json --held-out ../squirrel-m0-review-01
```

For corrections, retain the prior hashes and explain why the expected behavior changed.

## Client preflight

Local version and help probes identified Codex CLI 0.145.0 and Claude Code 2.1.118. Codex exposes ephemeral execution and sandbox controls. Claude exposes separate session IDs and explicit MCP configuration. Codex also warned that the sandbox blocked PATH alias creation. No prompt, transcript or credential was sent. Local tool invocation by two real sessions, service-enforced identities and shared publication remain unverified. The V1.1 CLI accepts caller-provided actor names and a vault path. That cannot demonstrate scoped delegation.

At M2, use a disposable service with separate grants. Have A submit a synthetic event and B retrieve it and add a second observation. Revoke B, check denial and verify A retains access. Require an approved local or no-cost inference path before live execution. Keep this probe separate from M5 independent continuation.
