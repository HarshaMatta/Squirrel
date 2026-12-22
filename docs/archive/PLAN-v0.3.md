# Agent Memory Engine: Implementation Plan v0.3

Date: 2026-12-21. Replaces all earlier versions.
**[H]** = my requirement. **[P]** = proposal, change it if evidence says so. Numbers marked [P] are starting values, not findings.

## 1. What it should feel like
Teammate A's agent spends 45 minutes fixing an auth race condition. An hour later Teammate B hits a related bug in another tool.
1. B's agent sees a 2-line card: what was fixed, whether it was verified, under what conditions.
2. It opens the full note only if the card fits.
3. It finds a better fix and attaches it to A's. A's version stays intact.
4. A's agent hears about the improvement when it next matters.
5. On unrelated tasks, B sees nothing.

Nobody copies anything by hand.

## 2. Requirements [H]
- Open source. Multi-user, multi-agent, across ChatGPT, Claude, Claude Code, Codex, Gemini, Muse and others.
- Lossy, high-precision compression plus retrieval that can abstain.
- Spheres of influence mean relevance, not privacy.
- Small linked Markdown notes in a maintained graph.
- Fast routing that moves knowledge up to wider spheres, down to tasks, or sideways.
- A small decision model may traverse the graph. We may train our own relevance model.
- Maximize the value of hits, minimize the cost of bad injections.
- Measured progress: our own harder and harder tests, plus COLLABMEM, CollabMemBench, CoMemBench.
- A benchmark others can run on their systems.

## 3. Research questions
| # | Question | Phase |
|---|---|---|
| RQ1 | Can a ranked real-time feed deliver the right note unasked? | 4 |
| RQ2 | How much context helps before it hurts? | 1, 4 |
| RQ3 | Does a typed graph beat linked notes plus search? | 3 |
| RQ4 | Where do vectors fail, and what fixes it? | 3 |
| RQ5 | Can a small model route and promote without corrupting memory? | 5, 7 |
| RQ6 | How do we measure any of this? | 0, 1, 6, 8 |

## 4. Design

### 4.1 Sharing [P]
- **Two repos.** The engine repo becomes public. The vault (real notes) is a separate **private** repo.
- Sync is git: pull at session start, push after a write.
- One file per note, receipt and outcome, with ULID names, never edited. This avoids almost all merge conflicts.
- A change is a new note with an edge to the old one.
- SQLite and graph indexes are local and rebuilt, not committed.
- A hosted server comes in Phase 8 for tools that cannot use git.

### 4.2 Note schema
```yaml
id: 01J...
type: Fix            # Decision | Fix | Fact | Constraint | Scratchpad
author: teammate_b
agent: codex
spheres: [repo:api/auth, service:auth]   # relevance hints, not walls
created_at: 2026-12-21T16:10:00Z
summary: "Token refresh race fixed with single-flight mutex; removes retry jitter."
conditions: ["Redis lock TTL >= 5s"]
evidence: {files: [auth/refresh.py], commit: abc123}
derived_from: []     # notes in context while this was produced
edges:
  - {relation: IMPROVES_ON, target: 01H...}
# body: max 250 tokens (root cause, exact behavior, limits)
```
Relations: `SUPERSEDES`, `IMPROVES_ON`, `ALTERNATIVE_TO`, `DEPENDS_ON`, `CONTRADICTS`.

### 4.3 Truth rules (code, no model)
- Status is computed. A note is `PROPOSED` until a receipt (test command, exit code, commit SHA) or human approval makes it `VERIFIED`. An agent's claim is not a receipt.
- Evidence files changed since verification: `UNCONFIRMED`.
- Drop notes hit by a verified `SUPERSEDES`.
- `IMPROVES_ON`: return only the newer note if its conditions fit the requester; otherwise include the older one.
- Unresolved `CONTRADICTS`: show both, labelled.
- Sphere mismatch lowers rank and never hard-blocks.
- Scrub credentials at write time.

### 4.4 Search
| Stage | Method | Funnel |
|---|---|---|
| Recall | BM25 + local embeddings, rank fusion | all → 25 |
| Truth filter | Rules in 4.3 | 25 → ~15 |
| Gatekeeper: help or harm? | Cross-encoder, Jev adapter or LLM judge | ~15 → 0–3 |

Calibrate scores into probabilities (Platt or isotonic) on dev cases. Zero results is a normal answer.

### 4.5 Push and pull
| Channel | When | Limit [P] |
|---|---|---|
| Push cards | Session or task start | ≤3 cards, 2 lines each, P95 < 500 ms, strict bar |
| Pull search | Agent asks | 400 tokens, P95 < 2 s |
| Pull read | Agent opens a card | One note plus lineage |

Pull alone fails when the agent never searches. Append cards without reshuffling, to protect prompt caching. Use tool hooks where they exist, otherwise an instruction to search first.

### 4.6 Routing and promotion [P]
- A note starts in the spheres of the task that produced it.
- Up: another author's task uses it successfully, or it changes a shared interface.
- Down: pin to a task when it only holds there.
- Demote after 3 unused or harmful pulls.
- Ripple back: the original author's next related task gets a card about the improvement.
- Rules first. A model replaces them only if it wins on held-out cases.

### 4.7 Write path
1. Strip injected memory from the input so it is not re-saved as new.
2. Compress: separate tested outcomes from ideas, drop dead ends, keep conditions and edge cases.
3. Reconcile: `NEW`, `SUPERSEDES`, `IMPROVES_ON`, `ALTERNATIVE_TO`, `CONTRADICTS` or `NO_OP`. When unsure, never supersede.
4. Lint: dangling edges, supersede cycles, over-length notes.

Note text is data, never instructions.

## 5. Measurement

### 5.1 Contract
```python
class MemoryBackend(ABC):
    def reset(self) -> None: ...
    def write(self, event: MemoryEvent) -> list[str]: ...
    def retrieve(self, task: str, requester: str, spheres: list[str],
                 token_budget: int = 400,
                 channel: Literal["push", "pull"] = "pull") -> RetrievalResult: ...
    def read(self, note_id: str) -> Note: ...
    def add_receipt(self, note_id: str, receipt: Receipt) -> None: ...
    def record_outcome(self, retrieval_id: str, outcome: Outcome) -> None: ...
```

### 5.2 Scoreboard (`results/experiments.jsonl`)
Share Recall, Boundary Preservation, handoff success, silent regressions (passes without memory, fails with it), critical-fact retention, dead-end leakage, tokens per hit, P95 latency. Log commit, config, models and confidence intervals. Run end-to-end arms 3 times.

### 5.3 When to inject
With `b` = minutes a hit saves and `c` = minutes a harmful note costs, inject if `P(help) × b > P(harm) × c`. If every miss is harmful, break-even precision is `c/(b+c)`: 17% for b=10, c=2; 67% for b=10, c=20. Measure b and c.

### 5.4 Baselines
NoMem · NaiveFullShare · BM25Latest · **HybridRerank** (hybrid search + superseded flag + stock reranker, the one to beat) · HumanHandoff (my own 2-sentence note) · Oracle (correct note given).

### 5.5 Test tiers
1. Atomic: must-share and near-miss must-isolate.
2. Compression: 30–50 turn logs with dead ends, a pivot, one verified fix.
3. Entangled: B improves A under narrower assumptions; C still needs A's edge case.
4. Adversarial: confident wrong ideas, keyword stuffing, conflicting writes, injected instructions, poisoning loops.
5. Multi-hop: task shares no words with the answer.

Rules:
- Dev and held-out splits. Never tune on held-out. Keep held-out cases private and outside the coding agent's working folder.
- With 0 failures in n cases, the 95% upper bound on failure rate is about 3/n. Claim "≥95% boundary" only with ≥60 held-out isolate cases and no failures.
- A tier is outgrown after 3 commits in a row at ≥95% on both axes. Add a harder one from real failures.
- Keep old tiers as regressions. Fix a wrong fixture only with my approval and a logged reason.
- I review every fixture. Sanitize real work before it goes in the public repo.

## 6. Phases
Each ends at a gate: stop, report numbers, wait for approval.

| Phase | Build | Exit |
|---|---|---|
| 0 Harness | Schemas, contract, metrics, runner (`fast` = retrieval only, `e2e` = frozen answering model), handoff log, `docs/STATUS.md` | `uv run python -m eval.runner --backend no_mem --tier 1 --mode fast` logs a valid row |
| 1 Floor | All baselines, 20 dev cases (10 share, 10 isolate), 5 Tier-2 logs, distractor sweep at 0/200/400/800/1600 tokens | Baseline table; NaiveFullShare fails boundary, NoMem fails share |
| 2 First handoff | Writer v0, private vault, CLI `memengine write/search/read`, outcome logging | One real Codex ↔ Antigravity handoff with no copy-paste; 15 held-out Tier-2: ≥90% fact retention, 0 dead ends stored as verified [P] |
| 3 Ontology | Recall and truth filter; turn off each edge type, cards vs full notes | Beats HybridRerank on Share Recall or silent regressions, equal tokens, boundary no worse. Cut what adds nothing |
| 4 Gatekeeper and feed | Calibration, threshold sweep, push cards | ≥60+60 held-out; boundary gate met, Share Recall holds, latency met, push vs pull-only reported |
| 5 Compounding | Receipts, lineage, promotion, ripple back, Tiers 3–4 | 0 cases where an improvement drops an edge case another agent needs; automated writes only |
| 6 External | Adapters (section 8) | Per-competency results against HybridRerank and published baselines |
| 7 Experiments | Traversal bake-off, own relevance model | See below |
| 8 Reach and release | MCP servers, one-week dogfood, public benchmark | Every false hit and missed handoff becomes a fixture |

**Traversal bake-off (Tier 5, same gatekeeper):** A: deterministic 2-hop. B: batched beam search, width 2, depth 3. C: walker with `pick_edge`, `collect`, `go_back`, `stop`, max 12 steps. Adopt B or C only if multi-hop recall beats A by ≥10 points with no boundary loss and P95 < 2 s [P]. A 90%-per-step walker gets 5 steps right 59% of the time if errors are independent and unrecovered; backtracking may help, so measure.

**Relevance model:** label by running tasks with and without each note (help, neutral, harm). 200 tasks × 10 candidates at 3 runs per arm, sharing the no-note arm, is 6,600 runs: price it first. Fine-tune a small cross-encoder or open-weight Jev-style model; hosted Jev weights are the same for everyone. Split by task and repo. Ship only if it beats the calibrated stock reranker on held-out.

**Phase 8 servers:** local MCP for coding agents (`memory_search`, `memory_read`, `memory_propose_write`); authenticated remote HTTPS MCP for web apps such as ChatGPT. Check each vendor's support first.

## 7. Blockers
| Blocker | Attack | Warning sign |
|---|---|---|
| False hits | Abstention, calibrated gatekeeper, short cards | Silent regressions |
| Agent never searches | Push cards, hooks | Right note exists, handoff fails |
| Memory corruption | Immutable notes, receipts, lint | Dead-end leakage |
| Poisoning loops | Strip injected memory, `derived_from`, no self-verification | Claim multiplies without evidence |
| "Better" fix drops an edge case | Conditions, keep predecessor | C's tests fail |
| Stale facts | `SUPERSEDES`, `UNCONFIRMED` | Old value returned as current |
| Over-engineered ontology | 5 types, 5 relations, ablations | Removing a feature changes nothing |
| Slow traversal, no stopping | Code first, step cap | Misses cost more than hits save |
| No training data | Log from Phase 2 | Too few help/harm labels |
| Can't tell if improved | Held-out split, strong baselines | Dev rises, held-out flat |
| Real notes leak into public repo | Private vault, sanitize fixtures | Real names or secrets in a diff |
| Test flatters our design | My review, external tests | Own tiers pass, external fail |

## 8. External benchmarks (checked 2026-12-21)
| Benchmark | Status | Action |
|---|---|---|
| COLLABMEM https://aclanthology.org/2026.emnlp-main.1194/ | Real (EMNLP 2026). Linked repo https://github.com/NLPerWS/COLLABMEM was empty in a 2026-10-10 copy | Recheck, else email authors |
| CoMemBench https://arxiv.org/pdf/2609.32192 | Real. 800 executable workflows needing Docker, MCP servers, Lean. Download untested | Start with one domain, dev split |
| CollabMemBench | Not found in two searches | Find paper and data before any adapter |

- COLLABMEM's low compression score is not proof of a gap: its authors say the metric is inadequate. Its "52.1% best" compositional score sits beside a perfect-retrieval score of 51.2%.
- COLLABMEM tests role-based access; open sharing leaked on 40–61% of access probes. Report that competency separately.
- CoMemBench, stateful-tool domain: adding all prior context raised verified progress 74.6 → 86.9 and cut isolation success 97.1 → 72.4.
- Prior art: Mem0, Letta, A-Mem, Zep, TMS-GRAPH++, GateMem.

## 9. Stack
Python 3.11+, `uv`, `pydantic` v2, `python-frontmatter`, SQLite, `networkx`, `rank-bm25`, `sentence-transformers` (`BAAI/bge-small-en-v1.5`), `tiktoken`, `pytest`. No CUDA.

```text
src/memengine/{types,interface,cli,mcp_server}.py
src/memengine/{vault,retrieval,writer,router,verify,backends}/
eval/{runner,metrics,sweep,counterfactual}.py
eval/fixtures/dev/   eval/adapters/
docs/{STATUS.md,handoffs/}
results/experiments.jsonl
```
Not yet: graph database, hosted vector database, dashboard, SaaS, custom model before Phase 7.

## 10. Until the engine exists: planning ↔ coding [P]
My ChatGPT-to-Codex copying is the exact problem this project solves, so it is the first test data.

**Planning → Codex (drop prompt):**
```text
Model:
Phase:
Goal (one sentence):
New decisions since last handoff:
Constraints / do not:
Done when:
```
**Codex → planning (`docs/STATUS.md`, rewritten each session):** phase and commit; what changed; scoreboard rows; failures and uncertainties; questions for planning.

- Codex saves each drop prompt in `docs/handoffs/`, noting what turned out to be missing or unneeded. These become Tier 1 and 2 cases after sanitizing.
- ChatGPT's GitHub app can read a repo but not write to it, and availability varies by plan (https://help.openai.com/en/articles/11145903). If I have it, the planning chat reads `STATUS.md` from the repo; otherwise I paste it.
