# M3 · Ingestion and the source lifecycle

[Run the local service](../m2/README.md) with its existing permissions. M3 adds client-side loaders and background processing for four source families. The V1.1 engine and M1 record types stay unchanged. The M2 database gains extra tables on open. An existing whole-text revision still resolves to its original bytes.

## Try it with synthetic data

From the V1.1 worktree on macOS, run the isolated demonstration. It needs permission to open a local Unix socket. It provisions temporary grants and sandboxed clients, checks two Git revisions, submits all four formats twice, resolves excerpts and checks that a second grant cannot read the raw conversation or activity.

```sh
rtk proxy python3.12 -m tools.m3_probe
```

For a running service, the [ingestion CLI](../../tools/m3_ingest.py) reads a scoped token on stdin from a private pipe. Give it the socket, stable source name, kind and selected file. The following are argument examples for an owner-controlled launcher. Supply only authorized, sanitized inputs.

```sh
rtk proxy python3.12 -m tools.m3_ingest /path/agent.sock design document design.md
rtk proxy python3.12 -m tools.m3_ingest /path/agent.sock exporter repository src/export.py --repo /path/to/repo --ref HEAD --history 3
rtk proxy python3.12 -m tools.m3_ingest /path/agent.sock discussion conversation turns.jsonl --strategy topics
rtk proxy python3.12 -m tools.m3_ingest /path/agent.sock run activity events.jsonl
```

**Scope.** Select one UTF-8 source per invocation, at most 65,536 bytes per revision and 2,048 excerpts. Paths never execute on the server. The Git loader reads committed regular files, skips the working tree and follows renames Git recognizes. It rejects missing paths, symlinks and non-text material. Select history explicitly. Multi-revision loading waits for each head to finish and needs read and submit rights. This is a bounded file-history loader, not a repository crawler. The existing credential guard is conservative. It rejected the project's own credential-pattern source during a local probe. No guard was disabled.

**Updates.** Preserve the source name across file moves. Supply --parent with the prior revision and submit the new full content. Use history depth one for a single update. Replay identical requests safely. Equivalent content, kind, strategy and metadata with the current parent reuse the current job. A different commit or locator is a provenance change. Each changed revision gets new excerpt IDs. Previous claims become stale immediately, while earlier authorized excerpts still resolve at their original revision. M3 reprocesses the changed source only and does not reuse individual spans across revisions.

## Input contracts

[Loaders](../../memengine/v2/sources.py) accept exact UTF-8 bytes or serialize newly supplied events as JSON Lines. Use one ordered conversation turn or one agent event per line. Turn numbers increase strictly and event IDs must be unique within the submission. Submit a new revision for an updated transcript. Background processing begins after submission. This does not monitor other applications.

```json
{"turn":1,"speaker":"A","role":"user","topic":"export","text":"Use a marker."}
{"turn":2,"speaker":"A","role":"user","topic":"export","text":"Only for legacy."}
```

```json
{"id":"a1","type":"attempt","text":"Run the export test."}
{"id":"a2","type":"test","text":"The assertion failed.","exit_code":1}
{"id":"a3","type":"next","text":"Check the reader version."}
```

Agent activity also accepts decision and failure events. A test needs an integer exit code. A reported pass never verifies a claim. No submitted text or command is executed. Experimental proposal analysis reports counts only. Explicit contributions remain available even when automatic extraction misses a condition.

## Excerpts and policy

- The submit operation accepts kind, strategy and optional metadata in addition to the M2 fields. Check job status before treating ingestion as complete. A parse failure leaves the original accessible to its authorized submitter. No partially published excerpt set becomes visible.
- Call parts with source and revision. Follow next_offset by passing offset. Excerpts carry an ID, locator, byte range, label and SHA-256. Call inspect with the same source, revision and chunk ID. Bounds are zero-based and exclude the end. Call contribute with an optional chunk ID to bind a proposal to that excerpt. Retrieval and M1 export preserve this citation.
- Conversation and activity originals are visible only under the submitting grant. The owner pipe can set disclosure_rule with token, source, code and assertion. A user turn or decision event can carry the corresponding decision code. The shared operation returns only fixed owner-approved wording to readers in the same workspace, task and policy. It never interpolates the input text. Cancel a rule with a null assertion. A revision change immediately hides the old projection. Remove obsolete decision tags in a replacement transcript. No model infers whether a later utterance reversed a tagged decision.
- Hard deletion removes originals, excerpts, claims and projections. The owner may use retain_for with token, source, claim and target to mark a permitted nonprivate claim needed by a specific active revision. Only an explicit delete with retain set to true can keep that exception after deletion. A restriction cancels exceptions. The dependencies operation on the target flags missing support as unverified and looks for current matching assertions and conditions under another author and different source bytes. These are investigation leads, never proof. Changing or deleting the dependent revision drops its retained context.
- The ranges adapter accepts metadata containing a ranges array with start, end and locator fields. Tests use spreadsheet, PDF region and database snapshot locators on UTF-8 samples. Actual binary parsers and database connectors remain future adapters.

## Research results

The [comparison](comparison.json) uses one synthetic example per family at 400 offline units. Each chunk test checks whether one serialized excerpt and its locator preserve a specific pair of related details. It does not score retrieval or model reasoning.

| Probe | Observation |
| --- | --- |
| Python definition and edited return | Syntax and line ranges kept both. Changed hunks separated them. |
| Venue rule and qualifying sentence | Headings and overlapping windows kept both. Fixed windows split them. |
| Conversation decision and later condition | An explicit topic group kept both. Individual turns and the proposal diagnostic path left them separate. |
| Failed test after an attempt | The event view and combined view included the failure. The single explicit attempt omitted it. No view reported success. |

Keep the [strategies](../../memengine/v2/ingestion.py) selectable. Current defaults are Python syntax with line fallback, Markdown headings, individual turns and individual events. Trials are too small to select a universal winner. The synthetic comparison matched on replay excluding timing. The 3,600 normalized M0 observations matched again. No held-out scoring, external inference or Project Next data was used.

```sh
rtk proxy python3.12 -m unittest
rtk proxy python3.11 -m unittest tests.test_m3
rtk proxy python3.14 -m unittest tests.test_m3
rtk proxy python3.12 -m tools.m3_bench
rtk proxy python3.12 -m tools.m2_probe
rtk proxy python3.12 -m eval.intelligence_run --suite dev --offline --out results/m3-repeat
```

Choose an unused directory for the final command. The full suite passed 186 tests on Python 3.12. The 11 M3 tests also passed on 3.11 and 3.14. Both socket probes passed separately.
