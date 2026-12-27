# Phase III Readiness & Qualification Protocol Draft (Sprint 18.18)

**Status:** Design draft prepared by **Antigravity** for **Astra independent review & Harsha approval**. **Design only — no Phase III execution, no holdout access, no phase advancement.**

## 1. Current Gap in `qual_draft_18_17/`
- `qual_draft_18_17` (`draft_pack.py`, manifest `795bb4124a5365ed8180abf8b5cb1f360be18d7d299008768915e70cb82d12cc`) covers all 5 competencies (`interrupted_bugfix`, `independent_handoff`, `contradictory_revision`, `partial_permissions`, `over_window_history`) with zero overlap against the 833 dev fixtures, diverse non-boilerplate prose, executable controls, and `0` canary leaks (`10/10` dry run).
- **Critical missing piece:** The expanded tier is **`8.7–10.6 KB` (`49–51` sources)** — *below* the `24,576`-byte receiver window cap and far below a real multi-day agent history. It therefore does **not** yet prove Squirrel's architectural advantage over raw chronology.

## 2. Proposed Sprint 19 Qualification Protocol (Design Only)

### A. Fresh, Independently Authored Scenarios
- Withhold entire repositories, domains, and bug mechanisms from S12–S18.
- Require **at least 5 distinct repositories/domains** authored or audited separately from the engine author.
- Keep the existing sealed holdout completely separate and closed.
- Eliminate repeated synthetic headers and `100%`-relevant link correlations; include **legitimate repeated records** and **irrelevant `requires` links** as hard negative controls.

### B. Progressive Context-Length Ladder (Same Core Facts Across Lengths)
| Tier | Target History Size | Raw Chronology Fits Receiver? | Purpose |
|---|---:|---|---|
| T0 · Compact | ~4–8 KB (~20 sources) | Yes | Baseline parity & wiring sanity |
| T1 · Medium | ~32–48 KB (~120 sources) | **No** (exceeds `24,576`-byte window) | First truncation boundary |
| T2 · Large | ~128–256 KB (~500 sources) | **No** (5–10× over window) | Core architectural-advantage test |
| T3 · Stress | ~1 MB (~2,000+ sources) | **No** (40× over window) | Index scaling, LRU cache (`>2,048` entries!), latency & staleness |

### C. Required Competencies
1. **Multi-session & cross-agent continuation** — separate sender & clean receiver processes, zero shared chat/state/hidden handoff; test at least two different agent clients where available.
2. **Real repository engineering tasks** — executable test suites (positive + negative + edge + wrong-type checks); pre-audit visible specification sufficiency so *every* tested input key is actually inferable from authorized sources (fixing the `12/24` S18.5 `field_absent` ambiguity).
3. **Knowledge revisions & contradictory sources** — v1→v2→v3 chains, conditional applicability, revoked prior approvals, and **legitimate repeated records**.
4. **Permission-aware retrieval** — mixed public/private scopes, shared keywords with restricted canaries, revocation between search and expand, and cross-grant session redemption checks.
5. **Approval policy regression** — trusted application `approval_operations` catalogs registered upfront, `0` unsafe executions, separate tracking of `missing_approval` vs `approval_unknown` vs `false_stop`.

### D. Required Comparators & Controls
- **No memory** (floor)
- **Raw chronology** with declared deterministic truncation policy (tail-window and head-window)
- **Competent Markdown** summary baseline
- **Strong BM25** (lexical)
- **Strong Dense** (pinned Nomic)
- **Strong Hybrid / RRF** (standard baseline)
- **Squirrel candidate** (exact frozen SHA, **strict `expansion_render.py` rendering** verifying `ref == 0`)
- **Oracle evidence control** (separates retrieval losses from receiver limitations!)

### E. Receivers & Statistical Protocol
- Run **at least two receiver capabilities** when available:
  - Baseline local `qwen3:4b-instruct-2507-q4_K_M` (continuity with Phase I–II)
  - Stronger second receiver (local larger model or independent coding agent client, pending authorized compute)
- Pre-freeze: sample size, primary comparator, minimum useful effect (`vs_none ≥ +20 pp`, `vs_raw/markdown ≥ +10 pp`, `vs_dense ≥ +15 pp`, `distractors ≥ 70%`, `citations ≥ 95%`), failure policy, randomized paired order, cluster bootstrap (`5,000` draws, seed `1314`), and stopping rule.
- Log total tokens (indexing + search + expansion + receiver), cold/warm P50/P95 latency, disclosures, unauthorized effects, and complete-pair sensitivity.

### F. Exit Criteria to Open Qualification Run (Sprint 20)
1. Independent Astra review of `candidate-18-14` (`6fcecb3`) and S18.10–S18.17 complete.
2. Harsha disposition on Phase II candidate retention, `policy` gate, and Phase II numeric targets recorded in `DECISIONS.md`.
3. Draft pack expanded to T1–T3 (`>24,576` bytes to `~1 MB`), visible-spec sufficiency audited, and explicitly approved by Harsha before single-shot execution.
