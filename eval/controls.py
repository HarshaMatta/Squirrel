"""Evaluator-only controls and independently checked, case-local retrieval."""
import math
import time

from memengine.baselines import BM25Latest, REGISTRY, check_budget, count, pack, serialize
from memengine.interface import Event, Result
from .runner import observe, strings, summarize, validate


def ingest_handoffs(data, cases, fixture_sha256, budget):
    """Bind two owner-supplied sentences or explicit silence to every task.

    A prose handoff has no inherent event ID. Return context for later manual
    fact review, never manufacture a retrieval score from a claimed citation.
    """
    validate(cases)
    check_budget(budget)
    if (not isinstance(data, dict) or set(data) != {"fixture_sha256", "handoffs"}
            or data["fixture_sha256"] != fixture_sha256):
        raise ValueError("wrong handoff fixture")
    notes = data["handoffs"]
    if not isinstance(notes, dict) or set(notes) != {c["id"] for c in cases}:
        raise ValueError("incomplete handoffs")
    contexts = {}
    for key, sentences in notes.items():
        if not strings(sentences) or len(sentences) not in (0, 2):
            raise ValueError("expected silence or two sentence fields")
        text = "HumanHandoff\n" + " ".join(sentences) if sentences else ""
        tokens = count(text)
        contexts[key] = dict(tokens=tokens, fits=tokens <= budget,
                             context=text if tokens <= budget else "")
    return contexts


def oracle(events: dict[str, Event], acceptable: list[str], budget: int) -> Result:
    """Choose a shortest fitting acceptable note. Labels stay inside the evaluator."""
    candidates = [events[key] for key in acceptable]
    candidates.sort(key=lambda e: (count(serialize(e)), e.id))
    return pack(candidates[:1], budget)


def masked_events(case):
    """Only the evaluator knows fixture IDs. Neutral IDs reveal input order alone."""
    return {e["id"]: Event(f"item{i}", e["author"], e["text"], tuple(e["spheres"]))
            for i, e in enumerate(case["events"])}


def restore(result, events):
    if not isinstance(result, Result) or type(result.ids) is not tuple or not strings(list(result.ids)):
        raise ValueError("invalid result shape")
    original = {event.id: key for key, event in events.items()}
    if not set(result.ids) <= original.keys():
        raise ValueError("unknown backend ID")
    return Result(tuple(original[key] for key in result.ids), result.tokens)


def ranking_trace(case, arm, events, ids, budget):
    """Replay built-in ranking outside the timer to distinguish misses from truncation."""
    if arm == "bm25_latest":
        replay = BM25Latest()
        for event in events.values():
            replay.write(event)
        ranked = replay.rank(case["task"])
    elif arm == "naive_full_share":
        ranked = list(events.values())
    elif arm == "oracle":
        ranked = sorted((events[k] for k in case["acceptable"]),
                        key=lambda e: (count(serialize(e)), e.id))[:1]
    elif arm == "no_mem":
        ranked = []
    else:
        return {"ranked": None, "truncated": None}
    expected = restore(pack(ranked, budget), events).ids
    if tuple(ids) != expected:
        raise ValueError("returned IDs disagree with ranking and budget")
    original = {event.id: key for key, event in events.items()}
    order = [original[e.id] for e in ranked]
    return dict(ranked=order, truncated=order[len(ids):])


def totals(observations):
    shares = [o for o in observations if o["kind"] == "share"]
    extra = sum(o["extra"] for o in shares)
    returned = sum(len(o["returned"]) for o in shares)
    return dict(**summarize(observations), total_extra=sum(o["extra"] for o in observations),
                total_tokens=sum(o["tokens"] for o in observations),
                mean_extra_per_share=extra / len(shares),
                share_precision=(returned - extra) / returned if returned else None)


def measure(cases, arm: str, budget: int):
    validate(cases)
    check_budget(budget)
    if arm != "oracle" and arm not in REGISTRY:
        raise ValueError(f"unavailable control {arm}")
    observations = []
    instances = {}
    for case in cases:
        events = masked_events(case)
        if arm == "oracle":
            write_ms = 0.0
            start = time.perf_counter_ns()
            result = oracle(events, case["acceptable"], budget)
        else:
            backend = REGISTRY[arm]()
            if id(backend) in instances:
                raise ValueError("factory reused backend across cases")
            instances[id(backend)] = backend
            backend.reset()
            start = time.perf_counter_ns()
            for event in events.values():
                backend.write(event)
            write_ms = (time.perf_counter_ns() - start) / 1e6
            start = time.perf_counter_ns()
            result = backend.retrieve(case["task"], case["requester"],
                                      tuple(case["spheres"]), budget, "pull")
        ms = (time.perf_counter_ns() - start) / 1e6
        result = restore(result, events)
        obs = observe(case, result, budget, ms)
        context = "".join(serialize(events[key]) for key in result.ids)
        if count(context) != result.tokens:
            raise ValueError("token recount mismatch")
        if arm == "no_mem" and result.ids:
            raise ValueError("NoMem returned notes")
        obs.update(ranking_trace(case, arm, events, result.ids, budget))
        obs.update(write_ms=write_ms, candidates=len(events),
                   first_gold_rank=next((i for i, key in enumerate(result.ids, 1)
                                         if key in case["acceptable"]), None))
        observations.append(obs)
    return totals(observations)


def verify_measurement(row, cases, arm, budget):
    """Rebuild the complete reported score from ordered IDs and the frozen input."""

    observations = row["observations"]
    rebuilt = []
    for case, obs in zip(cases, observations, strict=True):
        events = masked_events(case)
        if not strings(obs["returned"]):
            raise ValueError("expected a list of IDs")
        ids = tuple(obs["returned"])
        if not set(ids) <= events.keys():
            raise ValueError("unknown ID in trace")
        for field in ("ms", "write_ms"):
            value = obs[field]
            if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
                raise ValueError("invalid duration")
        tokens = count("".join(serialize(events[k]) for k in ids))
        checked = observe(case, Result(ids, tokens), budget, obs["ms"])
        ranks = [index for index, key in enumerate(ids, 1) if key in case["acceptable"]]
        checked.update(ranking_trace(case, arm, events, ids, budget))
        checked.update(write_ms=obs["write_ms"], candidates=len(events),
                       first_gold_rank=min(ranks, default=None))
        rebuilt.append(checked)
    return totals(rebuilt)
