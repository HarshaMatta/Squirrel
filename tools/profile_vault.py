"""Local end-to-end timings on a disposable synthetic vault. No real notes."""
import argparse
import json
import math
import platform
import sqlite3
import statistics
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from eval.runner import code_digest, revision
from memengine.notes import Note
from memengine.retrieval import SearchSession, search
from memengine.vault import Vault, publish


def timed(call, expected, repeats):
    durations = []
    for _ in range(repeats):
        start = time.perf_counter_ns()
        value = call()
        durations.append((time.perf_counter_ns() - start) / 1e6)
        if value != expected:
            raise ValueError("unexpected retrieval result")
    return dict(n=repeats, first_ms=durations[0], median_ms=statistics.median(durations),
                p95_ms=sorted(durations)[math.ceil(0.95 * repeats)-1])


def profile(size, repeats, *, fts=False):
    if size < 1 or repeats < 1:
        raise ValueError("positive size and repetitions required")
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        vault = Vault(root)
        target = f"n{size-1}"
        # Avoid quadratic one-at-a-time graph validation during fixture construction.
        # All notes have independent sources and no graph edges.
        for i in range(size):
            key = f"n{i}"
            note = Note(key, "Fact", "synthetic", "generator", "Test record",
                        "quartz" if key == target else "basalt", (key,))
            publish(root / "notes" / (key + ".md"), note.markdown())
            vault.receipt(key, "test", "synthetic precondition", 0)
        commit, dirty = revision()
        result = dict(size=size, verified=size, approved=False, commit=commit, dirty=dirty,
                      python=platform.python_version(), sqlite=sqlite3.sqlite_version,
                      code_sha256=code_digest())
        start = time.perf_counter_ns()
        vault.rebuild(full_text=fts)
        result["rebuild_ms"] = (time.perf_counter_ns() - start) / 1e6

        session = SearchSession(vault)

        def retrieve(task, source=vault, channel="pull"):
            return [c["id"] for c in search(source, task, "test", channel=channel)["cards"]]

        result["pull"] = timed(lambda: retrieve("quartz"), [target], repeats)
        result["abstention"] = timed(lambda: retrieve("unrelated"), [], repeats)
        result["session_cold"] = timed(lambda: retrieve("quartz", session), [target], 1)
        result["session_pull"] = timed(lambda: retrieve("quartz", session), [target], repeats)
        result["session_push"] = timed(lambda: retrieve("quartz", session, "push"), [target], repeats)
        result["literal"] = timed(lambda: vault.lookup("quartz"), [target], repeats)
        if fts:
            result["fts"] = timed(lambda: vault.lookup("quartz", full_text=True), [target], repeats)
        index = root / "index.sqlite"
        index.write_bytes(b"invalid synthetic index")
        try:
            vault.lookup("quartz")
        except sqlite3.DatabaseError:
            result["corruption_rejected"] = True
        else:
            raise AssertionError("corrupt database accepted")
        vault.rebuild(full_text=fts)
        if vault.lookup("quartz") != [target]:
            raise AssertionError("index rebuild failed")
        result["recovered"] = True
        return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--size", type=int, default=1000)
    cli.add_argument("--repeats", type=int, default=20)
    cli.add_argument("--fts", action="store_true")
    args = cli.parse_args()
    print(json.dumps(profile(args.size, args.repeats, fts=args.fts), indent=2))
