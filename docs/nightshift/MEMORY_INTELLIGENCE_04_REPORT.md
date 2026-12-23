# Project Squirel — Memory Intelligence 04 Report
## Structured Memory Representation & Formatting-Free Structural Evaluation

**Scope:** `Squirel-review` (`review/fixtures`) only. Zero production modifications to `Squirel`, zero model downloads, zero paid APIs, zero merges. Historical `v1`/`v2`/`v3` artifacts preserved untouched.  
**Separated Modules:**
- Schema & Store: [`exp_mi04_schema_store.py`](../../experiments/antigravity/exp_mi04_schema_store.py)
- Competing Extractors: [`exp_mi04_extractors.py`](../../experiments/antigravity/exp_mi04_extractors.py)
- Independent Structural Evaluator: [`exp_mi04_evaluator.py`](../../experiments/antigravity/exp_mi04_evaluator.py)
- Runner & Output: [`exp_mi04_run.py`](../../experiments/antigravity/exp_mi04_run.py) -> [`out_exp_mi04_structured_memory.json`](../../experiments/antigravity/out_exp_mi04_structured_memory.json)
- Tests: [`test_review_memory_intelligence_04.py`](../../tests/test_review_memory_intelligence_04.py)

---

## 1. Architecture Separation

Each `StructuredClaim` stores explicit typed fields:
`claim_id`, `scope`, `claim`, `polarity` (`"positive"|"negative"`), `applies_when`, `excluded_conditions`, `evidence` (`EvidenceRef(command: str, exit_code: int, turn_id: str)` — rejects non-`int` codes like `"01"` at construction), `source_turns`, `dependencies`, `contradictions`, `verification_state` (`"VERIFIED"|"POLICY"|"PROPOSED"|"REVOKED"|"DEAD_END"`), and non-destructive `invalidation_history` (`InvalidationEvent` tuple).

**Extraction, storage, and evaluation are strictly separated modules.** The independent evaluator (`grade_structured_task()`) inspects only typed fields — zero dependency on formatting, punctuation, semicolons, line breaks, or substring matching of serialized text. Exact evidence identity requires `claim.evidence.command == gold.evidence_command` and `type(exit_code) is int and exit_code == 0`.

---

## 2. Quantitative Results

### Benchmark A — Existing Adversarial Cross-Turn Suite (`exp_mc3`, `22` Tasks, `fa906e60e96af3a5`)

| Strategy | Complete | Cond | Evid (`n=20`) | Provenance | Harmful | Unsup | JSON Tok (`ratio`) | Tuple Tok (`ratio`) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `cross_turn_knapsack_v3` *(text)* | `0.864` | `0.864` | `0.850` | `n/a` | **`0.545`** | `n/a` | `1,633` (`0.422`) | `n/a` |
| `single_turn_structured` *(ablation)* | **`0.000`** | `0.000` | `1.000` | `0.000` | `0.000` | `0` | `2,608` (`0.674`) | `1,370` (`0.354`) |
| `scope_sticky_structured` | `1.000` | `1.000` | `1.000` | `1.000` | `0.000` | `0` | `3,297` (`0.852`) | `1,839` (`0.475`) |
| `strict_evidence_structured` | `0.909` | `0.909` | `1.000` | `0.909` | `0.000` | `0` | `3,079` (`0.795`) | `1,699` (`0.439`) |
| **`discourse_graph_structured`** | **`1.000`** | **`1.000`** | **`1.000`** | **`1.000`** | **`0.000`** | **`0`** | `3,297` (`0.852`) | **`1,839` (`0.475`)** |

### Benchmark B — Information-Dense Interleaved Long-Gap (`10, 30, 60, 100` Discoveries, `200` Tasks)

Actual preamble→fix turn gaps: `10` disc (`25–26` turns, `36` total), `30` disc (`31–59`, `120` total), `60` disc (`40–74`, `249` total), `100` disc (`69–74`, `395` total).

| Strategy | Complete | Cond | Evid (`n=180`) | Provenance | Harmful | Unsup | Invalidation Audit | JSON Tok (`ratio`) | Tuple Tok (`ratio`) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `cross_turn_knapsack_v3` *(text)* | **`0.180`** | `0.180` | `0.178` | `n/a` | `0.105` | `n/a` | `0/40` | `3,086` (`0.139`) | `n/a` |
| `single_turn_structured` | **`0.000`** | `0.000` | `1.000` | `0.000` | `0.105` | `0` | `0/40` | `29,840` (`1.343`) | `16,060` (`0.723`) |
| `scope_sticky_structured` | `1.000` | `1.000` | `1.000` | `1.000` | **`0.105`** | `0` | `0/40` | `36,860` (`1.659`) | `20,680` (`0.931`) |
| `strict_evidence_structured` | `0.900` | `0.900` | `1.000` | `0.900` | `0.000` | `0` | `40/40` | `28,520` (`1.283`) | `15,920` (`0.716`) |
| **`discourse_graph_structured`** | **`1.000`** | **`1.000`** | **`1.000`** | **`1.000`** | **`0.000`** | **`0`** | **`40/40`** | `30,780` (`1.385`) | **`17,400` (`0.783`)** |

---

## 3. Key Findings & Honest Tradeoffs

1. **Structured representation eliminates the regex fragility that broke `v1`–`v3`.**
   - Typing `exit_code: int`, `polarity`, `excluded_conditions`, and `source_turns` eliminated `exit=01` spoofing, negated-claim/unrelated-pass traps, flipped `except` leaks, and semicolon bleed completely (`1.000` complete, `0.000` harmful, `0` unsupported, `40/40` invalidation audit on Benchmark B).
2. **Global text deduplication catastrophically collapses independent discoveries.**
   - On `n_disc=100`, `cross_turn_knapsack_v3` collapsed **85 out of 100** distinct rules into just `15` entries (including a revoked smoke test!), dropping Benchmark B complete retention to **`0.180`**. Scope-keyed structured dedup (`discourse_graph_structured`) retained all `100/100` active rules and recorded `20/20` revocations without losing a single discovery.
3. **Every ablation contributed measurably:**
   - Cross-turn condition linking (`single_turn` → `scope_sticky`): `0.000 → 1.000` complete & provenance.
   - Non-destructive invalidation & dedup (`scope_sticky` → `discourse_graph`): `Harm 0.105 → 0.000`, `Invalidation Audit 0/40 → 40/40`, `-16.5%` storage tokens.
   - Durable `POLICY` admission (`strict_evidence` → `discourse_graph`): `0.900 → 1.000` on Benchmark B (`0.909 → 1.000` on Benchmark A).
4. **Honest storage-cost finding (verbose JSON hurts!):**
   - Full-key JSON structured records **inflated** storage above the raw Benchmark B conversation (`30,780` tok = **`1.385×`** original!) because repeated field names cost ~60–80 tokens per short claim.
   - Keyless **positional tuple serialization** (`[id, scope, pol, conds, [cmd, code], state, srcs, claim]`) cuts that nearly in half (`17,400` tok = `0.783×` on dense 100-discovery logs, and **`1,839` tok = `0.475×`** on Benchmark A — only `12.6%` above unstructured `cross_turn_knapsack_v3`!).
5. **Known limitations:**
   - Synthetic Benchmark B uses structured `"Scope note:"` preambles and explicit per-topic `scope` metadata; real unsegmented conversations without speaker/scope hints require an upstream discourse segmenter (or model-assisted extraction once authorized).
   - `discourse_graph_structured` currently stores `PROPOSED` flipped-condition claims in `all_claims()` (`total_stored_claims > active_claims`) for auditability; delivery enforces `is_deliverable_active()`.
   - Benchmark B gaps reached `25–74` turns (`<= 100`), heavily interleaved across 25-topic windows; testing arbitrary un-windowed 100-turn gaps without matching `scope` tags remains an open stress case.

## 4. Reproduction Commands

```bash
cd /Users/harsha/Harsha/Code/squirrel/Squirel-review
python3 experiments/antigravity/exp_mi04_run.py
python3 -m unittest tests.test_review_memory_intelligence_04 -v
```
