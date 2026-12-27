# Verification Evidence (2026-12-27)

Sanitized, synthetic JSON reports captured at 2026-12-27 12:31 EST from the
worktree on branch `opencode/product-shift-01` (Python 3.12.12):

| File | Command |
| --- | --- |
| `handoff-demo-report.json` | `python3.12 -m tools.handoff_demo --report <path>` |
| `project-memory-demo-report.json` | `python3.12 -m tools.project_memory_demo --report <path>` |

Both reports contain only synthetic content (no private paths, no user data).
Final unit-test run at 2026-12-27 12:30 EST: `python3.12 -m unittest` ->
`Ran 416 tests in 31.495s` / `OK`. Repeat run of the handoff demo at the same
time: `python3.12 -m tools.handoff_demo --repeat 2` -> `ok: true`, `runs: 2`,
`passed_runs: 2`, each 32/32 checks.

These files are evidence snapshots; regenerate them with the commands above
rather than editing them by hand.
