# Antigravity Handoff • Phase 0 Independent Review

## Sanitized Assignment
- **Model:** Antigravity (owner-selected model, existing allowance; Gemini Helium High in this session)
- **Phase:** 0 — independent benchmark reviewer (`A01`, `A02`)
- **Worktree:** `/Users/harsha/Harsha/Code/squirrel/Squirel-review` (base commit `6fd02ef`, Python `3.14.5`)
- **Goal:** Find concrete ways a bad memory engine could score well before anyone optimizes it.
- **Constraints:**
  - Read `AGENTS.md`, `README.md`, `PLAN.md`, `docs/STATUS.md`, `schemas/tier1.json`, and `docs/EVALUATION.md`.
  - Write only in `review/`, `tests/test_review_*.py`, and `docs/handoffs/antigravity-*.md`.
  - No installs, paid calls, remote operations, git commits, nested agents, harness edits, or Phase 1 execution.
  - Headless CLI blocks shell commands: use file read/edit tools only; Harsha runs commands and relays outputs.
- **Tasks:**
  1. Independently calculate expected counts for always-empty, always-return, mixed relevant+irrelevant, duplicate IDs, cross-case carryover, and backend crash using disposable in-memory test doubles. Record expected vs observed and minimal reproducers.
  2. Propose 10 paired Phase 1 scenarios in `review/coverage.md` (draft only, no held-out data).
  3. Propose 5 compression-log outlines (pivot, evidence, failed attempt, condition) and list ambiguous labels for owner review. Save sanitized prompt and write `review/REPORT.md`.

## Files Written
- [tests/test_review_probes.py](file:///Users/harsha/Harsha/Code/squirrel/Squirel-review/tests/test_review_probes.py)
- [review/coverage.md](file:///Users/harsha/Harsha/Code/squirrel/Squirel-review/review/coverage.md)
- [review/compression-outlines.md](file:///Users/harsha/Harsha/Code/squirrel/Squirel-review/review/compression-outlines.md)
- [review/REPORT.md](file:///Users/harsha/Harsha/Code/squirrel/Squirel-review/review/REPORT.md)
- [docs/handoffs/antigravity-phase0.md](file:///Users/harsha/Harsha/Code/squirrel/Squirel-review/docs/handoffs/antigravity-phase0.md)

## Missing Context / Environment Constraints
1. **No shell execution available in this headless CLI session.** Shipped test and smoke runs (`9/9 passed`, `0/1` recall, `1/1` boundaries, clean `6fd02ef`, Python `3.14.5`) were relayed by Harsha and cross-checked against `results/experiments.jsonl`. The new probe suite (`tests/test_review_probes.py`) has **not yet been executed** and requires Harsha's output for finalization.
2. **No directory listing tool used:** discovered files directly from references in `README.md`, `docs/STATUS.md`, `docs/EVALUATION.md`, `eval/runner.py`, and `tests/test_runner.py`.
3. **Unresolved rubric decisions** listed in `review/compression-outlines.md` (10 items): tokenizer choice, dead-end warning vs leakage wording, partial condition credit, `extra` gating threshold, empty `spheres: []`, same-sphere share / cross-sphere isolate balance, and `Result.ids` strict `tuple` enforcement.
4. **Codex parallel state not inspected:** integration owner (`C01`/`C02`/`C03`) works in a separate working tree; findings here are based solely on starter commit `6fd02ef`.

## Next Step to Finalize
Harsha runs:
```sh
rtk python3 -m unittest tests/test_review_probes.py -v
```
and shares the output so `review/REPORT.md` can record actual observed probe pass/fail counts before Phase 0 gate (`G00`).
