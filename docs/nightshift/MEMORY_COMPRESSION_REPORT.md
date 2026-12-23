# Project Squirel — Memory Compression Research Report
## Memory Intelligence 02

**Scope:** Research conducted exclusively in `Squirel-review` (`review/fixtures`). Zero production changes to `Squirel`, zero model downloads, zero paid APIs, zero merges, zero remote pushes. Historical experiment outputs preserved untouched.  
**Experiment Script:** [`experiments/antigravity/exp_mc_memory_compression.py`](../../experiments/antigravity/exp_mc_memory_compression.py)  
**Saved Output:** [`experiments/antigravity/out_exp_mc_memory_compression.json`](../../experiments/antigravity/out_exp_mc_memory_compression.json)  
**Unit Tests:** [`tests/test_review_memory_compression.py`](../../tests/test_review_memory_compression.py)  
**Dataset:** 6 parameterized conversations (`10`, `25`, `50`, `100`, `250`, `500` turns; `dataset_sha256=54ff4221cdcd8a99`; `orig_tokens` = `253` to `9,695` under pinned `squirel_offline_tok_v1`). Strict separation between `engine_input` and `eval_only`.

---

## 1. Executive Summary

Comparing **6 compression strategies** both **standalone** and **combined with `admit_hybrid_epistemic_gate`** (from Memory Intelligence 01) across `10–500` turns and budgets `{75%, 50%, 25%, 10%, 5%}` yields four key findings:

1. **Admission alone eliminates `93%+` of conversational volume and `100%` of dead-end/unsupported leakage.** Passing `admit_hybrid_epistemic_gate` in front of even the *uncompressed* baseline collapsed ratio from `0.745` -> **`0.063`** (`75%`–`50%` budgets), raised `NetU` from **`0.258` -> `1.000`**, and dropped unsupported claims from **`87` -> `0`**.
2. **`epistemic_knapsack` (condition-bound value-per-token packing) achieved the best overall retention–evidence–size frontier.** It retained **`1.000` fact, `1.000` condition, and `1.000` evidence (`0.000` dead-end leakage, `0` unsupported claims)** down to **`25%` budget (`Ratio=0.056`, `-94.4%` compression)**, and beat `extractive`, `state_machine`, and `causal_dependency` by **`+9.7` to `+12.9` points** at `10%` (`0.774` vs `0.677`) and `5%` (`0.613` vs `0.484`).
3. **Compression cliffs depend on *absolute tokens per rule*, not percentage ratio.**
   - **`10` turns (`253` tok)**: total cliff between `25%` (`63` tok -> `1.000` knapsack) and **`10%` (`25` tok -> `0.000` for all strategies)**.
   - **`250` turns (`4,877` tok)**: `epistemic_knapsack` holds **`1.000`** even at **`5%` (`244` tok; used `234` tok)** while `causal_dependency` drops to `0.714` (`219` tok).
   - **`500` turns (`9,695` tok)**: **all** strategies hold **`1.000`** at `5%` (`485` tok); `epistemic_knapsack` requires only **`234` tokens (`2.41%` of original context, `41.4×` compression)**.
4. **`atomic_fact` looks best on raw fact recall at `10%`/`5%` (`0.839`/`0.645`) only because it stripped *100%* of evidence provenance (`Evid=0.000`).** Optimizing solely for fact recall creates unverified memories.

---

## 2. Quantitative Comparisons (Aggregated Across 10–500 Turns)

### A. Standalone Compression (Raw Turns -> Compressor)

| Budget | Strategy | Fact | Cond | Evid | Dead-End Leak | Unsup Claims | Task Hit | Net Utility | Ratio (`used/orig`) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `75%` | `uncompressed` | `0.742` | `0.742` | `0.000` | `0.588` | `87` | `0.742` | `0.258` | `0.745` |
| `75%` | `extractive` | `1.000` | `1.000` | `1.000` | `0.235` | `0` | `1.000` | `0.742` | `0.078` |
| `75%` | `state_machine` | `1.000` | `1.000` | `1.000` | `0.000` | `0` | `1.000` | `1.000` | `0.070` |
| `75%` | `atomic_fact` | `1.000` | `1.000` | `0.000` | `0.000` | `0` | `1.000` | `1.000` | `0.061` |
| `75%` | `causal_dependency` | `1.000` | `1.000` | `1.000` | `0.000` | `0` | `1.000` | `1.000` | `0.070` |
| `75%` | **`epistemic_knapsack`** | **`1.000`** | **`1.000`** | **`1.000`** | **`0.000`** | **`0`** | **`1.000`** | **`1.000`** | **`0.056`** |
| `50%` | `uncompressed` | `0.484` | `0.484` | `0.000` | `0.294` | `63` | `0.484` | `0.258` | `0.496` |
| `50%` | **`epistemic_knapsack`** | **`1.000`** | **`1.000`** | **`1.000`** | **`0.000`** | **`0`** | **`1.000`** | **`1.000`** | **`0.056`** |
| `25%` | `uncompressed` | `0.258` | `0.258` | `0.000` | `0.000` | `33` | `0.258` | `0.258` | `0.246` |
| `25%` | `extractive` | `0.935` | `0.935` | `0.962` | `0.206` | `0` | `0.935` | `0.710` | `0.073` |
| `25%` | `state_machine` | `0.935` | `0.935` | `0.962` | `0.000` | `0` | `0.935` | `0.935` | `0.066` |
| `25%` | `atomic_fact` | `1.000` | `1.000` | `0.000` | `0.000` | `0` | `1.000` | `1.000` | `0.060` |
| `25%` | `causal_dependency` | `0.935` | `0.935` | `0.962` | `0.000` | `0` | `0.935` | `0.935` | `0.067` |
| `25%` | **`epistemic_knapsack`** | **`1.000`** | **`1.000`** | **`1.000`** | **`0.000`** | **`0`** | **`1.000`** | **`1.000`** | **`0.056`** |
| `10%` | `uncompressed` | `0.000` | `0.000` | `0.000` | `0.000` | `17` | `0.000` | `0.000` | `0.097` |
| `10%` | `extractive` | `0.677` | `0.677` | `0.731` | `0.176` | `0` | `0.677` | `0.484` | `0.054` |
| `10%` | `state_machine` | `0.677` | `0.677` | `0.731` | `0.000` | `0` | `0.677` | `0.677` | `0.048` |
| `10%` | `atomic_fact` | `0.839` | `0.839` | `0.000` | `0.000` | `0` | `0.839` | `0.839` | `0.048` |
| `10%` | `causal_dependency` | `0.677` | `0.677` | `0.731` | `0.000` | `0` | `0.677` | `0.677` | `0.049` |
| `10%` | **`epistemic_knapsack`** | **`0.774`** | **`0.774`** | **`0.769`** | **`0.000`** | **`0`** | **`0.774`** | **`0.774`** | **`0.042`** |
| `5%` | `uncompressed` | `0.000` | `0.000` | `0.000` | `0.000` | `9` | `0.000` | `0.000` | `0.047` |
| `5%` | `extractive` | `0.484` | `0.484` | `0.538` | `0.118` | `0` | `0.484` | `0.355` | `0.039` |
| `5%` | `state_machine` | `0.484` | `0.484` | `0.538` | `0.000` | `0` | `0.484` | `0.484` | `0.035` |
| `5%` | `atomic_fact` | `0.645` | `0.645` | `0.000` | `0.000` | `0` | `0.645` | `0.645` | `0.037` |
| `5%` | `causal_dependency` | `0.484` | `0.484` | `0.538` | `0.000` | `0` | `0.484` | `0.484` | `0.035` |
| `5%` | **`epistemic_knapsack`** | **`0.613`** | **`0.613`** | **`0.615`** | **`0.000`** | **`0`** | **`0.613`** | **`0.613`** | **`0.033`** |

### B. Combined with Winning Hybrid Admission (`admit_hybrid_epistemic_gate` -> Compressor)

| Budget | Strategy | Fact | Cond | Evid | Dead-End Leak | Unsup Claims | Task Hit | Net Utility | Ratio |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `75%`–`50%` | `uncompressed` | `1.000` | `1.000` | `0.000` | `0.000` | `0` | `1.000` | `1.000` | `0.063` |
| `75%`–`50%` | `epistemic_knapsack` | `1.000` | `1.000` | `1.000` | `0.000` | `0` | `1.000` | `1.000` | `0.056` |
| `25%` | `uncompressed` | `0.968` | `0.968` | `0.000` | `0.000` | `0` | `0.968` | `0.968` | `0.061` |
| `25%` | `causal_dependency` | `0.935` | `0.935` | `0.962` | `0.000` | `0` | `0.935` | `0.935` | `0.067` |
| `25%` | **`epistemic_knapsack`** | **`1.000`** | **`1.000`** | **`1.000`** | **`0.000`** | **`0`** | **`1.000`** | **`1.000`** | **`0.056`** |
| `10%` | `uncompressed` | `0.710` | `0.710` | `0.000` | `0.000` | `0` | `0.710` | `0.710` | `0.044` |
| `10%` | `causal_dependency` | `0.677` | `0.677` | `0.731` | `0.000` | `0` | `0.677` | `0.677` | `0.049` |
| `10%` | **`epistemic_knapsack`** | **`0.774`** | **`0.774`** | **`0.769`** | **`0.000`** | **`0`** | **`0.774`** | **`0.774`** | **`0.042`** |
| `5%` | `uncompressed` | `0.516` | `0.516` | `0.000` | `0.000` | `0` | `0.516` | `0.516` | `0.033` |
| `5%` | `causal_dependency` | `0.484` | `0.484` | `0.538` | `0.000` | `0` | `0.484` | `0.484` | `0.035` |
| `5%` | **`epistemic_knapsack`** | **`0.613`** | **`0.613`** | **`0.615`** | **`0.000`** | **`0`** | **`0.613`** | **`0.613`** | **`0.033`** |

*Note: Adding `admit_hybrid_epistemic_gate` completely eliminated `extractive`'s standalone dead-end leakage (`0.235` -> `0.000`) and lifted `extractive`'s `NetU` from `0.742` to `1.000` at `75%`/`50%`!*

---

## 3. Exact Compression Cliff Analysis (With Hybrid Admission)

| Turns | Orig Tok | `25%` (`tok`) | `epistemic_knapsack` / `causal_dependency` | `10%` (`tok`) | `epistemic_knapsack` / `causal_dependency` | `5%` (`tok`) | `epistemic_knapsack` / `causal_dependency` |
|---:|---:|---:|---|---:|---|---:|---|
| `10` | `253` | `63` | **`1.000`** / `0.500` | `25` | `0.000` / `0.000` *(cliff)* | `13` | `0.000` / `0.000` |
| `25` | `598` | `150` | **`1.000`** / `0.750` | `60` | **`0.500`** / `0.250` *(cliff)* | `30` | `0.250` / `0.000` |
| `50` | `1,084` | `271` | `1.000` / `1.000` | `108` | **`0.600`** / `0.400` *(cliff)* | `54` | `0.200` / `0.200` |
| `100` | `2,011` | `503` | `1.000` / `1.000` | `201` | **`0.833`** / `0.667` | `101` | **`0.500`** / `0.333` *(cliff)* |
| `250` | `4,877` | `1,219` | `1.000` / `1.000` | `488` | `1.000` / `1.000` | `244` | **`1.000`** / `0.714` *(cliff for causal)* |
| `500` | `9,695` | `2,424` | `1.000` / `1.000` | `970` | `1.000` / `1.000` | `485` | `1.000` / `1.000` *(uses `234` tok = `2.41%`)* |

**Empirical rule:** Usefulness drops steeply once **available budget falls below `~33–35` tokens per irreducible verified rule** (`epistemic_knapsack`) or **`~43` tokens per rule** (`causal_dependency`). Fixed percentage budgets severely distort both extremes: they **starve short conversations** (`10` turns at `10%` = `25` tokens, cannot hold a single complete fact+condition+evidence tuple) while **under-constraining noisy long logs** (`500` turns at `5%` = `485` tokens, double what is actually needed).

---

## 4. Failure Examples & Honest Limitations

1. **Naive tail truncation (`uncompressed` standalone)**: At `25%` budget (`10–500` turns), `uncompressed` dropped `74.2%` of critical discoveries spread across earlier turns and still emitted `33` unsupported speculative claims (`NetU=0.258`). At `10%` and `5%`, hit rate collapsed to **`0.000`**.
2. **Salience-only selection leaks revoked smoke tests (`extractive` standalone)**: Without late-invalidation gating, `extractive` leaked `23.5%` of dead ends (`c02_t2`-style `"Deadlock disappeared in smoke test..."` and `cdn_cache` smoke trap) because passing smoke tests score positively on `exit=0`.
3. **Silent provenance stripping (`atomic_fact`)**: At `10%` and `5%`, `atomic_fact` dropped the semicolon-separated evidence clause (`"verified roundtrip test passed"`), producing `0.000` evidence preservation — visually flattering fact recall while breaking auditability.
4. **Hard atomic floor (`10` turns, `10%` = `25` tok)**: Every strategy returned `0.000` because no valid fact+condition+evidence bundle fits in `25` tokens. Withholding beats emitting truncated/unqualified rules.
5. **Known benchmark limitations (disclosed honestly)**:
   - Critical discoveries in the synthetic generator keep their implicit condition inside the **same turn**; cross-turn condition detachment (e.g., condition stated 5 turns before the fix) was not stressed here and should be tested in a follow-up experiment.
   - `encode_ms` and `retrieve_ms` were sub-millisecond locally (pure regex/BM25, no LLM calls).
   - Fixed template family (`6` templates) across `10–500` turns means `500`-turn scaling measures **signal-to-noise rejection**, not `100` distinct competing discoveries.

---

## 5. Recommendations

1. **Budget by *retained-rule count* (minimum `35–40` tokens/rule), NOT a fixed fraction of raw conversation length.**
2. **Always run `admit_hybrid_epistemic_gate` BEFORE compression.** Admission provides the largest single reduction in bloat (`-93.7%`), dead-end leakage (`0.000`), and unsupported claims (`0`).
3. **Use `epistemic_knapsack` (boilerplate compaction + inline `[exit=0]` + value/token packing) rather than `atomic_fact`.** Never buy extra fact recall by deleting evidence provenance.
4. **Hard-refuse budgets below one complete atomic bundle** (consistent with `G3` owner decision — abstaining is safer than delivering a rule stripped of its condition).

## 6. Reproduction Commands

```bash
cd /Users/harsha/Harsha/Code/squirrel/Squirel-review
python3 experiments/antigravity/exp_mc_memory_compression.py
python3 -m unittest tests.test_review_memory_compression -v
```
