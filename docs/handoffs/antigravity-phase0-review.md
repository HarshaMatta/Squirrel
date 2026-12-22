# Antigravity handoff • Phase 0 independent benchmark review

## Sanitized assignment

- Model: Antigravity (owner-selected model, existing allowance)
- Phase: 0, independent benchmark reviewer
- Branch / worktree: `review/fixtures` @ `6fd02ef` (`Squirel-review`)
- Goal: Find concrete ways a bad memory engine could score well before anyone optimizes it.
- Constraints: $0 spend, no model calls, no installs, no real data, no repo publishing, no harness edits, no Phase 1 execution.
- Allowed writes: `review/`, `tests/test_review_*.py`, `docs/handoffs/antigravity-*.md`.

Tasks completed:
1. Ran shipped test suite (9/9 ok) and smoke CLI unchanged (1 -> 2 lines in gitignored `results/experiments.jsonl`).
2. Independently calculated expected vs observed counts for always-empty, always-return, mixed relevant + irrelevant, duplicate IDs, cross-case carryover, and backend crashes in `tests/test_review_audit.py` (9/9 ok).
3. Proposed 10 Phase 1 paired scenarios, 5 compression-log outlines, and 6 ambiguous label questions in `review/coverage.md`.
4. Wrote `review/REPORT.md` with severity-ranked findings (F1–F8), reproducers, and recommendations.

## Files written

- `tests/test_review_audit.py`
- `review/coverage.md`
- `review/REPORT.md`
- `docs/handoffs/antigravity-phase0-review.md`

No existing harness, schema, fixture, or doc files were modified.

## Missing context & open questions for Harsha

1. **Tokenizer choice**: Which pinned tokenizer will be used for independent token counting (F1) before any real backend runs?
2. **Python version**: Local environment has Python 3.14.5; confirm whether Python 3.12 parity check is needed before Phase 1.
3. **Summary precision metric**: Confirm preferred summary field for irrelevant extras on share cases (F2): `total_extra`, `extra_per_share`, or `share_precision`.
4. **Globally unique event IDs**: Should `validate()` enforce unique event IDs across all cases in a fixture file to prevent silent `reset()` leakage (F3)?
5. **Empty `spheres` & self-notes**: Rule on `spheres: []` (F5) and `author == requester`.
6. **Coverage balance**: Confirm whether 2–3 pairs in `review/coverage.md` should invert sphere pattern (same-sphere `share` + cross-sphere `isolate`).
7. **Integration**: Compare findings with Codex's `build/harness` changes before advancing from Phase 0.

## Gate status

Stopped at Phase 0. Waiting for Harsha's review and decision.
