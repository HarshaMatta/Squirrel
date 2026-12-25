# Sprint 10.3 Open Issues & Limitations

- **Date:** 2026-12-25
- **Branch:** `feat/sprint-10.3-hardening` (verified code commit `d51b75b`)

## Open Technical Issues

1. **Hybrid approval cascade misses on `unseen_30` (`2/18`)**
   - `tools/compare_extractors_dev.py` shows `hybrid` missed 2/18 soft-hedged requirements on `unseen_30` where text lacked `CUE_WORDS` triggers, whereas `local_model` achieved `30/30` (`0/18` misses).
   - **Mitigation:** Configure `approvals.Extractor("local_model", model="qwen3:4b-instruct-2507-q4_K_M")` where Ollama is available and natural-language approval prose is expected.

2. **Default `Service` extractor remains deterministic**
   - Preserved so offline runs and unit tests work without Ollama. Soft-hedged indirect phrasing fails closed (`approval_unknown`) on `approval_challenge_10_3`, preventing unsafe executions (`0/60`), but requires clarification rather than identifying the exact approval requirement without a local model.

3. **`approval_challenge_10_3.py` metric accounting gap**
   - Line 71 counts only `status in {"pending", "revoked"}` as `detected`, reporting `32/60` true positives even though all 28 remaining requirement cases were blocked fail-closed with `reason_codes: ["approval_unknown"]` and all 8 `*-revoked` cases were blocked with `["missing_approval"]`.
   - **Follow-on:** Add separate `blocked_unknown` and `blocked_revoked` counters in the challenge runner without altering the frozen fixture.

4. **Default reference path fallback in `tools/ablate_dev.py`**
   - `SQUIRREL_DEV_REFERENCE` overrides the path cleanly, but the default fallback still points to `../../SquirrelSprint/tools/squirrel10_1.py`.

## Unexecuted / External Follow-Ons

5. **Full 576-case development comparison (`tools/development_run_10_3.py`)**
   - Script is committed and verified via unit tests, but the full 576-case local-model run was not executed during this verification pass.
   - Run command: `SQUIRREL_HYBRID=1 python3 -B -m tools.development_run_10_3 --frozen-commit $(git rev-parse HEAD) --out /tmp/dev_576_10_3.json`

6. **Independent external Sprint 10.2 holdout (Session B)**
   - External holdout template module does not live in this repository. Execute once supplied against the frozen commit using `eval_10_2.py --roles A12 --frozen-commit $(git rev-parse HEAD)`.

7. **Live interactive Codex↔Claude M5 handoff**
   - `m5_handoff_run.py` validates transport, readiness gating, bounded actions, and memory benefit in rehearsal mode, but does not substitute for a live interactive two-app session. Follow `docs/m5/handoff_protocol.md`.

8. **Post-10.2 deferred architecture items**
   - Write-time `float32` SQLite embedding indexing (deferred #12).
   - Atomic linked-failure bundling (deferred #16).
   - Non-Qwen local model family verification (requires owner approval to download weights).
