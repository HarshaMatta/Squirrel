"""Persistent warm-workspace benchmark for Squirrel V2 retrieval and assembly.

Measures cold ingest/index build, persistent SQLite reopen + warm search latencies,
embedding requests/tokens/ms, search_ms, assembly_ms, index_bytes, and peak_rss_bytes
(normalizing macOS ru_maxrss bytes vs. Linux KiB). Supports --offline mode without Ollama.
"""
import argparse
import json
import math
import os
import resource
import statistics
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, os.getcwd())

from memengine.v2.service import Service

_CORPUS = [
    ("plan_export", "csv export live plan: validate UTF-8 header, run keep_even, then sum."),
    ("plan_billing", "billing batch live plan: reconcile tax lines, run double, then max."),
    ("plan_release", "release check live plan: verify checksum, run keep_high, then count."),
    ("plan_shipment", "shipment audit live plan: filter priority rows, run smallest_three, then min."),
    ("chk_export", "Checklist E1: confirm CSV delimiter is comma before running keep_even."),
    ("chk_billing", "Checklist B2: round currency values to two decimals after double."),
    ("chk_release", "Checklist R3: verify commit digest matches build tag before keep_high."),
    ("fail_export", "csv export: earlier attempt keep_odd dropped header rows. Do not repeat."),
    ("fail_billing", "billing batch: earlier attempt triple overflowed totals. Do not repeat."),
    ("obs_export", "csv export observation: legacy files without BOM triggered parser warning."),
    ("obs_release", "release check observation: nightly runner had transient timeout at step 1."),
    ("draft_export", "csv export draft proposal: consider switching delimiter to tab next quarter."),
    ("draft_alt", "csv export tentative proposal: consider keeping pipe delimiter next quarter."),
    ("old_export", "csv export training only: sample walkthrough using keep_low and count."),
    ("old_billing", "billing batch rehearsal copy: sandbox example running minus_two."),
    ("old_release", "release check archive sample 2: historical run using first_three."),
    ("note_ops", "operations note: weekly queue capacity increased to 500 batches."),
    ("note_sec", "security advisory: rotate local service tokens every 90 days."),
    ("note_qa", "qa log: regression suite passed 142 checks in 12 seconds."),
    ("note_infra", "infra memo: sqlite wal checkpoint threshold set to 1000 pages."),
    ("note_ui", "ui memo: display remaining token budget in status bar."),
    ("note_docs", "docs update: added troubleshooting guide for restricted sources."),
    ("note_perf", "perf log: median cold query latency stayed under 25ms."),
    ("note_sync", "sync note: background worker drains pending ingestion queue."),
]

_QUERIES = [
    "csv export",
    "billing batch",
    "release check",
    "shipment audit",
    "checksum build tag",
    "UTF-8 header",
    "reconcile tax lines",
    "priority rows",
]


def peak_rss_bytes():
    """Return process peak RSS in bytes (macOS returns bytes; Linux returns KiB)."""
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(rss if sys.platform == "darwin" else rss * 1024)


def _p95(values):
    if not values:
        return 0.0
    s = sorted(values)
    return s[max(0, math.ceil(0.95 * len(s)) - 1)]


def _index_bytes(workspace):
    return sum(p.stat().st_size for p in Path(workspace).glob("service.sqlite*") if p.is_file())


def _sample_records(docs):
    rows = []
    for i in range(docs):
        name, body = _CORPUS[i % len(_CORPUS)]
        src = name if i < len(_CORPUS) else f"{name}_{i // len(_CORPUS)}"
        rows.append((src, body))
    return rows


def run_benchmark(*, offline=False, docs=24, queries=8):
    if docs < 1 or queries < 1:
        raise ValueError("docs and queries must be >= 1")
    if not offline and os.environ.get("SQUIRREL_HYBRID") != "1":
        raise SystemExit("SQUIRREL_HYBRID=1 required unless --offline")

    strategy = "bm25" if offline else "union"
    records = _sample_records(docs)
    query_list = [_QUERIES[i % len(_QUERIES)] for i in range(queries)]

    with tempfile.TemporaryDirectory() as workspace:
        # Phase 1: Cold workspace ingestion & optional dense index build.
        with Service(workspace) as svc:
            rights = {"read", "submit", "contribute"}
            svc.set_rights("owner", "bench", "warm", "team", rights)
            writer = svc.delegate("owner", "writer", "bench", "warm", "team", rights)
            reader = svc.delegate("owner", "reader", "bench", "warm", "team", {"read"})

            t_ingest0 = time.perf_counter()
            for idx, (src, body) in enumerate(records):
                svc.call(writer, "submit", source=src, key=f"doc{idx}", parent=None, content=body)
                if not svc.run_one():
                    raise RuntimeError("ingestion stalled")
            cold_ingest_ms = round((time.perf_counter() - t_ingest0) * 1000, 3)

            cold_index_ms = 0.0
            cold_embed_requests = 0
            cold_embed_tokens = 0
            cold_embed_ms = 0.0
            if not offline:
                t_idx0 = time.perf_counter()
                svc.prepare_index(reader, live=True)
                cold_index_ms = round((time.perf_counter() - t_idx0) * 1000, 3)
                hm = dict(svc.hybrid.provider.metrics)
                cold_embed_requests = hm.get("embedding_requests", 0)
                cold_embed_tokens = hm.get("embedding_tokens", 0)
                cold_embed_ms = round(hm.get("embed_ms", 0.0), 3)

            cold_search_ms = round(svc.metrics["search_ns"] / 1_000_000, 3)
            cold_assembly_ms = round(svc.metrics["assembly_ns"] / 1_000_000, 3)

        # Phase 2: Reopen persistent SQLite store and run warm searches.
        t_reopen0 = time.perf_counter()
        with Service(workspace) as reopened:
            reopen_ms = round((time.perf_counter() - t_reopen0) * 1000, 3)
            reopen_index_ms = 0.0
            if not offline:
                t_reidx0 = time.perf_counter()
                reopened.prepare_index(reader, live=True)
                reopen_index_ms = round((time.perf_counter() - t_reidx0) * 1000, 3)

            warm_latencies = []
            for q in query_list:
                t_q0 = time.perf_counter()
                res = reopened.call(
                    reader, "search", query=q, budget=650, mode="strong",
                    strategy=strategy, conditions=["live"], compact=True,
                )
                warm_latencies.append((time.perf_counter() - t_q0) * 1000)
                if "status" not in res:
                    raise RuntimeError("invalid search response")

            reopen_embed_requests = 0
            reopen_embed_tokens = 0
            reopen_embed_ms = 0.0
            hybrid_routes = {}
            if hasattr(reopened, "hybrid"):
                hm2 = dict(reopened.hybrid.provider.metrics)
                reopen_embed_requests = hm2.get("embedding_requests", 0)
                reopen_embed_tokens = hm2.get("embedding_tokens", 0)
                reopen_embed_ms = round(hm2.get("embed_ms", 0.0), 3)
                hybrid_routes = dict(reopened.hybrid.routes)

            warm_search_ms = round(reopened.metrics["search_ns"] / 1_000_000, 3)
            warm_assembly_ms = round(reopened.metrics["assembly_ns"] / 1_000_000, 3)
            db_bytes = _index_bytes(workspace)

    return dict(
        mode="offline" if offline else "hybrid",
        strategy=strategy,
        docs=docs,
        queries=queries,
        cold_ingest_ms=cold_ingest_ms,
        cold_index_ms=cold_index_ms,
        reopen_ms=reopen_ms,
        reopen_index_ms=reopen_index_ms,
        warm_search_p50_ms=round(statistics.median(warm_latencies), 3),
        warm_search_p95_ms=round(_p95(warm_latencies), 3),
        embed_requests=cold_embed_requests + reopen_embed_requests,
        embed_tokens=cold_embed_tokens + reopen_embed_tokens,
        embed_ms=round(cold_embed_ms + reopen_embed_ms, 3),
        search_ms=round(cold_search_ms + warm_search_ms, 3),
        assembly_ms=round(cold_assembly_ms + warm_assembly_ms, 3),
        index_bytes=db_bytes,
        peak_rss_bytes=peak_rss_bytes(),
        hybrid_routes=hybrid_routes,
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true", help="Run without Ollama using bm25 retrieval")
    ap.add_argument("--docs", type=int, default=24)
    ap.add_argument("--queries", type=int, default=8)
    args = ap.parse_args()
    print(json.dumps(run_benchmark(offline=args.offline, docs=args.docs, queries=args.queries), sort_keys=True))


if __name__ == "__main__":
    main()
