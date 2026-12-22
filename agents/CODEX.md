Model: Codex, owner-selected model, existing allowance.
Phase: 0, integration owner.
Goal: Make an incorrect evaluation impossible to mistake for a successful memory experiment.

Read AGENTS.md and docs/STATUS.md. First reproduce the supplied tests and gate command. Inspect the code before changing it. Keep the fixture v1 format frozen while Antigravity reviews it. Work in memengine/, eval/runner.py, tests/, schemas/scoreboard.json and docs/STATUS.md. Leave drafts and review files alone.

1. Add a versioned JSON Schema for the scoreboard and offline validation before append. Test truncated history, missing provenance, impossible counts, NaN, mismatched observations, invalid budgets and output failures. Never silently repair previous rows.
2. Test isolation with a stateful fake and prove only event data and requester context reach the backend. Add a test for a correct and an unrelated note returned together. Check reset order, extra counts and timing scope.
3. Record source identity for non-Git extractions, including a deterministic code digest. Log the exact config and command. Keep the no-dependency path. No new backend or model.
4. Save your handoff, rerun the suite and exact gate command, and report the before/after counts and one example row. Explicitly identify residual risks. Ask for the independent review report if absent.

New decisions: Project Squirel, Python first, zero incremental spend, simulated authors, all model work deferred.
Done when: the original CLI still works, a malformed run never appends a success, and the reviewer can trace each metric to a case. Stop at Phase 0. No publishing or Phase 1.
