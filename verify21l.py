"""Read-only verification of every Sprint 21l selection and independent recount."""
import random

from aggregate21l import report
from screen21l import (
    ARMS,
    COHORTS,
    Counter,
    GOALS,
    OUT,
    ROOT,
    SEED,
    check_natural_missing,
    fingerprint,
    fixtures,
    load,
    measure,
    require,
    sha,
)


def verify():
    primary = report()
    require(primary == load(OUT / "report.json"))
    datasets = fixtures()
    require(fingerprint(datasets) == primary["manifest"]["fixtures"])
    for c in datasets["fresh21l"]:
        if c["kind"] == "natural":
            check_natural_missing(c)
    saved = load(OUT / "rows.json")
    counter = Counter()
    rng = random.Random(SEED)
    total_tasks = 0
    total_selections = 0
    for key in COHORTS:
        cases = datasets[key]
        require(len(cases) == len(saved[key]))
        for i, (c, row) in enumerate(zip(cases, saved[key], strict=True)):
            replay = measure(c, counter, rng, idx=i)
            for a in ARMS:
                replay["arms"][a]["ns"] = row["arms"][a]["ns"]
            require(row == replay)
            total_tasks += 1
            total_selections += len(ARMS)
        totals = primary["results"][key]
        for arm in ARMS:
            n = complete = wrong = amb_changed = ctrl_changed = 0
            for r in saved[key]:
                ids = r["arms"][arm]["ids"]
                initial = r["arms"]["initial"]["ids"]
                require(ids[:3] == initial[:3] and len(set(ids)) == len(ids) <= 8)
                require(len(set(ids) - set(initial)) <= 2)
                require(r["arms"][arm]["tokens"] <= 1536)
                if r["kind"] == "ambiguous":
                    amb_changed += int(ids != initial)
                    continue
                if r["kind"] == "control":
                    ctrl_changed += int(ids != initial)
                n += 1
                complete += all(k in ids for k in r["gold"])
                wrong += sum(k not in initial and k not in r["gold"] for k in ids)
            m = totals["arms"][arm]
            require((n, complete, wrong) == (m["n"], m["complete"], m["wrong_added"]))
            if key in ("fresh21l", "fresh21k", "fresh21j"):
                require(amb_changed == primary["ambiguous_changes"][key][arm])
                require(ctrl_changed == primary["control_changes"][key][arm])
    require(total_tasks == 102 and total_selections == 714)
    return dict(
        primary=primary,
        total_tasks=total_tasks,
        total_selections=total_selections,
        verification_hash=sha(ROOT / "verify21l.py"),
    )


if __name__ == "__main__":
    data = verify()
    stored = GOALS / "evidence/sprint21l.json"
    if stored.exists():
        require(data == load(stored))
        print(f"Verified {data['total_selections']} selections across {data['total_tasks']} tasks against evidence/sprint21l.json.")
    else:
        print(f"Verified {data['total_selections']} selections across {data['total_tasks']} tasks (evidence JSON not written yet).")
