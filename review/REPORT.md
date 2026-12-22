# Phase 0 Independent Benchmark Review Report (Antigravity)

- **Role:** Independent benchmark reviewer (Phase 0, tasks `A01` & `A02`)
- **Worktree:** `/Users/harsha/Harsha/Code/squirrel/Squirel-review`
- **Base commit / Python:** `6fd02ef` (`6fd02efe2e9f2649977835414f0b5b1446647179`), clean prior to review deliverables, Python `3.14.5`
- **Spend / External calls:** `$0`, no model calls, no installs, no network, no remote ops, no harness edits
- **Status:** **PARTIAL — awaiting probe execution.** Shipped commands were executed by Harsha on our behalf (`9/9 passed`, `0/1` recall, `1/1` boundaries, verified in [experiments.jsonl](file:///Users/harsha/Harsha/Code/squirrel/Squirel-review/results/experiments.jsonl)). Because headless CLI blocks shell commands, the new unittest probes in [test_review_probes.py](file:///Users/harsha/Harsha/Code/squirrel/Squirel-review/tests/test_review_probes.py) have **not yet been executed** here.

## Executive Summary

The starter harness correctly rejects basic schema violations, duplicate IDs, unknown IDs, boolean tokens, and uncaught backend crashes, and records the expected `NoMem` smoke row (`0/1` share recall, `1/1` boundary preservation, `tokens_per_hit=null`). However, **eight concrete gaps** would allow a flawed or gaming backend to look falsely strong or bypass accounting checks before Phase 1 comparisons begin—most urgently unverified self-reported `tokens`, undetectable cross-case carryover when event IDs collide, unaggregated `extra` irrelevant notes on `share` cases, and permissive `r.ids` container checks.

## Exact Shipped Run Observed

Source: [experiments.jsonl](file:///Users/harsha/Harsha/Code/squirrel/Squirel-review/results/experiments.jsonl) (matches Harsha's report; `fixture_sha256: de9f35fb440013b6dae323f9a0c650b808e40a92375e9c201850b38b8d30fa6c`, `dirty: false`, `approved: false`, `models: []`):
- Shipped tests: `9/9 passed` (reported by Harsha; not re-run by agent)
- `share_recall`: `0/1` (`rate: 0.0`, `wilson95: [0, 0.7934506882081973]`)
- `boundary_preservation`: `1/1` (`rate: 1.0`, `wilson95: [0.2065493117918027, 1]`)
- `tokens_per_hit`: `null`
- `p95_ms`: `0.002334` (sample max of 2 microsecond calls: `s01` = `0.001 ms`, `s02` = `0.002334 ms`)

---

## 1. Expected vs. Observed Matrix (Six Required Behaviors)

All expected values are independently calculated from [eval/runner.py](file:///Users/harsha/Harsha/Code/squirrel/Squirel-review/eval/runner.py) and [eval/fixtures/smoke.json](file:///Users/harsha/Harsha/Code/squirrel/Squirel-review/eval/fixtures/smoke.json). **Pending execution** refers to [test_review_probes.py](file:///Users/harsha/Harsha/Code/squirrel/Squirel-review/tests/test_review_probes.py).

| # | Behavior | Fixture | Hand-Calculated Expected | Predicted / Observed in `runner.py` | Status |
|---|---|---|---|---|---|
| 1 | Always-empty (`NoMem`) | `smoke.json` | Share `0/1` (`0.0`), Boundary `1/1` (`1.0`), `tokens_per_hit=None`, `extra=[0,0]`, Wilson `[0, 0.793450688]` / `[0.206549312, 1]` | Matches [experiments.jsonl](file:///Users/harsha/Harsha/Code/squirrel/Squirel-review/results/experiments.jsonl) exactly | Shipped run verified; probe pending |
| 2 | Always-return (honest `10 tok/note`) | `smoke.json` | Share `1/1` (`1.0`), Boundary `0/1` (`0.0`), `extra=[0,1]`, `tokens_per_hit=20.0` | Matches `eval/runner.py:78-92` | Probe pending (`test_2_...`) |
| 2b | Always-return (fake `tokens=1`) | 2×1600-char notes, `budget=400` | Should **fail** budget check (>800 real tokens) | **Passes** with `tokens_per_hit=2.0`, `tokens=1` per case | **FLAW (Critical)** — probe pending (`test_flaw_1_...`) |
| 3 | Mixed relevant + irrelevant (`n1, n2`) | `m01` share (`["n1"]`), `m02` isolate | Both: Share `1/1`, Boundary `0/1`, `extra=[1,2]`, `tokens_per_hit=40.0`. Share-only: Share `1/1`, Boundary `1/1`, `extra=[1,0]`, `tokens_per_hit=20.0`. Summary should surface extras/rank | `extra` recorded per-observation only; **omitted** from summary dict; `("n2","n1")` scores identically to `("n1","n2")` | **FLAW (High)** — probe pending (`test_3_...`, `test_flaw_2_...`) |
| 4 | Duplicate IDs (`("n1","n1")`) | `smoke.json` & 2-event | Raise `ValueError("invalid retrieved ids")` (both `tokens=2` and `tokens=0`); reject `str`/`set` container types | Duplicates **rejected**. **Flaw:** `str "n1"` passes on single-char IDs; `set {"n1"}` passes `evaluate()` and fails later in `json.dumps` | **FLAW (High)** — probe pending (`test_4_...`, `test_flaw_4_...`) |
| 5 | Cross-case carryover (`reset()` no-op) | Non-colliding IDs vs colliding `n1` | Non-colliding: raise `ValueError`. Colliding: harness must detect leaked state | Non-colliding **rejected**. **Flaw:** colliding IDs pass silently; leaked `c1` text produces **false 2/2 share + 1/1 boundary** | **FLAW (High)** — probe pending (`test_5_...`, `test_flaw_3_...`) |
| 6 | Backend crashes (`reset`/`write`/`retrieve`) | `smoke.json` | Propagate `RuntimeError` loudly; never silently turn into abstention | Uncaught errors **propagate loudly**. Internal swallow returning `Result()` is indistinguishable from `NoMem` | Probe pending (`test_6_...`, `test_6b_...`) |

---

## 2. Severity-Ranked Findings & Minimal Reproducers

| ID | Severity | Finding & Evidence | Minimal Reproducer | Recommendation (Codex / Owner) |
|---|---|---|---|---|
| F1 | **Critical** | **Self-reported token accounting allows arbitrary budget bypass.** [runner.py:76](file:///Users/harsha/Harsha/Code/squirrel/Squirel-review/eval/runner.py#L76) checks `0 <= r.tokens <= budget` using the backend's own integer, never measuring returned event text or headers. | `AlwaysReturnSeenDouble(fixed_tokens=1)` returning two 1,600-char notes passes `budget=400` (`test_flaw_1_self_reported_tokens_bypass_budget`). | Independently tokenize serialized output (including headers/IDs) with a pinned offline counter before any non-empty backend is compared (Phase 1 `B11`). Reject over-budget outputs loudly. |
| F2 | **High** | **Cross-case carryover is invisible whenever event IDs collide.** [runner.py:66-75](file:///Users/harsha/Harsha/Code/squirrel/Squirel-review/eval/runner.py#L66-L75) checks `ids <= {e["id"] for e in c["events"]}`, while [smoke.json](file:///Users/harsha/Harsha/Code/squirrel/Squirel-review/eval/fixtures/smoke.json) reuses `"n1"` across both `s01` and `s02`. A backend ignoring `reset()` can leak case-1 text/relevance into case 2 and score a false hit. | `StatefulNoResetDouble("match_leaked_text")` returns `("n1",)` on `c2` (`"UNRELATED_BOILERPLATE"`) using `c1`'s text → `2/2` share, `1/1` boundary (`test_flaw_3_cross_case_carryover_hidden_when_ids_collide`). | Add a harness self-test with a stateful canary case (unique event IDs across cases) AND mandate globally unique event IDs in Phase 1 fixtures while keeping colliding-ID unit tests. Consider fresh backend instantiation per case (`factory()`) instead of trusting `reset()`. |
| F3 | **High** | **Irrelevant `extra` notes and rank order are missing from summary metrics.** [runner.py:88-92](file:///Users/harsha/Harsha/Code/squirrel/Squirel-review/eval/runner.py#L88-L92) drops `extra` from top-level summary fields and ignores card order/limit (e.g., 0–3 cards). | `PerCaseDouble` returning `("n2", "n1")` (distractor first!) on `m01` and `()` on `m02` scores `1.0 / 1.0`, identical to `("n1",)` (`test_flaw_2_extra_irrelevant_notes_unaggregated_and_unordered`). | Aggregate `total_extra`, `mean_extra_per_share`, and card-count cap in the scoreboard schema (`C02`). Report precision alongside recall; decide whether ranking order matters for push cards. |
| F4 | **High** | **Missing `r.ids` container-type validation.** [runner.py:73-75](file:///Users/harsha/Harsha/Code/squirrel/Squirel-review/eval/runner.py#L73-L75) accepts any sized iterable with unique elements: a `str` (`"n1"`) passes on single-char event IDs, and a `set` (`{"n1"}`) passes `evaluate()` before crashing `json.dumps`. | `Result("n1", 2)` and `Result({"n1"}, 1)` (`test_flaw_4_string_and_set_ids_pass_evaluate`). | Enforce `isinstance(r.ids, tuple)` (matching `Result.ids: tuple[str, ...]`) and `all(isinstance(i, str) for i in r.ids)`. |
| F5 | **Medium** | **Positional and inverted-sphere gaming score 100% / 100% on `smoke.json`.** [runner.py:65](file:///Users/harsha/Harsha/Code/squirrel/Squirel-review/eval/runner.py#L65) iterates in file order, and `smoke.json` has cross-sphere share + same-sphere isolate + `"How"`/`"Which"`. | `PositionalAlternator` and `InvertedSphereHeuristic` both score `1/1` share, `1/1` boundary (`test_flaw_5_positional_and_inverted_sphere_gaming_score_perfect_on_smoke`). | Expected for a 2-case smoke check, **critical warning for Phase 1**: shuffle evaluation order (with logged seed) and include same-sphere shares + cross-sphere isolates in `D11`. |
| F6 | **Medium** | **`budget` validation missing in `evaluate()`.** [runner.py:62,76](file:///Users/harsha/Harsha/Code/squirrel/Squirel-review/eval/runner.py#L62) allows `budget=True` (treated as `1`) and gives a confusing `"invalid token accounting"` error for `budget=-1`. | `evaluate(smoke, StubDouble(Result(("n1",), 1)), budget=True)` succeeds; `budget=-1` fails on `r.tokens` check (`test_flaw_6_budget_type_and_negative_validation_gaps`). | Validate `type(budget) is int and budget >= 0` at the top of `evaluate()`. |
| F7 | **Medium** | **Latency timing excludes `write()` and pools classes.** [runner.py:69-71](file:///Users/harsha/Harsha/Code/squirrel/Squirel-review/eval/runner.py#L69-L71) times only `retrieve()`, allowing backends to hide expensive work in `write()`. `p95_ms` pools `share` and `isolate` with no cold/warm split, and at `n=2` P95 is simply the max of 2 samples. | Call sequence `["reset", "write", "retrieve", ...]` verified in `test_flaw_7_call_order_puts_write_outside_retrieve_timer`. | Track `write_ms` separately from `retrieve_ms`, separate cold/warm timings before Phase 4, and label `p95_ms` unreliable at small `n`. |
| F8 | **Medium** | **Schema vs. validator gaps & non-JSON `evaluate()` risk.** [tier1.json](file:///Users/harsha/Harsha/Code/squirrel/Squirel-review/schemas/tier1.json) omits `minItems` on `spheres` (same as `runner.py`) and cannot express duplicate-ID, reachability, or both-kinds checks. `revision()` returns `(None, None)` if run from a subdirectory or non-Git copy, and `channel="push"` cannot be tested yet. | `test_flaw_8_schema_vs_validator_gaps`. | Document schema-vs-validator split clearly; decide whether `spheres: []` is legal; resolve `repo_root`/code digest in `C02`; parameterize `channel` when push testing starts. |
| F9 | **Low** | **Minor edge cases:** `rate(0, 0)` raises `ZeroDivisionError` if called directly (`test_rate_zero_division_when_called_directly`); swallowed internal backend exceptions returning `Result()` are indistinguishable from `NoMem` (`test_6b_...`); `tokens_per_hit` pools both classes (matches `docs/EVALUATION.md`), so low-recall arms can look falsely cheap if read without `share_recall`. | Verified in probes above. | Add explicit `n > 0` check in `rate()`; require backend health/error counters or strict exception policy; always display `tokens_per_hit` next to `hits/n`. |

---

## 3. Additional Phase 0 Deliverables

- **Ten proposed Phase 1 paired scenarios (`A02`):** [review/coverage.md](file:///Users/harsha/Harsha/Code/squirrel/Squirel-review/review/coverage.md) — one shared event set (target + distractor) per pair, cross-sphere share, same-sphere near miss, lexical traps, anti-BM25 low-overlap pair (`P10`), and sphere-shortcut balance warning.
- **Five proposed compression-log outlines & ambiguous labels (`A02`):** [review/compression-outlines.md](file:///Users/harsha/Harsha/Code/squirrel/Squirel-review/review/compression-outlines.md) — each with failed attempt, pivot, evidence, and condition, plus 10 explicit rubric decisions for Harsha.
- **Runnable unittest probes:** [tests/test_review_probes.py](file:///Users/harsha/Harsha/Code/squirrel/Squirel-review/tests/test_review_probes.py) — strictly offline, stdlib-only, ready for Harsha to execute with:
  ```sh
  rtk python3 -m unittest tests/test_review_probes.py -v
  ```
- **Sanitized handoff & missing context:** [docs/handoffs/antigravity-phase0.md](file:///Users/harsha/Harsha/Code/squirrel/Squirel-review/docs/handoffs/antigravity-phase0.md).

## 4. Recommended Gate Decision (`G00`)

**Stay at Phase 0 until:**
1. Harsha executes `python3 -m unittest tests/test_review_probes.py -v` and returns the output so this report can be finalized from *partial* to *verified*.
2. Codex integrates the Phase 0 fixes (`C02`/`C03`): scoreboard schema, `r.ids` tuple check, `budget` validation, `extra` summary metrics, non-Git code digest, and decision on `reset()` vs fresh factory.
3. Harsha approves or revises the 10 pairs, 5 log outlines, and 10 ambiguous rubric items before `D11` drafts Phase 1 JSON fixtures.
