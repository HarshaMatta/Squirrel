"""Audit offline, normalized task outcomes from a future benchmark adapter.

This consumes explicit pass/fail checks only. It never executes evaluator code.
"""
import argparse
import hashlib
import json
from collections import defaultdict
from pathlib import Path

from .runner import decode, strings


def paired(data):
    required = {"benchmark", "revision", "evaluator", "license", "arm", "tasks"}
    if (not isinstance(data, dict) or set(data) != required
            or not strings([data[k] for k in required - {"tasks"}])
            or not isinstance(data["tasks"], list) or not data["tasks"]):
        raise ValueError("incomplete benchmark provenance or tasks")
    groups = defaultdict(list)
    seen = set()
    for task in data["tasks"]:
        fields = {"id", "competency", "no_memory", "memory", "unavailable"}
        if (not isinstance(task, dict) or set(task) != fields
                or not strings([task["id"], task["competency"]]) or task["id"] in seen):
            raise ValueError("invalid or duplicate task")
        seen.add(task["id"])
        before, after = task["no_memory"], task["memory"]
        if task["unavailable"] is not None:
            if not strings([task["unavailable"]]) or before is not None or after is not None:
                raise ValueError("unavailable tasks require a reason and no scores")
        elif type(before) is not bool or type(after) is not bool:
            raise ValueError("missing or nonboolean paired outcome")
        groups[task["competency"]].append(task)
    results = {}
    for group, tasks in sorted(groups.items()):
        valid = [t for t in tasks if t["unavailable"] is None]
        baseline = sum(t["no_memory"] for t in valid)
        successes = sum(t["memory"] for t in valid)
        losses = [t["id"] for t in valid if t["no_memory"] and not t["memory"]]
        gains = [t["id"] for t in valid if not t["no_memory"] and t["memory"]]
        results[group] = dict(
            listed=len(tasks), evaluated=len(valid), no_memory_passes=baseline,
            memory_passes=successes, gained=gains, lost=losses,
            silent_regression_rate=len(losses) / baseline if baseline else None,
            unavailable={t["id"]: t["unavailable"] for t in tasks if t["unavailable"] is not None})
    return dict(provenance={k: data[k] for k in sorted(required - {"tasks"})},
                competencies=results, approved=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    raw = parser.parse_args().input.read_bytes()
    print(json.dumps(dict(input_sha256=hashlib.sha256(raw).hexdigest(), **paired(decode(raw))),
                     indent=2, allow_nan=False))
