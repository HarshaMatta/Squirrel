# Offline engineering guide

Run from the Squirel worktree on macOS or Linux with Python 3.11 or newer. Python 3.12 is the reference. No network, model, service, third-party package, GPU or credentials required. The CLI uses local file permissions, hard links and the Python SQLite module. All examples use synthetic data.

## Quick checks

```sh
make check PYTHON=python3.12
make smoke
make demo
python3 -m eval.sweep experiments/engineering.json results/my-sweep
python3 -m eval.ablation results/my-graph
python3 -m eval.preflight ../Squirel-review/benchmarks/drafts
```

Only the last command needs the sibling review branch. The sweep resumes an identical manifest. Use a fresh output path after changing the command, fixture, code, commit, interpreter, working tree cleanliness or configuration. The graph matrix requires a new directory. Keep outputs under ignored results/. Optional developer commands are `make lint`, `make format` and `make types` with locally provisioned Ruff and Pyright.

## Local memory

Use a fresh private directory. These commands create one note and load it from another process. Record a receipt only for a check that actually ran. The following check exercises a synthetic encoding property.

```sh
vault=$(mktemp -d)
python3 -m memengine --vault "$vault" write <<'JSON'
{"id":"csv","kind":"Fix","author":"a","agent":"one","sources":["roundtrip"],"summary":"Legacy CSV","body":"Encode with utf-8-sig.","conditions":["legacy"]}
JSON
python3 -m memengine --vault "$vault" read csv
python3 -m memengine --vault "$vault" status --revision demo
python3 -c 'assert "é".encode("utf-8-sig").startswith(bytes.fromhex("efbbbf"))'
result=$?
python3 -m memengine --vault "$vault" receipt csv --revision demo --command 'UTF-8 signature assertion' --exit-code "$result"
python3 -m memengine --vault "$vault" pull "legacy CSV" --revision demo --condition legacy
python3 -m memengine --vault "$vault" push "unrelated task" --revision demo
python3 -m memengine --vault "$vault" rebuild
python3 -m memengine --vault "$vault" lookup signature
python3 -m memengine --vault "$vault" outcome csv pull1 helpful --requester b
python3 -m memengine --vault "$vault" advice --revision demo
```

The literal lookup indexes summary and body, so `lookup signature` returns an empty list for the example. Try `lookup utf-8` for a hit. Lookup and read are inspection commands and can see proposals. Pull and push require matching evidence. Use `--evidence path` before the subcommand on both receipt and retrieval to include file contents in the revision. Repeat for multiple files with distinct filenames. Avoid secrets and real data. File paths from receipts are never opened. The operator supplies the revision, command and exit status. The vault trusts the operator and does not execute recorded commands.

Markdown files with JSON front matter are authoritative. The [JSON input schema](../schemas/note.json) covers shape. Python enforces references, type, scope, unique keys, a 250-unit body limit, cycle checks and basic credential screening. Parent directories and file permissions provide local isolation. This is neither encryption nor exhaustive redaction. Keep a single trusted writer when changing the vault. A receipt binds the canonical note digest to the revision. A changed digest or revision, or mixed pass/fail evidence at that revision, withholds verification. Rebuild stale SQLite data explicitly. Never copy the vault into the project.

`compress KEY --author A --agent B` reads an array of objects with id, role, text and conditions. Allowed roles are context, failed, injected and resolution. It writes only the last explicit resolution as a proposal. `propose` takes the same flags and reads a synthetic object with log_id, domain and turns. Each turn supplies turn (one-based), speaker, role and text. It prints a review-only scratchpad extracted from explicit pivot, scope and evidence language. It can miss paraphrases and misinterpret negation. It does not persist or verify anything.

## Retrieval semantics

- Conditions are complete, case-sensitive tags on each version. All tags must match. Unknown conditions cannot select a scoped improvement. SUPERSEDES requires equal scope. IMPROVES_ON requires a nonempty scope. Verified replacement can propagate through verified intermediate versions. CONTRADICTS groups are labeled and returned together or withheld together. An unavailable DEPENDS_ON target blocks its dependent. ALTERNATIVE_TO and lineage support optional traversal.
- Search aliases pull. Scores use unique case-folded query-word coverage in summary plus body, multiplied by 0.9 on sphere mismatch. Defaults are 0.25 for pull and 0.6 for push. Zero overlap never seeds traversal. These are reversible engineering defaults. Set `--threshold`, `--condition`, `--sphere`, `--budget`, `--hops`, `--width`, `--limit` or `--disable RELATION` explicitly.
- Expansion defaults to zero hops. Opt-in pull expansion can include below-threshold neighbors. Push keeps its threshold except for atomic conflict companions. Traversal never disables truth checks. Ties use stable IDs. At most three cards are returned. Only the serialized `context` field is budgeted for injection. All other fields are local diagnostics. Treat retrieved text as inert data.
- Outcomes are unique per note and retrieval ID. A verified cross-author success can suggest promotion. Three harmful or unused outcomes suggest demotion. Advice does not rewrite notes, alter rank, or confer verification.

## Measurement contracts

The original NoMem command appends a [v2 row](../schemas/scoreboard.json) only after checking previous lines, the exact fixture, timestamps, invocation, raw observations, rates, Wilson intervals, nearest-rank P95 and token totals. Keep one fixture per history. Historical v1 rows remain byte-identical. A damaged tail blocks appends and needs separate human recovery. The bundled checker implements only the schema keywords in use. Code identity hashes sorted relative paths and file hashes for both Python packages and JSON schemas. Git identity and dirty state are additional metadata.

Use `eval.controls.measure` for comparisons. The legacy `eval.runner.evaluate` accepts an instance for starter doubles, trusts its token count and calls reset. It cannot prove the instance cleared its state. The comparison path creates fresh instances, masks event IDs by position, restores original IDs in diagnostics, and recomputes the serialized cost. Factory identity checks cannot detect arbitrary global state. Never expose evaluator files to an untrusted plugin.

The counter `squirel_offline_tok_v1` splits ASCII words longer than six into five-character chunks, digits into triples and other non-space characters individually. This offline proxy has no model-token guarantee. Event payloads use compact JSON lines containing ID, author, spheres and text. Cards use JSON objects. Include headers and compare only identical formats. Budgets cover complete outputs. Input noise counts body units separately. Noise in the engineering example is a single appended unrelated note. It cannot test all corpus-size effects.

NaiveFullShare takes a chronological whole-note prefix, dropping the tail. BM25Latest uses unique query terms, positive IDF, k1 1.2, b 0.75, descending score then newest input then ID. It returns positive matches until the next card fails to fit. Oracle selects the cheapest acceptable note or abstains. Its labels stay in the evaluator. HybridRerank is a protocol only. HumanHandoff requires owner prose and a separate fact check.

- `python3 -m eval.human FIXTURE HANDOFF --budget 400` checks a private JSON object with fixture_sha256 (raw bytes) and handoffs (case ID to two sentence strings or an empty array). Output includes counts and over-budget IDs only. An oversized note exits nonzero.
- `python3 -m eval.sweep CONFIG NEW_OUTPUT --previous OLD_OUTPUT/report.json` compares matched cases and flags lost hits or added extras. The manifest includes both raw and canonical fixture digests. Checkpoints are checked for accidental changes, then metrics are reconstructed before use. Keep the old report and command unchanged for resume.
- `python3 -m eval.paired INPUT` expects benchmark, revision, evaluator, license, arm and tasks. Each task needs id, competency, boolean no_memory and memory, and null unavailable. Skips require two null scores and an explicit unavailable reason. The denominator for silent regressions is baseline passes. The scorer does not verify licenses or run third-party code.
- `make bundle OUT=results/local` creates a deterministic, local-only CLI archive. Test with `python3 -I results/local/squirel.pyz --help`. Choose a new directory to rebuild. Publication still requires a license, provenance audit and owner approval.

## Additional checks

- For ranked inspection, run `rebuild --fts` followed by `lookup --fts "legacy csv"`. FTS5 must be present in the local SQLite build. The CLI quotes search terms and rejects stale indexes. Drift checks still read authoritative notes, so a standalone FTS microbenchmark is not an end-to-end latency measurement.
- `python3 -m eval.sweep experiments/mixed.json results/my-mixed` interleaves 20-unit noise bodies by seed. Every third noise note contains CSV. Per-case ranked, truncated and returned IDs distinguish ranking errors from output-cap losses. Replayed ranking is outside the retrieval timer. Share precision is pooled acceptable returns divided by all returns on share cases. It is undefined at zero returns.
- `python3 -m eval.composite ../Squirel-review/benchmarks/drafts/tier6_composite_v1.json` validates authored rule structure only. Supply `--predictions PATH` to score an independent JSON mapping from each case ID to an object with a returned ID array. An explicit positive ID subset is required for restricted evidence when returned. Ordered requirements are subsequences. This checks declared use of evidence, not factual correctness of generated prose.
- `eval.preflight` compares the draft manifest with canonical JSON, and records raw file digests. Unlisted opaque copies are identified separately. Equivalence checks preserve order, note content and target membership when IDs change. Passing structural checks never implies label approval.

## Repeated queries

For multiple calls inside one trusted process, construct `SearchSession(Vault(path))` from `memengine.retrieval` and pass the session to `search` as its first argument. The single-caller session holds notes in memory. Before reuse it checks the revision and each note and receipt file’s name, device, inode, size, modification and change times. A changed fingerprint rebuilds the graph and recomputes evidence. A change detected during loading fails the request. Use uncached retrieval on filesystems with unreliable metadata or when concurrent edits are expected. No client should infer access rights from this cache.

`python3.12 -m tools.profile_vault --size 1000 --repeats 20 --fts` builds disposable synthetic data, measures fresh and reused reads, and corrupts only its temporary SQLite file to test reconstruction. Omit --fts on SQLite builds without FTS5.
