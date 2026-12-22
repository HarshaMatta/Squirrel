"""Tier 1 plumbing smoke test. Run from the project root."""
import argparse
import hashlib
import json
import math
import platform
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

from memengine.interface import Event, NoMem

FIXTURES = Path(__file__).parent / "fixtures/smoke.json"
OUTPUT = Path("results/experiments.jsonl")


def strings(items):
    return isinstance(items, list) and all(isinstance(x, str) and x.strip() for x in items)


def validate(cases):
    if not isinstance(cases, list) or not cases:
        raise ValueError("expected nonempty array")
    seen = set()
    for case in cases:
        if not isinstance(case, dict) or set(case) != {
            "id", "events", "requester", "spheres", "task", "kind", "acceptable"
        }:
            raise ValueError("bad case keys")
        if not strings([case["id"], case["requester"], case["task"]]) or case["id"] in seen:
            raise ValueError("empty field or duplicate case")
        seen.add(case["id"])
        if not strings(case["spheres"]) or not isinstance(case["events"], list) or not case["events"]:
            raise ValueError("bad spheres or missing events")
        ids = set()
        for e in case["events"]:
            if not isinstance(e, dict) or set(e) != {"id", "author", "spheres", "text"}:
                raise ValueError("bad event keys")
            if not strings([e["id"], e["author"], e["text"]]) or not strings(e["spheres"]):
                raise ValueError("invalid event")
            if e["id"] in ids:
                raise ValueError("duplicate event")
            ids.add(e["id"])
        gold = case["acceptable"]
        if not strings(gold) or not set(gold) <= ids or len(set(gold)) != len(gold):
            raise ValueError("invalid gold ids")
        if case["kind"] != ("share" if gold else "isolate"):
            raise ValueError("label mismatch")
    if {c["kind"] for c in cases} != {"share", "isolate"}:
        raise ValueError("need both kinds")


def rate(hits, n):
    # Two-sided 95% Wilson score interval, descriptive for synthetic smoke cases.
    z = 1.959964
    p = hits / n
    d = 1 + z*z/n
    center = (p + z*z/(2*n))/d
    radius = z * math.sqrt((p*(1-p) + z*z/(4*n))/n)/d
    return dict(hits=hits, n=n, rate=p, wilson95=[max(0, center-radius), min(1, center+radius)])


def evaluate(cases, backend, budget=400):
    validate(cases)
    observations = []
    for c in cases:
        backend.reset()
        for e in c["events"]:
            backend.write(Event(e["id"], e["author"], e["text"], tuple(e["spheres"])))
        start = time.perf_counter_ns()
        r = backend.retrieve(c["task"], c["requester"], tuple(c["spheres"]), budget, "pull")
        ms = (time.perf_counter_ns() - start) / 1e6
        ids = set(r.ids)
        if len(ids) != len(r.ids) or not ids <= {e["id"] for e in c["events"]}:
            raise ValueError("invalid retrieved ids")
        if type(r.tokens) is not int or not 0 <= r.tokens <= budget or bool(ids) != bool(r.tokens):
            raise ValueError("invalid token accounting")
        gold = set(c["acceptable"])
        hit = bool(ids & gold) if gold else not ids
        observations.append(dict(id=c["id"], kind=c["kind"], returned=r.ids, hit=hit,
                                 extra=len(ids-gold), tokens=r.tokens, ms=ms))

    def score(kind):
        group = [o for o in observations if o["kind"] == kind]
        return rate(sum(o["hit"] for o in group), len(group))

    recall = score("share")
    times = sorted(o["ms"] for o in observations)
    tokens = sum(o["tokens"] for o in observations)
    return dict(share_recall=recall, boundary_preservation=score("isolate"),
                p95_ms=times[math.ceil(len(times)*0.95)-1],
                tokens_per_hit=tokens/recall["hits"] if recall["hits"] else None,
                observations=observations)


def revision():
    if not Path(".git").exists():
        return None, None
    def git(*args):
        return subprocess.check_output(["git", *args], text=True).strip()
    if not git("rev-list", "--all", "--max-count=1"):
        return None, True
    return git("rev-parse", "HEAD"), bool(git("status", "--porcelain"))


def run(output=OUTPUT):
    raw = FIXTURES.read_bytes()
    metrics = evaluate(json.loads(raw), NoMem())
    sha, dirty = revision()
    row = dict(version=1, utc=datetime.now(timezone.utc).isoformat(), commit=sha, dirty=dirty,
               python=platform.python_version(), models=[], backend="no_mem", tier=1,
               mode="fast", split="smoke", approved=False, budget=400, channel="pull",
               fixture_sha256=hashlib.sha256(raw).hexdigest(), **metrics)
    line = json.dumps(row, allow_nan=False)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("a", encoding="utf-8") as stream:
        stream.write(line + "\n")
    return row


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name, value in [("backend", "no_mem"), ("tier", "1"), ("mode", "fast")]:
        parser.add_argument("--" + name, choices=[value], required=True)
    parser.parse_args()
    print(json.dumps(run(), indent=2))
