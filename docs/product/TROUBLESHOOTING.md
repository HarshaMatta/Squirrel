# Troubleshooting

All commands below are run from the worktree root (or with it on `PYTHONPATH`)
using `python3.12`. An installed wheel provides the equivalent `squirrel` and
`squirrel-mcp` console scripts; see [PACKAGING.md](PACKAGING.md). Add `--json`
to any non-bridge command to see the exact error object and code. Expected
errors never print Python tracebacks; for unexpected development failures set
`SQUIRREL_DEBUG=1` to re-raise.

## Quick diagnosis

```sh
python3.12 -m memengine.cli doctor
```

`doctor` is read-only and safe before `init`. It exits `1` only when a check
is `FAIL`; each failure carries a remediation string. `WARNING` and
`NOT CONFIGURED` do not make it unhealthy.

## Error codes and fixes

| Error code / message | Exit | Likely cause | Fix |
| --- | --- | --- | --- |
| `workspace_missing`: "no workspace selected" | 2 | No `--workspace` and no `SQUIRREL_WORKSPACE`. | Pass `--workspace DIR` or export `SQUIRREL_WORKSPACE`. Only `init` has a default (`~/.squirrel/workspaces/<project>`). |
| `not_initialized` | 3 | The directory exists but has no `workspace.json`. | Run `init --project NAME --workspace DIR` (only the same empty/nonexistent directory). |
| `invalid_config` | 3 | `workspace.json` is malformed, truncated, has an unsupported schema, or inconsistent `project`/`space`/id. | Do not overwrite an unknown workspace. Inspect the file; for a disposable workspace, remove it and re-init. `doctor` reports the exact reason. |
| `workspace_conflict` | 3 | `init` target is a symlink, a file, a non-empty non-Squirrel directory, or already initialized with different `project`/`task`/`policy`, or `private` is a symlink/file. Also `restore` target is non-empty, a file, or a symlink. | Pick a fresh/empty directory or the same `--project/--task/--policy` values. Never point `init` at a source checkout. For `restore`, use a new absent or empty directory outside Git; verification never overwrites a workspace. |
| `workspace_unusable`: "inside a Git working tree" / "not private" / "storage is missing" | 3 | Workspace inside a Git checkout; `private/` or workspace permissions unsafe or symlinked; `private/` deleted after init. Same error for a `restore` target inside Git or a failed bundle write/restore cleanup. | Move the workspace outside all Git trees (for example `~/.squirrel/workspaces/...` or `/private/tmp/...`), keep mode `0700` on `private/`; if the store is missing, re-run `init` with the same scope to recreate an empty store (old memory is gone). For `restore`, choose a target outside Git and check the bundle with `verify`; no partial workspace is left behind on failure. |
| `workspace_busy`: "workspace is in use by another Squirrel process" | 3 | Another process holds the workspace lock — most often a running `mcp-bridge` (for example an active agent session), or another CLI command still running. | Stop the bridge/agent session (close its stdin or end the session) or wait for the other command to finish, then retry. Only one process can open a workspace at a time. Use a separate workspace for genuinely concurrent work. A second bridge also gets this error. |
| `denied`: "identity 'X' is not authorized for permissions: ..." | 4 | The `--as` identity lacks the required rights (for example a `read`-only identity running `remember` or `delete`), was revoked, or was never granted. A Shift 01 workspace's `owner` row lacks `delete`. | As the local owner run `grant X --permissions read,submit,contribute` (add `restrict` / `delete` if needed), then retry in a new process. Check with `status --as X`. For an older workspace's owner: `grant owner --permissions read,submit,contribute,restrict,delete`. |
| `denied`: "permission denied for <operation>" | 4 | The identity holds the permission names but the grant was revoked or the engine refused the operation (for example acting identity changed). | Re-check `grant` state and retry. Do not try to delegate more permission than the identity has: `mcp-bridge` escalations are refused with exit 4. |
| `unavailable`: "<op>: resource not found or not accessible" | 5 | Source/revision does not exist, is deleted (tombstone), or is hidden from this identity (missing and restricted are intentionally indistinguishable). For `remember --replace`, the source has not been created. Also `verify`/`restore` bundle file does not exist or delete source is already gone. | Check the source name and identity. Omit `--replace` to create a new source. For a restricted source, only the source's **original owner/creator** identity can read it. A deleted source's tombstone cannot be reused; restore a pre-deletion backup into a fresh workspace. Check the bundle path for `verify`/`restore`. |
| `conflict`: "submit: conflict (stale revision or duplicate key)" | 6 | `remember` used an existing source name (including a deleted tombstone) without `--replace`/`--parent`; `--parent` is not the exact current head; the same idempotency `--key` was reused with different content. Also `export`/`backup` destination path already exists. | Use `--replace` to update from the current head, or pass the exact head revision from `show`/`remember`. Use a fresh `--source` or `--key` for a new item. Deleted names stay tombstones: choose a new name or restore a backup. For `export`, choose a path that does not exist yet. |
| `conflict` from an MCP tool submit/contribute | tool `isError: true` | Same engine conflict rules (duplicate content change, stale parent/revision, reused key with different payload). | Re-read current revision (`squirrel_inspect`/`squirrel_retrieve`), use a new unique lowercase `key` per new write, retry only with the identical payload. |
| `processing_failed` | 7 | A submitted revision failed during ingestion, or the worker did not settle within the step limit. | Inspect the job error via MCP `squirrel_job` or engine logs; `status` reports failed jobs and `doctor` warns. Resubmit a corrected source revision. |
| `not_ready` | 7 | `strong` retrieval saw stale evidence or a job still processing beyond `--timeout-ms`. | Wait/retry, use `--mode progressive`, or inspect pending jobs with `status`/`doctor`. |
| `invalid_input` / `invalid_arguments` | 2 | Bad identifier (uppercase, spaces, >64 chars), empty text/query, `--file` and text both/neither, invalid kind/strategy combination, `--replace` with `--parent`, secret-like content, invalid UTF-8/NUL in a file, oversized input, bad `--spec` JSON/keys/types, tiny/invalid budget, duplicate/unknown permission, missing `read` for `mcp-bridge`, `delete` without `--yes`, `export` destination inside workspace or with missing parent. | Read the message; it names the offending field. Identifiers are lowercase `a-z 0-9 _ -`; file/text max 65,536 bytes; use budget around 1,000+; `--spec` keys are the snake_case names in `CLI_REFERENCE.md`. Confirm `delete` with `--yes`; choose an export path outside the workspace with an existing parent. |
| `invalid_backup` | 2 | `verify`/`restore` bundle is not a regular zip file, has wrong/extra/missing members, invalid manifest JSON/format, checksum or size mismatch, mismatched workspace identity, corrupt SQLite file, or unsupported schema. | Re-export from a healthy workspace or use another copy of the bundle. `verify` reports the specific failure and changes nothing; `restore` validates before creating any target files. Do not edit bundle contents by hand. |
| `internal` / unexpected error | 1 | A bug or an unhandled environment failure. | Re-run with `SQUIRREL_DEBUG=1` to see the traceback and file an issue with the command and diagnostic. No data changes are made by failed read-only commands; check `status` after a failed write. |
| Process exit 130 | 130 | Ctrl-C / SIGINT. | Retry when ready. Partial writes follow the engine transaction rules; verify with `status`/`show`. |

## doctor check failures

| Check | What a failure means / fix |
| --- | --- |
| `python` FAIL | Python older than 3.11. Use `/Users/harsha/.local/bin/python3.12 -m memengine.cli ...`. |
| `core_modules` FAIL | The worktree is incomplete or not on `sys.path`. Run from the worktree root or set `PYTHONPATH` to it. |
| `workspace_config` FAIL | `workspace.json` is corrupt/inconsistent. Inspect or re-init a disposable workspace; never hand-edit an active workspace. |
| `storage` FAIL | `private/` is missing, a symlink, not a directory, or has group/other permissions/ownership mismatch. On a workspace that should be discarded, re-init fresh; otherwise restore ownership and `chmod 700 private`. |
| `storage_writable` FAIL | The workspace parent path is not writable by you, so `init` cannot create the workspace. Choose a directory you own. |
| `schema` FAIL | The SQLite store lacks expected engine tables or cannot be opened read-only. If you have a verified backup, restore it into a fresh workspace; for disposable workspaces, re-init. Do not hand-edit the database. |
| `background_processing` WARNING | Pending processing: run a command that settles the worker or inspect via MCP `squirrel_job`. Failed jobs: inspect the error and resubmit corrected content. No daemon exists or is needed. |
| `hybrid_embeddings` FAIL | `SQUIRREL_HYBRID=1` is set but local Ollama or the pinned `nomic-embed-text` model is unavailable. Unset `SQUIRREL_HYBRID` and use default lexical search, or start local Ollama with the pinned model. No hosted provider is used or permitted. |
| `ollama` NOT CONFIGURED / FAIL | Only informational unless hybrid is enabled: local Ollama is absent or lacks the pinned model. Lexical search and all CLI/MCP workflows work without it. |

## MCP bridge issues

- **`mcp-bridge` fails with exit 3 "workspace is in use..."** — Another Squirrel
  process (often a previous agent session) holds the workspace. End it or use a
  different workspace.
- **`mcp-bridge` fails with exit 4 "cannot delegate identity ..."** — The
  identity was not granted the requested permissions, or `--permissions`
  asks for more than granted. Run `grant <user> --permissions ...` as owner
  in a separate CLI invocation first (workspace must not be locked).
- **`mcp-bridge` fails with exit 2** — `--permissions` is missing `read` or has
  an invalid/duplicate permission name, or the user/identity is invalid.
- **Agent sees `-32002` Not initialized** — The client must send
  `initialize` and then the `notifications/initialized` notification before
  any other request; `ping` is allowed before initialization but other
  methods are not.
- **`-32602 Invalid tool arguments`** — All required schema fields are
  mandatory; include `"parent": null` explicitly for a new `squirrel_submit`,
  use exact JSON types, and pass no extra keys. `squirrel_readiness` needs
  `query` or `source`.
- **Stdout polluted / protocol parse errors** — Ensure nothing writes to the
  bridge's stdout. The launcher captures child-server stderr into a temp log
  and prints its own diagnostics to stderr only. If the MCP host merges child
  stderr into protocol stdin/stdout handling, configure it to keep streams
  separate.
- **Temporary `/private/tmp/sqm-*` directory left behind** — Only expected
  after `SIGKILL`/power loss. Confirm no bridge/server process is running for
  it, then remove the directory. Normal exit (stdin closed) removes it.
- **A CLI command fails with `workspace_busy` while an agent session is open**
  — That session's bridge is holding the lock. Use the MCP tools for memory
  operations during that session, or close the session before running CLI
  commands.
- **Agent cannot see a source you can see** — Check whether the source was
  restricted (`restrict` limits it to its original owner identity) or whether
  the agent identity lacks `read`. Hidden and missing sources look identical by
  design.

## Handoff and resume questions

- **`resume` lists many `unavailable_fields`** — Those fields were not
  supplied in the latest handoff; the CLI never invents them. Supply the
  relevant flags (or `--spec`) in the next `handoff`.
- **An old decision is not in `decisions`** — `resume` shows current claims
  only. Superseded claims from older handoff revisions appear under
  `stale_claims` when their assertion text is not restated at the head; the old
  handoff document itself remains readable with `show --source handoff
  --revision <old>`.
- **Repeat `handoff` reports `version` unchanged and `claims: []`** — The
  rendered document was identical to the current head, so the engine
  deduplicated it and all claims were reused (`reused_claims` equals the claim
  count). Modify at least one field to create a new revision.
- **`handoff` or `remember` says content was rejected by the engine** — The
  engine's text guard rejects empty/NUL content and strings that look like
  credentials. Remove secrets/newlines-as-NUL; memory text is for project
  facts, never real credentials.
- **`resume` says `handoff_unavailable`** — No handoff source is visible under
  that name (default `handoff`, or `--handoff-source`), or the handoff is
  restricted and you are not its original owner. `warnings` includes
  `handoff_not_found_or_not_authorized`.

## Delete, backup and restore issues

- **`delete` exits 2 asking for `--yes`** — Deletion is destructive and
  requires explicit confirmation: add `--yes`. No change was made.
- **`delete` exits 4 as `owner` on an older workspace** — Workspaces created
  before Shift 02 have an owner rights row without `delete`; `init` never
  rewrites existing rights. Run
  `grant owner --permissions read,submit,contribute,restrict,delete` (include
  all permissions the owner should keep).
- **`delete` exits 5 / `show` says unavailable after delete** — The source's
  tombstone cannot be read or reused. `remember --source <deleted-name>` exits
  `6`. Use a new source name, or restore a backup exported before deletion into
  a fresh workspace.
- **`export` exits 6** — The destination already exists (including a symlink);
  backups never overwrite. Pick a new path. It also exits `6` if the
  destination is a directory.
- **`export` exits 2** — The destination is inside the workspace directory, its
  parent directory does not exist, or the workspace selection is missing.
  Choose a path outside the workspace with an existing parent.
- **`export`/`verify`/`restore` and `workspace_busy`** — Stop any running
  `mcp-bridge` or other CLI process on that workspace first; the single
  workspace lock is required.
- **`verify` says `invalid_backup`** — The bundle is corrupt, truncated,
  tampered with, has an unexpected member/manifest, or its embedded SQLite
  store fails integrity/schema checks. Use another copy or re-export from a
  healthy workspace. Verification leaves the filesystem unchanged.
- **`restore` refuses the target** — Restore only writes into an absent or
  truly empty real directory (no symlink) outside any Git working tree. Use a
  fresh target, then run `status`/`doctor` on it. It never overwrites an
  existing workspace.
- **Bundle confidentiality** — Export bundles are full, unencrypted
  owner-level copies (all memory, rights/grants, audit metadata) and are
  written mode `0600`. Keep them outside Git and restrict who can read them;
  remove disposable bundles when no longer needed.

## Permission recovery

If `owner` rights were revoked (`grant owner --permissions none`), run
`grant owner --permissions read,submit,contribute,restrict,delete` from the
local owner shell. `init` will **not** restore an existing owner rights row
(that would defeat revocation); `grant` is the recovery path. If `private/` or
`workspace.json` was deleted, re-run `init --project <same> --task <same>
--policy <same> --workspace <same>`; this creates an empty store and re-seeds
owner rights only when the store was recreated.

## Cleanup

There is no background daemon or scheduled task to stop, and workspaces cannot
be closed/deleted as a whole by the CLI. Use `delete --source NAME --yes` to
remove individual sources (the name stays a tombstone); export a backup first
if you might need the data again. Remove a disposable workspace with `rm -rf`
on its directory (verify the path first; the workspace root contains only
`workspace.json` and `private/`). Demos clean up their
`/private/tmp/squirrel-*` directories unless `--keep` is passed. Local wheel
build/install scratch directories under `/tmp` or your temp directory can be
removed the same way.
