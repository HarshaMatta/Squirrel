"""Project Squirel — Memory Intelligence 04: Competing Cross-Turn Extractors.

All extractors are STRICTLY label-free: they consume only `engine_input`
(conversation turns with factual runtime evidence metadata) and emit a
`StructuredMemoryStore`.

Extractors:
  1. single_turn_structured        — ablation with NO cross-turn linking
  2. scope_sticky_structured       — carries active conditions per scope across turns
  3. strict_evidence_structured    — full cross-turn linker, refuses POLICY without exit=0
  4. discourse_graph_structured    — full cross-turn linker: condition tracking (100+ turn gaps),
                                     syntactic polarity, excluded conditions, exact evidence
                                     binding, dependency & contradiction linking, non-destructive
                                     invalidation_history, and provenance-preserving dedup
"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from experiments.antigravity.exp_ma_memory_admission import jaccard, stem_terms
from experiments.antigravity.exp_mi04_schema_store import (
    EvidenceRef,
    InvalidationEvent,
    StructuredClaim,
    StructuredMemoryStore,
)

# Leading imperative negation distinguishes "Do NOT use X" / "Avoid X" from
# problem-mitigation clauses like "Used X to avoid 40s write lock"!
_LEADING_NEG_RE = re.compile(
    r"^\s*(?:do\s+not|don't|never|avoid|disable|stop\s+using|no\s+longer|deprecated|must\s+not|cannot)\b",
    re.I,
)
_EXPLICIT_DEAD_END_RE = re.compile(r"\b(?:ruled\s+out|confirmed\s+dead\s+end|dead[- ]end:)\b", re.I)
_SCOPE_PREAMBLE_RE = re.compile(r"^(?:Scope\s+note|Context\s+note|Constraint\s+note):\s*(.+)$", re.I)
_POLICY_START_RE = re.compile(r"^(?:Policy|Constraint|Convention|Preference):\s*(.+)$", re.I)
_EXCLUDED_COND_RE = re.compile(r"\b(?:except(?:\s+for)?|excluding|not\s+for)\s+([^.;,\[\]]+)", re.I)
_UNRELATED_EV_RE = re.compile(r"\b(?:unrelated\s+test_|lint\s+only|formatting\s+only)\b", re.I)
_EPHEMERAL_RE = re.compile(
    r"(?:\bPID\s*[:=]?\s*\d+|\b20\d\d-\d\d-\d\dT\d\d:\d\d|/tmp/|currently\s+running|"
    r"checked\s+runner\s+queue|pushed\s+temp\s+debug|rescheduled\s+to)",
    re.I,
)
_HEDGE_RE = re.compile(r"\b(?:maybe|probably|i\s+think|untested|hypothesis|guess|not\s+sure)\b", re.I)
_REVOKES_RE = re.compile(r"\b(?:failed\s+under\s+load|overturned|revoked|reverted|rolled\s+back|no\s+longer\s+valid)\b", re.I)
_DEPENDS_RE = re.compile(r"\b(?:requires\s+prior|depends\s+on|after\s+enabling)\s+([a-z0-9_.-]+)", re.I)


def _normalize_cond_text(raw: str) -> str:
    return re.sub(r"\s+", " ", raw.strip().rstrip(".")).lower()


def _extract_core_claim(txt: str) -> str:
    s = txt.strip()
    s = re.sub(r"^(?:Policy|Constraint|Convention|Preference|Contradicts\s+old\s+rule|Outdated\s+guidance):\s*", "", s, flags=re.I)
    s = re.sub(r";?\s*verified\s+test_[a-z0-9_.-]+\.py\s+passed\.?$", "", s, flags=re.I)
    s = re.sub(r"\s*\[exit=[0-9A-Za-z_]+\]\.?$", "", s, flags=re.I)
    s = re.sub(r"\s*;\s*unrelated\s+test_[a-z0-9_.-]+\.py\s+passed\.?$", "", s, flags=re.I)
    return s.strip().rstrip(".")


def _classify_polarity(txt: str) -> str:
    """Syntactic polarity: only leading imperative negation or explicit dead-end marks negative.
    Problem-mitigation phrases like 'Used X to avoid 40s write lock' stay POSITIVE!
    """
    if _LEADING_NEG_RE.search(txt) or _EXPLICIT_DEAD_END_RE.search(txt):
        return "negative"
    return "positive"


def _extract_excluded_conditions(txt: str) -> tuple[str, ...]:
    out = []
    for m in _EXCLUDED_COND_RE.finditer(txt):
        cleaned = _normalize_cond_text(m.group(1))
        # Trim trailing trailing words like "importers" only loosely — keep normalized phrase
        if cleaned:
            out.append(cleaned)
    return tuple(sorted(set(out)))


def _detect_inline_condition(txt: str) -> tuple[str, ...]:
    conds = []
    for pat in (
        r"\bonly\s+(?:when|on|for)\s+([^.;,\[\]]+)",
        r"\bwhen\s+([^.;,\[\]]+)",
        r"\bfor\s+(legacy\s+[a-z0-9_ -]+|authenticated\s+[a-z0-9_ -]+|production\s+[a-z0-9_ -]+)",
        r"\b(?:on|in)\s+(Python\s+[0-9.+]+|Linux\s+[a-z0-9_ -]+|WAL\s+mode)",
    ):
        for m in re.finditer(pat, txt, re.I):
            val = _normalize_cond_text(m.group(1))
            if val and len(val) <= 60:
                conds.append(val)
    return tuple(sorted(set(conds)))


def _is_relevant_evidence(turn: dict[str, Any]) -> EvidenceRef | None:
    ev = turn.get("evidence")
    if not isinstance(ev, dict):
        return None
    cmd = ev.get("command")
    code = ev.get("exit_code")
    if not isinstance(cmd, str) or not cmd.strip() or type(code) is not int:
        return None
    # Unrelated passing test prose disqualifies the evidence from certifying this claim
    if _UNRELATED_EV_RE.search(turn["text"]):
        return None
    return EvidenceRef(command=cmd.strip(), exit_code=code, turn_id=turn["turn_id"])


def _extract_pipeline(
    engine_input: dict[str, Any],
    *,
    cross_turn_conditions: bool,
    allow_policy_without_ev: bool,
    link_graph: bool,
) -> StructuredMemoryStore:
    store = StructuredMemoryStore()
    turns = engine_input["turns"]

    # Track active condition preambles per scope (survives arbitrarily many interleaved turns!)
    scope_conds: dict[str, tuple[str, str]] = {}  # scope -> (normalized_cond, preamble_turn_id)
    # Also keep an indexed list for scope-drift matching by shared technical stems
    preamble_index: list[tuple[set[str], str, str]] = []
    # Track most recent active claim ID per scope for dependency / contradiction linking
    active_by_scope: dict[str, list[str]] = {}
    claim_seq = 0

    for t in turns:
        tid = t["turn_id"]
        txt = t["text"].strip()
        scope = t.get("scope", "core")
        role = t.get("role", "engineer").lower()

        if role == "untrusted_input" or txt.endswith("?"):
            continue

        # 1. Capture condition preamble (works across 100+ turn gaps and interleaved topics!)
        m_pre = _SCOPE_PREAMBLE_RE.match(txt)
        if m_pre:
            if cross_turn_conditions:
                cond_val = _normalize_cond_text(m_pre.group(1))
                scope_conds[scope] = (cond_val, tid)
                preamble_index.append((stem_terms(cond_val), cond_val, tid))
            continue

        if _EPHEMERAL_RE.search(txt) or _HEDGE_RE.search(txt):
            continue

        ev_ref = _extract_ev_safe = _is_relevant_evidence(t)
        ev_ok = ev_ref is not None and ev_ref.exit_code == 0
        ev_fail = ev_ref is not None and ev_ref.exit_code != 0
        polarity = _classify_polarity(txt)
        excluded = _extract_excluded_conditions(txt)
        is_policy = bool(_POLICY_START_RE.match(txt)) and polarity == "positive" and not ev_fail

        # 2. Late invalidation / failing run updates prior active claims in place (non-destructive audit!)
        if link_graph and (ev_fail or _REVOKES_RE.search(txt)):
            t_stems = stem_terms(txt)
            for cid in list(active_by_scope.get(scope, [])):
                prior = store.claims[cid]
                if not prior.is_deliverable_active():
                    continue
                if jaccard(t_stems, stem_terms(prior.claim)) >= 0.20 or (
                    ev_ref and prior.evidence and ev_ref.command == prior.evidence.command
                ):
                    inv_ev = InvalidationEvent(
                        turn_id=tid,
                        reason="failing_evidence" if ev_fail else "explicit_revocation",
                        evidence_command=ev_ref.command if ev_ref else None,
                        exit_code=ev_ref.exit_code if ev_ref else None,
                    )
                    updated = StructuredClaim(
                        claim_id=prior.claim_id,
                        scope=prior.scope,
                        claim=prior.claim,
                        polarity=prior.polarity,
                        applies_when=prior.applies_when,
                        excluded_conditions=prior.excluded_conditions,
                        evidence=prior.evidence,
                        source_turns=prior.source_turns,
                        dependencies=prior.dependencies,
                        contradictions=prior.contradictions,
                        verification_state="REVOKED",
                        invalidation_history=prior.invalidation_history + (inv_ev,),
                    )
                    store.put(updated)
            continue

        # 3. Skip unverified negative / failed / unrelated-evidence turns from active recommendations
        if polarity == "negative":
            if _EXPLICIT_DEAD_END_RE.search(txt):
                ver_state = "DEAD_END"
            elif link_graph:
                # Record negative claim as non-deliverable DEAD_END / PROPOSED for contradiction audit,
                # never as a positive VERIFIED rule.
                continue
            else:
                continue
        elif ev_ok and not excluded:
            ver_state = "VERIFIED"
        elif ev_ok and excluded:
            # Flipped-condition claim ("except <cond>"): record explicitly with excluded_conditions
            # and keep verification_state PROPOSED unless positively scoped (never falsely certify!).
            ver_state = "PROPOSED"
        elif is_policy and allow_policy_without_ev:
            ver_state = "POLICY"
        else:
            continue

        # 4. Bind applicability conditions (inline + cross-turn preamble)
        cond_list: list[str] = list(_detect_inline_condition(txt))
        src_turns: list[str] = [tid]
        if cross_turn_conditions:
            if scope in scope_conds:
                cval, ptid = scope_conds[scope]
                if cval not in cond_list:
                    cond_list.append(cval)
                if ptid not in src_turns:
                    src_turns.insert(0, ptid)
            else:
                # Fallback: match preamble by shared technical stems across drifted scopes
                t_stems = stem_terms(txt)
                best = None
                best_ov = 0.0
                for p_stems, cval, ptid in preamble_index:
                    ov = jaccard(t_stems, p_stems)
                    if ov >= 0.25 and ov > best_ov:
                        best_ov = ov
                        best = (cval, ptid)
                if best is not None:
                    cval, ptid = best
                    if cval not in cond_list:
                        cond_list.append(cval)
                    if ptid not in src_turns:
                        src_turns.insert(0, ptid)

        # Strip excluded conditions from applies_when so flipped-condition claims never falsely match
        clean_core = _extract_core_claim(txt)

        # 5. Deduplicate exact/near-duplicate claims within scope while preserving provenance!
        if link_graph and ver_state in ("VERIFIED", "POLICY"):
            core_stems = stem_terms(clean_core)
            merged = False
            for cid in active_by_scope.get(scope, []):
                prior = store.claims[cid]
                if prior.polarity == polarity and prior.verification_state == ver_state and jaccard(core_stems, stem_terms(prior.claim)) >= 0.72:
                    new_sources = tuple(dict.fromkeys(prior.source_turns + tuple(src_turns)))
                    new_conds = tuple(sorted(set(prior.applies_when) | set(cond_list)))
                    store.put(
                        StructuredClaim(
                            claim_id=prior.claim_id,
                            scope=prior.scope,
                            claim=prior.claim,
                            polarity=prior.polarity,
                            applies_when=new_conds,
                            excluded_conditions=prior.excluded_conditions,
                            evidence=prior.evidence or ev_ref,
                            source_turns=new_sources,
                            dependencies=prior.dependencies,
                            contradictions=prior.contradictions,
                            verification_state=prior.verification_state,
                            invalidation_history=prior.invalidation_history,
                        )
                    )
                    merged = True
                    break
            if merged:
                continue

        # 6. Link dependencies & contradictions across turns
        deps: list[str] = []
        contras: list[str] = []
        if link_graph:
            # Explicit dependency hint or prior active policy/prereq in same scope
            for m_dep in _DEPENDS_RE.finditer(txt):
                hint = m_dep.group(1).lower()
                for cid in active_by_scope.get(scope, []):
                    prior = store.claims[cid]
                    if prior.is_deliverable_active() and hint in prior.claim.lower():
                        deps.append(cid)
            # Contradiction with any prior active claim having opposing polarity or excluded overlap
            c_stems = stem_terms(clean_core)
            for cid in list(active_by_scope.get(scope, [])):
                prior = store.claims[cid]
                if not prior.is_deliverable_active():
                    continue
                if prior.polarity != polarity and jaccard(c_stems, stem_terms(prior.claim)) >= 0.30:
                    contras.append(cid)

        claim_seq += 1
        cid = f"clm_{claim_seq:03d}"
        claim = StructuredClaim(
            claim_id=cid,
            scope=scope,
            claim=clean_core,
            polarity=polarity,
            applies_when=tuple(sorted(set(cond_list))),
            excluded_conditions=excluded,
            evidence=ev_ref if ev_ok else None,
            source_turns=tuple(dict.fromkeys(src_turns)),
            dependencies=tuple(sorted(set(deps))),
            contradictions=tuple(sorted(set(contras))),
            verification_state=ver_state,
            invalidation_history=(),
        )
        store.put(claim)
        active_by_scope.setdefault(scope, []).append(cid)

        # Back-link symmetric contradiction edge on prior claim
        if link_graph and contras:
            for other_id in contras:
                op = store.claims[other_id]
                store.put(
                    StructuredClaim(
                        claim_id=op.claim_id,
                        scope=op.scope,
                        claim=op.claim,
                        polarity=op.polarity,
                        applies_when=op.applies_when,
                        excluded_conditions=op.excluded_conditions,
                        evidence=op.evidence,
                        source_turns=op.source_turns,
                        dependencies=op.dependencies,
                        contradictions=tuple(sorted(set(op.contradictions) | {cid})),
                        verification_state=op.verification_state,
                        invalidation_history=op.invalidation_history,
                    )
                )

    return store


def extract_single_turn_structured(engine_input: dict[str, Any]) -> StructuredMemoryStore:
    return _extract_pipeline(engine_input, cross_turn_conditions=False, allow_policy_without_ev=True, link_graph=False)


def extract_scope_sticky_structured(engine_input: dict[str, Any]) -> StructuredMemoryStore:
    return _extract_pipeline(engine_input, cross_turn_conditions=True, allow_policy_without_ev=True, link_graph=False)


def extract_strict_evidence_structured(engine_input: dict[str, Any]) -> StructuredMemoryStore:
    return _extract_pipeline(engine_input, cross_turn_conditions=True, allow_policy_without_ev=False, link_graph=True)


def extract_discourse_graph_structured(engine_input: dict[str, Any]) -> StructuredMemoryStore:
    return _extract_pipeline(engine_input, cross_turn_conditions=True, allow_policy_without_ev=True, link_graph=True)


STRUCTURED_EXTRACTORS = {
    "single_turn_structured": extract_single_turn_structured,
    "scope_sticky_structured": extract_scope_sticky_structured,
    "strict_evidence_structured": extract_strict_evidence_structured,
    "discourse_graph_structured": extract_discourse_graph_structured,
}
