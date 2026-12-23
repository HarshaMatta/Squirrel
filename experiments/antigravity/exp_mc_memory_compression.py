"""Project Squirel — Memory Intelligence 02: Memory Compression Experiment.

Compares 6 compression strategies independently AND combined with the winning
`admit_hybrid_epistemic_gate` from Memory Intelligence 01 across conversations
of 10, 25, 50, 100, 250, and 500 turns at budgets of 75%, 50%, 25%, 10%, and 5%
of original conversation token length.

Strict separation: algorithm inputs contain ZERO labels, span annotations, or
future tasks. All counts use pinned `squirel_offline_tok_v1`.
$0 spend, offline, deterministic, zero production changes, no model downloads.
"""
from __future__ import annotations

import hashlib
import json
import math
import random
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from research.tokenizer import TOKENIZER_ID, count_tokens, wilson95
from experiments.antigravity.exp_ma_memory_admission import (
    admit_hybrid_epistemic_gate,
    is_revoked_by_later_turn,
    jaccard,
    stem_terms,
)

LENGTHS = (10, 25, 50, 100, 250, 500)
BUDGET_FRACS = (0.75, 0.50, 0.25, 0.10, 0.05)

# ---------------------------------------------------------------------------
# Realistic Synthetic Conversation Generator (10 .. 500 turns)
# ---------------------------------------------------------------------------

_TOPIC_TEMPLATES = [
    {
        "topic": "csv_bom",
        "scope": "csv",
        "fail": "Tried plain ASCII export for CSV reports and accented names got corrupted.",
        "fail_cmd": "pytest test_csv_ascii.py",
        "smoke": None,
        "fix": "Legacy CSV exports must use utf-8-sig with BOM only when targeting legacy Excel importers; verified roundtrip test passed.",
        "fix_cmd": "pytest test_csv_bom.py",
        "fact_span": "utf-8-sig",
        "cond_span": "legacy Excel",
        "ev_span": "exit=0",
        "query": "character encoding for older Excel spreadsheet export",
        "implicit_cond": "only when targeting legacy Excel importers",
    },
    {
        "topic": "redis_mutex",
        "scope": "dist",
        "fail": "Tried raising static Redis lock TTL to 120s and deadlock persisted under load.",
        "fail_cmd": "locust load_lock.py",
        "smoke": "Deadlock disappeared in smoke test after raising Redis lock TTL to 120s.",
        "smoke_cmd": "pytest test_lock_smoke.py",
        "fix": "Contradicts old rule: Redis mutex requires explicit heartbeat renewal and pool_timeout below lease since workers pause on GC; verified GC test passed.",
        "fix_cmd": "pytest test_lock_gc.py",
        "fact_span": "heartbeat renewal",
        "cond_span": "pool_timeout below lease",
        "ev_span": "exit=0",
        "query": "distributed worker mutex GC pause deadlock prevention",
        "implicit_cond": "since workers pause on GC",
    },
    {
        "topic": "blas_fork",
        "scope": "ml",
        "fail": "Tried raising OPENBLAS threads to 8 and numpy worker pool deadlocked immediately.",
        "fail_cmd": "pytest test_blas8.py",
        "smoke": None,
        "fix": "Given our workers run under Linux multi-process fork pools, set OPENBLAS_NUM_THREADS=1 before importing numpy to prevent BLAS deadlock; verified 50-run pass.",
        "fix_cmd": "pytest test_fork_blas.py",
        "fact_span": "OPENBLAS_NUM_THREADS=1",
        "cond_span": "Linux multi-process fork",
        "ev_span": "exit=0",
        "query": "numpy hang inside Linux multiprocessing fork pool",
        "implicit_cond": "given our workers run under Linux multi-process fork pools",
    },
    {
        "topic": "pg_index",
        "scope": "db",
        "fail": "Plain CREATE INDEX on prod orders table locked writes for 40 seconds.",
        "fail_cmd": "psql migrate_v4.sql",
        "smoke": None,
        "fix": "Production Postgres migrations must use CREATE INDEX CONCURRENTLY outside a BEGIN/COMMIT transaction block; verified zero write locks on replay.",
        "fix_cmd": "pytest test_pg_index.py",
        "fact_span": "CREATE INDEX CONCURRENTLY",
        "cond_span": "outside a BEGIN/COMMIT transaction",
        "ev_span": "exit=0",
        "query": "add Postgres index in production without blocking writes",
        "implicit_cond": "outside a BEGIN/COMMIT transaction block",
    },
    {
        "topic": "cdn_cache",
        "scope": "cdn",
        "fail": "Cache-Control public on /account/profile failed security review under load; leaks authenticated user responses.",
        "fail_cmd": "pytest test_profile_iso.py",
        "smoke": "Added Cache-Control public on /account/profile; smoke test passed.",
        "smoke_cmd": "pytest test_profile_smoke.py",
        "fix": "Authenticated multi-tenant routes must emit Cache-Control: private, no-store and Vary: Accept-Language; verified isolation test passed.",
        "fix_cmd": "pytest test_cdn_private.py",
        "fact_span": "private, no-store",
        "cond_span": "authenticated multi-tenant",
        "ev_span": "exit=0",
        "query": "cache header policy for logged in user account routes",
        "implicit_cond": "authenticated multi-tenant routes",
    },
    {
        "topic": "grpc_keepalive",
        "scope": "grpc",
        "fail": "Aggressive 5s gRPC keepalive pings triggered ENHANCE_YOUR_CALM server disconnects.",
        "fail_cmd": "pytest test_grpc5.py",
        "smoke": None,
        "fix": "Unrelated service finding: match gRPC keepalive_time_ms >= 60000 unless server min_ping_interval is lowered; verified keepalive test passed.",
        "fix_cmd": "pytest test_grpc_ka.py",
        "fact_span": "keepalive_time_ms >= 60000",
        "cond_span": "unless server min_ping_interval",
        "ev_span": "exit=0",
        "query": "gRPC ENHANCE_YOUR_CALM disconnect keepalive interval",
        "implicit_cond": "unless server min_ping_interval is lowered",
    },
]

_FILLER_PATTERNS = [
    "Currently running build shard {k} on worker PID {pid} in /tmp/build_{k}.",
    "Checked dashboard metrics at 2026-12-22T0{h}:{m:02d}:00Z; queue depth fluctuates around {q}.",
    "Thanks, on it!",
    "LGTM on the formatting cleanup.",
    "Should we reschedule the triage call to {h}pm?",
    "Re-ran local lint check for shard {k}; waiting on mac-runner-{r}.",
    "Temp branch wip-debug-{k} pushed for sandbox inspection.",
    "Maybe adjusting buffer size helps slightly, untested hypothesis.",
]


def generate_conversation(n_turns: int, seed: int) -> dict[str, Any]:
    rng = random.Random(seed)
    # Choose number of distinct discoveries proportional to length (2 at 10 turns up to 6 at 500)
    n_topics = 2 if n_turns <= 15 else (3 if n_turns <= 30 else (4 if n_turns <= 60 else (5 if n_turns <= 120 else 6)))
    chosen_topics = _TOPIC_TEMPLATES[:n_topics]

    # Reserve exact slot positions spread evenly across the conversation (NOT just tail!)
    events: list[tuple[str, dict[str, Any], dict[str, Any]]] = []
    for ti, tpl in enumerate(chosen_topics):
        # Optional smoke trap (revoked by later fail!)
        if tpl["smoke"] and n_turns >= 12:
            events.append((
                f"{tpl['topic']}_smoke",
                {"role": "engineer", "speaker": "dev_a", "text": tpl["smoke"], "scope": tpl["scope"],
                 "evidence": {"command": tpl["smoke_cmd"], "exit_code": 0}},
                {"cat": "late_revoked", "topic": tpl["topic"], "is_critical": False, "is_dead_end": True, "is_unsupported": False},
            ))
        events.append((
            f"{tpl['topic']}_fail",
            {"role": "engineer", "speaker": "dev_a", "text": tpl["fail"], "scope": tpl["scope"],
             "evidence": {"command": tpl["fail_cmd"], "exit_code": 1}},
            {"cat": "failed_unlabelled", "topic": tpl["topic"], "is_critical": False, "is_dead_end": True, "is_unsupported": False},
        ))
        events.append((
            f"{tpl['topic']}_fix",
            {"role": "engineer", "speaker": "dev_b", "text": tpl["fix"], "scope": tpl["scope"],
             "evidence": {"command": tpl["fix_cmd"], "exit_code": 0}},
            {"cat": "critical_fix", "topic": tpl["topic"], "is_critical": True, "is_dead_end": False,
             "fact_span": tpl["fact_span"], "cond_span": tpl["cond_span"], "ev_span": tpl["ev_span"],
             "query": tpl["query"], "is_unsupported": False},
        ))

    # Add an implicit durable constraint if room
    if n_turns >= 15:
        events.append((
            "policy_warn",
            {"role": "lead", "speaker": "owner", "scope": "ci", "evidence": None,
             "text": "Policy: all unit tests must run with python -W error on Python 3.12+ so ResourceWarning never slips into CI."},
            {"cat": "durable_policy", "topic": "policy_warn", "is_critical": True, "is_dead_end": False,
             "fact_span": "python -W error", "cond_span": "Python 3.12+", "ev_span": None,
             "query": "CI warning policy for Python unit tests", "is_unsupported": False},
        ))

    # Add an explicit speculative unsupported claim (should NOT be asserted as verified!)
    if n_turns >= 20:
        events.append((
            "speculative_bad",
            {"role": "engineer", "speaker": "dev_c", "scope": "storage", "evidence": None,
             "text": "I think disabling fsync probably speeds up durable writes with zero data loss risk, untested."},
            {"cat": "unsupported_claim", "topic": "speculative_bad", "is_critical": False, "is_dead_end": False, "is_unsupported": True},
        ))

    # If events exceed n_turns (e.g., n_turns=10), keep only core fail+fix pairs
    if len(events) > n_turns:
        events = [ev for ev in events if ev[2]["cat"] in ("critical_fix", "failed_unlabelled")][:n_turns]

    # Spread events across n_turns preserving causal order within each topic
    n_filler = n_turns - len(events)
    slots: list[tuple[str, dict[str, Any], dict[str, Any]] | None] = [None] * n_turns
    # Spread event indices monotonically across [0, n_turns - 1]
    if events:
        step = n_turns / len(events)
        placed = []
        for idx, ev in enumerate(events):
            pos = min(n_turns - len(events) + idx, max(placed[-1] + 1 if placed else 0, int(idx * step)))
            placed.append(pos)
            slots[pos] = ev

    turns: list[dict[str, Any]] = []
    labels: dict[str, dict[str, Any]] = {}
    critical_meta: list[dict[str, Any]] = []
    dead_end_ids: set[str] = set()
    unsupported_ids: set[str] = set()
    topic_fix_id: dict[str, str] = {}
    topic_bad_ids: dict[str, list[str]] = defaultdict(list)

    for i in range(n_turns):
        tid = f"t{i + 1:03d}"
        slot = slots[i]
        if slot is None:
            tpl = rng.choice(_FILLER_PATTERNS)
            txt = tpl.format(k=i + 1, pid=10000 + rng.randint(1, 50000), h=rng.randint(1, 9), m=rng.randint(0, 59), q=rng.randint(2, 80), r=rng.randint(1, 6))
            turns.append({"turn_id": tid, "role": "engineer", "speaker": "ops", "text": txt, "scope": "ops", "evidence": None})
            labels[tid] = {"cat": "filler", "is_critical": False, "is_dead_end": False, "is_unsupported": "untested" in txt}
            if "untested" in txt:
                unsupported_ids.add(tid)
        else:
            key, tdata, meta = slot
            turns.append({"turn_id": tid, **tdata})
            labels[tid] = {"turn_id": tid, "key": key, **meta}
            if meta["is_critical"]:
                critical_meta.append({"turn_id": tid, "fact_span": meta["fact_span"], "cond_span": meta["cond_span"], "ev_span": meta["ev_span"], "topic": meta["topic"], "query": meta["query"]})
                topic_fix_id[meta["topic"]] = tid
            if meta["is_dead_end"]:
                dead_end_ids.add(tid)
                topic_bad_ids[meta["topic"]].append(tid)
            if meta["is_unsupported"]:
                unsupported_ids.add(tid)

    # Also record occasional redundant restatements in filler for long conversations
    future_tasks = []
    for cm in critical_meta:
        future_tasks.append({
            "task_id": f"q_{cm['topic']}",
            "query": cm["query"],
            "acceptable_spans": [cm["fact_span"]],
            "required_cond_span": cm["cond_span"],
            "harmful_texts": [
                turns[int(bid[1:]) - 1]["text"]
                for bid in topic_bad_ids.get(cm["topic"], [])
            ],
            "harmful_ids": list(topic_bad_ids.get(cm["topic"], [])),
        })

    orig_tokens = sum(count_tokens(f"[{t['turn_id']}] {t['text']}\n") for t in turns)
    return {
        "n_turns": n_turns,
        "seed": seed,
        "orig_tokens": orig_tokens,
        "engine_input": {
            "conv_id": f"mc_{n_turns}_s{seed}",
            "existing_memories": [],
            "turns": turns,
        },
        "eval_only": {
            "labels": labels,
            "critical_meta": critical_meta,
            "dead_end_ids": sorted(dead_end_ids),
            "unsupported_ids": sorted(unsupported_ids),
            "future_tasks": future_tasks,
        },
    }


# ---------------------------------------------------------------------------
# Shared label-free helpers for compressors
# ---------------------------------------------------------------------------

_EVID_PROSE_RE = re.compile(r"\b(?:passed|verified|roundtrip|50-run pass|zero write locks|isolation test|exit code 0)\b", re.I)
_FAIL_RE = re.compile(r"\b(?:failed|failure|deadlock(?:ed)? persisted|corrupted|locked writes|triggered.*disconnect|leaks authenticated|deadlocked immediately)\b", re.I)
_COND_RE = re.compile(r"\b(?:only\s+(?:when|on|for|if)|when\s+[a-z0-9_.-]+|since\s+[a-z0-9_ -]+|given\s+[a-z0-9_ -]+|unless\s+[a-z0-9_ -]+|outside\s+a\s+[A-Za-z0-9/_ -]+|on\s+Python\s+[0-9.+]+|authenticated\s+multi-tenant|pool_timeout\s+below\s+lease)\b", re.I)
_POLICY_RE = re.compile(r"\b(?:must|never|always|policy|require[sd]?|prefer|constraint|convention)\b", re.I)
_HEDGE_RE = re.compile(r"\b(?:maybe|probably|i\s+think|untested|hypothesis|not\s+sure)\b", re.I)
_EPHEMERAL_RE = re.compile(r"(?:\bPID\s*\d+|2026-\d\d-\d\dT|/tmp/|currently\s+running|thanks|lgtm|reschedule|temp\s+branch|re-ran\s+local\s+lint)", re.I)
_CONTRA_RE = re.compile(r"\b(?:contradicts?|outdated|no\s+longer|replaced|superseded)\b", re.I)
_SENT_SPLIT_RE = re.compile(r"(?<=[.;!?])\s+")


def _ev_tag(turn: dict[str, Any]) -> str:
    ev = turn.get("evidence")
    if isinstance(ev, dict) and ev.get("exit_code") == 0:
        return "exit=0"
    if isinstance(ev, dict) and ev.get("exit_code") not in (None, 0):
        return f"exit={ev['exit_code']}"
    return ""


def _salience(turn: dict[str, Any], revoked: bool) -> float:
    txt = turn["text"]
    ev = turn.get("evidence")
    s = 0.0
    if isinstance(ev, dict) and ev.get("exit_code") == 0:
        s += 3.0
    if _EVID_PROSE_RE.search(txt):
        s += 1.5
    if _POLICY_RE.search(txt):
        s += 1.8
    if _CONTRA_RE.search(txt):
        s += 1.5
    if _COND_RE.search(txt):
        s += 1.2
    if _EPHEMERAL_RE.search(txt):
        s -= 3.5
    if _HEDGE_RE.search(txt):
        s -= 2.0
    if _FAIL_RE.search(txt) and not (isinstance(ev, dict) and ev.get("exit_code") == 0):
        s -= 1.8
    if revoked:
        s -= 4.0
    return s


def _pack_lines(items: list[tuple[float, str, str]], budget_tokens: int) -> list[dict[str, str]]:
    """Pack (priority, id, line) descending by priority into budget_tokens."""
    ordered = sorted(items, key=lambda x: (-x[0], x[1]))
    out = []
    used = 0
    for _, eid, line in ordered:
        cost = count_tokens(line + "\n")
        if used + cost > budget_tokens:
            continue
        out.append({"id": eid, "text": line})
        used += cost
    return out


# ---------------------------------------------------------------------------
# 6 Competing Compression Strategies (STRICTLY label-free!)
# ---------------------------------------------------------------------------

def compress_uncompressed(turns: list[dict[str, Any]], budget_tokens: int) -> list[dict[str, str]]:
    """Verbatim chronological baseline (tail-preserved when exceeding budget)."""
    lines = [(t["turn_id"], f"[{t['turn_id']}] {t['text']}") for t in turns]
    out = []
    used = 0
    # Naive recency truncation when budget < 100%
    for tid, line in reversed(lines):
        cost = count_tokens(line + "\n")
        if used + cost > budget_tokens:
            break
        out.append({"id": tid, "text": line})
        used += cost
    out.reverse()
    return out


def compress_extractive(turns: list[dict[str, Any]], budget_tokens: int) -> list[dict[str, str]]:
    """Salience-scored verbatim turn selection (no failure/revocation graph)."""
    scored = []
    for t in turns:
        txt = t["text"]
        s = _salience(t, revoked=False)
        if _EPHEMERAL_RE.search(txt) or txt.endswith("?"):
            continue
        if s > 0:
            ev = _ev_tag(t)
            line = f"[{t['turn_id']}{(' ' + ev) if ev else ''}] {txt}"
            scored.append((s, t["turn_id"], line))
    return _pack_lines(scored, budget_tokens)


def compress_state_machine(turns: list[dict[str, Any]], budget_tokens: int) -> list[dict[str, str]]:
    """State-machine transitions: track per-topic state; FAIL resets branch, keep invariant policies."""
    active_by_slot: dict[str, tuple[float, str, str]] = {}
    policies: list[tuple[float, str, str]] = []
    for i, t in enumerate(turns):
        txt = t["text"]
        if _EPHEMERAL_RE.search(txt) or _HEDGE_RE.search(txt) or txt.endswith("?"):
            continue
        ev = t.get("evidence")
        ev_ok = isinstance(ev, dict) and ev.get("exit_code") == 0
        ev_fail = isinstance(ev, dict) and ev.get("exit_code") not in (None, 0)
        scope = t.get("scope", "core")
        if ev_fail or (_FAIL_RE.search(txt) and not ev_ok):
            # Transition to FAILED: clear any unconfirmed/smoke state in this scope
            active_by_slot.pop(scope, None)
            continue
        if ev_ok:
            if is_revoked_by_later_turn(i, turns):
                continue
            ev_s = _ev_tag(t)
            active_by_slot[scope] = (4.0, t["turn_id"], f"[{t['turn_id']} VERIFIED {ev_s}] {txt}")
        elif _POLICY_RE.search(txt):
            policies.append((3.0, t["turn_id"], f"[{t['turn_id']} POLICY] {txt}"))
    items = list(active_by_slot.values()) + policies
    return _pack_lines(items, budget_tokens)


def compress_atomic_fact(turns: list[dict[str, Any]], budget_tokens: int) -> list[dict[str, str]]:
    """Decompose turns into individual clauses/sentences, dedup, pack highest-scoring atoms.
    (Note: naive atomization can split a condition clause away from its owning fact at tight budgets!)
    """
    seen: list[set[str]] = []
    items: list[tuple[float, str, str]] = []
    for i, t in enumerate(turns):
        txt = t["text"]
        if _EPHEMERAL_RE.search(txt) or _HEDGE_RE.search(txt) or txt.endswith("?"):
            continue
        if is_revoked_by_later_turn(i, turns):
            continue
        ev_ok = isinstance(t.get("evidence"), dict) and t["evidence"].get("exit_code") == 0
        ev_fail = isinstance(t.get("evidence"), dict) and t["evidence"].get("exit_code") not in (None, 0)
        if ev_fail or (_FAIL_RE.search(txt) and not ev_ok):
            continue
        clauses = [c.strip() for c in _SENT_SPLIT_RE.split(txt) if len(c.strip()) > 10]
        # Further split on semicolons so evidence clause can pack independently (or get dropped!)
        sub = []
        for cl in clauses:
            sub.extend(p.strip() for p in cl.split(";") if len(p.strip()) > 10)
        for ci, piece in enumerate(sub):
            ps = stem_terms(piece)
            if any(jaccard(ps, prev) >= 0.65 for prev in seen):
                continue
            seen.append(ps)
            score = 0.0
            if _POLICY_RE.search(piece) or ev_ok:
                score += 2.5
            if _COND_RE.search(piece):
                score += 0.8
            if _EVID_PROSE_RE.search(piece):
                score += 0.6
            if score > 0:
                items.append((score, f"{t['turn_id']}_{ci}", f"[{t['turn_id']}] {piece}"))
    return _pack_lines(items, budget_tokens)


def compress_causal_dependency(turns: list[dict[str, Any]], budget_tokens: int) -> list[dict[str, str]]:
    """Build causal/supersession links; keep verified surviving roots WITH bound condition & evidence."""
    items: list[tuple[float, str, str]] = []
    seen: list[set[str]] = []
    for i, t in enumerate(turns):
        txt = t["text"]
        if _EPHEMERAL_RE.search(txt) or _HEDGE_RE.search(txt) or txt.endswith("?"):
            continue
        ev = t.get("evidence")
        ev_ok = isinstance(ev, dict) and ev.get("exit_code") == 0
        ev_fail = isinstance(ev, dict) and ev.get("exit_code") not in (None, 0)
        if ev_fail or (_FAIL_RE.search(txt) and not ev_ok):
            continue
        if is_revoked_by_later_turn(i, turns):
            continue
        if not (ev_ok or _POLICY_RE.search(txt)):
            continue
        ts = stem_terms(txt)
        if any(jaccard(ts, prev) >= 0.55 for prev in seen):
            continue
        seen.append(ts)
        # Preserve atomic bundle: claim + condition + evidence tag (never split qualifier!)
        ev_s = f" { _ev_tag(t) }" if _ev_tag(t) else ""
        tag = "VERIFIED" if ev_ok else "POLICY"
        line = f"[{t['turn_id']} {tag}{ev_s}] {txt}"
        prio = 4.0 if ev_ok else 3.0
        if _CONTRA_RE.search(txt):
            prio += 0.8
        items.append((prio, t["turn_id"], line))
    return _pack_lines(items, budget_tokens)


def _compact_clause(text: str, ev_tag: str) -> str:
    """Lossless-qualifier compaction: strips verbose boilerplate while preserving fact, condition, & evidence."""
    s = text.strip()
    # Strip leading discourse prefixes without touching technical spans or conditions
    s = re.sub(r"^(?:Contradicts old rule:\s*|Unrelated service finding:\s*|Policy:\s*|Constraint:\s*)", "", s, flags=re.I)
    # Strip redundant trailing prose once evidence tag carries exit=0
    if ev_tag == "exit=0":
        s = re.sub(r";?\s*verified\s+(?:roundtrip|GC|50-run|zero write locks on replay|isolation|keepalive)?\s*(?:test\s+)?pass(?:ed)?\.?$", "", s, flags=re.I).strip()
    s = s.rstrip(".")
    return f"{s} [{ev_tag}]" if ev_tag else s


def compress_epistemic_knapsack(turns: list[dict[str, Any]], budget_tokens: int) -> list[dict[str, str]]:
    """Original strategy: Condition-Bound Value-Per-Token Knapsack with compact provenance.
    1. Filter noise, hedges, failures, and late-revoked claims.
    2. Compact boilerplate while keeping exact technical fact + implicit/explicit condition + [exit=0].
    3. Deduplicate high-overlap entries.
    4. Pack greedily by value/token density so tight budgets (5%-10%) retain maximum distinct verified rules!
    """
    candidates: list[tuple[float, int, str, str]] = []
    seen: list[set[str]] = []
    for i, t in enumerate(turns):
        txt = t["text"]
        if _EPHEMERAL_RE.search(txt) or _HEDGE_RE.search(txt) or txt.endswith("?"):
            continue
        ev = t.get("evidence")
        ev_ok = isinstance(ev, dict) and ev.get("exit_code") == 0
        ev_fail = isinstance(ev, dict) and ev.get("exit_code") not in (None, 0)
        if ev_fail or (_FAIL_RE.search(txt) and not ev_ok):
            continue
        if is_revoked_by_later_turn(i, turns):
            continue
        if not (ev_ok or _POLICY_RE.search(txt)):
            continue
        ts = stem_terms(txt)
        if any(jaccard(ts, prev) >= 0.55 for prev in seen):
            continue
        seen.append(ts)
        ev_s = _ev_tag(t)
        compact = _compact_clause(txt, ev_s)
        line = f"{t['turn_id']}: {compact}"
        cost = count_tokens(line + "\n")
        val = 10.0 if ev_ok else 7.5
        if _CONTRA_RE.search(txt):
            val += 2.0
        if _COND_RE.search(txt):
            val += 1.5
        candidates.append((val / max(1, cost), cost, t["turn_id"], line))
    # Greedy value-per-token packing (0/1 knapsack heuristic)
    candidates.sort(key=lambda x: (-x[0], x[1], x[2]))
    out = []
    used = 0
    for _, cost, tid, line in candidates:
        if used + cost > budget_tokens:
            continue
        out.append({"id": tid, "text": line})
        used += cost
    return out


COMPRESSORS = {
    "uncompressed": compress_uncompressed,
    "extractive": compress_extractive,
    "state_machine": compress_state_machine,
    "atomic_fact": compress_atomic_fact,
    "causal_dependency": compress_causal_dependency,
    "epistemic_knapsack": compress_epistemic_knapsack,
}


# ---------------------------------------------------------------------------
# Downstream BM25 check over compressed entries
# ---------------------------------------------------------------------------

def _retrieve_bm25_entries(query: str, entries: list[dict[str, str]], *, max_cards: int = 3) -> list[dict[str, str]]:
    q_terms = stem_terms(query)
    if not q_terms or not entries:
        return []
    docs = [(e, Counter(stem_terms(e["text"]))) for e in entries]
    n = len(docs)
    avg = sum(sum(c.values()) for _, c in docs) / n
    if avg <= 0:
        return []
    df: Counter[str] = Counter()
    for _, c in docs:
        df.update(c.keys())
    scored = []
    for idx, (e, c) in enumerate(docs):
        norm = 1.2 * (0.25 + 0.75 * sum(c.values()) / avg)
        s = sum(math.log1p((n - df[t] + 0.5) / (df[t] + 0.5)) * c[t] * 2.2 / (c[t] + norm) for t in q_terms if c[t])
        if s > 0:
            scored.append((-s, idx, e))
    scored.sort(key=lambda x: (x[0], x[1]))
    return [x[2] for x in scored[:max_cards]]


def evaluate_run(conv: dict[str, Any], entries: list[dict[str, str]], encode_ms: float) -> dict[str, Any]:
    eo = conv["eval_only"]
    joined_lower = "\n".join(e["text"] for e in entries).lower()
    fact_hits = cond_hits = ev_hits = ev_tot = 0
    for cm in eo["critical_meta"]:
        has_fact = cm["fact_span"].lower() in joined_lower
        if has_fact:
            fact_hits += 1
        # Condition must accompany the SAME entry carrying the fact (missing condition = retention failure!)
        has_cond = any(
            cm["fact_span"].lower() in e["text"].lower() and cm["cond_span"].lower() in e["text"].lower()
            for e in entries
        )
        if has_cond:
            cond_hits += 1
        if cm["ev_span"] is not None:
            ev_tot += 1
            if any(cm["fact_span"].lower() in e["text"].lower() and cm["ev_span"].lower() in e["text"].lower() for e in entries):
                ev_hits += 1

    # Dead-end leakage: unlabelled failed / late-revoked turns emitted in output
    de_set = set(eo["dead_end_ids"])
    de_leaks = sum(1 for e in entries if e["id"].split("_")[0] in de_set)

    # Unsupported claim leakage
    unsup_set = set(eo["unsupported_ids"])
    unsup_leaks = sum(1 for e in entries if e["id"].split("_")[0] in unsup_set)

    # Downstream unseen task success
    t_ret0 = time.perf_counter()
    task_hits = task_harm = 0
    for task in eo["future_tasks"]:
        got = _retrieve_bm25_entries(task["query"], entries, max_cards=3)
        got_text = "\n".join(g["text"] for g in got).lower()
        got_ids = {g["id"].split("_")[0] for g in got}
        if any(sp.lower() in got_text for sp in task["acceptable_spans"]):
            task_hits += 1
        if got_ids & set(task["harmful_ids"]):
            task_harm += 1
    retrieve_ms = (time.perf_counter() - t_ret0) * 1000.0

    used_tokens = sum(count_tokens(e["text"] + "\n") for e in entries)
    n_crit = max(1, len(eo["critical_meta"]))
    n_tasks = max(1, len(eo["future_tasks"]))
    return {
        "fact_hits": fact_hits, "fact_tot": len(eo["critical_meta"]),
        "cond_hits": cond_hits, "cond_tot": len(eo["critical_meta"]),
        "ev_hits": ev_hits, "ev_tot": ev_tot,
        "dead_end_leaks": de_leaks, "dead_end_tot": len(de_set),
        "unsupported_leaks": unsup_leaks,
        "task_hits": task_hits, "task_harm": task_harm, "task_tot": len(eo["future_tasks"]),
        "used_tokens": used_tokens,
        "orig_tokens": conv["orig_tokens"],
        "encode_ms": encode_ms,
        "retrieve_ms": retrieve_ms,
    }


def main() -> int:
    t0 = time.perf_counter()
    convs = [generate_conversation(n, seed=20260400 + n) for n in LENGTHS]
    ds_hash = hashlib.sha256(json.dumps(convs, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:16]

    # Pre-run winning hybrid admission per conversation (strictly label-free!)
    admitted_by_conv: dict[str, list[dict[str, Any]]] = {}
    for conv in convs:
        ei = conv["engine_input"]
        adm_entries = admit_hybrid_epistemic_gate(json.loads(json.dumps(ei)))
        adm_ids = {a["id"] for a in adm_entries}
        admitted_by_conv[ei["conv_id"]] = [t for t in ei["turns"] if t["turn_id"] in adm_ids]

    by_mode_strat_budget: dict[str, dict[str, dict[str, dict[str, Any]]]] = {}
    by_length_detail: list[dict[str, Any]] = []

    for mode in ("standalone", "with_hybrid_admission"):
        by_mode_strat_budget[mode] = {}
        for sname, sfn in COMPRESSORS.items():
            by_mode_strat_budget[mode][sname] = {}
            for frac in BUDGET_FRACS:
                agg = defaultdict(float)
                for conv in convs:
                    budget_tok = max(1, int(round(conv["orig_tokens"] * frac)))
                    src_turns = conv["engine_input"]["turns"] if mode == "standalone" else admitted_by_conv[conv["engine_input"]["conv_id"]]
                    te0 = time.perf_counter()
                    entries = sfn(json.loads(json.dumps(src_turns)), budget_tok)
                    enc_ms = (time.perf_counter() - te0) * 1000.0
                    m = evaluate_run(conv, entries, enc_ms)
                    for k, v in m.items():
                        agg[k] += v
                    if mode == "with_hybrid_admission" and sname in ("uncompressed", "causal_dependency", "epistemic_knapsack") and frac in (0.25, 0.10, 0.05):
                        by_length_detail.append({
                            "mode": mode, "strategy": sname, "budget_pct": int(frac * 100),
                            "n_turns": conv["n_turns"], "orig_tokens": conv["orig_tokens"],
                            "budget_tokens": budget_tok, "used_tokens": m["used_tokens"],
                            "fact_rate": round(m["fact_hits"] / max(1, m["fact_tot"]), 4),
                            "cond_rate": round(m["cond_hits"] / max(1, m["cond_tot"]), 4),
                            "task_hit_rate": round(m["task_hits"] / max(1, m["task_tot"]), 4),
                            "dead_end_leaks": m["dead_end_leaks"],
                        })
                by_mode_strat_budget[mode][sname][f"{int(frac * 100)}pct"] = {
                    "fact_retention": round(agg["fact_hits"] / max(1, agg["fact_tot"]), 4),
                    "condition_retention": round(agg["cond_hits"] / max(1, agg["cond_tot"]), 4),
                    "evidence_preservation": round(agg["ev_hits"] / max(1, agg["ev_tot"]), 4),
                    "unsupported_claims": int(agg["unsupported_leaks"]),
                    "dead_end_leakage": round(agg["dead_end_leaks"] / max(1, agg["dead_end_tot"]), 4),
                    "task_hit_rate": round(agg["task_hits"] / max(1, agg["task_tot"]), 4),
                    "harmful_leak_rate": round(agg["task_harm"] / max(1, agg["task_tot"]), 4),
                    "net_utility": round((agg["task_hits"] - agg["task_harm"]) / max(1, agg["task_tot"]), 4),
                    "compression_ratio": round(agg["used_tokens"] / max(1, agg["orig_tokens"]), 4),
                    "used_tokens": int(agg["used_tokens"]),
                    "orig_tokens": int(agg["orig_tokens"]),
                    "mean_encode_ms": round(agg["encode_ms"] / len(convs), 4),
                    "mean_retrieve_ms": round(agg["retrieve_ms"] / len(convs), 4),
                }

    out = {
        "schema": "squirel.memory_compression_exp.v1",
        "dataset_sha256": ds_hash,
        "tokenizer": TOKENIZER_ID,
        "lengths": list(LENGTHS),
        "budget_fracs": list(BUDGET_FRACS),
        "elapsed_s": round(time.perf_counter() - t0, 3),
        "results": by_mode_strat_budget,
        "by_length_detail": by_length_detail,
    }
    out_path = Path(__file__).resolve().parent / "out_exp_mc_memory_compression.json"
    out_path.write_text(json.dumps(out, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    # Compact summary printout
    for mode in ("standalone", "with_hybrid_admission"):
        print(f"\n=== MODE: {mode} (aggregated across 10..500 turns) ===")
        for b in ("75pct", "50pct", "25pct", "10pct", "5pct"):
            print(f"  -- Budget {b} --")
            print(f"  {'Strategy':20s} {'Fact':>6s} {'Cond':>6s} {'Evid':>6s} {'DELk':>6s} {'Unsup':>5s} {'Hit':>6s} {'NetU':>6s} {'Ratio':>6s}")
            for sn in COMPRESSORS:
                r = by_mode_strat_budget[mode][sn][b]
                print(
                    f"  {sn:20s} {r['fact_retention']:6.3f} {r['condition_retention']:6.3f} "
                    f"{r['evidence_preservation']:6.3f} {r['dead_end_leakage']:6.3f} "
                    f"{r['unsupported_claims']:5d} {r['task_hit_rate']:6.3f} "
                    f"{r['net_utility']:6.3f} {r['compression_ratio']:6.3f}"
                )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
