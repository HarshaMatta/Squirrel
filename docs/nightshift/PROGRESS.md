# Shift 01 progress

- Baseline 6fd02ef on main, 29 files, 9 tests passed in both worktrees. NoMem 0/1 share and 1/1 isolate. Fixture v1 frozen.
- a5754ae on build/harness. 20 tests on Python 3.12 and 3.14. CLI appended one v2 row with identical counts and left v1 bytes intact. macOS resolves the launcher to framework Python, so extraction test compares the module and arguments and records actual argv.
- Review worktree on review/fixtures. Antigravity CLI lacked shell permission. Codex executed all 36 tests on the starter, including 18 probes and nine additional audit tests. Passing reproductions demonstrate defects. Antigravity's pending-execution wording predates this run. Leave those files unchanged.
- Owner authorized provisional Phase 1 only. Next, separate strict benchmark scoring from legacy test doubles, build offline controls, and exercise synthetic engineering runs. No gate accepted.
