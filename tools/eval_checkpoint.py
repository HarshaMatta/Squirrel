"""Private, resumable aggregate counters. Stores no prompts, answers or source IDs."""
from collections import Counter
from contextlib import closing
import hashlib
import json
import math
import os
from pathlib import Path
import sqlite3
import statistics

from tools import ablate_dev


def measure(path, protocol, cases, bench, *, progress=None):
    """Commit one case at a time. Report results only after the full pair count."""
    path = Path(path)
    if path.is_symlink():
        raise ValueError("invalid checkpoint path")
    if not path.exists():
        os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    if path.stat().st_mode & 0o077 or path.stat().st_uid != os.getuid():
        raise PermissionError("use a private checkpoint")
    case_bytes = json.dumps(cases, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    identity = json.dumps(dict(protocol, checkpoint_cases=hashlib.sha256(case_bytes).hexdigest()),
                          sort_keys=True, separators=(",", ":"))
    with closing(sqlite3.connect(path, timeout=0, isolation_level=None)) as db:
        db.execute("PRAGMA locking_mode=EXCLUSIVE")
        db.execute("BEGIN EXCLUSIVE")
        db.execute("CREATE TABLE IF NOT EXISTS run (id INTEGER PRIMARY KEY, protocol TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS completed (position INTEGER PRIMARY KEY, counters TEXT, ms REAL)")
        db.execute("INSERT OR IGNORE INTO run VALUES(1, ?)", (identity,))
        if db.execute("SELECT protocol FROM run WHERE id=1").fetchone()[0] != identity:
            raise ValueError("checkpoint protocol mismatch")
        db.commit()
        stats = Counter()
        times = []
        for pos, counters, ms in db.execute("SELECT * FROM completed ORDER BY position"):
            if pos != len(times) or pos >= len(cases):
                raise ValueError("invalid checkpoint ordering")
            partial = json.loads(counters)
            if (not isinstance(partial, dict) or partial.get("n") != 1
                    or any(type(value) is not int or value < 0 for value in partial.values())
                    or type(ms) not in (float, int) or not math.isfinite(ms) or ms < 0):
                raise ValueError("invalid checkpoint counters")
            stats.update(partial)
            times.append(ms)
        for i in range(len(times), len(cases)):
            partial = Counter()
            if "model" in protocol:
                ms = ablate_dev.score_case(
                    bench, cases[i], protocol["config"], protocol["model_enabled"],
                    partial, model=protocol["model"],
                )
            else:
                ms = ablate_dev.score_case(
                    bench, cases[i], protocol["config"], protocol["model_enabled"], partial
                )
            db.execute("INSERT INTO completed VALUES(?,?,?)", (i, json.dumps(partial), ms))
            stats.update(partial)
            times.append(ms)
            if progress and (len(times) % 10 == 0 or len(times) == len(cases)):
                progress(len(times), len(cases))
        if stats["n"] != len(cases):
            raise ValueError("incomplete checkpoint")
        ablate_dev._zero_init_stats(stats, protocol["config"], protocol["model_enabled"])
        p50 = round(statistics.median(times), 3) if times else 0.0
        p95 = sorted(times)[math.ceil(.95*len(times))-1] if times else 0.0
        return dict(config=protocol["config"], model_enabled=protocol["model_enabled"], **stats,
                    p50_ms=p50, p95_ms=p95)
