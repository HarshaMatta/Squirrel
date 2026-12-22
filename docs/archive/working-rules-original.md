# Agent Memory Engine: working rules

Read `CONTEXT.md` once for background and `PLAN.md` before a phase. CONTEXT.md's "Your role" section is for the planning chat, not you.

## Scope
- Start with Phases 0 and 1. At each gate, stop, report numbers and wait for approval.
- Edit code and run local tests and fast evals without asking.
- Ask before spending on model APIs beyond the cap, adding a service or database, or sending transcripts to a new provider.

## Measurement
- No change to retrieval, prompts, thresholds or graph ships without a scoreboard row.
- Boundary Preservation is a hard gate. Compare at equal token budgets.
- Never edit fixtures to pass or tune on held-out cases. You may draft fixtures; I approve them.
- No silent fallbacks: if a model or API fails, the run fails.
- Confirm an outside benchmark, model or API exists before building on it.

## Communication
- Lead with user impact. Plain language, numbers, honest failures.
- At the end of each session, rewrite `docs/STATUS.md` (PLAN.md section 10).
- Save each prompt I drop in to `docs/handoffs/` and note what was missing or unneeded.
- Never commit real vault notes or secrets to this repo.
