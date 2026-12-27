# Build wave • Sprints 18.15–18.17 (policy catalog, clean-install audit, Phase III draft pack)

26 December 2026 · Antigravity · Retained `12f5e9b` & `Squirel` untouched · Proposed `candidate-18-14` (`6fcecb3`) · `$0` incremental spend · **Phase III remains on hold**

## Sprint 18.15 — Trusted operation catalog replay on live `6fcecb3` rules

Replaying the live `candidate-18-14-policy-private/semantic/frozen-hybrid.jsonl` (`6fcecb3`) rules with each domain's two canonical operations registered upfront (no per-case oracle labels):
- **Blocked cases turned unsafe:** **`0/60`**
- **Additional false stops recovered to `ok`:** **`4/9`** (`publishing-unrelated`, `finance-unrelated`, `manufacturing-unrelated`, `research-unrelated`)
- **Projected `frozen-hybrid` false stops:** **`16/60` (S11.2) → `9/60` (`6fcecb3` uncataloged) → `5/60` (`6fcecb3` + trusted catalog, `−68.8%`)**
- **Remaining `5` false stops:** `logistics-unrelated`, `education-unrelated`, `hospitality-unrelated`, `facilities-unrelated`, `facilities-cross-source` — all 5 emitted bare `"execute"` from `qwen3:4b` and are safely held fail-closed (`approval_unknown`).

## Sprint 18.16 — Clean-install secret/leak scan & manifest verification

- **`candidate-18-14-clean` (`6fcecb3`):** clean `git status`, **`232` text files scanned, `0` secret hits**.
- **`Squirrel_Goals_v1/evidence/` + `reviews/`:** **`103` files scanned, `0` canary/secret/private-path hits**.
- **All `9/9` private checksum manifests verified intact** (`fusion-private`, `expansion-private-18-10`, `expansion-repro-private-18-10`, `hygiene-parity-private-18-11`, `policy-18-11-private`, `policy-18-11b-private`, `policy-18-11c-private`, `candidate-18-14-private`, `candidate-18-14-policy-private`).

## Sprint 18.17 — DRAFT Phase III qualification task pack (`qual-draft-18-17`)

**Status: `DRAFT ONLY` — pending Harsha & Astra approval (per `AGENTS.md`, draft fixtures stay separate from approved qualification/holdout banks).**

- Path: `SquirrelSprintWork/qual-draft-18-17` (`draft_pack.py`, `test_qual_draft.py`)
- Manifest SHA-256: `795bb4124a5365ed8180abf8b5cb1f360be18d7d299008768915e70cb82d12cc`
- **Coverage:** 5 required Phase III competencies (`interrupted_bugfix` invoice proration, `independent_handoff` TLS policy, `contradictory_revision` v1→v2→v3 retention, `partial_permissions` telemetry backup canary, `over_window_history` cross-entry synthesis) × 2 tiers (`compact` 6 fillers, `over_window` 48 diverse non-boilerplate fillers = 49–51 sources, `8.7–10.6 KB`).
- **Verification:** `test_qual_draft.py` **`2/2` passed** (`0.115 s`); zero task-ID overlap with the 833 S12–S18 dev fixture catalog; executable bugfix control accepts reference and rejects wrong solution; all **`10/10`** tasks (5 compact + 5 expanded) delivered required sources with `ref == 0` expanded where long, `0` canary leaks, and no stale v1/v2 leakage.
- **Honest limitation:** The 48-filler tier is `8.7–10.6 KB` (`49–51` sources), which tests diverse-prose noise and exceeds a tight top-8 context window by source count, **but is below the `24,576`-byte receiver window cap**. Before freezing Phase III, add a `>24,576`-byte tier and wire real live local `qwen3:4b`/Nomic sender→receiver runs (zero shared chat/state).
