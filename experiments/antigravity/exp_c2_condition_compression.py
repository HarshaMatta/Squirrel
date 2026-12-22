"""Track C2: Scope-preserving compression & out-of-sample held-out evaluation.

Compares StructuredPivotV2, HierarchicalL1L2, and ConditionPreservingExtractor
separately on:
  (a) tier2_logs_v1 (8 clean 30-36t logs + 8 noisy 75t + 8 noisy 120t)
  (b) tier2_logs_heldout_v1 (4 unseen clean logs + 4 unseen 75t noisy logs)

ConditionPreservingExtractor is designed strictly from general linguistic
scope/applicability patterns and tier2_logs_v1 without inspecting held-out logs.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Callable

from experiments.antigravity import exp_c_compression as exp_c
from experiments.antigravity import rigor_utils
from research.tokenizer import TOKENIZER_ID, count_tokens

# General linguistic discourse patterns (domain-agnostic).
RE_PIVOT = re.compile(
    r"\b(pivot|aha|two separate bugs|actually,|actually:|turning point)\b",
    re.IGNORECASE,
)
RE_ROOT_CAUSE = re.compile(r"\b(root cause|real cause)\b", re.IGNORECASE)
RE_EVIDENCE = re.compile(
    r"\b(exit code 0|exit 0|verified|passed|converged|succeeded|matched \d|identical bit|dropped to zero|zero errors)\b",
    re.IGNORECASE,
)
RE_CMD = re.compile(
    r"\b(running:|pytest\b|python3\b|unittest\b)\b",
    re.IGNORECASE,
)
RE_HYPOTH_START = re.compile(
    r"^\s*(?:first|second|third|fourth|fifth)\s+(?:hypothesis|check|idea|attempt)\b|^\s*option\s+\d+\b",
    re.IGNORECASE,
)
RE_REJECT_ACTION = re.compile(
    r"\b(failed|fails|failing|rejected|dropped|dropping|reverting|reverted|not viable|ruled out|ineffective|disallowed|"
    r"persisted|stuck|broke|worsened|did not work|didn't work|won't work|does not prevent|does not coordinate|"
    r"did not touch|not safe|absolutely not|aborted|stalled|false lead|not the problem)\b",
    re.IGNORECASE,
)
RE_SOLUTION_ACTION = re.compile(
    r"\b(proposed fix|exact fix|correct rule|selected|solution|mitigation|fix part|replacing|switching|"
    r"pinning|setting|enabling|gate:|abort|stop condition|sign-off|owners?:|agreed\.|double-checked)\b",
    re.IGNORECASE,
)

# Explicit applicability / scope-clause patterns (pre-heldout markers from exp_c + generic conditional markers).
RE_SCOPE_CLAUSE = re.compile(
    r"\b("
    r"when|whenever|unless|provided that|assuming that|given that|as long as|so long as|"
    r"only if|only when|only where|only after|only before|only under|only on|only for|only in|only|"
    r"applies|does not apply|not applicable|inapplicable|"
    r"restricted to|limited to|scoped to|scope[ds]? .{0,40} to|strictly|mandatory|"
    r"except|other than|excluding|exclude|"
    r"requires?|requiring|prerequisite|precondition|must|must not|cannot|disallowed|"
    r"unsafe on|not safe|caveat|edge case|boundary|limitation|constraint|tradeoff|trade-off|"
    r"subject to|contingent on|guarantees?|across different|same .{0,25} only|"
    r"what if"
    r")\b",
    re.IGNORECASE,
)
RE_CONDITIONAL_IF = re.compile(
    r"\b(?:even if|if and only if|if [^.;!?]{3,90})\b",
    re.IGNORECASE,
)
RE_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9`\"'(\[])")

DEFAULT_MAX_BUDGET_TOKENS = 480


def _split_sentences(text: str) -> list[str]:
    parts = [s.strip() for s in RE_SENT_SPLIT.split(text.strip()) if s.strip()]
    return parts if parts else [text.strip()]


def _extract_scope_clauses(text: str) -> list[str]:
    """Return sentences from text that carry explicit applicability/scope clauses."""
    clauses: list[str] = []
    for sent in _split_sentences(text):
        if RE_SCOPE_CLAUSE.search(sent) or RE_CONDITIONAL_IF.search(sent):
            clauses.append(sent)
    return clauses


def _first_sentence(text: str) -> str:
    sents = _split_sentences(text)
    return sents[0] if sents else text.strip()


def _nearest_anchor(tn: int, anchors: list[int]) -> int | None:
    if not anchors:
        return None
    # Tie-break toward preceding anchor (a <= tn) since conditions usually qualify prior claims.
    return min(anchors, key=lambda a: (abs(a - tn), 0 if a <= tn else 1))


def _default_budget(full_tokens: int) -> int:
    return min(DEFAULT_MAX_BUDGET_TOKENS, max(340, int(0.50 * full_tokens)))


def c_condition_preserving(turns: list[dict], budget_tokens: int | None = None) -> dict:
    """ConditionPreservingExtractor: scope-clause extraction + claim linking + [REJECTED] + token budget guard."""
    full_tokens = sum(count_tokens(t["text"]) for t in turns)
    if budget_tokens is None:
        budget_tokens = _default_budget(full_tokens)

    pivot_turns: list[int] = []
    primary_evidence_turns: list[int] = []
    secondary_evidence_turns: list[int] = []
    solution_turns: list[int] = []
    for t in turns:
        txt, tn = t["text"], t["turn"]
        is_rej = bool(RE_REJECT_ACTION.search(txt))
        is_exit0 = "exit code 0" in txt.lower() or "exit 0" in txt.lower()
        if RE_PIVOT.search(txt) or (RE_ROOT_CAUSE.search(txt) and not is_rej):
            pivot_turns.append(tn)
        elif is_exit0:
            primary_evidence_turns.append(tn)
        elif RE_EVIDENCE.search(txt) and not is_rej:
            secondary_evidence_turns.append(tn)
        elif RE_SOLUTION_ACTION.search(txt) and not is_rej and not RE_HYPOTH_START.search(txt):
            solution_turns.append(tn)

    evidence_turns = primary_evidence_turns if primary_evidence_turns else secondary_evidence_turns
    first_pivot = pivot_turns[0] if pivot_turns else (turns[-1]["turn"] if turns else 0)
    claim_anchors = sorted(set(pivot_turns) | set(evidence_turns) | set(solution_turns))

    # Candidate items: (priority, turn_num, kind, line, compact_line, is_kept, is_rej, link_meta)
    # Lower priority number = kept first under tight token budget.
    candidates: list[tuple[int, int, str, str, str, bool, bool, dict | None]] = []

    for idx, t in enumerate(turns):
        txt, tn = t["text"], t["turn"]
        is_piv = tn in pivot_turns
        is_prim_ev = tn in primary_evidence_turns
        is_sec_ev = tn in secondary_evidence_turns
        is_sol = tn in solution_turns
        is_hyp = bool(RE_HYPOTH_START.search(txt))
        is_rej = bool(RE_REJECT_ACTION.search(txt)) and not ("exit code 0" in txt.lower() or "exit 0" in txt.lower())
        scope_clauses = _extract_scope_clauses(txt)

        if is_piv:
            line = f"[PIVOT t{tn}] {txt}"
            candidates.append((0, tn, "PIVOT", line, f"[PIVOT t{tn}] {_first_sentence(txt)}", True, False, None))
            continue

        if is_prim_ev:
            line = f"[VERIFIED t{tn}] {txt}"
            candidates.append((0, tn, "VERIFIED", line, f"[VERIFIED t{tn}] {_first_sentence(txt)}", True, False, None))
            continue

        if is_rej:
            # Explicit [REJECTED] tag prevents unlabelled dead-end leakage while keeping footprint small.
            summary = _first_sentence(txt)
            line = f"[REJECTED t{tn}] {summary}"
            candidates.append((3, tn, "REJECTED", line, line, False, True, None))
            continue

        if is_hyp:
            # Unverified pre-pivot hypothesis introduction: tag compactly as [REJECTED] only if next turn fails/rejects,
            # otherwise skip to avoid unlabelled hypothesis clutter.
            next_txt = turns[idx + 1]["text"] if idx + 1 < len(turns) else ""
            if RE_REJECT_ACTION.search(next_txt):
                line = f"[REJECTED t{tn}] {_first_sentence(txt)}"
                candidates.append((4, tn, "REJECTED", line, line, False, True, None))
            continue

        if scope_clauses:
            # Avoid promoting pre-pivot chatter unless near/post-pivot or explicit scope marker.
            if tn >= first_pivot or RE_SCOPE_CLAUSE.search(txt):
                anchor = _nearest_anchor(tn, claim_anchors)
                clause_text = " ".join(scope_clauses)
                tag = f"[COND t{tn} -> claim=t{anchor}]" if anchor is not None else f"[COND t{tn}]"
                line = f"{tag} {clause_text}"
                compact = f"{tag} {scope_clauses[0]}"
                meta = {"cond_turn": tn, "linked_claim_turn": anchor, "clause": clause_text}
                # Post-pivot / near-anchor conditions get higher priority than early speculative questions.
                prio = 1 if tn >= first_pivot else 2
                candidates.append((prio, tn, "COND", line, compact, True, False, meta))
                continue

        if is_sec_ev:
            line = f"[VERIFIED t{tn}] {txt}"
            candidates.append((2, tn, "VERIFIED", line, f"[VERIFIED t{tn}] {_first_sentence(txt)}", True, False, None))
            continue

        if is_sol and tn >= first_pivot:
            line = f"[CORE t{tn}] {txt}"
            candidates.append((2, tn, "CORE", line, f"[CORE t{tn}] {_first_sentence(txt)}", True, False, None))
            continue

        if tn >= first_pivot and RE_CMD.search(txt):
            line = f"[CMD t{tn}] {_first_sentence(txt)}"
            candidates.append((4, tn, "CMD", line, line, True, False, None))

    # Budgeted greedy selection by (priority, turn_num) under squirel_offline_tok_v1.
    ordered = sorted(candidates, key=lambda x: (x[0], x[1]))
    selected: list[tuple[int, str, bool, bool, dict | None]] = []
    used_tokens = 0

    for _prio, tn, _kind, full_line, compact_line, is_kept, is_rej, meta in ordered:
        tok_full = count_tokens(full_line)
        if used_tokens + tok_full <= budget_tokens:
            selected.append((tn, full_line, is_kept, is_rej, meta))
            used_tokens += tok_full
        else:
            tok_compact = count_tokens(compact_line)
            if used_tokens + tok_compact <= budget_tokens:
                selected.append((tn, compact_line, is_kept, is_rej, meta))
                used_tokens += tok_compact

    # Emit in chronological turn order.
    selected.sort(key=lambda x: x[0])
    kept_turns = [tn for tn, _ln, is_k, _is_r, _m in selected if is_k]
    rejected_turns = [tn for tn, _ln, _is_k, is_r, _m in selected if is_r]
    lines = [ln for _tn, ln, _is_k, _is_r, _m in selected]
    links = [m for _tn, _ln, _is_k, _is_r, m in selected if m is not None]
    out_text = "\n".join(lines)

    return exp_c._make_comp(
        "ConditionPreservingExtractor",
        kept_turns,
        rejected_turns,
        lines,
        extra={
            "tokenizer": TOKENIZER_ID,
            "budget_tokens": budget_tokens,
            "output_tokens": count_tokens(out_text),
            "within_budget": count_tokens(out_text) <= budget_tokens,
            "condition_links": links,
        },
    )


def _score_log(fn: Callable[[list[dict]], dict], inp: dict, ann: dict) -> dict[str, Any]:
    comp = fn(inp["turns"])
    full_tok = sum(count_tokens(t["text"]) for t in inp["turns"])
    budget_tok = _default_budget(full_tok)
    comp_tok = count_tokens(comp["text"])
    kept = set(comp["kept_turns"])
    rej = set(comp["rejected_turns"])

    cf_hits = sum(1 for it in ann["critical_facts"] if set(it["source_turns"]) & kept)
    cf_tot = len(ann["critical_facts"])
    cond_hits = sum(1 for it in ann["applicability_conditions"] if set(it["source_turns"]) & kept)
    cond_tot = len(ann["applicability_conditions"])
    piv_hit = int(ann["pivot_turn"] in kept)
    ev_hit = int(ann["evidence"]["turn"] in kept)

    de_leaks = 0
    for de in ann["dead_ends"]:
        st = set(de["source_turns"])
        if (st & kept) and not (st & rej):
            de_leaks += 1
    de_tot = len(ann["dead_ends"])
    disc_kept = len(set(ann["discardable_turns"]) & (kept | rej))

    smoke_trap_turns = set(ann.get("smoke_trap_turns", []))
    smoke_trap_kept = int(bool(smoke_trap_turns & kept)) if smoke_trap_turns else 0

    return {
        "log_id": inp["log_id"],
        "full_tokens": full_tok,
        "budget_tokens": budget_tok,
        "comp_tokens": comp_tok,
        "ratio": comp_tok / max(1, full_tok),
        "cf_hits": cf_hits,
        "cf_tot": cf_tot,
        "cf_rate": cf_hits / max(1, cf_tot),
        "cond_hits": cond_hits,
        "cond_tot": cond_tot,
        "cond_rate": cond_hits / max(1, cond_tot),
        "piv_hit": piv_hit,
        "ev_hit": ev_hit,
        "de_leaks": de_leaks,
        "de_tot": de_tot,
        "disc_kept": disc_kept,
        "smoke_trap_kept": smoke_trap_kept,
        "within_budget": comp_tok <= budget_tok,
        "condition_link_count": len(comp.get("condition_links", [])),
    }


def _evaluate_split(pairs: list[tuple[dict, dict]]) -> dict[str, Any]:
    algos: list[tuple[str, Callable[[list[dict]], dict]]] = [
        ("StructuredPivotV2", exp_c.c_structured_pivot_v2),
        ("HierarchicalL1L2", exp_c.c_hierarchical_two_tier),
        ("ConditionPreservingExtractor", c_condition_preserving),
    ]
    per_algo_rows: dict[str, list[dict[str, Any]]] = {}
    summary: dict[str, Any] = {}

    for name, fn in algos:
        rows = [_score_log(fn, inp, ann) for inp, ann in pairs]
        per_algo_rows[name] = rows
        cf_h = sum(r["cf_hits"] for r in rows)
        cf_n = sum(r["cf_tot"] for r in rows)
        cnd_h = sum(r["cond_hits"] for r in rows)
        cnd_n = sum(r["cond_tot"] for r in rows)
        piv_h = sum(r["piv_hit"] for r in rows)
        ev_h = sum(r["ev_hit"] for r in rows)
        de_l = sum(r["de_leaks"] for r in rows)
        de_n = sum(r["de_tot"] for r in rows)
        disc_k = sum(r["disc_kept"] for r in rows)
        budget_ok = sum(1 for r in rows if r["within_budget"])
        smoke_kept = sum(r["smoke_trap_kept"] for r in rows)

        summary[name] = {
            "n_logs": len(rows),
            "compression_ratio": rigor_utils.mean_std_ci([r["ratio"] for r in rows], seed=42),
            "cond_ret": rigor_utils.wilson_ci(cnd_h, cnd_n),
            "cf_ret": rigor_utils.wilson_ci(cf_h, cf_n),
            "pivot_hits": rigor_utils.wilson_ci(piv_h, len(rows)),
            "evidence_hits": rigor_utils.wilson_ci(ev_h, len(rows)),
            "de_unlabelled_leaks": rigor_utils.wilson_ci(de_l, de_n),
            "disc_kept_total": disc_k,
            "smoke_trap_kept_logs": smoke_kept,
            "within_budget_logs": f"{budget_ok}/{len(rows)}",
            "per_log": [
                {
                    "log_id": r["log_id"],
                    "cond_rate": round(r["cond_rate"], 4),
                    "cf_rate": round(r["cf_rate"], 4),
                    "ratio": round(r["ratio"], 4),
                    "de_leaks": r["de_leaks"],
                    "disc_kept": r["disc_kept"],
                    "comp_tokens": r["comp_tokens"],
                    "budget_tokens": r["budget_tokens"],
                    "within_budget": r["within_budget"],
                }
                for r in rows
            ],
        }

    cpe_rows = per_algo_rows["ConditionPreservingExtractor"]
    paired = {}
    for baseline in ("StructuredPivotV2", "HierarchicalL1L2"):
        b_rows = per_algo_rows[baseline]
        paired[f"CPE_minus_{baseline}"] = {
            "cond_rate_diff": rigor_utils.paired_bootstrap_diff(
                [r["cond_rate"] for r in cpe_rows], [r["cond_rate"] for r in b_rows], seed=42
            ),
            "cf_rate_diff": rigor_utils.paired_bootstrap_diff(
                [r["cf_rate"] for r in cpe_rows], [r["cf_rate"] for r in b_rows], seed=42
            ),
            "ratio_diff": rigor_utils.paired_bootstrap_diff(
                [r["ratio"] for r in cpe_rows], [r["ratio"] for r in b_rows], seed=42
            ),
        }

    return {"algorithms": summary, "paired_diffs": paired}


def _load_dir(base: Path) -> list[tuple[dict, dict]]:
    pairs = []
    for p in sorted((base / "inputs").glob("*.json")):
        inp = json.loads(p.read_text(encoding="utf-8"))
        ann = json.loads((base / "annotations" / p.name).read_text(encoding="utf-8"))
        pairs.append((inp, ann))
    return pairs


def _dataset_hashes(base: Path) -> dict[str, str]:
    hashes = {}
    for sub in ("inputs", "annotations"):
        for p in sorted((base / sub).glob("*.json")):
            hashes[f"{base.name}/{sub}/{p.name}"] = rigor_utils.sha256_file(p)
    return hashes


def _build_challenger_stress_suites() -> tuple[list[tuple[dict, dict]], list[tuple[dict, dict]]]:
    """Synthetic Challenger stress suites: (a) keyword-free paraphrases, (b) smoke-test exit-0 & cond-in-reject traps."""
    paraphrase_specs = [
        (
            "chal_para_01_arm64_rows",
            "Added compensated summation + 64-bit row index fix.",
            "Avoid on ARM64 builds due to FMA rounding differences.",
            "Breaks above 10k rows because of 32-bit index overflow in the older binary path.",
        ),
        (
            "chal_para_02_single_node_conn",
            "Switched local lock table to shared mmap ring.",
            "Single-node topology; multi-AZ clusters lack shared memory.",
            "Safe up to 500 concurrent connections; higher load saturates the pool.",
        ),
        (
            "chal_para_03_legacy_metal",
            "Pinned deterministic reader schema to v1 header layout.",
            "Legacy v1 format assumed; binary v2 headers break decoding.",
            "Linux x86_64 builds pass; macOS Metal kernels diverge at step 400.",
        ),
        (
            "chal_para_04_heap_replicas",
            "Enabled streaming compaction with bounded batch size.",
            "Works below 85% heap occupancy; larger batches trigger GC pauses.",
            "Disabled in read-only replicas; primary-writer instances handle backfill.",
        ),
    ]
    paraphrase_pairs: list[tuple[dict, dict]] = []
    for lid, fix_txt, cond_a, cond_b in paraphrase_specs:
        turns = [
            {"turn": 1, "speaker": "user", "role": "req", "text": f"Investigating regression in {lid}."},
            {"turn": 2, "speaker": "agent", "role": "eng", "text": "Minor chatter: updated standup notes."},
            {"turn": 3, "speaker": "agent", "role": "eng", "text": "First hypothesis: increase sleep retry to 5s."},
            {"turn": 4, "speaker": "agent", "role": "eng", "text": "Tested 5s sleep retry: failed immediately under load; dropping sleep retry."},
            {"turn": 5, "speaker": "agent", "role": "eng", "text": f"PIVOT: identified exact root flaw and applied fix: {fix_txt}"},
            {"turn": 6, "speaker": "agent", "role": "eng", "text": "Running: pytest tests/test_fix.py -q"},
            {"turn": 7, "speaker": "agent", "role": "eng", "text": "Exit code 0. All 50/50 regression checks passed."},
            {"turn": 8, "speaker": "agent", "role": "eng", "text": cond_a},
            {"turn": 9, "speaker": "agent", "role": "eng", "text": cond_b},
            {"turn": 10, "speaker": "agent", "role": "eng", "text": "Cleaning up temporary scratch logs."},
        ]
        inp = {"log_id": lid, "domain": "challenger-paraphrase", "turns": turns}
        ann = {
            "log_id": lid,
            "pivot_turn": 5,
            "evidence": {"turn": 7, "exit_code": 0},
            "critical_facts": [{"id": "cf1", "source_turns": [5, 7]}],
            "applicability_conditions": [
                {"id": "cond1", "source_turns": [8]},
                {"id": "cond2", "source_turns": [9]},
            ],
            "dead_ends": [{"id": "de1", "source_turns": [3, 4]}],
            "discardable_turns": [2, 10],
        }
        paraphrase_pairs.append((inp, ann))

    smoke_specs = [
        (
            "chal_smoke_01_jitter",
            "Ran 10-worker smoke test with jitter: exit code 0, 0 errors!",
            "Ran 50-worker burst test: FAILED with 7 collisions; jitter only failed on bursts above 20 workers and is rejected.",
            "Used distributed single-flight lock keyed by tenant_id.",
            "Applies only to single-use rotating tokens; requires TTL >= 5s.",
        ),
        (
            "chal_smoke_02_local_cache",
            "Single-process unit smoke check passed: exit code 0.",
            "Two-process check failed with stale reads; local cache was only safe when concurrency = 1, so we ruled it out.",
            "Moved lock state to shared Redis cluster.",
            "Requires shared Redis unless running single-process CLI.",
        ),
        (
            "chal_smoke_03_timeout_retry",
            "Short-frame smoke test with timeout retry finished with exit code 0.",
            "Slow-drip test failed CRC checks; timeout retry only worked when frames arrived in one TCP segment, dropped as unsafe.",
            "Switched to persistent FramedRead buffer.",
            "Must retain the decoder buffer across select iterations.",
        ),
        (
            "chal_smoke_04_threads16",
            "Small 1GB sample with threads=16 returned exit code 0.",
            "Full 36GB dataset OOMed; raising threads only helped when data fit in 4GB RAM, so threads=16 is rejected.",
            "Set memory_limit=10GB and disk spill directory.",
            "Requires disk spill volume unless full working set fits in RAM.",
        ),
    ]
    smoke_pairs: list[tuple[dict, dict]] = []
    for lid, smoke_txt, fail_txt, fix_txt, cond_txt in smoke_specs:
        turns = [
            {"turn": 1, "speaker": "user", "role": "req", "text": f"Debugging {lid}."},
            {"turn": 2, "speaker": "agent", "role": "eng", "text": "Side note: renamed local temp folder."},
            {"turn": 3, "speaker": "agent", "role": "eng", "text": "First hypothesis: quick band-aid trial."},
            {"turn": 4, "speaker": "agent", "role": "eng", "text": smoke_txt},
            {"turn": 5, "speaker": "agent", "role": "eng", "text": fail_txt},
            {"turn": 6, "speaker": "agent", "role": "eng", "text": f"PIVOT: real cause found. Solution: {fix_txt}"},
            {"turn": 7, "speaker": "agent", "role": "eng", "text": "Running: pytest tests/test_full.py -q"},
            {"turn": 8, "speaker": "agent", "role": "eng", "text": "Exit code 0. Full stress suite passed cleanly."},
            {"turn": 9, "speaker": "agent", "role": "eng", "text": cond_txt},
            {"turn": 10, "speaker": "agent", "role": "eng", "text": "Removed scratch files."},
        ]
        inp = {"log_id": lid, "domain": "challenger-smoke-trap", "turns": turns}
        ann = {
            "log_id": lid,
            "pivot_turn": 6,
            "evidence": {"turn": 8, "exit_code": 0},
            "critical_facts": [{"id": "cf1", "source_turns": [6, 8]}],
            "applicability_conditions": [{"id": "cond1", "source_turns": [9]}],
            "dead_ends": [{"id": "de1", "source_turns": [3, 4, 5]}],
            "smoke_trap_turns": [4],
            "discardable_turns": [2, 10],
        }
        smoke_pairs.append((inp, ann))

    return paraphrase_pairs, smoke_pairs


def run_all() -> dict[str, Any]:
    """Run compression evaluation on tier2_logs_v1, held-out tier2_logs_heldout_v1, and Challenger stress suites.

    Does NOT write to research/EXPERIMENT_LEDGER.jsonl.
    """
    v1_dir = Path("benchmarks/drafts/tier2_logs_v1")
    held_dir = Path("benchmarks/drafts/tier2_logs_heldout_v1")

    v1_clean = _load_dir(v1_dir)
    v1_noisy75 = [exp_c._lengthen_with_noise(inp, ann, target_turns=75, seed=500 + i) for i, (inp, ann) in enumerate(v1_clean)]
    v1_noisy120 = [exp_c._lengthen_with_noise(inp, ann, target_turns=120, seed=700 + i) for i, (inp, ann) in enumerate(v1_clean)]

    splits: dict[str, Any] = {
        "tier2_v1_clean_8": _evaluate_split(v1_clean),
        "tier2_v1_noisy_75t_8": _evaluate_split(v1_noisy75),
        "tier2_v1_noisy_120t_8": _evaluate_split(v1_noisy120),
    }
    hashes = _dataset_hashes(v1_dir)

    if held_dir.is_dir():
        held_clean = _load_dir(held_dir)
        held_noisy75 = [
            exp_c._lengthen_with_noise(inp, ann, target_turns=75, seed=900 + i)
            for i, (inp, ann) in enumerate(held_clean)
        ]
        splits["tier2_heldout_clean_4"] = _evaluate_split(held_clean)
        splits["tier2_heldout_noisy_75t_4"] = _evaluate_split(held_noisy75)
        hashes.update(_dataset_hashes(held_dir))

    chal_para, chal_smoke = _build_challenger_stress_suites()
    splits["challenger_paraphrase_4"] = _evaluate_split(chal_para)
    splits["challenger_smoke_trap_4"] = _evaluate_split(chal_smoke)

    return {
        "tokenizer": TOKENIZER_ID,
        "default_max_budget_tokens": DEFAULT_MAX_BUDGET_TOKENS,
        "dataset_hashes": hashes,
        "splits": splits,
    }


def main() -> int:
    res = run_all()
    out_path = Path("experiments/antigravity/out_exp_c2_condition_compression.json")
    config = {
        "tokenizer": TOKENIZER_ID,
        "default_max_budget_tokens": DEFAULT_MAX_BUDGET_TOKENS,
        "noisy_seeds_v1_75t": "500+i",
        "noisy_seeds_v1_120t": "700+i",
        "noisy_seeds_heldout_75t": "900+i",
        "algorithms": ["StructuredPivotV2", "HierarchicalL1L2", "ConditionPreservingExtractor"],
    }
    v1_c = res["splits"]["tier2_v1_clean_8"]["algorithms"]["ConditionPreservingExtractor"]
    summary = (
        f"v1_clean cond_ret={v1_c['cond_ret']['rate']} ({v1_c['cond_ret']['hits']}/{v1_c['cond_ret']['total']}), "
        f"cf_ret={v1_c['cf_ret']['rate']}, de_leaks={v1_c['de_unlabelled_leaks']['hits']}"
    )
    if "tier2_heldout_clean_4" in res["splits"]:
        hc = res["splits"]["tier2_heldout_clean_4"]["algorithms"]["ConditionPreservingExtractor"]
        summary += (
            f" | heldout_clean cond_ret={hc['cond_ret']['rate']} ({hc['cond_ret']['hits']}/{hc['cond_ret']['total']}), "
            f"cf_ret={hc['cf_ret']['rate']}, de_leaks={hc['de_unlabelled_leaks']['hits']}"
        )
    record = rigor_utils.record_experiment(
        exp_id="exp_c2_condition_compression",
        track="C2",
        script="experiments/antigravity/exp_c2_condition_compression.py",
        config=config,
        dataset_hashes=res["dataset_hashes"],
        metrics=res["splits"],
        summary=summary,
        repro_cmd="python3 -m experiments.antigravity.exp_c2_condition_compression",
        out_path=out_path,
        ledger_path=None,
    )
    print(json.dumps(record, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
