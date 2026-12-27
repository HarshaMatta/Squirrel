# Autonomous Phase II build wave • Sprints 18.11–18.14

26 December 2026 · Antigravity · Retained candidate **C** `12f5e9b5a4e8ec774699db1bec94ddee9d6a9524` preserved untouched · `$0` incremental spend · Phase III remains on hold

## Integrated proposed candidate: `candidate-18-14` (`6fcecb395d121cd2ffbd71e957e03b5765deaff8`)

Detached worktree: `SquirrelSprintWork/candidate-18-14` (based on `0c0e600` ← `f56e4d0` ← `10bf2fc` ← `12f5e9b`). **Not merged, not promoted, and does not alter `progress.json` `candidate` or `policy: null`.**

Combines all verified non-ranking improvements from this session:
1. **Policy-gate grounding repair (`approval-v9`):** Restored `_recognize()` verbatim from `12f5e9b`, excluded wrapper verbs in `_ground()`, kept `_CONDITIONAL` strictly fail-closed on conditional keywords while removing redundant `unresolved_recognition` only when unconditional `pending`/`revoked` concrete ops are grounded, normalized 2-word `"execute <op>"` → `"<op>"` in `_ground_candidates()` (leaving bare `"execute"` untouched and fail-closed), and added 3 regression tests in `tests/test_approval_sprint_11.py`.
2. **Candidate C hygiene fixes (`hygiene-18-11`):** Single-pass `lookup.parse_request()` excluding `region`/`environment` (fixing `"prod-2"` ambiguity collision, `0` changes across 833 dev fixtures), `scoped.py` hyphen/digit region/env regex, `LookupIndex.search` `_borrowed=None` & clean `keyword_fallback` degradation for direct `service.call` callers (preserving `candidate.search` strict failure), `candidates.signature` `and node.evidence` guard, and true LRU `move_to_end` in `Index.cache`.
3. **S18.10 measurement-repair harness (`expansion-18-10`):** `expansion_render.py` and `test_expansion_repair.py`.
4. **Phase IV offline adapter scaffolds (`external-adapter-18-13`):** `longmemeval_adapter.py`, `collabmem_adapter.py`, and `v2_trajectory_adapter.py` (synthetic validation only; zero external data or official scores claimed).

## Scorecard across the wave

| Workstream | Worktree / Commit | Key Verification | Status |
|---|---|---|---|
| **S18.10** transfer repair | `expansion-18-10` (`12f5e9b`) | `95/95` tests; `48/48` live searches; `24/24` rank parity; `23/24` delivery; `0` losses | **Confirmed** |
| **S18.10 repro** | `expansion-repro-18-10` (`12f5e9b`) | `48/48` identical ranks, deliveries & card hashes (same host, fresh worktree) | **Confirmed** |
| **S18.11a** policy attempt | `policy-18-11` (`10bf2fc`) | `experiment11-hybrid` `unsafe = 1` (reverted `_recognize()`) | **Rejected** |
| **S18.11b** policy attempt | `policy-18-11` (`f56e4d0`) | `0` unsafe both banks; `frozen-hybrid` strict `33/60 → 42/60` | Superseded |
| **S18.11c** policy candidate | `policy-18-11` (`0c0e600`) | `0` unsafe both banks; `frozen-hybrid` false stops `16 → 10 (−37.5%)`, strict `42/60 (+15.0 pp)`, unresolved `29 → 1 (−96.6%)`, out tokens `−13.7%` | **Verified** |
| **S18.12** hygiene + `prod-2` | `hygiene-18-11` (`12f5e9b`) | `833/833` dev fixtures (`0` changed), `365/365` tests, `48/48` S18.10 parity | **Verified** |
| **S18.13** Phase IV adapters | `external-adapter-18-13` (`12f5e9b`) | `364/364` tests; Py 3.11 & 3.14 `4/4` each | **Scaffolded** |
| **S18.14** integrated | `candidate-18-14` (`6fcecb3`) | **Py 3.12 `372/372` + `38/38`; Py 3.11 `35/35`; Py 3.14 `35/35`; live `approval-v9` (`0` unsafe both banks, `frozen-hybrid` false stops `16 → 9` `−43.8%`, strict `33/60 → 42/60` `+15.0 pp`, unresolved `29 → 1` `−96.6%`, `exp11` unresolved `14 → 5`, out tokens `−13.7%` to `−15.0%`); guarded policy `120/120` twins & `32/32` probes (`0/0/0`); `independent_probes` `7/7`; live S18.10 parity `48/48` identical** | **Ready for owner review** |

## Honest self-assessment & remaining gaps

- **What improved strongly:** Policy grounding reliability (`16 → 9` false stops, `7/8` cross-source recovered, `+15.0 pp` strict recall, `−96.6%` unresolved, `−13.7%` to `−15.0%` tokens, `0` unsafe across 240 live cases + 304 guarded independent trials), Candidate C real-world robustness (`prod-2`/`us-east-1`, LRU cache, fallback handling, `node.evidence` guard), measurement integrity (`ref == 0` fixed & reproduced), and Phase IV readiness (all 3 adapter scaffolds tested with label isolation).
- **What is NOT yet done / requires Harsha or external access:**
  1. **Independent second-agent / human sign-off** (all runs above are Antigravity on the same host).
  3. **Phase II numeric target disposition** (`recall10` `77.27%` vs `95%`, `ndcg10` `0.658` vs `0.90`, `mrr10` `0.723` vs `0.90`, `coverage` `62.30%` vs `90%`) and **Sprint 11.2 `policy` sign-off** (requires owner decision after reviewing `0c0e600`/`6fcecb3`).
  4. **Phase III / IV external runs:** Blocked on Harsha approval and (for external benchmarks) dataset/judge access.
