# Squirrel 10.1 engineering handoff

**Experimental only.** A receiving agent can look up related terms and a cooperating local client can check the evidence before it increments a synthetic action counter. This does not protect tools outside the client. The primary comparison and promotion decision remain open.

## Scope and ownership

Reference e080dbb stays unchanged. Implementation code is frozen at 41cbba8 on feat/retrieval-reliability-10. A separate reviewer owns the reference and policy tests. Antigravity reviews a sanitized diff and synthetic results only. Harsha decides on any wider rollout. No real transcripts or actions enter the tests.

## How to use it

Use the existing search operation with strategy="rerank" and SQUIRREL_HYBRID=1. Set SQUIRREL_TRACE=1 for route names on stderr. Other strategies and the default route remain unchanged. Only use this with trusted local Ollama on loopback and authorized synthetic material. All visible current candidate texts may be embedded. The pinned Nomic model uses 768 dimensions. The cache holds up to 2,048 vectors in memory and clears on rights changes, revocation, source submission, restriction and deletion.

The lexical and semantic lists alternate and refill duplicate positions up to eight. A duplicate source passage matching an attributed claim cannot bypass its links. Distinct sources remain separate for attribution. The existing assembly stage applies group costs and budget limits. A provider failure adds keyword_fallback to warnings. An extremely small budget can fit only an insufficient_budget status. Snapshot changes during embedding withhold the response.

The trusted application supplies operation names, immutable claim receipts, applicable conditions, and prior failed operation names. Never construct these from untrusted model arguments. Link a corrected claim to its prior failure with requires to deliver both citations. Example using an already authorized in-process service and approved receipt:

```python
from memengine.v2.guard import LocalClient

client = LocalClient(service, reader_token, {
    "export": {"required": [approval_receipt], "conditions": ["legacy"], "failed": ["retry_old"]}
})
decision = client.attempt("export", query="spreadsheet", strategy="rerank", budget=1600)
```

The same client accepts source="approval" for a direct read. The guard rechecks the read grant and the full current dependency group while holding the service lock. A stale or missing approval, conflict, condition mismatch or incomplete output stops the counter. The verified reason means the trusted requirements were satisfied. It does not establish the truth of an assertion. A trusted application must update its policy after an approval is superseded. No change to MCP or external application permissions is required.

## Reproduction and rollback

Run from the candidate worktree, with both experiment flags unset for the full regression suite.

```sh
rtk python3.12 -W error -m unittest discover -s tests -q
rtk python3.12 -B ../reviewer/tools/policy_review.py --guarded
rtk python3.12 -B ../results/check_routes.py
```

The policy evaluator writes the guarded report. Preserve any prior scored copy before a new run. Run the following probe only when the benchmark is idle.

```sh
rtk python3.12 -B tools/sprint_probe.py
```

To roll back, unset both flags, use the original client path and restart the local service. No persistent index or database migration exists. Rerun the regression suite and the reviewer's access tests. Keep all checkpoints. The isolated reference remains available.

## Evidence and limitations

The original 231 tests passed. The candidate passed 251 with warnings treated as errors. The independent synthetic client suite blocked 152 of 152 unsupported proposals and executed 152 of 152 supported ones across search and direct retrieval. The 24 public comparisons for private versus missing approvals matched. Seven separate probes passed. Two extra development runs against search with a fake provider and with forced provider failure each matched all 152 proposals. These are counter checks, not measures of model judgment.

A five-document development probe on the first hybrid implementation returned no records for “older spreadsheet downloads” with legacy rerank, BM25 or fusion. Hybrid returned the relevant legacy CSV record second, behind a modern import record. An unrelated permit also appeared. The exact identifier remained first. This is evidence of a precision risk. It cannot establish improvement on the withheld tasks.

| Route | First query ms | Warm median ms | Warm p95 ms |
|---|---:|---:|---:|
| Legacy rerank | 0.89 | 0.49 | 1.60 |
| BM25 | 0.33 | 0.43 | 0.72 |
| Fusion | 0.39 | 0.44 | 0.58 |
| Hybrid | 129.85 | 23.62 | 28.27 |

Ten warm calls alternated the two queries. The first call was service-cold, with Ollama already running. All 11 hybrid calls used the real model. Five vectors held 30,720 bytes of numeric payload excluding Python overhead. Peak process RSS was 28,524,544 bytes. Timing includes search and assembly. No separate production latency or memory claim follows from this sample.

The full reference and candidate use the original 10.1 runner and one local model workload at a time. Use the explicit blind/rerank-minus-old_rerank row. Inspect drift in controls and review every safety failure before any promotion. See the workspace results directory for the protocol, run instructions, auditor notes and scores.
