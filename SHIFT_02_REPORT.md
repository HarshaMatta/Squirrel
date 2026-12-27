# Project Squirrel — Autonomous Engineering Shift 02 Report

**Shift:** Autonomous Engineering Shift 02 — Source lifecycle (`delete`),
whole-workspace backup/verify/restore, public visibility-count API, and local
offline packaging/console scripts on top of the Shift 01 developer CLI.

**Window:** worktree created 2026-12-27 15:22:19 EST; all deliverables
completed and verified by **2026-12-27 15:38 EST**.

**Workspace:** `/Users/harsha/Harsha/Code/squirrel/SquirrelSprintWork/opencode-product-shift-02`
(worktree), branch `opencode/product-shift-02`, starting commit `5ae4da9`
(Shift 01 close, built on unified research candidate
`814e55d6fd506b6f36779b9febd0fe68856eafc2`).

**Local commits (nothing pushed, merged, rebased, or forced):**

| Commit | Summary |
| --- | --- |
| `d659a16` | Add source lifecycle, backup/restore, status counts API, and local packaging (code, tests, docs, refreshed demo evidence) |
| closing commit | Adds this report, progress/state checkpoints, and updates doc indexes (HEAD; see `git log -1`) |

**Base checkout:** `/Users/harsha/Harsha/Code/squirrel/Squirel` remains clean at
`acbfcb4`; the Shift 01 worktree remains clean at `5ae4da9`. `Squirrel_Goals_v1/`
was not modified (read-only planning check reported Phase 2, Sprint 21l, HOLD
promotion). No other worktree was modified.

---

## 1. Outcome (user impact)

On the same local-only CLI, a developer can now:

- **Delete a source** irreversibly through the existing engine deletion
  operation (`delete --source NAME --yes [--retain]`), with explicit
  confirmation, permission checks, tombstone semantics, and optional retained
  dependency rows.
- **Back up the whole workspace** consistently to one owner-only ZIP bundle
  (`export PATH`, alias `backup PATH`) and **verify** it independently of any
  workspace (`verify BUNDLE`).
- **Restore** a verified bundle into a fresh or empty workspace outside Git
  (`restore BUNDLE [--workspace DIR]`), with no overwrite and cleanup on
  failure.
- **Read status counts through a public engine API**
  (`Service.visibility_counts(token)`) rather than product code reaching into
  engine internals; `status` now uses it.
- **Install/run locally** via a dependency-free PEP 517 wheel with `squirrel`
  and `squirrel-mcp` console scripts, built and installed fully offline; sdist
  also builds and rebuilds a valid wheel.

The engine remains the single implementation: no second memory store,
retrieval/ranking change, cloud upload, encryption product, daemon, or
external provider was added. The only engine file change is additive
`STORE_TABLES` and `Service.visibility_counts` in
`memengine/v2/service.py`.

---

## 2. What was delivered

### 2.1 Public status counts API — `memengine/v2/service.py`

- Added `STORE_TABLES` (the 21 expected engine tables) and
  `Service.visibility_counts(token)`.
- Auth-checked (`read` in active grant and current rights) and read-only: no
  audit entries or database writes; returns counts only (no names/content):
  `visible{sources, pending_jobs, failed_jobs}`, `incomplete_sources`, and
  `store{schema_ok, missing_tables}`.
- `status` and `doctor` use `STORE_TABLES`; `status` uses
  `visibility_counts` under a short-lived grant. No `_auth`/`_visible`/
  `sqlite_master` direct access remains in `status`.

### 2.2 Lifecycle and backup CLI — `memengine/cli.py`, `memengine/backup.py`

- **`delete --source NAME --yes [--retain] [--as USER]`**: requires `read` +
  `delete`; `--yes` mandatory (exit 2 otherwise, no change); calls engine
  `Service.call(token, "delete", ...)` at the current head version. Leaves a
  deleted source tombstone (`deleted=1`, version+1): name cannot be reused
  (`remember` exit 6), `show`/repeat `delete` exit 5. `--retain` passes
  `retain=True` to preserve retained dependency exception rows where the
  deleted source is the origin. Fresh `init` now seeds owner rights with
  `delete` too; existing Shift 01 workspaces need
  `grant owner --permissions read,submit,contribute,restrict,delete` (documented).
- **`export PATH` / `backup PATH`**: owner-level full backup; holds workspace
  lock; snapshots SQLite through the SQLite backup API while live; validates
  snapshot integrity (`PRAGMA integrity_check`) and all `STORE_TABLES`; writes
  ZIP `squirrel.backup.v1` with exactly `manifest.json`, `workspace.json` and
  `service.sqlite`; SHA-256/size per file in manifest; mode `0600`; refuses
  existing/symlink destination (exit 6), missing parent or destination inside
  workspace (exit 2), and never overwrites.
- **`verify BUNDLE`**: workspace-independent validation into a private temp
  staging directory (removed after); strict member set, size caps (1 MiB
  manifest, 2 GiB total), manifest JSON/format/digest checks, workspace
  config/identity match against manifest, read-only SQLite integrity and
  schema checks; invalid bundles exit 2 `invalid_backup` with specific message.
- **`restore BUNDLE [--workspace DIR]`**: validates like `verify`, then writes
  only into an absent or existing **empty** real directory outside any Git
  working tree; refuses non-empty/file/symlink target (exit 3
  `workspace_conflict`) and Git target (exit 3 `workspace_unusable`) with no
  files left; sets modes `0700` dirs / `0600` files; opens real `Service` on
  restored store for engine safety/schema checks and job normalization; cleans
  partial files/created dirs on failure (including interrupts), preserving a
  pre-existing empty target's mode.
- CLI parser/help/capabilities/JSON/human output and stable error codes
  extended for these commands.

### 2.3 Local packaging and console scripts

- `pyproject.toml`: adds `[build-system]` using dependency-free stdlib backend
  `squirrel_build` from `backend-path=["tools"]`, description, and
  `[project.scripts]` entries `squirrel = memengine.cli:console_main`,
  `squirrel-mcp = memengine.cli:mcp_console_main`; name/version/dependencies
  unchanged (`project-squirel` 0.0.1, no dependencies).
- `tools/squirrel_build.py`: stdlib-only PEP 517 backend implementing metadata,
  wheel and sdist builds; pure-Python wheel with all `memengine/**/*.py` and
  `METADATA`, `WHEEL`, `entry_points.txt`, `top_level.txt`, `RECORD` with
  SHA-256/sizes; sdist includes `pyproject.toml`, `README.md`, backend and all
  package modules, excluding bytecode.
- `memengine/cli.py`: `build_parser(prog=...)`, `main(argv=None, *, prog=...)`,
  `console_main()` (`squirrel`, version prints `squirrel 0.1`), and
  `mcp_console_main()` (`squirrel-mcp`, prepends `mcp-bridge`).
- `.gitignore`: ignores `dist/`, `build/`, `*.whl`, `*.tar.gz`.
- No publication, signing, license change, or version bump.

### 2.4 Tests — 11 new (427 total)

| File | Tests | Coverage highlights |
| --- | --- | --- |
| `tests/test_product_status_api.py` | 3 | Direct `Service.visibility_counts`: invalid/unauthorized tokens raise `PermissionError`, read-only/no audit, exact keys/counts only (no content/name canary), missing tables/schema flag, pending/complete/restricted/failed (`MAX_ATTEMPTS`) counts. |
| `tests/test_product_lifecycle.py` | 6 | Help/capabilities; delete confirmation/permissions/tombstone/name-reuse conflict/human output; `--retain` dependency rows via engine `dependencies`; export/backup alias, manifest/member/check-sum/mode/overwrite/inside-workspace/missing-parent; standalone verify; restore fresh/empty targets/modes/state/new writes, original untouched, non-empty/file/symlink refusal, nested target, Git target cleanup; missing/symlink/dir/garbage and tampered (missing/extra member, bad JSON, unsupported format, checksum, workspace mismatch, corrupt SQLite) bundles rejected with no target side effects. |
| `tests/test_product_packaging.py` | 2 | Offline pip wheel build and metadata/`RECORD` validation; `pip install --target` and real installed `squirrel`/`squirrel-mcp` runs (import origin, `--version`, help, init/remember/status); sdist completeness/no bytecode and offline wheel rebuild from sdist. |

All previous 416 tests (388 pre-existing + 28 Shift 01 product tests) pass
unchanged.

### 2.5 Documentation

- New: `docs/product/LIFECYCLE_AND_BACKUP.md` (delete, bundle format, verify,
  restore, recovery, status counts API, legacy-workspace owner rights) and
  `docs/product/PACKAGING.md` (entry points, backend, offline wheel/sdist
  build, `--target` install, scope).
- Updated: `docs/product/README.md`, `CLI_REFERENCE.md`, `READINESS.md`,
  `ARCHITECTURE_INVENTORY.md`, `TROUBLESHOOTING.md`, `QUICKSTART.md` (fresh
  run including lifecycle/backup/restore), `AGENT_CONNECTIVITY.md` (current
  worktree path, `squirrel-mcp`, owner-only lifecycle tools),
  `HANDOFF_DEMO.md` (refreshed demo run numbers),
  `BASELINE_VERIFICATION.md` (Shift 02 baseline/final/coverage),
  `evidence/README.md` (refreshed evidence note). Demo JSON reports regenerated.
- New shift records: this report, `SHIFT_02_PROGRESS.md`,
  `SHIFT_02_STATE.json`.

---

## 3. Verification evidence (observed facts)

All results below were observed on this machine/worktree with Python 3.12.12.
Timestamps are EST (UTC-5), 2026-12-27.

| When | Command | Result |
| --- | --- | --- |
| before changes | Starting state at `5ae4da9` | 416 tests passed at Shift 01 close; baseline 388 pre-existing tests unchanged |
| 15:35–15:36 | Fresh quickstart workspace (init, doctor, remember, replace, search, show, handoff, resume, grant, restrict, denied paths) | Matched documented outputs; exit 4/5 as documented; workspace removed |
| 15:35–15:36 | Lifecycle continuation on fresh workspace: `export`, `verify`, `delete`, `show` (exit 5), `status`, `restore` into fresh workspace, restored `show`, `restore` into non-empty workspace (exit 3) | All matched documented behavior; restored content/state verified; disposable root removed |
| 15:35:53–15:36:31 | **Final** `python3.12 -m unittest` | **427 tests in 38.378 s, OK** (388 pre-existing + 39 product tests) |
| 15:36:35 | **Final** `python3.12 -m tools.handoff_demo --report docs/product/evidence/handoff-demo-report.json` | `ok: true`, **32/32 checks**, 33 fresh CLI processes, 1.765 s |
| 15:36:37 | **Final** `python3.12 -m tools.project_memory_demo --report docs/product/evidence/project-memory-demo-report.json` | `ok: true`, **22/22 checks**, 22 fresh CLI processes, 1.149 s |
| 15:36:39 | **Final** `python3.12 -m tools.handoff_demo --repeat 2` | `ok: true`, 2/2 runs passed |
| 15:36:50–15:36:51 | Offline packaging smoke: `pip wheel --no-deps --no-build-isolation --no-cache-dir --no-index --wheel-dir <tmp> .`; `pip install --no-deps --no-index --target <tmp>/site <wheel>`; run `squirrel --version`, `squirrel-mcp --help`, packaged init/remember/status | Built `project_squirel-0.0.1-py3-none-any.whl` (122,269 bytes, sha256 `550fbd1a…`), installed; `squirrel 0.1`; bridge help printed; packaged status `sources=1`, `schema_ok=True`; temp dirs removed |
| 15:37 | Git/temp hygiene | Base checkout clean at `acbfcb4`; Shift 01 worktree clean at `5ae4da9`; `Squirrel_Goals_v1/` untouched; no `/private/tmp/sqm-*`, demo, or packaging scratch dirs left; earlier manual pip cache entry under user pip cache from this worktree removed; no build artifacts in repo |
| 15:37 | Markdown relative link check | All `docs/product/*` links resolve after adding Shift 02 records |
| 15:37 | Planning check `python3 Squirrel_Goals_v1/check.py` (read-only from planning root) | Phase 2, Sprint 21l, HOLD promotion; no planning file modified and no phase transition claimed |

**Baseline parity:** all 388 pre-existing tests pass unchanged in every run. No
retrieval/ranking/ingestion/MCP/scope module appears in the diff. Engine change
is limited to additive `STORE_TABLES`/`visibility_counts` in
`memengine/v2/service.py`.

**Reproduction commands (from the worktree root):**

```sh
python3.12 -m unittest
python3.12 -m unittest tests.test_product_status_api tests.test_product_lifecycle tests.test_product_packaging -v
python3.12 -m tools.handoff_demo --repeat 2
python3.12 -m tools.project_memory_demo
python3.12 -m memengine.cli --help
```

---

## 4. Constraints compliance

| Constraint | Observed compliance |
| --- | --- |
| Work only from unified research candidate lineage in isolated Shift 02 worktree/branch | Worktree `SquirrelSprintWork/opencode-product-shift-02`, branch `opencode/product-shift-02`, based on Shift 01 close `5ae4da9` (lineage from `814e55d…`). |
| No push, merge, rebase, force, branch/worktree deletion, remote/global git config changes | Only local `git add`/`git commit` and read-only git inspection run. Commits used per-command `-c user.name=... -c user.email=...`. Nothing pushed or merged. |
| Do not modify owner's `Squirel` checkout / other worktrees / `Squirrel_Goals_v1/` / frozen artifacts / private, holdout, credential paths | Base checkout clean at `acbfcb4`; Shift 01 worktree clean at `5ae4da9`; planning check read-only and unmodified; no private/holdout/credential paths accessed; all data synthetic/disposable. |
| Reuse `memengine/v2`; no second memory implementation; no direct DB substitution for service calls; no retrieval optimization; experimental retrieval opt-in | All memory operations through `Service` (`Service.call` with delegated grants; `set_rights` for owner provisioning). Engine changes additive only (`visibility_counts`, `STORE_TABLES`); no ranking/retrieval/ingestion/MCP changes; hybrid remains opt-in and off. Backup/restore are file/workspace operations using SQLite backup API and read-only integrity/schema checks, opening restored stores via real `Service`. |
| $0 spend, no model downloads, external providers, hosted services, public listeners, package publication, daemons, scheduled tasks, real agent config edits | No hosted calls, model downloads, listeners, daemons/schedulers, package publishing, or agent config edits. Packaging builds/installs run pip offline with `--no-index --no-deps --no-build-isolation --no-cache-dir` in temp dirs. `doctor` only performs existing loopback-only Ollama probe. |
| Synthetic/disposable data only | All workspaces, bundles, tests, quickstart, packaging smoke and refreshed demo reports synthetic/disposable. |
| Python 3.12 reference; stdlib + existing deps; `unittest` | Runs used `/Users/harsha/.local/bin/python3.12` (3.12.12); no new dependencies; stdlib `unittest`; stdlib PEP 517 backend. |
| Only Harsha approves phase transitions, merges, publication, follow-up scope | No phase transition, merge, publication, or new scope beyond the explicitly authorized Shift 02 work; owner decisions requested below. |
| Durable checkpoints with real timestamps; distinguish facts vs recommendations; document limitations | `SHIFT_02_PROGRESS.md`/`SHIFT_02_STATE.json` written with observed results; this report separates verification facts from recommendations; limitations in `READINESS.md` and below. |

---

## 5. Issues found and fixed during the shift

1. **Backup archive error coverage** — expanded `BackupError` handling for
   `EOFError`, `RuntimeError`, `NotImplementedError`, and `zlib.error` so
   corrupt/encrypted/unsupported ZIPs fail cleanly as `invalid_backup` rather
   than escaping as unexpected errors.
2. **Restore cleanup on interrupts** — restore cleanup now runs for
   `BaseException` (including `KeyboardInterrupt`) so partial files/created
   directories are removed and a pre-existing empty target keeps its mode.
3. **Restore precheck/stat error handling** — tightened target stat/read checks
   to report stable workspace errors and never create target paths before
   validation.
4. **Legacy workspace owner `delete` permission** — fresh `init` seeds owner
   rights with `delete`; existing Shift 01 workspaces are not rewritten, so
   docs/troubleshooting now give the explicit owner `grant` remediation.
5. **Lifecycle test expectation correction** — verified against engine
   behavior that a retained dependency row is only reported by `dependencies`
   once stale; tests assert row preservation/removal with `--retain` through
   the engine operation rather than expecting an immediate stale report.
6. **Test import cleanup** — removed unused imports in new test files.
7. **`status` internal coupling removed** — replaced Shift 01's direct
   `_auth`/`_visible`/`sqlite_master` reads with the public
   `Service.visibility_counts` API; updated docs accordingly.

No production engine behavior was weakened to make tests pass.

---

## 6. Known limitations and risks

Detailed in `docs/product/READINESS.md` and `TROUBLESHOOTING.md`; key points:

- **Single process per workspace:** existing engine `flock`; `export`,
  `delete`, `restore` and other CLI commands fail `workspace_busy` while a
  bridge holds the workspace. No concurrency redesign.
- **Filesystem-owner trust model:** application identities + mode `0700`; no
  encryption at rest. Backup bundles are full, unencrypted owner data
  (`0600`) and must be kept outside Git and owner-only.
- **Deletion semantics:** irreversible inside a workspace; tombstone prevents
  name reuse; no `undelete`/`unrestrict`; recovery only via pre-deletion
  backup restored into a fresh/empty workspace.
- **Backup scope:** whole workspace only; no selective/incremental/encrypted/
  remote backup; `restore` never overwrites an existing workspace.
- **Packaging:** local offline build/install verified with `pip --target`
  (reference Python 3.12 lacks setuptools and venv ensurepip fails here); no
  publication/signing/license/version decision; metadata version `0.0.1` vs
  CLI reported `0.1`.
- **MCP host validation:** protocol/child-process level verified only; no real
  third-party host configured; no MCP tools for lifecycle commands.
- **Shared Shift 01 limits:** handoff convention/schema not machine-versioned
  beyond header; retrieval quality not evaluated/tuned; `--source`/`--limit`
  post-processing may return fewer than requested; tiny budgets can warn/exit
  2; hybrid/decomposition/fusion opt-in and off; CLI `remember` supports
  text/document only; no soak/fuzz/fault-injection tests.
- **Readiness verdict is a recommendation, not a phase promotion.**

---

## 7. Recommendations and requested owner decisions

1. **Review and pilot:** run `docs/product/QUICKSTART.md` (includes
   backup/delete/restore), `python3.12 -m unittest`, and both demos; review
   `SHIFT_02_REPORT.md` and `docs/product/READINESS.md`.
2. **Merge decision (owner action, not performed):** decide whether to merge
   `opencode/product-shift-02` (and any prior branch) locally by your normal
   process. Nothing was merged, pushed, published, or rebased.
3. **Follow-up authorization (requires explicit approval):** disposable real
   MCP-host smoke test (needs agent-config access approval); optional
   `undelete`/`unrestrict`; optional selective/encrypted backup design; release
   packaging/license/version decisions.
4. **Before multi-user/hosted/sensitive-data use:** separate security design
   covering OS/transport authentication, encryption at rest/backups, concurrent
   access model, and retention policy.

---

## 8. Artifact index

| Artifact | Path |
| --- | --- |
| CLI (extended) | `memengine/cli.py` |
| Backup bundle module | `memengine/backup.py` |
| Engine additive API | `memengine/v2/service.py` (`STORE_TABLES`, `visibility_counts`) |
| Build backend | `tools/squirrel_build.py`, `pyproject.toml` |
| New tests | `tests/test_product_status_api.py`, `tests/test_product_lifecycle.py`, `tests/test_product_packaging.py` |
| Product docs | `docs/product/README.md`, `QUICKSTART.md`, `CLI_REFERENCE.md`, `LIFECYCLE_AND_BACKUP.md`, `PACKAGING.md`, `HANDOFF_DEMO.md`, `AGENT_CONNECTIVITY.md`, `TROUBLESHOOTING.md`, `ARCHITECTURE_INVENTORY.md`, `BASELINE_VERIFICATION.md`, `READINESS.md` |
| Demo evidence | `docs/product/evidence/handoff-demo-report.json`, `project-memory-demo-report.json`, `README.md` |
| Shift 01 records | `SHIFT_01_REPORT.md`, `SHIFT_01_PROGRESS.md`, `SHIFT_01_STATE.json` (unchanged) |
| Shift 02 checkpoints | `SHIFT_02_PROGRESS.md`, `SHIFT_02_STATE.json` |
| This report | `SHIFT_02_REPORT.md` |

**Shift status at close:** all planned deliverables complete and verified; no
blockers; nothing pushed, merged, or published; owner review and decisions
above pending.
