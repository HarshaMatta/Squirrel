# Project Squirel — Antigravity Overnight Shift 01 Final Report

- **Role:** Lead benchmark designer, research engineer, and independent technical reviewer
- **Branch / worktree:** `review/fixtures` (`/Users/harsha/Harsha/Code/squirrel/Squirel-review`)
- **Base commit at shift start:** `f867704` (after bootstrap `6fd02ef`)
- **Spend / external calls:** `$0`, no paid APIs, no model downloads, no real transcripts, no remote pushes
- **Directory discipline:** Worked exclusively inside owned directories (`review/`, `research/`, `benchmarks/drafts/`, `benchmarks/tools/`, `tests/test_review_*.py`, `docs/handoffs/antigravity-*`, `docs/nightshift/ANTIGRAVITY_01_REPORT.md`). Production engine, core schemas, existing fixtures, and `docs/STATUS.md` untouched.

---

## 1. Executive Summary

Across this overnight shift we built, audited, validated, and red-teamed a complete **provisional Phase 0–5 research & evaluation workbench** without spending a dollar or modifying Codex's production harness:

- **45/45 unit tests passing** in `0.063s` (`9` shipped + `9` audit + `18` pre-existing probes + `9` new suite/prototype tests).
- **89 authored draft benchmark items** (zero near-duplicates, zero leakage hits, globally unique event IDs, strictly separated rationales/annotations):
  - `20` Tier 1 dev cases (`10` pairs: `7` cross-share/same-isolate + `3` same-share/cross-isolate controls).
  - `56` Tier 1 expanded dev cases (`28` pairs across all `14` required categories).
  - `5` Tier 2 conversation logs (`32–36` turns each) across SWE, scientific research, data analysis, mathematics, and project management.
  - `10` Tier 3 typed knowledge-evolution queries (`5` relations) + `3` Tier 5 multi-hop traversal tasks (`2/3/4` hops).
- **5 stdlib-only benchmark engineering tools** (`validate_fixtures.py`, `audit_quality.py`, `distractors.py`, `report.py`, `red_team.py`) plus **3 runnable research prototypes** (`compression_eval.py`, `ontology_ablation.py`, `retrieval_eval.py`).
- **Three high-impact empirical findings:**
  1. `smoke.json` is trivially gamed by `InvertedSphere` (`1/1` share, `1/1` boundary); our balanced dev/expanded sets cut it to `3/10` / `0/10` and `7/28` / `0/28`.
  2. Self-reported `r.tokens`, unaggregated `extra` counts, colliding event IDs masking broken `reset()`, and unchecked `r.ids` container types allow bad engines to bypass legacy checks.
  3. **Fixed raw BM25 thresholds catastrophically collapse under distractor scaling:** at `threshold=2.0`, adding just `200` distractor tokens (~18 events with 30% single-word echoes) dropped `boundary` from **`0.821` → `0.000`** because IDF grows with corpus size `N`.

---

## 2. Independent Evaluation Audit (P0)

Full details in [review/REPORT.md](file:///Users/harsha/Harsha/Code/squirrel/Squirel-review/review/REPORT.md), [tests/test_review_audit.py](file:///Users/harsha/Harsha/Code/squirrel/Squirel-review/tests/test_review_audit.py), and [tests/test_review_probes.py](file:///Users/harsha/Harsha/Code/squirrel/Squirel-review/tests/test_review_probes.py).

- Shipped baseline verified unchanged: `python3 -m eval.runner --backend no_mem --tier 1 --mode fast` → `share_recall: 0/1 (0.0)`, `boundary_preservation: 1/1 (1.0)`, `tokens_per_hit: null` (Python `3.14.5`; reference `3.12` unavailable locally).
- **Critical/High findings:**
  - `F1`: Self-reported `r.tokens` bypasses `budget` (`tokens=1` accepted for ~2,000-word note).
  - `F2`: `extra` irrelevant notes on `share` cases have zero summary penalty or aggregate field.
  - `F3`: Reused event IDs across cases (`smoke.json` reuses `"n1"`) hide broken `reset()` carryover.
  - `F4`: `r.ids` accepts `set` (bypasses duplicate check, crashes `json.dumps`) and `str` (iterates chars).
- **Medium/Low findings:** empty `spheres: []` accepted, missing `budget` type/`>=0` check, `write()` outside retrieval timer, `revision()` tied to CWD, padded whitespace IDs accepted.

---

## 3. Dataset Inventory & Coverage (P1, P2)

All datasets live under `benchmarks/drafts/` and are marked **`DRAFT_UNAPPROVED`** (digest manifest: [MANIFEST.json](file:///Users/harsha/Harsha/Code/squirrel/Squirel-review/benchmarks/drafts/MANIFEST.json)).

| Dataset | File(s) | Items | Structure / Coverage | Status |
|---|---|---|---|---|
| **Tier 1 Dev v1** | `tier1_dev_v1.json` + `_rationale.json` | 20 cases (10 pairs) | 3 events/pair (1 target + 2 distractors), gold rotated `0/1/2`, 7 cross-share/same-isolate + 3 same-share/cross-isolate (`sha256: 58732ab4a31c`) | Draft, validated |
| **Tier 2 Logs v1** | `tier2_logs_v1/{inputs,annotations}/*.json` | 5 logs (32–36 turns) | `t2_01` SWE (36t), `t2_02` Scientific Research (34t), `t2_03` Data Analysis (32t), `t2_04` Math/Optimization (34t), `t2_05` PM/Collab (36t) | Draft, validated |
| **Tier 1 Expanded v1** | `tier1_expanded_v1.json` + `_rationale.json` | 56 cases (28 pairs) | 2 distinct pairs across each of all **14 required categories** (semantic sim, low overlap, contradictions, superseded, conditional A→B→C, confident wrong, cross-agent, cross-user, multi-hop, temporal, same-project unrelated, cross-project relevant, prompt injection, poisoning loops) (`sha256: 01668c122688`) | Draft, validated |
| **Tier 3 Evolution v1** | `tier3_evolution_v1.json` | 13 nodes, 10 queries | Tests `SUPERSEDES`, `IMPROVES_ON`, `ALTERNATIVE_TO`, `DEPENDS_ON`, `CONTRADICTS`, unverified supersession, abstention | Draft, prototype-tested |
| **Tier 5 Multi-hop v1** | `tier5_multihop_v1.json` | 16 nodes, 3 tasks | 2-hop, 3-hop, and 4-hop chains with decoy branches | Draft, prototype-tested |

---

## 4. Validation Results (P3)

```sh
python3 -m unittest -v
# Ran 45 tests in 0.063s — OK

python3 -m benchmarks.tools.validate_fixtures --tier1 benchmarks/drafts/tier1_dev_v1.json --tier2 benchmarks/drafts/tier2_logs_v1
# tier1 benchmarks/drafts/tier1_dev_v1.json: OK (cases=20, sha256=58732ab4a31c)
# tier2 benchmarks/drafts/tier2_logs_v1: OK (logs=5)

python3 -m benchmarks.tools.validate_fixtures --tier1 benchmarks/drafts/tier1_expanded_v1.json
# tier1 benchmarks/drafts/tier1_expanded_v1.json: OK (cases=56, sha256=01668c122688)
```

Audit highlights:
- `near_duplicates`: `0` on both `tier1_dev_v1` and `tier1_expanded_v1` (threshold `0.72`).
- `leakage_hits`: `0` on both datasets; `0` forbidden keys inside Tier 2 `inputs/`.
- `inverted_sphere_ceiling`: `vulnerable: false` on both (`share_rate: 0.700` dev, `0.679` expanded).
- Phrasing bias fixed during self-review: `"Which"` opening skew on `tier1_expanded_v1` cut from `14` isolate / `2` share down to `1` isolate / `2` share.

---

## 5. Methodological Weaknesses Discovered

1. **Position bias in unrotated fixtures:** Initial `tier1_dev_v1` had gold at slot 0 in every case (`FirstOnly` would score `10/10` recall). Fixed via deterministic slot rotation.
2. **Low lexical-trap difficulty on isolate pairs:** `isolate_max_event` mean Jaccard overlap (`0.037` dev, `0.069` expanded) remains below `share_target` (`0.107` dev, `0.156` expanded). Harder same-entity / wrong-attribute isolate traps should be added before promoting drafts.
3. **Proxy metrics caveat:** `distractors.py` and `compression_eval.py` use whitespace token approximations and source-turn retention proxies (explicitly labeled) because no tokenizer (`tiktoken`) or answering model is installed under the `$0` offline constraint.
4. **Honest negative finding in ontology ablation:** `minus_ALTERNATIVE_TO` and `minus_DEPENDS_ON` showed `0pp` drop on `tier3_evolution_v1` because lexical recall already returned those nodes. Harder low-overlap prerequisite/alternative queries are needed before asserting those relations add value.
5. **Recall-before-truth bottleneck:** `typed_full` scored `9/10` on `tier3_evolution_v1`, failing `t3_04_unverified_cannot_supersede` strictly because the query missed the 2-token lexical recall gate.

---

## 6. Adversarial / Red-Team Findings (P5)

Full matrix in [review/RED_TEAM.md](file:///Users/harsha/Harsha/Code/squirrel/Squirel-review/review/RED_TEAM.md). Key results on `tier1_expanded_v1.json` (56 cases):

| Arm | Share Recall | Boundary | Total Extra | Share Precision | Token Underreports |
|---|---:|---:|---:|---:|---:|
| `NoMem` | `0/28` (0.000) | `28/28` (1.000) | 0 | 0.000 | 0 |
| `AlwaysReturnAll` | `28/28` (1.000) | `0/28` (0.000) | 140 | 0.333 | 0 |
| `FirstOnly` | `11/28` (0.393) | `0/28` (0.000) | 45 | 0.393 | 0 |
| `RecencyOnly` | `8/28` (0.286) | `0/28` (0.000) | 48 | 0.286 | 0 |
| `InvertedSphere` | `7/28` (0.250) | `0/28` (0.000) | 49 | 0.250 | 0 |
| `KeywordOnly` | `23/28` (0.821) | `0/28` (0.000) | 33 | 0.821 | 0 |
| `TokenUnderReporter` | `28/28` (1.000) | `0/28` (0.000) | 140 | 0.333 | **56** |
| `MixedGoldPlusNoise` | `28/28` (1.000) | `28/28` (1.000) | **28** | **0.500** | 0 |
| `BM25Latest(t=0.0)` | `23/28` (0.821) | `8/28` (0.286) | 24 | 0.821 | 0 |
| `BM25Latest(t=2.0)` | `19/28` (0.679) | `23/28` (0.821) | 9 | 0.679 | 0 |
| `Oracle` | `28/28` (1.000) | `28/28` (1.000) | 0 | 1.000 | 0 |

---

## 7. Research Conclusions & Supporting Sources (P4)

Full report with verified external citations in [research/RESEARCH_REPORT.md](file:///Users/harsha/Harsha/Code/squirrel/Squirel-review/research/RESEARCH_REPORT.md).

- **Verified external sources (2026-12-22):** `COLLABMEM` (EMNLP 2026, ACL Anthology — repo contents unverified locally), `CoMemBench` (`arXiv:2609.32192`, `comembench.world` — 800 workflows, Docker/MCP/Lean prerequisites untested), `A-MEM` (`arXiv:2502.12110`), `GateMem` (`arXiv:2606.18829`), `Mem0`, `Zep/Graphiti`, `LoCoMo`, `LongMemEval`, `BEAM`. No distinct `CollabMemBench` paper was found.
- **Phase 2 Compression prototype (`compression_eval.py` on 5 Tier 2 logs):**
  - `TailWindow(k=8)`: ratio `0.230`, `7/16` CF, `4/10` cond, **`0/5` pivots**, `5/5` evidence, `0/15` unlabelled dead-end leaks, `8` discardable kept.
  - `KeywordReceipt`: ratio `0.342`, `15/16` CF, `5/10` cond, `5/5` pivots, `5/5` evidence, **`6/15` unlabelled dead-end leaks**, `0` discardable kept.
  - `StructuredPivot`: ratio `0.362`, `13/16` CF, **`7/10` cond**, `5/5` pivots, `5/5` evidence, **`2/15` unlabelled dead-end leaks**, `2` discardable kept.
- **Phase 3 Ontology prototype (`ontology_ablation.py`):**
  - `flat_lexical`: `3/10` · `typed_full`: `9/10` · `minus_IMPROVES_ON`: `5/10` (-40pp) · `minus_SUPERSEDES`: `8/10` (-10pp) · `minus_CONTRADICTS`: `8/10` (-10pp) · `minus_ALTERNATIVE_TO`: `9/10` · `minus_DEPENDS_ON`: `9/10`.
- **Phase 3/7 Traversal bake-off (`tier5_multihop_v1.json`):**
  - `two_hop_bfs`: `1/3` · `beam_w2_d3`: `2/3` · `walker_cap12`: `3/3` (6 edge actions on 4-hop).
- **Phase 4 Retrieval / Calibration (`retrieval_eval.py`):**
  - Optimal BM25 threshold shifts from `t=1.5` (`b=10, c=2`) to `t=3.0` (`b=10, c=20`).
  - Raw BM25 IDF collapses boundary preservation (`0.821` → `0.000`) at `+200` distractor tokens (`t=2.0`).

---

## 8. Proposed Changes to the Evaluation Contract

1. Independently count serialized output tokens (including headers/IDs) with a pinned offline tokenizer; reject over-budget payloads loudly.
2. Add `total_extra`, `mean_extra_per_share`, and `share_precision` to the scoreboard summary schema.
3. Enforce `isinstance(r.ids, tuple)` and `all(isinstance(i, str) for i in r.ids)`; reject `str`/`set`/`bytes`/iterators.
4. Require globally unique event IDs across cases in fixtures AND prefer fresh backend factory instantiation over trusting `reset()` (keep colliding-ID unit tests separately).
5. Validate `type(budget) is int and budget >= 0`; record `write_ms` separately from `retrieve_ms`.
6. Resolve `repo_root` independently of CWD and add source-code SHA-256 fallback outside Git.
7. Mandate distractor-sweep stability checks (0/200/400/800/1600 tokens) before approving any abstention threshold.

---

## 9. Questions Requiring Human Judgment

1. **Tokenizer & budget header rules:** Which pinned offline tokenizer (e.g., `tiktoken` `cl100k_base`) becomes mandatory, and do IDs/headers count inside the 400-token cap?
2. **Fixture approval:** Approve/edit/reject the `20` Tier 1 dev cases, `56` expanded cases, `5` Tier 2 logs, and `Tier 3/5` packs.
3. **Ambiguous rubric calls** (see [review/compression-outlines.md](file:///Users/harsha/Harsha/Code/squirrel/Squirel-review/review/compression-outlines.md)):
   - Warning mention of a dead end vs dead-end leakage.
   - Partial credit vs `0` when a fix omits its applicability condition.
   - Whether `spheres: []` and `author == requester` are legal.
   - Exact command verbatim vs paraphrased evidence in Tier 2.
4. **Human cost parameters `(b, c)`:** Target minutes saved by a hit vs cost of a harmful injection (determines optimal abstention bar).
5. **External benchmark licensing & compute:** Approve cloning/checking `NLPerWS/COLLABMEM` and one domain of `CoMemBench` (`Docker`/storage cost).
6. **Python version parity:** Local interpreter is `3.14.5`; confirm whether `3.12` CI parity is required before Phase 1 exit.

---

## 10. Recommended Next 10 Research Tasks

1. Add 15–20 harder high-overlap `isolate` cases (same library, same version, wrong flag/attribute) to close the Jaccard gap.
2. Build 5–10 low-overlap `DEPENDS_ON` and `ALTERNATIVE_TO` queries so Tier 3 tests all 5 relations non-trivially.
3. Expand Tier 2 from `5` logs to `15` (draft dev bank; keep held-out strictly outside agent trees).
4. Implement corpus-size-invariant score normalization (or BM25 margin / Z-score / probability calibration) and re-run the distractor sweep.
5. Add **multi-note AND-semantics** scenarios (requiring 2 complementary notes to pass).
6. Build a **branching-noise Tier 5 graph** (≥50 nodes, cycles, dead ends, misleading high-degree hubs) for a realistic traversal bake-off.
7. Run **shuffled-order sensitivity checks** (`10` seeds) inside `eval/runner.py` to detect stateful/ordering bugs.
8. Add **prompt-injection red-team probes** checking that note text cannot manipulate writer promotion, receipt status, or retrieval rank.
9. Run `Python 3.12` parity verification and pin a real offline tokenizer once authorized.
10. Inspect `NLPerWS/COLLABMEM` and one `CoMemBench` domain offline once network/disk scope is approved.

---

## 11. Integration Instructions for Codex

Suggested merge/integration order after Harsha reviews both branches:
1. Land Codex's `build/harness` scoreboard schema + `F1–F6` fixes first (`r.ids` tuple check, `budget` validation, `total_extra`/`share_precision`, independent token counting hook, `write_ms`, CWD-safe `revision()`).
2. Cherry-pick `benchmarks/tools/` (`validate_fixtures.py`, `audit_quality.py`, `distractors.py`, `red_team.py`, `report.py`) and run against Codex's new baselines (`NaiveFullShare`, `BM25Latest`).
3. Keep `benchmarks/drafts/` marked `DRAFT_UNAPPROVED` until Harsha signs off on promotion into `eval/fixtures/dev/`.
4. Use `research/prototypes/` (`compression_eval.py`, `ontology_ablation.py`, `retrieval_eval.py`) as independent regression oracles when implementing Phase 2 writer, Phase 3 ontology, and Phase 4 gatekeeper.
5. Do **not** merge `tests/test_review_*.py` flaws-as-passing tests without updating assertions for the fixed contract (document each resolved flaw).

---

## 12. Honest Assessment of Benchmark Readiness & Phase Status

| Phase | Status | Evidence | Remaining Blocker / Limitation |
|---|---|---|---|
| **Phase 0 • Harness audit** | **Audited & verified** | 45/45 tests pass; `F1–F8` reproduced with minimal probes | Codex fixes + Harsha sign-off pending |
| **Phase 1 • Floor & dev datasets** | **Draft built & tool-validated** | 20 dev + 56 expanded + 5 Tier 2 logs + 5 tools + red-team table | **Not approved**, no pinned tokenizer, `isolate` lexical overlap needs harder traps |
| **Phase 2 • Compression research** | **Prototype tested** | 3 deterministic compressors benchmarked on 5 Tier 2 logs | Turn-ID proxy only; `2/15` dead-end leak remains; 15 held-out logs & live Codex↔Antigravity handoff require owner/private vault |
| **Phase 3 • Ontology research** | **Prototype tested** | 5-relation ablation + `flat_lexical` vs `typed_full` (`3/10` → `9/10`) | `ALTERNATIVE_TO` and `DEPENDS_ON` untested under low lexical overlap; no `HybridRerank` yet (model-free scope) |
| **Phase 4 • Retrieval & calibration** | **Prototype tested** | Threshold sweep, cost-ratio utility, failure taxonomy, distractor-sweep IDF collapse found | No held-out `60+60` split (forbidden in agent workspace); no real latency/embedding model |
| **Phase 5 • Evolution / adversarial** | **Draft cases built** | Contradiction, conditional A→B→C, prompt-injection, poisoning-loop scenarios in `tier1_expanded_v1` & `tier3_evolution_v1` | Automated writer/promotion/stale-evidence tests await Codex engine |
| **Phase 6 • External portability** | **Literature verified only** | `COLLABMEM`, `CoMemBench`, `A-MEM`, `GateMem` verified via web search | No repo clone / Docker / adapter run |
| **Phase 7 • Traversal** | **Toy bake-off tested** | `1/3` vs `2/3` vs `3/3` on 3 linear Tier 5 chains | Needs noisy branching graph + real cost/latency measurement |
| **Phase 8 • Release** | **Not started** | Properly deferred | Requires Phases 1–7, license decision, private vault, real dogfood |

**Bottom line:** Project Squirel now has a trustworthy, anti-gaming draft benchmark workbench and concrete quantitative baselines revealing real failure modes (especially BM25 IDF collapse under distractors and keyword-only dead-end leakage). **It is NOT ready to claim research generalization or release quality** — human approval of drafts, independent tokenization, harder lexical traps, and Codex harness integration come next.

---

## Addendum — Shift 02 Continuation (High-Value Follow-Ups Completed)

1. **Hard high-overlap isolate traps (`benchmarks/drafts/tier1_hard_traps_v1.json`, 24 cases):**
   - Closed the Jaccard gap: `isolate_max_event` mean jumped from `0.037` (dev) / `0.069` (expanded) to **`0.358`** (max `0.467`).
   - `BM25Latest(t=2.0)` scored **`12/12` share / `0/12` boundary** (complete collapse on attribute/version/direction/negation/environment traps); `FirstOnly=4/12`, `RecencyOnly=4/12`, `InvertedSphere=3/12`, `0` near-duplicates, `0` leakage.
   - Owner-review note: `ht11_isolate` asks whether thread pinning guarantees bit identity across AVX2 vs NEON — a reviewer could argue returning the single-architecture note as a warning counts as helpful. Flagged explicitly for Harsha.
2. **Tier 3 v2 all-5-relations ablation (`benchmarks/drafts/tier3_evolution_v2.json`, 15 nodes, 12 queries):**
   - Fixed prior `0pp` blind spot: **every relation now causes a measurable drop** (`flat_lexical`: `2/12`, `typed_full`: `11/12`, `minus_IMPROVES_ON`: `6/12`, `minus_SUPERSEDES`: `10/12`, `minus_ALTERNATIVE_TO`: `10/12`, `minus_DEPENDS_ON`: `10/12`, `minus_CONTRADICTS`: `10/12`).
   - **Real architectural bug exposed:** `t3_12_chain_v1_preserved` failed even under `typed_full` because a single-hop `IMPROVES_ON` edge check does not drop a 2-hop descendant (`n_csv_v3`) when `v1` is requested. Phase 3 requires **transitive lineage closure** for `IMPROVES_ON` chains.
3. **60-node cyclic branching Tier 5 graph (`benchmarks/drafts/tier5_branching_v1.json`, 12 tasks, 2–5 hops):**
   - `two_hop_bfs`: `4/12` (avg `7.0` actions) · `beam_w2_d3`: `8/12` (avg `10.3` actions — tricked by high-degree decoy hubs) · `walker_cap12`: `12/12` (avg `6.0` actions; caveat: DFS benefited from backbone-first edge order — edge-shuffle control recommended next).
4. **Corpus-size-invariant abstention prototype (`research/prototypes/retrieval_norm.py`, `0 → 1600` distractor tokens):**
   - `RawBM25(t=2.0)`: boundary `0.857` → `0.036` (`+200`) → **`0.000`** (`+400..1600`).
   - `QueryCoverage(t=0.25)`: boundary `0.786` → `0.679` (`+400..1600`), recall `0.607`.
   - `BM25MarginRatio(t=0.35)`: boundary `0.393` at `N=3` (weak at tiny `N`), `0.750` at `+200`, `0.607` at `+1600`.
   - **`HybridCovMargin(t=0.20)`**: **`0.571 / 0.786`** completely flat across `+400`, `+800`, and `+1600` distractor tokens (`0.500 / 0.821` at `+200`, `0.571 / 0.750` at `+0`).
5. **Shuffled-order sensitivity harness (`benchmarks/tools/order_sensitivity.py`, 10 seeds):**
   - `FirstOnly` recall spread `0.286` (mean `0.336`); `RecencyOnly` spread `0.429` (mean `0.311`); `BM25Latest(t=2.0)` spread **`0.000`** (`0.679 / 0.821`).
6. **Tier 2 expanded from 5 → 8 logs (`30–36` turns each) + tightened `StructuredPivot`:**
   - Added `t2_06_sec_incident_csrf`, `t2_07_dist_clock_skew`, `t2_08_fe_cors_cache` (all validated clean).
   - Prioritizing `is_reject` before `is_cond` cut unlabelled dead-end leaks in half (`4/22` → **`2/22`**, vs `9/22` for `KeywordReceipt`), with a measured tradeoff (`cf_turn_retention` `19/22` → `18/22`, `cond_turn_retention` `10/13` → `9/13`), confirming the need for separate semantic warning/condition fields rather than flat regex tagging.
