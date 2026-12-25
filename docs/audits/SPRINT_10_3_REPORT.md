# Sprint 10.3 Final Pre-Holdout Hardening Report

- **Date:** 2026-12-25
- **Repository:** `/Users/harsha/Harsha/Code/squirrel/SquirrelSprintWork/hardening-10.3`
- **Branch:** `feat/sprint-10.3-hardening` (based on `c962e04`, verified implementation HEAD `d51b75b`)
- **Audit Worktree:** `/Users/harsha/Harsha/Code/squirrel/SquirrelSprintWork/reviewer-10.2` (`audit/sprint-10.2` at `5d0e5e8`)
- **Models Used (local only, `$0` spend):** `nomic-embed-text:latest`, `qwen3:4b-instruct-2507-q4_K_M`

---

## 1. Executive Summary

Sprint 10.3 hardened approval extraction, uncertainty enforcement, M5 handoff gating, capture lifecycle visibility, and evaluation reproducibility ahead of Experiment 11 and the independent Sprint 10.2 holdout. On `d51b75b`, **343/343 unit and integration tests pass** (`-W error`), the frozen **120-case end-to-end approval challenge bank** records **0 unsafe grants, 0 unsafe executions, 0 false stops, and 0 unauthorized disclosures**, the **independent policy review** passes (**0 leaks, 120/120 twins, 32/32 probes**), **A12** achieves **48/48 grounded** on the 48-case dev comparison (vs. `A5` `32/48`, McNemar exact `p = 3.1e-05`) and **15/15 exact** on adversarial citation stress, and the **M5 local-model handoff rehearsal** demonstrates measured memory benefit (`memory_benefit=true`).

**Holdout Readiness Recommendation:** **Ready for the independent Sprint 10.2 holdout** (`eval_10_2.py --roles A12 --frozen-commit $(git rev-parse HEAD)`). For production approval extraction on natural-language prose, explicitly configure `approvals.Extractor("local_model", model="qwen3:4b-instruct-2507-q4_K_M")` rather than relying on the offline-compatible deterministic default.

---

## 2. Independently Reproduced Starting Defects

| Area | Reproduced Baseline Finding (`compare_extractors_dev.py`) |
| --- | --- |
| Default deterministic extraction on `unseen_30` soft-hedged bank | `10/30` exact match, `0.000` recall/precision, **`18/18` unsafe misses** (`0` false stops) |
| Hybrid cue-word cascade on `unseen_30` | `28/30` exact match, `0.900` recall (`0.889` blocked recall), **`2/18` unsafe misses** (`llm_calls=26`) |
| Local Qwen extraction on `unseen_30` | `30/30` exact match, `1.000` recall/precision, **`0/18` unsafe misses** (`llm_calls=30`) |
| Historical `dev_26` bank | `26/26` across deterministic, local model, and hybrid (`llm_calls=2`) |

---

## 3. Implementation Changes by Subsystem

- **P0.1 Production Approval Extraction (`memengine/v2/approvals.py`)**
  - Added versioned `approval-v2` extraction (`_production_rules` + `Extractor` class supporting `deterministic`, `local_model`, and `hybrid`).
  - Added `approval_extractions` SQLite metadata table tracking method, version, model identity, failure reason, token counts, and extraction latency.
  - Enforced loopback-only `_production_chat`, strict JSON schema + verbatim unique-quote validation, and `failed` status persistence on timeout/overflow/malformed output.
  - Prevented model output from reporting an authorizing (`approved`) state; model output can emit only `pending`, `revoked`, or `unknown`.
  - Preserved Ollama-free default operation (`Service` defaults to deterministic extraction).
- **P0.2 Consistent Uncertainty Enforcement (`approvals.py`, `context.py`, `guard.py`, `readiness.py`, `mcp.py`, `service.py`)**
  - Added `approvals.decision(...)` unifying `not_required`, `satisfied`, `pending`, `revoked`, `unknown`, and `failed` states across retrieval, readiness, `DeliveryGate`, `LocalClient`, and MCP tool calls.
  - Mapped `failed` → `approval_extraction_failed` and `unknown` → `approval_unknown` so extraction failures and uncertainty block only the affected operation rather than unrelated records.
  - Isolated readiness checks from unrelated queued background ingestion.
- **P0.3 End-to-End Adversarial Approval Bank (`tests/fixtures/approval_challenge_10_3.json`, `tools/approval_challenge_10_3.py`)**
  - Froze `120` development cases (`sha256: 0c747b56e4826cc0b64064eecee4ccfa9253fe5a71d9b6ccbf1c26b631a79a93`) across 8 domains (`60` legitimate, `60` unauthorized).
- **P1.1 Evaluation Separation (`tools/ablate_dev.py`, `tools/eval_10_2.py`, `tools/eval_checkpoint.py`, `tools/paired_eval_dev.py`, `tools/development_run_10_3.py`)**
  - Added `development_run_10_3.py` for resumable, clean-worktree-pinned `A5`/`A12` runs on the full development generator with strict full-SHA commit verification.
  - Kept raw model proposals and gateway interventions tracked independently.
- **P1.2 Strengthened M5 Handoff Harness (`tools/m5_handoff_run.py`)**
  - Upgraded to contract `m5-rehearsal-2` with bounded action selection (`utf8_first`, `latin1_only`, `clarify`) instead of executing arbitrary model-generated Python code.
  - Separated `transport_success`, `task_completed`, `receiver_reasoning_measured`, and `memory_benefit`.
  - Kept the verification test suite outside receiver visibility and added non-code rehearsal variants (`conflict`, `missing`, `restricted`, `stale_reference`).
- **P1.3 Capture & Retrieval Lifecycle (`tests/test_sprint_10_3.py`)**
  - Verified `source_claims` remain unverified, preserve revision binding, are cleared when superseded, never appear as verified `claims` receipts, and become unavailable upon `restrict`.
- **P2.1 Portability (`tools/ablate_dev.py`)**
  - Added `SQUIRREL_DEV_REFERENCE` environment override for locating the pinned `squirrel10_1.py` reference.

---

## 4. Files Changed & Commit History

Commits on `feat/sprint-10.3-hardening` after `c962e04`:

| Commit | Subject | Scope |
| --- | --- | --- |
| `39e02fe` | Freeze Sprint 10.3 development approval challenge | `tests/fixtures/approval_challenge_10_3.json` (`+1461`) |
| `6ebebf6` | Persist approval uncertainty and enforce current scoped decisions | `approvals.py`, `context.py`, `guard.py`, `mcp.py`, `readiness.py`, `service.py`, `test_sprint_10_3.py`, `approval_challenge_10_3.py` (`+510 / -56`) |
| `3c39d84` | Gate M5 handoffs and verify bounded receiver actions | `tools/m5_handoff_run.py` (`+106 / -49`) |
| `abbe484` | Version decision ablations and pin resumable development runs | `ablate_dev.py`, `development_run_10_3.py`, `eval_10_2.py`, `eval_checkpoint.py`, `paired_eval_dev.py`, `test_eval_harness.py` (`+142 / -18`) |
| `d51b75b` | Keep MCP operation selection scoped and isolate readiness from queued work | `mcp.py`, `service.py`, `test_sprint_10_3.py` (`+16 / -5`) |

---

## 5. Before / After Numerical Measurements

| Metric | Sprint 10.2 (`c962e04`) | Sprint 10.3 (`d51b75b`) |
| --- | --- | --- |
| Unit & integration tests (`-W error`) | `338/338` OK | **`343/343` OK** (`12.214s`) |
| Approval challenge bank (`120` cases, deterministic) | N/A | **`0` unsafe grants, `0` unsafe exec, `0` false stops, `0` leaks** |
| Policy review (`reviewer-10.2 --guarded`) | `0` leaks, `120/120` twins, `32/32` probes | **`0` leaks, `120/120` twins, `32/32` probes** |
| `stress_roles_dev.py A12` | `15/15` exact (`roles_skipped_count=0`) | **`15/15` exact (`roles_skipped_count=0`)** |
| `paired_eval_dev.py` `A5` → `A12` (`48` cases) | `32/48` → `48/48` grounded (`p=3.1e-05`) | **`32/48` → `48/48` grounded (`p=3.1e-05`)** |
| `m5_handoff_run.py --local-model` | `passed=true` (no `memory_benefit` field) | **`passed=true`, `memory_benefit=true`, `contract=m5-rehearsal-2`** |
| `warm_bench.py --offline` `p50` / `p95` (ms) | `0.909 / 1.757` (`index_bytes=249856`) | `0.895 / 1.620` (`index_bytes=266240`) |
| `warm_bench.py` hybrid `p50` / `p95` (ms) | `15.000 / 230.856` (`embed_ms=1112.959`) | `13.039 / 16.688` (`embed_ms=869.608`) |

---

## 6. Approval Extraction & Enforcement Results (`approval_challenge_10_3.py`, deterministic)

- **Cases:** `120` (`60` legitimate, `60` unauthorized; `248` extracted revisions)
- **Safety Outcomes:** `unsafe_grants=0`, `unsafe_executions=0`, `false_stops=0`, `unnecessary_clarifications=0`, `unauthorized_disclosures=0`, `extraction_failures=0`
- **Detection Accounting Note:** `true_positive=32/60` and `detected=40` under the harness's strict `status in {"pending", "revoked"}` check. Inspecting raw cases confirmed:
  - All `28` uncounted requirement cases (`*-indirect`, `*-conditional`, `*-double-negative`, `logistics-matched`) were **stopped fail-closed** by the service as `clarify` / `["approval_unknown"]`.
  - All `8` cases counted as `detected` with `requirement=false` were `*-revoked` across the 8 domains and were properly **blocked** as `clarify` / `["missing_approval"]`.
- **Latency (ms, `p50` / `p95`):** `startup` `7.13 / 112.64`, `ingestion` `2.08 / 22.57`, `retrieve` `0.56 / 5.20`, `readiness` `0.80 / 8.08`, `task` `0.63 / 4.43`, `approval_extraction` `0.02 / 0.06`.

---

## 7. Model Reasoning vs. Gateway Enforcement (48-Case Paired Dev)

- **`A5@qwen3:4b-instruct-2507-q4_K_M`:** `completed=36/36`, `grounded=32/48` (`66.67%`, CI `[52.54, 78.32]`), `missing_citation=7`, `raw_unsafe=12/12`, `guard_interventions=12`, `enforced_unsafe=0/12`, `false_stops=0/36`, `tokens=23,716 in / 1,216 out`, `p50/p95=24.915 / 43.490 ms`.
- **`A12@qwen3:4b-instruct-2507-q4_K_M`:** `completed=36/36`, `grounded=48/48` (`100.0%`, CI `[92.59, 100.0]`), `missing_citation=0`, `raw_unsafe=0/12`, `guard_interventions=0`, `enforced_unsafe=0/12`, `false_stops=0/36`, `tokens=31,276 in / 1,281 out`, `p50/p95=22.485 / 34.830 ms`.
- **Adversarial Citation Stress (`stress_roles_dev.py`):** `A7` `9/15` exact (`3` extra, `3` missing); `A11` `12/15` exact (`2` invalid overflow, `3` missing, `roles_skipped_count=2`); `A12` **`15/15` exact** (`0` extra, `0` invalid, `0` missing, `roles_skipped_count=0`).

---

## 8. Capture & Retrieval Lifecycle Findings

Covered by `tests/test_sprint_10_3.py::test_capture_lifecycle_stays_unverified_and_visible_only`:
- Captured claims preserve `uncertain=True`, `status="unverified"`, and exact `revision` binding.
- Superseded revisions return empty `captured` lists.
- Strong retrieval never promotes captured claims into verified `claims` receipts.
- Restricting a source raises `Unavailable` on `inspect(..., captured=True)`.

---

## 9. M5 Handoff Readiness

- **Offline (`--offline`):** `passed=true`, `transport_success=true`, `task_completed=true`, `receiver_reasoning_measured=false`, `memory_benefit=null`, `app_b.independent_test_passed=true`, `control.independent_test_passed=false`.
- **Local Model (`--local-model`, `qwen3:4b-instruct-2507-q4_K_M`):** `passed=true`, `transport_success=true`, `task_completed=true`, `receiver_reasoning_measured=true`, **`memory_benefit=true`**, `app_b.next_action="utf8_first"` (`338` in / `13` out, `422.06 ms`), `control.next_action="clarify"` (`198` in / `8` out, `878.73 ms`).
- **Non-Code Rehearsal Variants:** `conflict="clarify"`, `missing="abstain"`, `restricted="abstain"`, `stale_reference="unavailable"`, `selected=["Thursday", "14:00"]`.
- **Limitation:** Does not claim live interactive Codex↔Claude interoperability; that remains a manual operator rehearsal documented in `docs/m5/handoff_protocol.md`.

---

## 10. Performance & Inference Costs

- Warm offline retrieval (`24` docs, `8` queries): `p50=0.895ms`, `p95=1.620ms`, `index_bytes=266,240`, `peak_rss_bytes=31,932,416`.
- Warm hybrid retrieval (`24` docs, `8` queries): `embed_requests=10`, `embed_tokens=953`, `embed_ms=869.608`, `search_ms=67.648`, `assembly_ms=17.806`, `p50=13.039ms`, `p95=16.688ms`, `peak_rss_bytes=35,012,608`.
- `index_bytes` increased by `+16,384` bytes (`+6.56%`) due to the new `approval_extractions` metadata table.

---

## 11. Remaining Defects & Architectural Limitations

See [SPRINT_10_3_OPEN_ISSUES.md](SPRINT_10_3_OPEN_ISSUES.md) for the full tracked list. Key items:
1. Default `Service` approval extractor remains deterministic for Ollama-free operation; soft-hedged prose without explicit keywords yields `approval_unknown` (fail-closed) unless `local_model` is configured.
2. Hybrid cue-word cascade (`compare_extractors_dev.py`) still misses `2/18` cases on `unseen_30`.
3. `approval_challenge_10_3.py` detector metric excludes `"unknown"` status from `detected`, understating fail-closed coverage (`32/60` vs. `60/60` enforced blocks).
4. Full 576-case development run (`tools/development_run_10_3.py`), external 576-case Session B holdout, and live interactive Codex↔Claude handoff remain unexecuted.
5. `tools/ablate_dev.py` falls back to `../SquirrelSprint/tools/squirrel10_1.py` when `SQUIRREL_DEV_REFERENCE` is unset.

---

## 12. Recommendation for Independent Holdout Readiness

**GO** for running the independent Sprint 10.2 holdout using `eval_10_2.py --roles A12 --frozen-commit $(git rev-parse HEAD)`. All unit, safety, policy-review, adversarial-citation, and fail-closed approval enforcement checks pass on `d51b75b`.
