"""Evaluator-only controls and independently checked, case-local retrieval."""
import time

from memengine.baselines import REGISTRY, check_budget, count, pack, serialize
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


def measure(cases, arm: str, budget: int):
    validate(cases)
    check_budget(budget)
    if arm != "oracle" and arm not in REGISTRY:
        raise ValueError(f"unavailable control {arm}")
    observations = []
    instances = {}
    for case in cases:
        events = {e["id"]: Event(e["id"], e["author"], e["text"], tuple(e["spheres"]))
                  for e in case["events"]}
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
        obs = observe(case, result, budget, ms)
        context = "".join(serialize(events[key]) for key in result.ids)
        if count(context) != result.tokens:
            raise ValueError("token recount mismatch")
        if arm == "no_mem" and result.ids:
            raise ValueError("NoMem returned notes")
        obs.update(write_ms=write_ms, candidates=len(events),
                   first_gold_rank=next((i for i, key in enumerate(result.ids, 1)
                                         if key in case["acceptable"]), None))
        observations.append(obs)
    row = summarize(observations)
    row["total_extra"] = sum(obs["extra"] for obs in observations)
    row["total_tokens"] = sum(obs["tokens"] for obs in observations)
    return row


def verify_measurement(row, cases, arm, budget):
    """Rebuild the complete reported score from ordered IDs and the frozen input."""
    import math

    observations = row["observations"]
    rebuilt = []
    for case, obs in zip(cases, observations, strict=True):
        events = {e["id"]: Event(e["id"], e["author"], e["text"], tuple(e["spheres"]))
                  for e in case["events"]}
        if not strings(obs["returned"]):
            raise ValueError("expected a list of IDs")
        ids = tuple(obs["returned"])
        if not set(ids) <= events.keys():
            raise ValueError("unknown ID in trace")
        if arm == "no_mem" and ids:
            raise ValueError("NoMem must abstain")
        if arm == "oracle" and ids != oracle(events, case["acceptable"], budget).ids:
            raise ValueError("invalid oracle result")
        for field in ("ms", "write_ms"):
            value = obs[field]
            if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
                raise ValueError("invalid duration")
        tokens = count("".join(serialize(events[k]) for k in ids))
        checked = observe(case, Result(ids, tokens), budget, obs["ms"])
        ranks = [index for index, key in enumerate(ids, 1) if key in case["acceptable"]]
        checked.update(write_ms=obs["write_ms"], candidates=len(events),
                       first_gold_rank=min(ranks, default=None))
        rebuilt.append(checked)
    return dict(**summarize(rebuilt), total_extra=sum(o["extra"] for o in rebuilt),
                total_tokens=sum(o["tokens"] for o in rebuilt))
