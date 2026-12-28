# Run one Squirrel server for two local MCP hosts

Use a trusted single-user machine. One process owns the workspace. Each configured profile gets a private Unix socket and an in-memory service grant. No TCP port or hosted model is needed. The command line contains profile names and permissions, never grant tokens.

## Start from this checkout

Use Python 3.12. Run from the Sprint 25 tree. The following creates a **new** disposable workspace. Keep the printed paths for both hosts.

```sh
cd /Users/harsha/Harsha/Code/squirrel/SquirrelSprintWork/sprint25
BASE=$(mktemp -d /tmp/sq22.XXXXXXXX)
WS="$BASE/work"
RUN="$BASE/run"
printf 'Workspace %s\nRuntime %s\n' "$WS" "$RUN"
rtk python3.12 -m memengine.cli --workspace "$WS" init --project handoff
rtk python3.12 -m memengine.cli --workspace "$WS" grant codex --permissions read,submit
rtk python3.12 -m memengine.cli --workspace "$WS" grant antigravity --permissions read
rtk python3.12 -m memengine.cli --workspace "$WS" serve --runtime "$RUN" \
  --client codex:read,submit --client antigravity:read
```

Wait for a JSON line with ready true and two clients. Keep this foreground process running. The workspace and runtime must be separate and outside Git. The runtime directory must be new. Prefer a short path on macOS. For durable use, put the workspace in a private persistent directory outside Git and keep the transient runtime separate.

## Connect the hosts

Configure one stdio server per host. Substitute the actual absolute Python path, checkout working directory and printed runtime. Use the host's own configuration format. This example shows the process launch fields for Codex.

```json
{
  "command": "/Users/harsha/.local/bin/python3.12",
  "cwd": "/Users/harsha/Harsha/Code/squirrel/SquirrelSprintWork/sprint25",
  "args": ["-m", "memengine.cli", "connect", "--runtime", "/tmp/REPLACE/run", "--user", "codex"]
}
```

For Antigravity change the last argument to `antigravity`. For hosts without a working-directory setting, install the local wheel as described in [packaging](PACKAGING.md) and use the absolute installed `squirrel` executable with arguments starting at `connect`. Avoid the dedicated `squirrel-mcp` launcher for this configuration. That launcher opens its own exclusive service. Keep stdout dedicated to MCP JSON-RPC.

The writer can call `squirrel_submit` with a stable lowercase key, source, null parent for creation and UTF-8 content. Check the returned revision and job status. The reader can use `squirrel_search` to discover evidence and `squirrel_inspect` to check a revision. Read-only Squirrel access does not prevent the receiver from editing an independently authorized project checkout.

## Limits and recovery

- These profiles scope operations on each connection. The runtime directory is the trust boundary. A process with the same OS account and arbitrary filesystem access can select any published profile. Only publish permissions appropriate for that trust group. Keep owner administration outside MCP. Two clients choosing the same profile share its grant.
- Stop the foreground server with Ctrl-C or SIGTERM before running owner CLI operations like backup or changing grants. Existing one-shot commands still need the exclusive workspace lock. Restart with the same workspace and a new or cleaned runtime, then restart each bridge. A stale bridge cannot follow a new server.
- After an abrupt crash choose a fresh runtime path. Never overwrite an existing runtime or remove its contents blindly. A second server cannot take the lock while the first is active.
- To verify locally from the tree run `rtk python3.12 -B -m unittest tests.test_shared22 -v` and `rtk python3.12 -B tools/check_shared_install.py`. The latter builds and installs a disposable wheel offline. Both checks use real processes and temporary data. Neither starts an actual IDE or transfers a real transcript.
