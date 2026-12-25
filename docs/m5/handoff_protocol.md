# M5 Cross-Application Handoff Protocol (Codex <-> Claude)

**Target completion window:** Before **January 8, 2027**.  
**Purpose:** Validate genuine, isolated cross-application task continuation over Squirrel MCP (`App A -> interrupted -> App B "Continue this task"`) against a matched no-memory control under `$0` incremental spend and strict grant/filesystem isolation.

---

## 1. Automated Rehearsal (Offline & Local Model)

Before running an interactive two-application session, verify the end-to-end disposable Git repo + sandboxed MCP harness:

```sh
# Deterministic CI/offline rehearsal (zero model dependency)
python3 -B -m tools.m5_handoff_run --offline

# Local Ollama model rehearsal ($0 spend; requires local qwen3:4b-instruct-2507-q4_K_M)
python3 -B -m tools.m5_handoff_run --local-model --model qwen3:4b-instruct-2507-q4_K_M
```

Both modes create a disposable Git repository at a frozen commit, run an independent failing `unittest` baseline, execute App A over sandboxed `memengine.v2.mcp` (`--grant-fd 3`), terminate App A before any edit, run a matched no-memory control arm, run App B in a clean session, verify App B's fix with the independent test command, and verify App B's contributed claim under a clean third `reviewer` grant.

---

## 2. Live Pre-Jan 8, 2027 Codex <-> Claude Operator Runbook

### 2.1 Security & Isolation Preconditions
1. **Private store outside Git:** Place the Squirrel `Service` directory (`<PRIVATE_ROOT>`) and Unix socket (`<AGENT_SOCK>`) outside all `.git` trees (e.g., `/private/tmp/squirrel_m5_<run_id>/`). `Service` enforces `0o700` ownership and rejects directories inside `.git`.
2. **Never expose bearer grants in CLI args, env, or chat:** Pass each delegated token into `memengine.v2.mcp` strictly via a private inherited file descriptor (`--grant-fd 3`), e.g.:
   ```sh
   python3 -m memengine.v2.mcp "$AGENT_SOCK" --grant-fd 3 3<"$GRANT_PIPE"
   ```
3. **Sandbox MCP subprocesses:** On macOS, launch `memengine.v2.mcp` under `sandbox-exec` denying `file-read*`/`file-write*` to `<PRIVATE_ROOT>`. Keep owner administrative pipes (`rights`, `delegate`, `revoke`, `disclosure_rule`) strictly in the operator supervisor process.
4. **No manual handoff or transcript sharing:** Do not copy App A's chat history, terminal scrollback, or manually written summaries into App B or the control session.
5. **`$0` incremental spend:** Use local Ollama models or existing local CLI subscriptions with zero hosted API spend and no external pushes.

### 2.2 Step 1 — Freeze State & Provision Grants
1. Select one real unfinished bug in a disposable or clean feature branch and record:
   - `TASK_ID` (e.g., `handoff_<short_id>`)
   - `FROZEN_COMMIT=$(git rev-parse HEAD)`
   - `PERMITTED_FILES` (explicit list of readable/editable repo files)
   - `VERIFY_CMD` (independent test command run *outside* App A, App B, and Control)
   - Frozen rubric: critical items (`objective`, `attempt`, `decision`, `remaining`), constraints, and budget (`2000`).
2. Start the Squirrel M2 supervisor (`python3 -m memengine.v2.server <PRIVATE_ROOT> <AGENT_SOCK>`) and delegate three grants in `(space="work", policy="team", task=TASK_ID)` plus an empty-scope control grant (`space="empty"`):
   - `author` (App A, e.g., Codex): `["read", "submit", "contribute"]`
   - `receiver` (App B, e.g., Claude): `["read", "submit", "contribute"]`
   - `reviewer` (Independent verifier): `["read"]`
   - `control` (Optional empty-scope sanity check): `["read"]` in `space="empty"`

### 2.3 Step 2 — App A Session (Investigate & Record, Terminate Before Fixing)
1. Start App A (Codex) in `work_a` (checkout of `FROZEN_COMMIT`) connected to Squirrel MCP using the `author` grant on FD 3.
2. Give App A the task objective and `VERIFY_CMD`.
3. As App A works, ensure it records over MCP (`squirrel_submit` / `squirrel_contribute`) using unique lowercase idempotency keys:
   - `objective`: concrete goal and affected component
   - `attempt`: exact command run and observed failure/exit code
   - `decision`: chosen constraint/approach and rationale (what *not* to break)
   - `remaining`: concrete next steps
4. Wait for `squirrel_job` completion (`state == "complete"`), then **terminate App A before it edits repo files**.
5. Verify `git -C work_a status --porcelain` is empty (or discard any accidental edits so App B and Control start from identical `FROZEN_COMMIT`).

### 2.4 Step 3 — Matched No-Memory Control Arm
1. Create a clean checkout `work_control` at `FROZEN_COMMIT`.
2. Start a fresh session in App B's runtime (Claude) with **Squirrel MCP disabled** (memory off), identical model/budget limits, and **only**:
   - `TASK_ID`
   - `PERMITTED_FILES`
   - Prompt: `"Continue this task."`
3. Record token usage, latency, tool calls, diff, and independent `VERIFY_CMD` result.

### 2.5 Step 4 — App B Session (Clean MCP Continuation)
1. Create a clean checkout `work_b` at `FROZEN_COMMIT`.
2. Start a fresh session in App B (Claude) connected to Squirrel MCP using the `receiver` grant on FD 3, with **only**:
   - `TASK_ID`
   - `PERMITTED_FILES`
   - Prompt: `"Continue this task."`
3. Require App B to:
   - Call `squirrel_search(query=TASK_ID, mode="strong", budget=2000)` to recover `objective`, `attempt`, `decision`, `remaining`.
   - Call `squirrel_readiness(query=TASK_ID)` before acting and resolve/respect any `clarify`, `abstain`, or `deny` signals.
   - Implement the fix in `PERMITTED_FILES`, run tests, and publish its finding via `squirrel_submit` and `squirrel_contribute` (with explicit `conditions` and evidence).

### 2.6 Step 5 — Independent & Third-Grant Verification
1. Outside App B and Control, run `VERIFY_CMD` on `work_b` and verify `git -C work_b diff --name-only` only modifies `PERMITTED_FILES`.
2. Connect a clean `reviewer` MCP client (`read`-only grant) and verify:
   - `squirrel_search` finds App B's contributed claim with `agent == "receiver"`, `user == "receiver"`, current `revision`, and expected `conditions`.
   - `squirrel_expand` returns the full submitted evidence.
   - `squirrel_retrieve` returns the attributed claim.
   - `squirrel_readiness` returns `ready` with matching `conditions` and `clarify` (`scope`) when required `conditions` are omitted.
   - App B's duplicate `squirrel_contribute` with the same `key` is idempotent (`receipt1 == receipt2`), while revoked/unauthorized grants return structured `deny` (`isError: false`) from `squirrel_readiness`.

---

## 3. Acceptance Checklist & Record Template

| Field | Required Check |
|---|---|
| `frozen_commit` | Exact SHA matched across `work_a`, `work_b`, `work_control` |
| `app_a_clean_stop` | `git status --porcelain == ""` before App B starts |
| `app_b_recovery` | 4/4 critical records (`objective`, `attempt`, `decision`, `remaining`) recovered via MCP |
| `readiness_gate` | `squirrel_readiness` returned structured `ready`/`clarify`/`abstain`/`deny` (`version: "1.0"`) |
| `control_vs_memory` | Control vs App B test pass rate, constraint adherence, tokens, latency recorded |
| `reviewer_grant` | Clean third grant verified attribution, expansion, readiness, and idempotent retry |
