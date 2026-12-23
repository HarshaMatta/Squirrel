# Conversational writer V1.1

Use the ingest CLI or memengine.writer.ingest for new conversations. The V1 controlled extractor and scripted annotations remain for historical replay only. The writer imports no evaluator, fixture, concept dictionary or retrieval code.

```sh
vault=$(mktemp -d)
python3 -m memengine --vault "$vault" ingest --conversation example <<'JSON'
[
  {"turn":10,"speaker":"Min","role":"engineer","text":"We chose cork for floats."},
  {"turn":21,"speaker":"Min","role":"user","text":"Only for coastal sites."},
  {"turn":32,"speaker":"Lab","role":"tool","text":"Floats passed.","evidence":{"command":"buoyancy check","exit_code":0}}
]
JSON
```

Add --apply to publish. Supply the whole ordered conversation under a stable, non-secret conversation name. Use unique nonnegative integer turn IDs. Each source contains the conversation, turn, role, speaker, zero-based half-open character offsets and SHA-256 of canonical JSON for that turn. A reported command and integer exit code identify observations only. Multi-sentence proof payloads are rejected. Nothing is executed. The caller must establish roles. Results include sensitive proposal text and should stay local.

MI01 hybrid admission inspired filtering, delayed withdrawal, distinguishing policies from observations and scope-aware deduplication. MI04 inspired per-claim evidence, qualifiers, invalidations and replacement links. Unlike a rule that confers verification from a successful exit code, all published notes start PROPOSED. Only the existing receipt path can verify a note. The plan retains non-admitted candidates and invalidation history in the returned JSON only. No inferred graph edges or automatic retirement of existing vault notes. Review changes to previously published conversations separately. Identical input is safe to retry.

The English parser recognizes a bounded set of actions and discourse cues. It uses lexical overlap or a single unambiguous live thread. Unrecognized sentences may be missed. Ambiguous late conditions can defer multiple claims. Negation, indirect references, mixed clauses and hostile input still require review. A delayed restriction requires fresh evidence for an observed fix. Exclusions stay review-only. Scope strings use lower-case phrases and must match the existing retrieval condition convention.

## Transaction protocol

Cooperating POSIX Vault readers and writers lock the vault directory. Preflight validates the complete graph, duplicate IDs and lossless Markdown conversion. A durable .publish-v1 journal commits the decision to roll forward. The next read, write or batch finishes an interrupted commit under lock before returning a note snapshot. A failure after publication starts can therefore mean committed. Retry the identical batch. Persistent storage errors or journal corruption fail closed and may need operator recovery. Dry-run may complete an earlier committed transaction. Direct filesystem inspection, older clients and unsupported network filesystems are outside this guarantee. Never share a vault with an older running writer. Transactions cover notes, not receipts or outcomes.

## Evidence

Branch feat/memory-intelligence-v1.1 from d6b9ce1ac34701053363fb9312a78711795b1cba. Research studied at 51bff26a5101e7ffaa084724b7a544cab69a1f08. Tests grew from 131 to 148. Fifteen new writer tests include interleaved claims, a 61-turn gap, scope change, supersession, user policy, ambiguity, provenance and receipt isolation. Two additional transaction tests exercise precommit failure and forced process death after the first link. The standalone CLI test now exercises dry-run, apply and replay.

```sh
python3 -W error -m unittest discover -s tests -q
python3 -m eval.handoff
python3 -m eval.intelligence_demo
python3 -m eval.intelligence_run --suite dev --offline
python3 -m eval.intelligence_links
python3 -m eval.intelligence_codec
```

All passed locally on Python 3.14.5. Historical traces matched the saved V1 clean replay on 3,600/3,600 rows ignoring ms, cold_ms and warm_ms. Link and codec outputs matched byte for byte. This measures compatibility only. The new regression cases are synthetic engineering checks, not independent held-out evaluation or evidence of downstream model benefit. Production retrieval and prior scorecards are unchanged.
