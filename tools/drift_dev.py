"""Read only stored development deliveries. Never execute the historical runner."""
import json
from collections import Counter
from contextlib import closing
from pathlib import Path
import sqlite3

ROOT = Path.home() / "SquirrelLab10_1"
ARMS = ("lexical", "graph", "bm25", "union", "rerank")
DEV = "id GLOB '[0-7]-*-[0-5]' AND length(id)-length(replace(id,'-',''))=2"


def read(stage):
    uri = (ROOT / stage / "run.sqlite").as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        rows = {i: json.loads(data) for i, data in db.execute(
            "SELECT id,data FROM contexts WHERE " + DEV)}
        scores = {(i, arm): value for i, arm, value in db.execute(
            "SELECT id,arm,json_extract(data,'$.grounded') FROM answers WHERE " + DEV)}
    if len(rows) != 576 or not all(0 <= int(i.split("-")[2]) < 6 for i in rows):
        raise ValueError("unexpected development split")
    return rows, scores


def payload(row, arm):
    meta = row["meta"].get(arm, {})
    return row["arms"][arm], {k:v for k,v in meta.items() if k != "ms"}


def main():
    before, old = read("before")
    after, new = read("after")
    if before.keys() != after.keys() or any(
            before[i]["arms"]["history"] != after[i]["arms"]["history"] for i in before):
        raise ValueError("unmatched histories")
    for arm in ARMS:
        summary = Counter()
        for key in before:
            x, y = payload(before[key], arm), payload(after[key], arm)
            change = ("identical" if x == y else "metadata" if x[0] == y[0] else
                      "order" if sorted(x[0]) == sorted(y[0]) else "membership")
            delta = new[key, arm] - old[key, arm]
            summary[change] += 1
            if delta:
                summary["wins" if delta > 0 else "losses"] += 1
                summary["flips_with_"+change] += 1
            if arm == "union" and x != y:
                if before[key]["arms"]["bm25"][:4] != after[key]["arms"]["bm25"][:4]:
                    summary["changed_bm25_prefix"] += 1
        print(arm, json.dumps(summary, sort_keys=True))
    for group in (True, False):
        ids = [i for i in before if (i.split("-")[1] in {"paraphrase", "mixed"}) == group]
        print("paraphrase/mixed" if group else "remaining", len(ids),
              "grounded before/after", *(sum(s[i, "rerank"] for i in ids) for s in (old, new)))


if __name__ == "__main__":
    main()
