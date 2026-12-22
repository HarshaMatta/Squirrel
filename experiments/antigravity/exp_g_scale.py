"""Track G: Vault scalability benchmark (10, 100, 1,000, 10,000, 100,000 notes).

Compares LinearScan, Python InvertedIndex, and stdlib SQLite FTS5.
Measures build time, incremental insert, P50/P95/P99 search latency, peak memory,
and needle-in-a-haystack top-1 recall. Safely caps resource-heavy arms.
"""
from __future__ import annotations

import json
import math
import random
import re
import sqlite3
import time
import tracemalloc
from collections import Counter, defaultdict
from pathlib import Path

WORDS = [
    "cache", "proxy", "worker", "queue", "token", "refresh", "retry", "timeout",
    "schema", "table", "index", "query", "backup", "archive", "batch", "export",
    "import", "parser", "header", "cookie", "client", "server", "socket", "stream",
    "thread", "process", "mutex", "config", "secret", "rotate", "deploy", "canary",
    "metric", "alert", "trace", "logger", "digest", "commit", "branch", "module",
    "window", "offset", "buffer", "signal", "policy", "ledger", "bundle", "plugin",
]


def _gen_corpus(n: int, seed: int = 42) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    rng = random.Random(seed)
    docs = []
    needles = []
    for i in range(n):
        body = " ".join(rng.choices(WORDS, k=20))
        docs.append((f"note_{i:06d}", f"Routine note {i}: {body}"))
    # Plant 10 unique needles distributed across the vault
    for k in range(min(10, n)):
        idx = (k * (n // max(1, min(10, n)))) % n
        tag = f"zqneedle{k:02d}x"
        docs[idx] = (f"note_{idx:06d}", f"Critical verified fix {tag}: use utf-8-sig on legacy importer {k}.")
        needles.append((f"note_{idx:06d}", f"{tag} legacy importer {k}"))
    return docs, needles


def _pct(vals: list[float], p: float) -> float:
    s = sorted(vals)
    idx = min(len(s) - 1, max(0, math.ceil(len(s) * p) - 1))
    return round(s[idx], 3)


def bench_inverted(docs, needles) -> dict:
    tracemalloc.start()
    t0 = time.perf_counter_ns()
    inv: dict[str, list[tuple[int, int]]] = defaultdict(list)
    doc_lens = []
    doc_ids = []
    for idx, (nid, text) in enumerate(docs):
        doc_ids.append(nid)
        toks = re.findall(r"[a-z0-9_-]+", text.lower())
        doc_lens.append(len(toks))
        tf = Counter(toks)
        for t, c in tf.items():
            inv[t].append((idx, c))
    build_ms = (time.perf_counter_ns() - t0) / 1e6
    n = len(docs)
    avgdl = sum(doc_lens) / max(1, n)

    # Incremental insert (10 docs)
    t_ins = time.perf_counter_ns()
    for j in range(10):
        idx = n + j
        doc_ids.append(f"inc_{j}")
        toks = ["incremental", "update", f"tok{j}"]
        doc_lens.append(len(toks))
        for t in toks:
            inv[t].append((idx, 1))
    inc_ms = (time.perf_counter_ns() - t_ins) / 1e6
    n_tot = len(doc_ids)

    lats = []
    hits = 0
    for expected_id, query in needles:
        q_toks = re.findall(r"[a-z0-9_-]+", query.lower())
        ts = time.perf_counter_ns()
        scores: dict[int, float] = defaultdict(float)
        for t in q_toks:
            postings = inv.get(t)
            if not postings:
                continue
            idf = math.log(1 + (n_tot - len(postings) + 0.5) / (len(postings) + 0.5))
            for doc_i, tf in postings:
                scores[doc_i] += idf * (tf * 2.5) / (tf + 1.5 * (0.25 + 0.75 * doc_lens[doc_i] / avgdl))
        top = max(scores.items(), key=lambda x: x[1])[0] if scores else -1
        lats.append((time.perf_counter_ns() - ts) / 1e6)
        if top >= 0 and doc_ids[top] == expected_id:
            hits += 1

    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return {
        "build_ms": round(build_ms, 2),
        "inc10_ms": round(inc_ms, 3),
        "p50_ms": _pct(lats, 0.50),
        "p95_ms": _pct(lats, 0.95),
        "p99_ms": _pct(lats, 0.99),
        "peak_mb": round(peak / (1024 * 1024), 2),
        "needle_recall": f"{hits}/{len(needles)}",
    }


def bench_sqlite_fts5(docs, needles) -> dict:
    tracemalloc.start()
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE VIRTUAL TABLE notes USING fts5(id UNINDEXED, text)")
    t0 = time.perf_counter_ns()
    conn.executemany("INSERT INTO notes(id, text) VALUES (?, ?)", docs)
    conn.commit()
    build_ms = (time.perf_counter_ns() - t0) / 1e6

    t_ins = time.perf_counter_ns()
    conn.executemany("INSERT INTO notes(id, text) VALUES (?, ?)", [(f"inc_{j}", f"incremental update tok{j}") for j in range(10)])
    conn.commit()
    inc_ms = (time.perf_counter_ns() - t_ins) / 1e6

    lats = []
    hits = 0
    for expected_id, query in needles:
        fts_q = " OR ".join(re.findall(r"[a-z0-9_]+", query.lower()))
        ts = time.perf_counter_ns()
        row = conn.execute(
            "SELECT id FROM notes WHERE notes MATCH ? ORDER BY bm25(notes) LIMIT 1", (fts_q,)
        ).fetchone()
        lats.append((time.perf_counter_ns() - ts) / 1e6)
        if row and row[0] == expected_id:
            hits += 1
    conn.close()
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return {
        "build_ms": round(build_ms, 2),
        "inc10_ms": round(inc_ms, 3),
        "p50_ms": _pct(lats, 0.50),
        "p95_ms": _pct(lats, 0.95),
        "p99_ms": _pct(lats, 0.99),
        "peak_mb": round(peak / (1024 * 1024), 2),
        "needle_recall": f"{hits}/{len(needles)}",
    }


def bench_linear(docs, needles) -> dict:
    tracemalloc.start()
    t0 = time.perf_counter_ns()
    tok_docs = [(nid, set(re.findall(r"[a-z0-9_-]+", txt.lower()))) for nid, txt in docs]
    build_ms = (time.perf_counter_ns() - t0) / 1e6
    lats = []
    hits = 0
    for expected_id, query in needles:
        q = set(re.findall(r"[a-z0-9_-]+", query.lower()))
        ts = time.perf_counter_ns()
        best_id, best_s = None, -1
        for nid, d in tok_docs:
            s = len(q & d)
            if s > best_s:
                best_s = s
                best_id = nid
        lats.append((time.perf_counter_ns() - ts) / 1e6)
        if best_id == expected_id:
            hits += 1
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return {
        "build_ms": round(build_ms, 2),
        "p50_ms": _pct(lats, 0.50),
        "p95_ms": _pct(lats, 0.95),
        "p99_ms": _pct(lats, 0.99),
        "peak_mb": round(peak / (1024 * 1024), 2),
        "needle_recall": f"{hits}/{len(needles)}",
    }


def run_all() -> dict:
    results = {}
    for n in (10, 100, 1000, 10000, 100000):
        docs, needles = _gen_corpus(n)
        row: dict[str, dict | str] = {}
        if n <= 10000:
            row["linear_scan"] = bench_linear(docs, needles)
        else:
            row["linear_scan"] = "SKIPPED (O(N) cap)"
        row["inverted_index_py"] = bench_inverted(docs, needles)
        row["sqlite_fts5"] = bench_sqlite_fts5(docs, needles)
        results[f"n_{n}"] = row
    return results


def main() -> int:
    res = run_all()
    print(json.dumps(res, indent=2))
    Path("experiments/antigravity/out_exp_g_scale.json").write_text(json.dumps(res, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
