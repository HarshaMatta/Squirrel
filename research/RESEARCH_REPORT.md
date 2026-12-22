# Project Squirel — Research & Experimental Pathways Report (P4)

> Evidence standard: every external reference below distinguishes **verified via web search (2026-12-22)** from **unverified / deferred** and **project hypotheses**. Zero fabricated citations or results.

## 1. External Benchmark & Prior-Art Verification

| Resource | Status (checked 2026-12-22) | Verified public facts | Gaps / cautions |
|---|---|---|---|
| **COLLABMEM** (EMNLP 2026, ACL Anthology) | **Verified paper** | Diagnostic multi-agent collaborative memory benchmark; 6 competencies (sharing, access control/withholding, routing, provenance, conflict resolution, retention); 58 hand-authored scenarios (1,118 core probes) + 174-scenario scaled split (3,359 probes) + adversarial/compositional sets; matched memory-only harness; introduces `TMS-GRAPH++`. | Public repo (`github.com/NLPerWS/COLLABMEM`) is cited in the paper, **but repo contents/populated status could not be verified locally** without clone/browser access. Do not assume runnable until inspected. |
| **CoMemBench** (`arXiv:2609.32192`, `comembench.world`) | **Verified preprint** | Execution-grounded collaborative memory boundary benchmark; 800 composite workflows across 4 domains with typed, version-aware artifact handoffs and matched isolation challenges. Measures completion, verified progress, handoff reliability, isolation robustness, token cost. Key finding: broader context raises availability/sharing while weakening isolation robustness. | Download size, Docker/MCP/Lean prerequisites, and license remain untested locally. Pilot a single domain dev split in Phase 6. |
| **CollabMemBench** | **Unverified / no distinct paper found** | Search returns `COLLABMEM` and `CoMemBench` rather than a separate benchmark titled `CollabMemBench`. | Confirms `PLAN-v0.3.md` §8 — do not promise an adapter unless an actual paper/repo surfaces. |
| **A-MEM** (`arXiv:2502.12110`) | **Verified preprint** | Zettelkasten-inspired agentic memory network: generates structured attributes (context, keywords, tags), links memories dynamically, and evolves past representations as new notes arrive. | Automatic mutation of past notes conflicts with Squirel's immutability + receipt design — worth comparing append-only lineage vs in-place evolution. |
| **GateMem** (`arXiv:2606.18829`) | **Verified preprint** | Benchmarks memory governance across multi-principal shared-memory agents on three pillars: utility, access control, and active forgetting (deletion non-recoverability). | Access control and active forgetting are adjacent to — but distinct from — Squirel's relevance-only spheres. |
| **Mem0 / Zep (Graphiti)** | **Verified public ecosystems** | Mem0 emphasizes lightweight hybrid (semantic/keyword/entity) extraction + optional graph layers; Zep/Graphiti uses a bi-temporal knowledge graph assigning validity windows and expiring old edges instead of deleting them. Widely evaluated on **LoCoMo** and **LongMemEval** (and newer ultra-long **BEAM**). | Vendor-reported LoCoMo/LongMemEval scores vary sharply with harness, judge model, and `top-k` depth; never treat vendor scores as apples-to-apples baselines. |

## 2. Does Our Current Benchmark Measure Actual Usefulness?

- **Verified (Phase 0):** The `smoke.json` harness only validates wiring. It cannot measure usefulness, precision, token honesty, or boundary robustness (`InvertedSphere` scores `1/1` / `1/1`).
- **Hypothesis / gap:** Fast-mode retrieval metrics (`share_recall`, `boundary_preservation`, `tokens_per_hit`) are **necessary proxies** for usefulness, NOT sufficient proof of end-to-end task improvement. A note can contain the gold ID yet omit its applicability condition (`t2_01` Redis TTL >= 5s; `t2_02` local POSIX only) and still cause a silent regression when read by an answering model.
- **Implication:** Phase 2/3 must pair fast retrieval scoring with (a) condition-aware Tier 2 retention checks and (b) frozen-reader end-to-end counterfactuals (no note vs gold note vs retrieved note, 3 repeats per arm) once model calls are authorized.

## 3. Memory Representations & Compression Strategies

- **Empirical finding (this shift, `research/prototypes/compression_eval.py` on 5 Tier 2 logs):**
  - `TailWindow(k=8)`: `0.230` ratio, **0/5 pivots**, **4/10 conditions**, **7/16 critical facts**. Recency truncation destroys root-cause evidence.
  - `KeywordReceipt`: `0.342` ratio, **15/16 critical facts**, **5/10 conditions**, **6/15 unlabelled dead-end leaks**. Keyword filtering mixes failed attempts in as undifferentiated facts.
  - `StructuredPivot`: `0.362` ratio, **13/16 critical facts**, **7/10 conditions**, **5/5 pivots**, **5/5 evidence**, **2/15 unlabelled dead-end leaks**. Separating `[PIVOT]`, `[VERIFIED]`, `[CONDITION]`, and `[REJECTED]` cuts unlabelled dead-end leakage by 3× at similar compression ratio.
- **Caveat:** Turn-ID retention is a deterministic offline proxy, not human-verified semantic accuracy. A writer that drops a critical condition inside a long turn or mis-tags a dead end will still need human/receipt validation.
- **Recommendation vs A-MEM:** Keep **immutable Markdown notes + typed edges** (append-only, git-friendly, conflict-free) rather than A-MEM-style in-place note rewriting, so older callers' verified conditions remain reproducible.

## 4. Graph Traversal Alternatives & Ablation Evidence

- **Empirical finding (this shift, `research/prototypes/ontology_ablation.py` on `tier3_evolution_v1.json`):**
  - `flat_lexical` (no graph): **3/10 (0.300)**
  - `typed_full` (5 relations + truth rules): **9/10 (0.900)** — failed only `t3_04_unverified_cannot_supersede` due to a **lexical recall bottleneck** (query shared only `"tls"` with `n_tls_new`, below the 2-token recall gate).
  - Ablation deltas: `minus_IMPROVES_ON` dropped **-40pp** (`5/10`); `minus_SUPERSEDES` dropped **-10pp** (`8/10`); `minus_CONTRADICTS` dropped **-10pp** (`8/10`).
  - **Honest negative finding:** `minus_ALTERNATIVE_TO` and `minus_DEPENDS_ON` showed **0pp drop** on this small pack because lexical recall already retrieved the target nodes. Add low-overlap prerequisite/alternative cases before claiming those edges earn their complexity.
- **Traversal bake-off (`tier5_multihop_v1.json`):**
  - `two_hop_bfs`: `1/3` (misses 3-hop and 4-hop structurally).
  - `beam_w2_d3`: `2/3` (misses 4-hop).
  - `walker_cap12`: `3/3` (6 edge inspections on 4-hop).
  - **Caveat:** With only 3 synthetic linear chains, this proves *structural reachability*, not real-world multi-hop precision under branching noise. Phase 7 needs large noisy graphs + branching distractors.

## 5. Failure Modes of Vector / Lexical Retrieval & Abstention Calibration

- **Empirical finding (this shift, `research/prototypes/retrieval_eval.py`):**
  - On `tier1_expanded_v1.json` (56 cases), sweeping BM25 threshold from `0.0` → `4.0` trades `share_recall` (`0.821` → `0.286`) against `boundary` (`0.286` → `1.000`). Under `PLAN-v0.3` cost-ratio utility `tp*b - fp*c`:
    - When `b=10, c=2` (low harm cost), optimal threshold is low (`t=1.5` or `1.0`).
    - When `b=10, c=20` (high harm cost), optimal threshold shifts sharply up (`t=3.0`, `boundary=0.964`, `recall=0.500`).
  - **Critical distractor-sweep finding:** At fixed raw BM25 `t=2.0`, injecting just **200 tokens (~18 distractor events with 30% single-word echoes)** collapsed `boundary` from **`0.821` → `0.000`!** Raw BM25 IDF grows with corpus size `N`, so *uncalibrated raw-score thresholds silently break as a vault grows*.
- **Vector retrieval failure modes (hypothesis to test once embeddings are authorized):**
  - Topical proximity conflating *attribute mismatches* (`CSV encoding` ↔ `CSV delimiter`, `SQLite WAL` ↔ `Postgres PgBouncer`).
  - Negation/temporal blindness (`"do NOT enable fsync=off"` embeds close to `"enable fsync=off"`).
  - Self-reinforcing similarity loops where repeated unverified summaries outvote one terse verified receipt.

## 6. Weaknesses in Project Squirel's Core Research Hypothesis

1. **Recall-before-truth bottleneck:** As `t3_04` demonstrated empirically, even perfect truth-filtering rules cannot save a verified note that misses the lexical/hybrid recall funnel.
2. **Sphere abstraction risk:** If real multi-user vaults tag spheres inconsistently, sphere hints add noise rather than ranking signal.
3. **Human cost parameters `(b, c)` are unmeasured:** Every abstention threshold depends critically on the ratio of minutes saved by a hit vs minutes wasted by a harmful injection (`c/(b+c)`). Until real Phase 2/8 usage measures `b` and `c`, threshold optimality claims are provisional.
4. **Ontology maintenance cost:** Every extra edge type (`ALTERNATIVE_TO`, `DEPENDS_ON`) carries authoring, lint, and reconciliation cost. Phase 3 must ruthlessly prune any relation that fails to beat `HybridRerank` on held-out cases.
5. **Poisoning / staleness under zero-model writes:** Rule-based extractors (`StructuredPivot`) still leaked `2/15` unlabelled dead-end turns; reliable dead-end suppression likely requires receipt-gated promotion + explicit structured write schemas, not regex parsing alone.
