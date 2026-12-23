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
