# Project Squirrel — Autonomous Engineering Shift 01 Report

**Shift:** Autonomous Engineering Shift 01 — Productization of the V2 memory
engine into a developer CLI, cross-process handoff workflow, project-memory
demo, and scoped MCP connection path.

**Window:** start 2026-12-27 12:05:18 EST; target end 2026-12-27 15:05:18 EST.
All deliverables below were completed and verified by **2026-12-27 12:33 EST**
(shift closed early, within the allotted window).

**Workspace:** `/Users/harsha/Harsha/Code/squirrel/SquirrelSprintWork/opencode-product-shift-01`
(worktree), branch `opencode/product-shift-01`, starting commit
`814e55d6fd506b6f36779b9febd0fe68856eafc2` ("S21c: integrate opt-in bounded
query decomposition and A-D Index configs").

**Local commits (nothing pushed, merged, rebased, or forced):**

| Commit | Summary |
| --- | --- |
| `1331906` | Add developer CLI, cross-process handoff demo, and product tests (CLI, handoff demo, 21 CLI + 3 MCP tests, initial checkpoints) |
| `ce8bc3a` | Add project-memory demo, product docs, and broader verification (project demo, demo tests, CLI/MCP test expansions to 22/3, 9 docs, checkpoints) |
| closing commit | Adds this report, sanitized demo report evidence, and final checkpoints (HEAD; see `git log -1`) |

**Base checkout:** `/Users/harsha/Harsha/Code/squirrel/Squirel` remains clean at
`acbfcb4` (read-only status check, no changes). `Squirrel_Goals_v1/` was not
modified. No other worktree was modified.

---

## 1. Outcome (user impact)

A developer can now use Squirrel from one local command without writing Python
against the research service:

- Initialize an isolated, owner-only workspace.
- Record text or local files; update versions with `--replace`.
- Search current memory with the engine's existing retrieval strategies and
  explicit identity permissions.
- Write structured engineering handoffs and resume them in a different process
  with current vs stale state clearly separated, missing fields marked
  unavailable, and attribution labelled as agent-reported.
- Grant per-identity permissions, restrict a source to its original owner, and
  verify hidden data stays hidden.
- Run read-only diagnostics before and after initialization.
- Launch the existing 11-tool MCP stdio bridge for an agent identity with a
  short-lived delegated grant, with clean protocol behavior and shutdown.

The product is a **thin adapter**: `memengine/cli.py` (1,944 lines) calls the
existing `Service`, ingestion, retrieval, server and MCP modules. No engine
file was modified; no second memory implementation, database, ranking
algorithm, daemon, listener, or external provider was added.

**Readiness judgment:** ready for a local, single-OS-user developer pilot on
synthetic or non-sensitive data, subject to owner approval. Not ready for
multi-user/hosted/sensitive-data use; see `docs/product/READINESS.md` for the
full assessment and blockers.

---

## 2. What was delivered

### 2.1 CLI — `memengine/cli.py`

Entry point: `python3.12 -m memengine.cli [--workspace DIR] [--json] COMMAND`.
The pre-existing V1 entry (`python3 -m memengine`) is untouched.

Commands: `init`, `status`, `grant`, `restrict`, `remember`, `search`, `show`,
`handoff`, `resume`, `doctor`, `mcp-bridge`.

Key properties (all verified by tests, details in
`docs/product/CLI_REFERENCE.md`):

- **Authorization:** owner provisioning (`init`, `grant`) uses the local
  filesystem owner identity and the existing owner-only `Service.set_rights`.
  Every runtime command delegates a **short-lived, least-privilege grant** for
  `--as USER` (default `owner`), calls `Service.call(token, operation, ...)`,
  and revokes the token in `finally`. Tokens are memory-only: never written to
  disk, argv, environment, or output.
- **Workspace safety:** `workspace.json` (0600, schema 1, no secrets) +
  `private/` (0700) opened through the real `Service`, which enforces private
  storage and rejects Git working trees. `init` refuses symlinks, non-empty
  non-Squirrel directories, and scope mismatches; cleans up created directories
  on failure; re-seeds `owner` rights only when no owner row exists (never
  overrides an existing or revoked row).
- **Stable exit codes:** `0` ok, `1` unexpected error/doctor FAIL, `2`
  usage/invalid input, `3` workspace/config, `4` denied, `5` unavailable
  (missing or hidden), `6` conflict, `7` processing/freshness, `130` interrupt.
- **Machine-readable output:** `--json` prints exactly one JSON object on
  stdout (errors included, with `{"ok": false, "command": ..., "error":
  {"code": ..., "message": ...}}`). Human mode prints concise text and errors
  on stderr. Expected errors do not print tracebacks.
- **Remember:** text or `--file` (regular non-symlink UTF-8 ≤65,536 bytes);
  kind `text` (`whole`) or `document` (`headings` default, `fixed`, `overlap`);
  default source `note-<sha256[:16]>`; `--parent` / `--replace` (exclusive);
  duplicate create conflicts (exit 6); missing `--replace` source exits 5;
  synchronous settlement via the existing engine worker (`Service.run_one()`).
- **Search:** engine strategies (`lexical` default, `bm25`, `graph`,
  `distributional`, `fusion`, `rerank`, `union`), mode `strong` (default) or
  `progressive`, budget 1–999,999, timeout 0–5,000 ms, limit 1–50, source
  filter (post-retrieval), repeatable `--condition`; expands reference cards
  once via the engine `expand` operation; no re-ranking. All seven strategy
  names verified working with default configuration; experimental hybrid
  retrieval remains opt-in and off.
- **Handoff/resume:** canonical Markdown document (schema marker
  `squirrel.handoff.v1`) + attributed claims for 17 fields; idempotent on
  identical repeat; removes restated fields from stale reports; reconstructs
  fields in sender order; lists missing fields; marks stale claims from older
  revisions; attribution always `attributed` ("not independently verified");
  optional related task-wide search.
- **Restrict:** requires `read` + `restrict`; uses current head; visibility is
  limited to the source's **original owner identity** (engine creator), not
  the acting identity; output says so explicitly.
- **Doctor:** read-only, never creates files, safe before `init`; checks
  Python, core modules, workspace config, storage privacy, writability, schema
  (read-only SQLite), background jobs, hybrid opt-in/local Ollama, CLI entry,
  MCP adapter. Exits `1` only on `FAIL`; each failure carries remediation.
- **MCP bridge:** launches existing `memengine.v2.server` on a short
  `/private/tmp/sqm-*/a.sock` (0700 dir) and existing `memengine.v2.mcp` as
  children; passes the delegated grant to `mcp.py` on pipe FD 3; inherits
  stdio for pure JSON-RPC; captures child-server stderr so diagnostics cannot
  corrupt protocol output; cleans up children/lock/socket directory on clean
  exit; pre-granted permissions enforced (exit 4 on escalation, exit 2 if
  `read` missing).

### 2.2 Demonstrations

- **`tools/handoff_demo.py`** — synthetic cross-process invoice handoff.
  6 stages (`init`, `sender`, `receiver`, `verifier`, `restricted_receiver`,
  `revision`), **33 fresh CLI subprocesses**, **32/32 checks**. Covers
  persistent memory across processes, decision revision and stale/current
  distinction, evidence attribution, required approvals, restricted-source
  non-leakage across search/show/resume/status, read-only verifier denial, and
  historical revision access.
- **`tools/project_memory_demo.py`** — synthetic miniature invoice-ledger
  repository. Runs the project's real `unittest` suite before a fix
  (`4 tests`, `FAILED (failures=3)`, exit 1) and after a prepared fix (`4
  tests`, `OK`, exit 0); records requirements, revised decision, observed test
  output, progress, handoff v1/v2; verifies evidence equality, stale
  decisions/next actions, current evidence, searches, denied write and final
  counts. **22 fresh CLI subprocesses**, **22/22 checks**. Explicitly labelled
  a scripted deterministic product demonstration, **not an LLM reasoning
  result** (the fix is a prepared string; only the test execution and Squirrel
  operations are real runs).

Both demos accept `--report PATH`, `--repeat N`, `--keep`; clean up their
disposable directories by default; run with a scrubbed `SQUIRREL_*`
environment.

### 2.3 Tests (28 new, 416 total)

| File | Tests | Coverage highlights |
| --- | --- | --- |
| `tests/product_helpers.py` | — | Disposable workspace helpers, subprocess `--json` runner, scrubbed environment. |
| `tests/test_product_cli.py` | 22 | Init/permissions/idempotency/Git-worktree rejection/unwritable parent; remember/search/show kinds, strategies (all 7), limits, budgets, conditions, chunking, validation, no data left on rejected input; restrictions and hidden/missing indistinguishability; creator-vs-actor restrict; revoked identity; grant parsing; handoff/resume full fields, spec+flags, idempotency, stale/restated claims, historical attribution, restricted handoff; doctor pre-init/healthy/failure remediation (including hybrid unavailable and remote Ollama refusal, loopback refused port); CLI error/JSON parity; cross-process persistence. |
| `tests/test_product_mcp.py` | 3 | Real `mcp-bridge` → real `server.py` + Unix socket + `mcp.py`; protocol gating, errors, 11-tool catalog/schemas; submit/job/update/stale conflict/contribute/retrieve/search clarify→context/expand single-use/parts/inspect/shared/dependencies/readiness; read-only restricted hiding with canary; denied writes leave no data; workspace busy for CLI and second bridge; clean shutdown removes temp socket dirs; restart persistence; launch failures. |
| `tests/test_product_demos.py` | 3 | Both demos as subprocesses: report contents, stage sets, counts, artifacts, cleanup, `--repeat 2`, `--keep` retention and removal. |

### 2.4 Documentation

`docs/product/`:

- `README.md` — index and scope statement.
- `QUICKSTART.md` — executed walkthrough with captured real output (init,
  status, remember, replace, search, show, handoff, resume, grant, restrict,
  denied show/write, status, doctor, cleanup, `--json` error, MCP pointer).
- `CLI_REFERENCE.md` — every command, option, permission requirement, exit
  code, JSON field, limits, environment variables, handoff field table.
- `HANDOFF_DEMO.md` — both demos, stages, process counts, observed results,
  options, what they do and do not demonstrate, retained-run inspection.
- `AGENT_CONNECTIVITY.md` — MCP stdio architecture, preparation, generic host
  entry (validated from an unrelated cwd), protocol behavior, exact 11-tool
  table (required/optional args, permissions), example flow, visibility and
  permission boundaries, lifecycle/lock/restart, verification summary.
- `TROUBLESHOOTING.md` — error code → exit → cause → fix, doctor remediations,
  MCP bridge issues, handoff/resume questions, permission recovery, cleanup.
- `ARCHITECTURE_INVENTORY.md` — new files vs reused engine modules, workspace
  layout, process model, handoff representation, deliberate non-changes.
- `BASELINE_VERIFICATION.md` — baseline/final counts, coverage, manual checks.
- `READINESS.md` — verdict, requirement checklist, known limitations/risks,
  blockers for broader use, prioritized next steps.
- `evidence/` — sanitized final demo JSON reports + note.

---

## 3. Verification evidence (observed facts)

All results below were observed on this machine/worktree with Python 3.12.12.
Timestamps are EST (UTC-5), 2026-12-27.

| When | Command | Result |
| --- | --- | --- |
| start 12:05–12:08 | `python3.12 -m unittest` (before changes) | **388 tests passed**, 0 failed, 0 skipped, ~11.4 s |
| 12:20:31 | `python3.12 -m unittest` (after CLI/handoff demo/MCP tests) | 412 tests passed, 27.360 s |
| 12:23:08 | `python3.12 -m unittest` (after demo tests) | 415 tests passed, 31.442 s |
| 12:25:06 | `python3.12 -m unittest` (after new CLI/doctor test and MCP cleanup assertions) | 416 tests passed, 31.609 s |
| 12:26 | Fresh quickstart sequence on disposable workspace | All commands matched outputs embedded in `QUICKSTART.md`; exit codes 0/4/5 as documented; workspace removed |
| 12:26 | `--strategy` probe for all 7 strategy names | All returned `status: context` with default configuration |
| 12:29 | Docs check + MCP launch from `/private/tmp` using documented absolute `PYTHONPATH` config | initialize/list/submit succeeded; 11 tools; exit 0 on stdin close; persisted source readable via CLI; no `sqm-*` leftovers |
| 12:30:27 | **Final** `python3.12 -m unittest` | **416 tests in 31.495 s, OK** (388 baseline + 28 product tests) |
| 12:30:59 | **Final** `python3.12 -m tools.handoff_demo --report ...` | `ok: true`, **32/32 checks**, 33 processes, 1.405 s; saved `docs/product/evidence/handoff-demo-report.json` |
| 12:31:00 | **Final** `python3.12 -m tools.project_memory_demo --report ...` | `ok: true`, **22/22 checks**, 22 processes, 0.983 s; saved `docs/product/evidence/project-memory-demo-report.json` |
| 12:31 | **Final** `python3.12 -m tools.handoff_demo --repeat 2` | `ok: true`, 2/2 runs, each 32/32 checks |
| 12:31 | `python3.12 -m memengine.cli --version` | `python -m memengine.cli 0.1` |
| 12:31 | Git/temp hygiene | Worktree changes limited to 18 new/added files + docs/evidence; no `sqm-*`, `squirrel-handoff-*`, `squirrel-project-demo-*` or scratch dirs left in `/private/tmp`; base checkout clean at `acbfcb4` |
| 12:32 | Markdown relative link check | All `docs/product/*` links resolve (including `SHIFT_01_REPORT.md`) |

**Baseline parity:** all 388 pre-existing tests pass unchanged in every run.
No engine file appears in the diff against `814e55d`. Added files only:
`memengine/cli.py`, `tools/handoff_demo.py`, `tools/project_memory_demo.py`,
`tests/product_helpers.py`, `tests/test_product_cli.py`,
`tests/test_product_mcp.py`, `tests/test_product_demos.py`, docs, and the
shift checkpoint/report files.

**Reproduction commands (from the worktree root):**

```sh
python3.12 -m unittest
python3.12 -m unittest tests.test_product_cli tests.test_product_mcp tests.test_product_demos -v
python3.12 -m tools.handoff_demo --repeat 2
python3.12 -m tools.project_memory_demo
python3.12 -m memengine.cli --help
```

**Note on evidence files:** `docs/product/evidence/*.json` are sanitized
synthetic reports with no private paths. The quickstart and probe workspaces
were disposable and deleted. The pre-existing planning check
(`Squirrel_Goals_v1/check.py`, run read-only at shift start) reported Phase 2,
Sprint 21l, HOLD promotion; no planning file was modified and no phase
transition is claimed.

---

## 4. Constraints compliance

| Constraint | Observed compliance |
| --- | --- |
| Work only in isolated worktree/branch from `814e55d...` | Worktree `SquirrelSprintWork/opencode-product-shift-01`, branch `opencode/product-shift-01`, starting at `814e55d`. |
| No push, merge, rebase, force, branch/worktree deletion | Only local `git add`/`git commit` and read-only git inspection were run. Nothing pushed. Branch/worktrees untouched otherwise. |
| Do not modify owner's `Squirel` checkout / other worktrees / `Squirrel_Goals_v1` / frozen artifacts | Verified clean base checkout at `acbfcb4`; diff contains only new product files; `Squirrel_Goals_v1` unchanged. Frozen artifacts and prior worktrees not written. |
| No global git config or remote changes | Commits used per-command `-c user.name=... -c user.email=...`; no config or remote commands run. |
| No private/sealed/holdout/credentials paths | No access to or copying from `SquirrelSprintWork/phase1-private` or similar paths; all demo/test data is synthetic. |
| Reuse `memengine/v2`; no second memory implementation; no DB-direct substitution for service calls | All memory operations go through `Service` (`Service.call` with a delegated grant, except owner-only `set_rights` provisioning). Read-only diagnostics use `doctor`'s `mode=ro` SQLite inspection and `status`'s read-only counts through `Service._auth`/`_visible` plus `sqlite_master` (documented). No engine file modified. |
| Preserve provenance, permissions, defaults; no retrieval optimization; experimental retrieval opt-in | Authorship recorded per operation; permissions enforced per process; default strategy/mode/allocation unchanged; hybrid/decompose/fusion remain opt-in and off; no ranking/retrieval code touched. |
| No spending, downloads, hosted inference, external providers, public listeners, package publishing, daemons/scheduled tasks, real agent config edits | No package installs/downloads, no hosted calls, no listeners (Unix socket in 0700 temp dir only), no packaging, no daemons/schedulers, no real agent config modified. `doctor` only performs the existing local loopback Ollama check via engine config; no external URL is contacted (remote URLs are rejected by the engine guard in tests). |
| Python stdlib + existing deps; `unittest`; Python 3.12.12 | No new dependencies; tests use `unittest`; runs used `/Users/harsha/.local/bin/python3.12` (3.12.12). |
| Synthetic/disposable data only | All workspaces, files, test data, project demo, and reports are synthetic/disposable. |
| Durable checkpoints with real timestamps; distinguish facts vs recommendations; document limitations | `SHIFT_01_PROGRESS.md` and `SHIFT_01_STATE.json` updated during the shift (12:08, 12:20, 12:30, closure); this report separates observed results from readiness recommendations. |

One nuance for transparency: a read-only `git worktree list` shows the names
and commits of other existing worktrees (metadata only); no other worktree's
files were read or modified. Base-checkout cleanliness was inspected
read-only. Two scratch directories under `/private/tmp/sqm-*` left by earlier
manual probes and test runs were removed during development; the final test
suite and demos leave none behind.

---

## 5. Issues found and fixed during the shift

Observed failures were fixed in the product layer only (no engine changes):

1. **`--json` argument errors** did not emit JSON for malformed flags →
   `_Parser`/`_UsageError` converts them to exit `2` with a JSON error object
   containing `"code": "invalid_arguments"` when `--json` is present.
2. **`init` cleanup on engine rejection** → created directories are removed if
   initialization fails.
3. **Re-`init` after store loss** could leave `owner` without rights → seeds
   owner rights only when no `owner` rights row exists for the scope; never
   overwrites an existing row (including revoked owner), preserving revocation
   semantics.
4. **`restrict` output wording** implied visibility to the acting identity →
   `visibility` now states the source's original owner identity; tests cover a
   different actor restricting a source it does not own.
5. **`resume` claim ordering** was reversed relative to sender order (engine
   returns newest-first) → restored sender list order.
6. **Unchanged handoff fields reported as stale** on new revisions →
   restated assertions are filtered from `stale_claims`; distinct superseded
   statements remain listed with their revision.
7. **Budget validation**: CLI now validates `1–999999`; tiny engine budgets
   surface honestly as warnings/status or exit 2 (documented).
8. **Busy-workspace MCP launch leaked a child traceback** onto launcher stderr →
   server child stderr is captured to a temp log; the launcher prints a short
   stable message and exits `3` with empty stdout.
9. **MCP tests left `/private/tmp/sqm-*` directories** when cleanup force-killed
   the launcher before graceful close → teardown closes stdin and waits,
   removal is asserted, and leftovers were cleaned.
10. **Project-memory demo accuracy**: attribution/missing-field expectations,
    current-requirements search query, and an overly broad "obsolete decision
    absent" assertion were corrected to match real engine behavior; the demo
    now asserts that the obsolete decision source does not surface in strong
    search while the current handoff may legitimately mention the failed
    approach. (Demo passes 22/22.)
11. **Test expectations corrected where engine behavior is intentional**
    (e.g., missing source `retrieve` returns `unavailable` error; second
    `initialize` returns `-32601`; read-only status counts reflect visible
    sources only). No production behavior was weakened to make tests pass.

---

## 6. Known limitations and risks (unchanged or accepted)

These are documented in `docs/product/READINESS.md` and
`TROUBLESHOOTING.md`; repeated here so the shift record is self-contained:

- **Single process per workspace:** existing engine `flock`. While
  `mcp-bridge` runs (e.g., an active agent session), other CLI commands on the
  same workspace exit `3` (`workspace_busy`); a second bridge also fails.
  Fixing requires engine-level change; not attempted in this shift.
- **Security boundary is the OS user:** workspace mode `0700` and
  application-level identities; anyone running as the workspace owner can read
  or administer it. No encryption at rest, no OS-user isolation, no multi-user
  authentication, no remote transport.
- **`status` internal coupling:** visible counts use existing `Service`
  internals (`_auth`/`_visible`) plus read-only `sqlite_master` under a
  short-lived grant; content and writes all go through public service calls.
  A future engine counts API would remove this coupling.
- **No lifecycle commands:** no delete/retract/unrestrict/export/backup/
  migration. Cleanup of a disposable workspace is `rm -rf`.
- **No packaging:** module invocation only; no console script/wheel/publication.
- **MCP host validation:** protocol verified with a raw JSON-RPC client and
  real child processes; no commercial agent host was configured (forbidden by
  shift constraints) and the fixed catalog still lists write tools for
  read-only bridges (service denies them). Per-grant tool filtering would
  require changing the existing engine MCP module.
- **Handoff format is a convention:** `resume` parses labeled claims and a
  `- schema: squirrel.handoff.v1` document header; stale detection is
  text-restatement based. Prefix changes would need migration.
- **Retrieval quality not evaluated/optimized:** defaults are the engine's;
  `--source` filtering is post-retrieval; `--limit` slices results; tiny
  budgets can return insufficient-budget signals.
- **CLI ingestion scope:** `remember` supports `text`/`document`; other kinds
  are accessible through MCP tools, not the CLI.
- **Files/text limits:** 65,536 bytes; handoff ≤64 items/field, ≤128 claims;
  no streaming of larger documents.
- **No soak/fuzz/crash-recovery testing:** abort/SIGKILL may leave a `/private/
  tmp/sqm-*` directory (OS releases the lock). Normal shutdown removes it.
- **Readiness verdict is a recommendation, not a phase promotion.** Only
  Harsha approves phase transitions.

---

## 7. Recommendations and requested owner decisions

1. **Review and pilot:** run `docs/product/QUICKSTART.md` and both demos; review
   this report and `docs/product/READINESS.md`. Decide whether to accept the
   product layer for a local developer pilot.
2. **Merge decision (owner action, not performed):** if accepted, merge
   `opencode/product-shift-01` locally by your normal process. No merge, push,
   or publication was done here.
3. **Next engineering slice (requires explicit authorization):** lifecycle
   commands (delete/export/backup) using existing service operations; public
   visibility-count API to remove `status` internal coupling; console entry
   point/packaging; disposable smoke tests with a real MCP host; optional
   handoff schema contract; optional unrestrict.
4. **Before any multi-user/hosted/sensitive-data use:** separate security
   design covering OS/transport authentication, encryption at rest, concurrent
   access model, and data-retention policy. Do not treat this pilot as meeting
   that gate.

---

## 8. Artifact index

| Artifact | Path |
| --- | --- |
| CLI | `memengine/cli.py` |
| Handoff demo | `tools/handoff_demo.py` |
| Project-memory demo | `tools/project_memory_demo.py` |
| Product tests | `tests/product_helpers.py`, `tests/test_product_cli.py`, `tests/test_product_mcp.py`, `tests/test_product_demos.py` |
| Product docs | `docs/product/README.md`, `QUICKSTART.md`, `CLI_REFERENCE.md`, `HANDOFF_DEMO.md`, `AGENT_CONNECTIVITY.md`, `TROUBLESHOOTING.md`, `ARCHITECTURE_INVENTORY.md`, `BASELINE_VERIFICATION.md`, `READINESS.md` |
| Demo evidence | `docs/product/evidence/handoff-demo-report.json`, `project-memory-demo-report.json`, `README.md` |
| Checkpoints | `SHIFT_01_PROGRESS.md`, `SHIFT_01_STATE.json` |
| This report | `SHIFT_01_REPORT.md` |

**Shift status at close:** all planned deliverables complete and verified;
no blockers; no work pending except owner review and decisions above.
