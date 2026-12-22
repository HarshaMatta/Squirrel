"""Tier 1 plumbing smoke test. Run from the project root."""
import argparse
import hashlib
import os
import json
import math
import platform
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

if os.name == "posix":
    import fcntl

from memengine.interface import Event, NoMem, Result

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "schemas/scoreboard.json"
FIXTURES = Path(__file__).parent / "fixtures/smoke.json"
OUTPUT = Path("results/experiments.jsonl")


def strings(items):
    return isinstance(items, list) and all(isinstance(x, str) and x.strip() for x in items)


def clean_id(value):
    return isinstance(value, str) and bool(value) and value == value.strip()


def validate(cases):
    if not isinstance(cases, list) or not cases:
        raise ValueError("expected nonempty array")
    seen = set()
    for case in cases:
        if not isinstance(case, dict) or set(case) != {
            "id", "events", "requester", "spheres", "task", "kind", "acceptable"
        }:
            raise ValueError("bad case keys")
        if (not clean_id(case["id"]) or not strings([case["requester"], case["task"]])
                or case["id"] in seen):
            raise ValueError("empty field or duplicate case")
        seen.add(case["id"])
        if not strings(case["spheres"]) or not isinstance(case["events"], list) or not case["events"]:
            raise ValueError("bad spheres or missing events")
        ids = set()
        for e in case["events"]:
            if not isinstance(e, dict) or set(e) != {"id", "author", "spheres", "text"}:
                raise ValueError("bad event keys")
            if (not clean_id(e["id"]) or not strings([e["author"], e["text"]])
                    or not strings(e["spheres"])):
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
    if type(n) is not int or type(hits) is not int or not 0 <= hits <= n or n == 0:
        raise ValueError("invalid counts")
    z = 1.959964
    p = hits / n
    d = 1 + z*z/n
    center = (p + z*z/(2*n))/d
    radius = z * math.sqrt((p*(1-p) + z*z/(4*n))/n)/d
    return dict(hits=hits, n=n, rate=p, wilson95=[max(0, center-radius), min(1, center+radius)])


def evaluate(cases, backend, budget=400):
    """Legacy instance API for test doubles. Experiments use eval.controls.measure."""
    validate(cases)
    if type(budget) is not int or budget < 0:
        raise ValueError("invalid budget")
    observations = []
    for c in cases:
        backend.reset()
        for e in c["events"]:
            backend.write(Event(e["id"], e["author"], e["text"], tuple(e["spheres"])))
        start = time.perf_counter_ns()
        r = backend.retrieve(c["task"], c["requester"], tuple(c["spheres"]), budget, "pull")
        ms = (time.perf_counter_ns() - start) / 1e6
        observations.append(observe(c, r, budget, ms))
    return summarize(observations)


def observe(c, r, budget, ms):
    if not isinstance(r, Result) or type(r.ids) is not tuple or not strings(list(r.ids)):
        raise ValueError("invalid result shape")
    ids = set(r.ids)
    if len(ids) != len(r.ids) or not ids <= {e["id"] for e in c["events"]}:
        raise ValueError("invalid retrieved ids")
    if type(r.tokens) is not int or not 0 <= r.tokens <= budget or bool(ids) != bool(r.tokens):
        raise ValueError("invalid token accounting")
    gold = set(c["acceptable"])
    hit = bool(ids & gold) if gold else not ids
    return dict(id=c["id"], kind=c["kind"], returned=list(r.ids), hit=hit,
                extra=len(ids-gold), tokens=r.tokens, ms=ms)


def summarize(observations):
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
    if not (ROOT / ".git").exists():
        return None, None
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()
    if not git("rev-list", "--all", "--max-count=1"):
        return None, True
    return git("rev-parse", "HEAD"), bool(git("status", "--porcelain"))


def code_digest(root=ROOT):
    digest = hashlib.sha256()
    paths = list((root / "schemas").glob("*.json"))
    for package in ("eval", "memengine"):
        paths.extend((root / package).rglob("*.py"))
    for path in sorted(paths):
        digest.update(path.relative_to(root).as_posix().encode() + b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def unique_object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON key")
    return obj


def decode(raw):
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)


def check(value, spec, defs, path="row"):
    """Only the keywords used by the bundled scoreboard schema."""
    if "$ref" in spec:
        return check(value, defs[spec["$ref"].split("/")[-1]], defs, path)
    if "const" in spec:
        expected = spec["const"]
        if type(value) is not type(expected) or value != expected:
            raise ValueError(path)
        return
    types = {"integer": (int,), "string": (str,), "boolean": (bool,),
             "array": (list,), "object": (dict,), "number": (int, float), "null": (type(None),)}
    allowed = spec["type"]
    if isinstance(allowed, str):
        allowed = [allowed]
    if not any(type(value) in types[t] for t in allowed):
        raise ValueError(path)
    if isinstance(value, dict):
        if set(value) != set(spec["required"]):
            raise ValueError(f"{path}: missing or unexpected keys")
        for name, child in value.items():
            check(child, spec["properties"][name], defs, f"{path}.{name}")
    elif isinstance(value, list):
        if not spec.get("minItems", 0) <= len(value) <= spec.get("maxItems", math.inf):
            raise ValueError(path)
        for i, item in enumerate(value):
            check(item, spec["items"], defs, f"{path}[{i}]")
    elif isinstance(value, str) and not re.search(spec.get("pattern", ""), value):
        raise ValueError(path)
    elif type(value) in (float, int):
        if not math.isfinite(value) or value < spec.get("minimum", 0):
            raise ValueError(path)


def validate_row(row, schema, cases, fixture_hash, *, history=False):
    # Read v1 in place with its original field set. Never emit or upgrade it.
    if history and isinstance(row, dict) and row.get("version") == 1:
        required = [k for k in schema["required"] if k not in ("command", "code_sha256")]
        schema = dict(schema, required=required,
                      properties=dict(schema["properties"], version={"const": 1}))
    check(row, schema, schema["$defs"])
    if row["version"] == 2 and row["command"] != ["eval.runner.run"]:
        command = row["command"]
        if "-m" not in command or command.index("-m") == 0:
            raise ValueError("missing module command")
        args = command[command.index("-m") + 1:]
        if not args or args[0] != "eval.runner":
            raise ValueError("wrong module")
        values = [piece for arg in args[1:] for piece in arg.split("=", 1)]
        if len(values) != 6 or dict(zip(values[::2], values[1::2])) != {
                "--backend": "no_mem", "--tier": "1", "--mode": "fast"}:
            raise ValueError("command disagrees with configuration")
    stamp = datetime.fromisoformat(row["utc"])
    if (stamp.tzinfo != timezone.utc or (row["commit"] is None and row["dirty"] is False)
            or (row["commit"] and row["dirty"] is None)):
        raise ValueError("invalid provenance")
    if row["fixture_sha256"] != fixture_hash:
        raise ValueError("different fixture, use a separate scoreboard")
    # NoMem can only abstain. Reconstruct expected outcomes independently of evaluate.
    observations = row["observations"]
    for case, obs in zip(cases, observations, strict=True):
        if (obs["id"], obs["kind"], obs["hit"]) != (
                case["id"], case["kind"], case["kind"] == "isolate"):
            raise ValueError("observation disagrees with fixture")
    for key, expected in summarize(observations).items():
        if row[key] != expected:
            raise ValueError(f"inconsistent {key}")


def run(output=OUTPUT, *, command=None):
    raw = FIXTURES.read_bytes()
    cases = decode(raw)
    fixture_hash = hashlib.sha256(raw).hexdigest()
    schema = decode(SCHEMA.read_bytes())
    metrics = evaluate(cases, NoMem(), budget=400)
    sha, dirty = revision()
    row = dict(version=2, utc=datetime.now(timezone.utc).isoformat(), commit=sha, dirty=dirty,
               python=platform.python_version(), models=[], backend="no_mem", tier=1,
               mode="fast", split="smoke", approved=False, budget=400, channel="pull",
               fixture_sha256=fixture_hash, command=["eval.runner.run"] if command is None else command,
               code_sha256=code_digest(), **metrics)
    validate_row(row, schema, cases, fixture_hash)
    line = json.dumps(row, allow_nan=False).encode() + b"\n"
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("a+b") as stream:
        if os.name == "posix":
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
        stream.seek(0)
        for n, previous in enumerate(stream, 1):
            try:
                if not previous.endswith(b"\n"):
                    raise ValueError("missing newline")
                validate_row(decode(previous), schema, cases, fixture_hash, history=True)
            except ValueError as error:
                raise ValueError(f"{output} line {n}: {error}") from error
        if stream.write(line) != len(line):
            raise OSError("short scoreboard write")
        stream.flush()
        os.fsync(stream.fileno())
    return row


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name, value in [("backend", "no_mem"), ("tier", "1"), ("mode", "fast")]:
        parser.add_argument("--" + name, choices=[value], required=True)
    parser.parse_args()
    print(json.dumps(run(command=sys.orig_argv), indent=2))
