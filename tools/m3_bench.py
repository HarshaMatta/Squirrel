"""Small diagnostic probes. These are not held-out retrieval tasks."""
import json
from statistics import median
from time import perf_counter_ns

from memengine.baselines import count
from memengine.notes import encode
from memengine.v2.ingestion import STRATEGIES, plan
from memengine.v2.records import digest
from memengine.v2.sources import transcript

CAP = 400


def probes():
    old = "def legacy():\n    return 7\n" + "    # irrelevant line\n"*37 + "def other():\n    return 9\n"
    code = old.replace("return 7", "return 8")
    yield "repository", code, ["def legacy", "return 8"], dict(
        previous=old, metadata={"path":"legacy.py", "commit":"a"*40})
    agreement = "# Terms\n" + "x "*112 + "Keep the room clear.\nOnly for evening bookings.\n# Notes\n" + "n "*540
    yield "document", agreement, ["Keep the room", "Only for evening"], {}
    log = transcript([dict(turn=1, role="user", speaker="A", topic="export", text="Use a marker."),
                      dict(turn=2, role="user", speaker="A", topic="export", text="Only for legacy."),
                      dict(turn=3, role="user", speaker="A", topic="other", text="Use blue labels.")])
    yield "conversation", log, ["Use a marker", "Only for legacy"], {}


def compare(kind, original, needles, options, strategy):
    durations = []
    for _ in range(10):
        start = perf_counter_ns()
        result = plan(original, kind, strategy, **options)
        durations.append((perf_counter_ns()-start)/1000)
    raw = original.encode()
    chunks = [raw[p.start:p.end].decode() for p in result.spans]
    candidates = [count(encode(dict(locator=p.locator, excerpt=s)))
                  for p,s in zip(result.spans, chunks) if all(n in s for n in needles)]
    return dict(kind=kind, strategy=strategy, original=digest(raw), chunks=len(chunks),
                bytes_indexed=sum(len(c.encode()) for c in chunks), original_bytes=len(raw),
                combined_excerpt_units=min(candidates, default=None),
                pair_in_one_under_cap=any(n<=CAP for n in candidates),
                median_us=median(durations), diagnostics=result.diagnostics)


def activity():
    original = transcript([dict(type="attempt", id="a", text="Try a marker"),
                           dict(type="test", id="b", text="Check failed", exit_code=1)])
    explicit = [dict(type="attempt", text="Try a marker")]
    observed = []
    for part in plan(original, "activity").spans:
        event = json.loads(original.encode()[part.start:part.end])
        observed.append(dict(type=part.label, text=event["text"]))
    results = []
    for name, rows in [("explicit", explicit), ("events", observed), ("combined", explicit+observed)]:
        unique = list({encode(row):row for row in rows}.values())
        units = count(encode(unique))
        if units > CAP:
            raise ValueError("over budget")
        results.append(dict(strategy=name, units=units, records=len(unique),
                            failure_visible=any(row["type"]=="reported_failure" for row in unique),
                            reported_passes=sum(row["type"]=="reported_pass" for row in unique)))
    return results


if __name__ == "__main__":
    print(json.dumps(dict(budget=CAP, activity=activity(), cases=[
        compare(kind, data, needles, opts, strategy)
        for kind, data, needles, opts in probes() for strategy in STRATEGIES[kind]
    ]), indent=2))
