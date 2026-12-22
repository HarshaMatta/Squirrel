# What to try after a failure

Start with the first failed case. Replay it with the same inputs, identify the earliest wrong decision and change one thing. Log a new row even for a failed hypothesis.

| Observation | Next controlled experiment | Decision |
|---|---|---|
| NoMem scores a share hit | Inspect label routing and reset state | Stop all comparisons until the harness is fixed. |
| Naive sharing passes every isolate | Check empty histories, truncation and whether the trap was present | Investigate coverage with the owner. Never rewrite labels to force failure. |
| Correct note never enters candidate set | Inspect lexical overlap and rank before filtering | Test synonyms or hybrid recall when available. A threshold cannot recover an absent note. |
| Correct note enters then disappears | Trace stale evidence, supersession and rank cutoffs | Repair the first incorrect filter and replay edge cases. |
| Same words cause false hits | Hold candidates fixed. Sweep abstention threshold on dev pairs | Accept only if boundary holds and useful recall survives. |
| Oracle helps, retrieved note hurts | Compare exact text, omitted conditions and extra tokens | Isolate compression loss from ranking error with a human note. |
| Oracle also fails | Verify task, reader and target test | Avoid attributing reader failure to retrieval. |
| Agent never initiates search | Compare one startup card with pull-only on identical tasks | Keep push only if net handoff success improves and latency holds. |
| Updated fix breaks older client | Replay old, new and unknown versions | Restore predecessor and narrow applicability. |
| Graph adds no measurable value | Disable one relation at a time at the same budget | Keep simpler search if equivalent. Publish the comparison when authorized. |
| Responses are slow | Measure indexing, recall, filtering, ranking and serialization separately | Cache or batch first. Profile again before Rust. |
| Model remains deferred | Continue model-free tests and manual outcome review | Mark unrun arms unavailable. Do not replace scores with estimates. |

## First experiment after Phase 0 approval

Hypothesis: lexical ranking reduces unrelated CSV notes compared with naive sharing. Freeze the ten approved pairs, one tokenizer and a 400-token pull cap. Run both on identical history order. Inspect all discordant pairs, especially shared-vocabulary near misses. Report change in correct shares, correct abstentions and irrelevant extras. If the ranking backend always returns something, test abstention as a separate experiment. Do not select a threshold on the final holdout.
