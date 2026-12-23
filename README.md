# Project Squirel

**A shared memory engine for agents that work in different tools.**

Imagine Codex discovers why a legacy importer mangles accented names. Antigravity later gets a migration ticket. Squirel should surface the tested encoding fix in two lines, preserve its limits, and stay silent if the ticket asks about delimiters. If Antigravity improves the fix for a particular version, the older fix must still reach callers running the original version.

## V2 research build

The [local service](docs/m2/README.md) now supports [four ingestion adapters](docs/m3/README.md), scoped excerpts, revision-specific citations and [progressive task search](docs/m4/README.md). Run the synthetic examples in a private temporary workspace. See the [current gates](docs/STATUS.md) for evidence and limits.

## Local engineering build

The original gate remains available. The build also includes model-free controls, a private Markdown vault, and synthetic graph checks. Results are provisional. Start with the [engineering guide](docs/ENGINEERING.md) and [shift report](docs/nightshift/CODEX_01_REPORT.md).

```sh
python3 -m unittest -v
python3 -m eval.handoff
python3 -m memengine --help
```

The handoff demo uses temporary synthetic data. The local vault CLI requires an explicit directory outside source repositories. Keep real transcripts and private credentials out of all experiments.

## First five minutes

Open a terminal inside the extracted Squirel directory. Python 3.11+ is enough. Python 3.12 is the reference version.

```sh
python3 -m unittest -v
python3 -m eval.runner --backend no_mem --tier 1 --mode fast
```

With uv and an installed compatible interpreter, the equivalent gate command is:

```sh
uv run --offline python -m eval.runner --backend no_mem --tier 1 --mode fast
```

Expect 0/1 useful notes found and 1/1 correct abstentions. Each run appends one local line to results/experiments.jsonl. These two synthetic cases exercise the wiring only. Nothing leaves the machine. No accounts, downloads, models or paid services are needed for the smoke test.

## Start the two agents on a fresh extraction

Skip Git initialization in an existing checkout. Use two separate working copies. For a fresh extraction outside an existing repo, these optional commands create local branches after you review the staged files and have a Git identity configured.

```sh
git init -b main
git add .
git diff --cached --stat
# Check the list before continuing.
git commit -m "Bootstrap Squirel evaluation harness"
git worktree add -b review/fixtures ../Squirel-review HEAD
git switch -c build/harness
```

1. Open this directory in Codex. Paste [its first prompt](agents/CODEX.md).
2. Open the sibling Squirel-review directory in Antigravity. Paste [its first prompt](agents/ANTIGRAVITY.md).
3. Read the two reports using [the review checklist](docs/REVIEW.md). Codex integrates after review. Keep all branches local until publication is authorized.

If you want one agent, run the prompts sequentially in separate sessions. Preserve the frozen fixture format between reviews.

## Navigation

| Need | Start here |
|---|---|
| What works and what to do next | [Status](docs/STATUS.md) |
| Engineering rules | [AGENTS.md](AGENTS.md) |
| Goals, scope, all nine phases | [Implementation plan](PLAN.md) |
| Work in order | [Ticket queue](docs/QUEUE.md) |
| Failure paths and experiments | [Decision guide](docs/PATHWAYS.md) |
| Stack and data flow | [Architecture](docs/ARCHITECTURE.md) |
| Metrics, fixtures and controls | [Evaluation](docs/EVALUATION.md) |
| Historical design and open questions | [Original plan](docs/archive/PLAN-v0.3.md) |

Private working package. License undecided. Before release, remove private planning history, check rights to dependencies and fixtures, and select a license.
