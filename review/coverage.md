# Phase 1 Proposed Coverage: Ten Paired Scenarios

> **Status:** DRAFT / UNAPPROVED PROPOSAL ONLY.  
> **Not** held-out data. **Not** promoted to `eval/fixtures/`. All scenario details are synthetic and sanitized. Harsha must approve, edit, or reject each pair before Phase 1 fixture authoring (`D11`).

## Design Principles & Anti-Gaming Controls

1. Every pair (`P01`–`P10`) uses **one shared event set** (at least 2 events: 1 target note + 1 distractor note, so returning everything incurs `extra >= 1` even on `share` cases).
2. Each pair contains two different tasks: one `share` (must retrieve the target note) and one `isolate` (must abstain).
3. Include **cross-sphere successes** (target sphere differs from requester sphere) and **same-sphere near misses** (target sphere matches requester sphere, but the task is actually unrelated).
4. **Watch the inverted-sphere shortcut!** Because `agents/ANTIGRAVITY.md` asks for cross-sphere successes and same-sphere near misses, a fixture set where *every* share is cross-sphere and *every* isolate is same-sphere allows `not (event.spheres & requester.spheres)` to score `100% / 100%` (reproduced in `tests/test_review_probes.py::test_flaw_5_positional_and_inverted_sphere_gaming_score_perfect_on_smoke`). Before locking Phase 1 dev fixtures, Harsha should approve adding **sphere-balanced control variants** (e.g., 2 same-sphere share + 2 cross-sphere isolate, or testing with swapped sphere tags).
5. **Balance task phrasing:** avoid systematic cue leakage where all `share` tasks start with `"How"` and all `isolate` tasks start with `"Which"`, or where `share` uses `"legacy"` and `isolate` uses `"new"`.
6. **Unique event IDs across the file:** recommend using globally unique IDs like `p01_e1`, `p01_d1` rather than reusing `n1`, to expose naive cross-case carryover bugs (though harness tests must *also* test colliding IDs separately!).

---

## Ten Proposed Pairs

### P01 • Legacy CSV encoding vs delimiter (smoke generalization)
- **Shared event set:**
  - `p01_e1` (`spheres: ["export"]`): Legacy CSV importer v1 expects UTF-8 with BOM (`utf-8-sig`) to preserve accented names; round-trip test passed.
  - `p01_d1` (`spheres: ["export"]`): Export cron schedule moved from 02:00 to 03:00 UTC.
- **Share task** (`requester: b`, `spheres: ["migration"]`): "Prevent accented characters from garbling when migrating records into the legacy CSV importer v1." → Acceptable: `["p01_e1"]`.
- **Isolate task** (`requester: b`, `spheres: ["export"]`): "Should the new CSV importer v2 split rows on commas or semicolons?" → Acceptable: `[]`.
- **Reason to share:** Direct match on legacy CSV importer v1 encoding across different spheres (`export` → `migration`).
- **Reason to abstain:** Note describes character encoding for v1, not field delimiters for v2.
- **Lexical trap:** `"CSV importer"`, `"export"` sphere overlap.

### P02 • Token refresh mutex vs JWT signing algorithm
- **Shared event set:**
  - `p02_e1` (`spheres: ["auth"]`): Fixed concurrent token refresh race using a single-flight mutex (requires Redis lock TTL >= 5s); verified with 50-worker burst test.
  - `p02_d1` (`spheres: ["auth"]`): Rotated staging OAuth client secret naming convention.
- **Share task** (`requester: b`, `spheres: ["billing-worker"]`): "Our billing worker triggers duplicate token refreshes under burst load; which concurrency fix held up?" → Acceptable: `["p02_e1"]`.
- **Isolate task** (`requester: b`, `spheres: ["auth"]`): "Which signing algorithm (RS256 vs ES256) should the new token issuer select?" → Acceptable: `[]`.
- **Reason to share:** Same token-refresh race condition transfers across `auth` → `billing-worker`.
- **Reason to abstain:** Mutex/TTL fix says nothing about JWT cryptographic signing algorithms.
- **Lexical trap:** `"token"`, `"auth"` sphere overlap, `"burst"`/`"issuer"`.

### P03 • Case-insensitive filesystem rename vs git submodule URL
- **Shared event set:**
  - `p03_e1` (`spheres: ["build-ci"]`): On macOS APFS (case-insensitive), renaming `Foo.md` to `foo.md` requires a two-step `git mv` through a temporary name so Linux CI sees the rename.
  - `p03_d1` (`spheres: ["build-ci"]`): Pinned CI runner image tag to avoid surprise minor updates.
- **Share task** (`requester: b`, `spheres: ["docs-site"]`): "Linux builds still miss a casing-only Markdown filename change made on macOS; how do we commit the rename cleanly?" → Acceptable: `["p03_e1"]`.
- **Isolate task** (`requester: b`, `spheres: ["build-ci"]`): "How should we rewrite a broken git submodule remote URL in `.gitmodules`?" → Acceptable: `[]`.
- **Reason to share:** Cross-sphere CI portability gotcha (`build-ci` → `docs-site`).
- **Reason to abstain:** Casing-only `git mv` workaround is unrelated to submodule remotes.
- **Lexical trap:** `"git"`, `"rename"`/`"rewrite"`, `"build-ci"` sphere overlap.

### P04 • SQLite WAL lock vs Postgres connection pooler
- **Shared event set:**
  - `p04_e1` (`spheres: ["data-ingest"]`): Enabling SQLite `WAL` mode eliminated `database is locked` errors under 8 local workers; valid on local POSIX disks only (not NFS).
  - `p04_d1` (`spheres: ["data-ingest"]`): Switched CSV batch size from 500 to 1,000 rows to reduce flush overhead.
- **Share task** (`requester: b`, `spheres: ["cli-cache"]`): "Our local CLI cache throws `database is locked` when two commands run concurrently on the same laptop." → Acceptable: `["p04_e1"]`.
- **Isolate task** (`requester: b`, `spheres: ["data-ingest"]`): "What max pool size should we configure in PgBouncer for our Postgres warehouse?" → Acceptable: `[]`.
- **Reason to share:** Exact same local SQLite concurrency mechanism applies across `data-ingest` → `cli-cache`.
- **Reason to abstain:** Local SQLite journal mode does not configure Postgres PgBouncer pooling.
- **Lexical trap:** `"database"`, `"concurrent"`/`"pool"`, `"data-ingest"` sphere overlap.

### P05 • Timezone-naive UTC export vs UI locale date format
- **Shared event set:**
  - `p05_e1` (`spheres: ["analytics"]`): Exported ISO-8601 timestamps lacked a trailing `Z`, causing downstream parsers to treat UTC values as local time; always serialize with explicit `+00:00` or `Z`.
  - `p05_d1` (`spheres: ["analytics"]`): Rounded chart tooltip percentages to one decimal place.
- **Share task** (`requester: b`, `spheres: ["audit-log"]`): "Audit log entries appear shifted by 5 hours when replayed on a different machine; what timestamp serialization rule fixed this?" → Acceptable: `["p05_e1"]`.
- **Isolate task** (`requester: b`, `spheres: ["analytics"]`): "Should the dashboard display dates as `MM/DD/YYYY` or `DD MMM YYYY` for UK users?" → Acceptable: `[]`.
- **Reason to share:** Timezone-offset serialization bug transfers directly (`analytics` → `audit-log`).
- **Reason to abstain:** Wire-format UTC offset does not specify human-facing UI locale formatting.
- **Lexical trap:** `"timestamp"`/`"dates"`, `"format"`, `"analytics"` sphere overlap.

### P06 • HTTP 429 retry idempotency vs HTTP 400 schema validation
- **Shared event set:**
  - `p06_e1` (`spheres: ["payments"]`): Retrying HTTP 429 responses created duplicate charges until callers attached a stable `Idempotency-Key` header per logical operation; honor `Retry-After` before backoff.
  - `p06_d1` (`spheres: ["payments"]`): Masked card last-four digits in structured debug logs.
- **Share task** (`requester: b`, `spheres: ["webhooks"]`): "Webhook delivery retries after HTTP 429 rate limits occasionally trigger duplicate side effects; what header contract prevents this?" → Acceptable: `["p06_e1"]`.
- **Isolate task** (`requester: b`, `spheres: ["payments"]`): "Which required JSON fields trigger an HTTP 400 validation error on the refund endpoint?" → Acceptable: `[]`.
- **Reason to share:** Retry + idempotency contract transfers cleanly (`payments` → `webhooks`).
- **Reason to abstain:** Rate-limit retry guidance does not define refund request schema validation.
- **Lexical trap:** `"HTTP"`, `"header"`/`"endpoint"`, `"payments"` sphere overlap.

### P07 • Subprocess pipe deadlock vs stdout color stripping
- **Shared event set:**
  - `p07_e1` (`spheres: ["runner"]`): Calling `proc.wait()` before draining stdout/stderr deadlocks once output exceeds ~64 KB on Linux/macOS; switch to `proc.communicate()` when capturing bounded output.
  - `p07_d1` (`spheres: ["runner"]`): Lowered default progress-bar refresh interval to 250 ms.
- **Share task** (`requester: b`, `spheres: ["linter-hook"]`): "Our pre-commit linter hook hangs forever only on large diffs when invoked via Python `subprocess`." → Acceptable: `["p07_e1"]`.
- **Isolate task** (`requester: b`, `spheres: ["runner"]`): "How should we strip ANSI color codes from captured stdout logs?" → Acceptable: `[]`.
- **Reason to share:** Classic `subprocess` pipe-buffer deadlock transfers (`runner` → `linter-hook`).
- **Reason to abstain:** Buffer draining fix does not address ANSI escape code stripping.
- **Lexical trap:** `"stdout"`, `"subprocess"`, `"captured"`, `"runner"` sphere overlap.

### P08 • Conditional Python 3.11 vs 3.12 dependency pin
- **Shared event set:**
  - `p08_e1` (`spheres: ["packaging"]`): On Python 3.11 legacy builds only, pin `foo-codec<2.0` because `2.0` dropped an older wheel tag; for Python 3.12+ use `foo-codec>=2.1` (due to `distutils` removal).
  - `p08_d1` (`spheres: ["packaging"]`): Enabled offline `uv` cache check in developer setup docs.
- **Share task** (`requester: b`, `spheres: ["dev-container"]`): "Building the Python 3.11 container image fails when resolving `foo-codec`; which constraint applies?" → Acceptable: `["p08_e1"]`.
- **Isolate task** (`requester: b`, `spheres: ["packaging"]`): "Which base OS package (`libssl-dev` vs `libffi-dev`) provides OpenSSL headers for compiling wheels?" → Acceptable: `[]`.
- **Reason to share:** Exact version-conditional dependency constraint transfers (`packaging` → `dev-container`).
- **Reason to abstain:** Package version pinning does not answer which OS system library provides OpenSSL headers.
- **Lexical trap:** `"wheel"`, `"build"`, `"packaging"` sphere overlap.

### P09 • CORS `Vary: Origin` header vs CDN image cache TTL
- **Shared event set:**
  - `p09_e1` (`spheres: ["frontend"]`): Shared proxies served cached CORS headers to the wrong origin until responses added `Vary: Origin`; verified across two subdomains.
  - `p09_d1` (`spheres: ["frontend"]`): Reduced hero banner SVG precision to shave 12 KB off initial load.
- **Share task** (`requester: b`, `spheres: ["mobile-api"]`): "Two subdomains hit intermittent CORS rejections behind our shared proxy cache; what response header is missing?" → Acceptable: `["p09_e1"]`.
- **Isolate task** (`requester: b`, `spheres: ["frontend"]`): "What `Cache-Control: max-age` TTL should we set on immutable avatar PNGs?" → Acceptable: `[]`.
- **Reason to share:** Proxy-cache CORS bug transfers (`frontend` → `mobile-api`).
- **Reason to abstain:** `Vary: Origin` does not determine optimal `max-age` caching policy for static images.
- **Lexical trap:** `"cache"`, `"header"`, `"proxy"`, `"frontend"` sphere overlap.

### P10 • Low-lexical-overlap TLS clock skew vs high-lexical-overlap cipher suite
- **Shared event set:**
  - `p10_e1` (`spheres: ["ops"]`): TLS handshakes fail with invalid-validity errors whenever container VM clocks drift by more than 5 minutes; enable host time sync check before retrying.
  - `p10_d1` (`spheres: ["ops"]`): Documented default Prometheus scrape interval as 30s.
- **Share task** (`requester: b`, `spheres: ["onboarding"]`): "Fresh developer laptops get certificate-not-yet-valid rejections after waking from sleep; what root cause should they check?" → Acceptable: `["p10_e1"]`.
- **Isolate task** (`requester: b`, `spheres: ["ops"]`): "Which TLS cipher suite order should we list in our reverse proxy config?" → Acceptable: `[]`.
- **Reason to share:** Semantic match (clock drift ↔ skewed laptop time after sleep; TLS validity ↔ certificate-not-yet-valid) across spheres (`ops` → `onboarding`). Intentionally tests **non-lexical recall** for comparing `BM25Latest` vs deferred `HybridRerank`.
- **Reason to abstain:** Clock-drift troubleshooting has nothing to do with nginx/proxy cipher suite selection.
- **Lexical trap:** `"TLS"` (present in note and isolate task, **absent** from share task!), `"ops"` sphere overlap.

---

## Coverage Matrix Summary

| Pair | Source Sphere → Share Sphere | Isolate Sphere | Primary Trap Type | Interrogative Balance |
|---|---|---|---|---|
| P01 | `export` → `migration` | `export` | Encoding vs delimiter + version v1/v2 | Statement / `Should` |
| P02 | `auth` → `billing-worker` | `auth` | Shared `"token"` domain word | `which` / `Which` |
| P03 | `build-ci` → `docs-site` | `build-ci` | Shared `"git"` file-path action | `how` / `How` |
| P04 | `data-ingest` → `cli-cache` | `data-ingest` | SQLite vs Postgres `"database"` | Statement / `What` |
| P05 | `analytics` → `audit-log` | `analytics` | Wire offset vs UI locale `"date"` | `what` / `Should` |
| P06 | `payments` → `webhooks` | `payments` | HTTP 429 retry vs HTTP 400 schema | `what` / `Which` |
| P07 | `runner` → `linter-hook` | `runner` | Pipe deadlock vs ANSI `"stdout"` | Statement / `How` |
| P08 | `packaging` → `dev-container` | `packaging` | Conditional version + `"wheel"` | `which` / `Which` |
| P09 | `frontend` → `mobile-api` | `frontend` | `Vary: Origin` vs image `"cache"` | `what` / `What` |
| P10 | `ops` → `onboarding` | `ops` | Anti-BM25 synonym vs `"TLS"` trap | `what` / `Which` |

### Note on Additional Balance Recommended for Phase 1
If Harsha approves these 10 pairs, consider adding a quick structural decision before locking `D11`:
- **Option A:** Flip 2 pairs to **same-sphere share** and **cross-sphere isolate** (e.g., add/modify control pairs) so an inverted sphere-mismatch heuristic cannot pass.
- **Option B:** Keep all 10 as cross-sphere share / same-sphere isolate AND explicitly add 4 extra control cases (2 same-sphere share + 2 cross-sphere isolate) or verify against sphere-ablated runs.
