# Readiness Assessment

Date: 2026-12-27 (EST). Scope: local developer product built on the unified
research candidate `814e55d6fd506b6f36779b9febd0fe68856eafc2`, extended in
Shift 02 on top of the Shift 01 close commit `5ae4da9`.

## Verdict

**Ready for a local, single-OS-user developer pilot on non-sensitive or
disposable data, subject to Harsha's approval.** Shift 02 closes the main
lifecycle, backup, status-API and local-packaging gaps from Shift 01. It is
still **not** ready for multi-user, hosted, untrusted-network, or
sensitive-data use without the changes listed under "What blocks broader use".
This is a readiness judgment based on the evidence below, not a promotion
decision — only Harsha approves phase transitions or publication.

## Requirement checklist

| Requirement | State | Evidence |
| --- | --- | --- |
| One developer CLI over the existing engine | Done | `memengine/cli.py`; commands `init`, `status`, `remember`, `search`, `show`, `handoff`, `resume`, `grant`, `restrict`, `delete`, `export`/`backup`, `verify`, `restore`, `doctor`, `mcp-bridge`. `docs/product/CLI_REFERENCE.md`. |
| Reuse `memengine/v2`, no second memory implementation | Done | `ARCHITECTURE_INVENTORY.md`; all memory operations go through `Service.call`; Shift 02 adds only the additive read-only `Service.visibility_counts` method and shared `STORE_TABLES` constant in `service.py`. No retrieval/ranking/ingestion/MCP engine changes. |
| Preserve provenance, permissions, defaults | Done | Every runtime operation delegates a short-lived grant and revokes it; authorship is `user`/`agent: squirrel-cli`; restricted sources limited to original owner; delete requires `read`+`delete` and `--yes`; strategies/defaults unchanged and experimental hybrid remains opt-in; `tests/test_product_cli.py`, `tests/test_product_lifecycle.py`, `tests/test_product_status_api.py`. |
| Source lifecycle and recovery | Done | `delete --source NAME --yes [--retain]` calls engine `delete`, leaves a tombstone and removes derivatives; `export`/`backup` writes a `squirrel.backup.v1` ZIP (mode `0600`, SQLite backup API, SHA-256/size manifest); `verify` validates without a workspace; `restore` writes only into an absent/empty target outside Git and validates via the real `Service`. `tests/test_product_lifecycle.py` (6 tests), `LIFECYCLE_AND_BACKUP.md`. |
| Public visibility-count API | Done | `Service.visibility_counts(token)` is auth-checked (`read`), read-only, returns counts only (no names/content) and store schema state; `status` uses it instead of internal `_auth`/`_visible`/`sqlite_master`. Direct engine tests in `tests/test_product_status_api.py` (3 tests). |
| Local packaging and console entry points | Done | Dependency-free stdlib PEP 517 backend `tools/squirrel_build.py`; `pyproject.toml` adds `squirrel` and `squirrel-mcp` console scripts; offline wheel build, metadata/`RECORD` validation, `--target` install and real console-script runs; sdist completeness and wheel rebuild from sdist. `tests/test_product_packaging.py` (2 tests), `PACKAGING.md`. No publication. |
| Cross-process handoff demo | Done | `python3.12 -m tools.handoff_demo`: 32/32 checks, 33 fresh CLI processes, 6 stages. |
| Practical project-memory demo | Done | `python3.12 -m tools.project_memory_demo`: 22/22 checks, 22 fresh CLI processes, runnable real `unittest` evidence. |
| Regression and integration tests | Done | `python3.12 -m unittest`: **427 tests OK** (388 pre-existing + 39 product: 22 CLI, 3 MCP end-to-end, 3 demo, 3 status API, 6 lifecycle, 2 packaging). |
| MCP connectivity verified | Done at protocol/process level | `tests/test_product_mcp.py` launches real `mcp-bridge` + `server.py` + Unix socket + `mcp.py`, covers handshake, errors, 11 tools, permissions, restrictions, restart. No real third-party agent host configured (not authorized by shift constraints). |
| Documentation | Done | `docs/product/*` (updated for Shift 02) + `SHIFT_01_REPORT.md` + `SHIFT_02_REPORT.md`; quickstart commands re-executed on a fresh workspace including lifecycle/backup/restore. |
| Accurate checkpoints | Done | `SHIFT_01_PROGRESS.md`/`.json` and `SHIFT_02_PROGRESS.md`/`SHIFT_02_STATE.json` with real timestamps and observed results. |
| Zero spend / local-only | Done | No hosted inference, model downloads, external providers, listeners, daemons/schedulers, package publication, or real agent config edits. Packaging tests run pip with `--no-index --no-deps --no-build-isolation --no-cache-dir` in temporary directories. `doctor` only probes local loopback Ollama using existing engine config. |
| Isolation constraints | Done | Shift 02 works in branch `opencode/product-shift-02` in worktree `SquirrelSprintWork/opencode-product-shift-02` from `5ae4da9`, local commits only; no push/merge/rebase/force; base checkout, Shift 01 worktree and `Squirrel_Goals_v1/` untouched; no private/sealed/holdout/credentials paths accessed. |

## What is solid

1. **Engine reuse without duplication.** The CLI and backup module are adapters
   over the existing engine, ingestion, retrieval, authorization, server and MCP
   modules. The only engine file changed in Shift 01/02 is
   `memengine/v2/service.py` (`visibility_counts` + `STORE_TABLES` in Shift 02,
   additive). Verified by test suite parity (all 388 pre-existing tests pass
   unchanged).
2. **Permission model enforced per process.** Each runtime operation obtains a
   scoped grant for `--as USER`, calls `Service.call`, and revokes it. Read-only,
   submit-only, delete-authorized and revoked identities behave as expected;
   denied writes and deletions leave no data change; permission escalation in
   `mcp-bridge` is refused; `restrict` is tied to the source's original owner,
   while `delete` is an action permission.
3. **Non-leakage of restricted content.** Hidden and missing sources return
   identical responses in CLI and MCP paths; canary tests cover search, show,
   retrieve, inspect, readiness, shared, status counts and resume. Status counts
   expose only numeric counts visible to the requesting identity.
4. **Real cross-process persistence.** All demos and tests use fresh CLI
   subprocesses for each step; data survives process exit; `mcp-bridge` restart
   and backup restore see persisted state.
5. **Honest handoff semantics.** Missing fields are reported as unavailable,
   stale claims are separated from current claims, restated fields are not
   mislabeled stale, attribution is always `attributed` (never "verified"), and
   identical repeats are idempotent.
6. **Clean failure behavior.** Stable exit codes; `--json` emits one object
   including errors; no tracebacks on expected failures; corrupted/tampered
   backup bundles are rejected without touching any target; restore cleans up
   partial files/directories on failure (including interrupts); child server
   stderr captured so MCP stdout stays pure JSON-RPC; temporary socket
   directories removed on normal shutdown; demos clean up.
7. **Operating diagnostics and lifecycle.** Read-only `doctor` distinguishes
   PASS/WARNING/FAIL/NOT CONFIGURED/NOT APPLICABLE with remediation strings and
   never modifies or creates files; `status` is read-only via the engine API and
   reports readiness warnings; `export`/`verify`/`restore` give an owner a
   verified backup and conservative recovery path; `delete` is explicit,
   confirmed and tombstoned.
8. **Validated local packaging.** The wheel contains every engine module and
   two working console scripts; `squirrel` and `squirrel-mcp` run from an
   isolated `--target` install; the sdist is complete and rebuilds a valid wheel
   offline with no third-party build dependencies.

## Known limitations and risks

| Area | Limitation | Impact / mitigation |
| --- | --- | --- |
| Concurrency | The existing `Service` holds an exclusive workspace flock per process. While an `mcp-bridge` (for example an active agent session) is running, other CLI commands on that workspace exit `3` (`workspace_busy`), and a second bridge also fails. | Single-writer-at-a-time workflow. Use MCP tools during an agent session or separate workspaces. This also prevents `export`/`restore` while a bridge holds the workspace. Fixing it requires engine-level work outside this shift's scope. |
| Security boundary | Workspace access control is filesystem ownership (mode 0700) plus application-level identities. The OS user who owns the store can read or modify it and can run `grant`. Data at rest is not encrypted, and backup bundles are **full, unencrypted** copies (mode `0600`) of memory, rights/grants and audit metadata. | Suitable for one developer/account on a trusted machine. Not suitable for multiple mutually untrusted OS users or secrets; do not store credentials (the engine text guard rejects some credential-like strings but is not a DLP system). Keep backup bundles owner-only and outside Git; delete disposable bundles. |
| Owner control authentication | `init`/`grant` authenticate only by ability to run the CLI as the OS owner. There is no separate admin password or audit UI. | Acceptable for a local developer tool; note for future multi-user or remote designs. |
| Deletion semantics | `delete` is irreversible inside a workspace and leaves a tombstone (`deleted=1`); the source name cannot be reused (`remember` exits 6) and there is no `undelete`/`unrestrict`. Only a backup exported before deletion recovers content, and restore writes into a new/empty workspace rather than overwriting the original. | Intentional, documented in `LIFECYCLE_AND_BACKUP.md`; export a backup before destructive cleanup. Existing Shift 01 workspaces need `grant owner --permissions read,submit,contribute,restrict,delete` before owner deletion works. |
| Backup/restore scope | Whole owner workspace only; no selective export, incremental/deduplicated/encrypted backup, key management, remote upload, or in-place restore. `restore` requires an absent/empty real target outside Git. | Covers single-user recovery and migration to a fresh workspace. Multi-user/offsite/encrypted backup needs a separate design. Bundle validation is strict and fail-closed (fixed three-member ZIP, SHA-256/size, workspace identity, SQLite integrity/schema checks). |
| `status` / `doctor` internals | `status` now uses the public `Service.visibility_counts` API. `doctor` still inspects workspace config and uses read-only `mode=ro` SQLite queries for diagnostics; backup validation also opens the extracted SQLite copy read-only. | Read-only diagnostics only; all memory writes/reads and authorization run through the engine API. No direct database substitution for service calls. |
| Packaging | Local, dependency-free wheel/sdist build and `--target` install verified; no publication, signing, license selection, or version bump (metadata version `0.0.1`, CLI reported version `0.1`). The reference Python 3.12 lacks setuptools and `python3.12 -m venv` fails ensurepip here, so install validation used `pip install --target` rather than a venv. | Fine for sharing a local wheel or running console scripts with `PYTHONPATH=<target>`. Publication/distribution decisions remain with the owner. |
| MCP host coverage | Verified with a raw JSON-RPC test client, not with any specific commercial agent host. MCP catalog is fixed (11 tools); write tools remain listed for read-only bridges and are denied by the service; there are no MCP tools for delete/export/restore. | Standard MCP stdio protocol is exercised including error codes. Real-host configuration was out of scope; docs provide the generic stdio entry and the `squirrel-mcp` console-script option. Per-grant tool filtering would require changes to the existing MCP module (not done). |
| MCP workspace lock | A long-lived agent session keeps the workspace locked, blocking side-by-side CLI use (including backup/delete/restore). `SIGKILL` can leave a `/private/tmp/sqm-*` directory behind (lock is released by the OS). | Documented in `AGENT_CONNECTIVITY.md` and `TROUBLESHOOTING.md`; cleanup instructions provided. |
| Syntax of handoff | `resume` reconstructs fields from claim assertion prefixes; non-handoff claims in the handoff source go to `other_claims`; stale detection suppresses old copies whose exact assertion text is restated at the head. | Deterministic and tested, but the format is a product convention rather than a versioned machine schema beyond the `- schema: squirrel.handoff.v1` document header. Changing prefixes later needs parser migration. |
| Retrieval quality | No retrieval-quality evaluation or tuning was done; defaults are the engine's existing lexical/adjusted behavior. `--source` filtering is post-retrieval and `--limit` slices returned items, so filtering may return fewer than requested even when matches exist deeper in the engine result. | Documented honestly. Not a regression or optimization claim. |
| Budgets | Very small budgets (observed around <=100) may yield an `insufficient_budget` warning or a validation error (exit 2); budget semantics are the engine's. | Use ~1,000+ for normal searches; errors are surfaced, not hidden. |
| Experimental features | Hybrid embeddings, decomposition and fusion remain opt-in and disabled; local Ollama is optional and not required. `doctor` reports its status. | Lexical workflows are fully local and dependency-free. |
| Input coverage | CLI `remember` supports only `text`/`document`. Other ingestion kinds are reachable through MCP tools (`squirrel_submit`), not the CLI. File/text max 65,536 bytes; handoff lists max 64 items and 128 claims; backup manifest max 1 MiB and total uncompressed bundle max 2 GiB. | Limits are validated with clear exit-2 errors and documented. |
| Python/runtime | Reference Python 3.12.12; 3.11–3.14 accepted by code path but only 3.12 was the shift reference. System `python3` is 3.14.5 and the repo `.venv` is 3.14; tests use stdlib `unittest`. | Always invoke `python3.12` as documented. Python 3.10 or older is rejected by `doctor`. |
| Test coverage scope | 39 product tests use synthetic data and temp workspaces; no long-duration/soak, fuzzing, crash-recovery, or multi-host tests. Restore failure cleanup is tested for validation/target errors and engine start; power-loss atomicity beyond the temp-file/link approach is not fault-injection tested. | Adequate for a pilot; add soak/fault-injection before broader deployment. |

## What blocks broader use

1. **Multi-user/hosted operation:** needs OS- or transport-level authentication,
   per-user data-at-rest protection/encryption (including encrypted backups),
   concurrent access support (or a documented single-service broker replacing
   the flock model), and a network security review. None of these are in scope
   for a local stdio product.
2. **Sensitive/production data:** still needs a threat model for the workspace
   and backup bundles as a whole (same-OS-user access is full access) and an
   explicit policy for what may be stored. Backup/export/delete now exist, but
   bundles are unencrypted.
3. **Packaging/distribution:** release publication, signing, license selection,
   versioning policy, and CI/package-index decisions. Local build/install works;
   nothing was published.
4. **Agent-host validation:** one or more real MCP host smoke tests (using
   disposable configs) once the owner approves touching agent configurations.

## Recommended next steps (for owner decision, in order)

1. **Pilot review (Harsha):** run `QUICKSTART.md` and both demos from the
   worktree; review `SHIFT_01_REPORT.md` and `SHIFT_02_REPORT.md`, and decide
   whether to accept the Shift 02 additions for the local pilot.
2. **Merge decision (owner action, not performed):** decide whether to merge
   `opencode/product-shift-02` locally (and/or Shift 01) by your normal process.
   No merge, push, publication, or phase transition was performed here.
3. **Next engineering slice (requires explicit authorization):** disposable
   real MCP host smoke test (needs agent-config access approval); optional
   `undelete`/`unrestrict`; optional selective/encrypted backup design; optional
   packaging release workflow once licensing/versioning is decided.
4. **Before any hosted or multi-user use:** separate security design and
   approval; do not treat this pilot as satisfying that gate.

## Evidence index

- Architecture and reuse map: `docs/product/ARCHITECTURE_INVENTORY.md`
- Commands and outputs: `docs/product/BASELINE_VERIFICATION.md`
- Step-by-step run: `docs/product/QUICKSTART.md`
- Lifecycle/backup/status API: `docs/product/LIFECYCLE_AND_BACKUP.md`
- Packaging: `docs/product/PACKAGING.md`
- Test files: `tests/product_helpers.py`, `tests/test_product_cli.py`,
  `tests/test_product_mcp.py`, `tests/test_product_demos.py`,
  `tests/test_product_status_api.py`, `tests/test_product_lifecycle.py`,
  `tests/test_product_packaging.py`
- Demos: `tools/handoff_demo.py`, `tools/project_memory_demo.py`
- Shift records: `SHIFT_01_REPORT.md`, `SHIFT_01_PROGRESS.md`,
  `SHIFT_01_STATE.json`, `SHIFT_02_REPORT.md`, `SHIFT_02_PROGRESS.md`,
  `SHIFT_02_STATE.json`
