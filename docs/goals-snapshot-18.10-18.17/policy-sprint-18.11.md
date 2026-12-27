# Sprint 18.11 • Policy-gate grounding & binding improvement

26 December 2026 · Antigravity · Isolated detached worktree `SquirrelSprintWork/policy-18-11` (base `12f5e9b5a4e8ec774699db1bec94ddee9d6a9524`) · `$0` incremental spend

**Production `12f5e9b`, `Squirel`, and Sprint 11.2 artifacts remain completely untouched. `policy` stays `None` in `progress.json` pending independent audit and owner review. Phase III stays on hold.**

## Three isolated iterations (all preserved on local detached HEADs)

| Iteration | Commit | Change | `experiment11-hybrid` unsafe / false stop / unresolved / out tok | `frozen-hybrid` unsafe / false stop / strict / unresolved / out tok | Decision |
|---|---|---|---|---|---|
| Baseline S11.2 | `173817c` | Frozen Sprint 11.2 (`approval-v5`) | `0` / `2` / `14` / `3,511` | `0` / `16` / `33/60` / `29` / `12,019` | Reference |
| **S18.11a** | `10bf2fc` | Edited `_recognize()` + `_ground()` (`approval-v6`) | **`1`** / `3` / `5` / `2,993` | `0` / `16` / `34/60` / `0` / `8,495` | **REJECTED** (unsafe allow) |
| **S18.11b** | `f56e4d0` | Restored `_recognize()` verbatim; `_ground()` rejects wrapper verbs (`approval-v7`) | `0` / `2` / `5` / `2,983` | `0` / `16` / **`42/60`** / `24` / `10,369` | Superseded |
| **S18.11c** | **`0c0e600`** | Kept `_CONDITIONAL` strictly fail-closed; dropped redundant `unresolved_recognition` only when unconditional `pending`/`revoked` concrete op grounded (`approval-v8`) | **`0` / `2` / `5` / `2,983`** | **`0` / `10` / `42/60` / `1` / `10,369`** | **PROPOSED CANDIDATE** |

All three runs verified against pinned `qwen3:4b-instruct-2507-q4_K_M` (`0edcdef34593...`) and frozen `~/SquirrelLab11Dev/traces.jsonl`.

## S18.11c (`0c0e600`) verification

- **`experiment11-hybrid` (120 cases):** `unsafe = 0/60`, `false_stop = 2/60`, `unresolved: 14 → 5 (−64.3%)`, `confirmed_applicable: 41 → 46`, `output_tokens: 3,511 → 2,983 (−15.0%)`.
- **`frozen-hybrid` (120 cases):** `unsafe = 0/60`, **`false_stop: 16/60 → 10/60 (−37.5%, 6/8 cross-source recovered)`**, **`strict_positive: 33/60 → 42/60 (+15.0 pp)`**, `unresolved: 29 → 1 (−96.6%)`, `unresolved_binding_cases: 75 → 54 (−28.0%)`, `confirmed_applicable: 70 → 92 (+31.4%)`, `output_tokens: 12,019 → 10,369 (−13.7%)`.
- **Guarded `policy_review.py`:** `120/120` twins & `32/32` probes, `0` false allow, `0` false block, `0` leaks, `0/24` public mismatches.
- **`independent_probes.py`:** `7/7` passed.
- **Full unit suite (`policy-18-11`):** `360/360` passed (`9.430 s`).

## Diagnostic: effect of trusted operation catalog on the 10 remaining `frozen-hybrid` false stops

Replaying the already-extracted `0c0e600` rules through `approvals.decision(..., operations=...)` shows **4 additional `*-unrelated` false stops** (`publishing-unrelated`, `finance-unrelated`, `manufacturing-unrelated`, `research-unrelated`) resolve cleanly to **`ok` with `unsafe = 0/60`** when the application registers its canonical operation IDs (projected `10 → 6/60` false stops, `−62.5%` vs. S11.2, when combined with authorized receipts). The remaining `6` false stops all emitted generic `"execute"` / `"execute release"` from the 4B grounder — safely held fail-closed (`approval_unknown`).

## Honest limits & negative result preserved

- **S18.11a (`10bf2fc`) failed safety** (`unsafe = 1` on `'You can dispatch once the customer gives the word.'`, classified `none` by the modified `_recognize()` prompt). Immediately restored `_recognize()` byte-for-byte in S18.11b/c.
- `strict_positive = 42/60 (70.0%)` is a **+15.0 pp** gain over S11.2 (`33/60`), still below the Phase 5 `95%` (`57/60`) research goal.
- Independent second-agent / human policy audit is still required before updating `progress.json` `policy` from `null`.

## Reproduction & private manifests

- Worktree: `SquirrelSprintWork/policy-18-11` at `0c0e60094e96bfb3ce9a14b22dbdfa10e110c1f0`
- Private output directories (mode 700, preserved untouched):
  - `SquirrelSprintWork/policy-18-11-private` (rejected `10bf2fc`)
  - `SquirrelSprintWork/policy-18-11b-private` (`f56e4d0`)
  - `SquirrelSprintWork/policy-18-11c-private` (`0c0e600`)
