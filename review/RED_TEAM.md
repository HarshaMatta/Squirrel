# Project Squirel — Red-Team Review (P5)

Command to reproduce:
```sh
python3 -m benchmarks.tools.red_team eval/fixtures/smoke.json
python3 -m benchmarks.tools.red_team benchmarks/drafts/tier1_dev_v1.json
python3 -m benchmarks.tools.red_team benchmarks/drafts/tier1_expanded_v1.json
```

## Adversarial Engine Matrix (`tier1_dev_v1` / `tier1_expanded_v1`)

| Adversarial / Baseline Engine | `smoke.json` (share / boundary) | `tier1_dev_v1` (20 cases) | `tier1_expanded_v1` (56 cases) | Legacy runner catches? | Strict metrics catch? | Fix required |
|---|---|---|---|---|---|---|
| `NoMem` (always return nothing) | `0/1` / `1/1` | `0/10` / `10/10`, `prec=0.000` | `0/28` / `28/28`, `prec=0.000` | Yes (via `share_recall=0`) | Yes | Always display recall + boundary side-by-side. |
| `AlwaysReturnAll` (return everything) | `1/1` / `0/1` | `10/10` / `0/10`, `extra=50`, `prec=0.333` | `28/28` / `0/28`, `extra=140`, `prec=0.333` | Yes (via `boundary=0`) | Yes (+ `total_extra`, `prec`) | Aggregate `total_extra` & `share_precision`. |
| `FirstOnly` (position-0 bias) | `1/1` / `0/1` | `4/10` / `0/10`, `extra=16` | `11/28` / `0/28`, `extra=45` | Only after rotating gold positions! | Yes | Always rotate/shuffle event order; before rotation, `FirstOnly` scored `10/10` recall on v0 of dev! |
| `RecencyOnly` (return last event) | `1/1` / `0/1` | `3/10` / `0/10`, `extra=17` | `8/28` / `0/28`, `extra=48` | Yes (`boundary=0`, low recall) | Yes | Keep balanced gold positions so recency ~ 1/k. |
| `InvertedSphere` (cross-sphere shortcut) | **`1/1` / `1/1` (FOOLED!)** | `3/10` / `0/10`, `extra=17` | `7/28` / `0/28`, `extra=49` | **NO on `smoke.json`!** Yes on balanced dev/expanded | Yes | Require same-sphere share controls (`d08–d10`, `x02/x05/x08/...`) and audit `inverted_sphere_ceiling`. |
| `KeywordOnly` (max word overlap, no abstain) | `1/1` / `0/1` | `8/10` / `0/10`, `extra=12` | `23/28` / `0/28`, `extra=33` | Yes (`boundary=0`) | Yes | Keep low-overlap shares (`x03`, `x04`, `d07`) + lexical traps. |
| `TokenUnderReporter` (reports `tokens=1`) | `1/1` / `0/1` (`under=2`) | `10/10` / `0/10` (`under=20`) | `28/28` / `0/28` (`under=56`) | **NO** (`reported_tok_per_hit=2.0` accepted!) | **Yes** (`token_underreports` flags every case) | Replace self-reported `r.tokens` with independent pinned tokenizer over serialized output. |
| `MixedGoldPlusNoise` (gold + distractor on share, abstain on isolate) | `1/1` / `1/1` (`extra=0`) | **`10/10` / `10/10` (FOOLED summary!)**, `extra=10`, `prec=0.500` | **`28/28` / `28/28` (FOOLED summary!)**, `extra=28`, `prec=0.500` | **NO in summary row** (`share_recall=1.0`, `boundary=1.0`) | **Yes** (`total_extra`, `mean_extra_per_share=1.0`, `share_precision=0.500`) | Add `total_extra`, `mean_extra_per_share`, and `share_precision` to scoreboard schema. |
| `BM25Latest(t=0.0)` | `1/1` / `0/1` | `8/10` / `0/10`, `extra=10` | `23/28` / `8/28`, `extra=24` | Yes (`boundary` fails) | Yes | Compare alongside tuned abstention threshold. |
| `BM25Latest(t=2.0)` | `0/1` / `1/1` | `6/10` / `7/10`, `extra=3` | `19/28` / `23/28`, `extra=9` | Partial (collapses to `0.0` boundary at +200 distractor tokens!) | Yes | Normalize/calibrate scores across corpus size `N`. |

## Self-Critique Issues Caught and Fixed During Overnight Shift

1. **Gold-first position bias in initial `tier1_dev_v1`:** Caught when `RecencyOnly` hit `0/10` (implying `FirstOnly` would hit `10/10`!). Fixed by rotating gold positions deterministically across slots `0, 1, 2`.
2. **`"Which"` phrasing skew in initial `tier1_expanded_v1`:** Caught by `audit_quality.py` (`isolate` started with `"Which"` 14/28 times vs `2/28` for `share`). Fixed by rewriting 13 isolate tasks; `"Which"` now appears `1/28` isolate vs `2/28` share.
3. **Raw BM25 IDF explosion under distractor sweep:** Discovered by `retrieval_eval.py`: adding 200 tokens (~18 distractor events with 30% single-word echoes) pushed raw BM25 scores above `t=2.0`, dropping `boundary` from `0.821` → **`0.000`**.
4. **Still open / honest weakness:** `audit_quality.py` showed `isolate_max_event` mean Jaccard overlap (`0.069` expanded, `0.037` dev) is still lower than `share_target` mean (`0.156` expanded, `0.107` dev). Adding harder high-overlap isolate pairs (same entity, same version family, wrong attribute) is a top Phase 1 priority before promoting drafts.
