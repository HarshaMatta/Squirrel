# Project Squirrel V2 — Independent Audit Remediation 01 (A1–A3)

- **Base branch / commit:** `feat/squirrel-v2-m5` @ `a21ae08fe50a6c1f460dc87d2d16c3dcdd5fc6d7`
- **Remediation branch:** `fix/v2-audit-01`
- **Status:** Remediations implemented and tested; **awaiting independent review** (no self-approval, no merge, no changes to `main`).
- **Out of scope:** A4 (strong-consistency scalability redesign) and A5 (real-agent continuation / M5 acceptance) remain unchanged and open.

---

## Executive Summary

All three audit findings (**A1**, **A2**, **A3**) were independently reproduced against `a21ae08` before any production edits:

| Finding | Auditor Claim | Independent Reproduction | Disposition |
|---|---|---|---|
| **A1** — Retrieval consistency | Strong `search` withholds dependent claim with `missing_dependency`; strong `retrieve` returns it as `current` | **Confirmed** — and found wider gap: `progressive retrieve` also missed `check_freshness`/`conflict`, and `strong retrieve` ignored `pending`/`failed` dependencies and transitive chains | **Fixed via shared `assess_claim()` + `_dep_source_ids()`** in `context.py` / `service.py` (with MCP parity verified) |
| **A2** — Source information preservation | Whole-doc `"Use CSV"` claim suppresses `# Other / Zephyr requirements` and replaces it in search | **Confirmed** — compound root cause: `None in cited` suppressed all chunks **and** whole-doc `evidence["content"]` polluted `searchable` across all 6 ranking strategies | **Fixed for multi-part docs & partial chunk citations**; single-part `kind="text"` tradeoff documented honestly below |
| **A3** — Evaluation integrity | 341 passing nonempty queries: 36 incomplete evidence, 66 with extras | **Exact match** (`341`, `36`, `66`, `12` overlapping). Nuance: **56/66** extras are harmful distractors (`g` on `paraphrase`); **10/66** are adjacent dependent `d` on `procedure` (`2` also lacked evidence) | **Versioned contract `m4-eval-v2` added** (`docs/m4/CONTRACT_V2.md`, `tools/m4_eval_v2.py`, `docs/m4/scoreboard_v2.json`); original scoreboard preserved byte-for-byte |

---

## A1 — Retrieval Consistency

### Root Cause
`Service._retrieve()` (`memengine/v2/service.py`) queried `claims WHERE source=?` directly and checked only `row["revision"] == src["head"]`, completely bypassing:
- `claim_links` (`requires` and symmetric `conflicts`),
- transitive dependency closure,
- visibility/deletion/restriction/supersession checks on dependencies,
- `pending`/`failed` job states on readable dependency sources in `strong` mode.

### Remediation
1. **Shared validity evaluator (`memengine/v2/context.py::assess_claim`):** Used by both `search` (`assemble`) and `retrieve` (`_retrieve`) with zero duplicated graph-closure logic.
   - Separates **`freshness`** (own source revision: `"current"` / `"stale"`) from **`validity`** (transitive claim actionability: `"valid"`, `"stale"`, `"conflict"`, `"stale_dependency"`, `"incomplete_dependency"`, `"failed_dependency"`, `"invalid_dependency"`).
   - Always preserves `"conflict"` alongside `"missing_dependency"` when a conflict counterpart is superseded, deleted, or restricted.
   - Never leaks restricted/deleted/foreign target IDs, names, or job states.
2. **Transitive dependency wait in `strong retrieve` (`Context._dep_source_ids`):** Tracks visible sources reachable from the target source's claims via `claim_links` and waits on their head jobs in `strong` mode (raising `FreshnessUnavailable` on timeout or `failed`), matching `strong search`.
3. **Consistent withholding & budget safety:** Both `strong` and `progressive` `retrieve` withhold claims where `validity == "invalid_dependency"` (missing/deleted/restricted, or superseded in `strong` mode) and emit `warnings`. Budget check inside `_retrieve()` now includes `warnings`.
4. **Authorized historical inspection preserved:** `Service._inspect()` is unchanged; reading superseded revisions/chunks remains available.
5. **MCP equivalence verified:** `memengine.v2.mcp.Bridge` delegates `squirrel_search` and `squirrel_retrieve` directly to `Service.call`; tested in `test_mcp_retrieve_and_search_equivalence`.

### Verification
- `tests/test_audit_v2_01.py::AuditA1ConsistencyTests` (7 tests: superseded, deleted, restricted without leak, pending/failed, 3-hop transitive, conflict & missing counterpart, MCP equivalence) — all failed pre-fix, **all pass post-fix**.
- Randomized DAG fuzz test (`test_randomized_a1_parity_fuzz`, fixed seed `42`, 15 trials × 5 sources × random `requires`/`conflicts` + random `replace`/`restrict`/`delete`) — **0 parity discrepancies** between `strong search` and `strong retrieve`.

---

## A2 — Source Information Preservation

### Root Cause (Two Compound Defects)
1. `if None in cited or part["id"] in cited: continue` in `Context._items()` suppressed **every** chunk of a multi-section document whenever any current claim omitted `chunk` (`span is None`).
2. `evidence = self._inspect(actor, name, c["revision"], None)` loaded the **entire document** into `item.evidence["content"]`, which `Item.searchable` indexed — so even after removing `None in cited`, `"Use CSV"` still matched `"Zephyr"` and displaced or duplicated `# Other / Zephyr requirements`.
3. Even with an explicit `chunk` citation, `part["id"] in cited` unconditionally hid the chunk even when the claim only covered a subset of the chunk's content.

### Remediation (`memengine/v2/context.py`)
1. **Whole-document provenance vs chunk coverage (`len(parts) > 1`):**
   - A current claim with `span is None` on a multi-part document **never** suppresses any chunk.
   - Its card carries `"provenance": "whole_document"`.
   - `Item.searchable_evidence=False` prevents unrelated sections in the whole-doc revision from polluting claim ranking or duplicating hits.
2. **Semantic coverage check (`covered_by_claims`) for explicit chunk citations:**
   - A cited chunk is deduplicated **only** when the union of non-conflicting current claims citing it covers all significant terms (length > 1, excluding `COVER_STOP`).
   - Partial coverage keeps the chunk discoverable; conflicting claims citing a chunk keep the original source wording visible.
   - Overlapping chunks (`strategy="overlap"`) have distinct IDs and never suppress neighbors.
3. **Honest single-chunk tradeoff (`len(parts) == 1`):** For single-chunk documents (such as `kind="text"` and `tools/m4_bench.py`'s 7 synthetic docs), whole-doc `evidence` remains searchable so `procedure` (`"signed manifest"` inside `c`'s passage) keeps its exact M4 wire cost and legacy scoreboard byte-identity. Multi-section un-split `kind="text"` documents should use `kind="document"` (`headings`/`overlap`/`fixed`) to get section-level preservation.

### Verification
- `tests/test_audit_v2_01.py::AuditA2PreservationTests` (8 tests including all 6 ranking strategies on the exact auditor repro, whole-doc provenance label, partial chunk coverage, complete chunk deduplication, overlapping chunks, multi-claim union coverage + conflict wording preservation, revisions & deletion, long-doc `expand` under budget) — **all pass**.

---

## A3 — Evaluation Integrity & Versioned Contract (`m4-eval-v2`)

Original artifacts (`tools/m4_bench.py`, `docs/m4/scoreboard.json`) are **preserved completely untouched** and verified byte-for-byte identical.

New versioned evaluation artifacts:
- Contract spec: [`docs/m4/CONTRACT_V2.md`](../m4/CONTRACT_V2.md)
- Evaluator: [`tools/m4_eval_v2.py`](../../tools/m4_eval_v2.py)
- Scoreboard: [`docs/m4/scoreboard_v2.json`](../m4/scoreboard_v2.json)

### Exact Reproduction & Decomposition (78 configs, 546 diagnostic queries)

| Metric | Count |
|---|---:|
| Original `legacy_passed` | **431 / 546** (`341` nonempty + `90` abstentions) |
| `legacy_pass_nonempty` | **341** (exact match to auditor) |
| — Incomplete evidence (`evidence_complete == False`) | **36** (`conflict`: 12, `identifier`: 12, `paraphrase`: 10, `procedure`: 2) |
| — Extra sources (`extras > 0`) | **66** (`paraphrase`: 56 distractor `g`, `procedure`: 10 adjacent dependent `d`) |
| — Overlap (both incomplete evidence & extras) | **12** |
| — **Harmful extras** (distractor `g` on `paraphrase`) | **56** |
| — **Harmless extras** (valid flagged dependent `d` on `procedure`; `2` also incomplete) | **10** |
| **`v2_ready_strict`** | **341 / 546** (`-90` vs legacy) |
| **`v2_ready_lenient`** (allows harmless extras only) | **349 / 546** (`-82` vs legacy) |
| Configs improved / regressed / unchanged (strict) | **0 / 58 / 20** |

*(Arithmetic check: `431 - 36 - 66 + 12 = 341`.)*

### Notable Rank Changes Under `m4-eval-v2` (`budget=400`)

| Configuration | Legacy Score (Rank) | V2 Strict Score (Rank) | Rank Δ | Reason |
|---|---|---|---:|---|
| `400/rerank/adaptive` | 6/7 (#1) | 4/7 (#1) | 0 | Zero harmful extras; loses 2 on incomplete evidence |
| `400/graph/complete` | 4/7 (#15) | 4/7 (#3) | **+12** | Inline evidence beats overview-only allocations |
| `400/distributional/complete` | 4/7 (#16) | 4/7 (#6) | **+10** | Inline evidence delivered within 400 |
| `400/fusion/complete` | 4/7 (#17) | 4/7 (#7) | **+10** | Inline evidence delivered within 400 |
| `400/lexical/complete` | 4/7 (#18) | 4/7 (#8) | **+10** | Inline evidence delivered within 400 |
| `400/v1-graph/complete` | 5/7 (#13) | 4/7 (#4) | **+9** | Drops 1 for distractor `g`, keeps inline evidence |
| `400/graph/adaptive` | 6/7 (#11) | 2/7 (#25) | **−14** | Overview-only missed evidence on 4/5 positive cases |
| `400/graph/greedy` | 6/7 (#12) | 2/7 (#26) | **−14** | Overview-only missed evidence on 4/5 positive cases |

At budgets `1000` and `2000`, `rerank` stays #1–#4 (`6/7`, `0` harmful extras), while `bm25`, `lexical`, `fusion`, `distributional`, and `graph` each drop from `6/7` to `5/7` because of distractor `g` on `paraphrase`.

---

## Performance, Memory & Regression Checks

20-source task (`pol` → `dep` chain + 18 two-section docs with whole-doc CSV claims, 30-call mean, `tracemalloc`, Python 3.12):

| Metric | Before (`a21ae08`) | After (`fix/v2-audit-01`) | Delta |
|---|---:|---:|---:|
| `strong retrieve` mean latency | `0.356 ms` | `2.410 ms` | `+2.054 ms` (builds shared task graph) |
| `strong search` mean latency | `15.806 ms` | `16.971 ms` | `+1.165 ms` (`+7.4%`) |
| `strong retrieve` units | `180` | `229` | `+49` (`validity` + `requires` fields) |
| `strong search` `"Zephyr 5"` units / items | `961` / `7` | **`884` / `6`** | **`−77` units** (fixes wrong top hit `"Use CSV 5"` → `"# Other 5\nZephyr requirement 5"`) |
| Peak traced memory | `168.1 KB` | `217.5 KB` | `+49.4 KB` |

### Test & Benchmark Verification

| Command | Result |
|---|---|
| `python3.12 -W error -m unittest discover -s tests -q` | **225/225 OK** (`4.572s`) |
| `python3.11 -W error -m unittest tests.test_m2 tests.test_m3 tests.test_m4 tests.test_m5 tests.test_audit_v2_01 -q` | **65/65 OK** (`2.558s`) |
| `python3.14 -W error -m unittest tests.test_m2 tests.test_m3 tests.test_m4 tests.test_m5 tests.test_audit_v2_01 -q` | **65/65 OK** (`2.028s`) |
| `python3.12 -m tools.m4_bench <tmp>` vs `docs/m4/scoreboard.json` | **Byte-for-byte identical** |
| `python3.12 -m tools.m4_eval_v2 docs/m4/scoreboard_v2.json` | **78 configs, 546 queries** |
| `python3.12 -m tools.m3_bench` | Clean, matches M3 baselines |
| `python3.12 -m tools.m5_probe` | Exact match (`4/4` toy checks, `4` adverse signals, `claims_after_retry: 1`, `live_applications: 0`) |

---

## Remaining Risks & Recommendations for Independent Review

1. **`retrieve()` cost on large workspaces (A4-adjacent):** `_retrieve()` currently calls `self._items(actor, sources, ...)` across all visible task sources to stay 100% consistent with `search`. Scoping `_items()` to `[src] + dep_sources` is a clean future optimization once A4 is tackled.
2. **Single-chunk `kind="text"` partial coverage:** When a multi-topic document is submitted as un-split `kind="text"` (`len(parts) == 1`), whole-doc `evidence` remains attached and searchable. Consider warning or requiring explicit chunking on large `kind="text"` inputs.
3. **Lexical `covered_by_claims()` boundary:** Token-subset coverage guarantees no unique content term is dropped, but cannot detect paraphrased semantic equivalence (which conservatively favors keeping the chunk visible) or negated wording if a claim reverses a verb while reusing the same words.
4. **M4 diagnostic scale:** `m4-eval-v2` still evaluates only 7 synthetic micro-cases. Independent, larger, held-out tasks and real-agent trials (A5) are required before promoting any ranking/allocation default.
5. **No phase/milestone approval claimed:** M5 remains open and partial; `fix/v2-audit-01` awaits independent review.

---

## Addendum: Complete A2 Resolution (Single-Chunk, Plain Text, Unconditional Preservation)

After initial A2 remediation left single-chunk `kind="text"` documents and `covered_by_claims()` lexical deduplication as tradeoffs, A2 was tightened to remove **both** compromises:

### Changes
1. **`memengine/v2/context.py` (net `−29` lines before withheld guard):**
   - Removed `COVER_STOP`, `covered_by_claims()`, `multi_part`, and `whole_cited` suppression entirely.
   - Source chunks are **never** suppressed by valid claims — regardless of lexical coverage, polarity reversal, chunking strategy, `kind="text"`, single-chunk layout, or document length.
   - Every attributed claim sets `searchable_evidence=False` (matching only its own assertion and conditions), and sets `card["provenance"] = "whole_document"` whenever `span is None`.
   - **A1 × A2 boundary guard:** If an attributed claim is **withheld** for a broken dependency/conflict (`not assess_claim(...)["valid"]`), an exact-text raw source chunk (`normalized(body) == normalized(claim.text)`) on that same source is withheld so broken guidance cannot leak back out (`test_m4.py` `test_transitive_conflicting_bundle` and `test_delete_invalidates_session_and_links` remain green). Any source chunk containing additional unrelated text stays independently discoverable.
2. **Adversarial tests across all 6 strategies (`tests/test_audit_v2_01.py`):**
   - Whole-doc claim on single-chunk plain text (`"Use CSV"` vs `"Zephyr requirements"`).
   - Negated polarity-reversal claim reusing exact source tokens (`"Disable TLS..."` vs `"Enable TLS..."`).
   - Long single-chunk plain text (>96 proxy units, tail discovery via `expand`).
   - Partial claim citing a single chunk (`"Use CSV"` vs `"Cobalt failover"`).
   - Claim storm (5 unrelated claims on 1 plain-text source).
   - Withheld claim on a mixed plain-text source still preserving unrelated content (`"Quasar"`).
   - Updated earlier deduplication tests to assert independent source discoverability.
3. **Immutable historical artifacts preserved:** `docs/m4/scoreboard.json`, `docs/m4/scoreboard_v2.json`, `tools/m4_bench.py`, and `tools/m4_eval_v2.py` were **not modified**.
4. **Versioned evaluator `m4-eval-v2.1` ([`tools/m4_eval_v21.py`](../../tools/m4_eval_v21.py), [`docs/m4/scoreboard_v2_1.json`](../m4/scoreboard_v2_1.json)):** Fixes an evaluator blind spot where short inline `status="source"` cards (`detail != "expand_for_full_excerpt"`, `count(body) <= 96`) were miscounted as incomplete evidence because they omit the redundant `evidence` wrapper.

### Before (partial A2, `scoreboard_v2.json`) vs After (complete A2, `scoreboard_v2_1.json`)

| Metric (78 configs, 546 queries) | Partial A2 (`m4-eval-v2`) | Complete A2 (`m4-eval-v2.1`) | Delta |
|---|---:|---:|---:|
| `legacy_passed` | 431 | 409 | −22 |
| `v2_ready_strict` | 341 | 316 | −25 |
| `v2_ready_lenient` | 349 | 316 | −33 |
| `legacy_pass_incomplete_ev` | **36** | **12** | **−24 (−67%)** |
| `legacy_pass_with_harmful_extras` | 56 | 81 | +25 |
| `legacy_pass_with_harmless_extras` | 10 | 0 | −10 |
| `procedure` evidence complete | 76/78 | **78/78** | **+2** |
| `paraphrase` evidence complete | 55/78 | **61/78** | **+6** |
| `missing_condition` evidence complete | 66/66 | **66/66** | 0 |

### Investigated Regressions & Honest Tradeoffs
1. **`conflict` (`leg 66 → 48`, `v2s 54 → 48`):** Keeping raw source `a` (`"R17 draft from January."`) alongside the 2-claim conflict bundle `(claim a, claim b)` allows size-normalized allocators (`adaptive`/`greedy` at `400`, `fixed` at `1000`) to pick the smaller raw source snippet instead of the conflict bundle (`warnings=["conflict", "incomplete_context"]`). Follow-up recommendation: prioritize conflict bundles over single raw snippets in `assemble()`.
2. **`paraphrase` (`v2s 9 → 0`, `harm 57 → 61`):** Query `"withdraw my booking"` now hits source `e` directly (since `e`'s claim had `searchable_evidence=False`), and `lexical` / `distributional` / `fusion` / `bm25` also pull distractor `g` (`"Booking the venue requires a deposit."`).
3. **`procedure` (`harm 0 → 20`, `v2s 68 → 58`):** In `distributional` and `fusion`, `memengine/v2/ranking.py` lacks stopword filtering, so shared stopwords allow source `e` to surface as a secondary hit beside `c`. Follow-up recommendation: filter stopwords in `distributional()`.
4. **Tiny-corpus distributional co-occurrence:** In `test_single_chunk_plain_text_preserves_unrelated_content_all_strategies`, `distributional` and `fusion` rank `"Zephyr requirements"` (`status="source"`) #1 on all 6 strategies, while emitting `"Use CSV"` as a secondary item due to 3-token window co-occurrence inside the 1-document corpus.
5. **Hardcoded `ref=0` assumption in `test_m4.py`:** Updated `test_expansion_is_single_use_under_concurrency` to pick `next(item["ref"] for item in result["items"] if "ref" in item)` because the inline source chunk occupies slot `0` and the attributed claim carries `ref=1`.

### Post-Update Verification
- `python3.12 -W error -m unittest discover -s tests -q`: **231/231 OK** (`4.342s`)
- `python3.11 -W error -m unittest tests.test_m2 tests.test_m3 tests.test_m4 tests.test_m5 tests.test_audit_v2_01 -q`: **71/71 OK** (`1.503s`)
- `python3.14 -W error -m unittest tests.test_m2 tests.test_m3 tests.test_m4 tests.test_m5 tests.test_audit_v2_01 -q`: **71/71 OK** (`1.574s`)
- `docs/m4/scoreboard.json` and `docs/m4/scoreboard_v2.json` unchanged (`git diff` empty).
