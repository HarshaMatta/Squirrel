# Sprint 18.18 • Technical Verification & Phase II Closeout Review

**Date:** 26 December 2026  
**Reviewer:** Antigravity *(owner-superseded execution of Astra/Sol tasks per Harsha's explicit instruction — **same agent/host as `c27e211`/`6fcecb3`; not a separate third-party agent**)*  
**Branch reviewed:** `antigravity/s18.10-18.17-wave` · Frozen HEAD: `c27e2113c60feeeb533e8ac1cb6512a690846a7f`  
**Retained baseline:** `12f5e9b5a4e8ec774699db1bec94ddee9d6a9524` (Candidate **C**)  
**Proposed engine:** `6fcecb395d121cd2ffbd71e957e03b5765deaff8`  
**Incremental spend:** `$0` · **No engine edits, no holdout access, no external benchmarks, no merge, no push, no promotion, no phase advancement.**

Supporting deliverables: [REPRODUCTION_SCORECARD_18_18.json](REPRODUCTION_SCORECARD_18_18.json) · [BENCHMARK_VALIDITY_18_18.md](BENCHMARK_VALIDITY_18_18.md) · [PHASE_III_READINESS_18_18.md](PHASE_III_READINESS_18_18.md)

---

## Task 1 — Candidate Integrity (Line-by-Line Diff Audit of `12f5e9b..6fcecb3`)

Total engine diff: `5 files changed, 64 insertions(+), 28 deletions(-)` (`candidate.py`, `lookup.py`, `scoped.py`, `memengine/v2/hybrid.py`, `memengine/v2/approvals.py`).

| Area | Verification Result | Notes / Edge Cases Found |
|---|---|---|
| **`approval-v9` (`approvals.py`)** | **Pass (with 1 low-severity note)** | `_recognize()` restored byte-for-byte from `12f5e9b`. `_INDEX_VERSION` bumped to `approval-v9`. `conditional_unmet` keeps `if`/`unless`/`except`/`provided that`/`only when` strictly fail-closed. **Low note:** bare `"when"` (without `"only when"`) is not in `_CONDITIONAL`; if `_ground()` mislabels a bare-`"when"` clause as concrete `pending`, that op stays blocked (`missing_approval`, safe) but a *separate* ungrounded op in the same record relies on `_ground()` coverage. |
| **Trusted operation binding** | **Pass** | `operation_applicability()` untouched; only trusted application `approval_operations` / `approval_aliases` can mark a rule `confirmed_unrelated`. |
| **Wrapper normalization** | **Pass** | Strips leading `execute`/`run`/`apply`/`perform` **only** when `len(parts) == 2`, `parts[1] not in _TEXT_ACTION_STOP`, and verbatim `occurs(action)` already passed on the original clause. Bare `"execute"` remains untouched and fail-closed. |
| **Candidate C retrieval hygiene** | **Pass** | `lookup.parse_request()` parses JSON once with `_unique` duplicate-key rejection and excludes `region`/`environment` (fixes `"prod-2"` collision). `scoped.py` reuses `parse_request()` and supports hyphen/digit scopes (`us-east-1`, `prod-2`). `LookupIndex.search` preserves `_borrowed=None` and returns `keyword_fallback` cleanly for direct `service.call` callers while `candidate.search` still raises `RuntimeError`. **Minor note:** on `mode="M"`, if query 1 succeeds and query 2 hits fallback, query 1's properly partitioned `pending` vectors are still published under the auth/fingerprint recheck while `status="keyword_fallback"` surfaces the warning — safe. |
| **Cache correctness & invalidation** | **Pass** | `self.cache.move_to_end(key)` executes strictly inside `with self.lock:`. All invalidation paths (`invalidate_actor`, `invalidate_actors`, `invalidate_source`, `invalidate_revision`) and `_borrowed` full-partition checks remain intact. |
| **Permission & provenance preservation** | **Pass** | `candidates.signature` adds `and node.evidence` guard matching `content_key` and `_tie_key`. No permission checks weakened. |
| **S18.10 `expansion_render.py` & scorer** | **Pass** | Uses `"ref" in item`, `type(ref) is int and ref >= 0` (rejects `bool`/`str`/`float`/`None`/negative before lookup), one-time per-session redemption, current freshness, nested `evidence["revision"]`, exact UTF-8 equality, timing outside hashing. |

---

## Task 2 — Clean-Worktree Reproduction Scorecard

| Check | Scope | Result | Provenance |
|---|---|---|---|
| Full `tests/` suite (`c27e211`) | Clean detached worktree `review-18-18-c27e211` | **372/372 passed** (`8.685 s`) | Re-executed in S18.18 |
| Targeted 16-module suite (expansion, fusion, policy, permissions, privacy, cache, graph, grounding, gate2) | Clean detached worktree `review-18-18-c27e211` | **100/100 passed** (`1.854 s`) | Re-executed in S18.18 |
| Guarded `policy_review.py` (`c27e211`) | Clean detached worktree `review-18-18-c27e211` | **120/120 twins, 32/32 probes, 0 false allow, 0 false block, 0 leaks, 0/24 mismatches** | Re-executed in S18.18 |
| `independent_probes.py` (`c27e211`) | Clean detached worktree `review-18-18-c27e211` | **7/7 passed** (`0.450 s`) | Re-executed in S18.18 |
| **S18.15 end-to-end `Service` trusted catalog** (`6fcecb3`) | `frozen.run(factory=Service(..., approval_operations=domain_ops))` (exact saved live `qwen3:4b` responses) | **Without catalog: `0/60` unsafe, `9/60` false stop, `42/60` strict. With domain catalog: `0/60` unsafe, `5/60` false stop (`−68.8%` vs S11.2's `16/60`), `42/60` strict, `0` disclosures** | Re-executed in S18.18 |
| **833-history functional equivalence** (`6fcecb3` vs `12f5e9b`) | All 833 dev fixtures (`with_request_json = 242`) | **`expand_changed = 0`, `scope_values_changed = 0`** | Re-executed in S18.18 |
| **24-query live Nomic parity & latency** (`6fcecb3` vs `12f5e9b`) | Fresh stores, pinned local Nomic | **`24/24` byte-identical bodies, `24/24` identical IDs, `57,866` tokens; ingest `87.19/156.57 ms`, cold `492.50/997.31 ms`, warm `24.33/32.12 ms` (vs `C`: `82.87/170.68`, `482.10/1,036.72`, `25.50/32.87`)** | Re-executed in S18.18 |
| **S18.10 live 48-search repair** | `expansion-18-10` & `expansion-repro-18-10` | **48/48 completed, 24/24 rank parity, 23/24 delivery, 7 recoveries, 0 losses, 0 exposures** | Inherited S18.10 (two clean runs, exact match) |
| **S18.14 live 240-case `approval-v9`** | `candidate-18-14-clean` (`6fcecb3`) | **`exp11-hybrid`: `0` unsafe / `2` false stop / `5` unres / `−15.0%` out tok; `frozen-hybrid`: `0` unsafe / `9` false stop / `42/60` strict / `1` unres / `−13.7%` out tok** | Inherited S18.14 (pinned `qwen3:4b`) |
| Python 3.11 & 3.14 targeted portability | `candidate-18-14` (`6fcecb3`) | **35/35 on Python 3.11, 35/35 on Python 3.14** | Inherited S18.14 |
| Full 833-history embedding rerun on `6fcecb3` | — | **Not repeated** (covered by 833/833 functional equivalence + 24/24 live Nomic parity) | Explicit gap |

---

## Tasks 3 & 4 Summary
- **Benchmark validity** ([BENCHMARK_VALIDITY_18_18.md](BENCHMARK_VALIDITY_18_18.md)): The 4 missed Phase II numeric targets combine **strong synthetic boilerplate/confounding artifacts** (`D`/`Q` hitting `96.28%` while breaking legitimate repeated records; `326/326` linked assertions relevant by construction) with **genuine non-distractor retrieval gaps** (`onboarding` `12.2%`, `continuation` `29.0%`, `interrupted` `35.0%`, `permissions` `44.4%`) and a **clear `qwen3:4b` receiver ceiling** (`0/6` under oracle complete evidence). Crucially, existing "long" histories still let raw chronology fit `1,478/1,478` gold facts.
- **Phase III readiness** ([PHASE_III_READINESS_18_18.md](PHASE_III_READINESS_18_18.md)): Design-only Sprint 19 protocol with progressive ladder T0 (`4–8 KB`) → T1 (`32–48 KB`) → T2 (`128–256 KB`) → T3 (`~1 MB`), hard negative repeated-record & irrelevant-link controls, visible-spec sufficiency auditing, dual-capability receivers, strong BM25/dense/hybrid/raw-truncation/Markdown/oracle baselines, and strict `expansion_render.py` rendering.

---

## Six Required Conclusions

1. **Which candidate should be retained?**  
   **Recommend promoting `6fcecb3` (`candidate-18-14`, engine of `c27e211`) to replace `12f5e9b` upon Harsha's approval.** It is strictly better on policy (`−43.8%` to `−68.8%` false stops, `+15.0 pp` strict recall, `−96.6%` unresolved, `−13.7%` to `−15.0%` tokens, `0` unsafe), strictly cleaner on hygiene (`prod-2`/`us-east-1`, LRU cache, fallback safety, `node.evidence` guard), and **100% functionally equivalent** on all 833 dev fixtures + **24/24 byte-identical** on live Nomic retrieval. Until Harsha approves promotion, `progress.json` keeps `candidate: 12f5e9b` unchanged.

2. **Which reported improvements reproduce?**  
   All tested claims reproduced cleanly: `372/372` `tests/`, `100/100` permission/policy/expansion regressions, `120/120` guarded twins & `32/32` probes (`0/0/0`), `7/7` independent probes, **S18.15 end-to-end `Service` trusted catalog (`0/60` unsafe, `9 → 5/60` false stops)**, **`0/833` retrieval-path diffs**, and **`24/24` byte-identical live Nomic parity/latency** (warm P95 `32.12 ms`, cold P95 `997.31 ms`). Full 833-history embedding rerun was not repeated and is explicitly marked unrun.

3. **Which weaknesses remain material?**
   - **5 remaining bare-`"execute"` `frozen-hybrid` false stops** (safe fail-closed `approval_unknown`) and `strict_positive = 42/60 (70.0%)` vs. Phase 5's `95%` research goal.
   - **Standalone `deterministic` approval mode** (`30/60` unsafe allows on `experiment11`) — should be formally deprecated as a standalone enforcement gate.
   - **Non-distractor Phase II retrieval gaps** (`onboarding` `12.2%`, `continuation` `29.0%`, `interrupted` `35.0%`, `permissions` `44.4%`).
   - **`qwen3:4b` receiver ceiling** (`0/6` on `interrupted`/`continuation` even with oracle complete evidence).
   - **No truly over-window (`>>24,576` bytes) qualification evidence yet.**
   - **Same-agent/same-host verification caveat** (owner-superseded; no separate third-party agent has run yet).

4. **Is continued Phase II optimization justified?**  
   **No.** Stop adding ranking algorithms against the 833-history synthetic set. We already spent 17+ subdivisions of Sprint 18 internally, and optimizing further risks overfitting to synthetic boilerplate while starving the real milestone (over-window continuation).

5. **Is the candidate ready for owner consideration for Phase III?**  
   **Yes — ready for Harsha's consideration to close Phase II (with the 4 numeric misses and `deterministic`-mode deprecation formally recorded) and enter Sprint 19 qualification infrastructure building.** Promotion of `6fcecb3` and Phase III entry remain Harsha's explicit decision.

6. **What single engineering task should happen next?**  
   **Build Sprint 19's progressive long-context qualification generator & harness** (`T0: 4–8 KB`, `T1: 32–48 KB`, `T2: 128–256 KB`, `T3: ~1 MB`) with genuinely diverse non-boilerplate prose, legitimate repeated records, irrelevant `requires` links, pre-audited visible input specs, real separate sender→receiver runs, oracle controls, and a stronger second receiver alongside `qwen3:4b`. *(Keep the sealed holdout completely closed.)*
