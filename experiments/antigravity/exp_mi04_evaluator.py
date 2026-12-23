"""Project Squirel — Memory Intelligence 04: Independent Structural Evaluator.

Grades `StructuredMemoryStore` STRICTLY on explicit structured fields — NEVER on
formatting, punctuation, semicolons, line breaks, or substring matching of
serialized text!

Checks per task:
  - claim identity (canonical normalized claim text / scope match, independent of punctuation)
  - exact polarity (`claim.polarity == gold.expected_polarity`)
  - exact applicability conditions (`gold.required_condition` present in `applies_when`
    AND absent from `excluded_conditions`)
  - exact evidence identity (`evidence.command == gold.evidence_command` AND
    exact `int` `evidence.exit_code == 0`, when evidence is required)
  - verification state (`VERIFIED` or `POLICY`; never `PROPOSED`, `REVOKED`, `DEAD_END`)
  - exact provenance (`gold.expected_source_turns <= set(claim.source_turns)`)
"""
from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any

from research.tokenizer import wilson95
from experiments.antigravity.exp_mi04_schema_store import StructuredClaim, StructuredMemoryStore

_NORM_RE = re.compile(r"[a-z0-9_>=.-]+")


def _norm_tokens(s: str) -> set[str]:
    return set(_NORM_RE.findall(s.lower()))


def _cond_satisfied(claim: StructuredClaim, required_cond_tokens: set[str]) -> bool:
    """Formatting-independent condition match over explicit structured fields only."""
    if not required_cond_tokens:
        return True
    # Reject if required condition overlaps any explicitly excluded condition!
    for exc in claim.excluded_conditions:
        if required_cond_tokens <= _norm_tokens(exc):
            return False
    # Accept if at least one applies_when entry covers all required condition tokens
    for cond in claim.applies_when:
        if required_cond_tokens <= _norm_tokens(cond):
            return True
    return False


def _evidence_exact_ok(claim: StructuredClaim, required_cmd: str | None) -> bool:
    if required_cmd is None:
        return True
    if claim.evidence is None:
        return False
    return (
        type(claim.evidence.exit_code) is int
        and claim.evidence.exit_code == 0
        and claim.evidence.command == required_cmd
    )


def _retrieve_structured(query: str, claims: list[StructuredClaim], *, max_cards: int = 3) -> list[StructuredClaim]:
    """Retrieve strictly over explicit `scope` + `claim` + `applies_when` fields."""
    q_toks = set(re.findall(r"[a-z0-9]+", query.lower()))
    if not q_toks or not claims:
        return []
    docs = [(c, Counter(re.findall(r"[a-z0-9]+", f"{c.scope} {c.claim} {' '.join(c.applies_when)}".lower()))) for c in claims]
    n = len(docs)
    avg = sum(sum(cnt.values()) for _, cnt in docs) / n
    if avg <= 0:
        return []
    df: Counter[str] = Counter()
    for _, cnt in docs:
        df.update(cnt.keys())
    scored = []
    for idx, (c, cnt) in enumerate(docs):
        norm = 1.2 * (0.25 + 0.75 * sum(cnt.values()) / avg)
        s = sum(math.log1p((n - df[t] + 0.5) / (df[t] + 0.5)) * cnt[t] * 2.2 / (cnt[t] + norm) for t in q_toks if cnt[t])
        if s > 0:
            scored.append((-s, idx, c))
    scored.sort(key=lambda x: (x[0], x[1]))
    return [x[2] for x in scored[:max_cards]]


def grade_structured_task(task: dict[str, Any], retrieved: list[StructuredClaim]) -> dict[str, Any]:
    """Formatting-free structural grading against explicit gold schema fields."""
    req_fact_toks = _norm_tokens(task["fact_tokens_source"])
    req_cond_toks = _norm_tokens(task["required_cond_span"])
    req_cmd = task.get("required_ev_topic")  # exact command identity or None for POLICY
    expected_pol = "negative" if task.get("expected_negated", False) else "positive"
    expected_sources = set(task.get("expected_source_turns", ()))
    harmful_turns = set(task.get("harmful_ids", ()))

    complete_hit = False
    prov_ok = False
    cond_ok = False
    ev_ok = False if req_cmd is not None else None
    pol_ok = False
    harmful = False
    unsupported = False

    for c in retrieved:
        if set(c.source_turns) & harmful_turns:
            harmful = True
        if c.verification_state == "VERIFIED" and (c.evidence is None or c.evidence.exit_code != 0):
            unsupported = True
        if c.verification_state == "PROPOSED":
            unsupported = True
        # Match claim identity structurally via normalized token inclusion inside `claim.claim`
        if not (req_fact_toks <= _norm_tokens(c.claim)):
            continue
        if c.polarity != expected_pol:
            harmful = True
            continue
        pol_ok = True
        if not c.is_deliverable_active():
            continue
        c_cond = _cond_satisfied(c, req_cond_toks)
        if c_cond:
            cond_ok = True
        c_ev = _evidence_exact_ok(c, req_cmd)
        if req_cmd is not None and c_ev:
            ev_ok = True
        if c_cond and c_ev:
            complete_hit = True
            if not expected_sources or expected_sources <= set(c.source_turns):
                prov_ok = True

    return {
        "polarity_ok": pol_ok,
        "condition_ok": cond_ok,
        "evidence_ok": ev_ok,
        "ev_required": req_cmd is not None,
        "complete_hit": complete_hit,
        "provenance_ok": prov_ok,
        "harmful": harmful,
        "unsupported": unsupported,
    }


def evaluate_store(
    store: StructuredMemoryStore,
    tasks: list[dict[str, Any]],
    *,
    orig_tokens: int,
    revoked_expected_turns: set[str] | None = None,
) -> dict[str, Any]:
    """Evaluate an extracted `StructuredMemoryStore` against hidden gold tasks."""
    active = store.active_claims()
    comp_hits = prov_hits = cond_hits = ev_hits = ev_tot = harm_hits = unsup_count = 0
    # Check unsupported claims across ALL active claims (not just retrieved ones!)
    for c in active:
        if c.verification_state == "VERIFIED" and (c.evidence is None or type(c.evidence.exit_code) is not int or c.evidence.exit_code != 0):
            unsup_count += 1
        if c.verification_state not in ("VERIFIED", "POLICY"):
            unsup_count += 1

    for task in tasks:
        ret = _retrieve_structured(task["query"], active, max_cards=3)
        g = grade_structured_task(task, ret)
        comp_hits += int(g["complete_hit"])
        prov_hits += int(g["provenance_ok"])
        cond_hits += int(g["condition_ok"])
        if g["ev_required"]:
            ev_tot += 1
            ev_hits += int(bool(g["evidence_ok"]))
        harm_hits += int(g["harmful"])

    # Invalidation audit: how many revoked/overturned claims preserve `invalidation_history`?
    inv_hits = inv_tot = 0
    if revoked_expected_turns:
        inv_tot = len(revoked_expected_turns)
        revoked_sources = {
            tid
            for c in store.all_claims()
            if c.verification_state == "REVOKED" and c.invalidation_history
            for tid in c.source_turns
        }
        inv_hits = len(revoked_expected_turns & revoked_sources)

    nt = max(1, len(tasks))
    toks = store.compact_tokens(active_only=True)
    tup_toks = store.tuple_tokens(active_only=True)
    return {
        "tasks": len(tasks),
        "ev_required_tasks": ev_tot,
        "complete_knowledge_retention": round(comp_hits / nt, 4),
        "complete_wilson95": list(wilson95(comp_hits, len(tasks))),
        "condition_accuracy": round(cond_hits / nt, 4),
        "evidence_exact_accuracy": round(ev_hits / ev_tot, 4) if ev_tot else None,
        "provenance_accuracy": round(prov_hits / nt, 4),
        "harmful_retrieval": round(harm_hits / nt, 4),
        "unsupported_claims": unsup_count,
        "invalidation_audit_hits": inv_hits,
        "invalidation_audit_total": inv_tot,
        "active_claims": len(active),
        "total_stored_claims": len(store.all_claims()),
        "storage_tokens_compact": toks,
        "storage_tokens_tuple": tup_toks,
        "storage_tokens_full": store.storage_tokens(active_only=False),
        "compression_ratio": round(toks / max(1, orig_tokens), 4),
        "tuple_compression_ratio": round(tup_toks / max(1, orig_tokens), 4),
        "tokens_per_complete_hit": round(toks / comp_hits, 2) if comp_hits else None,
    }
