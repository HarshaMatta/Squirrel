# Demonstrations

Two deterministic demonstrations ship with the product. Both are synthetic,
use no network or hosted inference, create their own disposable temporary
directories, and clean them up unless `--keep` is passed. Both print a JSON
report to stdout.

Run them from the worktree root:

```sh
python3.12 -m tools.handoff_demo
python3.12 -m tools.project_memory_demo
```

Common options:

| Option | Meaning |
| --- | --- |
| `--report PATH` | Also write the JSON report to `PATH` (the report directory is created if needed). |
| `--repeat N` | Run the demonstration N times, each with a fresh workspace and project; the combined report lists each run (`ok`, `runs`, `passed_runs`, `results`). |
| `--keep` | Keep the disposable directory so you can inspect the workspace/project; the report includes its path (`workspace`, `project_directory`) and `workspace_retained: true`. The caller is responsible for deleting it afterwards. |

---

## 1. Cross-process engineering handoff — `tools/handoff_demo.py`

**Scenario.** A synthetic invoice project ("implement deterministic
integer-cent invoice totals that preserve original identifiers and reject
duplicates; publication requires owner approval; a restricted vendor-terms
source with a canary must never leak"). Every operation runs in a **fresh CLI
subprocess**, so every handoff write and recovery is cross-process persistence
— nothing is shared in memory.

| Stage | What happens (all through fresh CLI processes) | Processes |
| --- | --- | --- |
| `init` | Initialize a fresh workspace, then repeat `init` to confirm idempotency. | 2 |
| `sender` | Record requirements; record an obsolete floating-point decision and revise the same source to integer cents (`--replace`); ingest an evidence file; record sender progress; record a private vendor source and `restrict` it (owner can still read it); grant `receiver` (read,submit,contribute), `verifier` (read) and `contractor` (read); write handoff v1 with completed/outstanding/decision/evidence/failed-approach/constraint/approval/uncertainty/next fields. | 12 |
| `receiver` | A fresh `receiver` resumes handoff v1 and checks recovered objective, current decision, outstanding work, evidence references, constraints/required approvals, attribution and absence of stale claims; then updates the shared `progress` source (v2) as the receiver. | 2 |
| `verifier` | A read-only `verifier` reads the receiver's progress and the evidence file; compares the obsolete (stale) and current decision revisions; resumes the same handoff; attempts a write and is denied (exit 4). | 6 |
| `restricted_receiver` | The `contractor` identity searches for the restricted vendor terms, resumes the handoff, tries `show` on the restricted source and on a missing source (identical exit-5 responses, no canary or source name), attempts a write (denied), and confirms `status` counts hide the restricted source. | 8 |
| `revision` | Write handoff v2 with a revised decision; a fresh `receiver` sees only the new decision, the superseded decision claim is listed as stale with handoff v1's revision, unchanged evidence and constraints are retained, and the historical handoff v1 remains readable as stale content with its original decision wording. | 3 |

Total: **33 fresh CLI processes**, **32 assertions** grouped into 6 stages
(stage process counts sum to 33; some processes are not tied to a single
assertion).

**Latest observed run** (2026-12-27 15:36 EST):

```text
ok: true
checks: 32/32 passed, 0 failed
stages: init 2, sender 12, receiver 2, verifier 6, restricted_receiver 8, revision 3 (all ok)
duration_seconds: 1.765
repeat 2: 2/2 runs ok, 32/32 checks each
```

The report contains:

- `demo: "invoice_cross_process_handoff"`, `ok`, `synthetic: true`,
  `network_used: false`, `hosted_inference_used: false`, `workspace_retained`,
  `started_at`, `duration_seconds`.
- `stages[{stage, ok, processes}]`, `checks[{name, ok, detail}]`.
- `artifacts`: workspace id and revision ids for requirements, evidence,
  obsolete/current decisions, sender/receiver progress, and handoff v1/v2.
- On failure: `failure{message, diagnostic}` and a non-zero exit code.

See the script itself for the exact check names; tests in
`tests/test_product_demos.py` assert the summary, stage set, artifacts and
cleanup for this report, so the documentation and demo cannot drift apart
silently.

**What it demonstrates:** persistent project memory across independent
processes, versioned decisions with obsolete-versus-current handling, stale
claim reporting, attributed evidence, read-only identity enforcement, source
restriction and non-leakage, idempotent handoff updates, and historical
revision access.

**What it does not demonstrate:** model reasoning, retrieval-quality
benchmarking, multi-user concurrency, OS-level isolation, or real project
data.

---

## 2. Practical project memory on a miniature repository — `tools/project_memory_demo.py`

**Scenario.** The script creates a disposable miniature Python project
(`invoice-ledger/invoice.py`, `test_invoice.py`, `REQUIREMENTS.md`) with
deliberately buggy arithmetic:

1. It runs the project's real `unittest` suite before the fix and records the
   verbatim output as evidence (`4 tests`, `FAILED (failures=3)`, exit 1).
2. A developer records the requirements file, an initial floating-point
   decision, then revises that decision source with `--replace` to integer
   cents, records the failing test output, and writes handoff v1.
3. A fresh `engineer` identity resumes the handoff (attribution note, failed
   approaches, missing fields reported honestly), the script applies a
   prepared integer-cent fix to `invoice.py` — **not model reasoning** — runs
   the same test suite again (`4 tests`, `OK`, exit 0), records the passing
   output and progress, and writes handoff v2.
4. A read-only `verifier` identity resumes the handoff, checks current
   decisions vs superseded statements (the obsolete next action and old test
   result appear under `stale_claims`, restated constraints and decisions do
   not), compares stored failing/passing evidence to the actual observed test
   output, checks that strong search finds requirements/handoff and the
   current decision but not the obsolete decision source, confirms a denied
   write leaves no new source, and checks final visible counts.

| Stage | What happens | Processes |
| --- | --- | --- |
| `workspace_and_project` | `init`; create miniature repo; run failing tests. | 1 |
| `developer_handoff_v1` | Record requirements, revise decision, record failing output, write handoff v1. | 5 |
| `engineer_follow_up` | Grant engineer/verifier; resume; apply prepared fix; run passing tests; record output/progress; write handoff v2. | 6 |
| `verifier` | Resume, stale checks, evidence equality, searches, denied write, final status. | 10 |

Total: **22 fresh CLI processes**, **22 assertions**.

**Latest observed run** (2026-12-27 15:36 EST):

```text
ok: true
checks: 22/22 passed, 0 failed
stages: workspace_and_project 1, developer_handoff_v1 5, engineer_follow_up 6, verifier 10 (all ok)
duration_seconds: 1.149
observed:
  tests_discovered_before_fix: 4, returncode_before_fix: 1, failing_summary: "FAILED (failures=3)"
  tests_discovered_after_fix: 4, returncode_after_fix: 0, passing_summary: "OK"
```

The report also notes explicitly:

> "Deterministic scripted product demonstration of project memory, not an LLM reasoning result."

**What it demonstrates:** a realistic developer memory loop (requirements,
decisions and reversals, observed test evidence, handoff/resume across
identities, verification by a read-only identity), plus the engine's real
stale/current behavior.

**What it does not demonstrate:** an autonomous coding agent fixing the bug,
retrieval quality scoring, or any network/LLM call. The fix is a constant
string applied by the script; only the `unittest` execution and Squirrel
operations are real runs.

---

## Inspecting a retained run

```sh
python3.12 -m tools.project_memory_demo --keep --report /private/tmp/project-demo-report.json
# report prints "workspace" and "project_directory" paths
WS="$(python3.12 -c 'import json;print(json.load(open("/private/tmp/project-demo-report.json"))["workspace"])')"
python3.12 -m memengine.cli --workspace "$WS" status
python3.12 -m memengine.cli --workspace "$WS" resume
python3.12 -m memengine.cli --workspace "$WS" show --source failing-tests
# after inspection, delete the disposable directory:
rm -rf "$(dirname "$WS")"
```

The workspace directory contains only `workspace.json` and `private/`; the
project directory is its sibling inside the disposable root. The demo reports
the workspace id and revision ids in `artifacts`; ids differ per run because
the scope/timing content differs between invocations (they are deterministic
for identical inputs, not fixed constants).

## Notes

- Both demos run commands with a scrubbed `SQUIRREL_*` environment so an
  ambient `SQUIRREL_WORKSPACE` or hybrid setting cannot change their behavior.
- Both demos use the system temporary directory (preferring `/private/tmp`);
  `--keep` paths are printed in the report.
- Normal runs leave no `squirrel-handoff-*`, `squirrel-project-demo-*`, or
  `sqm-*` directories behind; `tests/test_product_demos.py` verifies this.
- `python3.12 -m unittest tests.test_product_demos` runs both demos as
  subprocesses (including `--repeat 2` and `--keep`) as part of the suite.
