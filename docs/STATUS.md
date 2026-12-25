# Development grounding checks

[Latest paired checks and integration results](handoffs/grounding-bridge.md). 295 tests passed. A11 remains experimental. Keep the two-day engineering requirement and short dev checks only.

# 10.2 hardening · development only

[Engineering review, scorecard and remaining passes](handoffs/sprint-10-2-hardening.md). The isolated branch passed 289 unit tests, seven independent probes and 304 approved policy trials. No false allows, false blocks or observed leaks in those trials. The reviewer script ran with its RESULTS path set to a disposable directory. The short local model pilot had 35/36 completions and 12/12 assisted stops on A7. Hold the long comparison pending broader evidence.

# Squirrel 10.1 · experimental candidate

[Engineering handoff](handoffs/codex-sprint-10.md). Local policy checks passed. Hold promotion until the paired benchmark and final review. Production defaults are unchanged.

# Shift 01 complete · provisional implementation

**Decision pending.** Review Phase 0 first. Keep Phase 1 open. Neither the smoke pair nor the engineering sweeps support a retrieval-quality claim. See the [Codex report](nightshift/CODEX_01_REPORT.md), [progress log](nightshift/PROGRESS.md), [engineering guide](ENGINEERING.md) and [handoff](handoffs/codex-01.md).

- Build code at 4157155 on build/harness. 87 tests passed on Python 3.11.18, 3.12.12 and 3.14.5. A clean non-Git archive reproduced all 87 on 3.12. The original NoMem command appended one validated row with 0/1 share hits and 1/1 correct abstentions.
- Review at f7a04d4 on review/fixtures. Codex ran 63 tests on 3.12. Some reproduce flaws in the old harness. The newer reports are in the sibling worktree under docs/nightshift/ANTIGRAVITY_01_REPORT.md and ANTIGRAVITY_03_REPORT.md. No review files were merged.
- Four runnable controls, a synthetic CLI handoff, private Markdown storage, rebuildable SQLite, evidence invalidation, budgeted graph retrieval and local packaging work offline. HumanHandoff lacks approved input. HybridRerank lacks models. External domains, real multi-agent transfer, held-out quality and release remain unverified.
- Original draft event IDs exposed labels. Use the ID-masked evaluation path and review the opaque revisions before promotion. Graph expansion found one extra share but added seven unrelated notes in the small 0.6 pull comparison. Expansion remains opt-in.
- On 10,000 independent synthetic notes, a fresh in-process session took 804 ms. Warm P95 was 92 ms pull and 90 ms push across 20 repetitions. These timings do not establish real client performance.
- No remote push, real transcripts, paid API calls or model downloads. The evaluation code is offline. No phase acceptance or license decision has been recorded.

V1 checkpoint 1. Development data frozen in eval/dev_v1. Next implement reader and run python3 -m eval.intelligence_run --suite dev --offline.

V1 checkpoint 2. 121 engine tests and original handoff passed. Reviewer is a synthetic annotation fixture, never an engine capability. Next run matched offline comparisons. Model installation blocked by automatic review.

Checkpoint 3. 124 tests, original handoff and subprocess demo passed. Reviewed 48/48 vs structured 44/48 at 400, scripted only. Next run python3 -m eval.intelligence_links.

Checkpoint 4. 128 passing, paired scope arm matches reviewed on the template. Narrower scope can refer to unrelated changes. Next run python3 -m eval.intelligence_codec and clean export checks.

## Intelligence V1 provisional handoff

Clean archive at 651349b passed 131 tests and both handoffs. Run python3 -m eval.intelligence_demo then python3 -m eval.intelligence_run --suite dev --offline. See [morning report](nightshift/INTELLIGENCE_V1_REPORT.md). Scripted reviewed results 48/48, independent byte challenge pull 3/5 with a silent regression. Real-agent effect unknown. No promotion. Model setup blocked by automatic review. Next experiment requires independent collision pairs and an available approved local model.

## Writer V1.1

Use [conversational ingest](WRITER_V11.md) for new inputs. 148 tests passed. V1 replay preserved. Review English-language admission and the POSIX journal before rollout. No retrieval changes.

## V2 M0 · Offline baseline reproduced

[Review the M0 evidence and draft cases](m0/README.md). Two isolated replays each passed 9 main, 117 harness and 148 V1.1 tests. The two added tooling tests bring the working suite to 150. Both writer audit replays matched the frozen reports. No agent integration or held-out evaluation has been run. Harsha approved the M0 baseline and evaluation criteria and authorized M1.

## V2 M1 · Portable snapshot gate

[Review the implementation and five-run comparison](m1/README.md). The V2 transfer tool round-trips Markdown and SQLite through a shared schema. The existing retrieval trace remains identical. 160 tests passed on Python 3.12 and 10 M1 tests passed on both 3.11 and 3.14. No service or live agent access exists yet. Harsha approved M1 and authorized M2.

## V2 M2 · Local service gate

[Service contract, measured limits and reproduction](m2/README.md). The full suite passed 175 tests on Python 3.12, including 15 new service tests. Two local scripted clients passed the separate sandboxed socket check. The existing development trace matches M0. Both worker configurations completed 64 jobs. Keep one worker pending realistic ingestion loads. Harsha approved M2 and authorized M3.

## V2 M3 · Source ingestion gate

[Four adapters, policy behavior and comparison](m3/README.md). All 186 tests passed on Python 3.12. The M2 and M3 socket probes passed. The M0 development trace remained unchanged. Input scope is selected UTF-8 sources. Git history follows one tracked path at a time. No candidate has earned universal adoption. Harsha approved M3 and authorized M4.

## V2 M4 · Progressive retrieval gate

[Search contract, evidence and limitations](m4/README.md). 199 tests passed on Python 3.12. The M4 comparison reproduced all 546 diagnostic requests, and the existing 3,600 observations matched M0. No universal winner emerged. The raw-source development cases exposed a tradeoff between recall and irrelevant retrieval. The cross-client socket probe used synthetic processes. Harsha approved M4 and authorized M5.

## V2 M5 · Partial cross-application handoff

[Adapter, rehearsal and open acceptance checks](m5/README.md). 209 tests passed on Python 3.12. All 546 M4 diagnostic queries reproduced. Scripted clients recovered four of four records, matched four CSV checks, observed four adverse signals and verified one finding after retry. Zero live applications evaluated. M5 remains open for independent continuation, matched no-memory comparison and behavioral checks.
