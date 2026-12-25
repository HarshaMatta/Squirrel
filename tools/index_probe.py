"""Measure cold, prepared and repeat retrieval on the same approved dev records."""
import json
import math
from pathlib import Path
import statistics
import sys
import tempfile
import time

sys.path.insert(0, str(Path.cwd()))
from memengine.v2.hybrid import Index
from memengine.v2.normalize import normalize_delivery
from memengine.v2.service import Service
from tools.ablate_dev import _load_bench, pilot


def measure(service, op):
    metrics = service.hybrid.provider.metrics
    prev = metrics.copy()
    start = time.perf_counter_ns()
    out = op()
    ms = (time.perf_counter_ns() - start) / 1e6
    return out, {"ms": ms, **(metrics - prev)}


def run(case):
    with tempfile.TemporaryDirectory() as root, Service(root) as service:
        rights = {"read", "submit"}
        service.set_rights("owner", "lab", "probe", "local", rights)
        token = service.delegate("owner", "receiver", "lab", "probe", "local", rights)
        heads = {}
        for n, (name, text) in enumerate(case["records"]):
            result = service.call(token, "submit", source=name, key="e"+str(n),
                                  parent=heads.get(name), content=text)
            heads[name] = result["revision"]
            if not service.run_one():
                raise RuntimeError("failed ingestion")
        service.hybrid = Index()

        def query():
            return service.call(token, "search", query=case["query"], strategy="union",
                                mode="strong", budget=650)

        cold, c = measure(service, query)
        service.hybrid.invalidate()
        _, index = measure(service, lambda: service.prepare_index(token))
        ready, p = measure(service, query)
        repeat, w = measure(service, query)
        if service.hybrid.routes["hybrid"] != 3:
            raise RuntimeError("degraded route")
        if any(normalize_delivery(res) != normalize_delivery(cold) for res in (ready, repeat)):
            raise RuntimeError("delivery changed during warmup")
        return {"cold": c, "prepare": index, "prepared": p, "repeat": w}


if __name__ == "__main__":
    # Source text only, no benchmark relations or chat calls.
    records = [run(c) for c in pilot(_load_bench(), 12)]
    for phase in records[0]:
        times = sorted(row[phase]["ms"] for row in records)
        totals = {key:sum(r[phase].get(key, 0) for r in records) for key in
                  ("embedding_requests", "embedding_inputs", "embedding_tokens", "missing_token_counts")}
        print(json.dumps(dict(phase=phase, n=len(times), median_ms=statistics.median(times),
                              p95_ms=times[math.ceil(.95*len(times))-1], **totals)))
