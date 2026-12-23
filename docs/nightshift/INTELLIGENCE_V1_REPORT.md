# Did memory help the agent?

**Real-agent benefit remains unknown.** A last-matching-resolution script passed 16/48 without memory, 44/48 with scoped proposals and 48/48 with an explicit synthetic reviewer approving preference edges. On a separate byte-level task standard pull rescued one case and silently broke another. Do not enable default delivery or automatic graph mutation. No phase accepted.

## Reproduction

Use feat/memory-intelligence-v1. Tested code 651349b806e2df8ddd573dbe9eb97c3cda28a916, engine acbfcb42279b52eeb3a940aa7939a6978f2eca4a, independent export 51bff26a5101e7ffaa084724b7a544cab69a1f08. Both pins matched. No merge or remote change. On macOS 27.3 arm64, Python 3.14.5, SQLite 3.54.1, from the checkout root run

```sh
python3 -W error -m unittest discover -s tests -q
python3 -m eval.handoff
python3 -m eval.intelligence_demo
python3 -m eval.intelligence_run --suite dev --offline
python3 -m eval.intelligence_links
python3 -m eval.intelligence_codec
git diff --name-only acbfcb4 HEAD
git log --oneline acbfcb4..HEAD
```

The runner prints a fresh temporary directory containing score.json and traces.jsonl. Specify --out with a nonexistent directory for retention. Trace task IDs are zero based. V1_SCORE.json adds revision and approval metadata. Totals including milliseconds, proxy units and file bytes are sums across three repeats. The full-400 label denotes uncapped history run alongside the primary comparison. Unavailable model arms are excluded explicitly. No writes to the smoke scoreboard. Original 117 tests and handoff passed. Clean git archive passed 131 tests with warnings fatal (2.194 seconds), handoff, subprocess demo and both supplementary comparisons. All 3,600 traces matched a prior working-tree run after excluding the three timing fields. Link and codec JSON matched byte for byte. No sibling imports. Python 3.11 compatibility targeted but not run. Ruff unavailable offline.

## Matched outcomes

One deterministic repeat at 400 serialized proxy units. All 48 tasks executed per arm. Each row shows paired counts against silence. Exact requires the right answer, full evidence identities and scope on 32 applicable tasks. Quiet requires silence on 16 inapplicable tasks. History carries no structured provenance. Its silence penalty is intentional. Task success alone can reward extra cards.

|Arm|Pass|Rescue|Regression|Both pass|Both fail|Exact|Quiet|Mean units|
|---|---:|---:|---:|---:|---:|---:|---:|---:|
|None|16|0|0|16|32|0|16|0|
|History|8|8|16|0|24|0|0|389.88|
|Full|8|8|16|0|24|0|0|708.25|
|Current|16|0|0|16|32|0|16|0|
|Simple|16|0|0|16|32|0|16|0|
|Structured|44|28|0|16|4|24|16|60.04|
|Reviewed|48|32|0|16|0|32|16|48.25|
|Suggested + review|48|32|0|16|0|32|16|48.25|
|Oracle|48|32|0|16|0|32|16|30.50|

120 and 800 preserved pass counts. At 120 the cap withheld some second cards and exact structured retrieval rose to 28/32. At 400 the structured arm delivered eight extra predecessors, with four wrong final choices. At 400 reviewed had zero extras, 32/32 exact scopes and sources and zero unapproved notes. Unapproved measures stored candidates outside the reviewer list, not real-world false-admission precision. Current stored one unapproved Scratchpad per case. Simple deferred all unsupported single turns. Both lack the fields needed by this review protocol. These weak controls measure safe delivery under that constraint, not the utility of their raw prose. The reviewer knows frozen histories, exact spans and a preference. Synthetic checks cannot infer truth from a speaker saying passed.

Eight domains share one template and vocabulary pattern. The three repeats measure timing variation only. Family sums are in V1_SCORE.json. Even the domain clusters are correlated. History suffixes can lose old qualifiers and the client ignores scope in raw history. No significance or generalization claim. Scripted full-history access includes injected turns as raw data. Writer excludes these as independent evidence.

Mean reviewed time 10.159 ms per disposable case including setup and teardown, first pull 0.797 ms, repeated pull 0.710 ms, 3595.25 file bytes. Structured 10.222 ms, 0.857/0.772 ms, 3505.25 bytes. Peak process RSS 27,230,208 bytes on macOS. Cold here means first query to a fresh vault, not a flushed OS cache. No real token measurements. $0. No cached runtime or weights located. Checked BAAI/bge-small-en-v1.5 public metadata (MIT, 5c38ec7c405ec4b44b94cc5a9bb96e735b38267a, ONNX 133093490 bytes). Automatic approval review rejected runtime installation and download citing prior restrictions. No embeddings, answering model or generative writer used.

## Trace review

Successful task 2, loom silk v3. Reviewer approved turns 63/64/65 by B, improving A's 5/60/61. Earlier apparent success was withdrawn at 4. Actual reviewed context follows.

```json
{"body":"loom resolved with twill","conditions":["silk","v3"],"conflict":false,"id":"p9f40ad24d37522b1f3df3880","status":"VERIFIED","summary":"loom"}
```

Without preference the next card was satin and the client silently selected it. The subprocess kiln demo shows refusal before review, glaze on v2, enamel on v3, silence without scope and on an unrelated calendar, then glaze after a deliberately incompatible legacy check. The check is synthetic, not an external test of kiln behavior. Replaying the plan wrote zero duplicate notes.

Worst failure in V1_CODEC.json, kiosk request “labels receipts”. Pull injected labels resolved with latin1. café became 636166e9 instead of 636166c3a9. No memory 3/5, pull 3/5, exact summary 4/5, oracle 5/5. Exact summary avoided the collision but missed badges. Its usefulness for longer paraphrases is unknown. Do not promote it.

## Independent assessment and design decisions

27 research memory tests passed separately. MI-04's discourse binding motivates thread-local state, but global recency and surface polarity can attach evidence to the wrong decision. Admission's overlap-based revocation and compression v3's structured evidence fields are unsuitable as verification authority. Preserve negative warnings for review. No extractor can sign a receipt. The original audit's stale index risk supports retaining Markdown plus Graph.evaluate and search. SQLite is never the delivery authority.

V1_LINKS.json holds per-type counts. For each of five relations, TP/FP/FN were 0/0/4 empty, 1/5/3 nearest lexical, 3/0/1 multi, 4/0/0 with the MI-05 dictionary and 4/0/0 gold. Lexical made 25 wrong pairs, zero wrong types, ten potential unsafe suppressions and missed three dependencies. No inferred edit applied. The only dictionary gain repeated spreadsheet/CSV five times. No naturalistic evidence for enabling it. All 50 raw proposals lacked literal cues. The exploratory strict-scope rule matched reviewed delivery after approval but also suggested an unrelated charcoal change in a negative probe. Case 155 now has a direct test alongside 574 and 882.

V1_FIRST.json preserves the failed scope-offset run. The reviewer initially read “for” as a required tag. Fixing its offset restored eligible notes without changing the dataset. The richer runner uses eval.paired validation and separate artifacts. Full logs stay transient outside synthetic fixtures. All explicit reviewer decisions are development-only. Receipt reuse requires a caller-held ledger. A local writer with file access is not an authenticated principal.

## Changes and independent review

- memengine/proposals.py and suggestions.py add opt-in helpers. Review controlled grammar, ambiguity, repeated topics, source prefix hashes, review-only exclusions and approval trust. Unknown language can be missed. Single-writer preflight plus retry is not transactional isolation. No general natural-language writer or persistent review queue.
- eval/dev_v1, eval/intelligence_*.py and tests/test_{intelligence,proposals}.py hold frozen data, scripts and regression checks. Review fixed-client bias, weak controls, oracle privilege, family correlation and dictionary provenance before distribution. Only the research concept table was exported for ablation. No changes to production retrieval, Graph, Note or Vault.
- docs/handoffs/intelligence-v1.md, docs/STATUS.md and docs/nightshift/V1_*.json document checkpoints and evidence. No raw vault or weights committed. The scorecard is developmental, with no held-out tests or real transcript use.

## Single recommended next experiment

Freeze independently authored collision and synonym pairs, then compare no memory, standard pull and exact matching with one fixed local answering model under identical budgets, counting every silent regression.
