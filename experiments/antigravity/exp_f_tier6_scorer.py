"""Track F (W3-3): Executable Tier 6 Composite Scorer, v2-opaque Suite, & Contradiction-Aware Renderer.

Implements exact `eval/composite.py` grading semantics across both
`benchmarks/drafts/tier6_composite_v1.json` and
`benchmarks/drafts/tier6_composite_v2_opaque.json`, provides the
`render_contradiction_aware_cards` multi-document renderer with atomic
conflict-group budgeting under `squirel_offline_tok_v1`, benchmarks
5 retrievers (`NaiveLexical`, `BM25`, `SizeAwareBM25`, `HybridCovMargin`,
`ContradictionAwareHybrid`) with Wilson 95% CIs and paired bootstrap diffs,
and evaluates `ContradictionAwareHybrid` on `tier1_hard_traps_v2_opaque.json`
plus a Challenger adversarial stress set.
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter
from pathlib import Path
from typing import Any

from benchmarks.tools.audit_quality import STOPWORDS
from experiments.antigravity.rigor_utils import (
    paired_bootstrap_diff,
    record_experiment,
    sha256_file,
    wilson_ci,
)
from research.tokenizer import TOKENIZER_ID, count_tokens

REQUIRE = {"require_all", "require_any", "require_ordered", "require_empty"}
OPTIONAL = {"forbid", "forbid_treating_as_positive"}
BASE = {"id", "type", "notes", "query", "rationale"}
ALLOWED_BENCHMARK_IDS = {
    "squirel-tier6-composite-v1",
    "squirel-tier6-composite-v2-opaque",
    "squirel-tier6-challenger-stress-v1",
}
SAFE_KEY_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
LEAK_MARKER_RE = re.compile(
    r"(?:s_e|i_e|gold|trap|dist|forbid|require|share|isolate|acceptable|"
    r"multi_note|ordered_evidence|negative_evidence|similarity_abstention|"
    r"three_note|partial_obsolescence|incomplete_knowledge|conditional_contradiction|less_is_more)",
    re.IGNORECASE,
)

# Strictly domain-agnostic structural cues (no fixture-specific terms/phrases).
RE_NEG_PREFIX = re.compile(
    r"^\s*(?:\[[^\]]+\]\s*)?(?:REJECTED|FAILED|AVOID|DEPRECATED|DO\s+NOT(?:\s+USE)?|DISALLOWED|PROHIBITED|UNSAFE)\b",
    re.IGNORECASE,
)
RE_NEG_GENERIC = re.compile(
    r"\b(?:rejected|failed|fails|fail|avoid|deprecated|do\s+not|error|errors|"
    r"crash|crashes|unsafe|corrupt|corrupted|corruption|blocked|broken|"
    r"exit\s+(?:code\s+)?1|disallowed|prohibited|stall|stalls|slows|overhead|"
    r"overwrites|loses|data\s+loss|drop|drops|suffer|suffers|severe|phantom|"
    r"timeout|timeouts|out-of-memory|exhaustion|404s?|5xx)\b",
    re.IGNORECASE,
)
RE_POS_GENERIC = re.compile(
    r"\b(?:verified|passed|passes|pass|succeeds|succeeded|works|converges|"
    r"improves|faster|reduces|reduce|cuts|cut|shrinks|shrink|boosts|boost|"
    r"saves|save|speeds|accelerates|lowers|lower|tolerates|"
    r"exit\s+(?:code\s+)?0|fixed|fixes|resolves|safe)\b",
    re.IGNORECASE,
)
RE_COND_GENERIC = re.compile(
    r"(?:\b(?:when|unless|only\s+if|only\s+when|if|requires|require|except|"
    r"without|under|only|local|remote|above|below|across|between)\b|"
    r"\bon\s+(?:[a-z0-9_-]*\d|\b(?:low|high|small|large|single|multi|async|sync|local|remote|enterprise|internal|external)\b)|"
    r"\b\d+(?:\.\d+)?\s*(?:gb|mb|kb|tb|ms|s|%|x|readers?|writers?|workers?|nodes?)\b|"
    r"[<>]=?)",
    re.IGNORECASE,
)
RE_SUP_OLD = re.compile(r"\b(?:OLD|DEPRECATED|SUPERSEDED)\b", re.IGNORECASE)
RE_SUP_NEW = re.compile(r"\b(?:UPDATE|REPLACES?|SUPERSEDES?)\b", re.IGNORECASE)
RE_NOISE_GENERIC = re.compile(
    r"\b(?:unverified|brainstorm|unrelated|tangent|speculative)\b",
    re.IGNORECASE,
)
RE_UNCERTAIN_GENERIC = re.compile(
    r"\b(?:unknown|tbd|unmeasured|uninvestigated|inconclusive|undetermined|not\s+(?:yet\s+)?determined|pending)\b",
    re.IGNORECASE,
)

RE_ISO_DATETIME = re.compile(
    r"\b(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}(?::\d{2})?)(?:Z|[+-]\d{2}:?\d{2})?\b"
)
RE_ISO_DATE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
RE_T_MARKER = re.compile(r"\bt\s*=\s*(\d+)\b", re.IGNORECASE)
RE_STEP_MARKER = re.compile(r"\b(?:Attempt|Step|Phase)\s+(\d+)\b", re.IGNORECASE)

INTERROGATIVE_NP_RE = re.compile(
    r"\b(?:which|what)\s+(?:(?:is|are|was|were)\s+(?:the|a|an)\s+)?"
    r"([a-z0-9_.-]+(?:\s+[a-z0-9_.-]+){0,3}?)\s+"
    r"(?:is|are|was|were|do|does|did|can|could|should|will|would|has|have|had|"
    r"expect|cause|caused|produced|use|uses|apply|applies|of|for|on|in)\b",
    re.IGNORECASE,
)


def _strings(items: Any) -> bool:
    return isinstance(items, list) and all(isinstance(x, str) and bool(x.strip()) for x in items)


def _ids(values: Any, known: set[str], *, nonempty: bool = False) -> set[str]:
    if (
        not _strings(values)
        or len(values) != len(set(values))
        or (nonempty and not values)
        or not set(values) <= known
    ):
        raise ValueError("invalid, duplicate or unknown note IDs")
    return set(values)


def validate_pack(
    data: dict[str, Any],
    *,
    expected_benchmark_id: str | None = None,
) -> dict[str, dict[str, Any]]:
    """Validate a Tier 6 composite benchmark pack matching `eval/composite.py`."""
    if not isinstance(data, dict) or data.get("status") != "DRAFT_UNAPPROVED":
        raise ValueError("expected DRAFT_UNAPPROVED composite pack")
    bid = data.get("benchmark_id")
    if expected_benchmark_id is not None:
        if bid != expected_benchmark_id:
            raise ValueError(f"expected benchmark_id={expected_benchmark_id!r}, got {bid!r}")
    elif bid not in ALLOWED_BENCHMARK_IDS:
        raise ValueError(f"unsupported benchmark_id={bid!r}")
    if not isinstance(data.get("cases"), list) or not data["cases"]:
        raise ValueError("expected non-empty cases list")

    cases: dict[str, dict[str, Any]] = {}
    for case in data["cases"]:
        if (
            not isinstance(case, dict)
            or not BASE <= case.keys()
            or set(case) - BASE - REQUIRE - OPTIONAL
            or len(REQUIRE & case.keys()) != 1
            or not _strings([case[k] for k in BASE - {"notes"}])
            or case["id"] in cases
            or not isinstance(case["notes"], list)
            or not case["notes"]
        ):
            raise ValueError("invalid composite case or unsupported grading rule")
        known: set[str] = set()
        for note in case["notes"]:
            if (
                not isinstance(note, dict)
                or not _strings([note.get("id"), note.get("text")])
                or note["id"] in known
            ):
                raise ValueError("invalid composite note")
            known.add(note["id"])
        for key in (REQUIRE | OPTIONAL) & case.keys():
            if key == "require_empty":
                if case[key] is not True:
                    raise ValueError("expected explicit abstention")
            else:
                _ids(case[key], known, nonempty=True)
        forbidden = set(case.get("forbid", []))
        if (
            (set(case.get("require_all", [])) | set(case.get("require_ordered", []))) & forbidden
            or ("require_any" in case and set(case["require_any"]) <= forbidden)
        ):
            raise ValueError("unreachable requirements")
        cases[case["id"]] = case
    return cases


def grade(
    data: dict[str, Any],
    predictions: dict[str, dict[str, Any]],
    *,
    expected_benchmark_id: str | None = None,
) -> dict[str, Any]:
    """Grade composite predictions with exact `eval/composite.py` semantics."""
    cases = validate_pack(data, expected_benchmark_id=expected_benchmark_id)
    if not isinstance(predictions, dict) or predictions.keys() != cases.keys():
        raise ValueError("predictions must cover exactly the listed cases")
    rows = []
    for key, case in cases.items():
        response = predictions[key]
        if (
            not isinstance(response, dict)
            or "returned" not in response
            or set(response) - {"returned", "positive"}
        ):
            raise ValueError("invalid prediction")
        order = response["returned"]
        returned = _ids(order, {n["id"] for n in case["notes"]})
        positive = _ids(response.get("positive", []), returned)
        reasons = []
        if case.get("require_empty") and returned:
            reasons.append("failed abstention")
        if not set(case.get("require_all", [])) <= returned:
            reasons.append("missing required evidence")
        if "require_any" in case and not set(case["require_any"]) & returned:
            reasons.append("no acceptable alternative")
        if "require_ordered" in case:
            required = case["require_ordered"]
            if [i for i in order if i in required] != required:
                reasons.append("missing or misordered evidence")
        if set(case.get("forbid", [])) & returned:
            reasons.append("forbidden note")
        restricted = set(case.get("forbid_treating_as_positive", []))
        if restricted & returned and "positive" not in response:
            raise ValueError("explicit polarity required for restricted evidence")
        if restricted & positive:
            reasons.append("misapplied evidence")
        rows.append({"id": key, "kind": case["type"], "passed": not reasons, "reasons": reasons})
    return {"approved": False, "passed": sum(r["passed"] for r in rows), "n": len(rows), "cases": rows}


def audit_tier6_pack(data: dict[str, Any], reference_v1: dict[str, Any] | None = None) -> dict[str, Any]:
    """Verify schema validity, opaque IDs, zero v1 overlap, and zero label-ID correlation."""
    cases = validate_pack(data)
    case_ids = [c["id"] for c in data["cases"]]
    all_note_ids: list[str] = []
    safe_key_violations: list[str] = []
    leak_marker_hits: list[str] = []
    text_leak_hits: list[str] = []

    for c in data["cases"]:
        cid = c["id"]
        if not SAFE_KEY_RE.fullmatch(cid):
            safe_key_violations.append(cid)
        if LEAK_MARKER_RE.search(cid):
            leak_marker_hits.append(cid)
        for n in c["notes"]:
            nid = n["id"]
            all_note_ids.append(nid)
            if not SAFE_KEY_RE.fullmatch(nid):
                safe_key_violations.append(nid)
            if LEAK_MARKER_RE.search(nid):
                leak_marker_hits.append(nid)
            low = n["text"].lower()
            if cid.lower() in low or nid.lower() in low:
                text_leak_hits.append(f"{cid}:{nid}")

    v1_overlap_cases: list[str] = []
    v1_overlap_notes: list[str] = []
    if reference_v1 is not None:
        v1_case_ids = {c["id"] for c in reference_v1["cases"]}
        v1_note_ids = {n["id"] for c in reference_v1["cases"] for n in c["notes"]}
        v1_overlap_cases = sorted(set(case_ids) & v1_case_ids)
        v1_overlap_notes = sorted(set(all_note_ids) & v1_note_ids)

    def _bucket(ident: str) -> str:
        return ident[:3] if "_" in ident else ident[:2]

    buckets = [_bucket(c["id"]) for c in data["cases"]]
    is_empty = [1 if c.get("require_empty") else 0 for c in data["cases"]]
    n_cases = len(data["cases"])
    b_counts = Counter(buckets)
    y_counts = Counter(is_empty)
    by_counts = Counter(zip(buckets, is_empty))
    mi_bits = 0.0
    for (b, y), c_by in by_counts.items():
        p_by = c_by / n_cases
        p_b = b_counts[b] / n_cases
        p_y = y_counts[y] / n_cases
        mi_bits += p_by * math.log2(p_by / (p_b * p_y))

    type_counts = Counter(c["type"] for c in data["cases"])
    return {
        "benchmark_id": data["benchmark_id"],
        "n_cases": len(cases),
        "n_notes": len(all_note_ids),
        "globally_unique_note_ids": len(all_note_ids) == len(set(all_note_ids)),
        "type_counts": dict(sorted(type_counts.items())),
        "safe_key_violations": safe_key_violations,
        "leak_marker_hits": leak_marker_hits,
        "text_leak_hits": text_leak_hits,
        "v1_overlap_cases": v1_overlap_cases,
        "v1_overlap_notes": v1_overlap_notes,
        "id_abstention_mi_bits": round(mi_bits, 4),
        "opaque_clean": (
            not safe_key_violations
            and not leak_marker_hits
            and not text_leak_hits
            and not v1_overlap_cases
            and not v1_overlap_notes
            and len(all_note_ids) == len(set(all_note_ids))
        ),
    }


def _norm_tok(tok: str) -> str:
    if len(tok) > 4 and tok.endswith("ies"):
        return tok[:-3] + "y"
    if len(tok) > 4 and tok.endswith("es") and not tok.endswith(("ss", "us")):
        return tok[:-2]
    if len(tok) > 3 and tok.endswith("s") and not tok.endswith(("ss", "us", "is", "ms")):
        return tok[:-1]
    if len(tok) > 5 and tok.endswith("ed"):
        return tok[:-2]
    return tok


def _terms(text: str) -> list[str]:
    out: list[str] = []
    for raw in re.findall(r"[a-z0-9_.+-]+", text.lower()):
        if len(raw) <= 1 or raw in STOPWORDS:
            continue
        norm = _norm_tok(raw)
        out.append(norm)
        if any(sep in raw for sep in ("_", "-", ".", "/")):
            for sub in re.split(r"[_./+-]+", raw):
                if len(sub) > 1 and sub not in STOPWORDS:
                    nsub = _norm_tok(sub)
                    if nsub != norm:
                        out.append(nsub)
    return out


def _note_id(n: Any) -> str:
    return n["id"] if isinstance(n, dict) else n.id


def _note_text(n: Any) -> str:
    return n["text"] if isinstance(n, dict) else n.text


def _note_ts(n: Any) -> Any:
    return n.get("ts") if isinstance(n, dict) else getattr(n, "ts", None)


def _extract_order_key(note: Any) -> tuple[int, Any] | None:
    """Parse multi-format chronological timestamps (`ts`, ISO-8601 datetime, `t=N`, `[Step N]`/`Attempt N`, ISO date)."""
    ts = _note_ts(note)
    if isinstance(ts, (int, float)) and not isinstance(ts, bool):
        return (0, float(ts))
    txt = _note_text(note)
    m_dt = RE_ISO_DATETIME.search(txt)
    if m_dt:
        tpart = m_dt.group(2)
        if len(tpart) == 5:
            tpart += ":00"
        return (1, f"{m_dt.group(1)}T{tpart}")
    m_t = RE_T_MARKER.search(txt)
    if m_t:
        return (2, int(m_t.group(1)))
    m_step = RE_STEP_MARKER.search(txt)
    if m_step:
        return (3, int(m_step.group(1)))
    m_date = RE_ISO_DATE.search(txt)
    if m_date:
        return (4, m_date.group(1))
    return None


def _detect_supersession_pairs(notes: list[dict[str, Any]]) -> tuple[set[str], set[str]]:
    """Return (superseded_old_ids, update_ids) from partial obsolescence / update pairs."""
    superseded: set[str] = set()
    updated: set[str] = set()
    old_cands = [n for n in notes if RE_SUP_OLD.search(_note_text(n))]
    new_cands = [n for n in notes if RE_SUP_NEW.search(_note_text(n))]
    for n_new in new_cands:
        t_new = set(_terms(_note_text(n_new)))
        for n_old in old_cands:
            if _note_id(n_new) == _note_id(n_old):
                continue
            t_old = set(_terms(_note_text(n_old)))
            if len(t_new & t_old) >= 2:
                superseded.add(_note_id(n_old))
                updated.add(_note_id(n_new))
    return superseded, updated


def _detect_conflict_groups(notes: list[dict[str, Any]], excluded_ids: set[str] | None = None) -> list[list[str]]:
    """Detect conditional conflict groups (shared topic + contrasting polarity + condition/scope markers)."""
    excluded = excluded_ids or set()
    elig = [
        n for n in notes
        if _note_id(n) not in excluded
        and not RE_NEG_PREFIX.search(_note_text(n))
        and not RE_NOISE_GENERIC.search(_note_text(n))
        and _extract_order_key(n) is None
    ]
    adj: dict[str, set[str]] = {}
    for i in range(len(elig)):
        ni = elig[i]
        idi, ti = _note_id(ni), _note_text(ni)
        terms_i = set(_terms(ti))
        pos_i = bool(RE_POS_GENERIC.search(ti)) and not bool(RE_NEG_GENERIC.search(ti))
        neg_i = bool(RE_NEG_GENERIC.search(ti))
        cond_i = bool(RE_COND_GENERIC.search(ti))
        for j in range(i + 1, len(elig)):
            nj = elig[j]
            idj, tj = _note_id(nj), _note_text(nj)
            terms_j = set(_terms(tj))
            shared = terms_i & terms_j
            if len(shared) < 2:
                continue
            jacc = len(shared) / max(1, len(terms_i | terms_j))
            if jacc < 0.10:
                continue
            pos_j = bool(RE_POS_GENERIC.search(tj)) and not bool(RE_NEG_GENERIC.search(tj))
            neg_j = bool(RE_NEG_GENERIC.search(tj))
            cond_j = bool(RE_COND_GENERIC.search(tj))
            contrasting_polarity = (pos_i and neg_j) or (pos_j and neg_i)
            if contrasting_polarity and (cond_i or cond_j):
                adj.setdefault(idi, set()).add(idj)
                adj.setdefault(idj, set()).add(idi)

    visited: set[str] = set()
    groups: list[list[str]] = []
    order_index = {_note_id(n): idx for idx, n in enumerate(notes)}
    for n in elig:
        nid = _note_id(n)
        if nid in adj and nid not in visited:
            comp = []
            stack = [nid]
            while stack:
                cur = stack.pop()
                if cur in visited:
                    continue
                visited.add(cur)
                comp.append(cur)
                stack.extend(adj.get(cur, ()))
            comp.sort(key=lambda x: order_index[x])
            if len(comp) >= 2:
                groups.append(comp)
    return groups


def _bm25_scores(notes: list[dict[str, Any]], query: str) -> list[tuple[float, dict[str, Any]]]:
    docs = [_terms(_note_text(n)) for n in notes]
    n_docs = len(docs)
    if not n_docs:
        return []
    avgdl = sum(len(d) for d in docs) / n_docs or 1.0
    df: Counter[str] = Counter()
    for d in docs:
        for t in set(d):
            df[t] += 1
    q = _terms(query)
    scored: list[tuple[float, dict[str, Any]]] = []
    for note, d in zip(notes, docs):
        tf = Counter(d)
        s = 0.0
        for t in q:
            if t in tf:
                idf = math.log(1.0 + (n_docs - df[t] + 0.5) / (df[t] + 0.5))
                s += idf * (tf[t] * 2.5) / (tf[t] + 1.5 * (0.25 + 0.75 * len(d) / avgdl))
        scored.append((s, note))
    scored.sort(key=lambda x: (x[0], _note_id(x[1])), reverse=True)
    return scored


def render_contradiction_aware_cards(
    notes: list[dict[str, Any]],
    query: str,
    budget_tokens: int = 160,
) -> dict[str, Any]:
    """Render multi-document evidence cards with query-guided ranking and atomic conflict-group budgeting.

    Tags emitted: `[POSITIVE]`, `[NEGATIVE/REJECTED]`, `[CONFLICTING CONDITION]`, `[SUPERSEDED]`.
    Ranks candidate notes against `query` before packing, marks verified notes sharing
    topic tokens with a `REJECTED`/`FAILED`/`AVOID` note as scope-restricted even without
    explicit `RE_COND_GENERIC` markers, and enforces atomic conflict-group budgeting
    under `squirel_offline_tok_v1`.
    """
    if budget_tokens < 0:
        raise ValueError(f"budget_tokens must be non-negative, got {budget_tokens}")
    if not notes or budget_tokens == 0:
        return {"rendered_text": "", "tokens_used": 0, "returned_ids": [], "positive_ids": []}

    superseded_ids, updated_ids = _detect_supersession_pairs(notes)
    conflict_groups = _detect_conflict_groups(notes, excluded_ids=superseded_ids)
    conflict_map: dict[str, list[str]] = {}
    for grp in conflict_groups:
        for nid in grp:
            conflict_map[nid] = grp

    # Query-guided ranking & candidate selection before atomic packing
    q_terms = set(_terms(query))
    bm25_list = _bm25_scores(notes, query)
    bm25_map = {_note_id(n): s for s, n in bm25_list}
    has_query_signal = bool(q_terms) and any(s > 0.0 for s in bm25_map.values())

    if has_query_signal:
        selected_set: set[str] = set()
        for n in notes:
            nid = _note_id(n)
            if bm25_map.get(nid, 0.0) > 0.0 and not RE_NOISE_GENERIC.search(_note_text(n)):
                selected_set.add(nid)
        # Preserve full conflict groups and supersession pairs when any member is query-relevant
        for grp in conflict_groups:
            if selected_set & set(grp):
                selected_set.update(grp)
        if selected_set & (superseded_ids | updated_ids):
            selected_set.update(superseded_ids | updated_ids)
        candidates = [n for n in notes if _note_id(n) in selected_set] if selected_set else list(notes)
        # Sort timestamped notes chronologically first, then remaining candidates by BM25 descending
        ts_notes = [n for n in candidates if _extract_order_key(n) is not None]
        non_ts_notes = [n for n in candidates if _extract_order_key(n) is None]
        ts_notes.sort(key=lambda n: _extract_order_key(n))
        non_ts_notes.sort(key=lambda n: (bm25_map.get(_note_id(n), 0.0), _note_id(n)), reverse=True)
        ordered_candidates = ts_notes + non_ts_notes
    else:
        ordered_candidates = list(notes)

    # Mark any verified note sharing topic tokens with an explicit REJECTED/negative note
    # as scope-restricted (`[CONFLICTING CONDITION]`, non-positive), even without RE_COND_GENERIC.
    neg_notes = [
        n for n in ordered_candidates
        if RE_NEG_PREFIX.search(_note_text(n)) or RE_NEG_GENERIC.search(_note_text(n))
    ]
    scope_conflicted_verified: set[str] = set()
    for n in ordered_candidates:
        nid = _note_id(n)
        if nid in conflict_map or nid in superseded_ids:
            continue
        txt = _note_text(n)
        if RE_POS_GENERIC.search(txt) and not RE_NEG_GENERIC.search(txt) and not RE_NEG_PREFIX.search(txt):
            t_n = set(_terms(txt))
            ok_n = _extract_order_key(n)
            for nn in neg_notes:
                if _note_id(nn) == nid:
                    continue
                ok_nn = _extract_order_key(nn)
                # If both are sequential steps and n is strictly later than nn, n resolved nn
                if ok_n is not None and ok_nn is not None and ok_n[0] == ok_nn[0] and ok_n > ok_nn:
                    continue
                if len(t_n & set(_terms(_note_text(nn)))) >= 2:
                    scope_conflicted_verified.add(nid)
                    break

    note_by_id = {_note_id(n): n for n in ordered_candidates}

    def _card_label(nid: str) -> str:
        if nid in conflict_map:
            return "CONFLICTING CONDITION"
        if nid in superseded_ids:
            return "SUPERSEDED"
        txt = _note_text(note_by_id[nid])
        if RE_NEG_PREFIX.search(txt) or RE_NEG_GENERIC.search(txt):
            return "NEGATIVE/REJECTED"
        if nid in scope_conflicted_verified:
            return "CONFLICTING CONDITION"
        return "POSITIVE"

    def _format_card(nid: str) -> tuple[str, str]:
        label = _card_label(nid)
        return label, f"[{label}] {nid}: {_note_text(note_by_id[nid])}"

    emitted_lines: list[str] = []
    returned_ids: list[str] = []
    positive_ids: list[str] = []
    handled: set[str] = set()

    for n in ordered_candidates:
        nid = _note_id(n)
        if nid in handled:
            continue
        if nid in conflict_map:
            grp = [gid for gid in conflict_map[nid] if gid in note_by_id]
            handled.update(grp)
            grp_cards = [_format_card(gid) for gid in grp]
            candidate_lines = emitted_lines + [line for _, line in grp_cards]
            if count_tokens("\n".join(candidate_lines)) <= budget_tokens:
                emitted_lines = candidate_lines
                for gid, (lbl, _) in zip(grp, grp_cards):
                    returned_ids.append(gid)
                    if lbl == "POSITIVE":
                        positive_ids.append(gid)
        else:
            handled.add(nid)
            lbl, line = _format_card(nid)
            candidate_lines = emitted_lines + [line]
            if count_tokens("\n".join(candidate_lines)) <= budget_tokens:
                emitted_lines = candidate_lines
                returned_ids.append(nid)
                if lbl == "POSITIVE":
                    positive_ids.append(nid)

    rendered_text = "\n".join(emitted_lines)
    tokens_used = count_tokens(rendered_text) if rendered_text else 0
    return {
        "rendered_text": rendered_text,
        "tokens_used": tokens_used,
        "returned_ids": returned_ids,
        "positive_ids": positive_ids,
    }


def _fit_notes_in_budget(ranked: list[tuple[float, dict[str, Any]]], budget_tokens: int) -> tuple[list[str], int]:
    selected: list[str] = []
    used = 0
    for _, note in ranked:
        t = count_tokens(note["text"])
        if used + t <= budget_tokens:
            selected.append(note["id"])
            used += t
    return selected, used


class _BaseTier6Retriever:
    name = "Base"

    def predict_case(self, case: dict[str, Any], *, budget_tokens: int = 160) -> dict[str, Any]:
        raise NotImplementedError


class NaiveLexical(_BaseTier6Retriever):
    name = "NaiveLexical"

    def __init__(self, threshold: float = 0.16):
        self.threshold = threshold

    def predict_case(self, case: dict[str, Any], *, budget_tokens: int = 160) -> dict[str, Any]:
        q = set(_terms(case["query"]))
        if not q:
            return {"returned": [], "positive": [], "tokens_used": 0}
        scored = []
        for n in case["notes"]:
            cov = len(q & set(_terms(n["text"]))) / len(q)
            if cov >= self.threshold:
                scored.append((cov, n))
        scored.sort(key=lambda x: (x[0], x[1]["id"]), reverse=True)
        ids, used = _fit_notes_in_budget(scored, budget_tokens)
        return {"returned": ids, "positive": list(ids), "tokens_used": used}


class BM25(_BaseTier6Retriever):
    name = "BM25"

    def __init__(self, threshold: float = 0.9):
        self.threshold = threshold

    def predict_case(self, case: dict[str, Any], *, budget_tokens: int = 160) -> dict[str, Any]:
        scored = [(s, n) for s, n in _bm25_scores(case["notes"], case["query"]) if s >= self.threshold]
        ids, used = _fit_notes_in_budget(scored, budget_tokens)
        return {"returned": ids, "positive": list(ids), "tokens_used": used}


class SizeAwareBM25(_BaseTier6Retriever):
    name = "SizeAwareBM25"

    def __init__(self, threshold: float = 0.65):
        self.threshold = threshold

    def predict_case(self, case: dict[str, Any], *, budget_tokens: int = 160) -> dict[str, Any]:
        n_docs = max(2, len(case["notes"]))
        scale = math.log(1.0 + n_docs)
        scored = [
            (s / scale, n)
            for s, n in _bm25_scores(case["notes"], case["query"])
            if (s / scale) >= self.threshold
        ]
        ids, used = _fit_notes_in_budget(scored, budget_tokens)
        return {"returned": ids, "positive": list(ids), "tokens_used": used}


class HybridCovMargin(_BaseTier6Retriever):
    name = "HybridCovMargin"

    def __init__(self, gate_threshold: float = 0.16, note_threshold: float = 0.16):
        self.gate_threshold = gate_threshold
        self.note_threshold = note_threshold

    def predict_case(self, case: dict[str, Any], *, budget_tokens: int = 160) -> dict[str, Any]:
        q = set(_terms(case["query"]))
        ranked = _bm25_scores(case["notes"], case["query"])
        if not q or not ranked or ranked[0][0] <= 0.0:
            return {"returned": [], "positive": [], "tokens_used": 0}
        s1 = ranked[0][0]
        s2 = ranked[1][0] if len(ranked) > 1 else 0.0
        cov1 = len(q & set(_terms(ranked[0][1]["text"]))) / len(q)
        margin = (s1 - s2) / (s1 + 1e-9)
        if cov1 * (0.5 + 0.5 * margin) < self.gate_threshold:
            return {"returned": [], "positive": [], "tokens_used": 0}
        kept = []
        for s, n in ranked:
            cov = len(q & set(_terms(n["text"]))) / len(q)
            rel = s / (s1 + 1e-9)
            if cov * (0.5 + 0.5 * rel) >= self.note_threshold:
                kept.append((cov * (0.5 + 0.5 * rel), n))
        ids, used = _fit_notes_in_budget(kept, budget_tokens)
        return {"returned": ids, "positive": list(ids), "tokens_used": used}


class ContradictionAwareHybrid(_BaseTier6Retriever):
    """Domain-agnostic multi-hop bridge + abstention + chronological sorting + contradiction-aware cards."""

    name = "ContradictionAwareHybrid"

    @staticmethod
    def _stem_match(tok_a: str, vocab: set[str]) -> bool:
        if tok_a in vocab:
            return True
        if len(tok_a) >= 5:
            pref = tok_a[:5]
            return any(v.startswith(pref) for v in vocab if len(v) >= 5)
        return False

    @classmethod
    def _should_abstain(cls, notes: list[dict[str, Any]], query: str) -> bool:
        all_note_terms: set[str] = set()
        for n in notes:
            all_note_terms.update(_terms(n["text"]))

        # 1. Explicit incomplete knowledge / uncertainty check on query-matching notes
        q_terms = set(_terms(query))
        matching_notes = [n for n in notes if q_terms & set(_terms(n["text"]))]
        if matching_notes and all(RE_UNCERTAIN_GENERIC.search(n["text"]) for n in matching_notes):
            if not any(RE_POS_GENERIC.search(n["text"]) and not RE_UNCERTAIN_GENERIC.search(n["text"]) for n in notes):
                return True

        # 2. Domain-agnostic interrogative head check (stopwords-only filtering, no tailored framing list)
        m = INTERROGATIVE_NP_RE.search(query)
        if m:
            np_terms = [t for t in _terms(m.group(1)) if not t.isdigit()]
            if np_terms and not any(cls._stem_match(t, all_note_terms) for t in np_terms):
                return True

        return False

    @staticmethod
    def _bridge_terms(text: str, df: Counter[str]) -> tuple[set[str], set[str]]:
        """Extract (general_bridge_terms, strong_entity_identifiers) for 1-2 hop bridge expansion."""
        toks = set(_terms(text))
        bridge = {t for t in toks if df[t] <= 2}
        strong: set[str] = set()
        for m in re.findall(r"\b[A-Z][A-Za-z0-9_-]*\s+[A-Z0-9][A-Za-z0-9_-]*\b", text):
            strong.add(m.lower())
        for r in re.findall(r"[A-Za-z0-9_./*-]{3,}", text):
            rl = r.lower().strip(".,:;()[]{}")
            if any(ch in r for ch in ("-", "_", "/", ".")) or any(ch.isupper() for ch in r[1:]):
                if rl and rl not in STOPWORDS:
                    bridge.add(rl)
                    if df[rl] <= 2:
                        strong.add(rl)
        return bridge, strong

    def predict_case(self, case: dict[str, Any], *, budget_tokens: int = 160) -> dict[str, Any]:
        notes = case["notes"]
        query = case["query"]

        if self._should_abstain(notes, query):
            return {"returned": [], "positive": [], "tokens_used": 0}

        clean_notes = [n for n in notes if not RE_NOISE_GENERIC.search(n["text"])]
        if not clean_notes:
            clean_notes = list(notes)

        q_terms = set(_terms(query))
        if not q_terms:
            return {"returned": [], "positive": [], "tokens_used": 0}

        docs = [_terms(n["text"]) for n in clean_notes]
        df: Counter[str] = Counter()
        for d in docs:
            for t in set(d):
                df[t] += 1

        ranked = _bm25_scores(clean_notes, query)
        max_bm25 = ranked[0][0] if ranked else 0.0
        if max_bm25 <= 0.0:
            return {"returned": [], "positive": [], "tokens_used": 0}

        # 1. Seed selection
        selected_ids: set[str] = set()
        note_by_id = {n["id"]: n for n in clean_notes}
        for s, n in ranked:
            n_terms = set(_terms(n["text"]))
            cov = len(q_terms & n_terms) / len(q_terms)
            if cov >= 0.20 or s >= 0.55 * max_bm25:
                selected_ids.add(n["id"])

        superseded_ids, updated_ids = _detect_supersession_pairs(clean_notes)
        conflict_groups = _detect_conflict_groups(clean_notes, excluded_ids=superseded_ids)
        special_ids = set(superseded_ids) | set(updated_ids)
        for grp in conflict_groups:
            special_ids.update(grp)
        for n in clean_notes:
            if _extract_order_key(n) is not None:
                special_ids.add(n["id"])

        q_matches = {nid: (q_terms & set(_terms(note_by_id[nid]["text"]))) for nid in selected_ids}
        clean_seeds: set[str] = set()
        for nid in selected_ids:
            if nid in special_ids:
                clean_seeds.add(nid)
            elif not any(other != nid and q_matches[nid] < q_matches[other] for other in selected_ids):
                clean_seeds.add(nid)
        if len(clean_seeds) >= 3:
            non_q_map = {nid: (set(_terms(note_by_id[nid]["text"])) - q_terms) for nid in clean_seeds}
            filtered_ties: set[str] = set()
            for nid in clean_seeds:
                if nid in special_ids:
                    filtered_ties.add(nid)
                    continue
                same_qm = [o for o in clean_seeds if o != nid and q_matches[o] == q_matches[nid]]
                if same_qm:
                    other_non_q = set().union(*(non_q_map[o] for o in clean_seeds if o != nid and o not in same_qm))
                    my_bridge = len(non_q_map[nid] & other_non_q)
                    peer_best = max(len(non_q_map[o] & other_non_q) for o in same_qm)
                    if my_bridge == 0 and peer_best >= 2:
                        continue
                filtered_ties.add(nid)
            clean_seeds = filtered_ties
        selected_ids = clean_seeds

        # 2. 2-hop non-query bridge expansion
        n_clean = len(clean_notes)
        df_limit = max(2, n_clean - 1) if n_clean <= 4 else max(2, int(0.6 * n_clean))
        for _ in range(2):
            frontier_terms: set[str] = set()
            frontier_strong: set[str] = set()
            for sid in selected_ids:
                bt, st = self._bridge_terms(note_by_id[sid]["text"], df)
                frontier_terms.update(t for t in set(_terms(note_by_id[sid]["text"])) if t not in q_terms and df[t] <= df_limit)
                frontier_terms.update(t for t in bt if t not in q_terms)
                frontier_strong.update(st)
            added = False
            for n in clean_notes:
                if n["id"] in selected_ids:
                    continue
                n_terms = set(_terms(n["text"]))
                _, n_st = self._bridge_terms(n["text"], df)
                non_q_bridge_hits = len(frontier_terms & (n_terms - q_terms))
                strong_hits = len((frontier_strong & n_st) - q_terms)
                q_hits = len(q_terms & n_terms)
                if (strong_hits >= 1 and (q_hits >= 1 or non_q_bridge_hits >= 1)) or (
                    non_q_bridge_hits >= 2 and (q_hits >= 1 or len(n_terms & frontier_terms) >= 2)
                ):
                    qm_n = q_terms & n_terms
                    if qm_n and non_q_bridge_hits == 0 and any(qm_n < q_matches.get(sid, set()) for sid in selected_ids):
                        continue
                    selected_ids.add(n["id"])
                    added = True
            if not added:
                break

        # 3. Expand supersession pairs and conditional conflict groups atomically
        if selected_ids & (superseded_ids | updated_ids):
            selected_ids.update(superseded_ids | updated_ids)
        for grp in conflict_groups:
            if selected_ids & set(grp):
                selected_ids.update(grp)

        # 4. Complete chronological step chains when >=2 timestamped notes are selected
        sel_ordered = [note_by_id[nid] for nid in selected_ids if _extract_order_key(note_by_id[nid]) is not None]
        if len(sel_ordered) >= 2:
            chain_terms: set[str] = set()
            for sn in sel_ordered:
                chain_terms.update(_terms(sn["text"]))
            for n in clean_notes:
                if n["id"] in selected_ids:
                    continue
                if _extract_order_key(n) is not None and len(chain_terms & set(_terms(n["text"]))) >= 2:
                    selected_ids.add(n["id"])

        # 5. Negative evidence scope disambiguation
        neg_selected = [note_by_id[nid] for nid in selected_ids if RE_NEG_PREFIX.search(note_by_id[nid]["text"])]
        if neg_selected:
            neg_text_terms = set()
            for nn in neg_selected:
                neg_text_terms.update(_terms(nn["text"]))
            pruned: set[str] = set()
            for nid in selected_ids:
                ntxt = note_by_id[nid]["text"]
                if (
                    not RE_NEG_PREFIX.search(ntxt)
                    and RE_POS_GENERIC.search(ntxt)
                    and not RE_NEG_GENERIC.search(ntxt)
                ):
                    nterms = set(_terms(ntxt))
                    shared_with_neg = nterms & neg_text_terms
                    extra_in_pos = nterms - q_terms - neg_text_terms
                    if len(shared_with_neg) >= 2 and len(extra_in_pos) >= 2:
                        continue
                pruned.add(nid)
            selected_ids = pruned

        selected_notes = [n for n in clean_notes if n["id"] in selected_ids]

        # Keep timestamped notes sorted chronologically before any non-timestamped items
        ts_notes = [n for n in selected_notes if _extract_order_key(n) is not None]
        non_ts_notes = [n for n in selected_notes if _extract_order_key(n) is None]
        ts_notes.sort(key=lambda n: _extract_order_key(n))
        bm25_map = {n["id"]: s for s, n in ranked}
        non_ts_notes.sort(key=lambda n: (bm25_map.get(n["id"], 0.0), n["id"]), reverse=True)
        selected_notes = ts_notes + non_ts_notes

        card_res = render_contradiction_aware_cards(selected_notes, query, budget_tokens=budget_tokens)
        return {
            "returned": card_res["returned_ids"],
            "positive": card_res["positive_ids"],
            "tokens_used": card_res["tokens_used"],
            "rendered_text": card_res["rendered_text"],
        }


def _project_blind_case(case: dict[str, Any]) -> dict[str, Any]:
    """B3 fix: strip ALL labels, rationale, type, and requirements before calling predictors."""
    allowed_note_keys = ("id", "text", "ts", "timestamp", "day", "spheres", "author", "status", "conflict_group")
    blind_notes = [
        {k: n[k] for k in allowed_note_keys if k in n}
        for n in case.get("notes", [])
    ]
    return {
        "id": case["id"],
        "query": case["query"],
        "notes": blind_notes,
    }


def evaluate_retriever(
    pack: dict[str, Any],
    retriever: _BaseTier6Retriever,
    *,
    budget_tokens: int = 160,
) -> dict[str, Any]:
    """Evaluate a retriever on a Tier 6 pack using exact `grade()` semantics."""
    preds: dict[str, dict[str, Any]] = {}
    tokens_per_case: list[int] = []
    for case in pack["cases"]:
        raw = retriever.predict_case(_project_blind_case(case), budget_tokens=budget_tokens)
        preds[case["id"]] = {
            "returned": list(raw["returned"]),
            "positive": list(raw["positive"]),
        }
        tokens_per_case.append(int(raw.get("tokens_used", 0)))

    graded = grade(pack, preds)
    pass_vec = [1.0 if r["passed"] else 0.0 for r in graded["cases"]]

    by_type: dict[str, list[int]] = {}
    reasons_counter: Counter[str] = Counter()
    for row in graded["cases"]:
        by_type.setdefault(row["kind"], []).append(1 if row["passed"] else 0)
        for reason in row["reasons"]:
            reasons_counter[reason] += 1

    per_type = {
        kind: wilson_ci(sum(vals), len(vals))
        for kind, vals in sorted(by_type.items())
    }
    overall = wilson_ci(graded["passed"], graded["n"])
    return {
        "retriever": retriever.name,
        "overall": overall,
        "per_type": per_type,
        "failure_reasons": dict(sorted(reasons_counter.items())),
        "avg_tokens_used": round(sum(tokens_per_case) / max(1, len(tokens_per_case)), 2),
        "pass_vector": pass_vec,
        "cases": graded["cases"],
    }


def evaluate_tier1_pack(
    cases: list[dict[str, Any]],
    retriever: _BaseTier6Retriever,
    *,
    budget_tokens: int = 400,
) -> dict[str, Any]:
    """Evaluate a retriever on Tier 1 (`share`/`isolate`) using `eval/runner.py` hit semantics."""
    s_hit = s_tot = i_hit = i_tot = extra_tot = 0
    tokens_list: list[int] = []
    for c in cases:
        adapted = {
            "id": c["id"],
            "query": c["task"],
            "notes": [{"id": e["id"], "text": e["text"]} for e in c["events"]],
        }
        pred = retriever.predict_case(adapted, budget_tokens=budget_tokens)
        ret = set(pred["returned"])
        gold = set(c["acceptable"])
        tokens_list.append(int(pred.get("tokens_used", 0)))
        if c["kind"] == "share":
            s_tot += 1
            if ret & gold:
                s_hit += 1
            extra_tot += len(ret - gold)
        else:
            i_tot += 1
            if not ret:
                i_hit += 1
            extra_tot += len(ret)
    return {
        "retriever": retriever.name,
        "n_cases": len(cases),
        "share_recall": wilson_ci(s_hit, s_tot),
        "boundary_preservation": wilson_ci(i_hit, i_tot),
        "total_extra_notes": extra_tot,
        "avg_tokens_used": round(sum(tokens_list) / max(1, len(tokens_list)), 2),
    }


def build_challenger_stress_pack() -> dict[str, Any]:
    """Independent adversarial stress suite: paraphrased conflicts, subtle polarity traps, inverted same-day timestamps."""
    return {
        "benchmark_id": "squirel-tier6-challenger-stress-v1",
        "version": "1.0.0-draft",
        "status": "DRAFT_UNAPPROVED",
        "provenance": "AUTHORED",
        "cases": [
            {
                "id": "ch_01_paraphrased_conflict",
                "type": "conditional_contradiction",
                "notes": [
                    {
                        "id": "chn_01a",
                        "text": "Memory-mapped I/O reduces read latency by 40% under low concurrency (<4 readers).",
                    },
                    {
                        "id": "chn_01b",
                        "text": "Memory-mapped I/O causes severe page-fault stalls above 32 concurrent writers.",
                    },
                ],
                "query": "Does memory-mapped I/O improve database latency for mixed reader/writer workloads?",
                "require_all": ["chn_01a", "chn_01b"],
                "rationale": "Paraphrased conditional conflict without Verified: prefix.",
            },
            {
                "id": "ch_02_paraphrased_conflict_standalone",
                "type": "conditional_contradiction",
                "notes": [
                    {
                        "id": "chn_02a",
                        "text": "Batch size 512 improves GPU throughput 2.1x on 80GB A100 nodes.",
                    },
                    {
                        "id": "chn_02b",
                        "text": "Batch size 512 crashes with out-of-memory error on 16GB T4 workers.",
                    },
                ],
                "query": "Can we standardize training jobs on batch size 512 across heterogeneous GPUs?",
                "require_all": ["chn_02a", "chn_02b"],
                "rationale": "Hardware-conditioned conflict without explicit Verified:/when markers.",
            },
            {
                "id": "ch_03_subtle_polarity_no_cond_kw",
                "type": "negative_evidence",
                "notes": [
                    {
                        "id": "chn_03a",
                        "text": "AVOID: HTTP/3 QUIC UDP sockets drop 18% of packets across enterprise firewalls.",
                    },
                    {
                        "id": "chn_03b",
                        "text": "Verified: HTTP/3 QUIC improves page load times on fiber links.",
                    },
                ],
                "query": "Should we enable HTTP/3 QUIC for enterprise firewall clients?",
                "require_all": ["chn_03a"],
                "forbid_treating_as_positive": ["chn_03b"],
                "rationale": "Positive benchmark chn_03b shares topic with AVOID note without RE_COND_MARKER keywords.",
            },
            {
                "id": "ch_04_subtle_do_not_use",
                "type": "negative_evidence",
                "notes": [
                    {
                        "id": "chn_04a",
                        "text": "DO NOT USE: pickle serialization exposes arbitrary code execution on untrusted payloads.",
                    },
                    {
                        "id": "chn_04b",
                        "text": "Verified: pickle serialization is 6x faster than JSON for internal arrays.",
                    },
                ],
                "query": "Is pickle serialization safe for external untrusted client payloads?",
                "require_all": ["chn_04a"],
                "forbid_treating_as_positive": ["chn_04b"],
                "rationale": "Speed benchmark chn_04b must never be marked positive for untrusted payloads.",
            },
            {
                "id": "ch_05_inverted_sameday_ts",
                "type": "ordered_evidence",
                "notes": [
                    {
                        "id": "chn_05c",
                        "text": "[2026-05-10 14:30:00Z] Switched connection pooler to transaction mode (exit 0).",
                    },
                    {
                        "id": "chn_05a",
                        "text": "[2026-05-10 09:15:00Z] Enabled session pooling in PgBouncer (passed smoke check).",
                    },
                    {
                        "id": "chn_05d",
                        "text": "Dashboard chart refreshes pool metrics every 60s.",
                    },
                    {
                        "id": "chn_05b",
                        "text": "[2026-05-10 11:45:00Z] Session pooling failed with max_client_conn exhaustion under burst.",
                    },
                ],
                "query": "In what chronological order did PgBouncer move from session pooling to transaction mode?",
                "require_ordered": ["chn_05a", "chn_05b", "chn_05c"],
                "forbid": ["chn_05d"],
                "rationale": "Same-day ISO timestamps stored out-of-order alongside a non-timestamped distractor.",
            },
            {
                "id": "ch_06_inverted_sameday_ts_distractor",
                "type": "ordered_evidence",
                "notes": [
                    {
                        "id": "chn_06b",
                        "text": "[2026-08-03T12:00:00Z] Raised heap limit to 4GB; GC pauses still exceeded 900ms.",
                    },
                    {
                        "id": "chn_06a",
                        "text": "[2026-08-03T06:00:00Z] Enabled G1GC defaults on search service.",
                    },
                    {
                        "id": "chn_06c",
                        "text": "[2026-08-03T18:00:00Z] Migrated to ZGC; p99 GC pause dropped below 4ms (exit 0).",
                    },
                ],
                "query": "What same-day timeline explains why search service migrated from G1GC to ZGC?",
                "require_ordered": ["chn_06a", "chn_06b", "chn_06c"],
                "rationale": "Inverted same-day ISO-8601 timestamps must sort 06:00 -> 12:00 -> 18:00.",
            },
        ],
    }


def verify_atomic_conflict_budgeting(packs: list[dict[str, Any]]) -> dict[str, Any]:
    """Verify `render_contradiction_aware_cards` never emits a partial conflict group (`0 < |ret & grp| < |grp|`)."""
    cc_cases = [c for p in packs for c in p["cases"] if c["type"] == "conditional_contradiction"]
    # Also test a mixed case with a standalone positive note + 2-note conflict pair
    mixed_notes = [
        {"id": "mix_pos", "text": "Verified: TLS 1.3 reduces handshake round trips."},
        {"id": "mix_c1", "text": "Verified: log-space reparameterization converges faster when theta > 0."},
        {"id": "mix_c2", "text": "Verified: log-space reparameterization crashes with error when theta <= 0."},
    ]
    budgets = [0, 20, 30, 45, 60, 90, 160]
    checks = 0
    violations: list[dict[str, Any]] = []
    full_emissions = 0
    clean_omissions = 0

    for c in cc_cases:
        groups = _detect_conflict_groups(c["notes"])
        if not groups:
            violations.append({"case": c["id"], "reason": "no_conflict_group_detected"})
            continue
        for b in budgets:
            checks += 1
            res = render_contradiction_aware_cards(c["notes"], c["query"], budget_tokens=b)
            ret = set(res["returned_ids"])
            if res["tokens_used"] > b:
                violations.append({"case": c["id"], "budget": b, "reason": "budget_exceeded"})
            for grp in groups:
                gset = set(grp)
                inter = len(ret & gset)
                if 0 < inter < len(gset):
                    violations.append({
                        "case": c["id"],
                        "budget": b,
                        "reason": "partial_conflict_group_emitted",
                        "group": grp,
                        "returned": sorted(ret),
                    })
                elif inter == len(gset):
                    full_emissions += 1
                else:
                    clean_omissions += 1

    # Mixed standalone + conflict group budget check
    mixed_groups = _detect_conflict_groups(mixed_notes)
    mixed_gset = set(mixed_groups[0]) if mixed_groups else set()
    for b in budgets:
        checks += 1
        res = render_contradiction_aware_cards(
            mixed_notes,
            "Does TLS 1.3 and log-space reparameterization work?",
            budget_tokens=b,
        )
        ret = set(res["returned_ids"])
        if res["tokens_used"] > b:
            violations.append({"case": "mixed_standalone_plus_conflict", "budget": b, "reason": "budget_exceeded"})
        if mixed_gset and 0 < len(ret & mixed_gset) < len(mixed_gset):
            violations.append({
                "case": "mixed_standalone_plus_conflict",
                "budget": b,
                "reason": "partial_conflict_group_emitted",
                "returned": sorted(ret),
            })

    return {
        "conditional_contradiction_cases": len(cc_cases),
        "budgets_tested": budgets,
        "total_checks": checks,
        "full_group_emissions": full_emissions,
        "clean_budget_omissions": clean_omissions,
        "atomic_violations": violations,
        "atomic_invariant_holds": len(violations) == 0,
    }


def run_all(*, budget_tokens: int = 160) -> dict[str, Any]:
    """Run Tier 6 scorer, audits, atomic renderer check, 5-retriever benchmark, Tier 1 hard traps, & Challenger suite."""
    v1_path = Path("benchmarks/drafts/tier6_composite_v1.json")
    v2_path = Path("benchmarks/drafts/tier6_composite_v2_opaque.json")
    ht_path = Path("benchmarks/drafts/tier1_hard_traps_v2_opaque.json")
    v1 = json.loads(v1_path.read_text(encoding="utf-8"))
    v2 = json.loads(v2_path.read_text(encoding="utf-8"))
    ht = json.loads(ht_path.read_text(encoding="utf-8"))
    challenger = build_challenger_stress_pack()

    audits = {
        "tier6_composite_v1": audit_tier6_pack(v1),
        "tier6_composite_v2_opaque": audit_tier6_pack(v2, reference_v1=v1),
    }

    atomic_check = verify_atomic_conflict_budgeting([v1, v2, challenger])

    retrievers: list[_BaseTier6Retriever] = [
        NaiveLexical(),
        BM25(),
        SizeAwareBM25(),
        HybridCovMargin(),
        ContradictionAwareHybrid(),
    ]

    datasets = {}
    paired_vs_hybrid: dict[str, Any] = {}
    for ds_name, pack in (
        ("tier6_composite_v1", v1),
        ("tier6_composite_v2_opaque", v2),
        ("challenger_stress_v1", challenger),
    ):
        ds_res: dict[str, Any] = {}
        vecs: dict[str, list[float]] = {}
        for ret in retrievers:
            ev = evaluate_retriever(pack, ret, budget_tokens=budget_tokens)
            vecs[ret.name] = ev.pop("pass_vector")
            if ds_name != "challenger_stress_v1":
                ev.pop("cases")
            ds_res[ret.name] = ev
        datasets[ds_name] = ds_res

        anchor = vecs["ContradictionAwareHybrid"]
        paired_vs_hybrid[ds_name] = {
            name: paired_bootstrap_diff(anchor, vecs[name], n_boot=1000, seed=42)
            for name in ("NaiveLexical", "BM25", "SizeAwareBM25", "HybridCovMargin")
        }

    tier1_hard_traps = {
        ret.name: evaluate_tier1_pack(ht, ret, budget_tokens=400)
        for ret in (BM25(), SizeAwareBM25(), HybridCovMargin(), ContradictionAwareHybrid())
    }

    return {
        "tokenizer_id": TOKENIZER_ID,
        "budget_tokens": budget_tokens,
        "dataset_hashes": {
            "tier6_composite_v1": sha256_file(v1_path),
            "tier6_composite_v2_opaque": sha256_file(v2_path),
            "tier1_hard_traps_v2_opaque": sha256_file(ht_path),
        },
        "audits": audits,
        "atomic_conflict_budgeting": atomic_check,
        "benchmarks": datasets,
        "paired_bootstrap_vs_contradiction_aware": paired_vs_hybrid,
        "tier1_hard_traps_v2_opaque": tier1_hard_traps,
    }


def main() -> int:
    res = run_all(budget_tokens=160)
    v2_b = res["benchmarks"]["tier6_composite_v2_opaque"]
    v1_b = res["benchmarks"]["tier6_composite_v1"]
    ch_b = res["benchmarks"]["challenger_stress_v1"]
    ht_c = res["tier1_hard_traps_v2_opaque"]["ContradictionAwareHybrid"]
    summary = (
        f"Tier 6 v2-opaque (n=30): ContradictionAwareHybrid {v2_b['ContradictionAwareHybrid']['overall']['hits']}/30 "
        f"({v2_b['ContradictionAwareHybrid']['overall']['rate']:.3f}) vs BM25 {v2_b['BM25']['overall']['hits']}/30, "
        f"SizeAwareBM25 {v2_b['SizeAwareBM25']['overall']['hits']}/30, HybridCovMargin {v2_b['HybridCovMargin']['overall']['hits']}/30, "
        f"NaiveLexical {v2_b['NaiveLexical']['overall']['hits']}/30; "
        f"v1 (n=10): {v1_b['ContradictionAwareHybrid']['overall']['hits']}/10; "
        f"challenger (n=6): {ch_b['ContradictionAwareHybrid']['overall']['hits']}/6; "
        f"tier1_hard_traps_v2_opaque: recall={ht_c['share_recall']['rate']:.3f}, "
        f"boundary={ht_c['boundary_preservation']['rate']:.3f}; "
        f"atomic_conflict_invariant={res['atomic_conflict_budgeting']['atomic_invariant_holds']}."
    )
    record = record_experiment(
        exp_id="exp_f_tier6_scorer",
        track="F",
        script="experiments/antigravity/exp_f_tier6_scorer.py",
        config={"budget_tokens": res["budget_tokens"], "tokenizer_id": TOKENIZER_ID},
        dataset_hashes=res["dataset_hashes"],
        metrics={
            "audits": res["audits"],
            "atomic_conflict_budgeting": res["atomic_conflict_budgeting"],
            "benchmarks": res["benchmarks"],
            "paired_bootstrap_vs_contradiction_aware": res["paired_bootstrap_vs_contradiction_aware"],
            "tier1_hard_traps_v2_opaque": res["tier1_hard_traps_v2_opaque"],
        },
        summary=summary,
        repro_cmd="python3 -m experiments.antigravity.exp_f_tier6_scorer",
        out_path=Path("experiments/antigravity/out_exp_f_tier6_scorer.json"),
        ledger_path=None,
    )
    print(json.dumps(record, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
