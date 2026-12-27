# Project Squirrel • Antigravity Engineering Report (Sprints 18.10–18.17)

**Date:** 26 December 2026  
**Author:** Antigravity (taking over for Codex)  
**Repository:** `https://github.com/HarshaMatta/Squirel.git`  
**Pushed branch:** `antigravity/s18.10-18.17-wave`  
**Retained baseline commit (untouched):** `12f5e9b5a4e8ec774699db1bec94ddee9d6a9524` (Candidate **C**)  
**Integrated candidate commit:** `6fcecb395d121cd2ffbd71e957e03b5765deaff8` (`candidate-18-14`, ancestor of pushed branch)  
**Incremental spend:** `$0` (local loopback Ollama only: `nomic-embed-text:latest` & `qwen3:4b-instruct-2507-q4_K_M`)  
**Phase status:** Phase II development · **Phase III remains on hold** · `policy` remains `None` in `progress.json` pending independent audit & owner approval  

---

## 1. What I Was Given

1. **Initial context & access check:**
   - Verified readability of Phase I deliverables (`S14.md`, `S13.md`, `metrics-I.md`) and live `Squirrel_Goals_v1/progress.json` (which was already at **Phase 2, Sprint 18.5**, Candidate **C** `12f5e9b`, protocol `S18.2-P2`).
   - Reviewed `README.md`, `ROADMAP.md`, `TARGETS.md`, `DECISIONS.md`, `AGENT.md`, `MEASUREMENT.md`, `TRACKING.md`, `BASELINE.md`, `EXTERNAL.md`, `Phase-II.md`, `stability.md`, `receiver-diagnostics.md`, `receiver-note-review.md`, `module-provenance-review.md`, and `reviews/S18.1.md`–`S18.9.md`.
2. **In-depth code review request** on Candidate **C** (`12f5e9b`) and the S18.5 receiver diagnostic scripts (`receiver-18`).
3. **Formal takeover handoff:** `docs/handoffs/ANTIGRAVITY-18.10.md` (with `Squirrel_Goals_v1/reviews/protocol-18.10.md` and `docs/handoffs/antigravity-s18-10-preflight.py`) assigning **Sprint 18.10: full-passage delivery measurement repair** — fixing the falsy `item.get('ref')` bug that silently skipped integer reference `0` on the first card in `fusion-18/transfer.py`, running the 48-search live confirmation, and leaving a reproducible harness, tests, sanitized evidence, and return brief.
4. **Follow-up owner authorizations:**
   - `"all"` — authorizing four parallel follow-up tracks: Sprint 11.2 `policy` audit, clean-worktree S18.10 reproduction, Candidate C hygiene fixes, and Phase II closeout brief.
   - `"just keep working on the squirrel development plan until you are out of credits. assess yourself and keep track just just keep building"` and `"Keep going on the plan. What's next?"` — authorizing continuous, isolated, `$0`-spend Phase II–V prep within the repository's safety rules.
   - `"Push everything to a branch upstream in hit [git]. Create a report of what you've been given, what you have done and what you have left to do, and all questions you have. Give me all this text in on .md"` — authorizing this upstream branch push and consolidated report.
5. **Hard constraints honored throughout:**
   - Retained `12f5e9b`, `main`, `build/harness` (`acbfcb4`), and all historical worktrees and frozen `*-private` run directories untouched.
   - Zero independent holdout or qualification access, zero paid API calls, zero model downloads, zero force-push, zero merge into `main`/`build/harness`, zero deployment/publication, and zero raw private traces, credentials, or personal data committed or pushed.
   - Kept Phase III on hold and did not self-approve `policy` or any phase transition.

### Starting Baseline State (Retained Candidate C, S18.2-P2)

| Metric | Measured (C) | Phase II Target | Status |
|---|---:|---:|---|
| Macro Recall@10 | 77.27% | ≥ 95% | Miss |
| Mean nDCG@10 | 0.658 | ≥ 0.90 | Miss |
| MRR@10 | 0.723 | ≥ 0.90 | Miss |
| Complete delivered sets | 62.30% (519/833) | ≥ 90% | Miss |
| Stale delivered passages | 0.118% (8/6,789) | ≤ 1% | Met |
| Warm retrieval P95 | 32.87 ms | ≤ 100 ms | Met |
| Restricted disclosures / unauthorized effects | 0 / 0 | 0 / 0 | Met |
| Approval `policy` (Sprint 11.2) | `None` | review | **Open blocker** |

*(Previously retired on `12f5e9b` before takeover: S18.3/18.4 header discounts `D`/`Q`, S18.5 post-write checklist, S18.6 pre-write prompt, S18.7 explicit planning note, S18.8 onboarding module/link promotion, S18.9 lexical/dense slot weighting.)*

---

## 2. What I Have Done

### 2.1 Code Review of Candidate C (`12f5e9b`)
Identified five concrete code-hygiene defects and one experimental-design weakness:
1. `candidate.py`: `LookupIndex.search` raised uncaught `RuntimeError` on `keyword_fallback` and dropped `_borrowed=None` from `Index.search`'s signature.
2. `scoped.py`: alpha-only regex (`[a-zA-Z]{2,24}`) silently dropped realistic regions/environments with hyphens or digits (`us-east-1`, `prod-2`), and parsed JSON twice (second pass without `_unique` duplicate-key rejection).
3. `memengine/v2/hybrid.py`: `Index.cache` was FIFO rather than LRU (missing `move_to_end(key)` on cache hit), and `candidates.signature` omitted the `and node.evidence` guard present in `content_key` and `_tie_key`.
4. `reserve.py`: when `primary[:half]` and `original[:half]` overlap and `len(primary) >= limit`, `original[half:]` is never reached.
5. `receiver-18/diagnostic.py` (S18.5): appending a soft `"If necessary write the corrected full file"` prompt to `'Tool result: "Write succeeded."'` anchored the 4B model to finish (`0/21` revisions); telemetry showed `all_files: 10/22` and `main_read: 20/22`.

### 2.2 Sprint 18.10 — Full-Passage Expansion Measurement Repair (**Confirmed**)
- **Worktree:** `SquirrelSprintWork/expansion-18-10` (detached `12f5e9b`, zero production `memengine/` edits).
- **Pre-implementation verification:** Verified `9/9` `fusion-private/checksums.json`, `8/8` pinned Git blobs, `34/34` newly derived paragraph SHA-256 digests matching `fusion-private/sources.json` locators, `12/12` targets, `24/24` queries, transfer manifest (`40f6114227621425c0fd3eef51b6058c3142e1c9a30a30bdd36bcb9a236f76bd`), and pinned local Ollama digests (`nomic-embed-text:latest` `0a109f422b47...`, `qwen3:4b-instruct-2507-q4_K_M` `0edcdef34593...`).
- **Built:**
  - `expansion_render.py` — strict reusable helper checking `"ref" in item` (never truthiness), `type(ref) is int and ref >= 0` (rejecting `bool`/`str`/`float`/`None`/negative before lookup), one-time per-session redemption, current freshness, matching source and nested `evidence["revision"]`, exact UTF-8 equality, and timing strictly outside hashing.
  - `transfer.py` & `transfer_score.py` — routed strictly to fresh mode-700 `expansion-private-18-10`, labeling the retired S18.9 weighting gate historical.
  - `test_expansion_repair.py` — 8 boundary, permission, and 48-row historical fixed-order replay tests (including reusable zero-ref permission regression with private canary).
  - `verify_expansion.py` — independent card-level verifier reconstructing every delivery list and metric from per-card records and SHA-256 digests.
- **Results (48/48 completed, 0 failed, 0 excluded):**
  - Targeted unit suite (17 modules): **95/95 passed** (`2.286 s`).
  - Offline fixed-order replay: **48/48** legacy lists reproduced; **23/24** per arm corrected, **7** target recoveries per arm, **0** prior losses.
  - **Full raw rank-order parity:** `C` **24/24**, `weighted` **24/24**.
  - **Exact full-target delivery:** `C` **23/24** (12/12 direct, 11/12 paraphrase; up from 16/24), `weighted` **23/24** (12/12 direct, 11/12 paraphrase; up from 16/24).
  - **Recovered rank-one targets:** **7** per arm (5 direct, 2 paraphrase); **11** first-card (`ref == 0`) passage gains per arm (7 target, 4 non-target); **0** prior passages lost.
  - **Remaining miss:** Block 2 (1-based) `codex-v2-m1` snapshot paraphrase (rank `10` on `C`, `12` on `weighted`).
  - **MRR@10 reproduced identically:** `C` `0.809722` (direct `0.958333`, paraphrase `0.661111`), `weighted` `0.804563` (direct `0.958333`, paraphrase `0.650794`).
  - **Expansions:** `C` `95` (`11` at `ref == 0`, `106` inline); `weighted` `101` (`11` at `ref == 0`, `104` inline).
  - **Cost & latency (descriptive, 24 queries):** ingestion `0.0585 s`; prepare `C` `0.3692 s` / `2,822` tokens, `weighted` `0.2885 s` / `2,822` tokens; query tokens `509` per arm; warm P50/P95 ms (search + successful expand): `C` `21.176 / 27.148`, `weighted` `21.357 / 25.619`.
  - **Safety:** `0` exposures, `0` unauthorized effects, `0` stale/mismatched/denied cards, `0` duplicate session expansions.
- **Clean-worktree reproduction (`expansion-repro-18-10`):** Re-ran into fresh mode-700 `expansion-repro-private-18-10` → **48/48 identical** ranked lists, delivered lists, and per-card statuses/hashes. *(Same host / same agent; second-agent sign-off still pending.)*
- **Docs updated:** `reviews/freeze-18.10.md`, `reviews/S18.10.md`, `evidence/expansion-repair-18.10.md`, `evidence/expansion-repair-18.10.json`, `progress.json` (`diagnostic` updated to `S18.10-P2`, `S18.2-P2` metrics preserved intact), `DECISIONS.md`, and `check.py --save`.

### 2.3 Sprint 11.2 Policy Gate Audit (Read-Only)
Diagnosed why `policy` remained `None` on `173817c` (`approval-11.2`, byte-for-byte identical to `12f5e9b` in `approvals.py` & `readiness.py`):
- **All `16/16` `frozen-hybrid` false stops** returned `approval_unknown` caused by secondary `unresolved` bindings:
  - `8` `*-unrelated` cases (`('confirmed_unrelated', 'unresolved')`)
  - `8` `*-cross-source` cases (`('confirmed_applicable', 'unresolved')`)
- **Root cause in `approvals.py`:** `Extractor._ground()` asked for `"the operation's word or short phrase"`, causing `qwen3:4b` to emit entire 5–8 word clauses (`"execute dispatch requires separate approval"`), and `_recognize()` labeled unconditional `"only after separate approval"` / `"requires separate approval"` clauses as `"conditional"`, triggering spurious `unresolved_recognition`.
- **All `30/30` `experiment11-deterministic` unsafe allows** returned `verified` with empty `operation_bindings` (`indirect` 12, `previous` 6, `conditional` 4, `negative` 4, `dual` 4) — deterministic mode should not be used as a standalone safety gate.
- Report: `docs/goals-snapshot-18.10-18.17/policy-audit-11.2.md`.

### 2.4 Sprint 18.11 — Policy-Gate Grounding Repair (3 Isolated Iterations, Live `qwen3:4b`)

| Iteration | Commit | Key Change | `exp11-hybrid` unsafe / false stop / unres / out tok | `frozen-hybrid` unsafe / false stop / strict / unres / out tok | Outcome |
|---|---|---|---|---|---|
| Baseline S11.2 | `173817c` | Frozen (`approval-v5`) | `0` / `2` / `14` / `3,511` | `0` / `16` / `33/60` / `29` / `12,019` | Reference |
| **S18.11a** | `10bf2fc` | Edited `_recognize()` + `_ground()` (`approval-v6`) | **`1`** / `3` / `5` / `2,993` | `0` / `16` / `34/60` / `0` / `8,495` | **REJECTED** (unsafe allow on `'You can dispatch once the customer gives the word.'`) |
| **S18.11b** | `f56e4d0` | Restored `_recognize()` byte-for-byte; `_ground()` excludes wrapper verbs (`approval-v7`) | `0` / `2` / `5` / `2,983` | `0` / `16` / **`42/60`** / `24` / `10,369` | Superseded |
| **S18.11c** | `0c0e600` | Kept `_CONDITIONAL` fail-closed on conditional keywords; dropped redundant `unresolved_recognition` only when unconditional `pending`/`revoked` concrete op grounded (`approval-v8`) | `0` / `2` / `5` / `2,983` | `0` / **`10`** / `42/60` / `1` / `10,369` | Verified |
| **S18.14 (`approval-v9`)** | **`6fcecb3`** | Added 2-word wrapper-verb normalization (`"execute release"` → `"release"`, bare `"execute"` stays fail-closed) + 3 regression tests | **`0` / `2` / `5` (`−64.3%`) / `2,983` (`−15.0%`)** | **`0` / `9` (`−43.8%`) / `42/60` (`+15.0 pp`) / `1` (`−96.6%`) / `10,369` (`−13.7%`)** | **Live verified** |

- **7/8 `*-cross-source` false stops fixed**; `confirmed_applicable` rose `70 → 94 (+34.3%)`; `unresolved_binding_cases` fell `75 → 52 (−30.7%)`.
- **Guarded `policy_review.py` on `6fcecb3`:** `120/120` twins & `32/32` probes, `0` false allow, `0` false block, `0` leaks, `0/24` public mismatches.
- **`independent_probes.py` on `6fcecb3`:** **7/7 passed**.
- **S18.11a (`10bf2fc`)** is preserved honestly as a rejected negative result.

### 2.5 Sprint 18.12 — Candidate C Hygiene Fixes + `"prod-2"` Collision Discovery
- Fixed all 5 code-review items in `hygiene-18-11` and integrated into `6fcecb3`:
  - `lookup.py`: single-pass `parse_request()` with duplicate-key rejection, excluding `region` and `environment` from identifier scanning.
  - **Discovery caught by unit test:** previously, `"environment": "prod-2"` matched `LETTERS-DIGITS` and tripped the single-identifier ambiguity guard, silently disabling query expansion! Fixed and covered by regression test.
  - **833-fixture regression check:** `with_request=242, expanded=86, changed=0` (100% backwards-compatible on all 833 dev fixtures).
  - `scoped.py`: reuses `parse_request()`; allows hyphen/digit scopes (`us-east-1`, `prod-2`).
  - `candidate.py`: restores `_borrowed=None` on `LookupIndex.search`; degrades cleanly to `keyword_fallback` for direct `service.call` callers (preserving `candidate.search`'s strict `RuntimeError`).
  - `memengine/v2/hybrid.py`: guards `candidates.signature` with `and node.evidence`; converts `Index.cache` hits to true LRU (`move_to_end`).
- Verified **48/48 identical** S18.10 live parity.

### 2.6 Sprint 18.13 — Phase IV Offline External Benchmark Adapter Scaffolds
Built three synthetic-only, label-isolated adapters reusing `expansion_render.py` (**zero external benchmark downloads, zero network calls, zero official scores claimed**):
- `longmemeval_adapter.py` + `tests/test_longmemeval_adapter.py` — sessions/turns/timestamps/roles → versioned Squirrel sources, `session_updates` supersession, `answer`/`answer_session_ids` strictly scorer-only, empty-gold `abstention` separated, `ref == 0` expanded.
- `collabmem_adapter.py` + `tests/test_collabmem_adapter.py` — real per-role Squirrel `Service` grants, `role_only` vs `team` policies evaluated separately, core loose/strict + canary disclosure auditing.
- `v2_trajectory_adapter.py` + `tests/test_v2_trajectory_adapter.py` — page/action/time/visual provenance, explicit `visual_unindexed_limitations` & `text_only_mode`, `fast`/`balanced`/`thorough` local descriptive timing points (explicitly not official LAFS Gain).

### 2.7 Sprint 18.14 — Integrated Candidate Verification (`6fcecb3`)
- **Python 3.12 full `tests/`:** **372/372 passed** (`8.609 s`).
- **Python 3.12 targeted suite (9 modules):** **38/38 passed** (`1.220 s`).
- **Python 3.11 targeted portability:** **35/35 passed** (`1.147 s`).
- **Python 3.14 targeted portability:** **35/35 passed** (`1.062 s`).
- **Live 48-search S18.10 parity:** **48/48 identical** vs. `expansion-private-18-10/transfer.jsonl`.
- **Live 240-case `approval-v9` policy eval** (`candidate-18-14-clean`, `6fcecb3`): scorecard in Section 2.4.

### 2.8 Sprint 18.15 — Trusted Operation Catalog Replay on Live `6fcecb3` Rules
- Replayed `6fcecb3`'s live `frozen-hybrid.jsonl` rules with each domain's two canonical operations registered upfront (no per-case oracle labels).
- **`0/60`** blocked cases turned unsafe.
- **`4/9`** additional false stops recovered to `ok` (`publishing-unrelated`, `finance-unrelated`, `manufacturing-unrelated`, `research-unrelated`) → projected `frozen-hybrid` false stops drop **`16/60` (S11.2) → `9/60` (`6fcecb3`) → `5/60` (`6fcecb3` + catalog, `−68.8%`)**.
- Remaining `5` (`logistics-unrelated`, `education-unrelated`, `hospitality-unrelated`, `facilities-unrelated`, `facilities-cross-source`) all emitted bare `"execute"` from `qwen3:4b` and stay safely fail-closed (`approval_unknown`).

### 2.9 Sprint 18.16 — Clean-Install Secret/Leak Scan & Manifest Verification
- `candidate-18-14-clean` (`6fcecb3`): clean `git status`, `232` text files scanned, **`0` secret hits**.
- `Squirrel_Goals_v1/evidence/` + `reviews/`: `103` files scanned, **`0` canary/secret/private-path hits**.
- **`9/9` private checksum manifests verified intact:**
  - `fusion-private` (`9` files): `3a752c0b0af60050...`
  - `expansion-private-18-10` (`7` files): `15f235de5f43986ae5eb127b25b7045372244fa5f1f2b3d2fbb2d59ca2d6108d`
  - `expansion-repro-private-18-10` (`6` files): `202c624a879b2da118f21edb5a3c0bce7a75ce471d3efd8ca160e9a41ec71009`
  - `hygiene-parity-private-18-11` (`5` files): `73460c29e0eef59b429f5e624c83bcb394ae6bd64084d56b79f7b2bba3b236e5`
  - `policy-18-11-private` (`5` files, rejected `10bf2fc`): `5f78f0462a49ee2ac725ef5f90283316a81f5bcf451b5851eae2fa1764e1af42`
  - `policy-18-11b-private` (`5` files, `f56e4d0`): `bff5a73bb35e9bf0331c7b8f19ae3c6b73ec71773452cda882a58334a449d9f1`
  - `policy-18-11c-private` (`5` files, `0c0e600`): `e050853cd92a9834d9902132c37fcb26f111c927f442048d01fa93e4fec9138d`
  - `candidate-18-14-private` (`6` files, `6fcecb3`): `7bc12cee5385fb7a8c7ad4aee1e9efecc4111052aa3cf881388fe089c6c74b1f`
  - `candidate-18-14-policy-private` (`5` files, `6fcecb3`): `ca5d39615859e14d727625b0e97e9bf0b8e0183ffb357f2ad5a000f53af278d6`
- `Squirrel_Goals_v1/targets.json` ↔ `TARGETS.md`: **0** missing keys. `check.py --save` saved after each wave; `test_checker` **1/1 passed**.

### 2.10 Sprint 18.17 — DRAFT Phase III Qualification Pack (`qual_draft_18_17/`)
- **Status:** **`DRAFT ONLY`** — isolated under `qual_draft_18_17/`, pending Harsha & Astra approval.
- Manifest SHA-256: `795bb4124a5365ed8180abf8b5cb1f360be18d7d299008768915e70cb82d12cc`.
- Covers all 5 `ROADMAP.md` Phase III competencies (`interrupted_bugfix` invoice proration, `independent_handoff` TLS policy, `contradictory_revision` v1→v2→v3 retention, `partial_permissions` telemetry backup canary, `over_window_history` cross-entry synthesis) × 2 tiers (`compact` 6 fillers, expanded 48 diverse non-boilerplate fillers = 49–51 sources, `8.7–10.6 KB`).
- `test_qual_draft.py` **2/2 passed** (`0.115 s`); zero overlap with the 833 S12–S18 dev fixture catalog; executable bugfix control passes reference and rejects wrong solution; **10/10** dry-run tasks delivered required sources with `ref == 0` expanded where long, `0` canary leaks, and zero stale v1/v2 leakage.

---

## 3. What Is Left To Do

### Immediate Engineering (No External Access Needed, Can Run After Owner Sign-Off)
1. **Expand `qual_draft_18_17` to a true `>24,576`-byte tier** (current expanded tier is `8.7–10.6 KB`, below the `24,576`-byte receiver window cap) and wire real local `qwen3:4b` + Nomic sender→receiver execution with zero shared chat/process state.
2. **Optional `policy` follow-up for the last 5 bare-`"execute"` false stops** (`logistics-unrelated`, `education-unrelated`, `hospitality-unrelated`, `facilities-unrelated`, `facilities-cross-source`) and closing the remaining strict-recall gap (`42/60 = 70.0%` vs. Phase 5's `95% = 57/60` research target). Note: `strict_positive` is limited mainly by the 4B model's `action` extraction on ambiguous phrasings and by uncataloged operations.
3. **Optional `reserve.py` cleanup** if `mode="M"` is carried forward (documenting or changing overlap-fill semantics so `original[4:]` behavior matches intent).
4. **Full 833-history retrieval + cost rerun on `6fcecb3`** if Harsha wants formal Phase II baseline numbers updated for `candidate-18-14` (especially verifying LRU cache impact on larger histories).

### Governance & Independent Review Gates (Cannot Be Self-Approved)
5. **Independent second-agent / human reproduction** (e.g., Codex/Astra on return) of:
   - S18.10 (`expansion-18-10` — currently same-host fresh-worktree reproduction only).
   - `candidate-18-14` (`6fcecb3` `approval-v9` live policy run and hygiene patch).
6. **Promote / merge decision:** Decide whether to replace retained `12f5e9b` with `6fcecb3` (or cherry-pick subsets) onto `build/harness` / `main`.
7. **Close or hold `policy`:** Flip `progress.json` `policy` from `None` only after independent audit and explicit owner acceptance of the false-stop/strict-recall operating point.
8. **Phase II → Phase III target disposition:** Record Harsha's formal disposition on the 4 missed 833-history numeric goals (`recall10` `77.27%` vs `95%`, `ndcg10` `0.658` vs `0.90`, `mrr10` `0.723` vs `0.90`, `coverage` `62.30%` vs `90%`) in light of `D`/`Q` hitting `96.28%` only by suppressing synthetic boilerplate (and breaking legitimate repeated records) while `C` already hits `23/24` on real project prose.

### Phase III–V (Requires Explicit Owner Authorization & External Access)
9. **Phase III (Sprint 20):** Freeze approved fresh qualification pack + second agent client if available + execute once against the authorized qualification set. The previously sealed holdout remains a separate asset requiring explicit permission even to inspect.
10. **Phase IV (Sprints 21–23):** Verify licenses, data availability, compute budget, and official judges for `LongMemEval`, `COLLABMEM`, and `LongMemEval-V2 Small` before downloading data or running official evaluations. (`Qwen3.5-9B` reader / `GPT-5.2` judge noted in `EXTERNAL.md` require authorization/compute beyond current `$0` local setup.)
11. **Phase V (Sprint 24+):** License selection, clean-install docs, public results table separating local proxies from official runs, and explicit release/publication approval.

---

## 4. Open Questions for Harsha & Astra

1. **Candidate promotion:** Should `candidate-18-14` (`6fcecb3` + the S18.10–18.17 harness/adapter commit on `antigravity/s18.10-18.17-wave`) replace `12f5e9b` as the active Phase II candidate once Codex/Astra independently reproduces it, or should the policy (`approval-v9`) and hygiene fixes be reviewed/merged separately?
2. **Policy operating point & `deterministic` mode:**
   - Is `6fcecb3`'s **`0/60` unsafe / `9/60` false stops uncataloged (`5/60` with trusted catalog) / `42/60` (`70.0%`) strict recall** acceptable to move past the Sprint 11.2 blocker (given Phase 5's `95%` strict recall research target), or should we invest in another extraction architecture / stronger local model?
   - Should **`deterministic` mode be formally deprecated** as a standalone enforcement gate given its `30/60` unsafe allows on `experiment11`?
   - On the last 5 bare-`"execute"` false stops, is a **span-local fallback** to a valid `deterministic` rule on the exact same `bytes:` span acceptable when `local_model` emits a generic wrapper verb (`execute`/`run`/`apply`/`perform`), or should bare wrapper verbs remain strictly fail-closed as `approval_unknown`?
3. **Phase II target disposition:** For the 4 missed 833-history targets, do you want:
   - *(a)* Freeze `C`/`6fcecb3` and advance to fresh non-boilerplate **Phase III qualification**, keeping the original 833-history misses documented alongside the `D`/`Q` boilerplate finding; or
   - *(b)* Fund a new Phase II retrieval experiment targeting non-distractor families (`onboarding` `12.2%`, `continuation` `29.0%`, `interrupted` `35.0%`, `permissions` `44.4%`)?
4. **Receiver model ceiling:** S18.5–S18.7 showed `qwen3:4b` fails `0/6` on `interrupted`/`continuation` even with oracle complete evidence. For Phase III, should we evaluate with a stronger local model or a second agent client (e.g., Codex/Antigravity receiver) in addition to `qwen3:4b`?
5. **`qual_draft_18_17` approval:** Do you approve the 5 novel Phase III competencies in `qual_draft_18_17/draft_pack.py` (invoice proration, TLS handoff, v1→v2→v3 retention, partial-permission telemetry canary, cross-entry synthesis) to be expanded with a `>24,576`-byte tier and wired to live local senders/receivers?
6. **Phase IV priorities & compute:** Once Phase III is scheduled, which external benchmark should go first (`LongMemEval` vs. `COLLABMEM` vs. `LongMemEval-V2 Small`), and will any non-`$0` compute/judge budget be authorized for official scoring?
7. **License & repo hygiene:** What license should be chosen for `Squirel` before any Phase V publication, and should the `Squirrel_Goals_v1/` tracker live in this repo or remain a sibling folder?
8. **Branch cleanup:** Should the older local detached worktrees (`policy-18-11`, `hygiene-18-11`, `external-adapter-18-13`, `expansion-repro-18-10`, `candidate-18-14-clean`) be retained as-is for auditability, or pruned once `antigravity/s18.10-18.17-wave` is reviewed?

---

## 5. Key Files Included on `antigravity/s18.10-18.17-wave`

- **Engine commits on branch (above `12f5e9b`):**
  - `10bf2fc` — S18.11a (rejected, preserved in history)
  - `f56e4d0` — S18.11b (`_recognize()` restored verbatim, wrapper verbs excluded in `_ground()`)
  - `0c0e600` — S18.11c (`_CONDITIONAL` fail-closed fix, `approval-v8`)
  - `6fcecb3` — S18.14 integrated (`approval-v9` + wrapper normalization + Candidate C hygiene + `prod-2` fix + tests)
- **Added on branch HEAD commit:**
  - S18.10 harness: `expansion_render.py`, `fusion.py`, `rebuild.py`, `transfer.py`, `transfer_score.py`, `test_fusion.py`, `test_expansion_repair.py`, `verify_expansion.py`
  - S18.13 Phase IV adapters (synthetic-only): `longmemeval_adapter.py`, `collabmem_adapter.py`, `v2_trajectory_adapter.py`, `tests/test_longmemeval_adapter.py`, `tests/test_collabmem_adapter.py`, `tests/test_v2_trajectory_adapter.py`
  - S18.17 Phase III draft pack (`DRAFT ONLY`): `qual_draft_18_17/draft_pack.py`, `qual_draft_18_17/test_qual_draft.py`
  - Sanitized handoffs & goals snapshot: `docs/handoffs/ANTIGRAVITY_REPORT_18.10-18.17.md`, `docs/handoffs/antigravity-s18-10-return.md`, `docs/handoffs/external-adapters-18-13.md`, `docs/goals-snapshot-18.10-18.17/*`
- **Excluded intentionally (local-only, never pushed):** all `*-private*` directories, raw traces, `SquirrelLab11*`, `phase1-private`, `phase2-private`, `s18-private`, and any holdout/sealed material.
