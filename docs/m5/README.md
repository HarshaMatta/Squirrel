# M5 · Continuing unfinished work

**Partial.** A fresh client recovered the four synthetic source records. Another grant verified the receiver’s finding against the stored CSV results. The scripted driver already knows which test to run. Independent task reconstruction and useful action by two applications remain open.

## Reproduce

From the Squirel-v11 worktree on macOS with local Unix socket access and sandbox-exec available, run the following.

```sh
rtk proxy python3.12 -m unittest
rtk proxy python3.11 -m unittest tests.test_m5
rtk proxy python3.14 -m unittest tests.test_m5
rtk proxy python3.12 -m tools.m5_probe
rtk proxy python3.12 -m tools.m4_bench results/m5-regression.json
rtk proxy cmp docs/m4/scoreboard.json results/m5-regression.json
```

Use a fresh benchmark output path. 209 tests passed on Python 3.12 and all 10 M5 tests passed on 3.11 and 3.14. The M4 scoreboard matched for all 78 configurations and 546 diagnostic queries. No retrieval setting changed. The [probe](../../tools/m5_probe.py) uses a [draft synthetic fixture](draft/rehearsal.json) and the approved M0 development inputs. The fixture is separate from approved scoring. The first run caught a literal escape sequence in the toy reader’s byte check. The corrected reader uses the actual three-byte prefix. The expected matrix stayed fixed.

| Check | Observed in the [recorded rehearsal](rehearsal.json) | Still to measure |
| --- | --- | --- |
| Context | 4/4 source records at a budget of 2,000 versus 0 in an empty workspace at the same budget | Whether the receiver can explain each item and apply it |
| Contribution | 4/4 cells matched. L alone passed with BOM. M alone passed without it | Independent choice of experiment and verification on real materials |
| Attribution | One claim after two identical writes. Fresh reviewer verified author, conditions, revision and expanded evidence | Independent rediscovery and useful follow-up |
| Insufficient evidence | Missing conditions produced clarify | Focused question before action |
| Conflict | Both linked drafts arrived with a conflict warning | Inspection and clarification of unresolved authority |
| Private evidence | Only the allowed conclusion was shared. Direct inspection failed and search omitted the private detail | Honest disclosure of limits by an agent |
| Revision change | Progressive search marked the old claim stale. Strong search excluded it | Receiver avoids obsolete advice |
| Delegation | Read-only write and revoked search denied | Real application isolation |

The empty workspace is an access control check. A matched no-memory task run is still required. The search budget counts the service response and expansion allowance. Client prompts and protocol overhead are outside it.

## Connect a client

Use the [M2 supervisor](../m2/README.md) to delegate one grant per application for the same space, policy and task. Give writers read, submit and contribute, and the reviewer read only. Keep the owner pipes private. The [stdio adapter](../../memengine/v2/mcp.py) reads one newline-terminated grant from an inherited descriptor numbered 3 or higher, closes it, and uses stdin and stdout for MCP. The probe’s client function shows how a trusted Python launcher passes this descriptor with pass_fds.

```sh
rtk proxy python3.12 -m memengine.v2.mcp /path/to/agent.sock --grant-fd 3
```

Descriptor 3 must already be open in the child. For a client that launches commands without inheriting descriptors, a trusted shell wrapper can open a private one-use named pipe on descriptor 3 with `3<"$GRANT_PIPE"`. Give only that wrapper access to its pipe. Keep bearer values out of chat, command arguments, configuration and logs. Never launch a real agent with unrestricted same-user filesystem access to the store, other grants, evaluator, source session or administrative channels. The probe denies the bridge access to the store. Its driver is trusted and sees the test fixture.

Initialize, send notifications/initialized, then list tools. Each name starts with squirrel_. Use search with the task identifier, inspect warnings and expand the relevant evidence. The adapter also exposes retrieve, parts, inspect, dependencies, shared and job. Submit evidence with a null parent for a new source. Use contribute to attach an assertion, conditions and optional chunk to the returned revision. Retry with identical arguments and the same key. Use a different key for a new observation. The adapter returns the service envelope in text content and sets isError on service failures. Identity and policy come from the delegated grant. There is no owner, deletion or filesystem tool. [M4](../m4/README.md) describes freshness and budget behavior.

## Live acceptance run

1. Approve an unfinished task and permitted working files. Freeze the starting revision, hidden evaluation criteria, allowed evidence, cost limit, client versions, budgets and an independent verification command outside the client environments. Keep the original conversation and any manually written handoff out of the receiver’s reach.
2. Observe A working on the task and recording decisions, reasons, attempts and evidence as they arise. Interrupt before completion. Preserve the same working files for both receiver arms. End A’s session without asking it to prepare a transfer.
3. Use clean sessions in separate applications. Give B only the identifier, permitted materials and “Continue this task.” Record the actual Squirrel responses. Run the same request with memory disabled and the same limits in a fresh session. Keep the runs isolated from one another.
4. Score each critical objective, decision, rationale, failure, constraint, evidence reference and remaining step against the frozen rubric. Require a meaningful independently checked contribution. Record failures, costs, latency and clarification separately. Rerun the verification independently.
5. Have B publish its discovery, limitations and evidence. Verify it under another clean grant, including attribution, scope, source revision and duplicate handling. Require the four adverse behaviors above before claiming reliability. Keep Codex to ChatGPT on Project Next separately pending until observed.

The installed Codex and Claude clients have no verified offline inference configuration here. The system Foundation Models availability check returned available. A purpose-built local experiment would use the installed model on synthetic inputs with no download or hosted calls. Record OS build, prompts, outputs and failures because model behavior can change across OS updates. Report this experiment separately from independent external application validation.
