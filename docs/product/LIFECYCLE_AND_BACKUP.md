# Lifecycle, Backup and Status Counts

Shift 02 adds source deletion, whole-workspace backup/verify/restore and a
public engine count API. Everything still runs through the existing
`memengine.v2` service and SQLite store; no second memory implementation,
retrieval change, cloud upload, or encryption product was added.

## Delete a source

```text
delete --source NAME --yes [--retain] [--as USER]
```

`delete` is a hard, irreversible source deletion that goes through the existing
engine operation `Service.call(token, "delete", source=..., version=...,
retain=...)`:

- Requires `read` and `delete` for `--as` (default `owner`). `--yes` is
  mandatory; without it the CLI exits `2` (`invalid_input`) and changes
  nothing.
- The CLI resolves the current head revision/version and asks the engine to
  delete it. The engine removes revisions, chunks, claims, citations,
  approvals, catalog rows, scopes/capture rows and dependency rows as defined by
  its existing `_change` implementation.
- The source row is kept as a tombstone (`deleted = 1`, `version + 1`). The name
  cannot be reused: `remember --source <same>` exits `6` (`conflict`), repeat
  `delete` and `show` exit `5` (`unavailable`). Restoring a backup from before
  the deletion is the recovery path.
- `--retain` passes `retain=True` to the engine. The engine still removes
  dependency rows where the deleted source was the target, but keeps explicit
  retained dependency exception rows where the deleted source was the origin
  (`dependencies` then reports the stale/unverified row for the downstream
  work source). Without `--retain`, those origin rows are removed too.
- There is no `undelete`/`unrestrict` command. Only the engine `delete`
  permission is required; the source's original owner identity is not the
  authorization gate for delete (unlike `restrict`).

JSON fields:

| Field | Meaning |
| --- | --- |
| `ok`, `command` | `true`, `"delete"` |
| `source` | Deleted source name |
| `previous_revision`, `previous_version` | Head before deletion |
| `version` | New tombstone version |
| `deleted` | `true` |
| `retained_dependencies` | Whether `--retain` was passed |
| `note` | Tombstone/restore explanation |

Errors: `invalid_input` (exit `2`, missing `--yes` or bad identifier),
`denied` (exit `4`, missing `read`/`delete`), `unavailable` (exit `5`, missing,
hidden, or already deleted source).

### Existing workspaces initialized before Shift 02

`init` now seeds `owner` with `read, submit, contribute, restrict, delete`.
A workspace created by Shift 01 has an existing owner rights row without
`delete`; `init` never rewrites an existing rights row. Enable deletion on such
a workspace explicitly:

```sh
python3.12 -m memengine.cli --workspace DIR grant owner \
  --permissions read,submit,contribute,restrict,delete
```

`grant` writes all permissions listed, so include every permission the owner
should keep.

## Export and backup

```text
export PATH [--json]
backup PATH [--json]          # alias for export
```

`export`/`backup` is an owner-level whole-workspace backup. It does not take
`--as`, does not require `--yes`, and holds the workspace lock while taking a
consistent snapshot. Preconditions:

- `PATH` is expanded and made absolute. It must not exist and must not be a
  symlink (existing path exits `6`, `conflict`); its parent directory must
  exist (otherwise exit `2`, `invalid_input`); it must resolve outside the
  workspace directory (exit `2`, `invalid_input`).
- The workspace must be initialized and its store openable.

### Bundle format (`squirrel.backup.v1`)

The output is one standard ZIP archive written with mode `0600` (via a private
temporary file in the destination directory and a no-overwrite link into
place). It contains exactly three members:

| Member | Contents |
| --- | --- |
| `manifest.json` | UTF-8 JSON manifest (max 1 MiB) |
| `workspace.json` | Exact bytes of the workspace configuration file |
| `service.sqlite` | Consistent snapshot of `private/service.sqlite` taken with the SQLite backup API |

`manifest.json` fields:

```json
{
  "format": "squirrel.backup.v1",
  "created_at": "2026-12-27T20:30:25Z",
  "workspace": { "...": "the workspace.json identity object" },
  "files": {
    "workspace.json": {"sha256": "...", "size": 123},
    "service.sqlite": {"sha256": "...", "size": 4096}
  },
  "sqlite": {"integrity_check": "ok", "schema_ok": true}
}
```

Before writing the archive the snapshot is checked read-only with
`PRAGMA integrity_check` (`ok`) and all 21 expected engine tables
(`STORE_TABLES` in `memengine/v2/service.py`). The archive is unencrypted and
contains all workspace memory, rights/grants and audit metadata, including
tombstoned sources' remaining metadata rows. Keep the bundle owner-only; do not
place it in a Git working tree or share it like a public export.

JSON output fields: `ok`, `command` (`"export"` or `"backup"` as typed),
`exported: true`, `format`, `created_at`, `workspace`, `path`, `sha256` and
`size` of the bundle, `files` metadata, `sqlite` summary, and a `note` warning
that the bundle is full and unencrypted.

Errors: `conflict` (exit `6`, destination exists), `invalid_input` (exit `2`,
missing parent, destination inside workspace, bad workspace selection),
`workspace_unusable` (exit `3`, workspace/storage problem or I/O failure).

## Verify a bundle

```text
verify BUNDLE [--json]
```

`verify` is read-only and needs no workspace (it ignores workspace selection).
It validates a bundle into a temporary directory that is removed afterwards:

- Path must be a regular non-symlink file (missing exits `5`, `unavailable`;
  directory/symlink exits `2`, `invalid_backup`).
- Archive is a readable ZIP with exactly `manifest.json`, `workspace.json` and
  `service.sqlite`, no directories/duplicates/encrypted members, bounded sizes
  (1 MiB manifest, 2 GiB total uncompressed).
- Manifest JSON shape, `format == "squirrel.backup.v1"`, metadata types and
  SHA-256 hex digests are valid.
- Each file's declared size and SHA-256 match the bytes extracted.
- `workspace.json` parses as a valid supported workspace configuration and its
  identity matches `manifest.workspace`.
- The extracted SQLite file passes `PRAGMA integrity_check` and contains every
  expected engine table (opened read-only, `mode=ro`).

JSON fields: `ok`, `command: "verify"`, `valid: true`, `format`, `created_at`,
`workspace`, `bundle{path, sha256, size}`, `files`, `sqlite`. Any invalid
bundle exits `2` with code `invalid_backup` and a specific message
(`not a valid backup archive`, `members are invalid or incomplete`,
`not valid JSON`, `unsupported backup format`, `checksum mismatch`,
`manifest workspace does not match`, `SQLite ...`).

## Restore a bundle

```text
restore BUNDLE [--workspace DIR] [--json]
```

`restore` requires the target workspace via `--workspace` or
`SQUIRREL_WORKSPACE`; there is no default target. It first runs the same
validation as `verify` into a private staging directory, then writes into the
target only if it is absent or an existing **empty** real directory:

- Absent target: created with parents as needed (mode `0700`).
- Existing target: must not be a symlink or file (exit `3`,
  `workspace_conflict`) and must contain no entries (exit `3`,
  `workspace_conflict`). An existing empty directory is reused and set to
  `0700`; its prior mode is restored if the restore fails.
- Target must be outside any Git working tree; otherwise exit `3`
  (`workspace_unusable`) and nothing is written. No workspace is ever
  overwritten, including the original non-empty workspace.
- Writes `workspace.json` (`0600`), `private/` (`0700`) and
  `private/service.sqlite` (`0600`), then opens the real `Service` on the new
  store. That final open enforces engine storage safety/schema and normalizes
  any interrupted `running` jobs to `pending`/`failed` per the engine's
  existing startup rule.
- On failure, partial `workspace.json`/`private/` files and created
  directories/parents are removed; a pre-existing empty target directory is
  preserved empty with its old mode.

JSON fields: `ok`, `command: "restore"`, `restored: true`, `target`,
`workspace` (identity from the bundle), `bundle{path, sha256, size}`, `files`,
`sqlite`, `note`.

Typical workflow:

```sh
# 1. Back up while the workspace is closed/not locked by an agent bridge
python3.12 -m memengine.cli --workspace "$WS" export "$HOME/backup/ws-$(date +%Y%m%d).sqbackup"

# 2. Validate the bundle independently
python3.12 -m memengine.cli verify "$HOME/backup/ws-20261227.sqbackup"

# 3. Delete sources if needed (destructive; requires --yes)
python3.12 -m memengine.cli --workspace "$WS" delete --source old-note --yes

# 4. Restore into a fresh location to recover the pre-deletion state
python3.12 -m memengine.cli --workspace "$NEW_WS" restore "$HOME/backup/ws-20261227.sqbackup"
python3.12 -m memengine.cli --workspace "$NEW_WS" status
```

### Backup scope and limitations

- Whole owner workspace only: no selective source export, no incremental or
  deduplicated backup, no encryption/key management, no remote upload.
- Restore is intentionally non-destructive to existing workspaces: restore into
  a fresh/empty target, verify with `status`/`doctor`, then switch to it.
- Backup requires the single-workspace lock, so it fails with
  `workspace_busy` while an `mcp-bridge` or another CLI process holds the
  workspace.
- Deleted source content is removed by the engine; bundles made after deletion
  contain only the tombstone metadata, not the deleted payload. Restoring a
  bundle made before deletion is the only supported recovery.

## Public status counts API

Shift 01's `status` command read `Service._auth` / `Service._visible` and
`sqlite_master` directly under a short-lived grant. Shift 02 adds an additive,
read-only engine method used by `status` instead:

```python
Service.visibility_counts(token) -> dict
```

```json
{
  "visible": {"sources": 1, "pending_jobs": 0, "failed_jobs": 0},
  "incomplete_sources": 0,
  "store": {"schema_ok": true, "missing_tables": []}
}
```

- Requires a valid active grant with `read` in both grant and current rights;
  otherwise raises `PermissionError`.
- Runs under the service's `changed` condition lock and performs no writes or
  audit entries.
- Returns counts only: no source names, content, claims, identities or audit
  data. Restricted/private sources are counted only if visible to the token's
  identity, using the engine's existing visibility rules.
- `incomplete_sources` counts visible sources whose job state is not
  `complete`; `pending_jobs` counts `pending`/`running` jobs; `failed_jobs`
  counts `failed`; `store.schema_ok` checks `STORE_TABLES` and lists missing
  names.
- `status` uses this method for counts and schema state, so the CLI no longer
  reaches into engine authorization/visibility internals. `doctor` still uses
  read-only `mode=ro` SQLite queries for its diagnostic file/permission/schema
  checks. `STORE_TABLES` is now shared by `status`, `doctor` and backup
  validation.

Direct engine tests are in `tests/test_product_status_api.py`; CLI lifecycle
and bundle tests are in `tests/test_product_lifecycle.py`.
