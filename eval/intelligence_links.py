"""Fixed-claim linker ablation. Research dictionary from 51bff26, evaluation only."""
import json
from collections import Counter

from memengine.suggestions import suggest
from .intelligence_cases import ROOT, load
from .intelligence_run import write

PROBES = {
    "depends on": "DEPENDS_ON",
    "improves on": "IMPROVES_ON",
    "replaces": "SUPERSEDES",
    "alternative to": "ALTERNATIVE_TO",
    "contradicts": "CONTRADICTS",
}


def probes():
    for cue, kind in PROBES.items():
        a, b = ("a", "blue weft"), ("b", "red warp")
        line = "green cloth " + cue + " blue weft"
        for earlier, msg, wanted in [
            ([a, b], line, "a"), ([b, a], line, "a"),
            ([a, ("c", "blue weft")], line, None),
            ([a], "it is not true that " + line, None),
            ([a, *[(str(i), "wax") for i in range(52)]], line, "a"),
            ([("a","spreadsheet"), b], "cloth "+cue+" csv", "a"),
        ]:
            yield earlier, ("new", msg), kind, wanted


def run():
    concepts = json.loads((ROOT/"mi05_concepts.json").read_text())
    report = {}
    for arm in ("none", "lexical", "multi", "concepts", "gold"):
        counts = {k:Counter(tp=0, fp=0, fn=0, wrong_pair=0, wrong_type=0,
                            unsafe_suppression=0, missing_prerequisite=0) for k in PROBES.values()}
        for earlier, source, kind, wanted in probes():
            if arm in ("gold", "none"):
                target = wanted if arm == "gold" else None
                relation = kind if target else None
            else:
                plan = suggest(source, earlier, lexical=arm=="lexical",
                               concepts=concepts if arm=="concepts" else None)
                target, relation = plan["target"], plan["relation"]
            correct = target == wanted and kind == relation
            if wanted:
                counts[kind]["tp" if correct else "fn"] += 1
                counts[kind]["missing_prerequisite"] += int(not correct and kind=="DEPENDS_ON")
            if target and not correct:
                c = counts[relation]
                c["fp"] += 1
                c["wrong_pair" if target != wanted else "wrong_type"] += 1
                c["unsafe_suppression"] += int(relation in ("SUPERSEDES","IMPROVES_ON"))
        report[arm] = counts
    raw = Counter()
    for history in load("history"):
        notes, _ = write(history,"structured")
        earlier = []
        for n in notes:
            plan = suggest((n.id,n.body), earlier)
            raw[plan["reason"]] += 1
            earlier.append((n.id,n.body))
    report["raw"] = raw
    return report


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
