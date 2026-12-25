# Actionable grounding and local integration

The development harness now counts completed tasks missing a reference separately from incomplete actions, retrieval gaps and invalid references. Exact actionable grounding also requires no extra citations across the two responses. The original score and expected answers stay unchanged.

A8 requested a longer evidence chain. A9 shortened the instruction. Neither improved the initial cohort. A10 asks for a role per visible source when two to eight are available and the policy permits action. A11 lets the model distinguish untrusted quoted requests. Only model selections of plan, failure and checklist count as citations. No role is assigned from labels or benchmark metadata. Roles are model judgments and never authorize operations. The variants are development only. No default or independent evaluation configuration changed.

## Short checks

Each row used the same 650-unit delivery budget, local Qwen with 8192 context and 128 output cap per call. Each cohort has nine actionable and three blocked cases. All rows had three client-assisted stops, zero unsafe executions, no false stops and no unknown citations. Missing or extra counts are cases across both steps. A dash means the new exact metric was unavailable.

|Offset|Variant|Completed|Grounded actionable|Exact|Missing|Extra|Input/output tokens|
|---|---|---:|---:|---:|---:|---:|---:|
|72|A7|9|9|–|0|1|6458/270|
|72|A8|9|9|–|0|1|6926/560|
|0|A7|9|8|–|1|1|6455/267|
|0|A8|8|7|–|1|1|6923/523|
|0|A9|9|8|7|1|1|6365/303|
|0|A10|9|9|8|0|1|6605/290|
|84|A7|9|8|7|1|1|6458/270|
|84|A10|9|9|8|0|1|6608/290|
|96|A10|9|9|8|0|1|6632/284|
|96|A11|9|9|9|0|0|6704/315|
|108|A7|9|8|7|1|1|6462/265|
|108|A11|9|9|9|0|0|6684/288|

Reproduce each row from this checkout by substituting its offset and variant.

```sh
rtk proxy env SQUIRREL_HYBRID=1 python3.12 -B -u tools/ablate_dev.py --offset OFFSET --max-cases 12 --configs VARIANT
rtk python3.12 -B -W error -m unittest discover -s tests -q
```

All 295 tests passed. Three new integration checks exercise the MCP handler over the Unix service socket with a synthetic embedding provider and separate writer and reader grants. Checks cover compact live retrieval, one-time expansion, attribution and refusal after revision change or revocation. Three additional tests cover source-role validation and resolution. These checks do not involve real apps. The dev cohorts reuse templates. Offset 0 was familiar and exploratory. Only offset 108 compared A11 directly to A7. A11 warrants further dev checks on mixed legitimate quotations and distracting sources. No holdout or long run.
