# Shift 02 Progress — Project Squirrel Product Lifecycle, Backup and Packaging

## Time
- Shift start: 2026-12-27 15:22:19 EST (worktree created)
- Closed: 2026-12-27 15:38 EST
- Last update: 2026-12-27 15:38 EST

## Workspace
- Worktree: `/Users/harsha/Harsha/Code/squirrel/SquirrelSprintWork/opencode-product-shift-02`
- Branch: `opencode/product-shift-02`
- Starting commit: `5ae4da9` (Shift 01 close; lineage from unified research candidate `814e55d6fd506b6f36779b9febd0fe68856eafc2`)
- Feature commit: `d659a16` ("Add source lifecycle, backup/restore, status counts API, and local packaging")
- Closing checkpoint commit: the commit containing this closure record (`git log -1`); local only — nothing pushed, merged, rebased, or forced.
- Base repo untouched: `/Users/harsha/Harsha/Code/squirrel/Squirel` (clean at `acbfcb4`)
- Shift 01 worktree untouched: clean at `5ae4da9`
- `Squirrel_Goals_v1/` untouched.

## Final state: COMPLETE (owner review pending)
All deliverables planned for Shift 02 were implemented, verified, documented,
and committed locally. No blockers remain. Owner decisions requested: review/
acceptance, merge decision, and authorization for any follow-up slice.

## Completed
- Baseline: Shift 01 close had 416 tests (388 pre-existing + 28 product tests).
- `memengine/v2/service.py`: added public read-only, auth-checked
  `Service.visibility_counts(token)` and shared `STORE_TABLES` (21 tables).
  Only engine change; no retrieval/ranking/ingestion/MCP changes.
- `memengine/cli.py`: `status` now calls `visibility_counts`; added `delete`
  (confirmation, read+delete, engine tombstone, `--retain`), `export`/`backup`,
  `verify`, `restore`; fresh `init` seeds owner `delete`; added
  `console_main`/`mcp_console_main` and `prog` support.
- `memengine/backup.py`: `squirrel.backup.v1` ZIP bundle creation/validation/
  extraction; SQLite backup API snapshot, SHA-256/size manifest, strict member/
  size/format/checksum/workspace-identity checks, read-only SQLite integrity
  and schema checks, private staging, mode `0600`, no overwrite.
- `tools/squirrel_build.py` + `pyproject.toml`: dependency-free PEP 517
  backend, `squirrel` and `squirrel-mcp` console scripts; `.gitignore` ignores
  local build artifacts.
- Tests: 11 new (3 status API, 6 lifecycle/backup/restore, 2 packaging);
  previous 416 unchanged.
- Docs: new `docs/product/LIFECYCLE_AND_BACKUP.md`, `docs/product/PACKAGING.md`;
  updated product README, QUICKSTART, CLI_REFERENCE, READINESS,
  ARCHITECTURE_INVENTORY, TROUBLESHOOTING, AGENT_CONNECTIVITY, HANDOFF_DEMO,
  BASELINE_VERIFICATION, evidence README/reports.
- `SHIFT_02_REPORT.md` — final report (outcome, deliverables, verification
  evidence, constraints compliance, issues fixed, limitations, recommendations,
  artifact index).

## Final verification
- `python3.12 -m unittest` -> **427 tests in 38.378 s, OK** (388 baseline + 39
  product), run 2026-12-27 15:35:53–15:36:31 EST.
- `python3.12 -m tools.handoff_demo` -> ok true, **32/32 checks**, 33
  processes, 1.765 s; `--repeat 2` -> 2/2 runs; report refreshed.
- `python3.12 -m tools.project_memory_demo` -> ok true, **22/22 checks**, 22
  processes, 1.149 s; report refreshed.
- Fresh quickstart workspace including `export`/`verify`/`delete`/`restore`
  executed on disposable dirs; restored content verified; non-empty target
  refused exit 3; dirs removed.
- Offline packaging smoke: wheel built (`project_squirel-0.0.1-py3-none-any.whl`,
  122,269 bytes, sha256 `550fbd1a…`), installed to `--target`, `squirrel
  --version` -> `squirrel 0.1`, `squirrel-mcp --help` printed usage, packaged
  init/remember/status worked; temp dirs removed.
- Git/temp hygiene: base checkout clean at `acbfcb4`, Shift 01 worktree clean
  at `5ae4da9`, planning check read-only (Phase 2, Sprint 21l, HOLD), no temp
  or build leftovers; markdown links resolve.

## Key limitations / notes (see docs/product/READINESS.md and TROUBLESHOOTING.md)
- One process per workspace (`Service` flock): while `mcp-bridge` runs, other
  CLI commands including backup/delete/restore exit 3 `workspace_busy`.
- Filesystem-owner trust model (0700) + application identities; no encryption
  at rest; backup bundles are full and unencrypted (mode 0600).
- `delete` is irreversible in-workspace, leaves a tombstone, no `undelete`/
  `unrestrict`; recovery is restoring a pre-deletion backup into a fresh/empty
  workspace. Legacy Shift 01 workspaces need owner `grant ... delete`.
- `restore` never overwrites; target must be absent/empty and outside Git.
- Packaging is local/offline only: no publication/signing/license/version
  decision; validated via `pip --target` (reference Python lacks setuptools and
  venv ensurepip fails here).
- MCP real-host smoke still not performed (agent-config access not authorized);
  no MCP tools for lifecycle commands.
- Experimental hybrid retrieval stays opt-in (`SQUIRREL_HYBRID=1`); no
  retrieval-quality evaluation or algorithm changes.
- All tests/demos are synthetic; no soak/fuzz/fault-injection coverage.
- Owner decisions remain: pilot acceptance, local merge, follow-up scope.

## Next action
None within this shift. Await Harsha's review, pilot acceptance, merge
decision, and authorization for follow-up work.
