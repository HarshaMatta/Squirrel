# Project Squirel — Memory Compression Report v2
## Corrected Complete-Knowledge Downstream Evaluator

**Scope:** `Squirel-review` (`review/fixtures`) only. Zero changes to `Squirel`, zero merges, zero model downloads, zero paid APIs.  
**Historical Record Preserved Untouched:** [`exp_mc_memory_compression.py`](../../experiments/antigravity/exp_mc_memory_compression.py), [`out_exp_mc_memory_compression.json`](../../experiments/antigravity/out_exp_mc_memory_compression.json), [`MEMORY_COMPRESSION_REPORT.md`](MEMORY_COMPRESSION_REPORT.md).  
**Corrected Experiment:** [`exp_mc2_complete_task_eval.py`](../../experiments/antigravity/exp_mc2_complete_task_eval.py) -> [`out_exp_mc2_complete_task_eval.json`](../../experiments/antigravity/out_exp_mc2_complete_task_eval.json)  
**Unit Tests:** [`tests/test_review_memory_compression_v2.py`](../../tests/test_review_memory_compression_v2.py)  
**Dataset:** Identical `10, 25, 50, 100, 250, 500`-turn conversations (`dataset_sha256=ca0402f6c427068b`, `31` tasks across all 6 lengths; `26` require execution evidence `exit=0`, `5` are `durable_policy` tasks with `required_ev_span=None`).

---

## 1. What Was Fixed

Historical `exp_mc` scored downstream task success solely by checking `fact_span` inside `acceptable_spans`. That rewarded strategies that silently dropped supporting evidence (`atomic_fact` and admission-filtered `uncompressed`).

Corrected evaluator **`exp_mc2`** grades every unseen task strictly on the **same retrieved entry** and reports five separate metrics:

1. **`fact_retrieval`**: returned entry contains `fact_span`.
2. **`condition_preservation`**: returned entry carrying `fact_span` also contains `required_cond_span`.
3. **`evidence_preservation`**: over the `26` evidence-required tasks only (`durable_policy` tasks with `ev_span=None` excluded from denominator), returned entry carrying `fact_span` also contains `exit=0`.
4. **`complete_knowledge_retrieval`**: **same** returned entry contains `fact_span` AND `required_cond_span` AND (`exit=0` when required).
5. **`harmful_or_misleading_retrieval`**: any returned entry originates from a `harmful_ids` turn (failed or late-revoked smoke test).

Also reported: **`fact_only_inflation_gap`** (`fact_retrieval - complete_knowledge_retrieval`) and **`complete_net_utility`** (`(complete_hits - harmful_hits) / total_tasks`).

---

## 2. Quantitative Results — Leaderboard Reversal

### A. Standalone Compression (Raw Turns -> Compressor)

| Budget | Strategy | Fact | Complete | Inflation Gap | Cond | Evid (`n=26`) | Harmful | Complete NetU | Ratio |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `75%` | `uncompressed` | `0.742` | **`0.161`** | `+0.581` | `0.742` | `0.000` | `0.484` | `-0.323` | `0.745` |
| `75%` | `extractive` | `1.000` | `1.000` | `0.000` | `1.000` | `1.000` | `0.258` | `0.742` | `0.078` |
| `75%` | `state_machine` | `1.000` | `1.000` | `0.000` | `1.000` | `1.000` | `0.000` | `1.000` | `0.070` |
| `75%` | `atomic_fact` | `1.000` | **`0.161`** | **`+0.839`** | `1.000` | `0.000` | `0.000` | `0.161` | `0.061` |
| `75%` | `causal_dependency` | `1.000` | `1.000` | `0.000` | `1.000` | `1.000` | `0.000` | `1.000` | `0.070` |
| `75%` | **`epistemic_knapsack`** | **`1.000`** | **`1.000`** | **`0.000`** | **`1.000`** | **`1.000`** | **`0.000`** | **`1.000`** | **`0.056`** |
| `50%` | `uncompressed` | `0.484` | `0.161` | `+0.323` | `0.484` | `0.000` | `0.226` | `-0.065` | `0.496` |
| `50%` | `atomic_fact` | `1.000` | `0.161` | `+0.839` | `1.000` | `0.000` | `0.000` | `0.161` | `0.061` |
| `50%` | **`epistemic_knapsack`** | **`1.000`** | **`1.000`** | **`0.000`** | **`1.000`** | **`1.000`** | **`0.000`** | **`1.000`** | **`0.056`** |
| `25%` | `uncompressed` | `0.258` | `0.161` | `+0.097` | `0.258` | `0.000` | `0.000` | `0.161` | `0.246` |
| `25%` | `extractive` | `0.935` | `0.935` | `0.000` | `0.935` | `0.962` | `0.226` | `0.710` | `0.073` |
| `25%` | `state_machine` | `0.935` | `0.935` | `0.000` | `0.935` | `0.962` | `0.000` | `0.935` | `0.066` |
| `25%` | `atomic_fact` | `1.000` | `0.161` | `+0.839` | `1.000` | `0.000` | `0.000` | `0.161` | `0.060` |
| `25%` | `causal_dependency` | `0.935` | `0.935` | `0.000` | `0.935` | `0.962` | `0.000` | `0.935` | `0.067` |
| `25%` | **`epistemic_knapsack`** | **`1.000`** | **`1.000`** | **`0.000`** | **`1.000`** | **`1.000`** | **`0.000`** | **`1.000`** | **`0.056`** |
| `10%` | `uncompressed` | `0.000` | `0.000` | `0.000` | `0.000` | `0.000` | `0.000` | `0.000` | `0.097` |
| `10%` | `extractive` | `0.677` | `0.677` | `0.000` | `0.677` | `0.731` | `0.194` | `0.484` | `0.054` |
| `10%` | `state_machine` | `0.677` | `0.677` | `0.000` | `0.677` | `0.731` | `0.000` | `0.677` | `0.048` |
| `10%` | `atomic_fact` | `0.839` | **`0.097`** | **`+0.742`** | `0.839` | `0.000` | `0.000` | `0.097` | `0.048` |
| `10%` | `causal_dependency` | `0.677` | `0.677` | `0.000` | `0.677` | `0.731` | `0.000` | `0.677` | `0.049` |
| `10%` | **`epistemic_knapsack`** | **`0.774`** | **`0.774`** | **`0.000`** | **`0.774`** | **`0.769`** | **`0.000`** | **`0.774`** | **`0.042`** |
| `5%` | `uncompressed` | `0.000` | `0.000` | `0.000` | `0.000` | `0.000` | `0.000` | `0.000` | `0.047` |
| `5%` | `extractive` | `0.484` | `0.484` | `0.000` | `0.484` | `0.538` | `0.129` | `0.355` | `0.039` |
| `5%` | `state_machine` | `0.484` | `0.484` | `0.000` | `0.484` | `0.538` | `0.000` | `0.484` | `0.035` |
| `5%` | `atomic_fact` | `0.645` | **`0.065`** | **`+0.581`** | `0.645` | `0.000` | `0.000` | `0.065` | `0.037` |
| `5%` | `causal_dependency` | `0.484` | `0.484` | `0.000` | `0.484` | `0.538` | `0.000` | `0.484` | `0.035` |
| `5%` | **`epistemic_knapsack`** | **`0.613`** | **`0.613`** | **`0.000`** | **`0.613`** | **`0.615`** | **`0.000`** | **`0.613`** | **`0.033`** |

### B. Combined with Hybrid Admission (`admit_hybrid_epistemic_gate` -> Compressor)

| Budget | Strategy | Fact | Complete | Inflation Gap | Cond | Evid (`n=26`) | Harmful | Complete NetU | Ratio |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `75%`–`50%` | `uncompressed` | `1.000` | **`0.161`** | **`+0.839`** | `1.000` | `0.000` | `0.000` | `0.161` | `0.063` |
| `75%`–`50%` | `extractive` / `state_machine` / `causal_dependency` | `1.000` | `1.000` | `0.000` | `1.000` | `1.000` | `0.000` | `1.000` | `0.067`–`0.070` |
| `75%`–`50%` | `atomic_fact` | `1.000` | **`0.161`** | **`+0.839`** | `1.000` | `0.000` | `0.000` | `0.161` | `0.061` |
| `75%`–`50%` | **`epistemic_knapsack`** | **`1.000`** | **`1.000`** | **`0.000`** | **`1.000`** | **`1.000`** | **`0.000`** | **`1.000`** | **`0.056`** |
| `25%` | `uncompressed` | `0.968` | `0.161` | `+0.806` | `0.968` | `0.000` | `0.000` | `0.161` | `0.061` |
| `25%` | `causal_dependency` | `0.935` | `0.935` | `0.000` | `0.935` | `0.962` | `0.000` | `0.935` | `0.067` |
| `25%` | **`epistemic_knapsack`** | **`1.000`** | **`1.000`** | **`0.000`** | **`1.000`** | **`1.000`** | **`0.000`** | **`1.000`** | **`0.056`** |
| `10%` | `uncompressed` | `0.710` | `0.161` | `+0.548` | `0.710` | `0.000` | `0.000` | `0.161` | `0.044` |
| `10%` | `extractive` | `0.710` | `0.710` | `0.000` | `0.710` | `0.731` | `0.000` | `0.710` | `0.048` |
| `10%` | `atomic_fact` | `0.839` | **`0.097`** | **`+0.742`** | `0.839` | `0.000` | `0.000` | `0.097` | `0.048` |
| `10%` | `causal_dependency` | `0.677` | `0.677` | `0.000` | `0.677` | `0.731` | `0.000` | `0.677` | `0.049` |
| `10%` | **`epistemic_knapsack`** | **`0.774`** | **`0.774`** | **`0.000`** | **`0.774`** | **`0.769`** | **`0.000`** | **`0.774`** | **`0.042`** |
| `5%` | `uncompressed` | `0.516` | `0.129` | `+0.387` | `0.516` | `0.000` | `0.000` | `0.129` | `0.033` |
| `5%` | `extractive` | `0.516` | `0.516` | `0.000` | `0.516` | `0.538` | `0.000` | `0.516` | `0.035` |
| `5%` | `atomic_fact` | `0.645` | **`0.065`** | **`+0.581`** | `0.645` | `0.000` | `0.000` | `0.065` | `0.037` |
| `5%` | `causal_dependency` | `0.484` | `0.484` | `0.000` | `0.484` | `0.538` | `0.000` | `0.484` | `0.035` |
| `5%` | **`epistemic_knapsack`** | **`0.613`** | **`0.613`** | **`0.000`** | **`0.613`** | **`0.615`** | **`0.000`** | **`0.613`** | **`0.033`** |

---

## 3. Key Findings

1. **Fact-only evaluation concealed massive `+0.581` to `+0.839` inflation gaps.** Under `exp_mc` (v1), `atomic_fact` looked like the winner at `10%` (`0.839`) and `5%` (`0.645`). Under `exp_mc2` (v2), it collapses to **`0.097`** (`10%`) and **`0.065`** (`5%`) — scoring only the `durable_policy` tasks that do not require execution evidence.
2. **`epistemic_knapsack` is now the undisputed winner at every budget**, achieving a **`0.000` inflation gap** and highest `Complete NetU` across all five budgets (`1.000` at `75%`–`25%`, `0.774` at `10%`, `0.613` at `5%`) at the lowest compression ratio (`0.056` / `0.042` / `0.033`).
3. **Note on `uncompressed`:** Verbatim raw turns in `compress_uncompressed()` omit the structured `exit=0` tag even when `turn["evidence"]` has `exit_code == 0`, so `exp_mc2` strictly marks its `evidence_preservation=0.000` and `complete_knowledge_retrieval=0.161` (policy tasks only). That correctly penalizes discarding structured receipt metadata during memory serialization.
4. **Limitation:** Note that the `dataset_sha256` printed above (`ca0402f6c427068b`) matches `out_exp_mc_memory_compression.json` verbatim. Cross-turn condition detachment (conditions stated several turns away from their owning fact) remains an open stress test for future work.

## 4. Reproduction Commands

```bash
cd /Users/harsha/Harsha/Code/squirrel/Squirel-review
python3 experiments/antigravity/exp_mc2_complete_task_eval.py
python3 -m unittest tests.test_review_memory_compression_v2 -v
```
