# Baseline and Verification Record

All commands below were executed from the isolated Shift 02 worktree
`/Users/harsha/Harsha/Code/squirrel/SquirrelSprintWork/opencode-product-shift-02`
on branch `opencode/product-shift-02`, created from the Shift 01 close commit
`5ae4da9` (which builds on the unified research candidate
`814e55d6fd506b6f36779b9febd0fe68856eafc2`).

## Environment

Observed on 2026-12-27 (EST, UTC-05:00):

- Reference interpreter: `/Users/harsha/.local/bin/python3.12` -> Python 3.12.12.
- Test runner: Python standard library `unittest` (pytest is not installed).
- Dependencies: standard library and existing repository modules only; the
  package declares no runtime dependencies. Packaging uses a dependency-free
  stdlib PEP 517 backend (`tools/squirrel_build.py`); no third-party build
  backend is required.
- Network: no external network calls were made by the CLI, demos, packaging
  tests, or product tests. Product tests set scrubbed `SQUIRREL_*` environment
  variables. Packaging tests run pip with `--no-index --no-deps
  --no-build-isolation --no-cache-dir` in temporary directories. The `doctor`
  command performs its existing optional loopback-only probe of local Ollama
  (see `CLI_REFERENCE.md`); the hybrid-failure test points at
  `http://127.0.0.1:1` (connection refused) and at a documentation-only remote
  address rejected by the engine's loopback guard without a request.
- Spending: $0. No model downloads, hosted services, package publication,
  external providers, daemons, or real agent config edits.

## Baseline before product changes

| Check | Result |
| --- | --- |
| Starting commit present | `5ae4da9` (Shift 01 close; contains all Shift 01 product work) yes |
| Shift 01 close suite | **416 tests passed, 0 failed, 0 skipped** (388 pre-existing + 28 Shift 01 product tests) |
| `python3.12 -m unittest` pre-existing suite | 388 tests unchanged and passing in every Shift 02 run |
| Planning check `python3 Squirrel_Goals_v1/check.py` (read-only, run from planning root) | Reported Phase 2, Sprint 21l, HOLD promotion; no planning file was modified |

## Final verification (Shift 02)

| Check | Result |
| --- | --- |
| `python3.12 -m unittest` (15:35:53–15:36:31 EST) | **427 tests passed, 0 failed, 0 skipped** in 38.378 s |
| Added Shift 02 tests | **11** (3 status API, 6 lifecycle/backup/restore, 2 packaging); previous 416 unchanged and passing |
| `python3.12 -m tools.handoff_demo --report docs/product/evidence/handoff-demo-report.json` | ok `true`, **32/32 checks**, 33 fresh CLI subprocesses, **1.765 s** |
| `python3.12 -m tools.project_memory_demo --report docs/product/evidence/project-memory-demo-report.json` | ok `true`, **22/22 checks**, 22 fresh CLI subprocesses, **1.149 s** |
| `python3.12 -m tools.handoff_demo --repeat 2` | ok `true`, **2/2 runs** passed |
| `python3.12 -m unittest tests.test_product_status_api` | 3 tests OK |
| `python3.12 -m unittest tests.test_product_lifecycle` | 6 tests OK |
| `python3.12 -m unittest tests.test_product_packaging` | 2 tests OK |
| Offline wheel build + `--target` install + console scripts (15:36:50–15:36:51 EST) | Built `project_squirel-0.0.1-py3-none-any.whl` (122,269 bytes, sha256 `550fbd1a…`), installed to temp target; `squirrel --version` -> `squirrel 0.1`; `squirrel-mcp --help` showed bridge usage; `squirrel init/remember/status` on temp workspace -> `sources=1`, `schema_ok=True`; temp dirs removed |
| Fresh quickstart workspace (15:35 EST) | Executed init/doctor/remember/replace/search/show/handoff/resume/grant/restrict/denied paths, then `export`, `verify`, `delete`, `status`, `restore` into a fresh workspace, restored `show`, and refused non-empty target restore (exit `3`); outputs captured in `QUICKSTART.md`; disposable dirs removed |
| Base/planning hygiene | Base checkout `/Users/harsha/Harsha/Code/squirrel/Squirel` clean at `acbfcb4`; Shift 01 worktree clean at `5ae4da9`; `Squirrel_Goals_v1/` untouched; no `/private/tmp/sqm-*`, demo, or packaging scratch directories left behind |
| Documentation relative links | All `docs/product/*` Markdown links resolve |

**Baseline parity:** all 388 pre-existing tests pass unchanged in every run.
No retrieval/ranking/ingestion/MCP/scope module changed. Engine change in Shift
02 is limited to additive `Service.visibility_counts` and `STORE_TABLES` in
`memengine/v2/service.py`.

## What the Shift 02 product tests cover

`tests/test_product_status_api.py` (3 tests, direct `Service` API):

- `visibility_counts` requires a valid active grant with `read` (fake, `None`,
  non-string and submit-only tokens raise `PermissionError`), writes no audit
  rows, returns exact count keys only (no source names or content canaries),
  and reports zero counts on an empty store.
- Store schema check reports sorted `missing_tables` and `schema_ok=False`
  when expected tables are dropped.
- Pending job/incomplete source counts before `run_one()`, completion after,
  restricted source visibility (owner sees 1, reader sees 0), and a failing
  processor retrying up to `MAX_ATTEMPTS` then reporting `failed_jobs=1` and
  `incomplete_sources=1`.

`tests/test_product_lifecycle.py` (6 CLI tests, each call a fresh subprocess):

- Help/capabilities list the new commands and options.
- `delete`: missing `--yes` exits `2` and changes nothing; read-only and unknown
  identities exit `4`; invalid identifier exits `2`; `read,delete` identity
  deletes; JSON shape and version increment; tombstone behavior (`show`/
  repeat `delete` exit `5`, `search` no result, `status` count 0, re-`remember`
  conflict exit `6`); human output.
- `--retain`: dependency exception rows with the deleted source as origin are
  preserved with `--retain` and removed without it (verified via engine
  `dependencies`).
- `export`/`backup`: JSON shape, format, workspace identity, SHA-256/size
  against actual bytes, SQLite summary, file metadata, `0600` mode, zip member
  set, manifest contents/checksums, exact `workspace.json` bytes, alias
  behavior and human output; existing destination refused (exit `6`) without
  modifying bytes, inside-workspace path and missing parent refused (exit `2`).
- `verify` standalone (no workspace) and human output; restore into fresh and
  existing empty targets with mode checks; restored content/state verified via
  `show`, `status`, `doctor`, and new writes; original workspace untouched;
  non-empty/file/symlink targets refused (exit `3`) without modifying them;
  nested target creation.
- Restore into Git working tree refused (exit `3`) with no files/directories
  left behind (absent and pre-existing empty target cases).
- Invalid bundles: missing file (exit `5`, no target created), symlink/dir and
  garbage (exit `2` `invalid_backup`), missing member, extra member, bad JSON,
  unsupported format, checksum mismatch, workspace-identity mismatch, corrupt
  SQLite (all exit `2` `invalid_backup` with specific message, no target side
  effects); untouched valid bundle still verifies.

`tests/test_product_packaging.py` (2 offline tests, skipped only if pip absent):

- Builds the wheel offline with pip into a temp dir (`--no-deps
  --no-build-isolation --no-cache-dir --no-index`), asserts filename and no
  repo pollution, validates zip integrity, required modules, `METADATA`,
  `WHEEL`, `entry_points.txt`, `top_level.txt`, and every `RECORD` SHA-256/size.
- Installs the wheel with `pip install --no-deps --no-index --target`, then runs
  the real installed `squirrel` and `squirrel-mcp` scripts from a temp cwd with
  `PYTHONPATH=<target>` and scrubbed `HOME`: import origin, `--version`,
  `--help` command list, `squirrel-mcp --help`, and packaged
  `init`/`remember`/`status` (visible sources 1).
- Builds the sdist through `tools/squirrel_build.py`, checks required files,
  all `memengine/**/*.py` modules, absence of `__pycache__`/`.pyc`, metadata,
  and rebuilds a valid wheel from the sdist offline.

Shift 01 product tests (`tests/test_product_cli.py` 22,
`tests/test_product_mcp.py` 3, `tests/test_product_demos.py` 3) continue to
pass unchanged; their coverage is summarized in `SHIFT_01_REPORT.md`.

## Manual verification highlights (Shift 02)

- Fresh quickstart sequence executed on a disposable workspace including the
  new lifecycle commands; captured excerpts are in `QUICKSTART.md`.
- Lifecycle smoke: init -> remember -> export -> verify -> delete -> show
  (`exit 5`) -> status -> restore into fresh workspace -> show restored content
  -> status counts restored -> restore into non-empty workspace refused
  (`exit 3`).
- Offline packaging smoke as listed in the final table above; wheel built
  from the checkout with no network/index and console scripts ran against a
  disposable workspace.
- Legacy Shift 01 workspace owner rights lack `delete` by design; documented
  remediation (`grant owner --permissions
  read,submit,contribute,restrict,delete`) in `CLI_REFERENCE.md`,
  `LIFECYCLE_AND_BACKUP.md`, and `TROUBLESHOOTING.md`.
- No test, demo, or command wrote to the owner's active checkout
  (`/Users/harsha/Harsha/Code/squirrel/Squirel`) or to `Squirrel_Goals_v1/`.

See `SHIFT_02_REPORT.md` at the worktree root for the complete Shift 02 record
and `SHIFT_01_REPORT.md` for Shift 01.
