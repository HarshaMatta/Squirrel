# Antigravity ↔ Codex Differential Audit & Merge-Readiness Summary

- **Audit script:** `python3 -m experiments.antigravity.exp_i_codex_audit`
- **Artifact:** `experiments/antigravity/out_exp_i_codex_audit.json`
- **Codex tree:** `/Users/harsha/Harsha/Code/squirrel/Squirel` on `build/harness` at `371a694f151978acf187f0eaa5f61b739af75a6c` (`371a694`, clean tree; verified unmodified pre/post audit).
- **Commit deltas:** `28351b3..b039795` (10 commits), `b039795..HEAD` (4 commits: `05992e9`, `0e9944d` vault reads & index corruption recovery, `4157155` graph reuse with file/revision drift checks, `371a694`), `28351b3..HEAD` (14 commits total).

---

## 1. Surface-by-Surface Differential Findings

### (a) Graph Evolution: `memengine.graph.Graph` vs `exp_d_evolution.resolve_lineage`
- **`tier3_evolution_v2.json` (15 nodes, 12 queries):**
  - All 15 nodes convert cleanly to Codex `Note` objects and construct `Graph` cleanly.
  - **Scope-filtering semantics differ (`0/12` exact `active` set match):** Codex `Graph.active(states, ctx)` enforces `set(note.conditions) <= ctx`, returning only in-scope active nodes (e.g. `['n_csv_v1', 'n_tls_new']` on `t3_01`), whereas Antigravity `resolve_lineage` returns all globally non-dropped nodes (11–13 nodes) and relies on downstream context matching.
  - **End-to-end query pass rate:** Codex `memengine.retrieval.search(..., threshold=0.25, hops=2)` passes **12/12** queries on `tier3_evolution_v2.json`, including `t3_10_abstain_unrelated` (`[]`) and `t3_12_chain_v1_preserved` (`['n_csv_v1']`).
- **Contract & Trap Divergences:**
  1. `SUPERSEDES` with differing `conditions` (`{"modern"}` superseding `{"legacy", "modern"}`): Codex raises `ValueError("scope mismatch")`; Antigravity keeps `old` under `{"legacy"}` and drops it under `{"modern"}`.
  2. `IMPROVES_ON` with empty `conditions=()`: Codex `Note` raises `ValueError("conditional improvement needs applicability tags")`; Antigravity allows empty `applies_when`.
  3. `SUPERSEDES` cycle (`x <-> y`): Codex `Graph` raises `ValueError("lineage, dependency or evolution cycle")`; Antigravity returns `cycles=[['x', 'y', 'x']]` and keeps both nodes active.
  4. Out-of-scope verified intermediate (`a(v1) <- b(v2) <- c(v3)` with `ctx={"v1", "v3"}`): Both preserve `a` when `b` is `PROPOSED`. When `b` is `VERIFIED` and both `v1, v3` are in `ctx`, Codex replaces `a` via `c`; Codex `Note` has no `branch` field for explicit cross-branch barriers.
  5. **Vault insertion order:** `Vault.write()` validates `Graph` on every write and rejects forward references across *all* edge types (including `ALTERNATIVE_TO` and `CONTRADICTS`, which `Graph.order` excludes), so `tier3_evolution_v2.json` fails sequential `Vault.write` with `ValueError: dangling reference n_ca_bundle` / `n_cache_redis` unless topologically sorted by all outgoing edges first. Mutual `CONTRADICTS` cycles cannot be written via `Vault.write` one-by-one.

### (b) Tier 6 Composite: `eval.composite` vs `audit_quality.audit_tier6_composite`
- Codex `eval.composite.validate_pack` validates all 10 cases of `benchmarks/drafts/tier6_composite_v1.json`:
  - `oracle` predictions score **10/10** (`approved=False`).
  - `return_all_positive` scores **4/10**; `abstain_all` scores **2/10**.
  - Omitting `"positive"` when returning a `forbid_treating_as_positive` note raises `ValueError("explicit polarity required for restricted evidence")`.
- Antigravity `audit_tier6_composite` confirms schema/rules/safe-key validity (`schema_valid=True`, `safe_key_valid=True`), while flagging non-opaque note IDs (`a1..lm3` 1:1 prefix-to-`case["type"]` correlation: `MI=3.229 bits`, `chi2=207.0`, `purity=1.0`, plus role correlation `MI=0.7029 bits`). A `tier6_composite_v2_opaque` pack is needed before scoring.

### (c) Compression: `memengine.compression` vs `exp_c_compression.py` on `tier2_logs_v1`
- Codex `compression.propose` succeeds on only **3/8** clean Tier 2 logs (`t2_06`, `t2_07`, `t2_08`), failing on `t2_01..t2_05` with `ValueError("no supported proposal after the last reported failure")` because post-pivot caveats/edge-case warnings trigger `REJECTED` and clear `pivot`/`evidence`.
- Even on the 3 succeeding logs, `propose` scores `0/3` on `pivot_hit`, `1/3` on `evidence_hit`, and `1` dead-end leak (`t2_08`), at token ratios `0.177–0.247`. By comparison, Antigravity's `HierarchicalL1L2` retains `8/8` pivots, `8/8` evidence, `0.818` critical facts, `0.692` conditions, and `1/22` dead-end leaks (`0.460` token ratio).
- Codex enforces strict contracts: `Note.body > 250` `squirel_offline_tok_v1` units raises `ValueError("body too long or missing sources")`; `notes.compress` rejects non-`{"failed", "context", "injected", "resolution"}` roles and missing `"resolution"` turns.

### (d) Retrieval: `memengine.baselines` & `memengine.retrieval.search` on Opaque v2 Packs
- On `tier1_dev_v2_opaque.json` (`n=20`, budget `400`):
  - Codex `bm25_latest`: recall `0.80` (`[0.4902, 0.9433]`), boundary `0.00` (`[0.0, 0.2775]`), precision `0.667`, `17` extra notes.
  - Codex `vault_search(pull, t=0.25)`: recall `0.50`, boundary `0.80`, `2` extra (matches Antigravity `RawBM25(t=2.0)`). `vault_search(push, t=0.6)`: recall `0.00`, boundary `1.00`.
  - Antigravity `RawBM25(t=0.0)`: recall `1.00`, boundary `0.00`, `10` extra; `HybridCovMargin(t=0.25)`: recall `0.40`, boundary `0.80`, `2` extra.
- On `tier1_hard_traps_v2_opaque.json` (`n=24`, budget `400`):
  - Codex `bm25_latest`: recall `1.00`, boundary `0.00`, `23` extra (matches Antigravity `RawBM25(t=0.0/2.0)` and `HybridCovMargin(t=0.25)` at `0.00` boundary).
  - Codex `vault_search(push, t=0.6)`: recall `0.75` (`9/12`), boundary `0.9167` (`11/12`), `1` extra — **but failed ingestion on `ht04_share` and `ht04_isolate`** with `ValueError("invalid text or possible credential")` because `notes.SECRET` (`\bBearer\s+\S+`, case-insensitive) matched the prose `"Token audit logs redact bearer prefixes."`.

### (e) `Vault` + `eval.preflight`
- `Vault` instantiated inside `tempfile.TemporaryDirectory()` outside any `.git` ancestor passes all checks: rejects repo-nested paths (`keep local vault outside source repositories`), binds receipts to `evidence_revision` and invalidates to `UNCONFIRMED` on file mutation, builds/queries SQLite FTS5 with literal term quoting (including embedded quotes and boolean keywords `OR NOT`), and emits `review_promotion` on cross-author helpful outcomes.
- Codex `eval.preflight.preflight` passes on `Squirel-review/benchmarks/drafts`, confirming `id_only_revision=True` for all three `_v2_opaque.json` drafts (and `manifested=False` until `MANIFEST.json` is updated with v2 opaque entries).
- Antigravity `audit_label_id_correlation` confirms `label_id_leak=True` (`MI=1.0 bits`, `purity=1.0`) on all 3 `v1` packs and `label_id_leak=False` (`MI=0.0 bits`) on all 3 `v2_opaque` packs plus `procedural_scale_50.json`.

---

## 2. Merge-Readiness & Integration Recommendations

1. **Refine `memengine.notes.SECRET` regex:** Scope `\bBearer\s+\S+` (e.g. require token-like payload length/characters or case-sensitive `Bearer [A-Za-z0-9._-]{12,}`) so benign security documentation (`"redact bearer prefixes."`) is not rejected on ingestion.
2. **Allow batch/deferred edge validation in `Vault.write` (or `ALTERNATIVE_TO`/`CONTRADICTS` forward refs):** Otherwise mutually contradicting or cross-referenced note sets cannot be persisted sequentially.
3. **Add `branch` tag & relax `propose` failure reset:** Adding an optional `branch` field to `Note` aligns Codex `Graph` with Tier 3 anti-propagation barriers; scoping `REJECTED` in `compression.propose` to the pre-resolution window recovers the 5/8 failing Tier 2 logs.
4. **Keep `Squirel` (`memengine/`, `eval/`, `schemas/`) and `Squirel-review` (`benchmarks/`, `experiments/`, `research/`) cleanly decoupled until W3-3+ opaque Tier 6 and updated `MANIFEST.json` land.**
