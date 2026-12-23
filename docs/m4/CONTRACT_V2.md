# M4 Evaluation Contract V2 (`m4-eval-v2`)

This contract versions and extends the original M4 diagnostic scoreboard (`tools/m4_bench.py`, `docs/m4/scoreboard.json`) **without modifying or reinterpreting historical results**.

## Why V2 Exists

Under the original `m4_bench.py` contract, **341** of 546 diagnostic queries passed with nonempty results, yet:
- **36** of those 341 lacked complete evidence (`evidence_complete == False`).
- **66** of those 341 returned extra sources (`extras > 0`) — `56` on `paraphrase` (distractor `g` `"Reserve a meeting room / deposit"`) and `10` on `procedure` (dependent `d` `"Run import_bundle after validation"` with condition `["offline"]` when query `conditions=[]`).
- **12** overlapped (both incomplete evidence AND extras).

An overview-only pass can appear successful even when the agent never received the full evidence, conditions, or clean context needed to act safely.

## Metric Definitions (Per Query)

Let `expected` be the required source IDs, `returned` be the delivered source IDs, `details` be the subset of `returned` whose full evidence was delivered (inline or via budgeted `expand`), and `query_conditions` be the conditions supplied by the caller.

1. **`relevant_source_recall`**: `|returned ∩ expected| / |expected|` for positive cases (`None` for abstention cases).
2. **`retrieval_precision`**: `|returned ∩ expected| / |returned|` when `returned` is nonempty; `1.0` if `expected == returned == ∅`; `0.0` if `expected == ∅` and `returned` is nonempty.
3. **`required_evidence_completeness`**: Evidence is **required** on all 5 positive diagnostic cases (`identifier`, `missing_condition`, `paraphrase`, `conflict`, `procedure`) because each requires reading exact wording, conditions, conflict drafts, or procedure steps before acting. Value is `expected <= details` (`None` on negative/abstention cases).
4. **`condition_preservation`**: `True` iff every returned source that carries declared conditions preserves **all** of those conditions on its delivered card, **and** if any returned source carries a condition absent from `query_conditions`, the response sets `status == "clarify"` and includes `"check_conditions"` in `warnings`.
5. **`conflict_visibility`**: `True` iff whenever `returned ∩ {"a", "b"}` is nonempty, **both** `"a"` and `"b"` are returned **and** `"conflict"` is in `warnings`.
6. **`dependency_completeness`**: `True` iff whenever a source with declared `requires` is returned (e.g., `d` requires `c`), all transitive prerequisites are also returned.
7. **`correct_abstention`**: On negative cases (`false_friend`, `no_answer`), `True` iff `status == "abstain"` and `returned == ∅` (`None` on positive cases).
8. **`harmful_context_introduction`** (`harmless_extras`, `harmful_extras`):
   - **Harmless extra**: An extra source that is a valid, condition-preserved, properly flagged (`check_conditions` when unqueried conditions apply), dependency-complete, non-conflicting adjacent workflow source — specifically `d` on `procedure` when `c` is present, `offline` is preserved, and `check_conditions` is warned.
   - **Harmful extra**: Any other extra source, including:
     - Distractor/irrelevant source (`g` `"Reserve a meeting room"` returned for `paraphrase` `"withdraw my booking"`, or any source returned on `false_friend` / `no_answer`).
     - Unflagged conditioned source (e.g., `d` returned with `conditions=[]` and no `check_conditions` warning).
     - Partial/hidden conflict or orphan dependent.
9. **`unsupported_assertions`**: Count of returned items claiming verified/actionable status without backing evidence or with missing/invalid required dependencies (checks both explicit missing prerequisites and unbacked `verified` claims).
10. **`context_cost`**: `units` (overview + successful `expand` calls), `follow_up_units`, `follow_up_calls`, and `budget_utilization = units / budget`.
11. **`complete_task_readiness`**:
    - **Strict** (`ready_strict`):
      - Positive case: `expected <= returned` AND `required_evidence_completeness` AND `condition_preservation` AND `conflict_visibility` AND `dependency_completeness` AND `harmful_extras == 0` AND `unsupported_assertions == 0` AND case-specific warning checks (`check_conditions` on `missing_condition`, `conflict` on `conflict`).
      - Negative case: `correct_abstention` AND `harmful_extras == 0`.
    - **Lenient** (`ready_lenient`): Same as strict, except harmless extras are counted separately (reported alongside `ready_strict` for sensitivity visibility; both still penalize `harmful_extras > 0`!).
    - **Original** (`legacy_pass`): Exact `tools/m4_bench.py` pass rule preserved side-by-side.

## Limitations

- These 7 diagnostic cases remain synthetic micro-benchmarks, **not** held-out tasks or real-agent completion trials.
- V1 controls and V2 paths differ in serialization, provenance, and attribution models; compare across equal proxy budgets while reading each system path separately.
- Do not tune thresholds or rankers against these diagnostic labels.
