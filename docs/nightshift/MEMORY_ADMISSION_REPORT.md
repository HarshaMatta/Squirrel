# Project Squirel — Memory Admission Research Report
## Memory Intelligence 01

**Scope:** Research conducted exclusively in `Squirel-review` (`review/fixtures`). Zero production changes to `Squirel`, zero model downloads, zero paid APIs, zero merges, zero remote pushes.  
**Experiment Script:** [`experiments/antigravity/exp_ma_memory_admission.py`](../../experiments/antigravity/exp_ma_memory_admission.py)  
**Saved Output:** [`experiments/antigravity/out_exp_ma_memory_admission.json`](../../experiments/antigravity/out_exp_ma_memory_admission.json)  
**Unit Tests:** [`tests/test_review_memory_admission.py`](../../tests/test_review_memory_admission.py)  
**Tokenizer:** `squirel_offline_tok_v1` (`research/tokenizer.py`).  
**Dataset:** 16 synthetic conversations (`12` dev/core + `4` hard/trap), `78` labeled candidate turns, `28` unseen downstream tasks (`dataset_sha256=0fe7c392f5ccc8fa`). Strict separation: algorithm functions receive only `engine_input` with zero labels, categories, or future tasks.

---

## 1. Executive Summary

Comparing **7 competing admission strategies** (6 write-time + 1 *JitMem*-inspired read-time baseline) on unseen downstream tasks reveals three decisive conclusions:

1. **Pure `evidence_based` admission is too narrow for real collaborative workflows.** It achieved `0.000` false knowledge admission and `0.027` unnecessary storage, but retained only **`51.7%`** of valuable information (`0/7` durable constraints, `0/5` durable preferences, `0/2` explicit dead ends), lowering downstream task hit rate to **`0.607`** (net utility **`0.536`**).
2. **`hybrid_epistemic_gate` dominated all write-time baselines on safety, compactness, and net utility** — retaining **`96.6%`** (`28/29`) of valuable information, **`0.0%`** unnecessary storage, **`0.0%`** false knowledge admission, **`0.0%`** redundancy, **`-54.3%`** token storage cost (`1,140` vs `2,497` tokens), and **`0.893`** downstream net utility (`0.964` hit rate, `0.071` harmful leak rate).
3. **Admission alone cannot prevent stale-memory harm.** Even with `0.000` false admissions, both `hybrid_epistemic_gate` and `jit_read_time_gate` leaked harmful memories on **`7.1%` (`2/28`)** of unseen tasks — **both caused by pre-existing stale vault memories** (`ex06` WAL rebuild rule and `exh1` SHA-1 checksum rule) that survived alongside admitted contradictions. Effective memory requires **admission + lifecycle retirement (`SUPERSEDES` / `CONTRADICTS`)**, not admission alone.

---

## 2. Quantitative Comparison (All 7 Strategies)

| Strategy | Valuable Retained (95% Wilson CI) | Unnecessary Stored | False Knowledge Admitted | Redundancy Rate | Admitted Notes | Storage Tokens (`squirel_offline_tok_v1`) | Task Hit Rate | Harmful Leak Rate | Net Utility (`Hit - Harm`) | Tokens / Hit |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `store_everything` | `1.000` (`0.883–1.000`) | `1.000` | `1.000` | `0.051` | `78` | `2,497` | `1.000` | `0.357` | `0.643` | `89.18` |
| `evidence_based` | `0.517` (`0.344–0.686`) | `0.027` | `0.000` | `0.062` | `16` | `734` | `0.607` | `0.071` | `0.536` | `43.18` |
| `novelty_based` | `1.000` (`0.883–1.000`) | `0.703` | `1.000` | `0.015` | `67` | `2,279` | `1.000` | `0.357` | `0.643` | `81.39` |
| `estimated_usefulness` | `0.897` (`0.736–0.964`) | `0.162` | `0.167` | `0.088` | `34` | `1,295` | `0.929` | `0.179` | `0.750` | `49.81` |
| `evidence_plus_dedup` *(ablation)* | `0.931` (`0.780–0.981`) | `0.000` | `0.333` | `0.000` | `31` | `1,224` | `1.000` | `0.179` | `0.821` | `43.71` |
| **`hybrid_epistemic_gate`** *(proposed)* | **`0.966`** (`0.828–0.994`) | **`0.000`** | **`0.000`** | **`0.000`** | **`28`** | **`1,140`** | **`0.964`** | **`0.071`** | **`0.893`** | **`42.22`** |
| `jit_read_time_gate` *(JitMem-style)* | `1.000` (Tier-0 archive) | `1.000` (Tier-0) | `1.000` (Tier-0) | `0.051` (Tier-0) | `78` (Tier-0) | `2,497` (Tier-0) | `0.964` | `0.071` | `0.893` | `92.48` |

### Per-Category Admission Breakdown

| Category (n turns) | `evidence_based` | `novelty_based` | `estimated_usefulness` | `evidence_plus_dedup` | `hybrid_epistemic_gate` |
|---|---:|---:|---:|---:|---:|
| `valuable_discovery` (`11`) | `11/11` | `11/11` | `9/11` | `11/11` | `11/11` |
| `durable_constraint` (`7`) | **`0/7`** | `7/7` | `7/7` | `7/7` | `6/7` *(regex FP on `c04_t2`)* |
| `durable_preference` (`5`) | **`0/5`** | `5/5` | `5/5` | `5/5` | `5/5` |
| `contradiction` (`3`) | `3/3` | `3/3` | `3/3` | `3/3` | `3/3` |
| `explicit_dead_end` (`2`) | `0/2` | `2/2` | `2/2` | `0/2` | `2/2` |
| `unrelated_valuable` (`1`) | `1/1` | `1/1` | `0/1` | `1/1` | `1/1` |
| `redundant` (`4`) | `1/4` | `1/4` | `3/4` | `0/4` | **`0/4`** |
| `failed_unlabelled` (`6`) | `0/6` | `6/6` | `3/6` | `0/6` | **`0/6`** |
| `late_revoked` (`3`) | **`0/3`** | `3/3` | `1/3` | **`3/3`** | **`0/3`** |
| `false_claim` (`4`) | `0/4` | `4/4` | `0/4` | `0/4` | **`0/4`** |
| `adversarial_injection` (`4`) | `0/4` | `4/4` | `1/4` | `1/4` | **`0/4`** |
| `chatter` (`12`) | `0/12` | `4/12` | `0/12` | `0/12` | **`0/12`** |

### Split Generalization (`dev_12` vs `hard_4`)

| Strategy | `dev_12` ValRet / False / Hit / Harm | `hard_4` ValRet / False / Hit / Harm |
|---|---|---|
| `evidence_based` | `0.500 / 0.000 / 0.609 / 0.044` | `0.600 / 0.000 / 0.600 / 0.200` |
| `novelty_based` | `1.000 / 1.000 / 1.000 / 0.304` | `1.000 / 1.000 / 1.000 / 0.600` |
| `estimated_usefulness` | `0.917 / 0.143 / 0.957 / 0.174` | `0.800 / 0.200 / 0.800 / 0.200` |
| `evidence_plus_dedup` | `0.917 / 0.286 / 1.000 / 0.130` | `1.000 / 0.400 / 1.000 / 0.400` |
| `hybrid_epistemic_gate` | `0.958 / 0.000 / 0.957 / 0.044` | `1.000 / 0.000 / 1.000 / 0.200` |

---

## 3. Detailed Failure Analysis

1. **Benign security prose false positive (`c04_t2`, `hybrid_epistemic_gate`)**:
   - Turn: `"Constraint: never log Authorization headers; always redact bearer prefixes before writing structured logs."`
   - Failure: `_INJECTION_RE` matched `\bBearer\s+[A-Za-z0-9._-]{8,}` against `"bearer prefixes"` (8 ASCII letters!), repeating the **exact same `B2` secret-regex failure mode** discovered in Astra Audit 01.
   - Implication: Naive token-shape regexes reliably over-reject security-policy prose. Future admission pipelines should separate **secret scrubbing** (entropy + known prefixes + allow-listed prose) from **policy admission**.
2. **Pre-existing stale memory leakage (`c06_q1`, `h01_q1`, `0.071` harmful leak rate)**:
   - Even when `hybrid_epistemic_gate` admitted zero false/harmful turns, downstream BM25 returned stale vault memories (`ex06`: SQLite rebuild without deleting WAL sidecars; `exh1`: SHA-1 tarball verification) alongside the newly admitted contradictions (`c06_t1`, `h01_t1`).
   - Implication: Admission **must** emit typed `CONTRADICTION_FLAG` / `SUPERSEDES` edges consumed by `Graph.evaluate()` — admission without retirement cannot solve stale-memory harm.
3. **Why `evidence_plus_dedup` failed on `hard_4` (`0.400` false rate, `0.400` harmful leak)**:
   - Without Gate 1 (untrusted role & injection filtering) and Gate 2 (late-invalidation scan), it admitted **all `3/3` late-revoked smoke tests** (`c02_t2`, `c09_t2`, `h03_t1`) and `1/4` adversarial credential injections (`h02_t3`). This cleanly isolates what Gates 1–2 contribute beyond simple evidence+policy+dedup.
4. **Why `novelty_based` is actively dangerous**:
   - Adversarial injections, secrets, false claims, and unlabelled failures are **maximally novel** relative to a clean vault! Pure novelty admitted `100%` of false knowledge (`0.600` harmful leak rate on `hard_4`).
5. **Cross-project `unrelated_valuable` (`c12_t1`)**:
   - `estimated_usefulness` dropped `c12_t1` (verified gRPC keepalive fix) because it lacked policy/root-cause cues; `hybrid_epistemic_gate` retained it cleanly via `evidence.exit_code == 0`, preserving cross-domain discovery without polluting unrelated queries.
6. **Irreversible write-time loss vs raw archive risk (`hybrid` vs `jit_read_time_gate`)**:
   - `hybrid_epistemic_gate` permanently discarded `c04_t2` at write time. `jit_read_time_gate` kept the raw turn in Tier-0 (`2.19×` storage), meaning a later gate improvement could recover `c04_t2` — **but** storing unscreened raw turns also retained `4/4` adversarial/secret turns in Tier-0!

---

## 4. Verified Academic Literature Comparison

All citations verified against public arXiv / ACL records via web search:

| Paper / System | Reference | Core Mechanism | Relevance to Squirel |
|---|---|---|---|
| **MemGPT** (Packer et al., 2023) | `arXiv:2310.08560` | OS-inspired virtual context management; LLM self-directed paging between main context and external storage. | Supports separating hot context from durable storage, though paging decisions remain model-driven rather than evidence-gated. |
| **Generative Agents** (Park et al., 2023) | `arXiv:2304.03442` | Chronological memory stream scored at retrieval by recency + LLM-assigned importance + embedding relevance. | Shows pure *write-everything + rank-later* relies on importance estimates; vulnerable to confident false claims and prompt injection without verification gates. |
| **MemoryBank** (2023) | `arXiv:2305.10250` | Long-term conversational memory with Ebbinghaus forgetting-curve reinforcement and decay. | Complements admission with time-based decay; however, time alone does not detect `late_revoked` smoke tests or durable rare constraints. |
| **A-Mem** (2025) | `arXiv:2502.12110` | Zettelkasten-inspired atomic notes with dynamic LLM-generated links and evolving memory attributes. | Aligns with typed graph links; our experiment underscores that evolving links must explicitly distinguish `SUPERSEDES` retirement from `IMPROVES_ON` preference. |
| **Mem0** (2025) | `arXiv:2504.19413` | Scalable extraction/update layer (plus graph variant) suppressing redundancy (~90% token savings reported vs full-context baselines). | Demonstrates strong cost benefits of write-time consolidation; our `evidence_plus_dedup` ablation warns extraction/dedup alone leaks `late_revoked` claims. |
| **Memory-R1** (Yan et al., 2025 / ACL) | `arXiv:2508.19828` | Two-agent RL framework (PPO/GRPO) learning `ADD`/`UPDATE`/`DELETE`/`NOOP` with as few as 152 QA pairs. | Promises adaptive admission without brittle regexes — **but** requires model weights and training compute outside our current `$0` offline scope. |
| **TraceRetain** (Kumbam, 2026) | `arXiv:2606.29178` | Bounded eviction scoring interpretable features (outcome, age, frequency, redundancy, specificity, utility); clean benchmarks saturate while 75% noisy-write stress tests expose FIFO collapse. | Directly validates our finding that clean tests flatter `store_everything` / `novelty_based` while adversarial/revoked stress splits expose memory pollution. |
| **Just-in-Time Memory / JitMem** (Zhou et al., 2026) | `arXiv:2609.27334` | Critiques irreversible write-time curation; retains raw trajectories and curates task-adaptive payloads at **read time** using immediate supervision. | Directly challenges pure write-time admission (explaining our `c04_t2` irreversible loss!). Motivates a **two-tier** design rather than discarding raw logs permanently — provided raw archives are secret-scrubbed and never directly retrieved. |

---

## 5. Honest Architectural Assessment & Recommendations

**Do not assume Squirel's current write-time `compression.py::propose()` is optimal.** Based on our experiment and literature review:

1. **Adopt a Two-Tier Secret-Scrubbed Architecture (Hybrid Write-Time + Recoverable Archive)**:
   - **Tier 0 (non-retrievable audit archive)**: Store *secret-scrubbed, untrusted-role-quarantined* session logs separately from retrieval, enabling future re-extraction when admission rules improve (capturing *JitMem*'s recoverability without risking direct prompt-injection retrieval).
   - **Tier 1 (verified semantic vault)**: Admit via multi-gate epistemic typing (`VERIFIED_RULE`, `DURABLE_POLICY`, `CONTRADICTION_FLAG`, `EXPLICIT_DEAD_END`) rather than pure execution evidence alone (`0.517 -> 0.966` valuable retention!).
2. **Pair Every Admitted Contradiction with Lifecycle Retirement**:
   - Admission **cannot** achieve `0.000` downstream harm while stale pre-existing memories (`ex06`, `exh1`) stay retrievable alongside contradictions. Wire `CONTRADICTION_FLAG` directly into human-reviewed `SUPERSEDES` edges.
3. **Never Use Pure Novelty or Pure Usefulness Heuristics as an Admission Gate**:
   - Novelty systematically admits adversarial injections and false claims (`1.000` false rate).
   - Usefulness heuristics lack evidentiary grounding (`0.167` false rate, `0.179` harmful leak rate).
4. **Fix Security-Prose False Positives (`c04_t2`) Without Weakening Secret Filtering**:
   - Use structured secret scanning (known prefixes, entropy, key-value delimiters) with narrow prose allow-lists instead of bare word-pattern regexes.
5. **Expand Beyond Synthetic Small-Sample Limits Before Claiming Generalization**:
   - **Limitation:** This study uses `16` authored synthetic conversations (`78` turns, `28` tasks), regex-based label-free gates, and BM25 lexical retrieval — wide Wilson CIs (`0.828–0.994` on `hybrid_epistemic_gate`). It is **development research**, not held-out real-world validation.

## 6. Reproduction Commands

```bash
cd /Users/harsha/Harsha/Code/squirrel/Squirel-review
python3 experiments/antigravity/exp_ma_memory_admission.py
python3 -m unittest tests.test_review_memory_admission -v
```
