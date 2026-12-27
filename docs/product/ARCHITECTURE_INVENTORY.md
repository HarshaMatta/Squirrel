# Architecture Inventory

This document maps the existing Squirrel code that the product layer builds on.
The product layer is an adapter: it adds no second memory store, no second
authorization model, and no retrieval algorithm changes.

## Product-layer additions (new in Shift 01)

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
`memengine.cli`.

## Existing engine components reused

| Component | Role in the product layer |
| --- | --- |
| `memengine/v2/service.py` (`Service`) | SQLite-backed memory service. Owns schema, scope, rights/grants, source revisions, jobs, claims, audit, retrieval dispatch and worker. The CLI opens one `Service` per invocation, uses owner methods (`set_rights`) only for provisioning, and calls every memory operation through `Service.call(token, operation, ...)`. |
| `memengine/v2/service.py` authorization | `set_rights` stores an identity's permission set per `(space, task, policy)`. `delegate` mints a short-lived bearer token whose permissions must be a subset of current rights. `Service.call` checks both the grant actions and the current rights for the action (`read`, `submit`, `contribute`, `restrict`, `delete`). `revoke` marks the grant inactive. The CLI creates one in-memory grant per operation and revokes it in a `finally` block; tokens are never written to disk, argv, or output. |
| `memengine/v2/service.py` workspace safety | The storage root must be a real directory owned by the current uid with mode `0700`, must not be a symlink or inside a checked-out Git working tree, and is protected by a non-blocking `flock`. A workspace is single-process at a time. |
| `memengine/v2/service.py` `_submit` / `_contribute` | Ingestion submissions and attributed claims. Duplicate create conflicts; update requires the exact current head revision; identical content on the same parent is deduplicated by the engine; claims are inserted at an exact head revision and attributed to the submitting grant's `user` and `agent`. |
| `memengine/v2/ingestion.py` | Existing ingestion strategies. CLI `remember` exposes only `text` (`whole`) and `document` (`headings` default, `fixed`, `overlap`). `conversation`, `activity`, `repository`, and `ranges` remain available through the MCP bridge / service API, not the CLI. |
| `memengine/notes.py` | Existing `safe_key`, `text` (rejects empty, NUL, or credential-like content), and `encode`. CLI validation uses these guards rather than reimplementing them. |
| `memengine/v2/context.py` | Existing `search`, `retrieve`, `expand`, sessions, progressive vs strong consistency, condition clarification, freshness, and attribution. CLI passes arguments through and formats results; it does not re-rank or alter items. |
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
Every other command requires `--workspace DIR` or `SQUIRREL_WORKSPACE`.

Because `Service` refuses storage inside a Git working tree, initialize
workspaces outside the Squirrel checkout (for example under
`~/.squirrel/workspaces/` or `/private/tmp/...`).

## CLI process model

```text
python3.12 -m memengine.cli [--workspace DIR] [--json] COMMAND ...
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
delegated grant. `status` is read-only and resolves visible sources and job
states for the requested identity through the same `Service` visibility
helper (`_visible` after `_auth`) and a read-only table-name check; it does not
expose content or bypass the authorization check.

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
  provider.
- No modification to `Service`, `context`, `mcp`, `server`, ingestion, or scope
  modules.
- No direct database writes from the CLI: all writes go through `Service`.
  The read-only schema/job queries in `doctor` use a SQLite `mode=ro` URI.
- No package publication, daemon, scheduled task, public listener, or external
  inference provider.
