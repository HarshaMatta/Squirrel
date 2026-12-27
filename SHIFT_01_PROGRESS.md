# Shift 01 Progress — Project Squirrel Productization

## Time
- Shift start: 2026-12-27 12:05:18 EST
- Intended completion: 2026-12-27 15:05:18 EST
- Last update: 2026-12-27 12:30 EST
- Elapsed: ~25 min

## Workspace
- Worktree: `/Users/harsha/Harsha/Code/squirrel/SquirrelSprintWork/opencode-product-shift-01`
- Branch: `opencode/product-shift-01`
- Starting commit: `814e55d6fd506b6f36779b9febd0fe68856eafc2` (unified research candidate)
- Latest local commit: `1331906` ("Add developer CLI, cross-process handoff demo, and product tests"); subsequent work committed separately. Local only — nothing pushed or merged.
- Base repo untouched: `/Users/harsha/Harsha/Code/squirrel/Squirel`

## Active objective
Productize the existing V2 memory engine as a developer CLI, cross-process
handoff workflow, and scoped MCP connection path; document verified behavior.
Status: implementation and documentation complete; final report and final
verification in progress.

## Completed
- Baseline: `python3.12 -m unittest` -> 388 tests OK (11.4 s).
- Implemented `memengine/cli.py` (thin adapter over existing `Service.call`
  authorization path; no second memory implementation):
  - commands: `init`, `status`, `grant`, `restrict`, `remember`, `search`,
    `show`, `handoff`, `resume`, `doctor`, `mcp-bridge`
  - owner control plane (`init`, `grant`) + scoped runtime operations delegated
    per invocation; bearer tokens are in-memory only and revoked after use
  - stable exit codes 0/1/2/3/4/5/6/7/130; `--json` emits one JSON object
  - `handoff` stores versioned document + attributed claims; `resume`
    reconstructs fields, marks missing fields unavailable, separates current
    vs stale claims (restated assertions are not reported as stale)
  - `mcp-bridge` launches existing `memengine.v2.server` + `memengine.v2.mcp`
    with a short-lived grant passed on descriptor 3; child server stderr is
    captured so stdio stays clean JSON-RPC only.
- Implemented `tools/handoff_demo.py`: synthetic invoice project driven across
  33 fresh CLI subprocesses (init, sender, receiver, verifier,
  restricted_receiver, revision) -> 32/32 checks pass, ~1.45 s, disposable
  cleanup; `--repeat 2` -> 2/2 runs pass.
- Implemented `tools/project_memory_demo.py`: disposable miniature
  invoice-ledger project; runs real `unittest` before/after a prepared fix
  (4 tests: FAILED (failures=3) -> OK), records requirements, decision
  revision, evidence, handoff v1/v2, verifies stale/current behavior and
  read-only boundary -> 22/22 checks pass, 22 fresh CLI subprocesses, ~0.99 s;
  `--repeat 2` covered by tests.
- Added product tests: `tests/product_helpers.py`, `tests/test_product_cli.py`
  (22 tests), `tests/test_product_mcp.py` (3 real server/socket/bridge tests),
  `tests/test_product_demos.py` (3 tests). Total 28 new tests.
- Wrote `docs/product/`: README index, QUICKSTART, CLI_REFERENCE, HANDOFF_DEMO,
  AGENT_CONNECTIVITY, TROUBLESHOOTING, ARCHITECTURE_INVENTORY,
  BASELINE_VERIFICATION, READINESS.
- Fixed discovered defects: re-`init` after store loss re-seeds only a missing
  owner rights row; handoff claim order restored; restated handoff claims no
  longer reported as stale; tiny/invalid budget validation; child server
  traceback no longer leaks to launcher stderr on busy workspace; clean MCP
  test teardown removes temporary socket dirs.
- Scenario-based README and documentation command sequences executed on fresh
  disposable workspaces (including MCP launch from an unrelated cwd with
  absolute `PYTHONPATH`); markdown relative links checked.
- Full suite: `python3.12 -m unittest` -> 416 tests OK (31.4 s).

## Commands executed (highlights)
- `python3.12 -m unittest tests.test_product_cli` -> 22 OK
- `python3.12 -m unittest tests.test_product_mcp` -> 3 OK
- `python3.12 -m unittest tests.test_product_demos` -> 3 OK
- `python3.12 -m tools.handoff_demo` -> ok true, 32/32 checks, 1.45 s
- `python3.12 -m tools.handoff_demo --repeat 2` -> ok true, 2/2 runs
- `python3.12 -m tools.project_memory_demo` -> ok true, 22/22 checks, 0.99 s
- `python3.12 -m unittest` -> 416 OK (31.4 s)

## Latest tests
- 416 passed, 0 failed, 0 skipped (388 baseline + 28 product tests), 31.4 s
  (last full run 2026-12-27 12:25 EST; final re-run before close pending)

## Known limitations / notes
- One process may open a workspace at a time (`Service` flock). A CLI call
  while an `mcp-bridge` is running reports `workspace_busy` (exit 3). Existing
  engine behavior; tested and documented.
- `status` reads visible source/job counts through the `Service` instance
  internals under a short-lived grant; all memory operations and content reads
  go through `Service.call`. Documented explicitly.
- `remember` on an existing source without `--replace` conflicts (exit 6);
  `--replace` with identical content is deduplicated by the engine.
- `restrict` is relative to the source's original owner identity (creator),
  not the identity that ran `restrict`; no unrestrict/delete/export command.
- Experimental hybrid retrieval stays opt-in via `SQUIRREL_HYBRID=1`; `doctor`
  reports local Ollama readiness without external provider calls.
- Workspace identity is local filesystem ownership (0700) + application-level
  identities; not OS-user isolation or encryption at rest. See READINESS.md.

## Next action
- Commit docs + project memory demo + test additions, write
  `SHIFT_01_REPORT.md`, run final full suite and demos, close checkpoints,
  inspect git state. No push/merge.
