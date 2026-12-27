# Baseline and Verification Record

All commands below were executed from the isolated worktree
`/Users/harsha/Harsha/Code/squirrel/SquirrelSprintWork/opencode-product-shift-01`
on branch `opencode/product-shift-01`, created from the unified research
candidate `814e55d6fd506b6f36779b9febd0fe68856eafc2`.

## Environment

Observed on 2026-12-27 (EST, UTC-05:00):

- Reference interpreter: `/Users/harsha/.local/bin/python3.12` -> Python 3.12.12.
- Test runner: Python standard library `unittest` (pytest is not installed).
- Dependencies: standard library and existing repository modules only; the
  package declares no runtime dependencies.
- Network: no external network calls were made by the CLI, demos, or product
  tests. Product tests set scrubbed `SQUIRREL_*` environment variables. The
  `doctor` command performs its existing optional loopback-only probe of local
  Ollama (see `CLI_REFERENCE.md`); the hybrid-failure test points at
  `http://127.0.0.1:1` (connection refused) and at a documentation-only remote
  address rejected by the engine's loopback guard without a request.
- Spending: $0. No model downloads, hosted services, or external providers.

## Baseline before product changes

| Check | Result |
| --- | --- |
| Starting commit present | `814e55d6fd506b6f36779b9febd0fe68856eafc2` yes |
| `python3.12 -m unittest` | **388 tests passed, 0 failed, 0 skipped** in 11.4 s |
| Planning check `python3 Squirrel_Goals_v1/check.py` (read-only) | Reported Phase 2, Sprint 21l, HOLD promotion; no planning file was modified |

## Final verification (Shift 01)

| Check | Result |
| --- | --- |
| `python3.12 -m unittest` | **416 tests passed, 0 failed, 0 skipped** in 31.6 s |
| Added product tests | 28 (22 CLI, 3 MCP end-to-end, 3 demo tests); baseline 388 unchanged and passing |
| `python3.12 -m tools.handoff_demo` | ok `true`, **32/32 checks**, 33 fresh CLI subprocesses, 1.45 s |
| `python3.12 -m tools.handoff_demo --repeat 2` | ok `true`, 2/2 runs, each 32/32 checks |
| `python3.12 -m tools.project_memory_demo` | ok `true`, **22/22 checks**, 22 fresh CLI subprocesses, 0.99 s |
| `python3.12 -m tools.project_memory_demo --repeat 2` | ok `true`, 2/2 runs, each 22/22 checks |
| `python3.12 -m unittest tests.test_product_cli` | 22 tests OK |
| `python3.12 -m unittest tests.test_product_mcp` | 3 tests OK |
| `python3.12 -m unittest tests.test_product_demos` | 3 tests OK |
| Demo cleanup | Product tests assert no new `squirrel-handoff-*`, `squirrel-project-demo-*`, or `sqm-*` temporary directories remain after normal runs |

## What the product tests cover

`tests/test_product_cli.py` (22 tests, disposable workspaces, each CLI call a
fresh subprocess):

- Init: fresh layout and permissions (`workspace.json` 0600, `private` 0700),
  idempotent repeat, environment/default-home selection, mismatched identity,
  nonempty directory, symlink root, orphan private store, Git working tree
  rejection with cleanup, invalid identifiers, corrupt config, unwritable
  parent.
- Remember/search/show: text and file ingestion, headings/fixed document
  strategies, default `note-<digest>` source, revision updates, stale parent
  conflicts, idempotent replace, exact/NL/unicode queries, all seven strategy
  names, progressive/strong, large-document chunking, source filter, limits,
  abstain, insufficient budget, conditions pass-through, show of current and
  stale revisions, input validation (empty, secret-like, oversized, symlink,
  binary, invalid UTF-8, invalid options) leaving no stored data.
- Boundaries: restricted source content and metadata hidden from non-owners,
  identical unauthorized and missing responses, owner visibility, creator vs
  actor on restrict, read-only and submit-only identities, revocation taking
  effect in the next process, denied contributions leaving no data, workspace
  independence, scope identity differences, read-only config reads, config
  corruption detection, missing store detection and re-init recovery, unsafe
  store permissions.
- Handoff/resume: minimal handoff with unavailable fields reported, full spec
  round trip through all sections, CLI flag/spec combination, invalid spec
  rejection with no change, idempotent identical handoff, multi-revision stale
  claims with restated fields kept current, historical revision attribution,
  receiver-authored handoff, restricted handoff invisibility, related search
  query, custom handoff source name.
- Doctor: safe and non-creating before init, workspace-ready checks, optional
  failure diagnostics with remediation (permissions, missing store, corrupt
  config, unwritable parent, hybrid unavailable, remote Ollama refusal),
  warning/configured reporting.
- CLI behavior: help, version, argument errors, JSON errors on stdout, human
  errors on stderr, no tracebacks for expected errors, exit codes, grants and
  human output formats, cross-process persistence.

`tests/test_product_mcp.py` (3 tests, real `mcp-bridge` launcher, real
`server.py` child, real Unix socket, real `mcp.py` child):

- Initialize protocol negotiation, not-initialized gating, ping, second
  initialize rejection, exact 11-tool catalog and schemas, absence of
  delete/restrict/delegate/owner tools.
- Malformed JSON, non-finite JSON, wrong JSON-RPC version, unknown method,
  invalid tool calls/arguments with correct JSON-RPC error codes.
- `squirrel_submit` idempotent retry, conflict on changed payload, stale-parent
  conflict, job completion polling, update, `squirrel_contribute` attribution
  and conditions, `squirrel_retrieve`, `squirrel_search` clarification without
  conditions and context with conditions, `squirrel_expand` single use,
  `squirrel_parts`, `squirrel_inspect` (current/stale/missing), `squirrel_shared`,
  `squirrel_dependencies`, `squirrel_readiness`.
- Read-only bridge: restricted content and metadata hidden from search,
  retrieve, inspect, readiness and shared; identical responses for hidden vs
  missing; write tools denied by the service; no data written.
- Workspace lock: CLI reports `workspace_busy` (exit 3) while a bridge runs; a
  second bridge fails cleanly with no traceback; clean stdin-EOF shutdown
  removes the temporary socket directory; restart sees persisted state.
- Launch failures: missing workspace, unknown identity, missing `read`
  permission, permission escalation attempt, all clean with stable exit codes
  and no workspace lock or data left behind.

`tests/test_product_demos.py` (3 tests) runs both demos as subprocesses with
environment scrubbing, validates reports and cleanup, checks `--repeat 2`, and
checks `--keep` retention/removal.

## Manual verification highlights

- Fresh quickstart sequence (init, status, remember, replace, search, handoff,
  resume, grant, resume as teammate, doctor) executed successfully; captured
  excerpts are in `QUICKSTART.md`.
- All seven `--strategy` names returned results with default configuration in
  a probe workspace.
- `python3.12 -m memengine.cli --help`, `--version`, and subcommand help were
  verified.
- No test, demo, or command wrote to the owner's active checkout
  (`/Users/harsha/Harsha/Code/squirrel/Squirel`) or to `Squirrel_Goals_v1/`.

See `SHIFT_01_REPORT.md` at the worktree root for the complete shift record,
timestamps, commit list, and limitations.
