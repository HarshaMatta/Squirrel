# Verification Evidence (2026-12-27)

Sanitized, synthetic JSON reports captured at 2026-12-27 15:36 EST from the
Shift 02 worktree on branch `opencode/product-shift-02` (Python 3.12.12,
starting from Shift 01 close `5ae4da9`):

| File | Command |
| --- | --- |
| `handoff-demo-report.json` | `python3.12 -m tools.handoff_demo --report <path>` |
| `project-memory-demo-report.json` | `python3.12 -m tools.project_memory_demo --report <path>` |

Both reports contain only synthetic content (no private paths, no user data).
Final Shift 02 unit-test run at 2026-12-27 15:35:53–15:36:31 EST:
`python3.12 -m unittest` -> `Ran 427 tests in 38.378s` / `OK` (388 pre-existing
+ 28 Shift 01 product tests + 11 Shift 02 product tests). Repeat run of the
handoff demo at the same time: `python3.12 -m tools.handoff_demo --repeat 2` ->
`ok: true`, `runs: 2`, `passed_runs: 2`, each 32/32 checks.

The Shift 01 evidence snapshots taken at 12:31 EST on `opencode/product-shift-01`
were regenerated for Shift 02; the underlying demo checks and synthetic content
are unchanged. These files are evidence snapshots; regenerate them with the
commands above rather than editing them by hand.

Additional Shift 02 evidence (not stored as files here): offline local wheel
build/install/console-script smoke and the fresh-workspace quickstart including
`export`/`verify`/`delete`/`restore`; commands and observed results are recorded
in `docs/product/BASELINE_VERIFICATION.md` and `SHIFT_02_REPORT.md`.
