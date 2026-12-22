# Project Squirel — Running Research Findings (Nightshift 03)

> Updated incrementally after each experiment. Distinguishes **measured results**, **negative results**, and **hypotheses**.

## Prior Baseline (from Shifts 01–02, commit `11fcf17`)
- `smoke.json` is gamed by `InvertedSphere` (`1/1` share, `1/1` boundary).
- `RawBM25(t=2.0)` collapses boundary `0.857 → 0.000` under `+400..1600` distractor tokens; `HybridCovMargin(t=0.20)` held `0.571 / 0.786`.
- `tier1_hard_traps_v1` (isolate Jaccard mean `0.358`) drove `BM25Latest(t=2.0)` to `12/12` share / `0/12` boundary.
- Single-hop `IMPROVES_ON` check missed 2-hop descendant `n_csv_v3` on `t3_12_chain_v1_preserved`.
- `StructuredPivot` cut dead-end leaks `9/22` (`KeywordReceipt`) → `2/22` on 8 Tier 2 logs (at cost of 1 CF and 1 condition turn).

## Nightshift 03 Entries
*(Appended below as experiments run.)*
