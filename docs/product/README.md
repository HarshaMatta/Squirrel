# Squirrel Product Documentation

This directory documents the local developer product built in Shift 01 on top
of the existing V2 memory engine. The product surface is a single Python module
entry point (`python3.12 -m memengine.cli`), two synthetic demonstrations, and
the existing MCP stdio bridge launched through that CLI.

Squirrel stores project memory in a **local, owner-only workspace** and lets
separate processes (sender, receiver, verifier, teammate, or an MCP agent)
record, scope, search, hand off and resume that memory with explicit identity
and permission boundaries. Nothing in this build uses the network, hosted
inference, a daemon, or paid services.

## Read in this order

| Document | What it answers |
| --- | --- |
| [QUICKSTART.md](QUICKSTART.md) | A verified five-minute walkthrough on a disposable workspace. |
| [CLI_REFERENCE.md](CLI_REFERENCE.md) | Every command, option, permission, exit code and JSON field. |
| [HANDOFF_DEMO.md](HANDOFF_DEMO.md) | How to run and read the cross-process handoff and project-memory demos. |
| [AGENT_CONNECTIVITY.md](AGENT_CONNECTIVITY.md) | How an MCP-capable agent connects through `mcp-bridge`, tools and limits. |
| [TROUBLESHOOTING.md](TROUBLESHOOTING.md) | Error codes, likely causes and fixes. |
| [ARCHITECTURE_INVENTORY.md](ARCHITECTURE_INVENTORY.md) | What existing engine pieces the product reuses and what was added. |
| [BASELINE_VERIFICATION.md](BASELINE_VERIFICATION.md) | Baseline and final commands, counts and coverage. |
| [READINESS.md](READINESS.md) | What is ready, for whom, with known limitations and next steps. |

The shift-level record (timestamps, commits, limitations, decisions requested)
is [`SHIFT_01_REPORT.md`](../../SHIFT_01_REPORT.md) at the worktree root, with
durable checkpoints in
[`SHIFT_01_PROGRESS.md`](../../SHIFT_01_PROGRESS.md) and
[`SHIFT_01_STATE.json`](../../SHIFT_01_STATE.json).

## The one-paragraph version

```sh
# from the worktree root, with Python 3.12 on PATH
export SQUIRREL_WORKSPACE="$(mktemp -d)/ws"
python3.12 -m memengine.cli init --project demo
python3.12 -m memengine.cli remember --source notes "Invoice currency uses integer cents."
python3.12 -m memengine.cli handoff --objective "Ship integer-cent totals." --next "Add tests."
python3.12 -m memengine.cli resume
# in another process (after the first command has exited, or with no bridge running)
python3.12 -m memengine.cli resume --as owner
rm -rf "$(dirname "$SQUIRREL_WORKSPACE")"
```

## Scope and honesty

- The CLI is an **adapter** over `memengine.v2.service.Service`, the existing
  authorization, ingestion, retrieval and MCP modules. No second memory engine,
  database, retrieval algorithm or embedding provider was added.
- Both demonstrations are **scripted, deterministic and synthetic**. The
  project-memory demo does not use an LLM; it applies a prepared patch and
  records observed `unittest` output honestly as agent-reported evidence.
- Identity permissions in the CLI are application-level checks enforced by the
  engine for each process, backed by filesystem ownership of the workspace.
  They are not OS-user isolation; see [READINESS.md](READINESS.md).
- Only one process can hold a workspace open at a time (an existing engine
  file lock). See [TROUBLESHOOTING.md](TROUBLESHOOTING.md#error-codes-and-fixes).
