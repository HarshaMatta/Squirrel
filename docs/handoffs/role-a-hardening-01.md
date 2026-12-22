# Role A — Astra Audit 01 Hardening (`build/harness`)

Status: **LOCAL REPAIRS APPLIED — awaiting future independent Astra review (NOT self-approved).**

| Finding | Status | Fix Applied | Evidence |
|---|---|---|---|
| **M2** (string `conditions`/`spheres` splits chars) | Repaired | `memengine/retrieval.py`: `_tag_set()` rejects `str`/`bytes`/`bytearray` and non-iterables; validates each tag with `text()`. | `test_m2_reject_string_conditions_and_spheres` |
| **S3** (derived content tamper / deleted FTS rows pass `lookup()`) | Repaired | `memengine/vault.py`: `lookup()` compares `(id, digest, content)` and verifies FTS5 `search` table `(id, content)` parity. | `test_s3_logical_content_tamper_and_fts_corruption_detected` |
| **S4** (durability, orphan `KeyError`, TOCTOU) | Repaired | `memengine/vault.py`: parent dir `fsync` after `os.link()` and `os.replace()`; typed `ValueError` for orphan receipts/outcomes; optional `expected_digest` guard on `receipt()`. | `test_s4_orphan_receipt_and_outcome_typed_errors`, `test_s4_expected_digest_toctou_guard`, `test_s4_concurrent_same_key_writes_one_winner` |
| **G3** (missing conflict/dependency diagnostics) | Repaired | `memengine/retrieval.py`: added `oversize_conflicts` and `deps_omitted` structured diagnostics on `search()`. | `test_g3_oversize_conflict_and_deps_omitted_diagnostics` |
| **B2** (`"redact bearer prefixes"` false positive) | Repaired | `memengine/notes.py`: `_BENIGN_BEARER_PROSE` exempts only unambiguous `(redact|strip|mask|remove) bearer prefix(es)/header(s)` before `SECRET` scan — `"Bearer example"`, JWTs, and `"redact Bearer sk_live_..."` remain blocked. | `test_b2_benign_bearer_prose_vs_real_credentials` |
| **C1** (late `failed` turn leaves prior `resolution`) | Repaired | `memengine/notes.py`: `compress()` resets `chosen = None` on `role == "failed"`. | `test_c1_late_failed_turn_invalidates_prior_resolution` |
| **Property & schema checks** | Added | 50 random DAGs verified invariant across shuffled insertion order & bijective renaming; unsupported `version: 99`, duplicate JSON keys, NUL byte rejected. | `test_property_dag_permutation_and_rename_invariance`, `test_schema_version_and_malformed_front_matter` |

## Remaining Items Requiring Future Independent Astra Review / Policy Decision
- **G2** fallback policy (`base` ← `upgrade` where `upgrade DEPENDS_ON dep`, then `dep2 SUPERSEDES dep`): kept current fail-closed behavior pending explicit owner decision on revocation vs preference fallback.
- **S5** outcome-to-issued-retrieval binding: deferred until retrieval issuance ledger contract is decided.
- **S4** multi-writer transaction across note + receipt publication: still single-writer documented boundary.
- Independent re-review of all edits in `memengine/notes.py`, `memengine/retrieval.py`, `memengine/vault.py`, and `tests/test_hardening_01.py`.
