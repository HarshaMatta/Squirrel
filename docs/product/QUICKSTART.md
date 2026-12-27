# Quickstart

This walkthrough was executed end to end on 2026-12-27 at 15:36 EST from the
worktree root using Python 3.12 on a disposable workspace under the system
temporary directory. Output excerpts below are from that run; revision ids
follow the engine's normal digest behavior and vary with the generated content
and timestamps, while the workspace id is deterministic for the same scope.

## Requirements

- Run from the worktree root (or set `PYTHONPATH` to it):
  `/Users/harsha/Harsha/Code/squirrel/SquirrelSprintWork/opencode-product-shift-02`.
  An installed wheel also provides the `squirrel` and `squirrel-mcp` console
  scripts; see [PACKAGING.md](PACKAGING.md).
- Python 3.12 (`/Users/harsha/.local/bin/python3.12`; 3.11+ is accepted, 3.12
  is the reference).
- No install step, no daemon, no network, no API keys, no additional packages.
- The workspace directory must be **outside any Git working tree** and must be
  a real directory you own (the engine refuses storage inside a checkout and
  refuses symlinked roots). `/private/tmp/...` and `~/.squirrel/workspaces/...`
  are fine.

## 1. Pick a disposable workspace

Use `SQUIRREL_WORKSPACE` (or pass `--workspace DIR` on every command):

```sh
cd /Users/harsha/Harsha/Code/squirrel/SquirrelSprintWork/opencode-product-shift-02
export SQUIRREL_WORKSPACE="$(mktemp -d)/ws"
```

`init` is the only command that falls back to a default location
(`~/.squirrel/workspaces/<project>`) when neither the flag nor the environment
variable is set. Every other command requires one of them.

## 2. Check the environment before initializing (read-only)

```sh
python3.12 -m memengine.cli doctor
```

```
PASS            python: Python 3.12
PASS            core_modules: memengine.v2 modules import successfully
NOT CONFIGURED  workspace_config: no workspace initialized at .../ws
                -> Run init --project NAME --workspace DIR.
NOT CONFIGURED  storage: workspace has not been initialized
NOT CONFIGURED  schema: no readable initialized workspace to inspect
NOT CONFIGURED  background_processing: no initialized workspace; no daemon is required by this CLI
NOT CONFIGURED  hybrid_embeddings: experimental hybrid embeddings are opt-in and disabled; lexical search works without them
                -> Set SQUIRREL_HYBRID=1 only after verifying local Ollama in doctor.
PASS            ollama: local Ollama has nomic-embed-text:latest with the pinned digest
PASS            cli_entry: module entry point is running: python3.12 -m memengine.cli
PASS            mcp: stdio MCP bridge available via 'mcp-bridge' (11 tools)
healthy: true
```

`doctor` does not create files. `NOT CONFIGURED` is not a failure; only `FAIL`
makes the command exit `1`. (The `ollama` check only reads local Ollama
configuration/status; when Ollama is absent it reports `NOT CONFIGURED` and is
not required.)

## 3. Initialize and record project memory

```sh
python3.12 -m memengine.cli init --project invoice_demo
python3.12 -m memengine.cli status
python3.12 -m memengine.cli remember --source requirements \
  "Invoice currency values must be integer cents. Duplicate invoice identifiers must be rejected."
```

```
workspace initialized: 3727f0243eaf7130 (project invoice_demo, task main, policy team)
next: python3.12 -m memengine.cli --workspace .../ws status
workspace: invoice_demo (3727f0243eaf7130) task=main policy=team as owner
storage: sqlite (private)
retrieval: default=lexical mode=strong hybrid=off (opt-in)
visible: sources=0 pending_jobs=0 failed_jobs=0
readiness: ready
recorded source 'requirements' revision leehiejpmgadejjoioejmdcfeanfecip (version 1, processing complete)
```

Update the same source with `--replace` (it uses the exact current head
revision under the hood):

```sh
python3.12 -m memengine.cli remember --source requirements --replace \
  "Invoice currency values use integer cents. Duplicate invoice identifiers are rejected. Fractional cents are rejected."
```

```
recorded source 'requirements' revision jacnhpmeibdmefigipgommddminpooil (version 2, processing complete)
```

Restarting the command later with the same source name and no `--replace`
conflicts (`exit 6`) rather than silently overwriting. See
[CLI_REFERENCE.md](CLI_REFERENCE.md#remember).

## 4. Search and inspect

```sh
python3.12 -m memengine.cli search "integer cents"
python3.12 -m memengine.cli show --source requirements
```

```
search status: context (strategy lexical, mode strong)
1. requirements @ jacnhpmeibdmefigipgommddminpooil [source, current]
   Invoice currency values use integer cents. Duplicate invoice identifiers are rejected. Fractional cents are rejected.
source 'requirements' revision jacnhpmeibdmefigipgommddminpooil [current, complete] latest=jacnhpmeibdmefigipgommddminpooil
Invoice currency values use integer cents. Duplicate invoice identifiers are rejected. Fractional cents are rejected.
```

Only the current revision is returned by strong search. Older revisions remain
readable by revision id via `show --revision` and are marked `stale`.

## 5. Write a handoff and resume it in a fresh process

```sh
python3.12 -m memengine.cli handoff \
  --title "Invoice totals" \
  --objective "Implement deterministic invoice total calculation." \
  --completed "Requirements recorded." \
  --outstanding "Implement totals in integer cents." \
  --decision "Use integer cents for all currency values." \
  --evidence "requirements current revision" \
  --constraint "Publication requires owner approval." \
  --next "Implement integer-cent totals and add tests."
python3.12 -m memengine.cli resume
```

```
recorded handoff 'handoff' revision ohogmkhhimpaeddmkegicppjkcihamin (version 1, claims 8, reused 0)
note: handoff claims are attributed agent reports, not independently verified.
workspace invoice_demo (3727f0243eaf7130) as owner
handoff: handoff revision ohogmkhhimpaeddmkegicppjkcihamin (version 1, processing complete)
title: Invoice totals
objective: Implement deterministic invoice total calculation.
decisions:
  - Use integer cents for all currency values.
completed:
  - Requirements recorded.
outstanding:
  - Implement totals in integer cents.
constraints:
  - Publication requires owner approval.
evidence:
  - requirements current revision
next action: Implement integer-cent totals and add tests.
unavailable fields: description, implementation_files, defects, failed_approaches, verification_commands, test_results, required_approvals, source_revisions, uncertainties
note: agent-reported state; not independently verified.
```

Each command is a separate OS process; the resumed state comes from the
workspace database, not in-memory state. Fields that were not supplied are
listed under `unavailable fields`, never invented.

## 6. Add a teammate identity and enforce boundaries

```sh
python3.12 -m memengine.cli grant teammate --permissions read
python3.12 -m memengine.cli resume --as teammate

# Restrict a source to its original owner identity
python3.12 -m memengine.cli restrict --source requirements

# The teammate can still work with shared memory...
python3.12 -m memengine.cli search "integer cents" --as teammate
# ...but cannot read the restricted source ...
python3.12 -m memengine.cli show --source requirements --as teammate
# ...and cannot write.
python3.12 -m memengine.cli remember --as teammate --source teammate_note \
  "Teammate attempts to write without permission."
```

```
identity 'teammate' permissions: read
restricted source 'requirements' (version 3); visible only to the source's original owner identity
error: show: resource not found or not accessible          # exit 5
error: identity 'teammate' is not authorized for permissions: read, submit   # exit 4
```

`resume --as teammate` after the grant returns the same handoff as the owner.
After `restrict`, `search --as teammate "integer cents"` returns only the
`handoff` items (the `requirements` source is hidden) and
`status --as teammate` reports `sources=1` while the owner sees `sources=2`.
A hidden source and a missing source produce the same error/result so
restricted names and content do not leak.

## 7. Delete a source, back up and restore

Shift 02 adds destructive source deletion, whole-workspace backups and
verified restore. Back up **before** deleting anything:

```sh
python3.12 -m memengine.cli export "$(dirname "$SQUIRREL_WORKSPACE")/backup.sqbackup"
python3.12 -m memengine.cli verify "$(dirname "$SQUIRREL_WORKSPACE")/backup.sqbackup"

# Deletion is destructive and requires explicit --yes.
python3.12 -m memengine.cli delete --source requirements --yes
python3.12 -m memengine.cli show --source requirements          # exit 5
python3.12 -m memengine.cli status                              # sources=1 (handoff only)

# Restore the pre-deletion backup into a *fresh* workspace.
python3.12 -m memengine.cli --workspace "$(dirname "$SQUIRREL_WORKSPACE")/restored" \
  restore "$(dirname "$SQUIRREL_WORKSPACE")/backup.sqbackup"
python3.12 -m memengine.cli --workspace "$(dirname "$SQUIRREL_WORKSPACE")/restored" \
  show --source requirements
```

```
exported workspace backup to .../backup.sqbackup (sha256 3437ad3a..., 12266 bytes)
note: full owner-level backup; unencrypted; keep it owner-only
backup valid: invoice_demo (3727f0243eaf7130, squirrel.backup.v1)
sqlite: ok; files: service.sqlite, workspace.json
deleted source 'requirements' (version 4, retained_dependencies=false); source name remains a tombstone
error: show: resource not found or not accessible          # exit 5
visible: sources=1 pending_jobs=0 failed_jobs=0
restored workspace invoice_demo (3727f0243eaf7130) to .../restored
source 'requirements' revision jacnhpmeibdmefigipgommddminpooil [current, complete] latest=jacnhpmeibdmefigipgommddminpooil
Invoice currency values use integer cents. Duplicate invoice identifiers are rejected. Fractional cents are rejected.
```

A deleted source name stays a tombstone: `remember --source requirements ...`
without `--replace` now exits `6` (`conflict`) until you use a new name or
restore a backup. `restore` refuses the existing non-empty original workspace
(exit `3`); it never overwrites a workspace. Export bundles are full,
unencrypted owner-only copies (mode `0600`) — keep them outside Git. See
[LIFECYCLE_AND_BACKUP.md](LIFECYCLE_AND_BACKUP.md) for bundle format,
`--retain`, legacy-workspace owner `delete` provisioning and safety rules.

## 8. Inspect health again and clean up

```sh
python3.12 -m memengine.cli doctor
```

```
PASS            workspace_config: initialized project 'invoice_demo' (workspace 3727f0243eaf7130)
PASS            storage: private SQLite storage directory is present and owner-only
PASS            schema: expected engine tables are present (schema compatible)
PASS            background_processing: no pending or failed jobs; no persistent daemon is required
NOT CONFIGURED  hybrid_embeddings: ... (opt-in and disabled)
PASS            ollama: local Ollama has nomic-embed-text:latest with the pinned digest
healthy: true
```

Remove the disposable workspaces and backup (deleting a source leaves a
tombstone; whole-workspace cleanup is still `rm -rf` on the disposable root):

```sh
rm -rf "$(dirname "$SQUIRREL_WORKSPACE")"
```

## Machine-readable output

Add `--json` to any command except `mcp-bridge` to get exactly one JSON object
on stdout. Errors become JSON on stdout too (with the same exit code):

```sh
python3.12 -m memengine.cli status --json
python3.12 -m memengine.cli search "integer cents" --json
python3.12 -m memengine.cli remember --source requirements "different" --json   # exit 6
```

```json
{
  "command": "remember",
  "error": {
    "code": "conflict",
    "message": "submit: conflict (stale revision or duplicate key)"
  },
  "ok": false
}
```

## Connect an agent over MCP (after the steps above, bridge stopped)

```sh
python3.12 -m memengine.cli grant agent --permissions read,submit,contribute
python3.12 -m memengine.cli --workspace "$SQUIRREL_WORKSPACE" mcp-bridge \
  --as agent --permissions read,submit,contribute
```

The bridge speaks JSON-RPC 2.0 over stdin/stdout (the existing
`memengine.v2.mcp` adapter) and exits when stdin closes. It must not share a
workspace with another running Squirrel process. See
[AGENT_CONNECTIVITY.md](AGENT_CONNECTIVITY.md) for a client configuration
example, the 11-tool catalog and permission behavior.

## Next reads

- Every option and output field: [CLI_REFERENCE.md](CLI_REFERENCE.md)
- Delete, backup, verify, restore and status count API: [LIFECYCLE_AND_BACKUP.md](LIFECYCLE_AND_BACKUP.md)
- Local wheel install and console scripts: [PACKAGING.md](PACKAGING.md)
- Automated demos: [HANDOFF_DEMO.md](HANDOFF_DEMO.md)
- Errors: [TROUBLESHOOTING.md](TROUBLESHOOTING.md)
