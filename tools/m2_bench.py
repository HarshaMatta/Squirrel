"""Synthetic laptop service load probe, one fresh process per configuration."""
import argparse
import json
import math
import platform
import resource
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from memengine.baselines import count
from memengine.notes import encode
from memengine.v2.service import ACTIONS, Service

N = 64
BUDGET = 400


def summary(samples):
    values = sorted(samples)
    return {f"p{p}_ms": round(values[math.ceil(len(values)*p/100)-1], 3) for p in (50, 95)}


def benchmark(workers):
    with tempfile.TemporaryDirectory() as folder, Service(folder) as service:
        service.set_rights("owner", "space", "task", "team", ACTIONS)
        token = service.delegate("owner", "app", "space", "task", "team", ACTIONS)
        service.set_rights("user", "space", "task", "team", {"read"})
        reader = service.delegate("user", "reader", "space", "task", "team", {"read"})
        service.start()
        done = threading.Event()

        def extra_worker():
            while not done.is_set():
                if not service.run_one():
                    with service.changed:
                        service.changed.wait_for(lambda: done.is_set() or service.one(
                            "SELECT 1 FROM jobs WHERE state='pending'"), timeout=1)

        def trial(i):
            name = f"doc{i}"
            start = time.perf_counter()
            with service.changed:
                locked = time.perf_counter()
                result = service.call(token, "submit", key=name, source=name, parent=None,
                                      content="Synthetic source. " * 128)
            submitted = time.perf_counter()
            service.call(token, "contribute", source=name, key="note"+name, revision=result["revision"],
                         assertion=f"Condition for {name}", conditions=["legacy"])
            read = time.perf_counter()
            ctx = service.call(reader, "retrieve", source=name, mode="strong", budget=BUDGET,
                               timeout_ms=5000)
            elapsed = time.perf_counter() - read
            if (count(encode(ctx)) > BUDGET or ctx["processing"] != "complete"
                    or ctx["claims"][0]["assertion"] != f"Condition for {name}"):
                raise RuntimeError("read mismatch")
            return (locked-start)*1000, (submitted-start)*1000, elapsed*1000

        with ThreadPoolExecutor(max_workers=4+workers-1) as pool:
            extra = [pool.submit(extra_worker) for _ in range(workers-1)]
            try:
                samples = list(pool.map(trial, range(N)))
            finally:
                done.set()
                with service.changed:
                    service.changed.notify_all()
                for task in extra:
                    task.result()
        waits = [1000*(r[0]-r[1]) for r in service.db.execute(
            "SELECT started,queued FROM jobs WHERE state='complete'")]
        if len(waits) != N or service.one("SELECT count(*) FROM chunks")[0] != N:
            raise RuntimeError("missing publication")
        lock, submit, read = zip(*samples)
        return dict(python=platform.python_version(), platform=platform.platform(),
                    workers=workers, client_threads=4, completed=len(waits), budget=BUDGET,
                    peak_rss_native=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                    queue=summary(waits), submit_lock=summary(lock), submit=summary(submit),
                    strong_read=summary(read))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workers", type=int, choices=(1, 2))
    print(json.dumps(benchmark(parser.parse_args().workers), indent=2))
