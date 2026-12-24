"""Development-only route, cache and latency probe on synthetic source text."""
import os
import resource
import statistics
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from memengine.v2.service import Service


def probe(service):
    actions = {"read", "submit"}
    service.set_rights("owner", "lab", "probe", "local", actions)
    token = service.delegate("owner", "agent", "lab", "probe", "local", actions)
    documents = {"legacy": "Legacy CSV exports require encoding validation.",
                 "modern": "Modern imports use a new reader.", "exact": "Product SKU_729.",
                 "unrelated": "Retire the expired warehouse permit.",
                 "check": "The legacy reader failed without a byte order mark."}
    for name, body in documents.items():
        service.call(token, "submit", source=name, key=name, parent=None, content=body)
        assert service.run_one()
    for strategy, enabled in (("rerank", "0"), ("bm25", "0"), ("fusion", "0"), ("rerank", "1")):
        os.environ["SQUIRREL_HYBRID"] = enabled
        timings = []
        for i in range(11):
            query = "older spreadsheet downloads" if i % 2 == 0 else "SKU_729"
            start = time.perf_counter()
            result = service.call(token, "search", query=query, strategy=strategy,
                                  budget=650, mode="strong")
            timings.append(round(1000*(time.perf_counter()-start), 3))
            if i < 2:
                print(strategy, enabled, query, [c["source"] for c in result["items"]],
                      result.get("warnings"))
        warm = sorted(timings[1:])
        print("ms first / warm p50 / p95", timings[0], statistics.median(warm), warm[-1])
    index = service.hybrid
    print("routes", dict(index.routes), "vectors", len(index.cache),
          "vector_payload_bytes", sum(len(v)*8 for v in index.cache.values()),
          "process_maxrss", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    if index.routes["hybrid"] != 11:
        raise RuntimeError("real model check incomplete")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory, Service(directory) as service:
        probe(service)
