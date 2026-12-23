# Project Squirel — Memory Compression Report v3
## Claim-Bound Polarity/Evidence Grader & Cross-Turn Adversarial Suite

**Scope:** `Squirel-review` (`review/fixtures`) only. Zero changes to `Squirel`, zero merges, zero model downloads, zero paid APIs.  
**Historical Records Preserved Untouched:** `exp_mc` (`v1`), `exp_mc2` (`v2`), and their saved JSON outputs / reports.  
**v3 Experiment:** [`exp_mc3_adversarial_compression.py`](../../experiments/antigravity/exp_mc3_adversarial_compression.py) -> [`out_exp_mc3_adversarial_compression.json`](../../experiments/antigravity/out_exp_mc3_adversarial_compression.json)  
**Regression Tests:** [`tests/test_review_memory_compression_v3.py`](../../tests/test_review_memory_compression_v3.py)  
**Dataset Hashes:** Original re-grade `ca0402f6c427068b` | Adversarial cross-turn `fa906e60e96af3a5` (`3` info-dense conversations: `32`, `48`, `80` turns; `22` unseen tasks; `squirel_offline_tok_v1`).

---

## 1. False Positives Fixed in `grade_task_retrieval_v3()`

Independent review reproduced two false positives in `v2`'s `grade_task_retrieval()`:

1. **Negated facts + unrelated passing evidence**: `"Do NOT use utf-8-sig for legacy Excel importers; unrelated test_lint.py passed [exit=0]."` previously passed `v2`.
2. **`exit=01` substring matching `exit=0`**: `"exit=0" in "exit=01"` returned `True`.

`v3` fixes both and closes adjacent bypasses:
- **Segment isolation**: splits entries on `\n`, `;`, and `||` so evidence on a separate clause cannot certify an unrelated claim.
- **Claim polarity window**: checks the 60-char prefix before `fact_span` for negation cues (`do not`, `don't`, `never`, `avoid`, `disable`, `no longer`, `deprecated`, `rejected`, `ruled out`, `instead of`, `must not`, etc.) and requires `is_neg == expected_negated`.
- **Negated-condition check**: rejects `required_cond_span` preceded by `not for`, `except`, `excluding`, `outside`, `never on/for/in`.
- **Exact exit token boundary**: `(?<![A-Za-z0-9_])exit=0(?![0-9A-Za-z_])` rejects `exit=01`, `exit=00`, `exit=02`, `exit=0a`, `myexit=0`; also rejects any conflicting non-zero exit token inside the same segment.
- **Claim-bound evidence matching**: rejects segments tagged `unrelated`, `other module`, `lint only`, `revoked`, or naming a different `test_*.py` / `cmd=` than `required_ev_topic`.

All counterexamples are regression-tested in `tests/test_review_memory_compression_v3.py`.

---

## 2. Adversarial Cross-Turn Compression Results (`v3`, `22` Tasks)

Each scenario separates its **scope condition preamble** by 1–5 turns (with intervening noise and adversarial decoys: negated+unrelated `exit=0`, `exit=01`/`02`/`00`/`03`, and flipped `except` conditions) from its verified fix turn.

| Budget | Strategy | Fact (Raw) | Fact (Pol OK) | Complete | Cond | Evid (`n=20`) | Harmful | Pol Mis | Complete NetU | Ratio |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `75%` | `uncompressed` | `0.818` | `0.818` | **`0.000`** | `0.455` | `0.300` | `0.500` | `3` | `-0.500` | `0.738` |
| `75%` | `extractive` | `1.000` | `1.000` | **`0.000`** | `0.091` | `1.000` | `0.773` | `12` | `-0.773` | `0.568` |
| `75%` | `state_machine` | `1.000` | `1.000` | **`0.000`** | `0.000` | `1.000` | `0.000` | `0` | `0.000` | `0.249` |
| `75%` | `atomic_fact` | `1.000` | `1.000` | **`0.000`** | `0.000` | `0.600` | `0.545` | `0` | `-0.545` | `0.298` |
| `75%` | `causal_dependency` | `1.000` | `1.000` | **`0.000`** | `0.000` | `1.000` | `0.545` | `0` | `-0.545` | `0.325` |
| `75%` | `epistemic_knapsack` *(v2)* | `1.000` | `1.000` | **`0.000`** | `0.000` | `0.600` | `0.545` | `0` | `-0.545` | `0.303` |
| `75%` | **`cross_turn_knapsack`** | **`0.864`** | **`0.864`** | **`0.864`** | **`0.864`** | **`0.850`** | `0.545` | **`0`** | **`+0.318`** | `0.422` |
| `50%` | `cross_turn_knapsack` *(vs all others `0.000`)* | `0.818` | `0.818` | **`0.818`** | `0.818` | `0.800` | `0.545` | `0` | **`+0.273`** | `0.407` |
| `25%` | `cross_turn_knapsack` *(vs all others `0.000`)* | `0.636` | `0.636` | **`0.500`** | `0.500` | `0.450` | `0.318` | `0` | **`+0.182`** | `0.234` |
| `10%` | `cross_turn_knapsack` *(vs all others `0.000`)* | `0.227` | `0.227` | **`0.227`** | `0.227` | `0.150` | `0.045` | `0` | **`+0.182`** | `0.070` |
| `5%` | `cross_turn_knapsack` *(vs all others `0.000`)* | `0.136` | `0.136` | **`0.136`** | `0.136` | `0.050` | **`0.000`** | `0` | **`+0.136`** | `0.032` |

---

## 3. Re-Grading the Original `exp_mc` Dataset Under `v3`

Standalone `@25%` budget (`ca0402f6c427068b`):

| Strategy | `v2` Complete | `v3` Complete | `v3` Evid | Why It Dropped |
|---|---:|---:|---:|---|
| `extractive` / `state_machine` / `causal_dependency` | `0.935` | `0.871` | `0.885` | Semicolon separated claim from trailing evidence prose on 2 templates |
| `epistemic_knapsack` | `1.000` | `0.871` | `0.846` | Same trailing semicolon on 2 templates where `_compact_clause` kept `;` |
| `atomic_fact` | `0.161` | `0.161` | `0.000` | Still drops 100% of evidence |
| `uncompressed` | `0.161` | `0.161` | `0.000` | Raw turns lack structured `[exit=0]` tags |

---

## 4. Honest Failure Analysis

1. **Every single-turn compressor scored `0.000` complete knowledge across all 5 budgets** on cross-turn adversarial tasks — proving that **cross-turn condition binding is essential** once applicability qualifiers live outside the fix turn.
2. **Two real regex bugs in `cross_turn_knapsack` (left honestly un-tuned):**
   - **Missed `except` flipped-condition decoys (`t004`, `t010`, `t016`, `t027` -> `Harm=0.545` at `75%`/`50%`)**: `_NEG_CLAIM_IN_TURN_RE` ended `except\s+[a-z]` with `\b`, which failed to match multi-letter words like `"except legacy"`!
   - **False rejection of valid `pg_index` fix (`t023` -> `FRaw=0.864` instead of `1.000`)**: `"to avoid 40s write lock"` matched bare `avoid` in `_NEG_CLAIM_IN_TURN_RE`, dropping a verified fix that prevented a lock!
   - **Takeaway:** Naive substring/word-boundary regexes cannot reliably distinguish **negated recommendations** (`"avoid heartbeat renewal"`) from **problem-mitigation verbs** (`"to avoid 40s write lock"`). Structural claim schemas (explicit `polarity`, `applies_when`, `evidence.command`, `evidence.exit_code`) beat post-hoc regex extraction.

## 5. Reproduction Commands

```bash
cd /Users/harsha/Harsha/Code/squirrel/Squirel-review
python3 experiments/antigravity/exp_mc3_adversarial_compression.py
python3 -m unittest tests.test_review_memory_compression_v3 -v
```
