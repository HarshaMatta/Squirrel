# CLI Reference

For concurrent agents see [the shared server quickstart](SHARED_SERVER.md). The original single-client launcher still takes an exclusive workspace lock.

Entry point: `python3.12 -m memengine.cli` (run from the repository root or
with it on `PYTHONPATH`). An installed wheel also provides `squirrel` (same
CLI) and `squirrel-mcp` (prepends `mcp-bridge`); see
[PACKAGING.md](PACKAGING.md). The pre-existing V1 vault entry point
(`python3 -m memengine`) is unchanged and separate.

```text
python3.12 -m memengine.cli [--workspace DIR] [--json] [--version] COMMAND ...
squirrel [--workspace DIR] [--json] [--version] COMMAND ...
squirrel-mcp [--workspace DIR] [--as USER] [--permissions ...]
```

## Global options

| Option | Meaning |
| --- | --- |
| `-w DIR`, `--workspace DIR` | Workspace directory. May be given before or after the command. Falls back to the `SQUIRREL_WORKSPACE` environment variable. |
| `--json` | Print exactly one JSON object on stdout (including errors). Supported by every command except `mcp-bridge`, which reserves stdout for JSON-RPC. |
| `--version` | Print `<program> 0.1` (`python -m memengine.cli 0.1` for the module entry point, `squirrel 0.1` for the console script). |
| `-h`, `--help` | Help for the CLI or any subcommand. |

### Workspace selection

- `init` uses `--workspace` / `SQUIRREL_WORKSPACE` when present; otherwise it
  defaults to `~/.squirrel/workspaces/<project>`.
- Every other command requires `--workspace` or `SQUIRREL_WORKSPACE`; if both
  are absent it exits `2` (`workspace_missing`). Exceptions: `doctor` and
  `verify` can run with no workspace (`doctor` reports workspace checks as
  `NOT CONFIGURED`; `verify` only validates the bundle path it is given).
  `restore` requires a target `--workspace`/`SQUIRREL_WORKSPACE` and writes
  into it only when it is absent or an existing empty directory outside Git;
  `export`/`backup` requires an initialized source workspace and writes the
  bundle outside that workspace.
- The workspace must be a real directory (not a symlink) outside any Git
  working tree, owned by the current OS user, and is created/kept with mode
  `0700`. Storage is `<workspace>/private/` (0700) and the config is
  `<workspace>/workspace.json` (0600).
- Only one process may open a workspace at a time. A second process (another
  CLI command or a second `mcp-bridge`) exits `3` with `workspace_busy`.

### Identities and permissions

Runtime commands accept `--as USER` (default `owner`). The CLI implements the
engine's identity model:

- `init` seeds the `owner` identity with `read`, `submit`, `contribute`,
  `restrict`, `delete` — only when no rights row exists for `owner` yet (fresh
  store, or a store recreated after loss). An existing owner row, even one
  revoked with `grant owner --permissions none`, is never overwritten by
  `init`. Workspaces initialized before Shift 02 have an owner row without
  `delete`; grant it explicitly with
  `grant owner --permissions read,submit,contribute,restrict,delete` before
  using `delete` as `owner`.
- `grant USER --permissions ...` is local owner control: it writes the engine
  `rights` table for `USER` directly through the owner-only `Service.set_rights`
  method. Anyone who can run the CLI as the OS owner of the workspace can
  provision identities; OS filesystem ownership is the root of trust.
- Every runtime command opens the existing `Service`, delegates a **short-lived
  bearer token** limited to the permissions that operation needs, calls
  `Service.call(token, operation, ...)`, and revokes the token in a `finally`
  block. Tokens are in memory only: never written to disk, argv, environment
  or output.
- A delegated token's permissions must be a subset of the identity's current
  rights. Attempting an operation the identity lacks returns exit `4`
  (`denied`). Revoking an identity with `grant USER --permissions none` takes
  effect for the next process (grants are per invocation).
- Valid permission names: `read`, `submit`, `contribute`, `restrict`, `delete`.
  `none` (or an empty value) revokes all permissions. Duplicate or unknown
  names exit `2`. `delete` authorizes the destructive `delete` command (which
  also needs `read`); `restrict` remains tied to the source's original owner
  identity while `delete` is an action permission held by the acting identity.

## Exit codes

| Code | Meaning | Representative error codes |
| --- | --- | --- |
| `0` | Success (including a healthy `doctor`, and `doctor` before init with only `NOT CONFIGURED` checks). | — |
| `1` | Unexpected internal error, or `doctor` found at least one `FAIL` check. | `internal` |
| `2` | Usage or invalid input (bad flags, invalid identifier, validation, rejected text, tiny/invalid budget, invalid/corrupt backup bundle). | `invalid_arguments`, `invalid_input`, `workspace_missing`, `invalid_backup` |
| `3` | Workspace or configuration problem (including a restore target that is non-empty, a file, or a symlink). | `not_initialized`, `invalid_config`, `workspace_conflict`, `workspace_unusable`, `workspace_busy` |
| `4` | Identity is not authorized / permission escalation refused. | `denied` |
| `5` | Source, revision, backup bundle or other resource is missing **or not visible** to the identity. | `unavailable` |
| `6` | Conflict: duplicate create for an existing source name/tombstone, stale parent revision, or export destination already exists. | `conflict` |
| `7` | Processing or freshness failure. | `processing_failed`, `not_ready` |
| `130` | Interrupted (SIGINT / Ctrl-C). | — |

In `--json` mode an error is a single object on stdout:

```json
{"ok": false, "command": "<command>", "error": {"code": "<code>", "message": "<text>"}}
```

Argument-parser errors that happen before a command runs use
`"code": "invalid_arguments"` when `--json` appears anywhere in argv. Without
`--json`, normal output is human text on stdout and errors are one line on
stderr (`error: ...`); expected errors never print a Python traceback (set
`SQUIRREL_DEBUG=1` only for development to re-raise unexpected exceptions).

## Limits and validation

| Item | Limit / rule |
| --- | --- |
| Identifiers (project, task, policy, source, identity, key, condition source, revision, parent) | 1–64 characters: lowercase letters, digits, `_`, `-` (engine `safe_key`). |
| Text/files | Non-empty; no NUL; max 65,536 UTF-8 bytes. `--file` must be a regular non-symlink file with valid UTF-8. Content that looks like a credential is rejected by the engine's existing text guard. |
| `search --limit` | 1–50 (default 10). |
| `search --budget`, `resume --budget` | Integer 1–999,999 (default 1,000). |
| `search --timeout-ms` | Integer 0–5,000 (default 1,000). |
| `resume --limit` | 1–50 (default 8). |
| Handoff list fields | At most 64 items each; at most 128 claim assertions total; rendered document max 65,536 bytes. |
| Backup bundles | ZIP members exactly `manifest.json`, `workspace.json`, `service.sqlite`; manifest max 1 MiB; total declared uncompressed size max 2 GiB; worker performs read-only SQLite integrity and schema checks. |

Budget is a token-ish evidence budget interpreted by the existing engine.
Very small budgets (observed around 100 or less) can legitimately yield an
`insufficient_budget` warning or an engine validation error (exit `2`); the
CLI does not hide or rewrite that. Use budgets of roughly 1,000+ for normal
searches.

## Commands

### init

```text
init --project PROJECT [--task TASK] [--policy POLICY]
```

Initializes an isolated workspace. `--project` is required; `--task` defaults
to `main`; `--policy` defaults to `team`. `space` always equals `project`.
`workspace_id` is derived deterministically from `space`, `task`, `policy`
(first 16 hex characters of the engine digest).

- On an already-initialized workspace with the **same** `project`/`task`/`policy`
  it is idempotent (`already_initialized: true`); with different scope values
  it refuses (`workspace_conflict`, exit `3`) and changes nothing.
- It refuses a symlink root, a non-directory root, a non-empty directory that
  is not a Squirrel workspace, and a symlink or non-directory `private`.
- It creates `workspace.json` (0600) and `private/` (0700), then opens the real
  `Service` so the engine enforces private storage and outside-Git rules. If
  that fails and the CLI created the directories, it removes them again.
- Re-running `init` after the store was lost recreates an empty store and
  re-seeds `owner` rights only if no `owner` rights row exists.

JSON fields: `ok`, `command`, `initialized`, `already_initialized`,
`workspace{workspace_id, project, space, task, policy, schema, created_at}`,
`storage{backend: "sqlite", private: true}`, `next_command`.

### status

```text
status [--as USER]
```

Read-only summary for the requesting identity (requires `read`). Reports the
workspace identity, engine/CLI versions, store schema check, retrieval
defaults, capabilities, visible source and job counts, and readiness warnings
(`degraded` if schema tables are missing, any visible job failed/is pending, or
a visible source is not fully processed).

JSON fields: `ok`, `command`, `workspace` (identity plus `initialized: true`),
`identity`, `engine{version, cli_version, workspace_schema_supported,
store_schema_ok}`, `storage`, `retrieval{default_strategy, default_mode,
default_allocation, available_strategies, hybrid_enabled,
hybrid_decompose_enabled, hybrid_fusion_enabled, note}`,
`capabilities`, `visible{sources, pending_jobs, failed_jobs}`,
`readiness{status, warnings[]}`.

Implementation note: counts and schema state come from the additive public
engine method `Service.visibility_counts(token)` under a short-lived `read`
grant (see [LIFECYCLE_AND_BACKUP.md](LIFECYCLE_AND_BACKUP.md)). The CLI no
longer reads `Service._auth`/`_visible` or `sqlite_master` directly for
`status`; the response contains counts only (no source names/content).

### grant

```text
grant USER [--permissions read,submit,contribute,restrict,delete|none]
```

Owner control plane; does not take `--as`. Sets (replaces) the identity's
rights row for this workspace scope. Default `--permissions` is `read`.
`--permissions none` or `--permissions ""` revokes all rights. Unknown or
duplicate permission names exit `2`. The change applies to the next process
that runs as that identity.

JSON fields: `ok`, `command`, `user`, `permissions` (sorted list),
`workspace` (identity without `initialized`), `note`.

### sources

Use `sources --as USER --limit 50 --offset 0` to list visible heads. The limit is 1–200. The response contains metadata and processing state. Pagination currently limits output after the service loads visible heads, so use modest workspaces.

### remember

```text
remember (TEXT | --file PATH)
         [--source NAME] [--kind text|document|repository|ranges] [--strategy STRATEGY] [--metadata JSON]
         [--parent REVISION | --replace] [--key KEY] [--as USER]
```

Records text or a local UTF-8 file as one source revision. Requires `read` and
`submit` for `--as`.

- Exactly one of positional `TEXT` or `--file PATH` must be supplied.
- Default `--kind` is `text` for positional text and `document` for `--file`.
  Repository metadata needs a relative path and a full lowercase commit hash.
  Strategies are `syntax`, `lines` and `changes`. With a current parent, the
  service validates the changes plan before advancing the head. Ranges use
  `explicit` and a ranges array with start, end and locator fields. Supply
  metadata as a JSON object with unique keys and finite numbers, up to 65,536
  UTF-8 bytes. Conversation and activity inputs remain service-only.
- Text uses `whole`. Documents use `headings` (default), `fixed` or `overlap`.
- Default `--source` is `note-<first 16 hex of sha256(content bytes)>`.
- Creation uses parent `null`. Supplying a source name that already exists
  without `--replace`/`--parent` exits `6` (`conflict`).
- `--replace` reads the exact current head revision and submits an update from
  it. Using it on a missing source exits `5` (`unavailable`). Replacing with
  byte-identical content is deduplicated by the engine (same revision/version).
- `--parent REVISION` updates only from that exact head; a stale parent exits
  `6`. `--replace` and `--parent` are mutually exclusive (exit `2`).
- Request keys apply within one live grant. An identical MCP retry on the
  same grant returns its original response. Each CLI invocation creates a new
  grant. After a lost response, check the head and content before retrying.
  Resubmitting an already applied explicit parent returns conflict even with
  the original key.
- The CLI drives the existing engine worker (`Service.run_one()`) until the
  job settles, then reports `processing: "complete"` or exits `7`
  (`processing_failed`) with the source revision that was submitted.

JSON fields: `ok`, `command`, `source`, `revision`, `parent`, `version`,
`job`, `processing`, `kind`, `strategy`,
`attribution{user, agent: "squirrel-cli", status: "attributed"}`.

### search

```text
search QUERY [--as USER] [--source NAME] [--condition TEXT ...]
       [--strategy lexical|bm25|graph|distributional|fusion|rerank|union]
       [--mode strong|progressive] [--budget N] [--timeout-ms N] [--limit N]
```

Searches authorized, current evidence using the existing engine retrieval.
Requires `read`.

- Defaults: `--strategy lexical`, `--mode strong`, `--budget 1000`,
  `--timeout-ms 1000`, `--limit 10`. Strategy names are the engine's existing
  strategies; the default lexical configuration works for all of them without
  any optional dependency. Experimental hybrid embeddings remain opt-in and
  are not required.
- `--condition` (repeatable) supplies applicability conditions to the engine.
  When claims require conditions the caller did not supply, the engine returns
  `status: "clarify"` with warnings (for example `check_conditions`); pass the
  relevant `--condition` values for `status: "context"`.
- Other observed statuses include `abstain` (nothing relevant visible) and
  `context` (results found). Engine `truncated`/`remaining` reflect the
  engine's budget accounting.
- Reference cards (claim cards with `ref`) are expanded once with the engine
  `expand` operation while the grant is live; the expansion content is placed
  on the item under `expanded_evidence` with `expansion_status`. Expansion is
  single-use in the engine, but each CLI invocation starts a fresh session.
- `--source NAME` filters the engine's returned items to that source **after**
  retrieval (the CLI reporting layer, not a new index or ranking change). It
  adds `source_filter`, `source_filter_matches`, and `source_filter_removed`.
- `--limit` slices the selected items after the same filtering and sets
  `limit_truncated: true` if more matching items were omitted. It does not
  change what the engine retrieved.
- Search never returns non-current revisions; hidden restricted sources and
  missing sources behave the same way to the caller.

JSON fields: `ok`, `command`, `status`, `items`, `warnings`, `truncated`,
`remaining`, `query`, `strategy`, `mode`, `budget`, `limit`,
`limit_truncated`; with `--source` also `source_filter`,
`source_filter_matches`, `source_filter_removed`.

Item shapes are the engine's returned cards, optionally filtered:

- Source card: `source`, `revision`, `chunk`, `locator`, `status: "source"`,
  `processing`, `freshness` (usually `current`), `text`.
- Claim/reference card: `source`, `revision`, `id` (claim receipt), `status:
  "attributed"`, `text` (the claim assertion), `user`, `agent`, `conditions`,
  `freshness`, `processing`, and when expandable `ref`, `provenance`,
  `expanded_evidence` (null if not expanded), `expansion_status` (for example
  `insufficient_budget`, `unavailable_or_changed`, or the expand status).

### show

```text
show --source NAME [--revision REVISION] [--as USER]
```

Reads one authorized source (default: current head) via the engine `inspect`
operation plus current head metadata. Requires `read`. Missing and restricted
sources both exit `5` (`unavailable`) with the same message.

JSON fields: `ok`, `command`, `source`, `revision`, `latest`, `head_version`,
`freshness` (`current` or `stale`), `processing`, `content`, `claims` (each
with `id`, `revision`, `assertion`, `user`, `agent`, `conditions`, `freshness`,
`status`, `validity`).

### handoff

```text
handoff [--as USER] [--handoff-source NAME] [--spec FILE.json]
        [--title TEXT] [--description TEXT] [--objective TEXT]
        [--completed TEXT ...] [--outstanding TEXT ...] [--decision TEXT ...]
        [--evidence TEXT ...] [--implementation-file PATH ...]
        [--defect TEXT ...] [--failed-approach TEXT ...]
        [--verification TEXT ...] [--test-result TEXT ...]
        [--constraint TEXT ...] [--approval TEXT ...]
        [--source-revision REV ...] [--uncertainty TEXT ...]
        [--next TEXT]
```

Records the current engineering state as an ordinary document source
(`--handoff-source`, default `handoff`) plus attributed claims. Requires
`read`, `submit` and `contribute` for `--as`. At least one field other than
title is required (exit `2`).

`--spec FILE.json` may supply the same fields as a JSON object using underscore
keys (`next_action`, `implementation_files`, `failed_approaches`,
`verification_commands`, `test_results`, `required_approvals`,
`source_revisions`, ...); unknown keys or wrong value types exit `2`.
Individual flags may be combined with `--spec`; list-flag values are appended
to the spec values in order and duplicates within a field are removed.

| Flag | `--spec` key | Claim prefix | Type |
| --- | --- | --- | --- |
| `--title` | `title` | `Title:` | single string |
| `--description` | `description` | `Description:` | single string |
| `--objective` | `objective` | `Objective:` | single string |
| `--next` / `--next-action` | `next_action` | `Next action:` | single string |
| `--completed` | `completed` | `Completed:` | list |
| `--outstanding` / `--remaining` | `outstanding` | `Outstanding:` | list |
| `--decision` | `decisions` | `Decision:` | list |
| `--evidence` | `evidence` | `Evidence:` | list |
| `--implementation-file` / `--file` | `implementation_files` | `File:` | list |
| `--defect` | `defects` | `Defect:` | list |
| `--failed-approach` | `failed_approaches` | `Failed approach:` | list |
| `--verification` / `--verify-command` | `verification_commands` | `Verification command:` | list |
| `--test-result` | `test_results` | `Test result (agent-reported):` | list |
| `--constraint` | `constraints` | `Constraint:` | list |
| `--approval` | `required_approvals` | `Approval required:` | list |
| `--source-revision` | `source_revisions` | `Source revision:` | list |
| `--uncertainty` | `uncertainties` | `Uncertainty:` | list |

Behavior:

- The CLI renders a canonical Markdown document (`- schema:
  squirrel.handoff.v1` header, sections in the order shown in the table, an
  `Attribution` note, and a `Next action` section), validates it with the
  engine text guard and 65,536-byte limit, and submits it as a `document`
  source from the current head.
- It then contributes each field as a claim whose assertion starts with the
  prefix above and has no applicability conditions. Field order is the table
  order; list order is preserved.
- If the rendered document is identical to the current head, the engine
  deduplicates the submit (same revision/version) and every claim is reused
  (`reused_claims == len(claims)`, `claims == []`): repeating an identical
  handoff is idempotent.
- If the document changed, a new revision is created and the head's claims
  become stale in the engine; the CLI re-contributes **all** current fields at
  the new head (old-revision copies of unchanged fields remain history and
  `resume` does not report them as superseded). `claims` lists only newly
  created claim receipts; `reused_claims` counts reused identical assertions
  (at the same head only, i.e. on an idempotent repeat).
- Handoff claims are explicitly agent-reported assertions, not verified
  results. Nothing is executed or trusted automatically.

JSON fields: `ok`, `command`, `source`, `revision`, `parent`, `version`,
`job`, `processing`, `title`, `claims[{receipt, assertion}]`,
`reused_claims`, `attribution{status: "attributed", note}`.

### resume

```text
resume [--as USER] [--handoff-source NAME]
       [--query TEXT] [--budget N] [--limit N]
```

Retrieves the handoff source with a large internal budget (`200000`,
progressive mode) and reconstructs sections from current claims. Requires
`read`. `--query` additionally runs a normal authorized strong search
(`lexical`, same `--budget` and `--limit`, default budget 1000, limit 8) and
returns it under `related` (same JSON shape as `search`, including `command:
"search"`). `--limit` 1–50; `--budget` 1–999,999.

Reconstruction rules:

- Only `freshness == "current"` claims are parsed, in the order they were
  written (the engine returns current claims newest-first, so the CLI reverses
  it to restore sender list order). Each claim is matched to its table prefix
  above; unmatched current claims go to `other_claims`.
- A field with no current value is `null` (single) or `[]` (list) and its name
  is listed in `unavailable_fields`. Missing fields are never inferred.
- Stale claims (from older revisions) whose assertion text is not restated by
  a current claim are listed in `stale_claims` with `revision`, `assertion`,
  `freshness`, `validity`. Unchanged fields that the newer handoff restated are
  therefore not misreported as superseded.
- `blockers` groups `defects` and `uncertainties`.
- `freshness` is the engine freshness of the handoff source (`current` when
  readable; absent handoff yields `null`).

JSON fields: `ok`, `command`, `workspace`, `identity`,
`state` (`handoff_found` or `handoff_unavailable`), `handoff{available,
source, revision, version, processing, freshness, title, description,
objective, decisions, completed, outstanding, blockers{defects, uncertainties},
constraints, required_approvals, evidence, source_revisions,
implementation_files, failed_approaches, verification_commands, test_results,
next_action, stale_claims, other_claims, attribution{status, note},
unavailable_fields}`, `next_suggested_action`, `related` (search result or
`null`), `warnings[]` (`handoff_not_found_or_not_authorized`,
`handoff_claims_truncated`, `handoff_processing_incomplete`).

`state: "handoff_unavailable"` (exit `0`) means the source is missing **or not
visible** to that identity; the two cases are intentionally indistinguishable.

### restrict

```text
restrict --source NAME [--as USER]
```

Restricts a source to its **original owner identity** (the engine-recorded
creator of the source, normally the identity that first submitted it). Requires
`read` and `restrict` for `--as`. Uses the current head version and submits a
restricted revision; the source version increments (for example 2 -> 3) and
its previous revision is history.

- The output's `restricted_by` records which identity ran the command;
  `visibility` states the policy: `"visible only to the source's original
  owner identity"`. If a different identity with `restrict` permission
  restricts a source it does not own, the source remains visible to its
  original owner, not to the acting identity.
- Other identities see no content or metadata: `show`, `search`, `resume` and
  MCP tools behave exactly as for a missing source, and `status` counts only
  visible sources.
- There is no `unrestrict` command in this shift.

JSON fields: `ok`, `command`, `source`, `version`, `previous_version`,
`restricted: true`, `restricted_by`, `visibility`.

### delete

```text
delete --source NAME --yes [--retain] [--as USER]
```

Hard-deletes a source and its engine derivatives through
`Service.call(token, "delete", source=..., version=..., retain=...)`. Requires
`read` and `delete` for `--as`. `--yes` is mandatory (without it exits `2` and
changes nothing). The source row remains as a deleted tombstone (`deleted = 1`,
version incremented); the name cannot be reused (`remember` exits `6`) and
repeat `delete`/`show` exit `5`. `--retain` keeps explicit retained dependency
exception rows where the deleted source was the origin (engine `retain=True`);
without it those dependency rows are removed. There is no `undelete` or
`unrestrict`. Restore a backup taken before deletion to recover content.

JSON fields: `ok`, `command: "delete"`, `source`, `previous_revision`,
`previous_version`, `version`, `deleted: true`, `retained_dependencies`,
`note`. See [LIFECYCLE_AND_BACKUP.md](LIFECYCLE_AND_BACKUP.md).

### export (alias: backup)

```text
export PATH [--json]
backup PATH [--json]
```

Owner-level full workspace backup. No `--as`; holds the workspace lock and
snapshots the live SQLite store consistently with the SQLite backup API. `PATH`
is absolute-expanded, must not already exist or be a symlink (exit `6`,
`conflict`), must have an existing parent directory (exit `2`, `invalid_input`),
and must resolve outside the workspace directory (exit `2`, `invalid_input`).
The resulting ZIP is mode `0600`, unencrypted, and contains `manifest.json`
(format `squirrel.backup.v1`, SHA-256/sizes, SQLite integrity/schema summary),
the exact `workspace.json` bytes and the `service.sqlite` snapshot. Handle
bundles as sensitive owner data.

JSON fields: `ok`, `command` (`"export"` or `"backup"` as typed),
`exported: true`, `format`, `created_at`, `workspace`, `path`, `sha256`,
`size`, `files`, `sqlite`, `note`.

### verify

```text
verify BUNDLE [--json]
```

Read-only bundle validation; needs no workspace. Verifies the regular
non-symlink file exists (missing exits `5`, `unavailable`), ZIP structure and
member names, manifest shape/format/digests/sizes, workspace configuration
consistency against `manifest.workspace`, and read-only SQLite integrity and
expected tables. Never extracts into a workspace and cleans its temporary
staging directory. Invalid bundles exit `2` with code `invalid_backup`.

JSON fields: `ok`, `command: "verify"`, `valid: true`, `format`, `created_at`,
`workspace`, `bundle{path, sha256, size}`, `files`, `sqlite`.

### restore

```text
restore BUNDLE [--workspace DIR] [--json]
```

Validates `BUNDLE` like `verify`, then restores it into a **fresh or empty**
target workspace selected by `--workspace`/`SQUIRREL_WORKSPACE` (required; no
default). Refuses a non-empty directory, a file, or a symlink target (exit
`3`, `workspace_conflict`) and any target inside a Git working tree (exit `3`,
`workspace_unusable`). An existing empty directory is reused with mode `0700`;
a missing target and parents are created as needed and the target is `0700`.
Writes `workspace.json` (`0600`), `private/` (`0700`) and
`private/service.sqlite` (`0600`), then opens the real `Service` to enforce
storage/schema rules and normalize interrupted jobs. On failure partial files
and created directories are removed (a pre-existing empty target is preserved
empty with its old mode). Existing workspaces are never overwritten.

JSON fields: `ok`, `command: "restore"`, `restored: true`, `target`,
`workspace`, `bundle{path, sha256, size}`, `files`, `sqlite`, `note`.

### doctor

```text
doctor
```

Read-only diagnostics. Safe before init and never creates or modifies files.
Uses no `--as`. Checks and statuses:

| Check | PASS / WARNING / FAIL / NOT CONFIGURED / NOT APPLICABLE |
| --- | --- |
| `python` | FAIL below 3.11, PASS 3.11+ (3.12 is the reference). |
| `core_modules` | Imports `memengine.v2` service/context/ingestion/mcp/server. |
| `workspace_config` | Workspace selection, `workspace.json` readability/consistency, or NOT CONFIGURED when absent. |
| `storage` | Private store exists with mode 0700, owned; FAIL if missing (initialized workspace) or unsafe permissions/symlink. |
| `storage_writable` | Only when the workspace path exists/writable check fails: FAIL with remediation (for example unwritable parent before init). |
| `schema` | Read-only SQLite check that expected tables exist; NOT CONFIGURED without a readable workspace. |
| `background_processing` | Pending/failed job warnings; PASS when none; NOT CONFIGURED without workspace; warns if failed jobs exist (inspect/resubmit). |
| `hybrid_embeddings` | FAIL if `SQUIRREL_HYBRID=1` but local Ollama/pinned model is unavailable; NOT CONFIGURED when opt-in is off (default); PASS when enabled and ready. |
| `ollama` | Local loopback probe using the engine's existing `ollama_config`/`ollama_connection` (no external provider): PASS with pinned model, else NOT CONFIGURED/FAIL with remediation. Not required for lexical search. |
| `cli_entry` | PASS for the module entry point. |
| `mcp` | PASS when the MCP adapter imports and lists its 11 tools. |

`healthy` is `false` and the exit code is `1` if and only if at least one check
is `FAIL`. Warnings and `NOT CONFIGURED` remain healthy. `doctor` never
auto-fixes anything; failures include a `remediation` string when actionable.

JSON fields: `ok` (mirrors `healthy`), `command`, `checks[{name, status,
detail, remediation?}]`, `summary{pass, warning, fail, not_configured,
not_applicable}`, `healthy`, `workspace` (identity or `null`).

### mcp-bridge

```text
mcp-bridge [--as USER] [--permissions read,submit,contribute,...]
```

Runs the existing scoped MCP stdio bridge for one identity. It does **not**
accept `--json`: stdout carries only newline-delimited JSON-RPC 2.0.

- `--permissions` defaults to `read`, must include `read` (else exit `2`),
  and must already be granted to `--as USER`; asking for more than the identity
  holds is refused by the service (`denied`, exit `4`).
- On launch, the CLI opens a short private `/private/tmp/sqm-*/` directory
  (mode 0700), starts the existing `memengine.v2.server` child on
  `a.sock` inside it, sends one `delegate` request for the requested
  permissions over the private owner stdin pipe, and starts the existing
  `memengine.v2.mcp` child with the token supplied on pipe descriptor 3
  (`--grant-fd 3`). Stdio of the MCP child is inherited so the MCP client talks
  directly to it; child server stderr is captured to a log inside the
  temporary directory rather than printed to the launcher's stderr.
- The bridge exits when stdin closes, and the launcher terminates both
  children, releases the workspace lock and removes the temporary directory
  (on normal shutdown; SIGKILL cannot be cleaned up).
- While it runs it holds the workspace open, so other CLI commands on the same
  workspace exit `3` (`workspace_busy`). A second bridge also fails cleanly.
- Errors during launch are short messages on stderr with stable exit codes
  (`2` usage, `3` workspace/busy, `4` denied, `1` other). No JSON-RPC or
  traceback noise is written to stdout.

See [AGENT_CONNECTIVITY.md](AGENT_CONNECTIVITY.md) for the protocol and tool
catalog.

## Environment variables

| Variable | Effect |
| --- | --- |
| `SQUIRREL_WORKSPACE` | Default workspace directory when `--workspace` is not given. |
| `SQUIRREL_HYBRID=1` | Opts into the engine's experimental hybrid embeddings (local Ollama only). Off by default; not required. |
| `SQUIRREL_HYBRID_DECOMPOSE`, `SQUIRREL_HYBRID_FUSION` | Existing opt-in experimental decomposition/fusion toggles; reported by `status`. |
| `SQUIRREL_DEBUG=1` | Development only: re-raise unexpected exceptions instead of printing a one-line error. |

No variable or flag sends data off the machine. No CLI command opens a
network listener; MCP transport is stdin/stdout plus a Unix domain socket under
a mode-0700 temporary directory.
