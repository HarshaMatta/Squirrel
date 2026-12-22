# Squirel • Implementation plan 0.4

This execution guide extends [v0.3](docs/archive/PLAN-v0.3.md). Its research questions, truth rules and phase gates remain in force. The original handoff is archived unchanged. New decisions are $0 additional spend, Codex plus Antigravity, tool-independent simulated users, deferred model inference and Python first. No second human or model installation is a prerequisite to start.

## What success looks like

A verified solution reaches a different agent at the right time. A near miss returns nothing. A later improvement reaches its original author without erasing conditions under which the original still works. A third party can reproduce the comparison using their own backend. Treat every threshold below as a proposed target until independently measured.

## Delivery sequence

| Phase | Build and evidence | Exit decision |
|---|---|---|
| 0 • Trust the measurement | Freeze event and case formats. Run NoMem, audit leakage, compare independent expectations. | Exact fast CLI appends a valid row. Show raw counts, failures and provenance for owner review. |
| 1 • Establish the floor | 10 share + 10 isolate dev cases, five 30–50 turn logs, six controls and distractor sweep at 0/200/400/800/1600 tokens. | Publish an internal comparison table. NoMem must miss useful memory, naive sharing must violate isolation. Mark deferred arms explicitly. Full gate stays open until all run or owner revises scope. |
| 2 • First handoff | Write immutable notes to a separate private vault. Add write/search/read CLI, receipts and outcome log. Manually trigger tools if hooks are unavailable. | Demonstrate one Codex ↔ Antigravity transfer without copying the answer. On 15 private Tier 2 logs retain ≥90% of required facts with zero failed approaches marked verified. |
| 3 • Test the graph | Compare hybrid search alone with each relation disabled in turn. Compare short cards with full notes. | At equal tokens beat HybridRerank on share recall or silent regressions without worse boundary preservation. Remove features that add nothing. |
| 4 • Decide when to interrupt | Calibrate on dev only. Compare pull alone against push plus pull. | ≥60 held-out cases per class. Target zero isolate failures, no recall loss, warm P95 push <500 ms and pull <2 s. Report cold times separately. |
| 5 • Preserve improvements | Test A → B → C conditional fixes, receipts, promotion and stale evidence. Introduce adversarial notes. | Automatic writes only. No dropped required edge case in the approved suite. Report numerator and denominator. |
| 6 • Check portability | Verify availability, license, cost and evaluator for COLLABMEM, CoMemBench and CollabMemBench separately. Pilot one reproducible domain. | Report comparable per-competency scores and coverage gaps. No claim for inaccessible tests. |
| 7 • Explore traversal | Compare two hops, beam width 2/depth 3, and a walker capped at 12 actions. Consider learned relevance only after collecting labels. | Adopt a more complex method only for ≥10 percentage points additional multi-hop recall, no boundary loss and P95 <2 s. Retaining two hops is a valid result. |
| 8 • Release | Local MCP adapter, one-week daily trial, reusable benchmark, clean install docs. Remote integrations depend on permission and verified support. | Convert every miss and false hit into sanitized regression candidates. Reproduce on a clean checkout. Resolve license, consent and publication review before release. |

At each gate, stop with a report. Harsha decides advance, repeat, narrow scope or retire the experiment. Finishing code alone never advances a phase.

## Product paths

1. **Research first.** A benchmark that exposes failures remains valuable even if hybrid retrieval beats the graph. Preserve adapters and publish negative results when authorized.
2. **Useful agent tool.** Prioritize one reliable handoff and an inspectable CLI. Delay interfaces until a failure can be traced from outcome to source.
3. **Shared infrastructure.** Require evidence of cross-tool value before adding hosting or synchronization complexity. Keep vaults separate from source and require explicit authorization for any remote.
4. **Native acceleration.** Profile representative workloads. Trial Rust only when a specific bottleneck threatens a gate. Compare the same data and outputs. A 3× component gain is a suggested screening target. Require user-visible improvement before accepting a second toolchain.

## Outside the first sprint

No dashboard, hosted service, autonomous graph walker, training, background transcript collection, paid APIs or hosted evaluator. A secondary model may be reconsidered after a written cost and reproducibility review.
