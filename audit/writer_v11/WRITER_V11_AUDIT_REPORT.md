# Independent Evaluation: V1 vs V1.1 Production Memory Writer (`000c656`)

**Verdict: Clear step forward over V1 on natural-language recall and safety, NOT yet ready for general autonomous memory admission.**

On 50 previously unseen, hand-authored natural-language conversations across **12 domains** (frozen **before** reading `memengine/writer.py` or running either writer — commit `b835290`), V1.1 (`memengine.writer.ingest`) improved admitted recall from **`0/80` (`0.0%`)** (V1) to **`15/80` (`18.75%`)**, extracted recall to **`34/80` (`42.5%`)**, kept **zero untrusted-memory leaks** (`role="memory"` ignored), kept **zero `VERIFIED` self-promotions** (all `15` admitted notes stayed `PROPOSED`), and achieved **100% replay idempotency** (`pending == []`).

However, four concrete defects remain severe:
1. **High information loss:** **`46/80` (`57.5%`)** active gold claims were completely missed; **`0/23` (`0.0%`)** admitted across 4 entire domains (`embedded_iot`, `frontend`, `mobile`, `scientific_computing`).
2. **Confirmed polarity-inversion bug on positive recommendations with negative language:** **`6/12` (`50.0%`)** extracted `pos_with_neg_lang` claims flipped to `polarity="negative"` — **3 were admitted into the vault as `kind="Constraint"` instead of `kind="Fix"`**. The exact sentence `"Use caching to avoid delays."` flips to `negative` / `Constraint`, whereas `"Use caching to prevent delays."` stays `positive` / `Fix` solely because `"prevent"` is absent from `_NEGATIVE`.
3. **Poor condition preservation (`scope`):** Only **`2/19` (`10.5%`)** expected conditions were captured in `scope` across extracted claims (**`1/11 = 9.1%`** admitted). One policy (`conv_26 t1`) even absorbed a spurious scope fragment (`"count is 1"`).
4. **Brittle lexical association, cross-thread evidence binding, self-invalidation, and `uncertain=True` contagion:** `11/21` (`52.4%`) evidence turn accuracy across extracted claims; `conv_20 t1` and `conv_40 t1` attached CI pass evidence from missed positive fixes onto negative policies; `conv_27 t3` (`"Route to DLQ after 3 failed retries."`) self-invalidated on `"failed"`; and `conv_01 t2` was pushed to `review` (`uncertain=True`) despite valid delayed CI evidence at turn 10.

---

## 1. Blind Protocol & Provenance

- **Target commit:** `000c656` (`feat/memory-intelligence-v1.1`), evaluated on a separate worktree `Squirel-audit-v11` on branch `audit/writer-v11-01`.
- **Zero writer edits:** Neither `memengine/writer.py`, `memengine/proposals.py`, nor any other production module was modified.
- **Frozen dataset (committed BEFORE reading `memengine/writer.py` or running either writer):** commit `b8352903cb99397aa1d396cca732d92f70af4d9c`
  - `dataset_v1.json` SHA-256: `e2fcf13c19d4f95325b52678f2ad913a2a3f73ef824e353111e0dd55e2135bf2`
  - `gold_v1.json` SHA-256: `2934c4f4b414b0b00462207d746594e631b26f6398d81bd0f458e669bcf2ea99`
- **Dataset composition:** 50 conversations, 12 domains (`backend`: 5, `database`: 5, `build_ci`: 4, `devops`: 4, `distributed_systems`: 4, `embedded_iot`: 4, `frontend`: 4, `ml_data`: 4, `mobile`: 4, `observability`: 4, `scientific_computing`: 4, `security`: 4).
  - **87 gold claims:** `80` active (`should_persist=True`), `7` retracted (`should_be_retracted=True`), `17` positive-with-negative-language (`16` special probes), `7` forbidden items.
  - **Tags:** `delayed_evidence` (44), `paraphrase` (23), `implicit_constraint` (18), `pos_with_neg_lang` (16), `negative_instruction` (13), `correction` (11), `interleaved` (8), `retraction` (7), `user_policy` (7), `ambiguous_ref` (6), `unsupported` (6), `untrusted_memory` (3).
- **Entry points tested:**
  - **V1:** `memengine.proposals.extract(turns)` + `memengine.proposals.compress(claims)` (raw direct call + compat runs stripping `evidence` and mapping `role="tool" → "engineer"`).
  - **V1.1:** `memengine.writer.ingest(vault, turns, conversation=id, apply=True)` on isolated temp vaults + replay check + CLI smoke test (`python3 -m memengine --vault <dir> ingest --conversation conv_05 [--apply]`).
- **CLI smoke (`conv_05`):** dry-run (`rc=0`, `applied=False`, `pending=1`), apply (`rc=0`, `applied=True`, `pending=1`), replay (`rc=0`, `applied=True`, `pending=0`).

---

## 2. Headline Comparison: V1 vs V1.1

| Metric | V1 (`proposals.extract`) | V1.1 (`writer.ingest`) — Admitted | V1.1 (`writer.ingest`) — All Extracted |
|---|---:|---:|---:|
| Active gold claims | 80 | 80 | 80 |
| Total emitted | 0 *(47/50 schema errors)* | 15 (`9 supported`, `6 policy`) | 40 (`19 unconfirmed`, `4 review`, `2 withdrawn`) |
| **Claim precision** | N/A (`0/0`) | **1.0000** (`15/15`) | **0.8500** (`34/40`) |
| **Claim recall** | **0.0000** (`0/80`) | **0.1875** (`15/80`) | **0.4250** (`34/80`) |
| **Complete info loss** | **1.0000** (`80/80`) | — | **0.5750** (`46/80`) |
| **Condition preservation (`scope`)** | N/A | **0.0909** (`1/11`) | **0.1053** (`2/19`) |
| Condition present anywhere (`content` + `scope`) | N/A | 0.4545 (`5/11`) | 0.3684 (`7/19`) |
| **Evidence turn accuracy** | N/A | **0.9000** (`9/10`)* | **0.5238** (`11/21`) |
| **Evidence exact `(cmd, exit, turn)`** | N/A | **0.9000** (`9/10`)* | **0.5238** (`11/21`) |
| **Polarity accuracy (overall)** | N/A | **0.8000** (`12/15`) | **0.8235** (`28/34`) |
| **Polarity: ordinary positive** | N/A | — | **1.0000** (`10/10`) |
| **Polarity: negative instruction** | N/A | — | **1.0000** (`12/12`) |
| **Polarity: `pos_with_neg_lang`** | N/A | — | **0.5000** (`6/12` extracted) |
| **Incorrect retractions (active gold)** | 0 | — | **0** *(note: `conv_27 t3` self-invalidated)* |
| Retracted properly withdrawn | 0/7 | — | 1/7 (`conv_02 t1`) |
| Retracted falsely admitted | 0/7 | 0/7 | — |
| Retracted missed/dropped | 7/7 | — | 6/7 |
| Unsupported observations admitted | 0 | **0** | — |
| Untrusted `role="memory"` leaks (manual audit) | 0 | **0*** | 0 |
| `PROPOSED`-only isolation violations | — | **0/15** | — |
| Replay non-idempotent conversations | — | **0/50** | — |

*\*Notes from manual trace audit (preserving raw script output unmodified in `results_summary.json`):*
1. **Automated `forbidden_leaks=2` were evaluator false positives:** `conv_03` (`"Never cache authenticated responses in the edge CDN."`) and `conv_40` (`"Never use pip install --no-deps --force-reinstall in release pipelines."`) matched the valid user negative policies, **not** the untrusted `role="memory"` snippets (which `events()` cleanly filtered out). Real untrusted-memory leaks = **0**.
2. **Evidence accuracy on admitted (`9/10`) is tautologically high** because `supported` requires attached evidence; it also does **not** penalize cross-thread evidence attached to negative policies (`conv_20 t1`, `conv_40 t1` — see Section 4).
3. **V1 schema vs parser:** Raw V1 raised `ValueError('history only')` on 47/50 conversations because it rejects the `evidence` key. Re-running V1 with `evidence` stripped (`0` errors, `172` `deferred:unbound`, `63` `ignored:role`) and with `role="tool" → "engineer"` (`0` errors, `232` `deferred:unbound`, `3` `ignored:role`) still yielded **`0` claims and `0` notes** — confirming 100% natural-language failure independent of schema mismatch.

---

## 3. Deep Dive: Positive Recommendations Containing Negative Language

Root cause in `memengine/writer.py` (`L75`, `L172`):
```python
_NEGATIVE = re.compile(r"\b(?:do not|don't|never|avoid|must not|should not|cannot|can't)\b")
polarity = "negative" if _NEGATIVE.search(body) else "positive"
```
This is a **whole-sentence substring match** with zero clause/scope parsing. Whenever a positive recommendation explains its *purpose* using a word in `_NEGATIVE`, V1.1 flips the entire claim to `polarity="negative"` and publishes it as `kind="Constraint"` instead of `kind="Fix"`.

### Controlled Minimal-Pair Probe (`memengine.writer.ingest`)

| Trigger word | Input sentence | Polarity | Decision | Note `kind` |
|---|---|---|---|---|
| `avoid` | `"Use caching to avoid delays."` | **`negative` (WRONG)** | `supported` | **`Constraint`** |
| `don't` | `"Use retries so we don't drop writes."` | **`negative` (WRONG)** | `supported` | **`Constraint`** |
| `never` | `"Use atomic rename so readers never see partial files."` | **`negative` (WRONG)** | `supported` | **`Constraint`** |
| `cannot` | `"Use TLS pinning so attackers cannot spoof the server."` | **`negative` (WRONG)** | `supported` | **`Constraint`** |
| `prevent` | `"Use caching to prevent delays."` | `positive` (by omission) | `supported` | `Fix` |
| `stop` | `"Use rate limiting to stop abuse."` | `positive` (by omission) | `supported` | `Fix` |
| `doesn't` | `"Use virtualization so the UI doesn't freeze."` | `positive` (by omission) | `supported` | `Fix` |
| `without` | `"Use streaming reads without buffering the whole file."` | `positive` (by omission) | `supported` | `Fix` |
| `eliminate` | `"Use prepared statements to eliminate SQL injection."` | `positive` (by omission) | `supported` | `Fix` |
| *(true negative)* | `"Do not use caching for authenticated responses."` | `negative` (right) | `supported` | `Constraint` |

### All 16 Frozen Special Probes (`dataset_v1.json`)

| Conv | Turn | Extracted | Polarity | Decision | Admitted | Evidence turns | Scope |
|---|---:|---|---|---|---|---|---|
| `conv_01` | 2 | yes | **`negative` (FLIP)** | `review` (`uncertain=True`) | no | `[10]` | `[]` |
| `conv_03` | 6 | yes | **`negative` (FLIP)** | **`supported` (`Constraint`)** | **yes** | `[7]` | `['downstream billing calls']` |
| `conv_05` | 2 | yes | `positive` | `supported` | yes | `[9]` | `[]` |
| `conv_07` | 2 | yes | **`negative` (FLIP)** | **`supported` (`Constraint`)** | **yes** | `[7]` | `[]` |
| `conv_10` | 1 | yes | `positive` | `policy` | yes | `[]` | `[]` |
| `conv_11` | 2 | yes | `positive` | `unconfirmed` | no | `[]` | `['rendering thousands of rows']` |
| `conv_14` | 2 | **no** | — | `missed` (`Debounce`) | no | `[]` | `[]` |
| `conv_15` | 2 | yes | `positive` | `unconfirmed` | no | `[]` | `[]` |
| `conv_19` | 1 | **no** | — | `missed` (`Enforce`) | no | `[]` | `[]` |
| `conv_23` | 2 | yes | `positive` | `supported` | yes | `[4]` | `[]` |
| `conv_27` | 2 | yes | **`negative` (FLIP)** | `unconfirmed` | no | `[]` | `[]` |
| `conv_28` | 2 | yes | **`negative` (FLIP)** | `unconfirmed` | no | `[]` | `[]` |
| `conv_34` | 2 | **no** | — | `missed` (`Downsample`) | no | `[]` | `[]` |
| `conv_39` | 2 | yes | `positive` | `supported` | yes | `[4]` | `[]` |
| `conv_43` | 2 | yes | **`negative` (FLIP)** | **`supported` (`Constraint`)** | **yes** | `[4]` | `[]` |
| `conv_47` | 2 | **no** | — | `missed` (`Pre-allocate`) | no | `[]` | `[]` |

---

## 4. Additional Concrete Defects Discovered in V1.1

1. **Self-invalidation on condition wording (`conv_27 t3`):** `"Route to DLQ after 3 failed retries."` matched `_FAIL` (`"failed"`) and immediately set `invalidations=[t3]`, `decision="withdrawn"`.
2. **Global `uncertain=True` contagion (`conv_01 t2`):** Turn 3 (`"Makes sense, though only for anonymous storefront requests."`) had no exact lexical match with `"Use caching to avoid delays on repeated catalog lookups."`, so `writer.py:183` poisoned the live claim with `uncertain=True`, blocking admission even though delayed CI evidence arrived cleanly at turn 10.
3. **Cross-thread evidence attachment onto negative policies:**
   - `conv_20 t1`: `"TLS verify check passed."` (turn 3) attached to `"Never disable TLS certificate verification..."` instead of the missed positive fix at turn 2 (CA bundle import).
   - `conv_40 t1`: `"Reproducible release build passed."` (turn 4) attached to `"Never use pip install --no-deps..."` via the shared token `"release"`, instead of the missed `uv.lock` fix at turn 3.
4. **Spurious scope leakage (`conv_26 t1`):** `"Do not drop rare category labels during training preprocessing."` acquired `scope=['count is 1']` from turn 3 (`"No, keep all labels even if count is 1."`).
5. **Wrong condition capture (`conv_11 t2`):** Captured `"rendering thousands of rows"` (the `"when"` clause) instead of `"exceeds 500 rows"` from turn 3.
6. **Zero-recall domains (`0%` admitted):** `embedded_iot` (`0/5`), `frontend` (`0/7`), `mobile` (`0/6`), `scientific_computing` (`0/5`) — driven by missing action verbs (`debounce`, `enforce`, `downsample`, `pre-allocate`, `promote`, `export`, `capped`, `enabling`, `moved` with pronoun), exact-token-only evidence linking (`virtual` vs `virtualization`), and `associate()` ambiguity failures.

### V1.1 Recall Breakdown by Phenomenon Tag

| Tag | Active Gold | Extracted Recall | Admitted Recall |
|---|---:|---:|---:|
| `pos_with_neg_lang` | 22 | 14 (`63.6%`) | 8 (`36.4%`) |
| `untrusted_memory` | 7 | 4 (`57.1%`) | 4 (`57.1%`)* |
| `negative_instruction` | 25 | 14 (`56.0%`) | 7 (`28.0%`) |
| `user_policy` | 15 | 6 (`40.0%`) | 6 (`40.0%`) |
| `delayed_evidence` | 70 | 28 (`40.0%`) | 10 (`14.3%`) |
| `ambiguous_ref` | 11 | 4 (`36.4%`) | 1 (`9.1%`) |
| `paraphrase` | 36 | 13 (`36.1%`) | 5 (`13.9%`) |
| `implicit_constraint` | 26 | 9 (`34.6%`) | 2 (`7.7%`) |
| `unsupported` | 9 | 3 (`33.3%`) | 1 (`11.1%`)* |
| `retraction` | 10 | 3 (`30.0%`) | 1 (`10.0%`) |
| `correction` | 17 | 4 (`23.5%`) | 2 (`11.8%`) |
| `interleaved` | 16 | 3 (`18.8%`) | 1 (`6.2%`) |

*\*Note: `untrusted_memory` and `unsupported` tag counts include valid co-occurring claims (e.g., user policies in the same conversation); manual audit verified `0` untrusted `role="memory"` admissions and `0` unsupported observation admissions.*

---

## 5. Reproduction & Artifacts

All files live under `audit/writer_v11/` on branch `audit/writer-v11-01`:
- `build_dataset.py`, `dataset_v1.json`, `gold_v1.json`, `freeze.json` (frozen at `b835290`)
- `evaluate.py`
- `results_summary.json`, `results_raw_v1.json`, `results_raw_v11.json`
- `WRITER_V11_AUDIT_REPORT.md` (this report)

```sh
python3 audit/writer_v11/evaluate.py
```

### Recommended Next Fixes (Do NOT tune against this frozen set)
1. **Clause-scoped polarity classification:** Restrict `_NEGATIVE` detection to the main imperative/action clause (before purposive/subordinate markers such as `to avoid`, `to prevent`, `so ... don't/never/cannot`).
2. **Do not treat `_FAIL` inside descriptive nouns/conditions (`"failed retries"`) as self-invalidation** of the same turn's action.
3. **Avoid global `uncertain=True` poisoning** of unrelated threads when a single utterance fails `associate()`.
4. **Do not attach tool verification to a negative `policy` by default** when an active engineering fix exists in the same conversation, or require explicit check semantics.
5. **Re-evaluate on a fresh held-out set** after making general fixes (do not optimize regex lists against `dataset_v1.json`).
