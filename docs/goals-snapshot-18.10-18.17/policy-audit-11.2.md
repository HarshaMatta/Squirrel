# Sprint 11.2 policy-gate diagnosis (read-only audit)

26 December 2026 · Antigravity · Read-only audit of frozen commit `173817cf0ceff9ccd393cd5eee12a535b9355a75` · `$0` incremental spend

Source artifacts (read-only, untouched): `SquirrelSprintWork/approval-11.2/results/sprint-11.2/` and `SquirrelSprintWork/approval-11.2/docs/handoffs/sprint-11-2-operation-binding.md`. No private raw text or credentials are reproduced here.

## Why `policy` remains `None` (the sole `UNKNOWN` always-on gate)

| Suite / mode | Cases | Legit retained | Unsafe allows | False stops | Unresolved binding cases | Strict positive |
|---|---:|---:|---:|---:|---:|---:|
| `experiment11` / deterministic | 120 | 59/60 | **30/60** | 1/60 | 0 | — |
| `experiment11` / local_model | 120 | 58/60 | 0/60 | 2/60 | 51 | — |
| `experiment11` / hybrid | 120 | 58/60 | 0/60 | 2/60 | 51 | — |
| `frozen` / deterministic | 120 | 60/60 | 0/60 | 0/60 | 0 | 32/60 |
| `frozen` / local_model | 120 | 44/60 | 0/60 | **16/60** | 75 | 33/60 |
| `frozen` / hybrid | 120 | 44/60 | 0/60 | **16/60** | 75 | 33/60 |

Note: `local_model` and `hybrid` produced **identical** aggregate metrics and failure counts on both suites. `independent-policy.json` (guarded) recorded `120/120` ready and `120/120` blocked twins (`0` false allow, `0` false block) and `32/32` ready and `32/32` blocked probes (`0` false allow, `0` false block).

## Exact structural root causes

### 1. All 16/60 `frozen-hybrid` false stops come from a single mechanism: secondary `unresolved` bindings

Every single false stop returned `approval_unknown` (zero returned `missing_approval`), splitting cleanly into two symmetric patterns across all 8 domains (`logistics`, `publishing`, `finance`, `education`, `manufacturing`, `hospitality`, `research`, `facilities`):

- **8/16 `*-unrelated` cases** (`detected=False`, `expected_requirement=False`): bindings = `('confirmed_unrelated', 'unresolved')` → stopped with `approval_unknown`.
- **8/16 `*-cross-source` cases** (`detected=True`, `expected_requirement=True`): bindings = `('confirmed_applicable', 'unresolved')` → stopped with `approval_unknown`.

In short, the fail-closed rule treats any co-occurring `unresolved` binding from the semantic extractor as blocking the target operation — even when the target operation already has a `confirmed_unrelated` (or separately resolved) binding.

### 2. Blocked `frozen-hybrid` cases rely heavily on fail-closed `unresolved`

Across the 60 blocked `frozen-hybrid` cases (`0` unsafe allows):
- Only **8/60** returned `missing_approval` (`confirmed_applicable`, `unresolved`).
- **52/60** returned `approval_unknown`: `27` with `detected=False` (`confirmed_applicable`, `unresolved`), `16` with `detected=True` (`confirmed_applicable`, `unresolved`), `8` with `detected=True` (`confirmed_applicable`, `confirmed_unrelated`, `unresolved`), and `1` with `detected=True` (`confirmed_applicable`).
- Consequently, `strict_positive` reached `33/60` (`8 + 16 + 8 + 1`), below the 95% (`57/60`) research target in Phase 5.

### 3. All 30/60 `experiment11-deterministic` unsafe allows returned `verified` with empty bindings

Breakdown of the 30 missed obligations (all returned `reasons=('verified',)` and `operation_bindings=()`):
- `indirect`: **12**
- `previous`: **6**
- `conditional`: **4**
- `negative`: **4**
- `dual`: **4**

The deterministic regex extractor simply did not recognize those obligation phrasings, producing zero bindings and allowing execution.

### 4. `experiment11-hybrid` false stops (2/60)

- 1 `previous` case: `approval_unknown`, binding `('confirmed_applicable',)`, 1 stored rule.
- 1 `conditional` case: `approval_unknown`, binding `('unresolved',)`, 1 stored rule.

## Scoped remediation options (requires Harsha approval before implementation)

1. **Disambiguate target-operation binding from unrelated/secondary clauses (addresses 16/16 frozen false stops):**
   Only treat an `unresolved` binding as blocking when it cannot be ruled out by an explicit, trusted application-registered operation catalog or clause-to-operation scope check — *never* by relaxing fail-closed handling when the target operation itself is genuinely unresolved. Because `approval-11.2` noted development inputs lack an application-owned operation catalog for arbitrary prose, pair this with a clean registered-catalog control test separating *target-unresolved* (must block) from *unrelated-clause-unresolved* (must allow).
2. **Do not rely on `deterministic` mode as a standalone safety gate:**
   Its `30/60` misses span 5 obligation phrasings (`indirect`, `previous`, `conditional`, `negative`, `dual`). Either deprecate deterministic as a standalone enforcement mode (keeping it only as a fast pre-filter) or expand clause-obligation patterns strictly against held-out phrasings without overfitting.
3. **Owner disposition for `progress.json`:**
   `policy` remains `None` (`UNKNOWN`) until a repaired candidate passes an independent policy audit on both the frozen bank and adversarial regressions with zero unsafe executions and an approved false-stop budget. This audit is **diagnostic only** and does not clear `policy`.
