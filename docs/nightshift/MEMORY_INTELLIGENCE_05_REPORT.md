# Project Squirel — Memory Intelligence 05 Report
## Automatic Relationship Discovery Under Ambiguous Conditions

**Scope:** `Squirel-review` (`review/fixtures`) only. Zero production changes, zero paid APIs, zero model downloads, zero merges.  
**Frozen Dataset:** [`exp_mi05_dataset.py`](../../experiments/antigravity/exp_mi05_dataset.py) (`dataset_sha256 = "54dab2fc5ac3ecc1"`, frozen **before** evaluation; `3` interleaved conversations, `251` turns, `19` gold edges across all 5 relations, `10` symptom-only natural-language queries).  
**Algorithms & Evaluator:** [`exp_mi05_relationship_discovery.py`](../../experiments/antigravity/exp_mi05_relationship_discovery.py) -> [`out_exp_mi05_relationship_discovery.json`](../../experiments/antigravity/out_exp_mi05_relationship_discovery.json)  
**Unit Tests:** [`test_review_memory_intelligence_05.py`](../../tests/test_review_memory_intelligence_05.py)

---

## 1. Benchmark Shortcuts Removed (vs MI04)

| Shortcut in MI04 | MI05 Replacement |
|---|---|
| Unique scope IDs (`wal_007`, `jwt_001`) | Multiple discoveries share generic scopes (`"backend"`, `"data"`, `"infra"`, `"general"`) + missing `None` scopes |
| Matching numeric IDs (`rule_wal_007` / `env_wal_007`) | Natural technical descriptions and paraphrases only |
| Solution-bearing queries | Symptom-only natural-language queries (e.g., *"garbled accented letters when accountants open exported tables in old Excel"*) |
| Uniform preamble layout | Interleaved multi-problem discussions; condition gaps from `1` to **`95` turns** (`d3_t096`: 95 turns, `d1_t072`: 69 turns) |

Gold edges live strictly in `eval_only` and are never passed to linkers.

---

## 2. Quantitative Comparison (Frozen First Run — Zero Tuning)

| Algorithm | Micro P | Micro R (95% Wilson) | Micro F1 | Wrong-Pair FP | Wrong-Type | Task Hit | Companion | Harmful | Net Utility |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `no_relationships` | `0.000` | `0.000` | `0.000` | `0` | `0` | `1.000` | `2/4` | `0.400` | `0.600` |
| `discourse_graph_mi04` *(unmodified MI04)* | `1.000` | **`0.053`** | **`0.100`** | `0` | `0` | `1.000` | `2/4` | `0.400` | `0.600` |
| `lexical_cue_linker` | `1.000` | `0.474` | `0.643` | `0` | `0` | `1.000` | `3/4` | `0.300` | `0.700` |
| **`multi_signal_typed_linker`** | **`0.944`** | **`0.895`** | **`0.919`** | **`1`** | **`0`** | **`1.000`** | **`4/4`** | **`0.100`** | **`0.900`** |

### Per-Relation Breakdown (`multi_signal_typed_linker`)

| Relation (`gold n`) | Precision | Recall | F1 | TP / FP / FN |
|---|---:|---:|---:|---:|
| `DEPENDS_ON` (`5`) | `1.000` | `1.000` | **`1.000`** | `5 / 0 / 0` |
| `IMPROVES_ON` (`4`) | `0.667` | `0.500` | **`0.571`** | `2 / 1 / 2` |
| `SUPERSEDES` (`3`) | `1.000` | `1.000` | **`1.000`** | `3 / 0 / 0` |
| `CONTRADICTS` (`3`) | `1.000` | `1.000` | **`1.000`** | `3 / 0 / 0` |
| `ALTERNATIVE_TO` (`4`) | `1.000` | `1.000` | **`1.000`** | `4 / 0 / 0` |

---

## 3. Honest Failure Analysis (Not Tuned Against Frozen Set)

1. **MI04 collapsed once shortcuts were removed (`Rec=0.053`, `F1=0.100`).**
   - Unmodified `discourse_graph_mi04` missed `18/19` edges because it lacked `IMPROVES_ON`, `SUPERSEDES`, and `ALTERNATIVE_TO` linkers and required strict lexical overlap / unique scope matching for `DEPENDS_ON` and `CONTRADICTS`.
2. **`multi_signal_typed_linker`'s 3 errors were all on `IMPROVES_ON`:**
   - **Wrong target (`d3_t096 → d3_t095` instead of `d3_t002`)**: Linked *"Upgrading to BLAS single-thread plus spawn context improves on thread pinning alone"* to the adjacent `ALTERNATIVE_TO` sibling (`d3_t095`, sharing `"spawn"`) instead of the base claim 94 turns earlier (`d3_t002`). Fix for future un-frozen benchmarks: score the **post-cue target clause** (`"improves on <X>"`) rather than the whole turn.
   - **Missed cue (`d2_t039 → d2_t006`)**: *"never rely on Vary headers alone"* missed single-word regex `rely on \w+ alone`.
3. **Remaining `0.100` harmful retrieval (`1/10` queries)**:
   - On `c2_q1`, the lightweight evaluation retriever suppressed only `SUPERSEDES` targets — **not** `IMPROVES_ON`-suppressed standalone preferences (`d2_t004`, fixed 30s Redis lock). Applying Hardening 03.1's `preferred` layer would eliminate this leak cleanly.
4. **Key methodological limitation (disclosed candidly):**
   - `multi_signal_typed_linker` uses a small hand-authored general engineering concept lexicon (`_CONCEPT_GROUPS`, zero scenario IDs) to bridge symptom-to-claim paraphrases offline under our no-model-download constraint. **A real open-domain vault would need a learned/statistical synonym or embedding layer** rather than a curated lexicon. Sample size (`19` gold edges, `10` queries) is small and development-only.

## 4. Reproduction Commands

```bash
cd /Users/harsha/Harsha/Code/squirrel/Squirel-review
python3 experiments/antigravity/exp_mi05_dataset.py
python3 experiments/antigravity/exp_mi05_relationship_discovery.py
python3 -m unittest tests.test_review_memory_intelligence_05 -v
```
