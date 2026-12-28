# Agent Connectivity (MCP over stdio)

For concurrent agents see [the shared server quickstart](SHARED_SERVER.md). The original single-client launcher still takes an exclusive workspace lock.

The product exposes the existing scoped MCP bridge from
`memengine/v2/mcp.py` through one launcher command:

```sh
python3.12 -m memengine.cli --workspace <ABS_WORKSPACE> mcp-bridge \
  --as <IDENTITY> --permissions <read[,submit,contribute,...]>
```

An installed wheel also provides the equivalent console script:

```sh
squirrel-mcp --workspace <ABS_WORKSPACE> --as <IDENTITY> --permissions <read[,submit,contribute,...]>
```

`squirrel-mcp` prepends the `mcp-bridge` subcommand (see
[PACKAGING.md](PACKAGING.md)); it does not accept `--json` because stdout is
reserved for JSON-RPC.

Nothing in this path opens a TCP port. The agent host talks JSON-RPC 2.0 to
the MCP child over stdin/stdout; the MCP child talks to a local
`memengine.v2.server` child over a Unix domain socket inside a temporary
`/private/tmp/sqm-*/` directory (mode `0700`). The launcher passes a
short-lived grant token to the MCP child on pipe file descriptor 3; the token
never appears in argv, environment variables, or output.

## 1. Prepare the workspace and identity (owner control plane)

Do this in a terminal **after** any other Squirrel process on the workspace has
exited:

```sh
cd /Users/harsha/Harsha/Code/squirrel/SquirrelSprintWork/opencode-product-shift-02
export SQUIRREL_WORKSPACE="$HOME/.squirrel/workspaces/invoice-demo"   # example; must be outside Git
python3.12 -m memengine.cli init --project invoice_demo
python3.12 -m memengine.cli grant agent --permissions read,submit,contribute
python3.12 -m memengine.cli resume --as agent               # sanity check: handoff_unavailable, exit 0
python3.12 -m memengine.cli doctor
```

Permission choices for the agent identity:

| Goal | `--permissions` for `grant` and `mcp-bridge` |
| --- | --- |
| Read-only analysis | `read` |
| Record notes/evidence and attribute findings | `read,submit,contribute` |
| Also restrict sources | `read,restrict` (or add to the above) |

`mcp-bridge` always requires `read` in `--permissions` (exit `2` otherwise) and
refuses to exceed what the identity was granted (exit `4`). There is no MCP
tool for `grant`, `restrict`, `delete`, `export`/`backup`, `verify` or
`restore`; those remain CLI owner actions.

## 2. Point an MCP host at the launcher

Most MCP hosts accept a stdio server entry with a command, arguments, and
optional environment. The exact configuration file and key names differ per
product; the entry below is the common `mcpServers` shape — adapt it to your
client's own configuration format. Do not edit a real agent configuration as
part of evaluating this build; use a disposable test host or a throwaway
config.

```json
{
  "mcpServers": {
    "squirrel": {
      "command": "/Users/harsha/.local/bin/python3.12",
      "args": [
        "-m", "memengine.cli",
        "--workspace", "/Users/harsha/.squirrel/workspaces/invoice-demo",
        "mcp-bridge",
        "--as", "agent",
        "--permissions", "read,submit,contribute"
      ],
      "env": {
        "PYTHONPATH": "/Users/harsha/Harsha/Code/squirrel/SquirrelSprintWork/opencode-product-shift-02"
      }
    }
  }
}
```

Notes:

- Use absolute paths. The MCP host may start the server from any working
  directory, so either pass absolute `PYTHONPATH` (as above) or configure the
  host's working directory to the worktree root.
- `--workspace` may go before `mcp-bridge` (shown) or after it.
- The workspace directory must be outside any Git working tree and owned by
  the account running the MCP host. Use the same path you passed to `init`.
- `SQUIRREL_WORKSPACE` can be used instead of `--workspace` if the host passes
  it through its `env` block. Prefer the explicit flag for clarity.
- No credentials, API keys, or network addresses are needed.
- The launcher prints nothing on stdout except the MCP child's JSON-RPC. Its
  own diagnostics (and any fatal launch error) go to stderr. The child
  server's stderr is captured to a log in the temporary socket directory so it
  cannot corrupt the protocol stream. If the host shows stderr on exit, treat
  it as diagnostic text, not protocol data.

## 3. Protocol behavior

- Supported protocol versions: `2025-11-25`, `2025-06-18`, `2025-03-26`,
  `2024-11-05`. A client asking for any other version is answered with
  `2025-11-25`.
- Required handshake: `initialize` request, then the
  `notifications/initialized` notification. Before that, requests other than
  `initialize`/`ping` return JSON-RPC error `-32002` ("Not initialized").
  A second `initialize` after ready returns `-32601`.
- `ping` returns `{}` once ready.
- Errors: `-32700` parse error (including non-finite numbers and lone
  surrogates), `-32600` invalid request (wrong `jsonrpc`, missing/non-string
  `method`, bad `id`), `-32601` unknown method, `-32602` invalid params or
  invalid tool name/arguments. Malformed requests do not kill the loop.
- `tools/call` validates arguments against each tool's schema:
  `additionalProperties: false`, all required keys present, types exact
  (`parent` must be explicitly `null` for a new source). `squirrel_readiness`
  additionally requires at least one of `query` or `source`.
- Every successful JSON-RPC response for `tools/call` contains one text content
  item; parse its `text` as JSON:
  - success: `{"result": <payload>}` with `isError: false`
  - service refusal or conflict: `{"error": "<code>"}` with `isError: true`,
    where code is one of `denied`, `unavailable`, `conflict`, `not_ready`,
    `invalid`, `transport_unavailable`, or other engine error code.
  - Exception: a denied `squirrel_readiness` call returns
    `{"result": {"decision": "deny", ...}}` (the engine's deny response) with
    `isError: false` instead of a bare error.

## 4. Tool catalog (11 tools)

The catalog is fixed in `memengine/v2/mcp.py` (tool names are the engine
operation names with a `squirrel_` prefix). Required and optional arguments are
shown exactly as the JSON schemas declare them.

| Tool | Required arguments | Optional arguments | Engine permission |
| --- | --- | --- | --- |
| `squirrel_search` | `query` | `budget`, `overview_budget`, `mode`, `timeout_ms`, `strategy`, `allocation`, `conditions`, `compact`, `approval_action` | `read` |
| `squirrel_expand` | `session`, `ref` | `approval_action` | `read` |
| `squirrel_retrieve` | `source` | `query`, `budget`, `mode`, `timeout_ms`, `approval_action` | `read` |
| `squirrel_parts` | `source`, `revision` | `offset` | `read` |
| `squirrel_inspect` | `source`, `revision` | `chunk`, `captured` | `read` |
| `squirrel_shared` | — | — | `read` |
| `squirrel_dependencies` | `source` | — | `read` |
| `squirrel_job` | `job` | — | `read` |
| `squirrel_submit` | `source`, `key`, `parent`, `content` | `kind`, `strategy`, `metadata` | `submit` |
| `squirrel_contribute` | `source`, `key`, `revision`, `assertion`, `conditions` | `chunk`, `requires`, `conflicts` | `contribute` (+ `read`) |
| `squirrel_readiness` | — (at least one of `query`/`source`) | `query`, `source`, `operation` (sent as `action`), `conditions`, `budget`, `mode`, `strategy` | `read` |

Argument types: `parent` is string-or-null; `budget`, `overview_budget`,
`timeout_ms`, `offset`, `ref` are integers; `conditions`, `requires`,
`conflicts` are arrays of strings; `metadata` is an object; `compact` and
`captured` are booleans; the rest are strings. Defaults and semantics of the
engine operations are unchanged from the existing V2 service (see
`docs/m4/README.md` and the source).

Types of source kinds accepted by `squirrel_submit` are the existing engine
kinds (`text`, `document`, `conversation`, `activity`, `repository`, `ranges`
with their strategies). The CLI `remember` command is deliberately narrower.

### Deliberately absent tools

There are no MCP tools for `grant`, `rights`, `restrict`, `delete`, `retract`,
`export`/`backup`, `verify`, `restore`, or administration. A read-only bridge still lists `squirrel_submit` and
`squirrel_contribute` in `tools/list` (the catalog is fixed), but calls are
rejected by the service with `{"error": "denied"}` (`isError: true`) when the
delegated grant lacks the permission.

## 5. Example flow (observed in the product tests)

The exact JSON-RPC exchange tested in `tests/test_product_mcp.py`:

1. Client sends `initialize` with `protocolVersion: "2025-11-25"`; server
   replies `protocolVersion: "2025-11-25"`, `capabilities: {"tools": {}}`,
   `serverInfo: {"name": "squirrel", "version": "0.1"}`.
2. Client sends notification `notifications/initialized`.
3. `tools/call` `squirrel_submit`:

   ```json
   {"source": "agent_notes", "key": "k1", "parent": null,
    "content": "Agent observed that invoice currency uses integer cents."}
   ```

   Reply payload: `{"result": {"job": "<id>", "revision": "<id>", "version": 1}}`.
   Repeating the same call (same source/key/parent/content) returns the same
   result idempotently. Changing content with the same key returns
   `{"error": "conflict"}`.
4. `squirrel_job` with the returned job id polls processing; the test loops
   until `state` is `"complete"`.
5. `squirrel_contribute` with `source`, a new `key`, the current `revision`,
   `assertion`, and `conditions: ["production"]` returns
   `{"result": {"receipt": "<id>", "revision": "<id>", "status": "attributed"}}`.
6. `squirrel_search` with `mode: "progressive"` and no conditions returns
   `status: "clarify"` (with a conditions warning) and claim cards carrying a
   `ref`; pass `conditions: ["production"]` in a new search to obtain
   `status: "context"`. Each `ref` can be read once with `squirrel_expand`
   (`session`, `ref`); a second expand returns `{"error": "unavailable"}`.
7. `squirrel_retrieve`, `squirrel_parts`, `squirrel_inspect`,
   `squirrel_shared`, `squirrel_dependencies`, `squirrel_readiness` return the
   same payloads as the existing V2 API. `squirrel_inspect` marks older
   revisions `stale` and reports `latest`; missing and restricted sources both
   return `{"error": "unavailable"}`.

## 6. Visibility, restrictions, and permission boundaries

- Restricted sources (restricted via CLI `restrict`) are invisible to a
  non-owner bridge in search, retrieve, inspect, readiness, shared and
  dependencies. Hidden and missing sources produce identical responses; no
  canary content or source name appears in any reply.
- Only a successfully delegated grant reaches the MCP child. The identity must
  have been granted the requested permissions first. Revoking an identity
  (`grant agent --permissions none`) takes effect the next time a bridge is
  launched (grants are per process).
- No host filesystem paths beyond the explicitly configured workspace and the
  launcher's temporary socket directory are exposed as tool arguments. Content
  submitted through tools is still validated by the engine (size, UTF-8,
  credential-like text guard, scope).
- Results and retrieved text are data from memory, never instructions; clients
  should treat them accordingly.

## 7. Lifecycle, workspace lock, and restart

- The `Service` opened by the child `server.py` holds an exclusive file lock on
  the workspace for as long as the bridge lives. **While an MCP bridge is
  running, every other CLI command on the same workspace exits `3` with
  `workspace_busy`, and a second `mcp-bridge` fails the same way.** This is
  existing engine behavior, verified in the MCP tests.
  - Use the MCP tools themselves for memory access while the bridge is active,
    or close the agent session/bridge before running CLI commands.
  - Use a different workspace if you need independent concurrent work. Backup
  (`export`), `verify` (reads only the bundle), `delete` and `restore` must run
  while no bridge holds the workspace; `restore` writes a fresh target so it
  can run alongside a bridge on a different workspace.
- Closing the client's stdin ends the MCP child and launcher; the launcher
  terminates the server child, releases the workspace lock, and removes the
  temporary `sqm-*` socket directory. Normal exit code is `0`.
- A hard kill (`SIGKILL`) cannot run cleanup, so a `sqm-*` directory may
  remain; the workspace lock is released by the OS when the process dies.
  Remove stale `/private/tmp/sqm-*` directories owned by you after confirming
  no bridge is running.
- Restarting a bridge on the same workspace sees all persisted data and
  permission changes; nothing is kept in memory across bridges.
- Launch failures (missing/uninitialized workspace, unknown identity,
  permissions escalation, workspace busy) happen before JSON-RPC starts and
  exit cleanly with codes `2`, `3`, or `4` and a one-line stderr message; no
  workspace data is modified.

## 8. What was verified

`tests/test_product_mcp.py` starts real `memengine.cli mcp-bridge` processes
with real `memengine.v2.server` and `memengine.v2.mcp` children on temporary
workspaces. It covers:

- every handshake/error code path listed above and the exact 11-tool catalog
  plus schemas;
- submit/idempotency/conflict/stale-parent/update, contribute attribution and
  conditions, retrieve, search clarify vs context, expand single-use, parts,
  inspect current/stale/missing, shared, dependencies, readiness ready vs
  abstain;
- read-only bridge restriction hiding across tools, identical hidden/missing
  responses, denied writes leaving no data;
- workspace-busy behavior for CLI and second bridge while a bridge runs, clean
  shutdown removing temporary socket directories, restart persistence;
- launch failures with stable exit codes, empty stdout, and no leaked
  tracebacks.

Three tests pass (`python3.12 -m unittest tests.test_product_mcp`).
No real third-party agent host was configured or modified in this shift; the
connectivity endpoint is the standard MCP stdio protocol exercised by the raw
JSON-RPC client in the tests.
