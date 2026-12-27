# Readiness Assessment

Date: 2026-12-27 (EST). Scope: local developer product built on the unified
research candidate `814e55d6fd506b6f36779b9febd0fe68856eafc2`.

## Verdict

**Ready for a local, single-OS-user developer pilot on non-sensitive or
disposable data, subject to Harsha's approval.** Not ready for multi-user,
hosted, untrusted-network, or sensitive-data use without the changes listed
under "What blocks broader use". This is a readiness judgment based on the
evidence below, not a promotion decision — only Harsha approves phase
transitions or publication.

## Requirement checklist

| Requirement | State | Evidence |
| --- | --- | --- |
| One developer CLI over the existing engine | Done | `memengine/cli.py`; commands `init`, `status`, `remember`, `search`, `show`, `handoff`, `resume`, `grant`, `restrict`, `doctor`, `mcp-bridge`. `docs/product/CLI_REFERENCE.md`. |
| Reuse `memengine/v2`, no second memory implementation | Done | `ARCHITECTURE_INVENTORY.md`; no engine files modified; all writes/reads go through `Service.call` except owner provisioning (`set_rights`), read-only diagnostics, and documented `status` visibility counts. |
| Preserve provenance, permissions, defaults | Done | Every operation delegates a short-lived grant and revokes it; authorship is `user`/`agent: squirrel-cli`; restricted sources limited to original owner; strategies/defaults unchanged and experimental hybrid remains opt-in; `tests/test_product_cli.py` boundaries tests. |
| Cross-process handoff demo | Done | `python3.12 -m tools.handoff_demo`: 32/32 checks, 33 fresh CLI processes, 6 stages, 1.45 s. |
| Practical project-memory demo | Done | `python3.12 -m tools.project_memory_demo`: 22/22 checks, 22 fresh CLI processes, runnable real `unittest` evidence, 0.99 s. |
| Regression and integration tests | Done | `python3.12 -m unittest`: **416 tests OK** in 31.6 s (388 pre-existing + 28 new: 22 CLI, 3 MCP end-to-end, 3 demo). |
| MCP connectivity verified | Done at protocol/process level | `tests/test_product_mcp.py` launches real `mcp-bridge` + `server.py` + Unix socket + `mcp.py`, covers handshake, errors, 11 tools, permissions, restrictions, restart. No real third-party agent host configured (forbidden by shift constraints). |
| Documentation | Done | `docs/product/*` (this folder) + `SHIFT_01_REPORT.md`; quickstart commands executed on a fresh workspace. |
| Accurate checkpoints | Done | `SHIFT_01_PROGRESS.md`, `SHIFT_01_STATE.json` updated during the shift with real timestamps and actual results. |
| Zero spend / local-only | Done | No package installs, no model downloads, no hosted inference, no external providers, no listeners, no daemons; tests scrub `SQUIRREL_*` env. `doctor` only probes local loopback Ollama using existing engine config. |
| Isolation constraints | Done | Work on branch `opencode/product-shift-01` in worktree `SquirrelSprintWork/opencode-product-shift-01`, local commits only; no push/merge/rebase; base checkout and `Squirrel_Goals_v1/` untouched; no private/sealed/holdout/credentials paths accessed. |

## What is solid

1. **Engine reuse without duplication.** The CLI is 1,944 lines of adapter and
   docs/tests; the existing engine, ingestion, retrieval, authorization,
   server and MCP modules are unchanged. Verified by test suite parity (all 388
   pre-existing tests pass unchanged).
2. **Permission model enforced per process.** Each runtime operation obtains a
   scoped grant for `--as USER`, calls `Service.call`, and revokes it. Read-only,
   submit-only and revoked identities behave as expected; denied writes leave no
   data; permission escalation in `mcp-bridge` is refused; assignment of
   `restrict` is tied to the source's original owner, not the acting identity.
3. **Non-leakage of restricted content.** Hidden and missing sources return
   identical responses in CLI and MCP paths; canary tests cover search, show,
   retrieve, inspect, readiness, shared, status counts and resume.
4. **Real cross-process persistence.** All demos and tests use fresh CLI
   subprocesses for each step; data survives process exit; `mcp-bridge` restart
   sees persisted state.
5. **Honest handoff semantics.** Missing fields are reported as unavailable,
   stale claims are separated from current claims, restated fields are not
   mislabeled stale, attribution is always `attributed` (never "verified"), and
   identical repeats are idempotent.
6. **Clean failure behavior.** Stable exit codes; `--json` emits one object
   including errors; no tracebacks on expected failures; child server stderr
   captured so MCP stdout stays pure JSON-RPC; temporary socket directories
   removed on normal shutdown; demos clean up.
7. **Operating diagnostics.** Read-only `doctor` distinguishes
   PASS/WARNING/FAIL/NOT CONFIGURED/NOT APPLICABLE with remediation strings and
   never modifies or creates files; `status` is read-only and reports readiness
   warnings.

## Known limitations and risks

| Area | Limitation | Impact / mitigation |
| --- | --- | --- |
| Concurrency | The existing `Service` holds an exclusive workspace flock per process. While an `mcp-bridge` (for example an active agent session) is running, other CLI commands on that workspace exit `3` (`workspace_busy`), and a second bridge also fails. | Single-writer-at-a-time workflow. Use MCP tools during an agent session or separate workspaces. This is engine behavior, not introduced here; documented and tested. Fixing it requires engine-level work outside this shift's scope. |
| Security boundary | Workspace access control is filesystem ownership (mode 0700) plus application-level identities. The OS user who owns the store can read or modify it and can run `grant`. Data at rest is not encrypted. | Suitable for one developer/account on a trusted machine. Not suitable for multiple mutually untrusted OS users or secrets; do not store credentials (the engine text guard rejects some credential-like strings but is not a DLP system). |
| Owner control authentication | `init`/`grant` authenticate only by ability to run the CLI as the OS owner. There is no separate admin password or audit UI. | Acceptable for a local developer tool; note for future multi-user or remote designs. |
| `status` internals | Visible source/job counts call the engine's internal `_auth`/`_visible` helpers and read `sqlite_master` under a short-lived read grant rather than a public API operation. | Documented explicitly in `CLI_REFERENCE.md` and `ARCHITECTURE_INVENTORY.md`. It exposes counts only, performs no writes or direct content reads, and stays within the existing `Service` instance. A future engine API could remove this coupling. |
| Lifecycle / delete / export | No delete, retract, export, backup, restore or workspace migration commands. Cleanup of a disposable workspace is `rm -rf`. | Data retention grows monotonically within a workspace. Deleting a source requires future approved work; `restrict` only narrows visibility. |
| Packaging | Entry point is `python3.12 -m memengine.cli` from the checkout; no console script, packaged wheel, or install docs. | Fine for developer pilot. Packaging/publication is outside shift constraints and requires approval. |
| MCP host coverage | Verified with a raw JSON-RPC test client, not with any specific commercial agent host. MCP catalog is fixed (11 tools); write tools remain listed for read-only bridges and are denied by the service. | Standard MCP stdio protocol is exercised including error codes. Real-host configuration was out of scope; docs provide the generic stdio entry. Per-grant tool filtering would require changes to the existing MCP module (not done to avoid modifying engine code). |
| MCP workspace lock | A long-lived agent session keeps the workspace locked, blocking side-by-side CLI use. `SIGKILL` can leave a `/private/tmp/sqm-*` directory behind (lock is released by the OS). | Documented in `AGENT_CONNECTIVITY.md` and `TROUBLESHOOTING.md`; cleanup instructions provided. |
| Syntax of handoff | `resume` reconstructs fields from claim assertion prefixes; non-handoff claims in the handoff source go to `other_claims`; stale detection suppresses old copies whose exact assertion text is restated at the head. | Deterministic and tested, but the format is a product convention rather than a versioned machine schema beyond the `- schema: squirrel.handoff.v1` document header. Changing prefixes later needs parser migration. |
| Retrieval quality | No retrieval-quality evaluation or tuning was done; defaults are the engine's existing lexical/adjusted behavior. `--source` filtering is post-retrieval and `--limit` slices returned items, so filtering may return fewer than requested even when matches exist deeper in the engine result. | Documented honestly. Not a regression or optimization claim. |
| Budgets | Very small budgets (observed around <=100) may yield an `insufficient_budget` warning or a validation error (exit 2); budget semantics are the engine's. | Use ~1,000+ for normal searches; errors are surfaced, not hidden. |
| Experimental features | Hybrid embeddings, decomposition and fusion remain opt-in and disabled; local Ollama is optional and not required. `doctor` reports its status. | Lexical workflows are fully local and dependency-free. |
| Input coverage | CLI `remember` supports only `text`/`document`. Other ingestion kinds are reachable through MCP tools (`squirrel_submit`), not the CLI. File/text max 65,536 bytes; handoff lists max 64 items and 128 claims. | Limits are validated with clear exit-2 errors and documented. |
| Python/runtime | Reference Python 3.12.12; 3.11–3.14 accepted by code path but only 3.12 was the shift reference. System `python3` is 3.14.5 and the repo `.venv` is 3.14; tests use stdlib `unittest`. | Always invoke `python3.12` as documented. Python 3.10 or older is rejected by `doctor`. |
| Test coverage scope | 28 new product tests use synthetic data and temp workspaces; no long-duration/soak, fuzzing, crash-recovery or multi-host tests. | Adequate for a pilot; add soak/fault-injection before broader deployment. |

## What blocks broader use

1. **Multi-user/hosted operation:** needs OS- or transport-level authentication,
   per-user data-at-rest protection/encryption, concurrent access support (or a
   documented single-service broker replacing the flock model), and a network
   security review. None of these are in scope for a local stdio product.
2. **Sensitive/production data:** needs a threat model for the workspace as a
   whole (same-OS-user access is full access), backup/export/retention tooling,
   and explicit policy for what may be stored.
3. **Packaging/distribution:** a console entry point, versioned packaging, and
   release/license decisions.
4. **Agent-host validation:** one or more real MCP host smoke tests (using
   disposable configs) once the owner approves touching agent configurations.
5. **Product lifecycle commands:** delete/export/backup and (optionally)
   unrestrict, plus a stable handoff schema contract if third-party tools will
   produce handoffs.

## Recommended next steps (for owner decision, in order)

1. **Pilot review (Harsha):** run `QUICKSTART.md` and both demos from the
   worktree; review `SHIFT_01_REPORT.md` and decide whether to accept the
   product layer for the pilot.
2. **If accepted as-is:** decide whether to merge the branch locally (owner
   action; no merge/push was performed in this shift) and keep documentation
   under `docs/product/`.
3. **Next engineering slice (requires new authorization):** add lifecycle
   commands (delete/export/backup) through existing service operations, add a
   public visibility-count API to remove `status` internal coupling, add a
   console entry point/packaging, and test with a disposable real MCP host
   configuration.
4. **Before any hosted or multi-user use:** separate security design and
   approval; do not treat this pilot as satisfying that gate.

## Evidence index

- Architecture and reuse map: `docs/product/ARCHITECTURE_INVENTORY.md`
- Commands and outputs: `docs/product/BASELINE_VERIFICATION.md`
- Step-by-step run: `docs/product/QUICKSTART.md`
- Test files: `tests/product_helpers.py`, `tests/test_product_cli.py`,
  `tests/test_product_mcp.py`, `tests/test_product_demos.py`
- Demos: `tools/handoff_demo.py`, `tools/project_memory_demo.py`
- Shift record: `SHIFT_01_REPORT.md`, `SHIFT_01_PROGRESS.md`,
  `SHIFT_01_STATE.json`
