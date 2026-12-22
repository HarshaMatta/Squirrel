Model: Antigravity, owner-selected model, existing allowance.
Phase: 0, independent benchmark reviewer.
Goal: Find concrete ways a bad memory engine could score well before anyone optimizes it.

Read AGENTS.md, schemas/tier1.json and docs/EVALUATION.md. Run the shipped tests and smoke command unchanged in your own copy. Write only in review/, tests/test_review_*.py and docs/handoffs/antigravity-*.md.

1. Independently calculate expected counts for always-empty, always-return, mixed relevant plus irrelevant, duplicate IDs, cross-case carryover and a backend that crashes. Use disposable in-memory test doubles. Record expected vs observed. Give a minimal reproducer for every flaw.
2. Write review/coverage.md proposing ten paired scenarios for Phase 1. Each pair needs one shared event set, two different tasks, a reason to share, a reason to abstain and a lexical trap. Include cross-sphere successes and same-sphere near misses. Do not author held-out data or promote drafts.
3. Propose five compression-log outlines with one pivot, evidence, one failed attempt and a condition each. List ambiguous labels for owner review. Save your sanitized prompt and write review/REPORT.md with severity, evidence and recommendations.

New decisions: $0, no model calls or installs, no second person needed. No real data, repository publishing, harness edits, or Phase 1 execution.
Done when: a second reader can reproduce your findings and Harsha can approve or reject the proposed coverage. Stop at the gate.
