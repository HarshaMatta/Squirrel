# Architecture Inventory

This document maps the existing Squirrel code that the product layer builds on.
The product layer is an adapter: it adds no second memory store, no second
authorization model, and no retrieval algorithm changes.

## Product-layer additions

### Shift 02 additions

| Path | Purpose |
| --- | --- |
| `memengine/v2/service.py` (`Service.visibility_counts`, `STORE_TABLES`) | Additive, auth-checked, read-only count API used by `status`; shared expected-table list for `status`, `doctor` and backup validation. No retrieval, ranking, permission or schema behavior changed. |
| `memengine/backup.py` | Whole-workspace backup bundle builder/validator/extractor: SQLite backup-API snapshot, manifest with SHA-256/sizes, structure/size/checksum checks, read-only SQLite integrity and schema inspection, safe extraction into a private staging directory. |
| `memengine/cli.py` additions | `delete`, `export`/`backup`, `verify`, `restore` commands; `status` now calls `Service.visibility_counts`; `console_main`/`mcp_console_main` entry points; owner init seeds `delete` on fresh workspaces. |
| `tools/squirrel_build.py` | Dependency-free PEP 517 backend (stdlib only) building pure-Python wheels and sdists locally. |
| `pyproject.toml` | Adds `[build-system]` pointing at `squirrel_build` and `[project.scripts]` for `squirrel` and `squirrel-mcp`; version/name/dependencies unchanged. |
| `tests/test_product_status_api.py` | 3 direct engine tests for `visibility_counts` (auth/read-only/counts only, schema missing tables, pending/complete/restricted/failed counts). |
| `tests/test_product_lifecycle.py` | 6 end-to-end CLI tests for delete/tombstones/`--retain`, backup round trip, restore target safety, Git target refusal, corrupt/tampered bundles. |
| `tests/test_product_packaging.py` | 2 offline packaging tests: wheel build/validation/`RECORD`/`--target` install/real console scripts; sdist completeness and wheel rebuild from sdist. |
| `docs/product/LIFECYCLE_AND_BACKUP.md` | Lifecycle, bundle format, restore rules and status count API documentation. |
| `docs/product/PACKAGING.md` | Console scripts, local build/install instructions and packaging tests. |

### Shift 01 additions (unchanged behavior)

| Path | Purpose |
| --- | --- |
| `memengine/cli.py` | Unified local developer CLI (`python3.12 -m memengine.cli`). Workspace config, owner control commands, scoped runtime commands, and the MCP bridge launcher. |
| `tools/handoff_demo.py` | Synthetic multi-process invoice handoff demonstration. |
| `tools/project_memory_demo.py` | Synthetic miniature-project memory demonstration (buggy starter -> observed failing tests -> fix -> observed passing tests -> handoff -> verification). |
| `tests/product_helpers.py` | Subprocess CLI helpers for product tests. |
| `tests/test_product_cli.py` | 22 product tests covering init, remember, search, boundaries, handoff/resume, doctor, CLI behavior, cross-process persistence. |
| `tests/test_product_mcp.py` | 3 end-to-end tests with real `server.py`, Unix socket and `mcp.py` child processes. |
| `tests/test_product_demos.py` | Runs both demonstration scripts as subprocesses and checks cleanup/retention. |
| `docs/product/*` | Product documentation and readiness assessment. |

Nothing in `Squirrel_Goals_v1/` was modified. The pre-existing V1 vault CLI
(`memengine/__main__.py`) is untouched; the new entry point is
`memengine.cli` (plus installed console scripts through packaging).

## Existing engine components reused

| Component | Role in the product layer |
| --- | --- |
| `memengine/v2/service.py` (`Service`) | SQLite-backed memory service. Owns schema, scope, rights/grants, source revisions, jobs, claims, audit, retrieval dispatch and worker. The CLI opens one `Service` per invocation, uses owner methods (`set_rights`) only for provisioning, and calls every memory operation through `Service.call(token, operation, ...)`. |
| `memengine/v2/service.py` authorization | `set_rights` stores an identity's permission set per `(space, task, policy)`. `delegate` mints a short-lived bearer token whose permissions must be a subset of current rights. `Service.call` checks both the grant actions and the current rights for the action (`read`, `submit`, `contribute`, `restrict`, `delete`). `revoke` marks the grant inactive. The CLI creates one in-memory grant per operation and revokes it in a `finally` block; tokens are never written to disk, argv, or output. `Service.visibility_counts` uses the same authorization/visibility rules for counts only. |
| `memengine/v2/service.py` workspace safety | The storage root must be a real directory owned by the current uid with mode `0700`, must not be a symlink or inside a checked-out Git working tree, and is protected by a non-blocking `flock`. A workspace is single-process at a time. |
| `memengine/v2/service.py` `_submit` / `_contribute` | Ingestion submissions and attributed claims. Duplicate create conflicts; update requires the exact current head revision; identical content on the same parent is deduplicated by the engine; claims are inserted at an exact head revision and attributed to the submitting grant's `user` and `agent`. |
| `memengine/v2/service.py` `_change` (`restrict`, `delete`) | Existing hard-delete/retain and restrict semantics. `delete` removes revisions, chunks, claims, catalog/approval/capture/scope rows and dependency rows, keeps a deleted source tombstone (`deleted=1`, version+1), and optionally preserves retained dependency exception rows with `retain=True`. The CLI `delete` command invokes this operation unchanged. |
| `memengine/v2/ingestion.py` | Existing ingestion strategies. CLI `remember` exposes only `text` (`whole`) and `document` (`headings` default, `fixed`, `overlap`). `conversation`, `activity`, `repository`, and `ranges` remain available through the MCP bridge / service API, not the CLI. |
| `memengine/notes.py` | Existing `safe_key`, `text` (rejects empty, NUL, or credential-like content), and `encode`. CLI validation uses these guards rather than reimplementing them. |
| `memengine/v2/context.py` | Existing `search`, `retrieve`, `expand`, sessions, progressive vs strong consistency, condition clarification, freshness, and attribution. CLI passes arguments through and formats results; it does not re-rank or alter items. `visibility_counts` reuses `_visible` through the new public method. |
| `memengine/v2/ranking.py` | Existing strategy names exposed as CLI choices (`lexical`, `bm25`, `graph`, `distributional`, `fusion`, `rerank`, `union`). Default is `lexical`. |
| `memengine/v2/scope.py`, `sources.py`, `capture.py`, `catalog.py` | Existing visibility, source, capture and catalog rules. Restricted sources are visible only to the source's original owner identity; hidden and missing sources are indistinguishable to other identities. |
| `memengine/v2/approvals.py`, `readiness.py` | Existing approval and readiness rules. The CLI reads readiness results; MCP exposes the existing readiness and approval-action arguments. |
| `memengine/v2/hybrid.py`, `decompose.py` | Existing opt-in experimental hybrid retrieval (`SQUIRREL_HYBRID=1`, local Ollama with pinned digest). Left disabled by default; not required by the CLI or MCP. |
| `memengine/v2/server.py` | Existing Unix-socket JSON-lines transport. The owner pipe accepts `rights`, `delegate`, `revoke`, `disclosure_rule`, `retain_for`. CLI `mcp-bridge` starts it as a child and sends one `delegate`. |
| `memengine/v2/mcp.py` | Existing stdio MCP bridge with 11 `squirrel_*` tools, protocol versions `2025-11-25`, `2025-06-18`, `2025-03-26`, `2024-11-05`, and `--grant-fd` (>= 3). Reused unchanged. |

## Workspace layout created by the CLI

```text
<workspace>/
  workspace.json          mode 0600, schema 1
  private/                mode 0700 (passed to Service as its storage root)
    service.sqlite        engine store
    ...                   engine-managed files
```

`workspace.json` contains only `schema`, `workspace_id`, `project`, `space`,
`task`, `policy`, and `created_at`. It contains no tokens, credentials, or
memory content. `space` is always equal to `project`. `workspace_id` is the
first 16 hex characters of the engine digest over `space \0 task \0 policy`.

The default location for `init` (when no `--workspace` and no
`SQUIRREL_WORKSPACE` is given) is `~/.squirrel/workspaces/<project>`.
Every other command requires `--workspace DIR` or `SQUIRREL_WORKSPACE`
(except read-only `verify` and workspace-optional `doctor`).

Because `Service` refuses storage inside a Git working tree, initialize
workspaces outside the Squirrel checkout (for example under
`~/.squirrel/workspaces/` or `/private/tmp/...`). Restore targets obey the
same rule.

## Backup bundle layout (`squirrel.backup.v1`)

```text
<backup>.sqbackup (ZIP, mode 0600)
  manifest.json     format, created_at, workspace identity, per-file sha256/size, sqlite check summary
  workspace.json    exact workspace configuration bytes
  service.sqlite    consistent SQLite backup-API snapshot of private/service.sqlite
```

`memengine/backup.py` uses the live `Service` connection's SQLite backup API to
take the snapshot while the workspace lock is held, validates the snapshot
read-only (`PRAGMA integrity_check` and `STORE_TABLES`), writes a private temp
file in the destination directory and links it into place without overwriting.
`verify` stages and validates into a private temporary directory. `restore`
writes into a fresh/empty target only, then opens the real `Service` to enforce
storage/schema rules. See `LIFECYCLE_AND_BACKUP.md`.

## CLI process model

```text
python3.12 -m memengine.cli [--workspace DIR] [--json] COMMAND ...
  (or installed console scripts: squirrel / squirrel-mcp -> mcp-bridge)
        |
        | open Service(workspace/private)          [flock held for this invocation]
        | owner provisioning: init seeds rights / grant sets rights
        | delegate short-lived in-memory token for --as identity (default owner)
        | Service.call(token, operation, ...)      [real rights + grant checks]
        | engine worker Service.run_one()          [remember/handoff wait for terminal job]
        | revoke(token)
        v
one JSON object (--json) or human text; stable exit code
```

Owner provisioning commands (`init`, `grant`) use owner-only `Service` methods
because the CLI is a local owner tool protected by filesystem access to the
workspace. Runtime memory operations always go through `Service.call` with a
delegated grant. `status` is read-only and obtains visible source/job counts
and schema state through the public `Service.visibility_counts(token)` method;
it does not expose content or bypass the authorization check. `delete`
delegates `read` + `delete` and calls `Service.call("delete", ...)`. `export`,
`verify` and `restore` are owner-level workspace file operations in
`memengine/backup.py`; they do not modify memory through the service API
(restore opens the new store through `Service` for validation/normalization).

## Local packaging

`tools/squirrel_build.py` is a standard-library PEP 517 backend referenced by
`pyproject.toml` (`build-backend = "squirrel_build"`, `backend-path =
["tools"]`). It packages `memengine/**/*.py` into a pure-Python wheel with
`METADATA`, `WHEEL`, `entry_points.txt`, `top_level.txt` and `RECORD`, plus an
sdist containing `pyproject.toml`, `README.md`, the backend and the package.
No runtime dependencies or third-party build tools are required. See
`PACKAGING.md`.

## Handoff representation

A handoff is an ordinary `document` source (default name `handoff`, override
with `--handoff-source`). The CLI writes a canonical Markdown document and
records each structured field as an attributed claim with a label prefix
(`Decision: `, `Completed: `, `Next action: `, ...). Claims have no extra
applicability conditions. The engine marks claims from older revisions as
stale when a new revision is created. `resume` reconstructs sections from
current claims, reports fields with no current claim as unavailable, and lists
superseded stale claims whose assertion text is not restated at the head.
Nothing is auto-executed and every claim is labelled `attributed` (agent
reported, not independently verified).

## Deliberate non-changes

- No new memory store, retrieval algorithm, ranking formula, or embedding
  provider; no retrieval-quality tuning.
- No modification to `context`, `mcp`, `server`, ingestion, scope, catalog,
  capture, approvals or ranking modules. The only engine file changed in Shift
  02 is `memengine/v2/service.py`, with the additive `visibility_counts` method
  and shared `STORE_TABLES` constant.
- No direct database writes from the CLI for memory operations: all memory
  writes go through `Service`. Backup uses the SQLite backup API to read a
  consistent snapshot while holding the workspace lock; restore copies a
  verified snapshot into a fresh target and opens it through `Service`.
  `verify` and read-only diagnostics (`doctor`, backup SQLite inspection) use
  `mode=ro` SQLite connections.
- No package publication, daemon, scheduled task, public listener, network
  fetch, or external inference provider.
