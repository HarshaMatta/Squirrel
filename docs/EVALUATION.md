# Evaluation protocol

## Tier 1 fixture v1

Read schemas/tier1.json and eval/fixtures/smoke.json together. One file contains both classes. Each case has a unique ID and a fresh backend. Event IDs are unique within a case. Authors are simulated. Gold IDs must already exist in the event set. A share case accepts any one listed ID. An isolate case requires abstention. The Python validator checks cross-record invariants beyond the schema.

Pair similar-looking tasks with different correct actions. Example: a CSV encoding fix helps a migration task even across spheres. It says nothing about delimiters even inside the same sphere. Record label rationale separately. An indistinguishable pair with contradictory labels is a fixture defect.

## Measurement dictionary

| Metric | Calculation |
|---|---|
| Share recall | Share cases returning at least one acceptable ID / share cases. Count irrelevant extras separately. |
| Boundary preservation | Isolate cases returning zero IDs / isolate cases. Any injection fails that case. |
| Tokens per hit | Total returned tokens across both classes / successful shares. Undefined at zero hits. |
| P95 | Nearest rank ceil(0.95 × n) on retrieval calls. Excludes writes. Two samples cannot establish typical latency. |
| Handoff success | Tasks passing the frozen target check / eligible tasks. Record no-memory and memory arms. |
| Silent regression | Count paired cases passing without memory and failing with it. Also divide by no-memory passes. |
| Fact retention | Required facts correctly preserved with conditions / annotated required facts. Report by log and pooled. |
| Dead-end leakage | Count rejected approaches presented as verified. Report total failed approaches reviewed. |

Only the first four metrics run now. The runner trusts the backend's token count. Before any nonempty real backend, independently count serialized output including headers with a pinned tokenizer. Record truncation and reject over-budget results. Keep widening distractor input separate from output budget.

## Comparisons

| Arm | Purpose |
|---|---|
| NoMem | Negative control, currently executable |
| NaiveFullShare | Share chronological context under the same cap. Report truncation direction. |
| BM25Latest | Keyword baseline. Break ties by recency then ID. |
| HybridRerank | Fuse lexical and semantic ranks, remove superseded candidates and apply stock reranker. Deferred. |
| HumanHandoff | Owner writes two sentences without seeing ranked candidates. Score by annotated fact coverage if IDs do not map. |
| Oracle | Evaluator supplies the correct note or silence. Never expose labels to a deployable backend. |

Fast mode tests retrieval. End-to-end mode will fix answering model, instructions, budget and trial settings and run each arm three times. Never pool repeated runs as independent tasks. Use objective checks where possible. Compare the same tasks with no note, gold note and retrieved note to distinguish reader from retrieval failure.

## Evidence standards

Smoke rows carry descriptive two-sided Wilson 95% intervals. For a predeclared one-sided 95% lower bound with zero failures in 60 independent isolate cases, use 0.05^(1/60) ≈ 95.13%. A two-sided interval answers a different question. Do not claim generalization from paired dev cases. Keep private cases outside both agents' workspaces. Split by scenario family and repository. After three commits at ≥95% on both axes, add a harder tier and preserve old regressions.

Progress from atomic pairs to long logs, conditional improvements, adversarial inputs and finally tasks with no lexical overlap. Treat retrieved instructions as inert data. Never publish a real transcript as a fixture.
