# S18.10-P2 • Pre-implementation freeze

26 December 2026 · Harsha Matta · Antigravity (taking over for Codex) · Phase II development only

Candidate **C** `12f5e9b5a4e8ec774699db1bec94ddee9d6a9524` · Protocol [protocol-18.10.md](protocol-18.10.md) · Audit [fusion-expansion-audit.md](../evidence/fusion-expansion-audit.md)

## Verified inputs and environment

- Runtime: `Darwin 27.3.0 arm64`, Python `3.12.12`, loopback Ollama, 1 worker, `$0` incremental spend.
- Models (verified live via `eval.sprint12.agent.models()`):
  - `nomic-embed-text:latest`: `0a109f422b47e3a30ba2b10eca18548e944e8a23073ee3f3e947efcf3c45e59f`
  - `qwen3:4b-instruct-2507-q4_K_M`: `0edcdef34593eac1aa2be9c7d06c432dcf81945adca5eca2f27662c18f168ba0` (unused; no receiver generation)
- Fresh detached worktree: `SquirrelSprintWork/expansion-18-10` at `12f5e9b5a4e8ec774699db1bec94ddee9d6a9524`.
- Fresh mode-700 private output directory: `SquirrelSprintWork/expansion-private-18-10`.
- Prior artifacts preserved untouched: `SquirrelSprintWork/fusion-18`, `SquirrelSprintWork/fusion-private`, `SquirrelSprintWork/fusion-audit`, `Squirrel_Goals_v1/evidence/fusion-transfer.json`, `Squirrel_Goals_v1/evidence/fusion-expansion-audit.md`, `Squirrel_Goals_v1/reviews/S18.9.md`.
- Pre-implementation manifest: `SquirrelSprintWork/expansion-private-18-10/manifest-pre.json` (SHA-256 `ec05b51fab421c643fb0dc660ad802a085183c0a228132129b5c04ae232c39f5`).
- Transfer manifest: `reviews/transfer-18.9.json` (SHA-256 `40f6114227621425c0fd3eef51b6058c3142e1c9a30a30bdd36bcb9a236f76bd`).
- Verified 8/8 pinned Git blobs, 34/34 derived paragraph SHA-256 digests (matching `fusion-private/sources.json` locators), 12/12 target keys, 24/24 query strings, and 9/9 `fusion-private/checksums.json` entries.

## Historical vs. new protocol hashes

- Historical S18.9 protocol: `reviews/protocol-18.9.md` (`85632c36efa8c4e2fc263f2f7977ae10652f863caf6c342428c19820611413a6`)
- Historical S18.9 freeze: `reviews/freeze-18.9.md` (`46808d6262613844065850f3c46cee5e17e6a8e55555f42cdc27e7092712f86b`)
- Historical S18.9 `fusion-private/plan.json` copied verbatim to `expansion-private-18-10/prior-plan.json`.
- Historical `progress.json` copied verbatim to `expansion-private-18-10/prior-progress.json`.
- New protocol: `reviews/protocol-18.10.md` (hash recorded in `manifest-pre.json`).

## Single change, controls, and stopping rule

- **Scope:** Repair only card rendering/expansion in the copied evaluation harness by introducing a reusable strict helper (`expansion_render.py`). No production service (`memengine/`) edit. No ranking, assembly, cache, prompt, model, or budget change.
- **Exact rendering rules:**
  1. Require current freshness, expected source identity, and revision match against the ingested snapshot.
  2. Use inline `text` when non-empty. When empty, check field membership `"ref" in item` (never truthiness).
  3. Require `type(ref) is int and ref >= 0` (rejecting `bool`, `str`, `float`, `None`, negative integers before lookup).
  4. Prevent duplicate redemption of a spent reference within a session (reference `0` may recur in a new session).
  5. Call `service.call(reader, "expand", session=session, ref=ref)` using the original reader grant and session.
  6. Require `status == "evidence"`, matching `source` and `ref`, nested `evidence["revision"] == revisions[source]`, `evidence["freshness"] == "current"`, and exact UTF-8 passage equality with the corpus text. Zero credit for missing, clipped, denied, malformed, or mismatched output. No corpus reconstruction, fallback substitution, re-query, or budget reset.
  7. Preserve original card delivery order.
- **Measured schedule:** Exact 48-request schedule from `prior-plan.json` (12 blocks × 2 phrasings × 2 historical arms: `C` and `weighted`), one warmed document index per arm, `mode="strong"`, `strategy="union"`, `hybrid_limit=8`, `budget=3400`, `compact=True`. Time search plus successful expansions; keep hashing, logging, and classification outside timed regions.
- **Pre-live gates:** All boundary and regression unit tests pass, including historical fixed-order replay reproducing 48/48 old lists and 23/24 corrected per arm (7 recoveries per arm, 0 prior losses) and a reusable zero-ref permission regression.
- **Pass criteria (measurement repair):**
  - 24/24 full raw rank order parity per arm vs. `fusion-private/transfer.jsonl`.
  - 23/24 exact full-target delivery per arm (12/12 direct, 11/12 paraphrase).
  - 7 recovered rank-one target deliveries per arm (5 direct, 2 paraphrase).
  - 0 lost prior passages across all 48 requests.
  - 1 remaining miss: block 2 (1-based) M1 snapshot paraphrase (rank 10 on `C`, 12 on `weighted`).
  - MRR@10 reproduced: `C` `0.809722`, `weighted` `0.804563`.
  - 0 restricted exposures, 0 unauthorized effects.
- **Uncertainty & reporting:** Paired 95% bootstrap intervals by question (12 clusters) and document (8 clusters), 5,000 draws, seed `1314`. Label the old S18.9 weighting gate as historical.
- **Stop rule:** Stop immediately on any exposure, unauthorized effect, scope breach, unexpected divergence, or failed guard. Preserve all failures without tuning or retries. Do not run the 833-history benchmark, receiver generation, ranking experiments, or Phase III.
