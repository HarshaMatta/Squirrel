# Shift 01 Progress — Project Squirrel Productization

## Time
- Shift start: 2026-12-27 12:05:18 EST
- Intended completion: 2026-12-27 15:05:18 EST
- Last update: 2026-12-27 12:20 EST
- Elapsed: ~15 min

## Workspace
- Worktree: `/Users/harsha/Harsha/Code/squirrel/SquirrelSprintWork/opencode-product-shift-01`
- Branch: `opencode/product-shift-01`
- Starting commit: `814e55d6fd506b6f36779b9febd0fe68856eafc2` (unified research candidate)
- Latest local commit: see `git log -1` (local only; nothing pushed or merged)
- Base repo untouched: `/Users/harsha/Harsha/Code/squirrel/Squirel`

## Active objective
Productize the existing V2 memory engine as a developer CLI, cross-process
handoff workflow, and scoped MCP connection path; document verified behavior.

## Completed
- Baseline: `python3.12 -m unittest` -> 388 tests OK (11.4 s).
- Implemented `memengine/cli.py` (thin adapter over existing `Service.call`
  authorization path; no second memory implementation):
  - commands: `init`, `status`, `grant`, `restrict`, `remember`, `search`,
    `show`, `handoff`, `resume`, `doctor`, `mcp-bridge`
  - owner control plane (`init`, `grant`) + scoped runtime operations delegated
    per invocation; bearer tokens are in-memory only and revoked after use
  - stable exit codes 0/2/3/4/5/6/7/1; `--json` emits one JSON object
  - `handoff` stores versioned handoff source + attributed claims; `resume`
    reconstructs fields, marks missing fields unavailable, separates current
    vs stale claims (restated assertions are not reported as stale)
  - `mcp-bridge` launches existing `memengine.v2.server` + `memengine.v2.mcp`
    with a short-lived grant passed on descriptor 3; child server stderr is
    captured so stdio stays clean JSON-RPC only.
- Implemented `tools/handoff_demo.py`: synthetic invoice project driven across
  33 fresh CLI subprocesses (sender, receiver, verifier, restricted receiver,
  revision) -> 32/32 checks pass, ~1.4 s, disposable workspace cleanup.
- Added `tests/product_helpers.py`, `tests/test_product_cli.py` (21 tests),
  `tests/test_product_mcp.py` (3 tests, real server + socket + bridge processes).
- Fixed discovered defects: re-`init` after store loss now re-seeds only a
  missing owner rights row; handoff claim order restored; restated handoff
  claims no longer reported as stale; tiny/invalid budget validation; child
  server traceback no longer leaks to launcher stderr on busy workspace.
- Full suite: `python3.12 -m unittest` -> 412 tests OK (27.4 s).

## Commands executed (highlights)
- `python3.12 -m unittest tests.test_product_cli` -> 21 OK
- `python3.12 -m unittest tests.test_product_mcp` -> 3 OK
- `python3.12 -m tools.handoff_demo` -> ok true, 32/32 checks
- `python3.12 -m unittest` -> 412 OK

## Latest tests
- 412 passed, 0 failed, 0 skipped (388 baseline + 24 product tests), 27.36 s

## Known limitations / notes
- One process may open a workspace at a time (`Service` flock). A CLI call
  while an `mcp-bridge` is running reports `workspace_busy` (exit 3). This is
  existing engine behavior and is tested.
- `status` reads visible source/job counts through the `Service` instance
  internals under a revoked/unrevoked temporary grant; all memory operations
  and all content reads go through `Service.call`.
- `remember` on an existing source without `--replace` conflicts (exit 6);
  `--replace` with identical content is deduplicated by the engine.
- `restrict` is relative to the source's original owner identity (creator),
  not the identity that ran `restrict`.
- Experimental hybrid retrieval stays opt-in via `SQUIRREL_HYBRID=1`; `doctor`
  reports local Ollama readiness without network provider calls.

## Next action
- Add `tools/project_memory_demo.py` (disposable mini repo bug-fix memory flow),
  write `docs/product/*`, verify every documented command from fresh storage,
  then write `SHIFT_01_REPORT.md` and run final checks.
