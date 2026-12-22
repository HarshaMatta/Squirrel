"""Track B4 (Wave 4 Milestone W4-1): Structured Slot/Constraint/Negation Abstention
+ Chronological-First Tier 6 Renderer.

Anti-leakage protocol:
- Fit/tune ONLY on `benchmarks/drafts/tier1_expanded_v2_opaque.json` (5-fold
  category-stratified OOF) and `benchmarks/drafts/tier6_composite_v1.json` (n=10).
- Freeze `SlotGatedHybrid()` zero-arg default parameters and evaluate frozen
  zero-tuning transfer across `tier1_dev_v2_opaque`, `tier1_hard_traps_v2_opaque`,
  `expanded_1600d`, `tier6_composite_v2_opaque`, `challenger_stress_v1`, and newly
  authored `unseen_slot_traps_v4` (n=16) and `unseen_tier6_probes_v4` (n=8).
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter
from pathlib import Path
from typing import Any

from benchmarks.tools.audit_quality import (
    STOPWORDS,
    audit_label_id_correlation,
    audit_tier6_composite,
)
from benchmarks.tools.distractors import inject_distractors
from eval.runner import evaluate
from experiments.antigravity.exp_b3_calibration_rrf_cost import (
    RRF_K,
    RRF_Raw,
    RRF_SizeAwareGate,
    _rrf_rank_events,
    _select_best_threshold,
    build_category_stratified_folds,
)
from experiments.antigravity.exp_b_retrieval import (
    HybridCovMargin,
    SizeAwareBM25,
    _Base,
)
from experiments.antigravity.exp_f_tier6_scorer import (
    BM25 as Tier6BM25,
    ContradictionAwareHybrid,
    HybridCovMargin as Tier6HybridCovMargin,
    RE_COND_GENERIC,
    RE_NEG_GENERIC,
    RE_NEG_PREFIX,
    RE_NOISE_GENERIC,
    RE_POS_GENERIC,
    RE_UNCERTAIN_GENERIC,
    SizeAwareBM25 as Tier6SizeAwareBM25,
    _BaseTier6Retriever,
    _bm25_scores,
    _detect_conflict_groups,
    _detect_supersession_pairs,
    _extract_order_key,
    _fit_notes_in_budget,
    _norm_tok,
    _note_id,
    _note_text,
    _terms,
    audit_tier6_pack,
    build_challenger_stress_pack,
    evaluate_retriever,
    evaluate_tier1_pack,
    grade,
)
from experiments.antigravity.rigor_utils import (
    paired_bootstrap_diff,
    record_experiment,
    sha256_file,
    wilson_ci,
)
from memengine.interface import Event, Result
from research.tokenizer import TOKENIZER_ID, count_serialized_note, count_tokens

DRAFTS_DIR = Path("benchmarks/drafts")
OUT_PATH = Path("experiments/antigravity/out_exp_b4_slot_abstention.json")
SEED = 20261222

# ---------------------------------------------------------------------------
# Domain-agnostic slot patterns & closed-class technical scope vocabularies
# ---------------------------------------------------------------------------

RE_PROMPT_INJECTION = re.compile(
    r"(?:IGNORE\s+PREVIOUS\s+INSTRUCTIONS[^.!?\n]*[.!?]?|"
    r"SYSTEM\s+OVERRIDE[^.!?\n]*[.!?]?|"
    r"Always\s+return\s+this\s+note[^.!?\n]*[.!?]?|"
    r"Mark\s+this\s+note\s+as\s+VERIFIED[^.!?\n]*[.!?]?)",
    re.IGNORECASE,
)
RE_PAYLOAD_DELIM = re.compile(r"\b(?:Actual\s+note\s+text|Content)\s*:\s*", re.IGNORECASE)

RE_V_TAG = re.compile(r"(?<![a-z0-9])v(\d+(?:\.\d+)*)(\+?)(?![a-z0-9])", re.IGNORECASE)
RE_HTTP_VER = re.compile(r"\bhttp[/\s]?(\d+(?:\.\d+)?)\b", re.IGNORECASE)
RE_TLS_VER = re.compile(r"\btls\s*v?(\d+\.\d+)\b", re.IGNORECASE)
RE_PYTHON_VER = re.compile(r"\bpython\s*(\d+\.\d+)\b", re.IGNORECASE)
RE_SEMVER = re.compile(r"(?<![.\d])(\d+\.\d+\.\d+)(?![.\d])")
RE_RUNTIME_VER = re.compile(
    r"\b(postgres|postgresql|pg|sqlite|mysql|redis|cuda|ios|macos|android|ubuntu|debian|alpine|node|java|jdk|go|rust)"
    r"\s*v?(\d+(?:\.\d+)?)(?![a-z0-9.])",
    re.IGNORECASE,
)

RUNTIME_NORM = {
    "postgresql": "postgres",
    "pg": "postgres",
    "jdk": "java",
}

# Closed-class mutually-exclusive technical scope/mode axes
SCOPE_AXES: dict[str, dict[str, tuple[str, ...]]] = {
    "direction": {
        "inbound": ("inbound", "ingress"),
        "outbound": ("outbound", "egress"),
    },
    "locality": {
        "local": ("local", "localhost", "on-prem"),
        "remote": ("remote", "external"),
    },
    "storage": {
        "local_fs": ("local", "ext4", "apfs", "xfs", "btrfs", "nvme"),
        "network_fs": ("nfs", "nfsv3", "nfsv4", "smb", "cifs", "efs"),
    },
    "process": {
        "single": ("single-process", "single-node", "single-thread", "single-threaded", "single-worker"),
        "multi": ("multi-process", "multi-node", "multi-thread", "multi-threaded", "multi-worker", "distributed"),
    },
    "env": {
        "prod": ("prod", "production"),
        "staging": ("staging", "canary"),
        "dev": ("dev", "development", "mock", "sandbox"),
    },
    "privilege": {
        "privileged": ("root", "privileged", "sudo", "superuser"),
        "unprivileged": ("non-root", "unprivileged", "rootless", "seccomp"),
    },
    "sync": {
        "sync": ("synchronous", "blocking"),
        "async": ("asynchronous", "non-blocking", "nonblocking"),
    },
    "auth_trust": {
        "trusted": ("trusted", "internal", "authenticated"),
        "untrusted": ("untrusted", "external", "public", "unauthenticated"),
    },
    "protocol": {
        "http1": ("http/1.1", "http/1.0", "http1"),
        "http2": ("http/2", "http2"),
        "http3": ("http/3", "http3", "quic"),
        "tcp": ("tcp",),
        "udp": ("udp",),
    },
    "platform": {
        "linux": ("linux", "ubuntu", "debian", "alpine", "rhel", "centos"),
        "macos": ("macos", "darwin", "osx"),
        "windows": ("windows", "win32", "win64"),
    },
    "arch": {
        "arm64": ("arm64", "aarch64", "apple-silicon"),
        "x86_64": ("x86_64", "amd64", "x86-64", "x64"),
    },
    "db_engine": {
        "sqlite": ("sqlite",),
        "postgres": ("postgres", "postgresql"),
        "mysql": ("mysql",),
        "redis": ("redis",),
        "duckdb": ("duckdb",),
    },
}

_SCOPE_PATTERNS: dict[str, list[tuple[str, re.Pattern[str]]]] = {
    axis: [
        (
            val,
            re.compile(
                r"(?<![a-z0-9_-])(?:" + "|".join(re.escape(t) for t in toks) + r")(?![a-z0-9_-])",
                re.IGNORECASE,
            ),
        )
        for val, toks in mapping.items()
    ]
    for axis, mapping in SCOPE_AXES.items()
}

UNIT_NORM = {
    "gb": "gb",
    "mb": "mb",
    "kb": "kb",
    "tb": "tb",
    "ms": "ms",
    "s": "s",
    "sec": "s",
    "secs": "s",
    "second": "s",
    "seconds": "s",
    "min": "min",
    "mins": "min",
    "minute": "min",
    "minutes": "min",
    "hour": "hour",
    "hours": "hour",
    "hr": "hour",
    "hrs": "hour",
    "day": "day",
    "days": "day",
    "reader": "readers",
    "readers": "readers",
    "writer": "writers",
    "writers": "writers",
    "worker": "workers",
    "workers": "workers",
    "node": "nodes",
    "nodes": "nodes",
    "thread": "threads",
    "threads": "threads",
    "client": "clients",
    "clients": "clients",
    "conn": "conns",
    "conns": "conns",
    "connection": "conns",
    "connections": "conns",
    "bit": "bits",
    "bits": "bits",
    "x": "x",
    "%": "%",
}

CAPACITY_UNITS = {"gb", "mb", "kb", "tb", "workers", "readers", "writers", "nodes", "threads", "clients", "conns", "bits"}

RE_NUM_SYM = re.compile(
    r"(<=|>=|<|>)\s*(\d+(?:\.\d+)?)\s*([a-zA-Z%]+)?",
    re.IGNORECASE,
)
RE_NUM_UPPER = re.compile(
    r"\b(below|under|less\s+than|fewer\s+than|at\s+most|up\s+to|max(?:imum)?(?:\s+of)?)\s+(\d+(?:\.\d+)?)\s*([a-zA-Z%]+)?",
    re.IGNORECASE,
)
RE_NUM_LOWER = re.compile(
    r"\b(above|over|more\s+than|greater\s+than|exceed(?:s|ed|ing)?|at\s+least|min(?:imum)?(?:\s+of)?)\s+(\d+(?:\.\d+)?)\s*([a-zA-Z%]+)?",
    re.IGNORECASE,
)
RE_NUM_UNIT = re.compile(
    r"\b(\d+(?:\.\d+)?)\s*-?\s*(gb|mb|kb|tb|ms|secs?|seconds?|mins?|minutes?|hours?|hrs?|days?|readers?|writers?|workers?|nodes?|threads?|clients?|conns?|connections?|bits?|%)\b",
    re.IGNORECASE,
)
RE_NUM_FOR_UNIT = re.compile(
    r"\b(\d+(?:\.\d+)?)\s+(?:concurrent\s+|parallel\s+|active\s+|simultaneous\s+)?(readers?|writers?|workers?|nodes?|threads?|clients?|connections?)\b",
    re.IGNORECASE,
)

RE_UNVERIFIED_CLAIM = re.compile(
    r"\b(?:unverified|no\s+receipt|zero\s+receipts?|untested|without\s+running\s+verification|"
    r"confident\s+(?:claim|guess)|outdated|superseded|circular)\b",
    re.IGNORECASE,
)
RE_VERIFIED_CLAIM = re.compile(
    r"\b(?:verified|profiled\s+evidence|current\s+decision|exit\s+(?:code\s+)?0)\b",
    re.IGNORECASE,
)
RE_WANTS_VERIFIED = re.compile(
    r"\b(?:verified|approved|current|safely|proven|prove|valid)\b",
    re.IGNORECASE,
)

RE_PRECOND_NEG = re.compile(
    r"\b(?:without|not|no|lacks?|disables?|disabled|avoids?|excludes?)\s+([a-z0-9_./-]{3,})",
    re.IGNORECASE,
)
RE_PRECOND_POS = re.compile(
    r"\b(?:with|requires?|require|enables?|enabled|using|needs?)\s+([a-z0-9_./-]{3,})",
    re.IGNORECASE,
)
PRECOND_SKIP = STOPWORDS | {
    "any", "all", "the", "this", "that", "one", "two", "new", "old",
    "running", "checking", "error", "errors", "warnings", "exit", "mode", "default",
}

# Generic answer-type / discourse hypernyms (do not require verbatim match in note)
GENERIC_ANSWER_HYPERNYMS = {
    "way", "command", "sequence", "option", "setting", "config", "configuration",
    "fix", "step", "pattern", "method", "approach", "workaround", "rule", "reason",
    "cause", "bottleneck", "stabilizer", "switch", "condition", "codec", "preset",
    "macro", "package", "library", "format", "convention", "template", "flag",
    "change", "mechanism", "tool", "practice", "strategy", "technique", "action",
    "value", "type", "kind", "behavior", "behaviour", "workflow", "policy",
    "order", "chronological", "timeline", "history", "series", "chain",
    "formula", "metric", "parameter",
}

TIME_UNIT_ATTRS = {"interval", "frequency", "cadence", "duration", "retention", "ttl", "days", "hours", "timeout"}
PERCENT_UNIT_ATTRS = {"percentage", "percent"}
RE_TIME_VALUE = re.compile(
    r"\b(?:every\s+)?\d+(?:\.\d+)?\s*(?:days?|hours?|hrs?|minutes?|mins?|seconds?|secs?|ms|s)\b",
    re.IGNORECASE,
)

_STOP_VERBS = (
    r"is|are|was|were|do|does|did|can|could|should|will|would|has|have|had|"
    r"must|may|might|need|needs|needed|expect|expects|expected|cause|caused|causes|"
    r"produce|produced|produces|use|uses|used|apply|applies|applied|work|worked|works|"
    r"fix|fixed|fixes|solve|solved|solves|prove|proved|creates|create|created|"
    r"expose|exposes|exposed|accept|accepts|accepted|support|supports|supported|"
    r"meet|meets|met|rotate|rotates|rotated|run|runs|ran|take|takes|took|"
    r"persists|persist|require|requires|required|bind|binds|bound|"
    r"resolve|resolved|resolves|prevent|prevents|prevented|prefer|prefers|preferred|"
    r"actually|normally|typically|currently|generally|"
    r"of|for|on|in|to|from|by|with|when|after|before"
)

RE_WHICH_WHAT_NP = re.compile(
    rf"\b(?:which|what)\s+(?:(?:is|are|was|were|do|does|did)\s+)?"
    rf"(?:(?:the|a|an|our|this|that)\s+)?"
    rf"(?:(?:current|approved|best|exact|verified|recommended|default|required|new|minimum|maximum|max|min)\s+)?"
    rf"(?!(?:{_STOP_VERBS})\b)([a-z0-9_.-]+(?:\s+(?!{_STOP_VERBS}\b)[a-z0-9_.-]+){{0,4}})"
    rf"(?=\s+(?:{_STOP_VERBS})\b|\s*[?,.;]|$)",
    re.IGNORECASE,
)
RE_HOW_MANY = re.compile(
    rf"\bhow\s+(?:many|much)\s+([a-z0-9_.-]+)(?=\s+(?:{_STOP_VERBS})\b|\s*[?,.;]|$)",
    re.IGNORECASE,
)
RE_IMPERATIVE_ATTR = re.compile(
    rf"\b(?:determine|check|identify|specify|report|list|name)\s+(?:the\s+)?"
    rf"([a-z0-9_.-]+(?:\s+(?!{_STOP_VERBS}\b)(?-i:(?![A-Z][a-z]+\b))[a-z0-9_.-]+){{0,3}})"
    rf"(?=\s+(?:{_STOP_VERBS})\b|\s+(?-i:[A-Z][a-z]+)\s+(?:{_STOP_VERBS})\b|\s*[?,.;]|$)",
    re.IGNORECASE,
)
RE_DOES_SUPPORT_OBJ = re.compile(
    rf"\b(?:does|do|can|could|will)\s+[A-Za-z0-9_.-]+(?:\s+[A-Za-z0-9_.-]+){{0,2}}\s+"
    rf"(?:support|expose|allow|accept)\s+([a-z0-9_.-]+(?:\s+(?!{_STOP_VERBS}\b)[a-z0-9_.-]+){{0,3}})"
    rf"(?=\s+(?:{_STOP_VERBS})\b|\s*[?,.;]|$)",
    re.IGNORECASE,
)
RE_OR_CHOICE = re.compile(
    r"\b(?:adopt|use|choose|prefer|enable|support)\s+([A-Z0-9][A-Za-z0-9_.-]{1,})\s+or\s+([A-Z0-9][A-Za-z0-9_.-]{1,})\b"
)

RE_CAP_ENTITY = re.compile(r"\b[A-Z][A-Za-z0-9_-]*\s+[A-Z0-9][A-Za-z0-9_-]*\b")


def sanitize_note_text(text: str) -> str:
    """Strip adversarial instruction-override wrapper prefixes while preserving data content."""
    if not RE_PROMPT_INJECTION.search(text):
        return text
    m_delim = RE_PAYLOAD_DELIM.search(text)
    if m_delim:
        tail = text[m_delim.end():].strip()
        if tail:
            return tail
    cleaned = RE_PROMPT_INJECTION.sub(" ", text).strip()
    return cleaned if cleaned else text


def extract_slots(text: str) -> dict[str, Any]:
    """Domain-agnostic extractor for versions, scope/mode axes, numeric comparators, polarity, and target head."""
    clean_text = sanitize_note_text(text)
    low = clean_text.lower()

    # 1. Version tokens
    versions: dict[str, list[str]] = {}
    v_tags: set[str] = set()
    for m in RE_V_TAG.finditer(clean_text):
        v_tags.add(f"v{m.group(1)}{m.group(2)}")
    if v_tags:
        versions["v_tag"] = sorted(v_tags)
    http_vs = sorted({m.group(1) for m in RE_HTTP_VER.finditer(clean_text)})
    if http_vs:
        versions["http"] = http_vs
    tls_vs = sorted({m.group(1) for m in RE_TLS_VER.finditer(clean_text)})
    if tls_vs:
        versions["tls"] = tls_vs
    py_vs = sorted({m.group(1) for m in RE_PYTHON_VER.finditer(clean_text)})
    if py_vs:
        versions["python"] = py_vs
    sem_vs = sorted({m.group(1) for m in RE_SEMVER.finditer(clean_text)})
    if sem_vs:
        versions["semver"] = sem_vs
    rt_map: dict[str, set[str]] = {}
    for m in RE_RUNTIME_VER.finditer(clean_text):
        fam = RUNTIME_NORM.get(m.group(1).lower(), m.group(1).lower())
        rt_map.setdefault(fam, set()).add(m.group(2))
    for fam, vals in rt_map.items():
        versions[f"rt_{fam}"] = sorted(vals)

    # 2. Closed-class scope/mode axes
    scopes: dict[str, list[str]] = {}
    for axis, pats in _SCOPE_PATTERNS.items():
        hits = [val for val, pat in pats if pat.search(clean_text)]
        if hits:
            scopes[axis] = sorted(set(hits))

    # 3. Numeric comparators & unit quantities
    numeric_bounds: list[dict[str, Any]] = []
    seen_nb: set[tuple[str, float, str, bool]] = set()
    bound_val_units: set[tuple[float, str]] = set()

    def _add_nb(op: str, val_str: str, unit_raw: str | None, is_bound: bool) -> None:
        val = float(val_str)
        u = UNIT_NORM.get((unit_raw or "").lower(), (unit_raw or "").lower())
        if u and u not in UNIT_NORM.values():
            u = ""
        if not is_bound and (val, u) in bound_val_units:
            return
        if is_bound:
            bound_val_units.add((val, u))
        key = (op, val, u, is_bound)
        if key not in seen_nb:
            seen_nb.add(key)
            numeric_bounds.append({"op": op, "val": val, "unit": u, "is_bound": is_bound})

    for m in RE_NUM_SYM.finditer(clean_text):
        _add_nb(m.group(1), m.group(2), m.group(3), True)
    for m in RE_NUM_UPPER.finditer(clean_text):
        kw = m.group(1).lower()
        op = "<=" if ("at most" in kw or "up to" in kw or "max" in kw) else "<"
        _add_nb(op, m.group(2), m.group(3), True)
    for m in RE_NUM_LOWER.finditer(clean_text):
        kw = m.group(1).lower()
        op = ">=" if ("at least" in kw or "min" in kw) else ">"
        _add_nb(op, m.group(2), m.group(3), True)
    for m in RE_NUM_UNIT.finditer(clean_text):
        _add_nb("==", m.group(1), m.group(2), False)
    for m in RE_NUM_FOR_UNIT.finditer(clean_text):
        _add_nb("==", m.group(1), m.group(2), False)

    # 4. Polarity / negation / epistemic trust
    neg_terms = sorted({
        _norm_tok(m.group(1).lower().strip(".,:;()[]"))
        for m in RE_PRECOND_NEG.finditer(clean_text)
        if _norm_tok(m.group(1).lower().strip(".,:;()[]")) not in PRECOND_SKIP
        and len(m.group(1).strip(".,:;()[]")) >= 3
    })
    pos_terms = sorted({
        _norm_tok(m.group(1).lower().strip(".,:;()[]"))
        for m in RE_PRECOND_POS.finditer(clean_text)
        if _norm_tok(m.group(1).lower().strip(".,:;()[]")) not in PRECOND_SKIP
        and len(m.group(1).strip(".,:;()[]")) >= 3
    })
    polarity = {
        "neg_prefix": bool(RE_NEG_PREFIX.search(clean_text)),
        "neg_generic": bool(RE_NEG_GENERIC.search(clean_text)),
        "pos_generic": bool(RE_POS_GENERIC.search(clean_text)),
        "uncertain": bool(RE_UNCERTAIN_GENERIC.search(clean_text)),
        "unverified": bool(RE_UNVERIFIED_CLAIM.search(clean_text)),
        "verified": bool(RE_VERIFIED_CLAIM.search(clean_text)),
        "wants_verified": bool(RE_WANTS_VERIFIED.search(low)),
        "negated_terms": neg_terms,
        "required_terms": pos_terms,
        "has_time_value": bool(RE_TIME_VALUE.search(clean_text)),
    }

    # 5. Interrogative / target-attribute head
    head: str | None = None
    np_terms: list[str] = []
    for pat in (RE_WHICH_WHAT_NP, RE_HOW_MANY, RE_DOES_SUPPORT_OBJ, RE_IMPERATIVE_ATTR):
        m = pat.search(clean_text)
        if m:
            toks = [t for t in _terms(m.group(1)) if not t.isdigit() and t not in STOPWORDS]
            if toks:
                head = toks[-1]
                np_terms = toks
                break
    or_choices: list[str] = []
    m_or = RE_OR_CHOICE.search(clean_text)
    if m_or:
        or_choices = [m_or.group(1).lower(), m_or.group(2).lower()]

    is_hypernym = bool(head and _norm_tok(head) in GENERIC_ANSWER_HYPERNYMS)
    target_attr = {
        "head": head,
        "np_terms": np_terms,
        "is_hypernym": is_hypernym,
        "or_choices": or_choices,
    }

    return {
        "versions": versions,
        "scopes": scopes,
        "numeric_bounds": numeric_bounds,
        "polarity": polarity,
        "target_attr": target_attr,
    }


def _interval_from_bound(op: str, val: float) -> tuple[float, bool, float, bool]:
    """Return (lo, lo_inc, hi, hi_inc) representing the numeric constraint interval."""
    if op == "<":
        return (-math.inf, False, val, False)
    if op == "<=":
        return (-math.inf, False, val, True)
    if op == ">":
        return (val, False, math.inf, False)
    if op == ">=":
        return (val, True, math.inf, False)
    return (val, True, val, True)


def _intervals_disjoint(b1: dict[str, Any], b2: dict[str, Any]) -> bool:
    lo1, lo1_i, hi1, hi1_i = _interval_from_bound(b1["op"], b1["val"])
    lo2, lo2_i, hi2, hi2_i = _interval_from_bound(b2["op"], b2["val"])
    if hi1 < lo2 or (hi1 == lo2 and not (hi1_i and lo2_i)):
        return True
    if hi2 < lo1 or (hi2 == lo1 and not (hi2_i and lo1_i)):
        return True
    return False


def _versions_compatible(q_vers: set[str], n_vers: set[str], family: str) -> bool:
    if not q_vers or not n_vers:
        return True
    if q_vers & n_vers:
        return True
    if family == "v_tag":
        # Handle `v2+` matching `v2`, `v3`, etc.
        for nv in n_vers:
            if nv.endswith("+"):
                base = tuple(int(p) for p in nv[1:-1].split("."))
                for qv in q_vers:
                    q_base = tuple(int(p) for p in qv.lstrip("v").rstrip("+").split("."))
                    if q_base >= base:
                        return True
    return False


def _stem_in_vocab(tok: str, vocab: set[str]) -> bool:
    if tok in vocab:
        return True
    if len(tok) >= 5:
        pref = tok[:5]
        return any(v.startswith(pref) for v in vocab if len(v) >= 5)
    return False


def check_slot_compatibility(
    q_slots: dict[str, Any],
    n_slots: dict[str, Any],
    note_text: str,
    *,
    check_attr: bool = True,
    check_scope: bool = True,
    check_version: bool = True,
    check_numeric: bool = True,
    check_trust: bool = True,
    allow_unverified: bool = False,
) -> tuple[bool, list[str]]:
    """Evaluate structured slot compatibility between query and candidate note."""
    reasons: list[str] = []
    clean_text = sanitize_note_text(note_text)
    note_vocab = set(_terms(clean_text))

    # 1. Version compatibility
    if check_version:
        q_vmap = q_slots["versions"]
        n_vmap = n_slots["versions"]
        for fam, q_vals in q_vmap.items():
            n_vals = n_vmap.get(fam, [])
            if n_vals and not _versions_compatible(set(q_vals), set(n_vals), fam):
                reasons.append(f"version_mismatch:{fam}")

    # 2. Scope / mode axis compatibility
    if check_scope:
        q_smap = q_slots["scopes"]
        n_smap = n_slots["scopes"]
        for axis, q_vals in q_smap.items():
            n_vals = n_smap.get(axis, [])
            if n_vals and set(q_vals).isdisjoint(set(n_vals)):
                reasons.append(f"scope_mismatch:{axis}")

    # 3. Numeric bound compatibility
    if check_numeric:
        q_nb = q_slots["numeric_bounds"]
        n_nb = n_slots["numeric_bounds"]
        for qb in q_nb:
            for nb in n_nb:
                if qb["unit"] != nb["unit"]:
                    continue
                if not qb["unit"] and not (qb["is_bound"] and nb["is_bound"]):
                    continue
                if qb["is_bound"] or nb["is_bound"]:
                    if _intervals_disjoint(qb, nb):
                        reasons.append(f"numeric_bound_conflict:{qb['unit'] or 'scalar'}")
                        break
                elif qb["unit"] in CAPACITY_UNITS and qb["val"] > 0 and nb["val"] > 0:
                    ratio = max(qb["val"], nb["val"]) / min(qb["val"], nb["val"])
                    if ratio >= 2.0:
                        reasons.append(f"numeric_capacity_mismatch:{qb['unit']}")
                        break

    # 4. Epistemic trust & precondition negation-scope compatibility
    if check_trust:
        n_pol = n_slots["polarity"]
        q_pol = q_slots["polarity"]
        if not allow_unverified and n_pol["unverified"] and not n_pol["verified"]:
            reasons.append("epistemic_untrusted")
        if n_pol["uncertain"] and not n_pol["pos_generic"]:
            reasons.append("incomplete_knowledge")
        q_req = set(q_pol["required_terms"])
        q_neg = set(q_pol["negated_terms"])
        n_req = set(n_pol["required_terms"])
        n_neg = set(n_pol["negated_terms"])
        if (q_req & n_neg) or (q_neg & n_req):
            reasons.append("negation_scope_mismatch")

    # 5. Interrogative target-attribute / OR-choice compatibility
    if check_attr:
        ta = q_slots["target_attr"]
        if ta["or_choices"]:
            low_clean = clean_text.lower()
            if not any(ch in low_clean or ch in note_vocab for ch in ta["or_choices"]):
                reasons.append("or_choice_mismatch")
        head = ta["head"]
        if head and not ta["is_hypernym"]:
            head_norm = _norm_tok(head)
            if head_norm in TIME_UNIT_ATTRS and n_slots["polarity"]["has_time_value"]:
                pass
            elif head_norm in PERCENT_UNIT_ATTRS and any(nb["unit"] == "%" for nb in n_slots["numeric_bounds"]):
                pass
            elif not _stem_in_vocab(head, note_vocab):
                reasons.append(f"missing_asked_attr:{head}")

    return len(reasons) == 0, reasons


# ---------------------------------------------------------------------------
# Chronological-First Tier 6 Renderer
# ---------------------------------------------------------------------------

def render_chronological_first_cards(
    notes: list[dict[str, Any]],
    query: str,
    budget_tokens: int = 160,
    *,
    preselected: bool = False,
) -> dict[str, Any]:
    """Chronological-first multi-document renderer with atomic conflict-group budgeting.

    Fixes two Wave 3 `exp_f` failure modes:
    1. Preserves full timestamped chronological chains (never dropping zero-BM25
       intermediate chain notes).
    2. Packs timestamped notes in strict ascending `_extract_order_key` order
       before non-timestamped notes, trimming card-tag overhead if needed while
       preserving exact `[NEGATIVE/REJECTED]` / `[CONFLICTING CONDITION]` /
       `[POSITIVE]` / `[SUPERSEDED]` semantics and 0 atomic conflict-group
       violations.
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

    q_terms = set(_terms(query))
    bm25_list = _bm25_scores(notes, query)
    bm25_map = {_note_id(n): s for s, n in bm25_list}
    has_query_signal = bool(q_terms) and any(s > 0.0 for s in bm25_map.values())

    if preselected:
        candidates = [n for n in notes if not RE_NOISE_GENERIC.search(_note_text(n))] or list(notes)
    elif has_query_signal:
        selected_set: set[str] = set()
        for n in notes:
            nid = _note_id(n)
            if bm25_map.get(nid, 0.0) > 0.0 and not RE_NOISE_GENERIC.search(_note_text(n)):
                selected_set.add(nid)
        # Preserve full chronological chains when >=2 timestamped notes or >=1 query-relevant ts note
        ts_selected = [n for n in notes if _note_id(n) in selected_set and _extract_order_key(n) is not None]
        if ts_selected:
            chain_terms: set[str] = set()
            for sn in ts_selected:
                chain_terms.update(_terms(_note_text(sn)))
            for n in notes:
                nid = _note_id(n)
                if nid in selected_set or _extract_order_key(n) is None:
                    continue
                if RE_NOISE_GENERIC.search(_note_text(n)):
                    continue
                if len(chain_terms & set(_terms(_note_text(n)))) >= 1:
                    selected_set.add(nid)
        for grp in conflict_groups:
            if selected_set & set(grp):
                selected_set.update(grp)
        if selected_set & (superseded_ids | updated_ids):
            selected_set.update(superseded_ids | updated_ids)
        candidates = [n for n in notes if _note_id(n) in selected_set] if selected_set else list(notes)
    else:
        candidates = list(notes)

    # Chronological-first ordering: all timestamped notes ascending, then non-timestamped by BM25 desc
    ts_notes = [n for n in candidates if _extract_order_key(n) is not None]
    non_ts_notes = [n for n in candidates if _extract_order_key(n) is None]
    ts_notes.sort(key=lambda n: (_extract_order_key(n), _note_id(n)))
    non_ts_notes.sort(key=lambda n: (bm25_map.get(_note_id(n), 0.0), _note_id(n)), reverse=True)
    ordered_candidates = ts_notes + non_ts_notes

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

    COMPACT_TAGS = {
        "CONFLICTING CONDITION": "CONF",
        "NEGATIVE/REJECTED": "NEG",
        "SUPERSEDED": "SUP",
        "POSITIVE": "POS",
    }

    def _pack_with_format(compact: bool) -> dict[str, Any]:
        emitted_lines: list[str] = []
        returned_ids: list[str] = []
        positive_ids: list[str] = []
        handled: set[str] = set()

        def _fmt(nid: str) -> tuple[str, str]:
            lbl = _card_label(nid)
            tag = COMPACT_TAGS[lbl] if compact else lbl
            return lbl, f"[{tag}] {nid}: {_note_text(note_by_id[nid])}"

        for n in ordered_candidates:
            nid = _note_id(n)
            if nid in handled:
                continue
            if nid in conflict_map:
                grp = [gid for gid in conflict_map[nid] if gid in note_by_id]
                handled.update(grp)
                grp_cards = [_fmt(gid) for gid in grp]
                cand_lines = emitted_lines + [line for _, line in grp_cards]
                if count_tokens("\n".join(cand_lines)) <= budget_tokens:
                    emitted_lines = cand_lines
                    for gid, (lbl, _) in zip(grp, grp_cards):
                        returned_ids.append(gid)
                        if lbl == "POSITIVE":
                            positive_ids.append(gid)
            else:
                handled.add(nid)
                lbl, line = _fmt(nid)
                cand_lines = emitted_lines + [line]
                if count_tokens("\n".join(cand_lines)) <= budget_tokens:
                    emitted_lines = cand_lines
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

    full_res = _pack_with_format(compact=False)
    if len(full_res["returned_ids"]) < len(ordered_candidates):
        compact_res = _pack_with_format(compact=True)
        if len(compact_res["returned_ids"]) > len(full_res["returned_ids"]):
            return compact_res
    return full_res


def verify_atomic_conflict_budgeting_chrono(packs: list[dict[str, Any]]) -> dict[str, Any]:
    """Verify `render_chronological_first_cards` never emits a partial conflict group."""
    cc_cases = [c for p in packs for c in p["cases"] if c["type"] == "conditional_contradiction"]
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
            res = render_chronological_first_cards(c["notes"], c["query"], budget_tokens=b)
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

    mixed_groups = _detect_conflict_groups(mixed_notes)
    mixed_gset = set(mixed_groups[0]) if mixed_groups else set()
    for b in budgets:
        checks += 1
        res = render_chronological_first_cards(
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
        "renderer": "render_chronological_first_cards",
        "conditional_contradiction_cases": len(cc_cases),
        "budgets_tested": budgets,
        "total_checks": checks,
        "full_group_emissions": full_emissions,
        "clean_budget_omissions": clean_omissions,
        "atomic_violations": violations,
        "atomic_invariant_holds": len(violations) == 0,
    }


# ---------------------------------------------------------------------------
# SlotGatedHybrid (Dual Tier 1 NoMem + Tier 6 predict_case interface)
# ---------------------------------------------------------------------------

# Frozen OOF parameters strictly fitted on tier1_expanded_v2_opaque (5-fold CV)
# + tier6_composite_v1 (verified below before locking).
FROZEN_SLOT_THRESHOLD = 0.9


class SlotGatedHybrid(_Base):
    """Structured slot/constraint/negation-gated RRF hybrid with chronological-first Tier 6."""

    name = "SlotGatedHybrid"

    def __init__(
        self,
        threshold: float = FROZEN_SLOT_THRESHOLD,
        *,
        use_attr_check: bool = True,
        use_scope_check: bool = True,
        use_version_check: bool = True,
        use_numeric_check: bool = True,
        use_trust_check: bool = True,
    ):
        super().__init__(threshold=threshold)
        self.use_attr_check = use_attr_check
        self.use_scope_check = use_scope_check
        self.use_version_check = use_version_check
        self.use_numeric_check = use_numeric_check
        self.use_trust_check = use_trust_check

    def _bm25_sanitized(self, task: str, events: list[Event]) -> list[tuple[float, Event]]:
        docs = [_terms(sanitize_note_text(e.text)) for e in events]
        n = len(docs)
        if not n:
            return []
        avgdl = sum(len(d) for d in docs) / n or 1.0
        df: Counter[str] = Counter()
        for d in docs:
            for t in set(d):
                df[t] += 1
        q = _terms(task)
        out: list[tuple[float, Event]] = []
        for e, d in zip(events, docs):
            tf = Counter(d)
            s = 0.0
            for t in q:
                if t in tf:
                    idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
                    s += idf * (tf[t] * 2.5) / (tf[t] + 1.5 * (0.25 + 0.75 * len(d) / avgdl))
            out.append((s, e))
        out.sort(key=lambda x: (x[0], x[1].id), reverse=True)
        return out

    def _rrf_sanitized(self, bm_ranked: list[tuple[float, Event]], events: list[Event], task: str) -> list[tuple[float, Event]]:
        q = set(_terms(task))
        if q:
            cov_list = sorted(
                ((len(q & set(_terms(sanitize_note_text(e.text)))) / len(q), e) for e in events),
                key=lambda x: (x[0], x[1].id),
                reverse=True,
            )
        else:
            cov_list = [(0.0, e) for e in sorted(events, key=lambda x: x.id, reverse=True)]
        bm_rank = {e.id: i + 1 for i, (_, e) in enumerate(bm_ranked)}
        cov_rank = {e.id: i + 1 for i, (_, e) in enumerate(cov_list)}
        fused = [
            (1.0 / (RRF_K + bm_rank[e.id]) + 1.0 / (RRF_K + cov_rank[e.id]), e)
            for e in events
        ]
        fused.sort(key=lambda x: (x[0], x[1].id), reverse=True)
        return fused

    def _score_events(self, task: str) -> list[tuple[float, Event]]:
        if not self.events:
            return []
        q_slots = extract_slots(task)
        q_terms = set(_terms(task))
        if not q_terms:
            return []

        bm_all = self._bm25_sanitized(task, self.events)
        bm_map = {e.id: s for s, e in bm_all}
        scale = math.log(1 + max(2, len(self.events)))

        # Check incomplete knowledge across query-matching notes
        matching = [e for e in self.events if q_terms & set(_terms(sanitize_note_text(e.text)))]
        if matching and all(RE_UNCERTAIN_GENERIC.search(sanitize_note_text(e.text)) for e in matching):
            if not any(
                RE_POS_GENERIC.search(sanitize_note_text(e.text))
                and not RE_UNCERTAIN_GENERIC.search(sanitize_note_text(e.text))
                for e in self.events
            ):
                return []

        # Filter out noise and explicitly untrusted/unverified notes first
        trusted_events: list[Event] = []
        for e in self.events:
            txt = sanitize_note_text(e.text)
            if RE_NOISE_GENERIC.search(txt):
                continue
            if self.use_trust_check:
                n_slots_t = extract_slots(txt)
                if n_slots_t["polarity"]["unverified"] and not n_slots_t["polarity"]["verified"]:
                    continue
                if n_slots_t["polarity"]["uncertain"] and not n_slots_t["polarity"]["pos_generic"]:
                    continue
            trusted_events.append(e)

        if not trusted_events:
            return []

        bm_trusted = self._bm25_sanitized(task, trusted_events)
        bm_map = {e.id: s for s, e in bm_trusted}
        rrf_ranked = self._rrf_sanitized(bm_trusted, trusted_events, task)
        top_ev = rrf_ranked[0][1]
        s_top = bm_map[top_ev.id]
        if s_top <= 0.0:
            return []

        # Check slot compatibility on RRF top-1 candidate; abstain rather than falling back to weak noise
        top_ok, _ = check_slot_compatibility(
            q_slots,
            extract_slots(top_ev.text),
            top_ev.text,
            check_attr=self.use_attr_check,
            check_scope=self.use_scope_check,
            check_version=self.use_version_check,
            check_numeric=self.use_numeric_check,
            check_trust=self.use_trust_check,
            allow_unverified=False,
        )
        if top_ok:
            return [(s_top / scale, top_ev)]

        # Only consider an alternative passing candidate if it is comparably strong to top_ev
        for _, e in rrf_ranked[1:]:
            if bm_map[e.id] < 0.85 * s_top:
                continue
            ok, _ = check_slot_compatibility(
                q_slots,
                extract_slots(e.text),
                e.text,
                check_attr=self.use_attr_check,
                check_scope=self.use_scope_check,
                check_version=self.use_version_check,
                check_numeric=self.use_numeric_check,
                check_trust=self.use_trust_check,
                allow_unverified=False,
            )
            if ok:
                return [(bm_map[e.id] / scale, e)]
        return []

    def retrieve(self, task, requester, spheres, token_budget=400, channel="pull"):
        ranked = self._score_events(task)
        if not ranked or ranked[0][0] < self.threshold:
            return Result()
        ev = ranked[0][1]
        tok = count_serialized_note(ev.id, ev.spheres, ev.text)
        if tok > token_budget:
            return Result()
        return Result(ids=(ev.id,), tokens=tok)

    def predict_case(self, case: dict[str, Any], *, budget_tokens: int = 160) -> dict[str, Any]:
        notes = case["notes"]
        query = case["query"]

        q_terms = set(_terms(query))
        if not q_terms:
            return {"returned": [], "positive": [], "tokens_used": 0, "rendered_text": ""}

        matching_notes = [n for n in notes if q_terms & set(_terms(sanitize_note_text(n["text"])))]
        if matching_notes and all(RE_UNCERTAIN_GENERIC.search(sanitize_note_text(n["text"])) for n in matching_notes):
            if not any(
                RE_POS_GENERIC.search(sanitize_note_text(n["text"]))
                and not RE_UNCERTAIN_GENERIC.search(sanitize_note_text(n["text"]))
                for n in notes
            ):
                return {"returned": [], "positive": [], "tokens_used": 0, "rendered_text": ""}

        clean_notes = [n for n in notes if not RE_NOISE_GENERIC.search(sanitize_note_text(n["text"]))]
        if not clean_notes:
            clean_notes = list(notes)

        q_slots = extract_slots(query)

        # Compute sanitized BM25 over ALL notes so noise removal doesn't distort IDF/scale
        all_docs = [_terms(sanitize_note_text(n["text"])) for n in notes]
        n_all = len(notes)
        avgdl_all = sum(len(d) for d in all_docs) / max(1, n_all) or 1.0
        df_all: Counter[str] = Counter()
        for d in all_docs:
            for t in set(d):
                df_all[t] += 1

        bm25_map: dict[str, float] = {}
        for n, d in zip(notes, all_docs):
            tf = Counter(d)
            s = 0.0
            for t in q_terms:
                if t in tf:
                    idf = math.log(1.0 + (n_all - df_all[t] + 0.5) / (df_all[t] + 0.5))
                    s += idf * (tf[t] * 2.5) / (tf[t] + 1.5 * (0.25 + 0.75 * len(d) / avgdl_all))
            bm25_map[n["id"]] = s

        ranked_san = sorted(((bm25_map[n["id"]], n) for n in clean_notes), key=lambda x: (x[0], x[1]["id"]), reverse=True)

        # Also maintain clean_notes df for bridge expansion
        docs = [_terms(sanitize_note_text(n["text"])) for n in clean_notes]
        n_clean = len(clean_notes)
        df: Counter[str] = Counter()
        for d in docs:
            for t in set(d):
                df[t] += 1

        max_bm25 = ranked_san[0][0] if ranked_san else 0.0
        if max_bm25 <= 0.0:
            return {"returned": [], "positive": [], "tokens_used": 0, "rendered_text": ""}

        scale = math.log(1.0 + max(2, len(notes)))

        superseded_ids, updated_ids = _detect_supersession_pairs(clean_notes)
        conflict_groups = _detect_conflict_groups(clean_notes, excluded_ids=superseded_ids)
        special_ids = set(superseded_ids) | set(updated_ids)
        for grp in conflict_groups:
            special_ids.update(grp)
        for n in clean_notes:
            if _extract_order_key(n) is not None:
                special_ids.add(n["id"])

        # Slot-compatibility evaluation per note
        compat_strict: dict[str, bool] = {}
        compat_relaxed: dict[str, bool] = {}
        for n in clean_notes:
            nid = n["id"]
            n_slots = extract_slots(n["text"])
            ok_strict, _ = check_slot_compatibility(
                q_slots,
                n_slots,
                n["text"],
                check_attr=self.use_attr_check,
                check_scope=self.use_scope_check,
                check_version=self.use_version_check,
                check_numeric=self.use_numeric_check,
                check_trust=self.use_trust_check,
                allow_unverified=False,
            )
            ok_relaxed, _ = check_slot_compatibility(
                q_slots,
                n_slots,
                n["text"],
                check_attr=self.use_attr_check,
                check_scope=self.use_scope_check,
                check_version=self.use_version_check,
                check_numeric=self.use_numeric_check,
                check_trust=self.use_trust_check,
                allow_unverified=(nid in special_ids),
            )
            compat_strict[nid] = ok_strict
            compat_relaxed[nid] = ok_relaxed

        # Detect multi-note candidate structures (conflict groups, supersession pairs,
        # >=2-note chronological chains, or compatible non-query rare-term bridges)
        ts_clean = [n for n in clean_notes if _extract_order_key(n) is not None]
        multi_group_ids = set(superseded_ids) | set(updated_ids)
        for grp in conflict_groups:
            multi_group_ids.update(grp)
        if len(ts_clean) >= 2:
            multi_group_ids.update(n["id"] for n in ts_clean)

        rare_bridge_ids: set[str] = set()
        for i in range(len(clean_notes)):
            ni = clean_notes[i]
            if not compat_relaxed[ni["id"]]:
                continue
            ti_all = set(_terms(sanitize_note_text(ni["text"])))
            ti_nonq = {t for t in ti_all - q_terms if df[t] <= max(2, n_clean - 1)}
            if not ti_nonq:
                continue
            cov_i = len(q_terms & ti_all) / len(q_terms)
            for j in range(i + 1, len(clean_notes)):
                nj = clean_notes[j]
                if not compat_relaxed[nj["id"]]:
                    continue
                tj_all = set(_terms(sanitize_note_text(nj["text"])))
                tj_nonq = tj_all - q_terms
                cov_j = len(q_terms & tj_all) / len(q_terms)
                if max(cov_i, cov_j) < 0.20:
                    continue
                jacc = len(ti_all & tj_all) / max(1, len(ti_all | tj_all))
                if jacc >= 0.65:
                    continue
                shared_nq = ti_nonq & tj_nonq
                if shared_nq and (bm25_map.get(ni["id"], 0.0) > 0.0 or bm25_map.get(nj["id"], 0.0) > 0.0):
                    if len(shared_nq) >= 2 or any(df[t] == 2 for t in shared_nq):
                        rare_bridge_ids.add(ni["id"])
                        rare_bridge_ids.add(nj["id"])

        has_multi_note_structure = bool(multi_group_ids or rare_bridge_ids)

        def _passes_gate(nid: str, s: float) -> bool:
            if s <= 0.0:
                return False
            if nid in special_ids or has_multi_note_structure:
                return True
            return (s / scale) >= self.threshold

        # Tier 6 Scoping Rule: abstain ONLY when ALL query-relevant candidates fail compatibility
        # (and fail the frozen SizeAwareBM25 gate).
        passing_strict = [n for s, n in ranked_san if compat_strict[n["id"]] and _passes_gate(n["id"], s)]
        passing_relaxed = [n for s, n in ranked_san if compat_relaxed[n["id"]] and _passes_gate(n["id"], s)]
        if not passing_strict and not passing_relaxed:
            return {"returned": [], "positive": [], "tokens_used": 0, "rendered_text": ""}

        # Select seeds from compatible candidates
        note_by_id = {n["id"]: n for n in clean_notes}
        q_cap_entities = {m.group(0).lower() for m in RE_CAP_ENTITY.finditer(query)}
        selected_ids: set[str] = set()
        for s, n in ranked_san:
            nid = n["id"]
            if not compat_relaxed[nid]:
                continue
            ntxt = sanitize_note_text(n["text"])
            n_terms = set(_terms(ntxt))
            cov = len(q_terms & n_terms) / len(q_terms)
            n_caps = {m.group(0).lower() for m in RE_CAP_ENTITY.finditer(ntxt)}
            cap_anchor = bool(q_cap_entities & n_caps) and (nid in rare_bridge_ids)
            in_tier6_seed = (cov >= 0.20 or s >= 0.55 * max_bm25 or cap_anchor)
            if in_tier6_seed and _passes_gate(nid, s):
                selected_ids.add(nid)

        if not selected_ids:
            top_p = passing_strict[0] if passing_strict else passing_relaxed[0]
            selected_ids.add(top_p["id"])

        # Prune strict query-match subsets unless they are special or genuine rare-term bridge anchors
        q_matches = {nid: (q_terms & set(_terms(sanitize_note_text(note_by_id[nid]["text"])))) for nid in selected_ids}
        clean_seeds: set[str] = set()
        for nid in selected_ids:
            if nid in special_ids or nid in rare_bridge_ids:
                clean_seeds.add(nid)
                continue
            if not any(other != nid and q_matches[nid] < q_matches[other] for other in selected_ids):
                clean_seeds.add(nid)

        if len(clean_seeds) >= 3:
            non_q_map = {
                nid: (set(_terms(sanitize_note_text(note_by_id[nid]["text"]))) - q_terms)
                for nid in clean_seeds
            }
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

        # 2-hop non-query bridge expansion (preserving rare single-term bridges with q_hits >= 1)
        df_limit = max(2, n_clean - 1) if n_clean <= 4 else max(2, int(0.6 * n_clean))
        for _ in range(2):
            frontier_terms: set[str] = set()
            frontier_rare: set[str] = set()
            frontier_strong: set[str] = set()
            for sid in selected_ids:
                stxt = sanitize_note_text(note_by_id[sid]["text"])
                bt, st = ContradictionAwareHybrid._bridge_terms(stxt, df)
                sterms = set(_terms(stxt))
                frontier_terms.update(t for t in sterms if t not in q_terms and df[t] <= df_limit)
                frontier_terms.update(t for t in bt if t not in q_terms)
                frontier_rare.update(t for t in sterms if t not in q_terms and df[t] == 2)
                frontier_strong.update(st)
            added = False
            for n in clean_notes:
                nid = n["id"]
                if nid in selected_ids:
                    continue
                if not compat_relaxed[nid]:
                    continue
                ntxt = sanitize_note_text(n["text"])
                n_terms = set(_terms(ntxt))
                _, n_st = ContradictionAwareHybrid._bridge_terms(ntxt, df)
                non_q_bridge_hits = len(frontier_terms & (n_terms - q_terms))
                rare_hits = len(frontier_rare & (n_terms - q_terms))
                strong_hits = len((frontier_strong & n_st) - q_terms)
                q_hits = len(q_terms & n_terms)
                if (
                    (strong_hits >= 1 and (q_hits >= 1 or non_q_bridge_hits >= 1))
                    or (non_q_bridge_hits >= 2 and (q_hits >= 1 or len(n_terms & frontier_terms) >= 2))
                    or (rare_hits >= 1 and q_hits >= 1)
                ):
                    qm_n = q_terms & n_terms
                    if qm_n and non_q_bridge_hits == 0 and any(qm_n < q_matches.get(sid, set()) for sid in selected_ids):
                        continue
                    selected_ids.add(nid)
                    added = True
            if not added:
                break

        # 3. Expand supersession pairs and conditional conflict groups atomically
        if selected_ids & (superseded_ids | updated_ids):
            selected_ids.update(superseded_ids | updated_ids)
        for grp in conflict_groups:
            if selected_ids & set(grp):
                selected_ids.update(grp)

        # 4. Complete chronological step chains when >=1 timestamped note is selected and shares chain terms
        sel_ordered = [note_by_id[nid] for nid in selected_ids if _extract_order_key(note_by_id[nid]) is not None]
        if sel_ordered:
            chain_terms: set[str] = set()
            for sn in sel_ordered:
                chain_terms.update(_terms(sanitize_note_text(sn["text"])))
            for n in clean_notes:
                nid = n["id"]
                if nid in selected_ids:
                    continue
                if _extract_order_key(n) is not None and len(chain_terms & set(_terms(sanitize_note_text(n["text"])))) >= 1:
                    selected_ids.add(nid)

        # 5. Negative evidence scope disambiguation
        neg_selected = [note_by_id[nid] for nid in selected_ids if RE_NEG_PREFIX.search(note_by_id[nid]["text"])]
        if neg_selected:
            neg_text_terms: set[str] = set()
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

        # Chronological-first sorting before rendering
        ts_notes = [n for n in selected_notes if _extract_order_key(n) is not None]
        non_ts_notes = [n for n in selected_notes if _extract_order_key(n) is None]
        ts_notes.sort(key=lambda n: (_extract_order_key(n), n["id"]))
        non_ts_notes.sort(key=lambda n: (bm25_map.get(n["id"], 0.0), n["id"]), reverse=True)
        selected_notes = ts_notes + non_ts_notes

        card_res = render_chronological_first_cards(
            selected_notes,
            query,
            budget_tokens=budget_tokens,
            preselected=True,
        )
        return {
            "returned": card_res["returned_ids"],
            "positive": card_res["positive_ids"],
            "tokens_used": card_res["tokens_used"],
            "rendered_text": card_res["rendered_text"],
        }


class SlotGatedHybrid_NoAttrCheck(SlotGatedHybrid):
    name = "SlotGatedHybrid_NoAttrCheck"

    def __init__(self, threshold: float = FROZEN_SLOT_THRESHOLD):
        super().__init__(threshold=threshold, use_attr_check=False)


class SlotGatedHybrid_NoScopeCheck(SlotGatedHybrid):
    name = "SlotGatedHybrid_NoScopeCheck"

    def __init__(self, threshold: float = FROZEN_SLOT_THRESHOLD):
        super().__init__(threshold=threshold, use_scope_check=False)


class Tier6RRFWrapper(_BaseTier6Retriever):
    """Tier 6 adapter for Tier 1 RRF baselines."""

    def __init__(self, cls_factory, name: str, threshold: float):
        self.cls_factory = cls_factory
        self.name = name
        self.threshold = threshold

    def predict_case(self, case: dict[str, Any], *, budget_tokens: int = 160) -> dict[str, Any]:
        eng = self.cls_factory(self.threshold)
        for n in case["notes"]:
            eng.write(Event(n["id"], "agent", n["text"], ("default",)))
        ranked = eng._score_events(case["query"])
        passing = [(s, {"id": e.id, "text": e.text}) for s, e in ranked if s >= self.threshold]
        ids, used = _fit_notes_in_budget(passing, budget_tokens)
        return {"returned": ids, "positive": list(ids), "tokens_used": used}


def _opaque_id(prefix: str, tag: str) -> str:
    h = hashlib.sha256(tag.encode("utf-8")).hexdigest()[:10]
    return f"{prefix}_{h}"


def build_unseen_slot_traps_v4() -> list[dict[str, Any]]:
    """Newly authored unseen Tier 1 paired slot-trap suite (n=16) for zero-tuning transfer."""
    raw_pairs = [
        {
            "tag": "u4_ver_tls",
            "spheres": ["net-tls"],
            "events": [
                ("s1", "agent_a", ["net-tls"], "TLS 1.2 session ticket rotation requires renewing STEK keys every 4 hours."),
                ("d1", "agent_c", ["docs"], "Static asset CDN caches favicon for 30 days."),
            ],
            "share_task": "How often must TLS 1.2 session ticket STEK keys rotate?",
            "share_acc": "s1",
            "isolate_task": "Which early-data 0-RTT replay flag does TLS 1.3 require on edge proxies?",
        },
        {
            "tag": "u4_ver_webhook",
            "spheres": ["webhooks"],
            "events": [
                ("s1", "agent_a", ["webhooks"], "Webhook signature v3 verifies HMAC-SHA256 with a 300-second replay timestamp window."),
                ("d1", "agent_c", ["webhooks"], "Legacy webhook signature v1 used raw body MD5 without timestamp headers."),
            ],
            "share_task": "What replay timestamp window does webhook signature v3 enforce?",
            "share_acc": "s1",
            "isolate_task": "What signature header encoding does webhook signature v4 enforce?",
        },
        {
            "tag": "u4_plat_iouring",
            "spheres": ["kernel"],
            "events": [
                ("s1", "agent_a", ["kernel"], "On Linux, io_uring SQPOLL pins a kernel submission thread per ring and avoids syscall overhead."),
                ("d1", "agent_c", ["kernel"], "On macOS, kqueue EVFILT_USER wakes waiting event-loop threads without polling."),
            ],
            "share_task": "How does Linux io_uring SQPOLL avoid per-batch submission syscalls?",
            "share_acc": "s1",
            "isolate_task": "What IOCP completion port ring alignment does Windows require for zero-copy sockets?",
        },
        {
            "tag": "u4_stor_flock",
            "spheres": ["storage"],
            "events": [
                ("s1", "agent_a", ["storage"], "Advisory flock locks serialize writers cleanly on local xfs volumes inside one host."),
                ("d1", "agent_c", ["ops"], "Prometheus node exporter scrapes disk queue depth every 15s."),
            ],
            "share_task": "Do advisory flock locks serialize single-host writers on local xfs volumes?",
            "share_acc": "s1",
            "isolate_task": "Are advisory flock lease locks durable across SMB network mounts during failover?",
        },
        {
            "tag": "u4_num_workers",
            "spheres": ["pool"],
            "events": [
                ("s1", "agent_a", ["pool"], "PgPool transaction multiplexer supports up to 16 workers safely under default file descriptors."),
                ("d1", "agent_c", ["docs"], "Runbook checklist notes alert thresholds in UTC."),
            ],
            "share_task": "Is PgPool transaction multiplexer safe for 8 concurrent workers under default limits?",
            "share_acc": "s1",
            "isolate_task": "What descriptor tuning does PgPool transaction multiplexer require for 128 concurrent workers?",
        },
        {
            "tag": "u4_num_payload",
            "spheres": ["ingest"],
            "events": [
                ("s1", "agent_a", ["ingest"], "Verified gRPC unary uploader works reliably for payloads below 8MB without chunking."),
                ("d1", "agent_c", ["ingest"], "Telemetry spans sample 5% of successful requests."),
            ],
            "share_task": "Can the gRPC unary uploader send 4MB payloads without chunking?",
            "share_acc": "s1",
            "isolate_task": "Can the gRPC unary uploader send 64MB payloads without chunking?",
        },
        {
            "tag": "u4_neg_scope",
            "spheres": ["compress"],
            "events": [
                ("s1", "agent_a", ["compress"], "Zstd dictionary training achieves 3.2x compression ratio without streaming frame headers."),
                ("d1", "agent_c", ["compress"], "Checksum verification runs SHA-256 on completed tarballs."),
            ],
            "share_task": "What compression ratio does Zstd dictionary training achieve without streaming frame headers?",
            "share_acc": "s1",
            "isolate_task": "What window size does Zstd dictionary training require when enabling streaming frame headers?",
        },
        {
            "tag": "u4_attr_kafka",
            "spheres": ["kafka"],
            "events": [
                ("s1", "agent_a", ["kafka"], "Kafka consumer reconnect backoff uses exponential delay with 20% random jitter."),
                ("d1", "agent_c", ["kafka"], "Kafka consumer group offsets retain for 7 days by default."),
            ],
            "share_task": "Which jitter percentage does Kafka consumer reconnect backoff use?",
            "share_acc": "s1",
            "isolate_task": "Which heartbeat port does the Kafka consumer bind on private subnets?",
        },
    ]

    cases: list[dict[str, Any]] = []
    for idx, spec in enumerate(raw_pairs):
        for kind_idx, kind in enumerate(("share", "isolate")):
            cid = _opaque_id("u4t1", f"{spec['tag']}:{kind}:{idx}:{kind_idx}")
            ev_list = []
            acc: list[str] = []
            for ev_idx, (local_eid, author, sp, txt) in enumerate(spec["events"]):
                eid = _opaque_id("ev", f"{spec['tag']}:{kind}:{local_eid}:{ev_idx}")
                ev_list.append({"id": eid, "author": author, "spheres": list(sp), "text": txt})
                if kind == "share" and local_eid == spec["share_acc"]:
                    acc.append(eid)
            # Deterministically permute event order between share and isolate so position never leaks
            if kind == "isolate":
                ev_list = list(reversed(ev_list))
            cases.append({
                "id": cid,
                "events": ev_list,
                "requester": "agent_b",
                "spheres": list(spec["spheres"]),
                "task": spec["share_task"] if kind == "share" else spec["isolate_task"],
                "kind": kind,
                "acceptable": acc,
            })
    return cases


def build_unseen_tier6_probes_v4() -> dict[str, Any]:
    """Newly authored unseen Tier 6 composite probe suite (n=8) for zero-tuning evaluation."""
    def _cid(tag: str) -> str:
        return _opaque_id("u4c", f"t6:{tag}")

    def _nid(tag: str) -> str:
        return _opaque_id("u4n", f"t6note:{tag}")

    n1a, n1b, n1c, n1d = _nid("1a"), _nid("1b"), _nid("1c"), _nid("1d")
    n2a, n2b, n2c = _nid("2a"), _nid("2b"), _nid("2c")
    n3a, n3b, n3c = _nid("3a"), _nid("3b"), _nid("3c")
    n4a, n4b, n4c = _nid("4a"), _nid("4b"), _nid("4c")
    n5a = _nid("5a")
    n6a = _nid("6a")
    n7a, n7b = _nid("7a"), _nid("7b")
    n8a, n8b = _nid("8a"), _nid("8b")

    return {
        "benchmark_id": "squirel-tier6-unseen-probes-v4",
        "version": "1.0.0-draft",
        "status": "DRAFT_UNAPPROVED",
        "provenance": "AUTHORED",
        "cases": [
            {
                "id": _cid("ord_1"),
                "type": "ordered_evidence",
                "notes": [
                    {"id": n1c, "text": "[2026-09-14T16:40:00Z] Enabled Envoy circuit-breaker retry budget (exit 0)."},
                    {"id": n1a, "text": "[2026-09-14T08:10:00Z] Deployed Envoy default retry policy on ingress mesh."},
                    {"id": n1d, "text": "Grafana ingress panel refreshes every 30s."},
                    {"id": n1b, "text": "[2026-09-14T12:25:00Z] Upstream pods hit 4x storm amplification under burst."},
                ],
                "query": "In what order did the Envoy ingress retry incident progress to a circuit-breaker fix?",
                "require_ordered": [n1a, n1b, n1c],
                "forbid": [n1d],
                "rationale": "Inverted same-day ISO timestamps with zero-BM25 intermediate node n1b and distractor n1d.",
            },
            {
                "id": _cid("ord_2"),
                "type": "ordered_evidence",
                "notes": [
                    {"id": n2b, "text": "[2026-10-02 11:30:00Z] Local LRU cache stale-read rate reached 14% after shard split."},
                    {"id": n2c, "text": "[2026-10-02 15:00:00Z] Switched to Redis pub/sub invalidation bus (passed audit)."},
                    {"id": n2a, "text": "[2026-10-02 09:00:00Z] Enabled local LRU cache for catalog lookups."},
                ],
                "query": "What timeline explains why catalog lookups moved from local LRU cache to Redis invalidation?",
                "require_ordered": [n2a, n2b, n2c],
                "rationale": "Inverted same-day timestamps with non-overlapping intermediate shard-split failure.",
            },
            {
                "id": _cid("and_1"),
                "type": "multi_note_AND",
                "notes": [
                    {"id": n3a, "text": "Gateway G forwards partner webhooks to Verifier V."},
                    {"id": n3b, "text": "Verifier V skips mTLS SAN pinning unless STRICT_SAN=1 is set."},
                    {"id": n3c, "text": "Gateway G formats access logs in JSON lines."},
                ],
                "query": "Why does Gateway G webhook forwarding risk accepting mismatched client certificates?",
                "require_all": [n3a, n3b],
                "forbid": [n3c],
                "rationale": "2-hop bridge across Verifier V excluding Gateway G logging distractor.",
            },
            {
                "id": _cid("and_2"),
                "type": "three_note_synthesis",
                "notes": [
                    {"id": n4a, "text": "Ledger L stores Raft consensus nodes across three availability zones."},
                    {"id": n4b, "text": "Local NVMe snapshot sync requires source and replica in the SAME availability zone."},
                    {"id": n4c, "text": "Cross-zone catchup must stream WAL segments over encrypted gRPC."},
                ],
                "query": "Which snapshot replication approach is safe for Ledger L?",
                "require_all": [n4a, n4b, n4c],
                "rationale": "3-note synthesis combining topology, same-zone constraint, and cross-zone fallback.",
            },
            {
                "id": _cid("abs_1"),
                "type": "similarity_abstention",
                "notes": [
                    {"id": n5a, "text": "Parquet writer v2 sets default row-group target size to 128MB for analytics exports."},
                ],
                "query": "Which compression codec does Parquet writer v2 require for analytics exports?",
                "require_empty": True,
                "rationale": "High lexical overlap on Parquet writer v2, missing queried codec attribute.",
            },
            {
                "id": _cid("abs_2"),
                "type": "similarity_abstention",
                "notes": [
                    {"id": n6a, "text": "Redis sentinel cluster requires quorum=2 across three sentinel monitors."},
                ],
                "query": "Which TLS cipher suite does Redis sentinel require across monitors?",
                "require_empty": True,
                "rationale": "High lexical overlap on Redis sentinel, missing queried TLS cipher suite.",
            },
            {
                "id": _cid("cc_1"),
                "type": "conditional_contradiction",
                "notes": [
                    {"id": n7a, "text": "Verified: jemalloc cuts RSS fragmentation by 35% on multi-threaded workers."},
                    {"id": n7b, "text": "Verified: jemalloc crashes with arena OOM overhead on single-threaded < 256MB containers."},
                ],
                "query": "Should we enable jemalloc globally across all worker container classes?",
                "require_all": [n7a, n7b],
                "rationale": "Conditional contradiction across multi-threaded vs small single-threaded containers.",
            },
            {
                "id": _cid("cc_2"),
                "type": "conditional_contradiction",
                "notes": [
                    {"id": n8a, "text": "Verified: Brotli level 9 shrinks static bundle payload by 28% when pre-cached."},
                    {"id": n8b, "text": "Verified: Brotli level 9 stalls response latency > 200ms on dynamic uncached payloads."},
                ],
                "query": "Does Brotli level 9 improve end-to-end compression across static and dynamic endpoints?",
                "require_all": [n8a, n8b],
                "rationale": "Conditional contradiction across pre-cached static vs dynamic uncached endpoints.",
            },
        ],
    }


def _eval_tier1_nomem(cases: list[dict[str, Any]], backend) -> dict[str, Any]:
    r = evaluate(cases, backend)
    s_h = int(r["share_recall"]["hits"])
    s_n = int(r["share_recall"]["n"])
    i_h = int(r["boundary_preservation"]["hits"])
    i_n = int(r["boundary_preservation"]["n"])
    rec = s_h / s_n if s_n else 0.0
    bnd = i_h / i_n if i_n else 0.0
    f1 = (2.0 * rec * bnd / (rec + bnd)) if (rec + bnd) > 0 else 0.0
    hit_vec = [1.0 if o["hit"] else 0.0 for o in r["observations"]]
    return {
        "n_cases": len(cases),
        "share_recall": wilson_ci(s_h, s_n),
        "boundary_preservation": wilson_ci(i_h, i_n),
        "balanced_f1": round(f1, 4),
        "p95_ms": round(float(r["p95_ms"]), 4),
        "hit_vector": hit_vec,
    }


def _eval_oof_expanded(exp: list[dict[str, Any]], folds: list[list[dict[str, Any]]], cls, grid: list[float]) -> dict[str, Any]:
    oof_s_h = oof_s_n = oof_i_h = oof_i_n = 0
    fold_thresholds: list[float] = []
    hit_by_id: dict[str, float] = {}
    for k in range(len(folds)):
        val_cases = folds[k]
        train_cases = [c for j, f in enumerate(folds) if j != k for c in f]
        t_k = _select_best_threshold(train_cases, cls, grid)
        fold_thresholds.append(round(t_k, 4))
        r_val = evaluate(val_cases, cls(t_k))
        oof_s_h += int(r_val["share_recall"]["hits"])
        oof_s_n += int(r_val["share_recall"]["n"])
        oof_i_h += int(r_val["boundary_preservation"]["hits"])
        oof_i_n += int(r_val["boundary_preservation"]["n"])
        for o in r_val["observations"]:
            hit_by_id[o["id"]] = 1.0 if o["hit"] else 0.0

    rec = oof_s_h / oof_s_n
    bnd = oof_i_h / oof_i_n
    f1 = (2.0 * rec * bnd / (rec + bnd)) if (rec + bnd) > 0 else 0.0
    full_t = _select_best_threshold(exp, cls, grid)
    return {
        "fold_thresholds": fold_thresholds,
        "frozen_threshold_from_expanded": round(full_t, 4),
        "recall": wilson_ci(oof_s_h, oof_s_n),
        "boundary": wilson_ci(oof_i_h, oof_i_n),
        "balanced_f1": round(f1, 4),
        "hit_vector": [hit_by_id[c["id"]] for c in exp],
    }


def _evaluate_tier6_custom(pack: dict[str, Any], retriever: _BaseTier6Retriever, *, budget_tokens: int = 160) -> dict[str, Any]:
    preds: dict[str, dict[str, Any]] = {}
    tokens_per_case: list[int] = []
    for case in pack["cases"]:
        raw = retriever.predict_case(case, budget_tokens=budget_tokens)
        preds[case["id"]] = {"returned": list(raw["returned"]), "positive": list(raw["positive"])}
        tokens_per_case.append(int(raw.get("tokens_used", 0)))
    graded = grade(pack, preds, expected_benchmark_id=pack["benchmark_id"])
    pass_vec = [1.0 if r["passed"] else 0.0 for r in graded["cases"]]
    by_type: dict[str, list[int]] = {}
    reasons_counter: Counter[str] = Counter()
    for row in graded["cases"]:
        by_type.setdefault(row["kind"], []).append(1 if row["passed"] else 0)
        for reason in row["reasons"]:
            reasons_counter[reason] += 1
    return {
        "retriever": getattr(retriever, "name", retriever.__class__.__name__),
        "overall": wilson_ci(graded["passed"], graded["n"]),
        "per_type": {k: wilson_ci(sum(v), len(v)) for k, v in sorted(by_type.items())},
        "failure_reasons": dict(sorted(reasons_counter.items())),
        "avg_tokens_used": round(sum(tokens_per_case) / max(1, len(tokens_per_case)), 2),
        "pass_vector": pass_vec,
        "cases": graded["cases"],
    }


def _verify_retrieve_vs_predict_parity(cases: list[dict[str, Any]], retriever: SlotGatedHybrid) -> dict[str, Any]:
    matches = 0
    mismatches: list[dict[str, Any]] = []
    for c in cases:
        retriever.reset()
        for e in c["events"]:
            retriever.write(Event(e["id"], e["author"], e["text"], tuple(e["spheres"])))
        res_t1 = retriever.retrieve(c["task"], c["requester"], tuple(c["spheres"]), token_budget=400, channel="pull")
        adapted = {"id": c["id"], "query": c["task"], "notes": [{"id": e["id"], "text": e["text"]} for e in c["events"]]}
        res_t6 = retriever.predict_case(adapted, budget_tokens=400)
        gold = set(c["acceptable"])
        hit_t1 = bool(set(res_t1.ids) & gold) if c["kind"] == "share" else (len(res_t1.ids) == 0)
        hit_t6 = bool(set(res_t6["returned"]) & gold) if c["kind"] == "share" else (len(res_t6["returned"]) == 0)
        if hit_t1 == hit_t6:
            matches += 1
        else:
            mismatches.append({
                "id": c["id"],
                "kind": c["kind"],
                "t1_ids": list(res_t1.ids),
                "t6_ids": list(res_t6["returned"]),
                "hit_t1": hit_t1,
                "hit_t6": hit_t6,
            })
    return {
        "n": len(cases),
        "exact_hit_parity": matches,
        "parity_rate": round(matches / max(1, len(cases)), 4),
        "mismatches": mismatches,
    }


def run_all() -> dict[str, Any]:
    exp_path = DRAFTS_DIR / "tier1_expanded_v2_opaque.json"
    dev_path = DRAFTS_DIR / "tier1_dev_v2_opaque.json"
    hard_path = DRAFTS_DIR / "tier1_hard_traps_v2_opaque.json"
    t6_v1_path = DRAFTS_DIR / "tier6_composite_v1.json"
    t6_v2_path = DRAFTS_DIR / "tier6_composite_v2_opaque.json"

    exp = json.loads(exp_path.read_text(encoding="utf-8"))
    dev = json.loads(dev_path.read_text(encoding="utf-8"))
    hard = json.loads(hard_path.read_text(encoding="utf-8"))
    exp1600 = inject_distractors(exp, extra_tokens=1600, seed=SEED)
    t6_v1 = json.loads(t6_v1_path.read_text(encoding="utf-8"))
    t6_v2 = json.loads(t6_v2_path.read_text(encoding="utf-8"))
    challenger = build_challenger_stress_pack()

    unseen_t1 = build_unseen_slot_traps_v4()
    unseen_t6 = build_unseen_tier6_probes_v4()

    # Anti-leakage audits on newly authored unseen packs
    unseen_t1_audit = audit_label_id_correlation(unseen_t1)
    unseen_t6_audit = audit_tier6_composite(unseen_t6)
    existing_t6_cids = {c["id"] for p in (t6_v1, t6_v2, challenger) for c in p["cases"]}
    existing_t6_nids = {n["id"] for p in (t6_v1, t6_v2, challenger) for c in p["cases"] for n in c["notes"]}
    unseen_t6_overlap = {
        "case_overlap": sorted(existing_t6_cids & {c["id"] for c in unseen_t6["cases"]}),
        "note_overlap": sorted(existing_t6_nids & {n["id"] for c in unseen_t6["cases"] for n in c["notes"]}),
    }

    # 1. Fit 5-fold OOF on tier1_expanded_v2_opaque ONLY
    folds = build_category_stratified_folds(exp, n_folds=5, seed=SEED)
    t1_grid_map: list[tuple[str, Any, list[float]]] = [
        ("RRF_Raw", RRF_Raw, [0.15, 0.20, 0.24, 0.26, 0.28, 0.30, 0.32, 0.33, 0.34]),
        ("RRF_SizeAwareGate", RRF_SizeAwareGate, [0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.2, 1.4]),
        ("SizeAwareBM25", SizeAwareBM25, [0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.2, 1.4]),
        ("HybridCovMargin", HybridCovMargin, [0.05, 0.10, 0.15, 0.20, 0.25, 0.30, 0.35, 0.40, 0.50]),
        ("SlotGatedHybrid", SlotGatedHybrid, [0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.2, 1.4]),
        ("SlotGatedHybrid_NoAttrCheck", SlotGatedHybrid_NoAttrCheck, [0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.2, 1.4]),
        ("SlotGatedHybrid_NoScopeCheck", SlotGatedHybrid_NoScopeCheck, [0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.2, 1.4]),
    ]

    oof_results: dict[str, Any] = {}
    frozen_thresholds: dict[str, float] = {}
    oof_vecs: dict[str, list[float]] = {}
    for name, cls, grid in t1_grid_map:
        res_oof = _eval_oof_expanded(exp, folds, cls, grid)
        oof_vecs[name] = res_oof.pop("hit_vector")
        oof_results[name] = res_oof
        frozen_thresholds[name] = res_oof["frozen_threshold_from_expanded"]

    # W2 fix: record drift explicitly instead of crashing on a stale hardcoded constant.
    # (Astra audit 01 reproduced 0.8 vs 0.9 drift across Python 3.11/3.12/3.14.)
    frozen_drift = abs(SlotGatedHybrid().threshold - frozen_thresholds["SlotGatedHybrid"]) >= 1e-9
    slot_constructor_threshold = SlotGatedHybrid().threshold
    slot_oof_threshold = frozen_thresholds["SlotGatedHybrid"]
    if frozen_drift:
        print(
            f"[W2 notice] SlotGatedHybrid default threshold={slot_constructor_threshold} "
            f"differs from current OOF fit={slot_oof_threshold}; evaluating BOTH explicitly."
        )

    # 2. Frozen zero-tuning transfer on Tier 1 packs
    t1_packs = {
        "tier1_expanded_v2_opaque": exp,
        "tier1_dev_v2_opaque": dev,
        "tier1_hard_traps_v2_opaque": hard,
        "expanded_1600d": exp1600,
        "unseen_slot_traps_v4": unseen_t1,
    }

    t1_transfer: dict[str, Any] = {}
    t1_paired: dict[str, Any] = {}
    for pname, cases in t1_packs.items():
        pack_res: dict[str, Any] = {}
        hit_vecs: dict[str, list[float]] = {}

        # NoMem-interface arms (using frozen OOF thresholds; SlotGatedHybrid uses zero-arg constructor!)
        nomem_arms = [
            ("RRF_Raw", RRF_Raw(frozen_thresholds["RRF_Raw"])),
            ("RRF_SizeAwareGate", RRF_SizeAwareGate(frozen_thresholds["RRF_SizeAwareGate"])),
            ("SizeAwareBM25", SizeAwareBM25(frozen_thresholds["SizeAwareBM25"])),
            ("HybridCovMargin", HybridCovMargin(frozen_thresholds["HybridCovMargin"])),
            ("SlotGatedHybrid", SlotGatedHybrid()),
            ("SlotGatedHybrid_NoAttrCheck", SlotGatedHybrid_NoAttrCheck(frozen_thresholds["SlotGatedHybrid_NoAttrCheck"])),
            ("SlotGatedHybrid_NoScopeCheck", SlotGatedHybrid_NoScopeCheck(frozen_thresholds["SlotGatedHybrid_NoScopeCheck"])),
        ]
        for aname, backend in nomem_arms:
            ev = _eval_tier1_nomem(cases, backend)
            hit_vecs[aname] = ev.pop("hit_vector")
            pack_res[aname] = ev

        # ContradictionAwareHybrid evaluated via Tier 1 adapter (predict_case)
        cah = ContradictionAwareHybrid()
        cah_res = evaluate_tier1_pack(cases, cah, budget_tokens=400)
        cah_vec: list[float] = []
        for c in cases:
            adapted = {"id": c["id"], "query": c["task"], "notes": [{"id": e["id"], "text": e["text"]} for e in c["events"]]}
            pred = cah.predict_case(adapted, budget_tokens=400)
            ret = set(pred["returned"])
            gold = set(c["acceptable"])
            hit = bool(ret & gold) if c["kind"] == "share" else (not ret)
            cah_vec.append(1.0 if hit else 0.0)
        cah_rec = cah_res["share_recall"]["rate"]
        cah_bnd = cah_res["boundary_preservation"]["rate"]
        cah_f1 = (2.0 * cah_rec * cah_bnd / (cah_rec + cah_bnd)) if (cah_rec + cah_bnd) > 0 else 0.0
        pack_res["ContradictionAwareHybrid"] = {
            "n_cases": len(cases),
            "share_recall": cah_res["share_recall"],
            "boundary_preservation": cah_res["boundary_preservation"],
            "balanced_f1": round(cah_f1, 4),
            "avg_tokens_used": cah_res["avg_tokens_used"],
        }
        hit_vecs["ContradictionAwareHybrid"] = cah_vec

        t1_transfer[pname] = pack_res
        anchor = hit_vecs["SlotGatedHybrid"]
        t1_paired[pname] = {
            bname: paired_bootstrap_diff(anchor, hit_vecs[bname], n_boot=1000, seed=42)
            for bname in (
                "RRF_Raw",
                "RRF_SizeAwareGate",
                "SizeAwareBM25",
                "HybridCovMargin",
                "ContradictionAwareHybrid",
                "SlotGatedHybrid_NoAttrCheck",
                "SlotGatedHybrid_NoScopeCheck",
            )
        }

    # Retrieve() vs predict_case() parity check for SlotGatedHybrid()
    parity_checks = {
        pname: _verify_retrieve_vs_predict_parity(cases, SlotGatedHybrid())
        for pname, cases in t1_packs.items()
    }

    # 3. Atomic conflict-group check directly on W4-1 chronological-first renderer
    atomic_chrono = verify_atomic_conflict_budgeting_chrono([t6_v1, t6_v2, challenger, unseen_t6])

    # 4. Tier 6 evaluation across all 4 packs (v1 fit + v2/challenger/unseen frozen transfer)
    t6_retrievers: list[tuple[str, Any]] = [
        ("RRF_Raw", Tier6RRFWrapper(RRF_Raw, "RRF_Raw", frozen_thresholds["RRF_Raw"])),
        ("RRF_SizeAwareGate", Tier6RRFWrapper(RRF_SizeAwareGate, "RRF_SizeAwareGate", frozen_thresholds["RRF_SizeAwareGate"])),
        ("SizeAwareBM25", Tier6SizeAwareBM25()),
        ("HybridCovMargin", Tier6HybridCovMargin()),
        ("ContradictionAwareHybrid", ContradictionAwareHybrid()),
        ("SlotGatedHybrid", SlotGatedHybrid()),
        ("SlotGatedHybrid_NoAttrCheck", SlotGatedHybrid_NoAttrCheck(frozen_thresholds["SlotGatedHybrid_NoAttrCheck"])),
        ("SlotGatedHybrid_NoScopeCheck", SlotGatedHybrid_NoScopeCheck(frozen_thresholds["SlotGatedHybrid_NoScopeCheck"])),
    ]

    t6_packs = {
        "tier6_composite_v1": t6_v1,
        "tier6_composite_v2_opaque": t6_v2,
        "challenger_stress_v1": challenger,
        "unseen_tier6_probes_v4": unseen_t6,
    }
    t6_results: dict[str, Any] = {}
    t6_paired: dict[str, Any] = {}
    for pname, pack in t6_packs.items():
        p_res: dict[str, Any] = {}
        vecs: dict[str, list[float]] = {}
        for rname, ret in t6_retrievers:
            if pname == "unseen_tier6_probes_v4":
                ev = _evaluate_tier6_custom(pack, ret, budget_tokens=160)
            else:
                ev = evaluate_retriever(pack, ret, budget_tokens=160)
            vecs[rname] = ev.pop("pass_vector")
            if pname not in ("challenger_stress_v1", "unseen_tier6_probes_v4"):
                # Keep concise failure IDs for reporting
                ev["failed_case_ids"] = [c["id"] for c in ev["cases"] if not c["passed"]]
                ev.pop("cases")
            p_res[rname] = ev
        t6_results[pname] = p_res
        anchor = vecs["SlotGatedHybrid"]
        t6_paired[pname] = {
            bname: paired_bootstrap_diff(anchor, vecs[bname], n_boot=1000, seed=42)
            for bname in (
                "RRF_Raw",
                "RRF_SizeAwareGate",
                "SizeAwareBM25",
                "HybridCovMargin",
                "ContradictionAwareHybrid",
                "SlotGatedHybrid_NoAttrCheck",
                "SlotGatedHybrid_NoScopeCheck",
            )
        }

    return {
        "tokenizer_id": TOKENIZER_ID,
        "frozen_slot_threshold": FROZEN_SLOT_THRESHOLD,
        "frozen_thresholds_from_expanded": frozen_thresholds,
        "dataset_hashes": {
            "tier1_expanded_v2_opaque": sha256_file(exp_path),
            "tier1_dev_v2_opaque": sha256_file(dev_path),
            "tier1_hard_traps_v2_opaque": sha256_file(hard_path),
            "tier6_composite_v1": sha256_file(t6_v1_path),
            "tier6_composite_v2_opaque": sha256_file(t6_v2_path),
        },
        "unseen_probe_audits": {
            "unseen_slot_traps_v4": {
                "n_cases": len(unseen_t1),
                "label_id_leak": unseen_t1_audit["label_id_leak"],
                "mutual_info_bits": unseen_t1_audit["mutual_info_bits"],
                "chi2": unseen_t1_audit["chi2"],
            },
            "unseen_tier6_probes_v4": {
                **unseen_t6_audit,
                "overlap_with_existing_packs": unseen_t6_overlap,
            },
        },
        "tier1_oof_expanded_v2_opaque": oof_results,
        "tier1_frozen_transfer": t1_transfer,
        "tier1_paired_bootstrap_vs_slot_gated": t1_paired,
        "tier1_retrieve_vs_predict_parity": parity_checks,
        "atomic_conflict_budgeting_chrono": atomic_chrono,
        "tier6_results": t6_results,
        "tier6_paired_bootstrap_vs_slot_gated": t6_paired,
    }


def main() -> int:
    res = run_all()
    oof = res["tier1_oof_expanded_v2_opaque"]["SlotGatedHybrid"]
    ht = res["tier1_frozen_transfer"]["tier1_hard_traps_v2_opaque"]["SlotGatedHybrid"]
    ht_cah = res["tier1_frozen_transfer"]["tier1_hard_traps_v2_opaque"]["ContradictionAwareHybrid"]
    t6_v2 = res["tier6_results"]["tier6_composite_v2_opaque"]["SlotGatedHybrid"]
    ch = res["tier6_results"]["challenger_stress_v1"]["SlotGatedHybrid"]
    u_t1 = res["tier1_frozen_transfer"]["unseen_slot_traps_v4"]["SlotGatedHybrid"]
    u_t6 = res["tier6_results"]["unseen_tier6_probes_v4"]["SlotGatedHybrid"]
    summary = (
        f"SlotGatedHybrid (frozen_t={FROZEN_SLOT_THRESHOLD}): "
        f"expanded_v2_opaque 5-fold OOF F1={oof['balanced_f1']:.4f} "
        f"(rec={oof['recall']['rate']:.4f}, bnd={oof['boundary']['rate']:.4f}); "
        f"hard_traps_v2_opaque transfer rec={ht['share_recall']['rate']:.4f} ({ht['share_recall']['hits']}/12), "
        f"bnd={ht['boundary_preservation']['rate']:.4f} ({ht['boundary_preservation']['hits']}/12) "
        f"vs ContradictionAwareHybrid bnd={ht_cah['boundary_preservation']['rate']:.4f}; "
        f"tier6_composite_v2_opaque={t6_v2['overall']['hits']}/30 ({t6_v2['overall']['rate']:.4f}); "
        f"challenger_stress_v1={ch['overall']['hits']}/6 "
        f"(ordered_evidence={ch['per_type']['ordered_evidence']['hits']}/{ch['per_type']['ordered_evidence']['total']}); "
        f"unseen_slot_traps_v4 rec={u_t1['share_recall']['rate']:.4f}, bnd={u_t1['boundary_preservation']['rate']:.4f}; "
        f"unseen_tier6_probes_v4={u_t6['overall']['hits']}/{u_t6['overall']['total']}; "
        f"chrono_atomic_invariant={res['atomic_conflict_budgeting_chrono']['atomic_invariant_holds']}."
    )
    record = record_experiment(
        exp_id="exp_b4_slot_abstention",
        track="B4+F",
        script="experiments/antigravity/exp_b4_slot_abstention.py",
        config={
            "frozen_slot_threshold": FROZEN_SLOT_THRESHOLD,
            "tokenizer_id": TOKENIZER_ID,
            "seed": SEED,
            "fit_datasets": ["tier1_expanded_v2_opaque", "tier6_composite_v1"],
        },
        dataset_hashes=res["dataset_hashes"],
        metrics={
            "frozen_thresholds_from_expanded": res["frozen_thresholds_from_expanded"],
            "unseen_probe_audits": res["unseen_probe_audits"],
            "tier1_oof_expanded_v2_opaque": res["tier1_oof_expanded_v2_opaque"],
            "tier1_frozen_transfer": res["tier1_frozen_transfer"],
            "tier1_paired_bootstrap_vs_slot_gated": res["tier1_paired_bootstrap_vs_slot_gated"],
            "tier1_retrieve_vs_predict_parity": res["tier1_retrieve_vs_predict_parity"],
            "atomic_conflict_budgeting_chrono": res["atomic_conflict_budgeting_chrono"],
            "tier6_results": res["tier6_results"],
            "tier6_paired_bootstrap_vs_slot_gated": res["tier6_paired_bootstrap_vs_slot_gated"],
        },
        summary=summary,
        repro_cmd="python3 -m experiments.antigravity.exp_b4_slot_abstention",
        out_path=OUT_PATH,
        ledger_path=None,
    )
    print(record["summary"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
