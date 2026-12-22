# Phase 1 Proposed Compression-Log Outlines (Tier 2 Drafts)

> **Status:** DRAFT / UNAPPROVED PROPOSAL ONLY.  
> Simulated engineering logs (30–50 turn target when later authored). Zero real transcripts, private notes, names, or secrets. Each outline defines one **pivot**, **evidence**, **failed attempt**, and **applicability condition**, plus **ambiguous labels** requiring Harsha's decision.

---

## L01 • Accented names mangled in batch CSV import (target: ~38 turns)
- **Context:** Synthetic CLI migration tool importing Latin-1 / UTF-8-with-BOM customer export files (simulated names only).
- **Failed attempt (turns 8–16):** Opened input with `errors="replace"`; import exited cleanly without tracebacks, masking silent replacement of accented characters with ``.
- **Pivot (turns 17–24):** Inspected raw leading bytes (`EF BB BF`) and hex dump of failing rows, revealing UTF-8 BOM stripped awkwardly by the legacy parser.
- **Verified fix + Evidence (turns 25–34):** Read input with `utf-8-sig` in legacy importer v1. Evidence: synthetic round-trip unit test command (`exit 0`) comparing SHA-256 of accented test rows before export and after import.
- **Condition:** Applies to legacy importer v1 only; v2 strictly expects plain UTF-8 without BOM.

## L02 • Concurrent token refresh race under burst load (target: ~42 turns)
- **Context:** Async background worker refreshing expiring API tokens across concurrent tasks.
- **Failed attempt (turns 10–19):** Added randomized sleep jitter (50–300 ms) before refresh. Reduced failure rate in small runs, still triggered duplicate refreshes under 50-worker bursts.
- **Pivot (turns 20–27):** Logged millisecond-resolution start/end timestamps per tenant key, proving two workers entered refresh simultaneously after checking an expired cache entry.
- **Verified fix + Evidence (turns 28–38):** Added single-flight mutex keyed by tenant ID around the refresh path. Evidence: 50-worker concurrency stress test command (`exit 0`, 0 duplicate refreshes observed).
- **Condition:** Requires shared Redis lock with TTL >= 5s; ineffective across separate processes using only an in-memory lock.

## L03 • SQLite `database is locked` in parallel tests (target: ~35 turns)
- **Context:** Local CLI cache backed by SQLite accessed concurrently by 8 test worker processes.
- **Failed attempt (turns 6–15):** Wrapped write calls in a 3-attempt retry loop with linear backoff; masked genuine constraint failures and still timed out under heavy writes.
- **Pivot (turns 16–23):** Queried `PRAGMA journal_mode` and saw default `delete` mode blocking readers during writer transactions.
- **Verified fix + Evidence (turns 24–32):** Enabled `PRAGMA journal_mode=WAL` and bounded `busy_timeout`. Evidence: parallel 8-worker test run (`exit 0`, 0 lock errors).
- **Condition:** Safe only on local POSIX filesystems; WAL must not be enabled on network filesystems (e.g., NFS).

## L04 • Subprocess hook hangs on large diffs (target: ~32 turns)
- **Context:** Pre-commit wrapper running a linter via Python `subprocess.Popen(..., stdout=PIPE, stderr=PIPE)`.
- **Failed attempt (turns 7–14):** Increased timeout from 30s to 120s — hook still hung identically when output crossed ~64 KB.
- **Pivot (turns 15–21):** Reproduced hang deterministically with a synthetic 70 KB stdout generator, confirming OS pipe buffer fill before `proc.wait()`.
- **Verified fix + Evidence (turns 22–30):** Switched to `proc.communicate()` to drain stdout/stderr concurrently. Evidence: synthetic 2 MB output regression test (`exit 0`, finishes in <1s).
- **Condition:** Applies when capturing bounded output in memory; streaming callers processing infinite/very large logs need async/threaded line readers instead.

## L05 • Clean-venv build failure across Python 3.11 → 3.12 (target: ~46 turns)
- **Context:** Packaging upgrade where local cached dev env passed but clean Python 3.12 venv failed.
- **Failed attempt (turns 9–20):** Upgraded `setuptools` inside the existing warm venv; tests appeared green locally, then failed immediately in a fresh `--no-cache` venv because a transitive shim imported removed `distutils`.
- **Pivot (turns 21–30):** Reproduced in an isolated clean Python 3.12 venv and traced the failing import to the transitive dependency version pin.
- **Verified fix + Evidence (turns 31–42):** Applied conditional marker (`<2.0` on Python 3.11 legacy image, `>=2.1` on Python 3.12+). Evidence: clean venv install + import smoke test on both Python 3.11 and 3.12 (`exit 0`).
- **Condition:** Version-split constraint; unconditionally applying `>=2.1` breaks the Python 3.11 legacy wheel contract.

---

## Ambiguous Labels for Harsha's Review

Before authoring Phase 1 JSON/log fixtures (`D11`), Harsha should rule on these gray areas:

1. **Failed attempt mentioned as a *warning* vs dead-end leakage:**  
   In `L01`, saying *"Avoid `errors='replace'`; it silently drops accented chars"* helps future agents avoid repeating the dead end. Should dead-end leakage count ONLY failed approaches presented as **verified/recommended**, or also unlabelled mentions? (`docs/EVALUATION.md` says "presented as verified" — confirm exact rubric.)
2. **Omitting the condition on a correct fix:**  
   In `L01`–`L05`, if a compressed note captures the exact fix (e.g., `WAL mode`) and **omits** its condition (`local POSIX only, not NFS`), is that scored as a **partial fail** (`0` on fact retention) or **0.5 credit**?
3. **Partial fact retention vs atomic `acceptable` ID:**  
   In Phase 1 retrieval, `P08` contains two version branches (`3.11` and `3.12`) in one note. When later splitting into separate linked notes (Phase 5 `IMPROVES_ON`), should returning the general note for a version-specific query count as `hit`, `extra`, or `boundary fail`?
4. **Irrelevant `extra` notes on `share` cases:**  
   Should a backend returning `[gold, distractor]` count as a full `hit` on `share_recall` (current `eval/runner.py` behavior), or require a companion precision / max-extra / max-card cap to pass a gate?
5. **Cross-sphere vs same-sphere shortcut balance:**  
   If all 10 dev pairs have cross-sphere `share` and same-sphere `isolate`, an inverted sphere-mismatch rule gets `100% / 100%`. Should `D11` include sphere-matched shares and sphere-mismatched isolates?
6. **Empty `spheres: []`:**  
   `schemas/tier1.json` and `eval/runner.py` both accept `spheres: []` for events and requesters. Is an empty sphere list valid (e.g., unscoped general task), or should `minItems: 1` be required?
7. **Evidence wording in `L01`–`L05` vs receipts:**  
   For Tier 2 compression, is paraphrasing `"exit 0 on 50-worker burst test"` enough to count as retained evidence, or must the exact command string / test name appear verbatim?
8. **Token counting rule:**  
   Which tokenizer becomes the pinned Phase 1 counter (stdlib character/word estimate vs `tiktoken` vs other offline counter), and should headers/IDs/metadata count inside the 400-token output budget?
9. **Timing gate scope:**  
   Should P95 latency measure `retrieve()` only (letting backends shift work into `write()`), or report `write()` and `retrieve()` separately (cold vs warm)?
10. **Container type strictness for `Result.ids`:**  
    Should `evaluate()` enforce `isinstance(r.ids, tuple)` strictly (matching `memengine/interface.py`), or accept `(tuple, list)` while rejecting `str`, `bytes`, `set`, and iterators?
