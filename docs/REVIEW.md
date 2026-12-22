# Phase review

1. Compare the two agent reports before integrating. Record each disagreement with a minimal case and a proposed resolution.
2. Inspect the fixture diff and source identity. Reject changes that reveal labels, reuse private tests or silently skip failures.
3. Run the test suite and gate command from README.md on the integrated copy. Verify exactly one new line, two observations, distinct classes, no model calls and correct counts.
4. Record whether the evidence is smoke, dev or held-out. Include failed runs and blocked work. Keep raw output private until sanitized.
5. Harsha records advance, repeat, narrow or retire. Preserve the decision in docs/handoffs/ before assigning new work.

## Paste back to planning

- Phase, branch, commit or digest, dirty state
- User-visible result in one sentence
- Commands, test counts and scoreboard row
- Independent findings and unresolved differences
- Fixtures needing review, missing evidence, cost
- Recommended decision and smallest next experiment
