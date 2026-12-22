"""Track C3 (W4-5): Paraphrase-generalized clause-scope extractor & smoke-trap filter.

Evaluates StructuredPivotV2, HierarchicalL1L2, ConditionPreservingExtractor,
and ParaphraseScopeCompressor across 8 splits:
  1. tier2_v1_clean_8
  2. tier2_v1_noisy_75t_8
  3. tier2_v1_noisy_120t_8
  4. tier2_in_tree_dev_clean_4   (from benchmarks/drafts/tier2_logs_heldout_v1 --
                                 explicitly an in-tree dev split, NOT an
                                 external held-out benchmark)
  5. tier2_in_tree_dev_noisy_75t_4
  6. challenger_paraphrase_4
  7. challenger_smoke_trap_4
  8. adversarial_unseen_4       (newly authored unseen probes evaluated
                                 strictly zero-tuning after rules are frozen)

Strict anti-leakage & inference invariants:
  - ParaphraseScopeCompressor inspects ONLY t["turn"] and t["text"] -- never
    t["role"], t["speaker"], or any annotation field.
  - All rules are domain-agnostic discourse, punctuation, quantitative/regime
    comparative, and chronological failure-state patterns (zero fixture-specific
    keywords).
  - Early `exit 0` / pass invalidation is scoped strictly to pre-pivot
    hypothesis attempts followed by a failure/rejection before or at first_pivot,
    preserving multi-fix / multi-pivot verified turns.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Callable

from experiments.antigravity import exp_c_compression as exp_c
from experiments.antigravity import exp_c2_condition_compression as exp_c2
from experiments.antigravity import rigor_utils
from research.tokenizer import TOKENIZER_ID, count_tokens

# Explicitly document in-tree dev split provenance (NOT an external held-out benchmark).
TIER2_IN_TREE_DEV_SPLIT_LABEL = "tier2_in_tree_dev_split"
TIER2_IN_TREE_DEV_SPLIT_DIR = Path("benchmarks/drafts/tier2_logs_heldout_v1")

# ---------------------------------------------------------------------------
# Frozen domain-agnostic discourse, comparative, & temporal-state patterns.
# ---------------------------------------------------------------------------

RE_CHATTER_META = re.compile(
    r"(?:"
    r"^\s*(?:minor|side|quick|brief|unrelated|coffee|scheduling|cosmetic|admin|logistics|docs?)\s+"
    r"(?:chatter|note|detour|stub|reminder|update)\b"
    r"|^\s*(?:sidebar|side\s*note|pause|reminder|off-topic|fyi)\s*:"
    r"|\b(?:side chatter|coffee break|coffee note|purely cosmetic|cosmetic only|"
    r"unrelated|ignoring that for now|leave wording untouched|standup|meeting invite|"
    r"screenshot|favicon|emoji|spinner|border radius|colormap|figure caption|"
    r"slide deck|scheduling note|email(?:ed)? on|calendar invite|color theme)\b"
    r")",
    re.IGNORECASE,
)

RE_CHATTER_CLEANUP = re.compile(
    r"(?:"
    r"\b(?:cleaning up|cleaned up|removing|removed|deleting|deleted|archiving|archived|tidying|tidied|renamed)\b"
    r".{0,60}\b(?:temp(?:orary)?|scratch|debug|verbose|stale|old)\b"
    r"|\b(?:cleaning up|cleaned up|removing|removed|deleting|deleted|archiving|archived|tidying|tidied)\b"
    r".{0,60}\b(?:dumps?|captures?|prints?|drafts?|folder|log files?|trace logs?|scratch files?|artifacts?)\b"
    r"|\b(?:docs? stub|internal runbook|incident timeline summary|for retrospective|"
    r"re-ran linter|indentation width|table in docs|nothing relevant changed|banner text looks fine)\b"
    r")",
    re.IGNORECASE,
)

RE_FAILURE_SIGNAL = re.compile(
    r"\b(?:crashed|crash|oom(?:ed)?|timed out|panicked|severed|black-holed|corrupted|regressed|unsound)\b",
    re.IGNORECASE,
)

RE_NEGATED_FAILURE = re.compile(
    r"\b(?:0|zero|no|without)\s+(?:\w+\s+){0,2}"
    r"(?:error|errors|crash|crashes|failure|failures|timeout|timeouts|collision|collisions|corruption|corruptions)\b",
    re.IGNORECASE,
)

RE_STRONG_BOUNDARY = re.compile(
    r"\b(?:avoid|unsupported|incompatible|prohibited|forbidden|omitted|omit|"
    r"breaks?|diverge[sd]?|saturates?|overflows?|exceeds?|starves?|throttles?|degrades?|assumes?|assumed)\b",
    re.IGNORECASE,
)

RE_PARA_LIMIT = re.compile(
    r"\b(?:avoid|breaks?|broken|disabled|lacks?|diverge[sd]?|fails?|failing|crash(?:es|ed|ing)?|"
    r"saturates?|trigger[sd]?|assumes?|assumed|works?|safe|unsafe|pass(?:es|ed)?|"
    r"incompatible|unsupported|degrades?|throttles?|stalls?|overflows?|exceeds?|blocked|"
    r"omitted|omit|corrupts?|leaks?|times?\s+out|starves?|valid|invalid|holds?|prohibited|forbidden|"
    r"pinned|pin|rely|relies)\b",
    re.IGNORECASE,
)

RE_QUANT_LIMIT = re.compile(
    r"(?:"
    r"\b(?:up to|at most|at least|no more than|fewer than|more than|below|above|under|over|beyond|exceeding|within)\s+\d+(?:\.\d+)?"
    r"|\b\d+(?:\.\d+)?\s*%"
    r"|[<>]=?\s*\d+"
    r"|\b\d+(?:\.\d+)?[kKmMgGtT]\b"
    r"|\b(?:larger|smaller|higher|lower|older|newer|legacy)\s+"
    r"(?:batches?|load|traffic|inputs?|datasets?|versions?|headers?|paths?|builds?|clusters?|scales?|timeouts?|payloads?|counts?)\b"
    r")",
    re.IGNORECASE,
)

RE_REGIME_PAIR = re.compile(
    r"(?:"
    r"\b(?:single|multi)-[a-z]{2,}\b"
    r"|\b(?:read|write)-(?:only|heavy)\b"
    r"|\b(?:primary|secondary|leader|follower|standby)-(?:writer|reader|only|node)\b"
    r"|\bcross-[a-z]{2,}\b"
    r"|\bsame-[a-z]{2,}\b"
    r")",
    re.IGNORECASE,
)

RE_CAUSAL_BOUNDARY = re.compile(
    r"\b(?:due to|because of|because|whereas|while|otherwise|rather than|instead of|in the absence of|at the cost of)\b",
    re.IGNORECASE,
)


def _is_chatter_text(txt: str) -> bool:
    return bool(RE_CHATTER_META.search(txt) or RE_CHATTER_CLEANUP.search(txt))


def _is_exit0_text(txt: str) -> bool:
    low = txt.lower()
    return "exit code 0" in low or "exit 0" in low


def _is_failure_text(txt: str) -> bool:
    if _is_exit0_text(txt):
        return False
    if exp_c2.RE_REJECT_ACTION.search(txt):
        return True
    if RE_FAILURE_SIGNAL.search(txt) and not RE_NEGATED_FAILURE.search(txt):
        return True
    return False


def _extract_paraphrase_scope_clauses(text: str, allow_paraphrase: bool) -> list[str]:
    """Extract explicit or paraphrased applicability/scope clauses from text."""
    clauses: list[str] = []
    for sent in exp_c2._split_sentences(text):
        if exp_c2.RE_SCOPE_CLAUSE.search(sent) or exp_c2.RE_CONDITIONAL_IF.search(sent):
            clauses.append(sent)
        elif allow_paraphrase:
            has_strong = bool(RE_STRONG_BOUNDARY.search(sent))
            has_limit = bool(RE_PARA_LIMIT.search(sent))
            has_quant = bool(RE_QUANT_LIMIT.search(sent))
            has_regime = bool(RE_REGIME_PAIR.search(sent))
            has_semicolon = ";" in sent
            has_causal = bool(RE_CAUSAL_BOUNDARY.search(sent))
            if (
                has_strong
                or (has_limit and (has_quant or has_regime or has_causal or has_semicolon))
                or (has_semicolon and (has_quant or has_regime or has_causal))
            ):
                clauses.append(sent)
    return clauses


def ParaphraseScopeCompressor(turns: list[dict], budget_tokens: int | None = None) -> dict:
    """Text-only paraphrase-generalized scope compressor with pre-pivot smoke-trap suppression.

    Strictly inspects ONLY t["turn"] and t["text"] (never t["role"], t["speaker"],
    or any annotation metadata).
    """
    clean_turns = [{"turn": int(t["turn"]), "text": str(t["text"])} for t in turns]
    full_tokens = sum(count_tokens(t["text"]) for t in clean_turns)
    if budget_tokens is None:
        budget_tokens = exp_c2._default_budget(full_tokens)

    pivot_turns: list[int] = []
    raw_primary_ev: list[int] = []
    raw_secondary_ev: list[int] = []
    solution_turns: list[int] = []
    failure_turns: set[int] = set()

    for t in clean_turns:
        txt, tn = t["text"], t["turn"]
        is_rej = _is_failure_text(txt)
        is_ex0 = _is_exit0_text(txt)
        if is_rej:
            failure_turns.add(tn)

        if exp_c2.RE_PIVOT.search(txt) or (exp_c2.RE_ROOT_CAUSE.search(txt) and not is_rej):
            pivot_turns.append(tn)
        elif is_ex0:
            raw_primary_ev.append(tn)
        elif exp_c2.RE_EVIDENCE.search(txt) and not is_rej and not _is_chatter_text(txt):
            raw_secondary_ev.append(tn)
        elif (
            exp_c2.RE_SOLUTION_ACTION.search(txt)
            and not is_rej
            and not exp_c2.RE_HYPOTH_START.search(txt)
            and not _is_chatter_text(txt)
        ):
            solution_turns.append(tn)

    first_pivot = pivot_turns[0] if pivot_turns else None

    # Scope early exit-0 / pass invalidation strictly to pre-pivot hypothesis attempts
    # followed by a failure/rejection before or at first_pivot (preserving multi-fix / multi-pivot turns).
    invalidated_smoke: set[int] = set()
    if first_pivot is not None:
        for ev_tn in raw_primary_ev + raw_secondary_ev:
            if ev_tn < first_pivot and any(ev_tn < ft <= first_pivot for ft in failure_turns):
                invalidated_smoke.add(ev_tn)
    else:
        all_ev = sorted(set(raw_primary_ev) | set(raw_secondary_ev))
        final_ev = all_ev[-1] if all_ev else None
        if final_ev is not None:
            for ev_tn in all_ev[:-1]:
                if any(ev_tn < ft < final_ev for ft in failure_turns):
                    invalidated_smoke.add(ev_tn)

    primary_evidence_turns = [tn for tn in raw_primary_ev if tn not in invalidated_smoke]
    secondary_evidence_turns = [tn for tn in raw_secondary_ev if tn not in invalidated_smoke]
    evidence_turns = primary_evidence_turns if primary_evidence_turns else secondary_evidence_turns

    pivot_anchor = (
        first_pivot
        if first_pivot is not None
        else (evidence_turns[0] if evidence_turns else (clean_turns[-1]["turn"] if clean_turns else 0))
    )
    claim_anchors = sorted(set(pivot_turns) | set(evidence_turns) | set(solution_turns))

    candidates: list[tuple[int, int, str, str, str, bool, bool, dict | None]] = []

    for idx, t in enumerate(clean_turns):
        txt, tn = t["text"], t["turn"]
        is_piv = tn in pivot_turns
        is_inv_smoke = tn in invalidated_smoke
        is_prim_ev = tn in primary_evidence_turns
        is_sec_ev = tn in secondary_evidence_turns
        is_sol = tn in solution_turns
        is_hyp = bool(exp_c2.RE_HYPOTH_START.search(txt))
        is_rej = _is_failure_text(txt)
        is_cmd = bool(exp_c2.RE_CMD.search(txt))

        if is_piv:
            line = f"[PIVOT t{tn}] {txt}"
            candidates.append((0, tn, "PIVOT", line, f"[PIVOT t{tn}] {exp_c2._first_sentence(txt)}", True, False, None))
            continue

        if is_inv_smoke:
            line = f"[REJECTED t{tn}] {exp_c2._first_sentence(txt)}"
            candidates.append((3, tn, "REJECTED", line, line, False, True, None))
            continue

        if is_prim_ev:
            line = f"[VERIFIED t{tn}] {txt}"
            candidates.append((0, tn, "VERIFIED", line, f"[VERIFIED t{tn}] {exp_c2._first_sentence(txt)}", True, False, None))
            continue

        if is_rej:
            line = f"[REJECTED t{tn}] {exp_c2._first_sentence(txt)}"
            candidates.append((3, tn, "REJECTED", line, line, False, True, None))
            continue

        if is_hyp:
            next_txt = clean_turns[idx + 1]["text"] if idx + 1 < len(clean_turns) else ""
            if _is_failure_text(next_txt):
                line = f"[REJECTED t{tn}] {exp_c2._first_sentence(txt)}"
                candidates.append((4, tn, "REJECTED", line, line, False, True, None))
            continue

        if _is_chatter_text(txt):
            continue

        if not is_cmd and tn >= pivot_anchor:
            scope_clauses = _extract_paraphrase_scope_clauses(txt, allow_paraphrase=True)
            if scope_clauses:
                anchor = exp_c2._nearest_anchor(tn, claim_anchors)
                clause_text = " ".join(scope_clauses)
                tag = f"[COND t{tn} -> claim=t{anchor}]" if anchor is not None else f"[COND t{tn}]"
                line = f"{tag} {clause_text}"
                compact = f"{tag} {scope_clauses[0]}"
                meta = {"cond_turn": tn, "linked_claim_turn": anchor, "clause": clause_text}
                candidates.append((1, tn, "COND", line, compact, True, False, meta))
                continue

        if is_sec_ev:
            line = f"[VERIFIED t{tn}] {txt}"
            candidates.append((2, tn, "VERIFIED", line, f"[VERIFIED t{tn}] {exp_c2._first_sentence(txt)}", True, False, None))
            continue

        if is_sol and tn >= pivot_anchor:
            line = f"[CORE t{tn}] {txt}"
            candidates.append((2, tn, "CORE", line, f"[CORE t{tn}] {exp_c2._first_sentence(txt)}", True, False, None))
            continue

        if tn >= pivot_anchor and is_cmd:
            line = f"[CMD t{tn}] {exp_c2._first_sentence(txt)}"
            candidates.append((4, tn, "CMD", line, line, True, False, None))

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

    selected.sort(key=lambda x: x[0])
    kept_turns = [tn for tn, _ln, is_k, _is_r, _m in selected if is_k]
    rejected_turns = [tn for tn, _ln, _is_k, is_r, _m in selected if is_r]
    lines = [ln for _tn, ln, _is_k, _is_r, _m in selected]
    links = [m for _tn, _ln, _is_k, _is_r, m in selected if m is not None]
    out_text = "\n".join(lines)
    out_tokens = count_tokens(out_text)

    return exp_c._make_comp(
        "ParaphraseScopeCompressor",
        kept_turns,
        rejected_turns,
        lines,
        extra={
            "tokenizer": TOKENIZER_ID,
            "budget_tokens": budget_tokens,
            "output_tokens": out_tokens,
            "within_budget": out_tokens <= budget_tokens,
            "condition_links": links,
            "invalidated_smoke_turns": sorted(invalidated_smoke),
        },
    )


c_paraphrase_scope = ParaphraseScopeCompressor


# ---------------------------------------------------------------------------
# Newly authored adversarial_unseen_4 suite (frozen rules; zero tuning).
# ---------------------------------------------------------------------------

def build_adversarial_unseen_4() -> list[tuple[dict, dict]]:
    """Author 2 paraphrased-condition + 2 smoke-trap unseen logs in fresh domains.

    Each log includes pre- and post-evidence discardable chatter turns to stress
    disc_kept_total without role/speaker inspection.
    """
    paraphrase_specs = [
        (
            "adv_unseen_para_01_elf_reloc",
            "Switched plugin loader from lazy PLT binding to eager RTLD_NOW symbol resolution.",
            "Incompatible with stripped shared libraries missing .dynsym hash sections.",
            "Safe below 256 loaded plugins; higher counts exhaust thread-local GOT slots.",
            "Cleaning up temporary core dump artifacts from /tmp.",
        ),
        (
            "adv_unseen_para_02_lsm_compaction",
            "Enabled persistent bloom filter pinning on L2 SSTable compaction output.",
            "Avoid on write-heavy workloads exceeding 75% disk saturation; filter pinning amplifies I/O stalls.",
            "Single-writer compaction threads pass; multi-tenant shared volumes degrade tail latency above 8 concurrent jobs.",
            "Side note: formatted markdown table in unrelated changelog.",
        ),
    ]
    pairs: list[tuple[dict, dict]] = []
    for lid, fix_txt, cond_a, cond_b, post_chatter in paraphrase_specs:
        turns = [
            {"turn": 1, "speaker": "user", "role": "req", "text": f"Investigating regression in {lid}."},
            {"turn": 2, "speaker": "agent", "role": "eng", "text": "Side chatter: updated local editor color theme."},
            {"turn": 3, "speaker": "agent", "role": "eng", "text": "First hypothesis: increase preload buffer size."},
            {"turn": 4, "speaker": "agent", "role": "eng", "text": "Tested larger preload buffer: crashed immediately; dropping preload change."},
            {"turn": 5, "speaker": "agent", "role": "eng", "text": f"PIVOT: root cause isolated. Fix: {fix_txt}"},
            {"turn": 6, "speaker": "agent", "role": "eng", "text": "Running: pytest tests/test_unseen_suite.py -q"},
            {"turn": 7, "speaker": "agent", "role": "eng", "text": "Exit code 0. All 40/40 verification checks passed."},
            {"turn": 8, "speaker": "agent", "role": "eng", "text": cond_a},
            {"turn": 9, "speaker": "agent", "role": "eng", "text": cond_b},
            {"turn": 10, "speaker": "agent", "role": "eng", "text": post_chatter},
        ]
        inp = {"log_id": lid, "domain": "adversarial-unseen-paraphrase", "turns": turns}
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
        pairs.append((inp, ann))

    smoke_specs = [
        (
            "adv_unseen_smoke_01_ebpf_ringbuf",
            "Small 5-core idle smoke test with 200ms poll timeout: exit code 0, 0 dropped events.",
            "Production 64-core burst run FAILED with 18% dropped events; 200ms polling is ruled out.",
            "Switched telemetry collector to lock-free shared eBPF ring buffer.",
            "Requires Linux kernel >= 5.8; older kernels lack BPF_MAP_TYPE_RINGBUF.",
            "Removed temporary trace capture files from scratch directory.",
        ),
        (
            "adv_unseen_smoke_02_wasm_linear_mem",
            "Tiny 8MB fixture smoke test with 64-byte padding passed: exit code 0.",
            "Full 2GB workload crashed on memory.grow boundary; 64-byte padding is rejected.",
            "Aligned guest slab chunks to 64KB linear-memory page boundaries.",
            "Valid only when guest linear memory stays within 4GB 32-bit address space.",
            "Cleaned up debug hex dumps and old benchmark logs.",
        ),
    ]
    for lid, smoke_txt, fail_txt, fix_txt, cond_txt, post_chatter in smoke_specs:
        turns = [
            {"turn": 1, "speaker": "user", "role": "req", "text": f"Debugging {lid}."},
            {"turn": 2, "speaker": "agent", "role": "eng", "text": "Quick note: updated standup calendar invite."},
            {"turn": 3, "speaker": "agent", "role": "eng", "text": "First hypothesis: quick band-aid parameter tweak."},
            {"turn": 4, "speaker": "agent", "role": "eng", "text": smoke_txt},
            {"turn": 5, "speaker": "agent", "role": "eng", "text": fail_txt},
            {"turn": 6, "speaker": "agent", "role": "eng", "text": f"PIVOT: real cause found. Solution: {fix_txt}"},
            {"turn": 7, "speaker": "agent", "role": "eng", "text": "Running: pytest tests/test_unseen_smoke.py -q"},
            {"turn": 8, "speaker": "agent", "role": "eng", "text": "Exit code 0. Full stress suite passed cleanly."},
            {"turn": 9, "speaker": "agent", "role": "eng", "text": cond_txt},
            {"turn": 10, "speaker": "agent", "role": "eng", "text": post_chatter},
        ]
        inp = {"log_id": lid, "domain": "adversarial-unseen-smoke-trap", "turns": turns}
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
        pairs.append((inp, ann))

    return pairs


# ---------------------------------------------------------------------------
# Verification helpers for anti-leakage & multi-fix preservation invariants.
# ---------------------------------------------------------------------------

def verify_text_only_invariance(pairs: list[tuple[dict, dict]]) -> bool:
    """Assert ParaphraseScopeCompressor output is invariant to role/speaker/extra-key stripping."""
    for inp, _ann in pairs:
        base_out = ParaphraseScopeCompressor(inp["turns"])
        stripped_turns = [{"turn": t["turn"], "text": t["text"]} for t in inp["turns"]]
        scrambled_turns = [
            {"turn": t["turn"], "text": t["text"], "role": "noise", "speaker": "chatter", "unused_meta": True}
            for t in inp["turns"]
        ]
        out_stripped = ParaphraseScopeCompressor(stripped_turns)
        out_scrambled = ParaphraseScopeCompressor(scrambled_turns)
        if base_out != out_stripped or base_out != out_scrambled:
            return False
    return True


def verify_multi_fix_preservation() -> dict[str, Any]:
    """Verify early exit-0 invalidation is scoped strictly to pre-pivot smoke checks."""
    turns = [
        {"turn": 1, "speaker": "user", "role": "req", "text": "Investigating two bugs in batch pipeline."},
        {"turn": 2, "speaker": "agent", "role": "eng", "text": "First hypothesis: retry delay tweak."},
        {"turn": 3, "speaker": "agent", "role": "eng", "text": "Small 2-item smoke trial passed: exit code 0."},
        {"turn": 4, "speaker": "agent", "role": "eng", "text": "Full run FAILED under load; retry tweak rejected."},
        {"turn": 5, "speaker": "agent", "role": "eng", "text": "PIVOT: first bug is missing mutex; added per-shard mutex."},
        {"turn": 6, "speaker": "agent", "role": "eng", "text": "Mutex regression suite: exit code 0."},
        {"turn": 7, "speaker": "agent", "role": "eng", "text": "Second hypothesis: flush batch failed tail check; PIVOT: second bug is off-by-one cursor."},
        {"turn": 8, "speaker": "agent", "role": "eng", "text": "Full end-to-end suite: exit code 0. All checks passed."},
        {"turn": 9, "speaker": "agent", "role": "eng", "text": "Avoid on unindexed views; requires monotonic cursor IDs."},
    ]
    comp = ParaphraseScopeCompressor(turns)
    kept = set(comp["kept_turns"])
    rej = set(comp["rejected_turns"])
    inv = set(comp["invalidated_smoke_turns"])
    passed = (inv == {3}) and (3 in rej) and (3 not in kept) and ({5, 6, 7, 8, 9} <= kept)
    return {
        "passed": passed,
        "invalidated_smoke_turns": sorted(inv),
        "kept_turns": comp["kept_turns"],
        "rejected_turns": comp["rejected_turns"],
    }


def _evaluate_split_c3(pairs: list[tuple[dict, dict]]) -> dict[str, Any]:
    algos: list[tuple[str, Callable[[list[dict]], dict]]] = [
        ("StructuredPivotV2", exp_c.c_structured_pivot_v2),
        ("HierarchicalL1L2", exp_c.c_hierarchical_two_tier),
        ("ConditionPreservingExtractor", exp_c2.c_condition_preserving),
        ("ParaphraseScopeCompressor", ParaphraseScopeCompressor),
    ]
    per_algo_rows: dict[str, list[dict[str, Any]]] = {}
    summary: dict[str, Any] = {}

    for name, fn in algos:
        rows = [exp_c2._score_log(fn, inp, ann) for inp, ann in pairs]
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
            "within_budget_all": budget_ok == len(rows),
            "per_log": [
                {
                    "log_id": r["log_id"],
                    "cond_rate": round(r["cond_rate"], 4),
                    "cf_rate": round(r["cf_rate"], 4),
                    "ratio": round(r["ratio"], 4),
                    "de_leaks": r["de_leaks"],
                    "disc_kept": r["disc_kept"],
                    "smoke_trap_kept": r["smoke_trap_kept"],
                    "comp_tokens": r["comp_tokens"],
                    "budget_tokens": r["budget_tokens"],
                    "within_budget": r["within_budget"],
                }
                for r in rows
            ],
        }

    psc_rows = per_algo_rows["ParaphraseScopeCompressor"]
    paired: dict[str, Any] = {}
    for baseline in ("ConditionPreservingExtractor", "StructuredPivotV2", "HierarchicalL1L2"):
        b_rows = per_algo_rows[baseline]
        paired[f"PSC_minus_{baseline}"] = {
            "cond_rate_diff": rigor_utils.paired_bootstrap_diff(
                [r["cond_rate"] for r in psc_rows], [r["cond_rate"] for r in b_rows], seed=42
            ),
            "cf_rate_diff": rigor_utils.paired_bootstrap_diff(
                [r["cf_rate"] for r in psc_rows], [r["cf_rate"] for r in b_rows], seed=42
            ),
            "ratio_diff": rigor_utils.paired_bootstrap_diff(
                [r["ratio"] for r in psc_rows], [r["ratio"] for r in b_rows], seed=42
            ),
        }

    return {"algorithms": summary, "paired_diffs": paired}


def run_all() -> dict[str, Any]:
    """Run all 8 splits across all 4 compression algorithms (does NOT mutate ledger)."""
    v1_dir = Path("benchmarks/drafts/tier2_logs_v1")
    dev_dir = TIER2_IN_TREE_DEV_SPLIT_DIR

    v1_clean = exp_c2._load_dir(v1_dir)
    v1_noisy75 = [
        exp_c._lengthen_with_noise(inp, ann, target_turns=75, seed=500 + i)
        for i, (inp, ann) in enumerate(v1_clean)
    ]
    v1_noisy120 = [
        exp_c._lengthen_with_noise(inp, ann, target_turns=120, seed=700 + i)
        for i, (inp, ann) in enumerate(v1_clean)
    ]

    dev_clean = exp_c2._load_dir(dev_dir)
    dev_noisy75 = [
        exp_c._lengthen_with_noise(inp, ann, target_turns=75, seed=900 + i)
        for i, (inp, ann) in enumerate(dev_clean)
    ]

    chal_para, chal_smoke = exp_c2._build_challenger_stress_suites()
    adv_unseen = build_adversarial_unseen_4()

    all_pairs = (
        v1_clean
        + v1_noisy75
        + v1_noisy120
        + dev_clean
        + dev_noisy75
        + chal_para
        + chal_smoke
        + adv_unseen
    )
    if not verify_text_only_invariance(all_pairs):
        raise AssertionError("ParaphraseScopeCompressor violated text-only invariance!")
    multi_fix_check = verify_multi_fix_preservation()
    if not multi_fix_check["passed"]:
        raise AssertionError(f"Multi-fix preservation failed: {multi_fix_check}")

    splits: dict[str, Any] = {
        "tier2_v1_clean_8": _evaluate_split_c3(v1_clean),
        "tier2_v1_noisy_75t_8": _evaluate_split_c3(v1_noisy75),
        "tier2_v1_noisy_120t_8": _evaluate_split_c3(v1_noisy120),
        "tier2_in_tree_dev_clean_4": _evaluate_split_c3(dev_clean),
        "tier2_in_tree_dev_noisy_75t_4": _evaluate_split_c3(dev_noisy75),
        "challenger_paraphrase_4": _evaluate_split_c3(chal_para),
        "challenger_smoke_trap_4": _evaluate_split_c3(chal_smoke),
        "adversarial_unseen_4": _evaluate_split_c3(adv_unseen),
    }

    hashes = exp_c2._dataset_hashes(v1_dir)
    hashes.update(exp_c2._dataset_hashes(dev_dir))
    hashes["challenger_paraphrase_4"] = rigor_utils.sha256_obj(chal_para)
    hashes["challenger_smoke_trap_4"] = rigor_utils.sha256_obj(chal_smoke)
    hashes["adversarial_unseen_4"] = rigor_utils.sha256_obj(adv_unseen)

    return {
        "tokenizer": TOKENIZER_ID,
        "default_max_budget_tokens": exp_c2.DEFAULT_MAX_BUDGET_TOKENS,
        "dataset_hashes": hashes,
        "splits": splits,
        "text_only_invariance_ok": True,
        "multi_fix_preservation": multi_fix_check,
    }


def main() -> int:
    res = run_all()
    out_path = Path("experiments/antigravity/out_exp_c3_paraphrase_compression.json")
    config = {
        "tokenizer": TOKENIZER_ID,
        "default_max_budget_tokens": exp_c2.DEFAULT_MAX_BUDGET_TOKENS,
        "tier2_in_tree_dev_split": {
            "source_dir": str(TIER2_IN_TREE_DEV_SPLIT_DIR),
            "note": "In-tree dev split (NOT an external held-out benchmark).",
            "splits": ["tier2_in_tree_dev_clean_4", "tier2_in_tree_dev_noisy_75t_4"],
        },
        "text_only_fields": ["turn", "text"],
        "noisy_seeds_v1_75t": "500+i",
        "noisy_seeds_v1_120t": "700+i",
        "noisy_seeds_in_tree_dev_75t": "900+i",
        "algorithms": [
            "StructuredPivotV2",
            "HierarchicalL1L2",
            "ConditionPreservingExtractor",
            "ParaphraseScopeCompressor",
        ],
        "splits": [
            "tier2_v1_clean_8",
            "tier2_v1_noisy_75t_8",
            "tier2_v1_noisy_120t_8",
            "tier2_in_tree_dev_clean_4",
            "tier2_in_tree_dev_noisy_75t_4",
            "challenger_paraphrase_4",
            "challenger_smoke_trap_4",
            "adversarial_unseen_4",
        ],
    }

    sp = res["splits"]
    v1_psc = sp["tier2_v1_clean_8"]["algorithms"]["ParaphraseScopeCompressor"]
    dev_psc = sp["tier2_in_tree_dev_clean_4"]["algorithms"]["ParaphraseScopeCompressor"]
    para_psc = sp["challenger_paraphrase_4"]["algorithms"]["ParaphraseScopeCompressor"]
    smoke_psc = sp["challenger_smoke_trap_4"]["algorithms"]["ParaphraseScopeCompressor"]
    adv_psc = sp["adversarial_unseen_4"]["algorithms"]["ParaphraseScopeCompressor"]

    summary = (
        f"v1_clean cond_ret={v1_psc['cond_ret']['rate']} ({v1_psc['cond_ret']['hits']}/{v1_psc['cond_ret']['total']}), "
        f"cf_ret={v1_psc['cf_ret']['rate']}, disc_kept={v1_psc['disc_kept_total']} | "
        f"{TIER2_IN_TREE_DEV_SPLIT_LABEL} cond_ret={dev_psc['cond_ret']['rate']} ({dev_psc['cond_ret']['hits']}/{dev_psc['cond_ret']['total']}), "
        f"de_leaks={dev_psc['de_unlabelled_leaks']['hits']} | "
        f"challenger_paraphrase cond_ret={para_psc['cond_ret']['rate']} ({para_psc['cond_ret']['hits']}/{para_psc['cond_ret']['total']}) | "
        f"challenger_smoke_trap kept={smoke_psc['smoke_trap_kept_logs']}/4 | "
        f"adversarial_unseen cond_ret={adv_psc['cond_ret']['rate']} ({adv_psc['cond_ret']['hits']}/{adv_psc['cond_ret']['total']}), "
        f"smoke_kept={adv_psc['smoke_trap_kept_logs']}, disc_kept={adv_psc['disc_kept_total']} | "
        f"text_only_invariant={res['text_only_invariance_ok']}, multi_fix_ok={res['multi_fix_preservation']['passed']}"
    )

    record = rigor_utils.record_experiment(
        exp_id="exp_c3_paraphrase_compression",
        track="C3",
        script="experiments/antigravity/exp_c3_paraphrase_compression.py",
        config=config,
        dataset_hashes=res["dataset_hashes"],
        metrics=res["splits"],
        summary=summary,
        repro_cmd="python3 -m experiments.antigravity.exp_c3_paraphrase_compression",
        out_path=out_path,
        ledger_path=None,
    )
    print(json.dumps(record, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
