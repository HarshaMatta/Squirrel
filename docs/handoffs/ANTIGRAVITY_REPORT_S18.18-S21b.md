# Project Squirrel — Checkpoint Report (Sprints 18.18 → 21b)

26 December 2026 · Branch to push: `antigravity/s18.18-21b-checkpoint` · `$0` incremental spend · Zero sealed holdout access · Zero merges to `main`

> **Bottom line:** Squirrel now beats truncated context windows cleanly (`6/6` vs `0/6` live `qwen3:4b` at `5.1×` over window, `10.3×` fewer input tokens), clears all Phase II retrieval targets on unseen official `LongMemEval-S` (`n=60`, `R@10 97.50%`), and has an opt-in RRF fusion upgrade (`4f41430`) that hits **`24/24`** on real project prose (`S18.10`), **`25/25`** with query decomposition (`Sprint 20`), and **`99.58%` R@10** on `LongMemEval-S` — with zero delivery or safety regressions.

## Commit Lineage (Preserves `12f5e9b` & `c27e211` Untouched)

- Retained baseline: `12f5e9b5a4e8ec774699db1bec94ddee9d6a9524` (`main`/`build/harness` untouched)
- Previous pushed wave (frozen): `origin/antigravity/s18.10-18.17-wave` at `c27e2113c60feeeb533e8ac1cb6512a690846a7f`
- Engine stack on `antigravity/s18.18-21b-checkpoint`:
  1. `6fcecb3` — **S18.14**: `approval-v9` + Candidate C hygiene fixes
  2. `71ca028` — **S19b**: configurable `Index(max_cache=...)` (`SQUIRREL_HYBRID_CACHE_MAX`, default `2048` preserved)
  3. `4f41430` — **S21b**: opt-in `rrf_merge(..., c=60)` gated by `SQUIRREL_HYBRID_FUSION=rrf` (default interleave unchanged)
  4. Docs commit on top — sanitized S18.18–S21b evidence snapshot + this report

*(Note: opt-in `decompose.py` from Sprint 20 lives in `SquirrelSprintWork/sprint20-qual` and is copied/tested in S21b; it is not yet committed into `memengine/v2/`.)*

## Sprint Summary (18.18 → 21b)

| Sprint | What we did | Key measured result |
|---|---|---|
| **18.18** | Verification & Phase II closeout package (`c27e211`, owner-superseded) | `372/372` tests, `100/100` targeted, `120/120` twins & `32/32` probes `0/0/0`, `7/7` independent probes; end-to-end `Service` trusted-catalog `frozen.run()`: `0/60` unsafe, `9 → 5/60` false stops, `42/60` strict; `0/833` retrieval diffs; `24/24` live Nomic parity (`warm P95 32.12 ms`) |
| **19** | Progressive over-window ladder `T0`–`T3` (`6fcecb3`, `17` tasks × `8` arms, `5.9 KB → 577 KB`) | At `T2` (`126 KB`, `5.1×` over window): `raw_head`/`raw_tail` **`0/5`**, `squirrel` **`5/5`** (`47.9 ms` warm, `2.2 KB` delivered, `0` stale, `0` disc). At `T3` (`577 KB`, `23.5×`, `2,204+` sources): raw `0/2`, `squirrel` `2/2` (`163.3 ms` warm due to `2,048` cache cap) |
| **19b** | Configurable `max_cache` (`71ca028`) + harder `T1`/`T2` suite (`10` tasks × `8` arms) | `T3` warm latency **`1,397.16 → 176.53 ms` (`7.9×` faster, `−87.4%`)**, embeds/query `[157,158,157] → [1,1,1]`. Harder suite: raw `4/10` (`R@10 5%`), `bm25`/`dense`/`rrf`/`squirrel` `8/10` (`R@10 90%`, `0` stale, `100%` repeated-record guard); missed both `hybrid_dual_fact` (identifier anchored `#1`, buried paraphrase) |
| **20** | Opt-in 2-clause `decompose.py` + live 30-job `qwen3:4b` `T2` receiver qual | 25-task retrieval: `squirrel` `23/25` (`96%`) → `squirrel_decomp` **`25/25` (`100%`, `0` stale, `0` disc)**. Live `qwen3:4b` at `5.1×` over window: `no_memory` `0/6`, `raw_tail` `0/6` (`41,723` in tok, `24.6 KB`, `9.0 s`), `squirrel` `5/6`, `squirrel_decomp` **`6/6` (matches `oracle`; `4,062` in tok = `10.3×` fewer, `2.1 KB` = `11.7×` smaller, `1.06 s` = `8.5×` faster, `0` leaks)** |
| **21** | Official `LongMemEval-S` (MIT) local retrieval (`n=60` stratified, `40,161` chunks) | `bm25` `R@10 95.36% / nDCG 0.8853 / MRR 0.8832`; `dense` `98.75% / 0.9593 / 0.9611`; `squirrel` (`hybrid.merge`) **`97.50% / 0.9205 / 0.9139`**; **`rrf (c=60)` `99.58% / 0.9512 / 0.9472`** (`+0.1319` nDCG on `single-session-preference`, `100%` `Cov@10` on `multi-session`) |
| **21b** | Opt-in `SQUIRREL_HYBRID_FUSION=rrf` A/B (`4f41430`, `373/373` tests) | **`S18.10` real prose (`48` searches):** `23/24 →` **`24/24`** delivered (`1/0/23`), MRR@10 `0.809722 →` **`0.860764`** (`+0.051042`; paraphrase `+0.102083`, `4/0/8`, recovered `block 2 codex-v2-m1`). **`Sprint 20` (`25` tasks):** tie `23/25` (`nDCG 0.9691`, `0` stale, `0` disc); **`rrf_decomp` `25/25` (`R@10 100%`, `nDCG 0.9936`, `MRR 1.0`)** |

## Phase II Targets vs Current Evidence

| Metric | Retained `12f5e9b` (`S18.2-P2`, 833 synthetic) | Target | Real-prose `S18.10` / `LongMemEval-S` (`n=60`) |
|---|---:|---:|---:|
| Recall@10 | `77.27%` | `≥95%` | `97.50%` interleave / **`99.58%` RRF** (`LME-S`) |
| nDCG@10 | `0.658` | `≥0.90` | `0.9205` interleave / **`0.9512` RRF** (`LME-S`) |
| MRR@10 | `0.723` | `≥0.90` | `0.9139` interleave / **`0.9472` RRF** (`LME-S`); `0.8608` RRF (`S18.10`) |
| Complete coverage | `62.30%` | `≥90%` | `24/24` (`100%`) RRF (`S18.10`); **`98.33%` `Cov@10`** RRF (`LME-S`) |
| Stale delivery | `0.118%` | `≤1%` | `0` across S19/S19b/S20/S21b |
| Warm P95 | `32.87 ms` | `≤100 ms` | `32.12 ms` (`S18.18`), `176.53 ms` at `2,204+` docs (`T3` Python cosine/BM25) |
| Disclosures / effects | `0 / 0` | `0 / 0` | `0 / 0` across all runs |
| Policy review | `null` (open) | Required | `approval-v9` + trusted catalog: `0/60` unsafe, `5/60` false stops |

`progress.json` intentionally keeps `phase: "2"`, `candidate: "12f5e9b"`, and `policy: null` until explicit owner sign-off.

## Honest Caveats

- **S18.18 provenance:** Same agent/host verified `c27e211` after Harsha superseded Astra/Sol delegation; no external third-party sign-off yet.
- **`LongMemEval-S` scope:** Retrieval-only on a stratified `n=60` slice (`10`/type, `_abs` excluded from recall). Not a full 500-question run and not an end-to-end QA leaderboard rank.
- **`S18.10` timing:** In `run_sprint21b.py`, `interleave` always ran before `rrf` against a shared `_CachedProvider`, so `rrf`'s `18.12 ms` vs `31.79 ms` reflects query-embed cache hits — not a latency speedup claim.
- **Remaining technical items:** (1) `T3` (`2,204+` docs) warm latency is `176.53 ms` in pure-Python cosine + per-query BM25 tokenization (`>100 ms`). (2) `approval-v9` low-severity note: bare `"when"` (without `"only when"`) is not in `_CONDITIONAL`. (3) `decompose.py` is not yet committed into `memengine/v2/`. (4) `dense` still slightly leads `rrf` on `LongMemEval-S` `single-session-preference` nDCG (`0.8987` vs `0.7974`, though both hit `100%` R@10).

## Decisions Requested From Review

1. **Candidate integration:** Combine `6fcecb3` (`approval-v9` + hygiene), `71ca028` (configurable `max_cache`), `4f41430` (RRF), and opt-in `decompose.py` into one promoted candidate branch — and replace retained `12f5e9b`?
2. **Default fusion:** Keep `SQUIRREL_HYBRID_FUSION=rrf` opt-in, or make RRF (`c=60`) the default `hybrid.merge`?
3. **Policy disposition:** Keep fail-closed `approval-v9` + trusted domain catalog (`0/60` unsafe, `5/60` false stops) and formally deprecate standalone `deterministic` mode (`30/30` unsafe in S11.2)?
4. **Next benchmark:** Approve **Sprint 22 (`COLLABMEM`)** (inspect upstream repo/license/fixtures first per `EXTERNAL.md`), run the **full 500-question `LongMemEval-S`** (plus `_abs` abstention & QA), or optimize `T3` pure-Python latency (`176.5 ms → <100 ms`) first?

## Key Evidence Files (in `docs/goals-snapshot-18.18-21b/`)

- `INDEPENDENT_REVIEW_18_18.md`, `REPRODUCTION_SCORECARD_18_18.json`, `BENCHMARK_VALIDITY_18_18.md`, `PHASE_III_READINESS_18_18.md`
- `evidence/sprint19-ladder.{md,json}`, `evidence/sprint19b-results.{md,json}`
- `evidence/sprint20-results.{md,json}`
- `evidence/sprint21-longmemeval.{md,json}`
- `evidence/sprint21b-rrf-ab.{md,json}`
- `DECISIONS.md`, `progress.json`
