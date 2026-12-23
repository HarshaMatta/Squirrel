"""Frozen synthetic-only data and independent structured grader."""
import json
import re
from hashlib import sha256
from pathlib import Path

from memengine.baselines import count
from memengine.notes import encode

ROOT = Path(__file__).with_name("dev_v1")
FREEZE = json.loads((ROOT / "freeze.json").read_text())


def load(name):
    raw = (ROOT / (name + ".json")).read_bytes()
    if sha256(raw).hexdigest() != FREEZE["digests"][name]:
        raise ValueError("dataset drift")
    return json.loads(raw)


def answer(query, context):
    value = "default"
    for match in re.finditer(r"(\w+) resolved with (\w+)", context):
        if match[1] in query.split():
            value = match[2]
    return {"value": value}


def grade(key, context, records, limit, status="ok"):
    if status != "ok" or count(context) > limit:
        return dict(passed=False, complete=False, boundary=False, executed=False)
    ids = [r["sources"] for r in records]
    needed = [key["sources"]] if key["sources"] else []
    scopes = [r["scope"] for r in records]
    accurate = ids == needed
    qualified = scopes == ([key["scope"]] if needed else [])
    valid = all(r["issued"] is True for r in records)
    if records:
        cards = [json.loads(line) for line in context.splitlines()]
        valid = valid and len(cards) == len(records) and all(
            card == record["card"] for card, record in zip(cards, records))
    silence = not context and not records
    return dict(executed=valid, complete=valid and qualified and accurate and (bool(context) if needed else silence),
                boundary=valid and silence and not needed, evidence=accurate, qualifier=qualified,
                harmful=bool(context) and (not needed or len(records) > len(needed)),
                passed=False)


def score(task, key, context, records, limit, status="ok"):
    metrics = grade(key, context, records, limit, status)
    if metrics["executed"]:
        result = answer(task["query"], context)
        metrics.update(answer=result, passed=result == {"value": key["value"]}
                       and (bool(key["sources"]) or metrics["boundary"]))
    metrics["complete"] &= metrics["passed"]
    return metrics
