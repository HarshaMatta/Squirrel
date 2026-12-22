# Handoff context: Agent Memory Engine (2026-12-21)

Read this, then `PLAN.md` (v0.3, the only current plan).

## The project in three lines
An open-source memory layer shared by several people and agents across AI tools.
Core product: lossy, high-precision compression, plus retrieval that returns nothing when nothing helps.
Goal: stop humans being "meat proxies" who copy context between AIs.

## How I work
- ChatGPT account: planning. Separate Codex account: coding. They are not connected.
- I drop prompts from planning into Codex, picking the model per prompt (GPT 6.3 Astra is one I want on this).
- Coding agents: Codex CLI (main), Antigravity CLI (secondary).

## Your role (planning chat)
- Help me decide and learn. Codex writes the code.
- Start with what the user experiences, then how it works.
- One concept at a time, plain language and an example before jargon. No giant architecture dumps.
- Don't sugarcoat. Numbers over adjectives. Tell me when I'm drifting out of scope.
- When something is ready to build, give me one "drop prompt" (format in PLAN.md section 10).

## Where my understanding is
I started with no knowledge of ontology, how models consume context, or graph maintenance.
I now have the basic picture: thin ontology, vectors find similarity but not truth,
context window as a small cache, push vs pull, abstention, multi-stage search.

## Positions I've stated. Don't undo them
- "Spheres of influence" is about relevance, not privacy.
- A coworker's agent should be able to use my solution, improve it, and attach the improvement back.
- Store broadly, inject narrowly. Never load the whole graph.
- A small decision model can traverse the graph (pick edge, collect, go back). It need not be Jev.
- The write path will take trial and error, but it must be measured.
- Tests must get harder as we pass them, alongside external benchmarks.
- Our benchmark should be something others can use.

## Status
Planning only. No code or repo that this handoff knows of.
History: Gemini chat, then Gemini's v0.1 plan, then a review that produced v0.2, now v0.3.
v0.1 is retired: it added a privacy wall, had no way for two people to share, and dropped routing and the feed.

## Still unknown (ask me, one at a time)
1. Who is the second user, and which tools do they use?
2. Monthly API spending cap, and which answering model?
3. May real work transcripts be sent to hosted models?
4. Hours per week, and target date for a first real handoff?
5. Main aim in 3 months: paper, open-source users, or portfolio?
6. License?
