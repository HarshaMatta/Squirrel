# Squirrel Product Documentation

For concurrent agents see [the shared server quickstart](SHARED_SERVER.md). The original single-client launcher still takes an exclusive workspace lock.

This directory documents the local developer product built in Shift 01 and
extended in Shift 02 on top of the existing V2 memory engine. The product
surface is a Python CLI (module entry point `python3.12 -m memengine.cli` or
installed console scripts `squirrel` / `squirrel-mcp`), two synthetic
demonstrations, the existing MCP stdio bridge launched through that CLI, source
lifecycle commands, owner-level backup/verify/restore, and a public status
counts API.

Squirrel stores project memory in a **local, owner-only workspace** and lets
separate processes (sender, receiver, verifier, teammate, or an MCP agent)
record, scope, search, hand off and resume that memory with explicit identity
and permission boundaries. Nothing in this build uses the network, hosted
inference, a daemon, or paid services.

## Read in this order

| Document | What it answers |
| --- | --- |
| [QUICKSTART.md](QUICKSTART.md) | A verified walkthrough on a disposable workspace. |
| [CLI_REFERENCE.md](CLI_REFERENCE.md) | Every command, option, permission, exit code and JSON field. |
| [LIFECYCLE_AND_BACKUP.md](LIFECYCLE_AND_BACKUP.md) | `delete`, `export`/`backup`, `verify`, `restore`, bundle format and `Service.visibility_counts`. |
| [PACKAGING.md](PACKAGING.md) | Console scripts, offline wheel/sdist builds and local installs. |
| [HANDOFF_DEMO.md](HANDOFF_DEMO.md) | How to run and read the cross-process handoff and project-memory demos. |
| [AGENT_CONNECTIVITY.md](AGENT_CONNECTIVITY.md) | How an MCP-capable agent connects through `mcp-bridge`, tools and limits. |
| [TROUBLESHOOTING.md](TROUBLESHOOTING.md) | Error codes, likely causes and fixes. |
| [ARCHITECTURE_INVENTORY.md](ARCHITECTURE_INVENTORY.md) | What existing engine pieces the product reuses and what was added. |
| [BASELINE_VERIFICATION.md](BASELINE_VERIFICATION.md) | Baseline and final commands, counts and coverage (Shifts 01 and 02). |
| [READINESS.md](READINESS.md) | What is ready, for whom, with known limitations and next steps. |

Shift-level records (timestamps, commits, limitations, decisions requested):

- Shift 01: [`SHIFT_01_REPORT.md`](../../SHIFT_01_REPORT.md),
  [`SHIFT_01_PROGRESS.md`](../../SHIFT_01_PROGRESS.md),
  [`SHIFT_01_STATE.json`](../../SHIFT_01_STATE.json)
- Shift 02: [`SHIFT_02_REPORT.md`](../../SHIFT_02_REPORT.md),
  [`SHIFT_02_PROGRESS.md`](../../SHIFT_02_PROGRESS.md),
  [`SHIFT_02_STATE.json`](../../SHIFT_02_STATE.json)

## The one-paragraph version

```sh
# from the worktree root, with Python 3.12 on PATH
export SQUIRREL_WORKSPACE="$(mktemp -d)/ws"
python3.12 -m memengine.cli init --project demo
python3.12 -m memengine.cli remember --source notes "Invoice currency uses integer cents."
python3.12 -m memengine.cli handoff --objective "Ship integer-cent totals." --next "Add tests."
python3.12 -m memengine.cli resume
python3.12 -m memengine.cli export /tmp/demo-backup.sqbackup
python3.12 -m memengine.cli verify /tmp/demo-backup.sqbackup
# after deleting a source with `delete --source notes --yes`, restore the
# bundle into a fresh workspace:
# python3.12 -m memengine.cli --workspace /tmp/demo-restored restore /tmp/demo-backup.sqbackup
rm -rf "$(dirname "$SQUIRREL_WORKSPACE")" /tmp/demo-backup.sqbackup
```

## Scope and honesty

- The CLI is an **adapter** over `memengine.v2.service.Service`, the existing
  authorization, ingestion, retrieval and MCP modules. No second memory engine,
  database, retrieval algorithm or embedding provider was added.
- Shift 02 adds only an additive read-only engine API
  (`Service.visibility_counts`), the CLI/backup adapter code, a stdlib PEP 517
  packaging backend, tests and docs. Retrieval/ranking behavior is unchanged.
- Both demonstrations are **scripted, deterministic and synthetic**. The
  project-memory demo does not use an LLM; it applies a prepared patch and
  records observed `unittest` output honestly as agent-reported evidence.
- Identity permissions in the CLI are application-level checks enforced by the
  engine for each process, backed by filesystem ownership of the workspace.
  They are not OS-user isolation; see [READINESS.md](READINESS.md).
- Backup bundles are full, unencrypted owner-level copies with mode `0600`;
  keep them owner-only and outside Git. Restore only writes into a fresh/empty
  target outside Git.
- Only one process can hold a workspace open at a time (an existing engine
  file lock). See [TROUBLESHOOTING.md](TROUBLESHOOTING.md#error-codes-and-fixes).
