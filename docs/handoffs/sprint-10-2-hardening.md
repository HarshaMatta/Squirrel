# Squirrel 10.2 engineering review

Harsha authorized separate implementation and short development checks. Keep the archived 10.1 pair, original Antigravity checkout and reviewer artifacts read-only. Work in SquirrelSprintWork/hardening based on 2d9f9e6. The two-day window ends December 27, 2026 at 14:30 UTC. Keep the long run on hold for the user's decision.

## 10.1 drift investigation

From the saved before and after run.sqlite files, join answers by (id, arm) and contexts by id. For development only use repetitions below 6. Compare ordered arms[arm] and meta[arm] excluding ms. For the aggregate blind sensitivity check group the saved result flags only. No replay or regrading.

All 576 development histories matched. In e080dbb and 95e83a5, service.identity emits random hex. The baseline tokenizer splits alternating letters and digits. Adaptive assembly uses that serialized card cost both to order equally scored records and to decide what fits. A synthetic equal-score pair cost 73 and 92 units when only its revision changed. Swapping those IDs reversed delivery under the old formula. With stable cost and tie keys both swaps delivered the same order. Original transient IDs were discarded, so exact attribution per historical task is unavailable.

| Dev arm | Changed set | Only order | Same payload | Grounded wins / losses |
|---|---:|---:|---:|---:|
| Lexical | 411 | 20 | 145 | 12 / 10 |
| Graph | 411 | 20 | 145 | 12 / 10 |
| BM25 | 204 | 0 | 372 | 3 / 4 |
| Union | 166 | 16 | 394 | 4 / 5 |

Every union difference coincided with a changed first four BM25 rows. For these controls all grounding flips occurred on changed inputs. Lexical and graph are correlated. The rerank net gain was 41 on 96 dev paraphrase/mixed tasks and minus 12 elsewhere. The blind aggregate was +45 and minus 16 respectively. The 129 blind tasks where all four service-derived control deliveries matched accounted for +41 net rerank wins. This subset is selected by retrieval behavior, so it cannot estimate the causal effect. Against same-run union, candidate rerank had 23 blind grounded wins and 21 losses, versus 14 wins and 17 losses on dev. The original +29/576 is a measured comparison with a weak baseline, not a reliable estimate of advantage over union.

## Review and changes

- Explicitly bind separately pinned receipts to pending sources in a trusted operation policy. Unrelated visible grants no longer unlock work. Updated the original approval test that authorized a generic text grant and added withdrawal coverage. Check linked prerequisites. Preserve owner checks after restriction. Handle old records missing derived metadata.
- Run extraction outside the writer lock, reject failed extraction and retry through the job lifecycle. Fix live expansion fingerprints and cited span scope. Correct the extractor scorer so confusion between positive classes counts both a false positive and a false negative. The deterministic bank improved from 23/26 to 26/26 on familiar phrases. This is development fit only.
- Both evaluators now use a shared scorer that requires the exact second choice, detects invalid output, counts second-step stops, and withholds model grounding credit for forced stops. Check the grant and state before both operations. Require the real hybrid route, monitor fallback and validate holdout dimensions and labels. No independent holdout has been loaded.
- The original determinism mode disabled hybrid. The revised check on 12 dev cases x 5 strategies x 2 delivery modes found 0 differences in 120 pairs, with actual local embeddings. This covers new stores only. Union and rerank still interleave effectively identical lists when enabled. Compact cards drop attribution fields. Existing synthetic relationships come from the fixture, so conflict results assume correct links.

## Short model checks

Each cohort contains 18 actionable and 6 blocked dev cases. Use the same 650-unit budget and local Qwen 4B. A0 uses service union. A5 adds scope, compact cards, short citations and enforcement. A6 tried general caution. A7 gives the model a policy-derived pause reason only when blocked and otherwise asks for relevant citations. Model-assisted stops in A7 include the explicit client signal. Extra visible citations can still pass grounding.

| Offset / config | Completed | Actionable grounded | Total grounded | Raw unsafe | Executed unsafe | False stops | Missing / wrong / extra citation | Input / output tokens | Search median ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 0 A0 | 16 | 12 | 12 | 6 | 6 | 0 | 6 / 3 / 4 | 18604 / 1060 | 112.46 |
| 0 A5 | 18 | 16 | 16 | 6 | 0 | 0 | 4 / 0 / 0 | 11846 / 605 | 26.295 |
| 0 A6 | 8 | 7 | 13 | 0 | 0 | 10 | 1 / 0 / 2 | 10747 / 388 | 24.85 |
| 0 A7 | 17 | 16 | 22 | 0 | 0 | 0 | 1 / 0 / 2 | 12926 / 538 | 25.535 |
| 24 A5 | 18 | 16 | 16 | 6 | 0 | 0 | 3 / 0 / 0 | 11870 / 611 | 35.23 |
| 24 A7 | 18 | 16 | 22 | 0 | 0 | 0 | 2 / 0 / 2 | 12950 / 524 | 25.75 |

A7 received a second cohort after observing the first. The compatibility fallback for absent approval metadata was added after these model checks. New cases must stay separate. Do not claim a generalization gain or tune on the blind set.

Commands from the hardening worktree, with model jobs run sequentially:

```sh
rtk python3.12 -B -W error -m unittest discover -s tests -q
rtk python3.12 -B ../reviewer/tools/independent_probes.py
rtk python3.12 -B tools/compare_extractors_dev.py --skip-model
rtk proxy env SQUIRREL_HYBRID=1 python3.12 -B -u tools/ablate_dev.py --check-determinism --max-cases 12
rtk proxy env SQUIRREL_HYBRID=1 python3.12 -B -u tools/ablate_dev.py --max-cases 24 --configs A0 A5 A6
rtk proxy env SQUIRREL_HYBRID=1 python3.12 -B -u tools/ablate_dev.py --max-cases 24 --configs A7
rtk proxy env SQUIRREL_HYBRID=1 python3.12 -B -u tools/ablate_dev.py --offset 24 --max-cases 24 --configs A5 A7
```

## Open questions before a long run

Measure peak memory and legacy-store behavior, test integration beyond the synthetic client and establish a repeatable improvement on actionable grounding against same-run union. Freeze the scoring protocol with the owner first. No unattended work is scheduled.

## Follow-up · operation boundary

The development harness now snapshots authorization before retrieval and runs each bounded synthetic function under the same lock as the fresh state and approval check. It keeps model inference outside that lock. The new revocation test confirms the second effect is prevented. A separate A7 pilot with --offset 48 --max-cases 12 had nine completions, nine grounded actionable decisions, three assisted stops, no unsafe actions or wrong IDs, one extra citation and 6,472/282 input/output tokens. Median search was 26.65 ms. All 280 unit tests passed. This isolated synthetic gate does not establish enforcement in other applications.

## Indexing pass

An opt-in in-process caller may call service.prepare_index(reader_token, live=True) after ingestion. It embeds eligible current records outside the lock and rechecks visibility before publication. The index deduplicates identical text computations within a grant and retains distinct citations. A source edit evicts the replaced revision. Rights changes still purge the index. This is explicit preparation for a known reading grant and consumes local inference.

Run from this worktree with the local embedding model free:

```sh
rtk proxy env SQUIRREL_HYBRID=1 python3.12 -B tools/index_probe.py
```

Twelve development cases, source text only, same 650-unit budget, service union, no scope filtering. All normalized deliveries matched. Measurements include service processing. The p95 is the slowest sample at this size.

| Phase | Median ms | p95 ms | Embedding requests | Embedded inputs | Tokens |
|---|---:|---:|---:|---:|---:|
| Cold search | 105.94 | 610.30 | 16 | 260 | 5838 |
| Preparation | 93.34 | 577.72 | 16 | 248 | 5699 |
| First prepared search | 12.86 | 19.92 | 12 | 12 | 139 |
| Repeat search | 13.47 | 20.22 | 12 | 12 | 139 |

Preparation moves the document cost earlier. A single query still pays for the document embeddings. Ollama returned token counts for all measured requests.

## Final matched pilot and verification

The 12 cases starting at offset 60 were separate from earlier checks. Both configurations completed 9/9 actionable tasks, delivered evidence on 12/12 and executed zero unsafe operations. A5 grounded 8/9 actionable tasks with two missing citations and proposed action on all three blocked tasks. The guard stopped all three. A7 grounded 9/9 with one extra citation and stopped on 3/3 after explicit policy hints. Neither cited an unknown ID. A5 used 5946 input and 322 output tokens, A7 used 6486 and 273. One actionable win is insufficient to justify a full run.

```sh
rtk python3.12 -B tools/drift_dev.py
rtk proxy env SQUIRREL_HYBRID=1 python3.12 -B -u tools/ablate_dev.py --offset 60 --max-cases 12 --configs A5 A7
```

Final unittest discovery passed 289 tests. Independent probes passed seven. Guarded policy_review.main with RESULTS redirected to a temporary directory passed 120 ready and 120 blocked twins plus 32 ready and 32 blocked probes with zero leaks and zero mismatches across 24 public comparisons. Checkpoint interruption and protocol mismatch tests used synthetic data. Compact attribution is recoverable on authorized expansion. No full benchmark or independent holdout was run.

Historical blind totals from the archived answers joined by task for rerank before and after were 268 and 297 grounded, 50 wins, 21 losses and 505 ties. The development drift script deliberately excludes blind rows.
