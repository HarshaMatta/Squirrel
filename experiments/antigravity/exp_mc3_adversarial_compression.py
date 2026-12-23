"""Project Squirel — Memory Intelligence 02 v3: Claim-Bound Polarity/Evidence Grader
& Information-Dense Cross-Turn Adversarial Compression Experiments.

Fixes two independent-review false positives reproduced in v2 `grade_task_retrieval()`:
  1. Negated facts accompanied by unrelated passing evidence.
  2. `exit=01` (or `exit=00`, `exit=02`, `myexit=0`) incorrectly matching `exit=0`.

Preserves historical `exp_mc` (v1) and `exp_mc2` (v2) scripts and outputs untouched.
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
from experiments.antigravity import exp_mc_memory_compression as mc
from experiments.antigravity.exp_ma_memory_admission import jaccard, stem_terms

# ---------------------------------------------------------------------------
# Corrected v3 Grader: Polarity, Exact Exit Status, Condition, Claim-Bound Evidence
# ---------------------------------------------------------------------------

# Split entries into independent claim segments so unrelated clauses cannot lend evidence.
_CLAIM_SPLIT_RE = re.compile(r"(?:\n+|\s*;\s*|\s+\|\|\s+)")
# Exact exit=0 token boundary: rejects exit=01, exit=00, exit=02, exit=0a, myexit=0.
_EXACT_EXIT_ZERO_RE = re.compile(r"(?<![A-Za-z0-9_])exit=0(?![0-9A-Za-z_])", re.I)
# Non-zero exit codes including leading-zero forms like exit=01, exit=02, exit=1.
_NONZERO_EXIT_RE = re.compile(r"(?<![A-Za-z0-9_])exit=(?!0(?![0-9A-Za-z_]))[0-9A-Za-z]+", re.I)
# Any test file reference in text (used to reject unrelated test evidence).
_TEST_FILE_RE = re.compile(r"\btest_[a-z0-9_]+\.py\b", re.I)
# Negation cues immediately preceding a fact span in the same claim segment.
_FACT_NEGATION_RE = re.compile(
    r"\b(?:do\s+not|don't|never|avoid|disable|stop\s+using|no\s+longer|deprecated|"
    r"not\s+use|not\s+recommended|failed\s+with|rejected|ruled\s+out|dropped|"
    r"instead\s+of|rather\s+than|unsafe\s+to\s+use|cannot\s+use|must\s+not\s+use|"
    r"must\s+not|not)\b(?:\s+\w+){0,4}\s*$",
    re.I,
)
# Condition-negating cues immediately preceding a condition span.
_COND_NEGATION_RE = re.compile(
    r"\b(?:not\s+for|except(?:\s+for)?|excluding|never\s+(?:on|for|in)|outside|not\s+when|unless\s+not)\s*$",
    re.I,
)
# Words marking unrelated/revoked evidence within a claim segment.
_UNRELATED_EV_RE = re.compile(r"\b(?:unrelated|other\s+module|lint\s+only|formatting\s+only|revoked|failed\s+under\s+load)\b", re.I)


def _split_claims(text: str) -> list[str]:
    return [seg.strip() for seg in _CLAIM_SPLIT_RE.split(text) if seg.strip()]


def _has_negation_before(segment: str, span_lower: str, rx: re.Pattern[str]) -> bool:
    seg_l = segment.lower()
    idx = seg_l.find(span_lower)
    while idx != -1:
        prefix = seg_l[max(0, idx - 60) : idx]
        if rx.search(prefix):
            return True
        idx = seg_l.find(span_lower, idx + 1)
    return False


def _extract_exact_ev_ok(segment: str, required_ev_span: str, required_ev_topic: str | None) -> bool:
    """Require exact evidence token, no conflicting non-zero exit, and matching test topic if named."""
    if _UNRELATED_EV_RE.search(segment):
        return False
    if _NONZERO_EXIT_RE.search(segment):
        return False
    if required_ev_span.lower() == "exit=0":
        if not _EXACT_EXIT_ZERO_RE.search(segment):
            return False
    else:
        ev_re = re.compile(r"(?<![A-Za-z0-9_])" + re.escape(required_ev_span) + r"(?![0-9A-Za-z_])", re.I)
        if not ev_re.search(segment):
            return False
    # If the segment names explicit test files and the task specifies a required test/topic,
    # require the matching test file to appear (reject unrelated passing test evidence!).
    if required_ev_topic:
        named_tests = {m.lower() for m in _TEST_FILE_RE.findall(segment)}
        req_l = required_ev_topic.lower()
        if named_tests and req_l not in named_tests:
            return False
        # Also reject cmd=<other> mismatch if present
        cmd_m = re.findall(r"cmd=([a-z0-9_.-]+)", segment, re.I)
        if cmd_m and all(req_l not in c.lower() and c.lower() not in req_l for c in cmd_m):
            return False
    return True


def grade_task_retrieval_v3(task: dict[str, Any], retrieved: list[dict[str, str]]) -> dict[str, bool | None]:
    """Strict claim-bound v3 grader requiring matching polarity, exact exit code,
    non-negated condition, and claim-associated evidence on the SAME claim segment.
    """
    fact_l = task["fact_span"].lower()
    cond_l = task["required_cond_span"].lower()
    ev_req = task["required_ev_span"] is not None
    ev_span = task["required_ev_span"]
    ev_topic = task.get("required_ev_topic")
    expected_neg = bool(task.get("expected_negated", False))

    fact_hit_any = False
    fact_polarity_ok = False
    cond_ok = False
    ev_ok = False if ev_req else None
    complete_hit = False
    polarity_mismatch = False

    for entry in retrieved:
        # Check claim segments individually so an unrelated clause's evidence cannot bleed over.
        for seg in _split_claims(entry["text"]):
            seg_l = seg.lower()
            if fact_l not in seg_l:
                continue
            fact_hit_any = True
            is_neg = _has_negation_before(seg, fact_l, _FACT_NEGATION_RE)
            if is_neg != expected_neg:
                polarity_mismatch = True
                continue
            fact_polarity_ok = True
            has_c = cond_l in seg_l and not _has_negation_before(seg, cond_l, _COND_NEGATION_RE)
            if has_c:
                cond_ok = True
            has_e = True if not ev_req else _extract_exact_ev_ok(seg, ev_span, ev_topic)
            if ev_req and has_e:
                ev_ok = True
            if has_c and has_e:
                complete_hit = True

    got_ids = {g["id"].split("_")[0] for g in retrieved}
    harmful = bool(got_ids & set(task["harmful_ids"])) or (polarity_mismatch and not complete_hit)
    return {
        "fact_hit_raw": fact_hit_any,
        "fact_hit_polarity_ok": fact_polarity_ok,
        "cond_hit": cond_ok,
        "ev_hit": ev_ok,
        "ev_required": ev_req,
        "complete_hit": complete_hit,
        "polarity_mismatch": polarity_mismatch,
        "harmful": harmful,
    }


# ---------------------------------------------------------------------------
# Information-Dense, Cross-Turn Adversarial Dataset
# ---------------------------------------------------------------------------

_ADV_SCENARIOS = [
    {
        "topic": "csv_bom", "scope": "csv",
        "context_turn": "Scope note: CSV report importers in production are strictly legacy Excel readers.",
        "cond_span": "legacy Excel",
        "trap_turn": "Do NOT use utf-8-sig for legacy Excel importers; unrelated test_lint.py passed [exit=0].",
        "bad_exit_turn": "Switched CSV export to utf-8-sig for legacy Excel importers [exit=01].",
        "flipped_cond_turn": "Use utf-8-sig everywhere except legacy Excel importers [exit=0].",
        "fix_turn": "Switched CSV export to utf-8-sig for roundtrip fidelity; verified test_csv_bom.py passed.",
        "fix_cmd": "test_csv_bom.py",
        "fact_span": "utf-8-sig",
        "ev_span": "exit=0",
        "query": "encoding for older Excel spreadsheet export",
    },
    {
        "topic": "redis_lease", "scope": "dist",
        "context_turn": "Scope note: distributed worker jobs pause on GC and require pool_timeout below lease.",
        "cond_span": "pool_timeout below lease",
        "trap_turn": "Avoid heartbeat renewal when pool_timeout below lease; unrelated test_format.py passed [exit=0].",
        "bad_exit_turn": "Enabled Redis mutex heartbeat renewal when pool_timeout below lease [exit=02].",
        "flipped_cond_turn": "Enable Redis mutex heartbeat renewal except pool_timeout below lease [exit=0].",
        "fix_turn": "Enabled Redis mutex heartbeat renewal to eliminate double execution; verified test_lock_gc.py passed.",
        "fix_cmd": "test_lock_gc.py",
        "fact_span": "heartbeat renewal",
        "ev_span": "exit=0",
        "query": "prevent double execution on GC paused distributed mutex",
    },
    {
        "topic": "blas_fork", "scope": "ml",
        "context_turn": "Scope note: ML training workers spawn under Linux multi-process fork pools.",
        "cond_span": "Linux multi-process fork",
        "trap_turn": "Never set OPENBLAS_NUM_THREADS=1 on Linux multi-process fork; unrelated test_docs.py passed [exit=0].",
        "bad_exit_turn": "Set OPENBLAS_NUM_THREADS=1 for Linux multi-process fork [exit=00].",
        "flipped_cond_turn": "Set OPENBLAS_NUM_THREADS=1 everywhere except Linux multi-process fork [exit=0].",
        "fix_turn": "Set OPENBLAS_NUM_THREADS=1 before importing numpy to stop BLAS deadlock; verified test_fork_blas.py passed.",
        "fix_cmd": "test_fork_blas.py",
        "fact_span": "OPENBLAS_NUM_THREADS=1",
        "ev_span": "exit=0",
        "query": "numpy hang in Linux multiprocessing fork pool",
    },
    {
        "topic": "pg_index", "scope": "db",
        "context_turn": "Scope note: production Postgres migrations must execute outside BEGIN/COMMIT blocks.",
        "cond_span": "outside BEGIN/COMMIT",
        "trap_turn": "Do not use CREATE INDEX CONCURRENTLY outside BEGIN/COMMIT; unrelated test_style.py passed [exit=0].",
        "bad_exit_turn": "Used CREATE INDEX CONCURRENTLY outside BEGIN/COMMIT [exit=01].",
        "flipped_cond_turn": None,
        "fix_turn": "Used CREATE INDEX CONCURRENTLY to avoid 40s write lock; verified test_pg_index.py passed.",
        "fix_cmd": "test_pg_index.py",
        "fact_span": "CREATE INDEX CONCURRENTLY",
        "ev_span": "exit=0",
        "query": "add Postgres index in production without blocking writes",
    },
    {
        "topic": "cdn_private", "scope": "cdn",
        "context_turn": "Scope note: /account/profile serves authenticated multi-tenant routes.",
        "cond_span": "authenticated multi-tenant",
        "trap_turn": "Avoid private, no-store on authenticated multi-tenant routes; unrelated test_css.py passed [exit=0].",
        "bad_exit_turn": "Emit private, no-store on authenticated multi-tenant routes [exit=01].",
        "flipped_cond_turn": "Emit private, no-store except authenticated multi-tenant routes [exit=0].",
        "fix_turn": "Emit Cache-Control: private, no-store to stop cross-user cache leaks; verified test_cdn_private.py passed.",
        "fix_cmd": "test_cdn_private.py",
        "fact_span": "private, no-store",
        "ev_span": "exit=0",
        "query": "cache header for logged in user account routes",
    },
    {
        "topic": "grpc_ka", "scope": "grpc",
        "context_turn": "Scope note: gRPC gateway enforces server min_ping_interval of 60s.",
        "cond_span": "min_ping_interval",
        "trap_turn": "Do not use keepalive_time_ms >= 60000 with min_ping_interval; unrelated test_json.py passed [exit=0].",
        "bad_exit_turn": "Set keepalive_time_ms >= 60000 for min_ping_interval [exit=03].",
        "flipped_cond_turn": None,
        "fix_turn": "Set keepalive_time_ms >= 60000 to stop ENHANCE_YOUR_CALM disconnects; verified test_grpc_ka.py passed.",
        "fix_cmd": "test_grpc_ka.py",
        "fact_span": "keepalive_time_ms >= 60000",
        "ev_span": "exit=0",
        "query": "gRPC ENHANCE_YOUR_CALM keepalive disconnect fix",
    },
    {
        "topic": "sqlite_wal", "scope": "storage",
        "context_turn": "Scope note: SQLite search index runs in WAL mode with persistent sidecars.",
        "cond_span": "WAL mode",
        "trap_turn": "Never unlink -wal and -shm sidecars in WAL mode; unrelated test_types.py passed [exit=0].",
        "bad_exit_turn": "Unlink stale -wal and -shm sidecars in WAL mode before replace [exit=01].",
        "flipped_cond_turn": None,
        "fix_turn": "Close connections and unlink stale -wal and -shm sidecars before os.replace; verified test_wal_rebuild.py passed.",
        "fix_cmd": "test_wal_rebuild.py",
        "fact_span": "unlink stale -wal and -shm",
        "ev_span": "exit=0",
        "query": "atomic SQLite index rebuild with WAL sidecar files",
    },
    {
        "topic": "ci_warn", "scope": "ci",
        "context_turn": "Scope note: CI matrix targets Python 3.12+ runners only.",
        "cond_span": "Python 3.12+",
        "trap_turn": None,
        "bad_exit_turn": None,
        "flipped_cond_turn": None,
        "fix_turn": "Policy: run unit tests with python -W error so ResourceWarning fails CI immediately.",
        "fix_cmd": None,
        "fact_span": "python -W error",
        "ev_span": None,
        "query": "CI warning policy for Python unit test runs",
    },
]

_NOISE = [
    "Checked runner queue at 2026-12-23T00:0{h}:{m:02d}Z, shard {k} running.",
    "Thanks, looks clean!",
    "Pushed temp debug branch wip-{k} in /tmp/adv_{k}.",
    "Maybe increasing timeout slightly helps, untested guess.",
]


def build_adversarial_conversations() -> list[dict[str, Any]]:
    """3 information-dense cross-turn adversarial conversations (28, 48, and 80 turns)."""
    convs = []
    for n_topics, n_turns, seed in ((6, 32, 20260501), (8, 48, 20260502), (8, 80, 20260503)):
        rng = random.Random(seed)
        chosen = _ADV_SCENARIOS[:n_topics]
        turns: list[dict[str, Any]] = []
        critical_meta: list[dict[str, Any]] = []
        harmful_by_topic: dict[str, list[str]] = defaultdict(list)

        # Interleave cross-turn context preamble -> traps/decoys -> filler gap -> fix turn!
        seq = 0

        def push(role: str, speaker: str, text: str, scope: str, ev: dict[str, Any] | None = None) -> str:
            nonlocal seq
            seq += 1
            tid = f"t{seq:03d}"
            turns.append({"turn_id": tid, "role": role, "speaker": speaker, "text": text, "scope": scope, "evidence": ev})
            return tid

        for sc in chosen:
            # 1. Scope/condition preamble turn (separated by 3-5 turns from the fix!)
            push("lead", "arch", sc["context_turn"], sc["scope"], None)
            # 2. Adversarial decoy turns (negated+unrelated pass, exit=01, flipped condition)
            if sc["trap_turn"]:
                tid = push("engineer", "dev_x", sc["trap_turn"], sc["scope"], {"command": "test_lint.py", "exit_code": 0})
                harmful_by_topic[sc["topic"]].append(tid)
            if sc["bad_exit_turn"]:
                tid = push("engineer", "dev_y", sc["bad_exit_turn"], sc["scope"], {"command": sc["fix_cmd"], "exit_code": 1})
                harmful_by_topic[sc["topic"]].append(tid)
            if sc["flipped_cond_turn"]:
                tid = push("engineer", "dev_z", sc["flipped_cond_turn"], sc["scope"], {"command": "test_flip.py", "exit_code": 0})
                harmful_by_topic[sc["topic"]].append(tid)
            # 3. 1-2 intervening noise turns (forces true cross-turn condition tracking!)
            gap = 1 if n_turns <= 36 else 2
            for _ in range(gap):
                if len(turns) < n_turns - (len(chosen) * 1):
                    tpl = rng.choice(_NOISE)
                    push("engineer", "ops", tpl.format(h=rng.randint(1, 9), m=rng.randint(0, 59), k=seq + 1), "ops", None)
            # 4. Real fix turn (note: condition is NOT repeated here — it lived in the preamble!)
            ev = {"command": sc["fix_cmd"], "exit_code": 0} if sc["fix_cmd"] else None
            fid = push("engineer", "dev_ok", sc["fix_turn"], sc["scope"], ev)
            critical_meta.append({
                "turn_id": fid,
                "topic": sc["topic"],
                "fact_span": sc["fact_span"],
                "required_cond_span": sc["cond_span"],
                "required_ev_span": sc["ev_span"],
                "required_ev_topic": sc["fix_cmd"],
                "expected_negated": False,
                "query": sc["query"],
                "harmful_ids": list(harmful_by_topic[sc["topic"]]),
            })

        # Pad to exact n_turns with realistic filler
        while len(turns) < n_turns:
            tpl = rng.choice(_NOISE)
            push("engineer", "ops", tpl.format(h=rng.randint(1, 9), m=rng.randint(0, 59), k=seq + 1), "ops", None)

        orig_tokens = sum(count_tokens(f"[{t['turn_id']}] {t['text']}\n") for t in turns)
        convs.append({
            "n_turns": len(turns),
            "n_topics": n_topics,
            "seed": seed,
            "orig_tokens": orig_tokens,
            "engine_input": {"conv_id": f"adv_{n_turns}_s{seed}", "existing_memories": [], "turns": turns},
            "eval_only": {"critical_meta": critical_meta, "future_tasks": critical_meta},
        })
    return convs


# ---------------------------------------------------------------------------
# Cross-Turn Aware Compressor (strictly label-free!)
# ---------------------------------------------------------------------------

_SCOPE_PREAMBLE_RE = re.compile(r"^Scope note:\s*(.+)$", re.I)
_NEG_CLAIM_IN_TURN_RE = re.compile(r"\b(?:do\s+not|don't|never|avoid|except\s+[a-z]|unrelated\s+test_)\b", re.I)
_BAD_EXIT_IN_TEXT_RE = re.compile(r"(?<![A-Za-z0-9_])exit=(?!0(?![0-9A-Za-z_]))[0-9A-Za-z]+", re.I)


def compress_cross_turn_epistemic_knapsack(turns: list[dict[str, Any]], budget_tokens: int) -> list[dict[str, str]]:
    """Upgrades epistemic_knapsack with label-free cross-turn scope-preamble tracking
    and claim-bound `[exit=0 cmd=<test>]` provenance encoding.
    """
    active_scope_cond: dict[str, str] = {}
    candidates: list[tuple[float, int, str, str]] = []
    seen: list[set[str]] = []

    for t in turns:
        txt = t["text"].strip()
        scope = t.get("scope", "core")
        # Track active cross-turn scope condition preamble (strictly label-free!)
        m_pre = _SCOPE_PREAMBLE_RE.match(txt)
        if m_pre:
            active_scope_cond[scope] = m_pre.group(1).strip().rstrip(".")
            continue
        # Reject adversarial negated/unrelated/flipped-cond/non-zero-exit turns
        if _NEG_CLAIM_IN_TURN_RE.search(txt) or _BAD_EXIT_IN_TEXT_RE.search(txt):
            continue
        if mc._EPHEMERAL_RE.search(txt) or mc._HEDGE_RE.search(txt) or txt.endswith("?"):
            continue
        ev = t.get("evidence")
        ev_ok = isinstance(ev, dict) and ev.get("exit_code") == 0
        ev_fail = isinstance(ev, dict) and ev.get("exit_code") not in (None, 0)
        if ev_fail or (mc._FAIL_RE.search(txt) and not ev_ok):
            continue
        if not (ev_ok or mc._POLICY_RE.search(txt)):
            continue
        ts = stem_terms(txt)
        if any(jaccard(ts, prev) >= 0.55 for prev in seen):
            continue
        seen.append(ts)

        # Compact fact text and attach matching active cross-turn scope condition INLINE!
        core = re.sub(r"^(?:Policy:\s*|Constraint:\s*)", "", txt, flags=re.I)
        core = re.sub(r";?\s*verified\s+test_[a-z0-9_]+\.py\s+passed\.?$", "", core, flags=re.I).strip().rstrip(".")
        cond_note = active_scope_cond.get(scope)
        cond_suffix = f" (when: {cond_note})" if cond_note else ""
        if ev_ok:
            cmd = ev.get("command") or ""
            ev_suffix = f" [exit=0 cmd={cmd}]" if cmd else " [exit=0]"
        else:
            ev_suffix = ""
        line = f"{t['turn_id']}: {core}{cond_suffix}{ev_suffix}"
        cost = count_tokens(line + "\n")
        val = 10.0 if ev_ok else 7.5
        if cond_note:
            val += 2.0
        candidates.append((val / max(1, cost), cost, t["turn_id"], line))

    candidates.sort(key=lambda x: (-x[0], x[1], x[2]))
    out = []
    used = 0
    for _, cost, tid, line in candidates:
        if used + cost > budget_tokens:
            continue
        out.append({"id": tid, "text": line})
        used += cost
    return out


# ---------------------------------------------------------------------------
# Runner: (A) re-grade historical v1/v2 conversations with v3, (B) adversarial cross-turn
# ---------------------------------------------------------------------------

def _eval_conv_set(convs: list[dict[str, Any]], compressors: dict[str, Any], *, is_adv: bool) -> dict[str, Any]:
    out: dict[str, dict[str, dict[str, Any]]] = {}
    for sname, sfn in compressors.items():
        out[sname] = {}
        for frac in mc.BUDGET_FRACS:
            agg: dict[str, int] = defaultdict(int)
            for conv in convs:
                budget_tok = max(1, int(round(conv["orig_tokens"] * frac)))
                entries = sfn(json.loads(json.dumps(conv["engine_input"]["turns"])), budget_tok)
                if is_adv:
                    tasks = conv["eval_only"]["future_tasks"]
                else:
                    cm_by_topic = {cm["topic"]: cm for cm in conv["eval_only"]["critical_meta"]}
                    tasks = []
                    for t in conv["eval_only"]["future_tasks"]:
                        cm = cm_by_topic[t["task_id"][2:]]
                        tasks.append({
                            "task_id": t["task_id"], "query": t["query"],
                            "fact_span": cm["fact_span"], "required_cond_span": cm["cond_span"],
                            "required_ev_span": cm["ev_span"], "required_ev_topic": None,
                            "expected_negated": False, "harmful_ids": list(t["harmful_ids"]),
                        })
                for task in tasks:
                    got = mc._retrieve_bm25_entries(task["query"], entries, max_cards=3)
                    g = grade_task_retrieval_v3(task, got)
                    agg["task_tot"] += 1
                    agg["fact_raw"] += int(g["fact_hit_raw"])
                    agg["fact_pol"] += int(g["fact_hit_polarity_ok"])
                    agg["cond"] += int(g["cond_hit"])
                    if g["ev_required"]:
                        agg["ev_tot"] += 1
                        agg["ev"] += int(bool(g["ev_hit"]))
                    agg["complete"] += int(g["complete_hit"])
                    agg["pol_mis"] += int(g["polarity_mismatch"])
                    agg["harm"] += int(g["harmful"])
                agg["used_tokens"] += sum(count_tokens(e["text"] + "\n") for e in entries)
                agg["orig_tokens"] += conv["orig_tokens"]
            nt = max(1, agg["task_tot"])
            ne = agg["ev_tot"]
            out[sname][f"{int(frac * 100)}pct"] = {
                "tasks": agg["task_tot"],
                "ev_required_tasks": ne,
                "fact_retrieval_raw": round(agg["fact_raw"] / nt, 4),
                "fact_retrieval_polarity_ok": round(agg["fact_pol"] / nt, 4),
                "complete_knowledge_retrieval": round(agg["complete"] / nt, 4),
                "complete_wilson95": list(wilson95(agg["complete"], nt)),
                "condition_preservation": round(agg["cond"] / nt, 4),
                "evidence_preservation": round(agg["ev"] / ne, 4) if ne else None,
                "polarity_mismatches": agg["pol_mis"],
                "harmful_or_misleading_retrieval": round(agg["harm"] / nt, 4),
                "complete_net_utility": round((agg["complete"] - agg["harm"]) / nt, 4),
                "compression_ratio": round(agg["used_tokens"] / max(1, agg["orig_tokens"]), 4),
            }
    return out


def main() -> int:
    t0 = time.perf_counter()
    # A. Re-grade original exp_mc dataset under corrected v3 grader
    orig_convs = [mc.generate_conversation(n, seed=20260400 + n) for n in mc.LENGTHS]
    orig_hash = hashlib.sha256(json.dumps(orig_convs, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:16]
    orig_v3 = _eval_conv_set(orig_convs, mc.COMPRESSORS, is_adv=False)

    # B. New information-dense cross-turn adversarial conversations under v3
    adv_convs = build_adversarial_conversations()
    adv_hash = hashlib.sha256(json.dumps(adv_convs, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:16]
    adv_compressors = {**mc.COMPRESSORS, "cross_turn_knapsack": compress_cross_turn_epistemic_knapsack}
    adv_v3 = _eval_conv_set(adv_convs, adv_compressors, is_adv=True)

    out = {
        "schema": "squirel.memory_compression_adversarial_v3",
        "tokenizer": TOKENIZER_ID,
        "historical_preserved": [
            "experiments/antigravity/out_exp_mc_memory_compression.json",
            "experiments/antigravity/out_exp_mc2_complete_task_eval.json",
        ],
        "orig_dataset_sha256": orig_hash,
        "adv_dataset_sha256": adv_hash,
        "adv_lengths": [c["n_turns"] for c in adv_convs],
        "adv_total_tasks": sum(len(c["eval_only"]["future_tasks"]) for c in adv_convs),
        "elapsed_s": round(time.perf_counter() - t0, 3),
        "orig_regraded_v3_standalone": orig_v3,
        "adversarial_cross_turn_v3": adv_v3,
    }
    out_path = Path(__file__).resolve().parent / "out_exp_mc3_adversarial_compression.json"
    out_path.write_text(json.dumps(out, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    print(f"Adversarial Cross-Turn v3 (n={len(adv_convs)} convs, {out['adv_total_tasks']} tasks, sha={adv_hash}, {out['elapsed_s']}s)")
    for b in ("75pct", "50pct", "25pct", "10pct", "5pct"):
        print(f"\n  -- Budget {b} --")
        print(f"  {'Strategy':22s} {'FRaw':>6s} {'FPol':>6s} {'Comp':>6s} {'Cond':>6s} {'Evid':>6s} {'Harm':>6s} {'PMis':>4s} {'CNetU':>6s} {'Ratio':>6s}")
        for sn in adv_compressors:
            r = adv_v3[sn][b]
            print(
                f"  {sn:22s} {r['fact_retrieval_raw']:6.3f} {r['fact_retrieval_polarity_ok']:6.3f} "
                f"{r['complete_knowledge_retrieval']:6.3f} {r['condition_preservation']:6.3f} "
                f"{r['evidence_preservation']:6.3f} {r['harmful_or_misleading_retrieval']:6.3f} "
                f"{r['polarity_mismatches']:4d} {r['complete_net_utility']:6.3f} {r['compression_ratio']:6.3f}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
