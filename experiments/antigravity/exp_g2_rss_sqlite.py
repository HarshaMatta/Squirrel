"""Track G2: Real OS peak RSS (ru_maxrss) for 100,000-note SQLite FTS5 vs Python inverted index.

Runs each engine in an isolated subprocess so OS peak RSS measures C-heap allocations
(fixing the tracemalloc=0.0 MB blind spot for SQLite FTS5 in Track G).
"""
from __future__ import annotations

import json
import resource
import subprocess
import sys
import tempfile
from pathlib import Path

from experiments.antigravity.exp_g_scale import _gen_corpus, bench_inverted, bench_sqlite_fts5


def _child(mode: str, n: int) -> dict:
    docs, needles = _gen_corpus(n)
    if mode == "inverted":
        m = bench_inverted(docs, needles)
    elif mode == "sqlite_mem":
        m = bench_sqlite_fts5(docs, needles)
    elif mode == "sqlite_disk":
        import re, sqlite3, time
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "vault.db"
            conn = sqlite3.connect(str(db))
            conn.execute("CREATE VIRTUAL TABLE notes USING fts5(id UNINDEXED, text)")
            t0 = time.perf_counter_ns()
            conn.executemany("INSERT INTO notes(id, text) VALUES (?, ?)", docs)
            conn.commit()
            build_ms = (time.perf_counter_ns() - t0) / 1e6
            lats = []
            hits = 0
            for eid, q in needles:
                fq = " OR ".join(re.findall(r"[a-z0-9_]+", q.lower()))
                ts = time.perf_counter_ns()
                row = conn.execute("SELECT id FROM notes WHERE notes MATCH ? ORDER BY bm25(notes) LIMIT 1", (fq,)).fetchone()
                lats.append((time.perf_counter_ns() - ts) / 1e6)
                if row and row[0] == eid:
                    hits += 1
            conn.close()
            db_mb = round(db.stat().st_size / (1024 * 1024), 2)
            lats.sort()
            m = {"build_ms": round(build_ms, 2), "p50_ms": round(lats[len(lats)//2], 3), "p95_ms": round(lats[-1], 3), "db_mb": db_mb, "needle_recall": f"{hits}/{len(needles)}"}
    else:
        raise ValueError(mode)
    # macOS ru_maxrss is bytes; Linux is KiB
    rss_raw = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    rss_mb = rss_raw / (1024 * 1024) if sys.platform == "darwin" else rss_raw / 1024
    m["os_peak_rss_mb"] = round(rss_mb, 2)
    return m


def main() -> int:
    if len(sys.argv) == 3 and sys.argv[1] == "--child":
        print(json.dumps(_child(sys.argv[2], 100000)))
        return 0
    out = {}
    for mode in ("inverted", "sqlite_mem", "sqlite_disk"):
        raw = subprocess.check_output(
            [sys.executable, "-m", "experiments.antigravity.exp_g2_rss_sqlite", "--child", mode],
            text=True,
        )
        out[mode] = json.loads(raw)
    print(json.dumps(out, indent=2))
    Path("experiments/antigravity/out_exp_g2_rss_100k.json").write_text(json.dumps(out, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
