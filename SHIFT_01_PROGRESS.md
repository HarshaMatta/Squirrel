# Shift 01 Progress — Project Squirrel Productization

## Time
- Shift start: 2026-12-27 12:05:18 EST
- Target end: 2026-12-27 15:05:18 EST
- Closed: 2026-12-27 12:32 EST (~27 min elapsed; all planned deliverables complete early)
- Last update: 2026-12-27 12:32 EST

## Workspace
- Worktree: `/Users/harsha/Harsha/Code/squirrel/SquirrelSprintWork/opencode-product-shift-01`
- Branch: `opencode/product-shift-01`
- Starting commit: `814e55d6fd506b6f36779b9febd0fe68856eafc2` (unified research candidate)
- Latest feature/docs commit: `ce8bc3a` ("Add project-memory demo, product docs, and broader verification")
- Closing checkpoint commit: the commit containing this closure record (`git log -1`); local only — nothing pushed, merged, rebased, or forced.
- Base repo untouched: `/Users/harsha/Harsha/Code/squirrel/Squirel` (clean at `acbfcb4`)
- `Squirrel_Goals_v1/` untouched.

## Final state: COMPLETE (owner review pending)
All deliverables planned for Shift 01 were implemented, verified, documented,
and committed locally. No blockers remain. Owner decisions requested: pilot
review/acceptance, merge decision, and authorization for any follow-up slice.

## Completed
- Baseline: `python3.12 -m unittest` -> 388 tests OK (11.4 s).
- `memengine/cli.py` — unified developer CLI over the existing V2 service
  (`init`, `status`, `grant`, `restrict`, `remember`, `search`, `show`,
  `handoff`, `resume`, `doctor`, `mcp-bridge`):
  - owner control plane (`init`, `grant`) + scoped per-invocation delegated
    grants through `Service.call`, revoked after use; tokens in-memory only
  - stable exit codes 0/1/2/3/4/5/6/7/130; `--json` one JSON object incl. errors
  - `handoff` = versioned document + attributed claims; `resume` rebuilds
    fields in order, reports missing fields, suppresses restated stale copies,
    separates superseded claims, always labels attribution
  - `mcp-bridge` launches existing `memengine.v2.server` + `memengine.v2.mcp`
    with grant on FD 3; child server stderr captured; clean shutdown removes
    temporary socket directory; pre-granted permissions enforced
- `tools/handoff_demo.py` — synthetic cross-process invoice handoff: 6 stages,
  33 fresh CLI subprocesses, 32/32 checks, 1.405 s (final run),
  `--repeat 2` -> 2/2 runs.
- `tools/project_memory_demo.py` — synthetic miniature invoice repo; real
  `unittest` before/after prepared fix (4 tests: FAILED (failures=3) -> OK);
  4 stages, 22 fresh CLI subprocesses, 22/22 checks, 0.983 s (final run).
- Tests: `tests/product_helpers.py`, `tests/test_product_cli.py` (22),
  `tests/test_product_mcp.py` (3 real server/socket/bridge tests),
  `tests/test_product_demos.py` (3). 28 new tests, 416 total.
- Docs: `docs/product/` README, QUICKSTART, CLI_REFERENCE, HANDOFF_DEMO,
  AGENT_CONNECTIVITY, TROUBLESHOOTING, ARCHITECTURE_INVENTORY,
  BASELINE_VERIFICATION, READINESS + `evidence/` sanitized demo reports.
- `SHIFT_01_REPORT.md` — final report (outcome, deliverables, verification
  evidence, constraints compliance, issues fixed, limitations,
  recommendations, artifact index).
- Checkpoints updated at milestones (12:08, 12:20, 12:30, closure) with real
  timestamps and observed results.

## Final verification
- `python3.12 -m unittest` -> **416 tests in 31.495 s, OK** (388 baseline + 28
  product), run 2026-12-27 12:30:27 EST.
- `python3.12 -m tools.handoff_demo` -> ok true, **32/32 checks**, 33
  processes, 1.405 s; saved `docs/product/evidence/handoff-demo-report.json`.
- `python3.12 -m tools.project_memory_demo` -> ok true, **22/22 checks**, 22
  processes, 0.983 s; saved `docs/product/evidence/project-memory-demo-report.json`.
- `python3.12 -m tools.handoff_demo --repeat 2` -> ok true, 2/2 runs.
- Quickstart commands executed on fresh disposable workspace with documented
  outputs; MCP launch checked from unrelated cwd with absolute `PYTHONPATH`
  and documented args; markdown links checked.
- Git/temp hygiene: only intended new files (18 product/doc/evidence files +
  checkpoints/report) relative to `814e55d`; no `/private/tmp/sqm-*` or demo
  scratch dirs left; base checkout clean.

## Key limitations / notes (see docs/product/READINESS.md and TROUBLESHOOTING.md)
- One process per workspace (`Service` flock): while `mcp-bridge` runs, other
  CLI commands on that workspace exit 3 `workspace_busy`; second bridge fails.
- Filesystem-owner trust model (0700) + application identities; no encryption
  at rest, no OS-user isolation, no hosted/multi-user readiness.
- `status` visible counts use `Service._auth`/`_visible` + read-only
  `sqlite_master` under a short-lived read grant (documented).
- No delete/unrestrict/export/backup/package entry point yet.
- `remember` supports `text`/`document` only; other kinds via MCP tools.
- Experimental hybrid retrieval stays opt-in (`SQUIRREL_HYBRID=1`); no
  retrieval-quality evaluation or algorithm changes.
- All demos synthetic/scripted; project demo does not use an LLM.
- Owner decisions remain: pilot acceptance, local merge, and next slice.

## Next action
None within this shift. Await Harsha's review, pilot acceptance, merge
decision, and authorization for follow-up work.
