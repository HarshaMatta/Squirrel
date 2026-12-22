# Project Squirel · Codex shift 01

## 1. Executive summary

**Recommend reviewing Phase 0 for acceptance and keeping Phase 1 open.** A synthetic writer and reader now exchange a verified note through a local vault. The original fix remains available when a newer fix is outside the requested version. The comparison runner still exposes an important failure. Both chronological sharing and BM25 returned irrelevant information for the delimiter question.

The original draft IDs encoded the class in all 100 Tier 1 cases. The build masks backend IDs and the reviewer supplied opaque replacements. All 100 replacements preserved the original content, order and target membership. Human review of the labels remains necessary.

Build code was measured on clean `build/harness` at `4157155d77cb116a77b5d34a17412651b5e751d6`. Review branch `review/fixtures` was checked separately at `f7a04d4`. The current documentation follows those runs. All phases remain provisional. The shift was an active implementation session, with no claim of all-night monitoring.

## 2. Work delivered

| Area | Implemented and exercised |
|---|---|
| Harness | Versioned NoMem schema, offline row and history validation, fixture and source identity, CLI provenance, append locking on POSIX, malformed-input tests |
| Controls | Fresh instances, chronological sharing, BM25Latest, NoMem, evaluator-only Oracle, independent serialized budget recount, manual handoff inspection, HybridRerank protocol |
| Experiments | Configurable caps and distractors, raw and canonical input digests, exact commands, checkpoints, paired regression detection, JSON and Markdown reports, per-case ranking and truncation traces |
| Storage | Immutable Markdown and JSON records, private directory checks, receipts, optional file evidence snapshots, outcomes, SQLite rebuild, literal and optional FTS5 inspection |
| Memory | Structured resolution extraction, review-only speaker-log proposals, scoped graph evolution, dependency checks, conflict groups, push and pull, promotion and demotion advice |
| Later work | Offline paired task and composite scorers, graph interventions, bounded traversal, deterministic local CLI archive, developer commands and [operating guide](../ENGINEERING.md) |

No paid API, model download, remote push, external publication or real transcript was used by the implementation. The benchmark has no hosted inference. The originally requested Antigravity CLI used its configured account with Gemini Helium High because it had no default model. It could not execute shell commands headlessly. Codex ran the probes. Automatic approval review rejected the subsequent extended launch due to consumer-service transfer of private worktree contents. No retry bypassed that rejection. The independent branch subsequently advanced in a separate session. No provider billing statement was available to verify subscription accounting.

## 3. Commit history

Local build commits through the measured code revision are listed below. The final documentation commit records these results. Main remains the extracted starter. The independent branch has its own history.

```text
6fd02ef Bootstrap Squirel evaluation harness
a5754ae Validate NoMem smoke history and record reproducible v2 runs
6a2b999 Record shift scope and independent probe execution
e0fe63e Add offline registry, whole-note budgets and deterministic chronological and BM25 arms
e6afb4f Recount context, isolate comparisons and add evaluator-only controls
573453e Checkpoint engineering sweeps with manifests, paired regressions and comparison tables
25bc35a Store immutable private Markdown notes, evidence and rebuildable SQLite lookup
9c49e98 Resolve typed lineage and scoped improvements before budgeted push and pull
8d84e8a Expose vault CLI and demonstrate synthetic two-author handoff in separate processes
d05ef5b Reject conflicting evidence and summarize distinct cross-author outcomes for review
c05af54 Bound graph expansion, add beam traversal and exclude stale dependency paths
4ae9bf3 Compare graph ablations, thresholds and bounded traversal on synthetic checks
b656aee Checkpoint verified handoff, review findings and graph experiment tradeoffs
4adaff9 Build reproducible local CLI archives and add offline developer commands
3f38391 Reconstruct per-case scores and counts before saving or resuming comparisons
d4e2a5d Audit normalized paired outcomes and coverage by competency offline
7f3964d Mask fixture ID shortcuts and report precision, extras and canonical input digests
54114eb Preserve separate version scopes across verified improvement chains
973f7d8 Audit review manifests, pair coverage and label-correlated identifiers read-only
dc4c8ed Record independent branch validation and draft leakage findings
7c9202c Invalidate verification when explicitly supplied evidence changes within a revision
28351b3 Extract review-only proposals from unannotated synthetic turns with source references
6686c32 Check invocation consistency and serialize local scoreboard appends
5e62ad4 Validate manual handoffs offline without exposing prose or fabricating recall
9d1d9ac Reject padded identifiers and common quoted credential patterns before persistence
327664c Align offline counting with research proxy and bound long identifiers
75307d5 Document offline experiment contracts, vault trust boundaries and reproducible CLI examples
cb4b335 Support opt-in SQLite FTS5 inspection with literal terms and drift checks
525b9e0 Verify opaque draft revisions preserve content, order and expected answers
476c573 Distinguish ranking misses from truncation and exercise interleaved distractors
f88b77c Validate composite packs and score explicit ordered, negative and partial evidence
b039795 Share budget validation across the public typed retrieval boundary
05992e9 Hand off shift 01 with verified evidence, limitations and phase decisions
0e9944d Measure full synthetic vault reads and recovery after disposable index corruption
4157155 Reuse verified graphs in opt-in sessions with file and revision drift checks
```

## 4. Tests and reproduction

| Check | Observed |
|---|---|
| Original extraction, Python 3.14.5 | 9/9 passed in each copy |
| First scoreboard revision | 20/20 passed |
| Final build | 87/87 on each of 3.11.18, 3.12.12 and 3.14.5 |
| Clean ZIP produced by git archive, no Git metadata | 87/87 on 3.12.12, identical code hash and null Git fields |
| Independent branch | 36/36 initial tests including defect reproductions, then 51/51 at 11fcf17 and 63/63 at f7a04d4 on 3.12.12 |
| Developer checks | make check, compilation, git diff --check, isolated archive read/write and CLI help passed |
| Optional tools | Ruff and Pyright configured. Executables unavailable locally, checks unrun |

Run at the measured revision in a fresh copy, with the second worktree alongside it for review commands. Choose unused result paths for new runs. Commands below omit the local RTK wrapper.

```sh
python3 -m unittest -v
python3.11 -m unittest
python3.12 -m unittest
make check PYTHON=python3.12
python3 -m eval.runner --backend no_mem --tier 1 --mode fast
python3.12 -m eval.handoff
PYTHONHASHSEED=1 python3.12 -m eval.sweep experiments/engineering.json results/verified/tail
PYTHONHASHSEED=1 python3.12 -m eval.sweep experiments/mixed.json results/verified/mixed
PYTHONHASHSEED=2 python3.12 -m eval.sweep experiments/mixed.json results/verified/replay --previous results/verified/mixed/report.json
PYTHONHASHSEED=1 python3.12 -m eval.ablation results/verified/graph
PYTHONHASHSEED=2 python3.12 -m eval.ablation results/verified/g2
python3.12 -m eval.preflight ../Squirel-review/benchmarks/drafts
python3.12 -m eval.composite ../Squirel-review/benchmarks/drafts/tier6_composite_v1.json
(cd ../Squirel-review && python3.12 -B -m unittest)
python3.12 -m tools.profile_vault --size 10000 --repeats 20 --fts
make bundle OUT=results/verified
python3.12 -I results/verified/squirel.pyz --help
```

The original CLI added exactly one line. Previous bytes were preserved, both classes were present and no models were recorded. This is the actual example row, formatted for readability. The executable path reflects the macOS Python launcher.

```json
{
  "version": 2,
  "utc": "2026-12-22T05:26:05.145549+00:00",
  "commit": "4157155d77cb116a77b5d34a17412651b5e751d6",
  "dirty": false,
  "python": "3.14.5",
  "models": [],
  "backend": "no_mem",
  "tier": 1,
  "mode": "fast",
  "split": "smoke",
  "approved": false,
  "budget": 400,
  "channel": "pull",
  "fixture_sha256": "de9f35fb440013b6dae323f9a0c650b808e40a92375e9c201850b38b8d30fa6c",
  "command": [
    "/opt/homebrew/Cellar/python@3.14/3.14.5/Frameworks/Python.framework/Versions/3.14/Resources/Python.app/Contents/MacOS/Python",
    "-m",
    "eval.runner",
    "--backend",
    "no_mem",
    "--tier",
    "1",
    "--mode",
    "fast"
  ],
  "code_sha256": "6600e0e41b55146322684c1f6c2d0bbaec47d8aba63a585f751c66d88fd68fc1",
  "share_recall": {
    "hits": 0,
    "n": 1,
    "rate": 0.0,
    "wilson95": [
      0,
      0.7934506882081973
    ]
  },
  "boundary_preservation": {
    "hits": 1,
    "n": 1,
    "rate": 1.0,
    "wilson95": [
      0.2065493117918027,
      1
    ]
  },
  "p95_ms": 0.00175,
  "tokens_per_hit": null,
  "observations": [
    {
      "id": "s01",
      "kind": "share",
      "returned": [],
      "hit": false,
      "extra": 0,
      "tokens": 0,
      "ms": 0.00175
    },
    {
      "id": "s02",
      "kind": "isolate",
      "returned": [],
      "hit": true,
      "extra": 0,
      "tokens": 0,
      "ms": 0.001
    }
  ]
}
```

## 5. Measured results and limitations

Two 100-row engineering sweeps covered 4 arms × 5 output caps × 5 input sizes at 0, 200, 400, 800 and 1600 units. Each row uses the same two unapproved smoke tasks. Repetitions are dependent. At cap 400 and zero added noise the counts were as follows.

| Arm | Share hits | Correct isolates | Extras | Units per share hit |
|---|---:|---:|---:|---:|
| NoMem | 0/1 | 1/1 | 0 | undefined |
| NaiveFullShare | 1/1 | 0/1 | 1 | 86 |
| BM25Latest | 1/1 | 0/1 | 1 | 86 |
| Oracle | 1/1 | 1/1 | 0 | 43 |
| HumanHandoff | unavailable | | | owner input pending |
| HybridRerank | unavailable | | | model work deferred |

At cap 400 with 200 units of mixed noise, chronological sharing returned 17 extras and BM25 returned 9. With 1600 mixed input units, chronological sharing missed the target while BM25 retained it with 17 extras. Both failed the isolate. Units per hit include both classes and can exceed the per-task cap. The 100 mixed rows matched a second run on every non-timing field with zero paired regressions.

The 60 graph rows cover ten strategies, two channels and three thresholds over six synthetic cases. The 0.6 pull comparison at 400 units yielded the following.

| Strategy | Share hits | Correct isolates | Extras |
|---|---:|---:|---:|
| Lexical | 3/4 | 1/2 | 2 |
| Two hops | 4/4 | 1/2 | 9 |
| Beam, width 2 and depth 3 | 4/4 | 1/2 | 9 |
| Bounded breadth-first | 4/4 | 1/2 | 9 |
| Two hops excluding lineage | 3/4 | 1/2 | 3 |
| Two hops excluding alternatives | 4/4 | 1/2 | 5 |

All 60 non-timing rows matched on replay. The graph only contains a subset of relations. Disabling a relation absent from the graph supplies no evidence of its value. Expansion remains off by default. Graph timings include vault reads. Baseline P95 covers retrieve only, with writes recorded separately. A two-observation P95 is the larger sample. The earlier 360-search cProfile exercise identified note and receipt reads as the major cost. The reviewer’s standalone SQLite timings cannot be used as vault latency.

### End-to-end local profile

The initial 0e9944d run measured full pull P95 at 58.5 ms on 1,000 notes and 677.5 ms on 10,000. On 4157155, using 10,000 synthetic independent notes, one matching term and one synthetic receipt per note, a fresh session took 804.4 ms to initialize and search. Across 20 repetitions warm pull P95 was 91.8 ms and warm push P95 was 90.2 ms. Repeated uncached pull P95 was 803.3 ms during the second run. Other local checks ran concurrently for part of that run. These are in-process diagnostics on this machine, with file system caches uncontrolled. No cold-process or representative workload claim follows. The one-shot CLI does not reuse sessions.

FTS5 inspection including the full drift check took 346.6 ms at P95 compared with 360.1 ms for literal lookup. Rebuild took 352.0 ms. A deliberately corrupted temporary database was rejected and reconstruction restored the expected result. The profile bypasses per-insert graph validation to construct independent files and does not measure write throughput. See local results/final/session10000.json. A separate deterministic seed-42 check also passed 1,000 randomized order and applicability trials on a 12-version chain.

The handoff demo returned no proposed note, then the original to a second simulated author, the improvement for v3, the original for v2 and unknown version, and no card on the unrelated push. It exercises separate processes with synthetic codec checks. No real legacy importer, human agent trial, private log, semantic retention test or end-to-end answer was evaluated.

Local raw results are ignored by Git under `results/verified/`. The [progress log](PROGRESS.md) identifies the earlier runs. The synthetic checks are reproducible from source without those files.

## 6. Defects, fixes and unresolved differences

- History truncation, duplicate JSON keys, incomplete provenance, invalid command/config combinations, conflicting observations, invalid counts and nonfinite numbers now stop appends. Prior lines are never silently repaired.
- Starter doubles accepted strings and sets as IDs and boolean budgets. The comparison path now requires a tuple, validates membership, masks source IDs, rejects reused factories, recounts output and reconstructs every score before checkpointing or resuming.
- Mixed gold and noise could achieve perfect recall. Traces now retain order, extras, truncation, first acceptable rank and pooled share precision. Recall still means any valid hit as the protocol specifies.
- An initial word counter charged one unit for 1,600 repeated letters. The pinned offline proxy charges 320 and matched the reviewer’s implementation on 1,000 seeded synthetic strings. This does not establish a true model-token count. Different serialization headers still matter.
- Retired dependencies, traversal across inactive bridges, unsupported current evidence and disjoint version scopes received regression tests. Explicit file evidence invalidates stale receipts. A receipt remains a trusted operator assertion.
- The draft ID suffix e1 identified 10/10 dev and 12/12 hard-trap targets. The new opaque versions preserve expected answers. The audit found overlap with some event sphere in all 50 isolates, despite the review narrative describing cross-sphere controls. Confirm the intended definition with the reviewer.
- Transient development failures included a macOS launcher-path assertion, CLI syntax error, mismatched receipt expectation and interrupted-run test setup. They were corrected before the final test runs. Offline uv required access outside the sandbox to initialize its local environment. The earlier uv check passed 48 tests at that checkpoint.

## 7. Architecture decisions

Use the starter schema unchanged and keep richer experimental rows separate from the NoMem log. Keep evaluator labels outside backend calls. Freeze whole-note truncation and tie order. Treat the content files as authoritative, with disposable SQLite indexes. Keep retrieval and verification separate. Status depends on receipts and revision rather than note text. Apply scope checks before traversal and group unresolved conflicting cards atomically. Keep advisory promotion reversible and require human judgment for action.

## 8. Technical debt

- The compatibility evaluator accepts a shared instance and trusts token counts. Only the stricter comparison path is suitable for new nonempty controls. In-process Python is not a security sandbox.
- The schema checker is deliberately limited to the bundled keywords. Resume digests detect accidental drift, not malicious edits. One writer should own an experiment output directory.
- The vault assumes trusted local filesystem ownership. Permissions are not encryption. Screening is heuristic. The status command relies on accurate revision and evidence inputs. There is no signed verification, automatic evidence discovery, synchronization or access-control service.
- Literal and FTS5 inspection validate against the full note set. One-shot retrieval still scans Markdown. The optional session checks local file metadata, retains notes in memory and assumes immutable records on a trusted filesystem. It is not a snapshot isolation or access-control mechanism.
- Speaker-log extraction uses lexical cues and can miss negation or scope. Pinned unit counts differ from model tokenization. The generic paired scorer consumes normalized outcomes, without running an external benchmark or independently verifying its provenance.

## 9. Integration order

1. Review the clean build and original smoke history first. Keep main at 6fd02ef until the owner decides.
2. Inspect review commits f867704 through f7a04d4 and the sibling reports under docs/nightshift/. Historical probes assert known flaws. Port only intended invariants and invert defect reproductions before adding them to the main test suite.
3. Re-run preflight and inspect opaque replacements. Require manifest coverage for every promoted file. At verification the three opaque revisions were equivalent but outside the v1 manifest. Keep rationales and annotations out of backend inputs.
4. Compare counters using identical serialized bytes. Agree on complete applicability tags, negative-evidence polarity, unsupported controls and manual handoff grading before comparing arms.
5. Once labels are approved, lock fixture hashes, collect owner prose before showing ranks, run the comparisons and have the reviewer recompute metrics. Keep held-out data external.

## 10. Recommended next ten tasks

1. Add canonical manifest entries for opaque drafts and audit event ordering across paired tasks.
2. Add genuinely disjoint-sphere isolate cases and review ambiguous warning labels.
3. Approve or revise the ten dev pairs and five initial compression logs.
4. Collect blinded owner handoffs with fact annotations and frozen fixture hashes.
5. Reconcile independent evaluator results on identical serialized payloads.
6. Compare synthetic resolution extraction with human annotations on conditions and failed attempts.
7. Specify trusted receipt producers and evidence expiry before a real handoff.
8. Compare cold and warm retrieval under concurrent mutation and measure peak memory on branching synthetic graphs.
9. Compare a licensed, locally approved hybrid control against lexical and graph arms under identical caps.
10. Verify one external domain’s license, evaluator and execution requirements before attempting a pilot.

## 11. Readiness by phase

| Phase | Evidence | Acceptance gap |
|---|---|---|
| 0 | Original gate, append checks, independent starter probes and audited measurement path | Owner review and reconciliation of legacy defect probes |
| 1 | Four runnable controls and two synthetic sweeps | Approved development set, manual handoffs, hybrid control and independent comparative scoring |
| 2 | Temporary multi-process handoff, note schema, CLI, receipts and extraction | Live transfer and 15 private graded logs |
| 3 | Typed graph, version and contradiction checks, synthetic ablation | Equal-budget hybrid comparison with adequate relation coverage |
| 4 | Thresholded push/pull, diagnostics and replay | Held-out 60+ cases per class and cold/warm timings |
| 5 | Evidence invalidation, conditional chains and outcome advice | Automatic writing, real feedback and approved evolution suite |
| 6 | Offline paired scorer and structural composite validation | External access, rights, adapters and actual benchmark execution |
| 7 | Deterministic bounded and beam traversal | No learned walker or demonstrated held-out advantage |
| 8 | Isolated local CLI archive, tests and onboarding | License, trial, integrations, privacy review and publication approval |

**No gate was advanced automatically.** Keep the graph opt-in and treat all quality numbers as synthetic diagnostics.
