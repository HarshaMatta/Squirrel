# M1 · Portable records and storage experiments

Squirrel can now transfer one workspace snapshot between Markdown and SQLite without changing the original sources. This is a local research tool for a trusted owner. The existing CLI, notes and retrieval engine remain unchanged.

## What the snapshot preserves

[Records](../../memengine/v2/records.py) use a version 2 envelope with a workspace ID, deterministic record order and a digest inventory of retained originals. The transfer package includes the manifest, its SHA-256 checksum and the original bytes encoded in base64. The checksum detects accidental changes. It cannot authenticate a sender. Only load trusted packages.

| Record | Identity and meaning |
| --- | --- |
| Revision | Logical source, immutable revision ID, optional parent, kind, policy and original digest. |
| Chunk | Revision, zero-based byte range with exclusive end, adapter locator, parser version, inherited source policy and excerpt digest. |
| Entity | A workspace-scoped subject, type and display name. |
| Claim | An assertion with author, kind, trust status, conditions, exclusions and validity. |
| Evidence | A supporting or opposing excerpt, or an explicitly unresolved source reference. Origin records shared provenance. |
| Link | Typed relationship between entities or claims, with validity and optional evidence IDs. |
| Receipt | Historical V1 command, exit code, external revision and bound note digest. |

The [contract tests](../../tests/test_m1.py) use the same schema for a legacy export rule and an indoor venue capacity rule. They check both positive and excluded conditions, multibyte text, CRLF boundaries, stale locators and denied reads. These are synthetic schema examples. The M0 held-out rubric has not been used for tuning or scoring.

An authorized team can see that a rule applies while its source stays private. The trusted caller supplies the effective policy set for each operation. A fresh store gets no imported grants. Resolution returns no bytes when access is missing or the supplied revision differs. Full export requires all policies. The CLI flags express owner intent only. M2 must authenticate callers, enforce grants and isolate file access before exposing any agent endpoint.

## Transfer a private test snapshot

Use Python 3.12 from the V1.1 worktree on a POSIX host. Substitute a stopped, already authorized, sanitized V1 vault outside Git. Use a new private directory for the destination. Never pass real transcripts or credentials. The inherited credential pattern check cannot identify every sensitive value, especially in binary sources. Packages are plaintext.

```sh
rtk proxy python3.12 -m tools.m1_transfer convert demo /path/to/v1 /path/to/demo.json --policy local
rtk proxy python3.12 -m tools.m1_transfer install demo /path/to/store /path/to/demo.json --backend sqlite
rtk proxy python3.12 -m tools.m1_transfer export demo /path/to/store /path/to/copy.json --backend sqlite --policy local
rtk proxy cmp /path/to/demo.json /path/to/copy.json
```

Use the markdown backend for the alternate storage path. Exports require a new filename. The [V1 adapter](../../memengine/v2/legacy.py) reads the note and receipt files without invoking journal recovery. It checks the graph, refuses a pending journal and preserves exact Markdown including the original metadata. Unresolved source strings stay unresolved. A receipt must match the original note. Migrated claims start unverified until their applicability and evidence can be checked independently. Retrieval logs, outcomes, credentials and indexes are outside this conversion.

[Both stores](../../memengine/v2/storage.py) stage original bytes before publishing the catalog. Identical installation is a no-op. A different snapshot needs a different directory. Reopening validates the manifest and bytes and reconstructs lookup indexes in memory. The process interruption tests exit immediately before and after catalog publication and exercise retry. Unpublished content files can remain after interruption. This experiment does not test power loss, continuous updates or distributed writes.

## Five-run laptop comparison

Run from the worktree with no model or network access.

```sh
rtk proxy python3.12 -m unittest
rtk proxy python3.11 -m unittest tests.test_m1
rtk proxy python3.14 -m unittest tests.test_m1
rtk proxy python3.12 -m tools.m1
rtk proxy python3.12 -m eval.intelligence_run --suite dev --offline --out results/m1-repeat
```

Use a new output directory for the final command. The [raw comparison](comparison.json) records five independent temporary directories, each with 32 V1 notes, 192 converted records and the same 56,645-byte export. All five runs produced the same digest. Eight cold reads share four threads. File sizes are logical bytes.

| Path | Median publication | Median eight reads | Bytes |
| --- | ---: | ---: | ---: |
| V1 Markdown and SQLite index | 13.145 ms batch plus 1.890 ms rebuild | 10.553 ms | 18,498 |
| V2 Markdown snapshot | 9.649 ms | 19.786 ms | 52,309 |
| V2 SQLite records and files | 10.986 ms | 30.373 ms | 92,226 |

Median V1 conversion took 2.528 ms before V2 publication. V1 uses literal lookup. Both V2 paths reopen and validate the full snapshot, then check exact subject and conditions. All return the same expected note IDs. The workload measures cold snapshot costs. It does not establish the fastest service backend. Keep both candidates for M2 and compare warm scoped reads, queue contention and incremental publication before selecting a default.

**Regression evidence.** All 160 tests passed on Python 3.12. The 10 M1 tests also passed on 3.11 and 3.14 after correcting temporary-file cleanup on 3.11. The existing 3,600 development observations matched the [M0 baseline](../m0/baseline.json) after excluding timing fields. No inference or paid service was used.
