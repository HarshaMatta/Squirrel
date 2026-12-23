# M4 · Progressive retrieval

The local service can search across a grant’s task without knowing a source name in advance. It returns an overview and lets the caller spend the remaining budget on evidence. The older retrieve operation still supports exact per-source inspection. No ranking method has earned promotion for every workload.

## Use search and expand

Use a grant from the [local supervisor](../m2/README.md). The task, user, workspace and policy come from that grant. Use a private pipe for the token. The following example uses Python variables supplied by a trusted launcher.

```python
from memengine.v2.server import request

reply = request(socket_path, token, "search", query="legacy export",
                conditions=["legacy"], strategy="fusion", allocation="adaptive",
                budget=1000, overview_budget=400, mode="progressive")
if "error" in reply:
    raise RuntimeError(reply["error"])
overview = reply["result"]
for item in overview["items"]:
    if "ref" in item:
        evidence = request(socket_path, token, "expand",
                           session=overview["session"], ref=item["ref"])
        break
```

- **context** returns material for the caller to assess. A reported claim remains attributed. An excerpt is data and carries no authority to instruct an agent.
- **clarify** signals a scope condition, conflicting statements, possible competing drafts, unavailable dependency or freshness issue. Ask about a material unresolved condition before acting.
- **abstain** means the ranking method found no matching evidence. Retrieval can miss relevant material. Ask for the missing context instead of guessing.
- **insufficient_budget** withholds an incomplete group or excerpt. Start a new request with more capacity if needed. A limit too small for even the minimal envelope raises an invalid request error.

The default budget is 400 units. The optional overview limit reserves room for expansion. The six-digit remaining field is a decimal string so that its serialized cost is constant. Count the full successful JSON result envelope with the existing squirel_offline_tok_v1 proxy. This is an offline comparison unit, not a vendor token count. The session cap applies to search plus successful expand responses. Separate searches and direct inspection are independent requests.

### Evidence and boundaries

A contribution can include lists of current, readable claim receipt IDs in requires and conflicts. A prerequisite is directional. A conflict applies in both directions. Retrieval follows the transitive closure and either presents the required group together or withholds it. A missing or restricted member suppresses the dependent group. Cross-source references to grant-private originals are rejected. Exact conditions stay on the claim. Missing conditions prompt clarification. The service never treats a report as independent verification.

The draft comparison heuristic groups provisional excerpts sharing at least two significant terms, including compound identifiers. It flags a possible disagreement. It cannot determine the meaning of arbitrary contradictory prose. An excerpt longer than 96 proxy units gets an expansion reference instead of a clipped sentence. An expansion returns the full permitted excerpt or an insufficient-budget result. The complete allocation includes evidence in the first response.

Each expansion is single-use and bound to the original grant. The service rechecks rights and rebuilds the visible view before release. Changes invalidate the session conservatively, including unrelated changes to the visible task. The service holds at most 256 sessions for five minutes each. Restart drops all sessions. Reissue search after an unavailable reference. The service holds references and a fingerprint, not a persistent copy of the response.

Progressive search exposes pending revisions and marks older claims stale. Strong search waits up to timeout_ms, bounded to five seconds, and excludes prior-revision claims. It conservatively requires processing to finish for every visible source in the task. The current implementation scans that task under the service lock. Large-workspace latency, concurrent scaling and more selective freshness checks remain research work.

## Experiments

The [rankers](../../memengine/v2/ranking.py) operate on the same permitted corpus. Lexical uses V1 query coverage. BM25 uses the existing implementation. Graph adds one-hop propagation to lexical seeds. Distributional search builds sparse term-context vectors from the local task and scores cosine similarity. Fusion uses reciprocal rank across lexical, BM25 and distributional candidates. Rerank adds a coverage filter and phrase preference. The local distributional method needs words in the corpus and can miss unseen synonyms. Pretrained embeddings and learned reranking were unavailable. No model was downloaded.

The [allocator](../../memengine/v2/context.py) compares four strategies. Adaptive weighs relevance against the square root of estimated group size. Greedy divides by size. Fixed allows one third of the overview per group. Complete packs evidence with each group. Every strategy checks the final serialized size. The provisional defaults are lexical and adaptive, with no automatic promotion based on these examples.

### What the measurements show

The [scoreboard](scoreboard.json) contains 546 diagnostic queries across 78 configurations. Six V2 rankers × four allocations × three caps plus two original V1 controls × three caps ran on seven synthetic cases. Cases probe exact identifiers, absent conditions, paraphrases, conflicts, misleading overlap, no answer and a procedure. The checks score required material and warnings, with extras reported separately. They cannot establish whether an agent would complete a task.

| At 400 units | Checks passed / 7 | Extra records | Complete evidence / 5 positive cases |
| --- | ---: | ---: | ---: |
| V1 lexical, original bundles | 5 | 3 | 4 |
| V2 lexical, complete | 4 | 1 | 3 |
| V2 lexical, fixed | 3 | 1 | 2 |
| V2 lexical, greedy | 6 | 3 | 2 |
| V2 lexical, adaptive | 6 | 3 | 2 |
| V2 rerank, adaptive | 6 | 0 | 2 |

The V1 controls use synthetic verified notes and their original serialized card budgets. V2 uses attributed claims, provenance, warnings and expansion costs. Compare these as different system paths. V2 lexical with adaptive allocation delivered complete evidence in 5/5 positive cases at 1,000 and 2,000 units, compared with 2/5 at 400. At 1,000, follow-up calls consumed 1,348 of 3,192 units across seven queries. No diagnostic returned a partial declared conflict or lost an attached condition. Missing a whole group is still a miss.

**Approved M0 development cases.** The separate raw-source run found a real relevance tradeoff. BM25, fusion and distributional search surfaced the encoding evidence but also supplied it for an unrelated delimiter question. Lexical, graph and rerank missed that encoding evidence. All six abstained on the underspecified export question. No answer-generating agent was tested. Deletion removed results and revocation denied the reader for all six methods.

Initially lexical search surfaced only one competing draft. The revised grouping heuristic surfaced both under five methods. Rerank returned neither. This change used the development cases, so these are development results only. The held-out project was not opened or scored. Keep the stricter reranker and broader alternatives available while collecting more independent cases.

## Reproduction

```sh
rtk proxy python3.12 -m unittest
rtk proxy python3.11 -m unittest tests.test_m4
rtk proxy python3.14 -m unittest tests.test_m4
rtk proxy python3.12 -m tools.m4_bench results/m4-repeat.json
rtk proxy cmp results/m4-repeat.json docs/m4/scoreboard.json
rtk proxy python3.12 -m tools.m2_probe
rtk proxy python3.12 -m eval.intelligence_run --suite dev --offline --out results/m4-repeat
```

Use new output paths. The [benchmark](../../tools/m4_bench.py) fixes synthetic record IDs to reproduce wire costs. The two runs matched byte for byte. The 3,600 normalized V1 observations still matched M0. The full Python 3.12 suite passed 199 tests. The 13 M4 tests also passed on Python 3.11 and 3.14. The macOS socket probe verified that a second sandboxed client could not use the first client’s expansion reference and revocation denied further access. These scripted clients do not establish M5.
