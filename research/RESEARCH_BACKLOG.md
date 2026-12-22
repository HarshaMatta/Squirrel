# Project Squirel — Dynamic Research Backlog (Nightshift 03)

- **Start:** `2026-12-22T00:14:32-05:00` (`2026-12-22T05:14:32Z`)
- **Deadline (4h):** `2026-12-22T04:14:32-05:00`
- **Branch:** `review/fixtures` (`11fcf17`)
- **Rule:** Keep >= 10 meaningful research opportunities queued until deadline or usage limit.

## Active Backlog

| ID | Track | Question / Hypothesis | Status | Priority |
|---|---|---|---|---|
| R01 | A • Traversal | Does `walker_cap12` still achieve 12/12 when edge ordering, node IDs, and insertion order are randomized across 20 seeds? | Pending | High |
| R02 | A • Traversal | Which equal-budget traversal algorithm wins under high branching factor, cycles, disconnected graphs, and misleading high-degree hubs? | Pending | High |
| R03 | A • Traversal | How do semantically attractive dead ends, contradictory paths, missing intermediates, and dynamic mutations degrade traversal recall? | Pending | High |
| R04 | B • Retrieval | Can ANY model-free method achieve both share recall >= 0.75 AND boundary >= 0.90 on high-overlap `tier1_hard_traps_v1`? | Pending | High |
| R05 | B • Retrieval | Which N-invariant scoring method (coverage, margin, RRF, entropy, adaptive threshold) dominates the Pareto frontier across 0..1600 distractors? | Pending | High |
| R06 | B • Retrieval | Do explicit contradiction penalties, attribute/condition gates, and negative evidence rescue high-overlap isolate boundary? | Pending | High |
| R07 | C • Compression | Do `EvidenceFirstBackward`, `StateMachineExtractor`, or `AtomicFactGraph` beat `StructuredPivot` on condition retention AND 0 dead-end leaks? | Pending | High |
| R08 | C • Compression | How does compression quality degrade on lengthened 60–120 turn logs with heavy noise, and how does it affect downstream BM25 retrieval utility? | Pending | High |
| R09 | D • Evolution | Does transitive `IMPROVES_ON` closure fix `t3_12` without breaking anti-propagation across incompatible branches or unverified intermediates? | Pending | High |
| R10 | D • Evolution | Do cycle detection, rollback, evidence invalidation, temporal decay, duplicate reconciliation, and 3-strike demotion stay sound under adversarial writes? | Pending | High |
| R11 | E • Multi-Agent | How fast do unverified errors and echo chambers amplify as agent count scales from 2 → 5 → 20 → 100 under Open vs Majority vs Receipt-Gated policies? | Pending | High |
| R12 | F • Benchmark | Can procedural + authored composite packs cover AND/OR semantics, ordered/negative evidence, partial obsolescence, and less-is-more cleanly? | Pending | Medium |
| R13 | G • Scalability | Where are the actual CPU/latency/RAM bottlenecks from 10 → 100 → 1,000 → 10,000 → 100,000 notes (Python linear scan vs inverted index vs SQLite FTS5)? | Pending | High |
| R14 | H • Architecture | On a matched multi-competency benchmark, does a full typed graph justify its complexity vs flat searchable, event-sourced, temporal, or minimal hybrid? | Pending | High |
| R15 | I • Verification | Check `build/harness` (read-only) for integration deltas and verify all new prototypes via independent unittest suite. | Pending | Medium |
