"""Explicit synthetic reviewer decisions. Never called by the writer."""
from dataclasses import replace
from hashlib import sha256

from memengine.notes import Edge, encode
from .intelligence_cases import load

REV = "dev-v1"


def refs(turns):
    h = sha256()
    result = []
    for t in turns:
        h.update(encode(t).encode())
        result.append(f"{h.hexdigest()}#{t['turn']}")
    return result


def review(turns, notes, prefer, suggestions=()):
    # Fixed reviewer annotations for the development scripts only.
    if turns not in load("history"):
        raise ValueError("no synthetic review for this history")
    sources = refs(turns)
    n = len(turns)
    approved = {}
    for start, end in [(5, n-4), (n-2, n)]:
        scope = tuple(turns[end-2]["text"].split()[3:])
        approved[(sources[start-1], sources[end-2], sources[end-1])] = (
            turns[start-1]["text"], scope, turns[start-1]["speaker"])
    for i in [3, *range(8, n-5, 2)]:
        approved[(sources[i-1], sources[5 if i == 3 else i])] = (turns[i-1]["text"], (), "A")
    accepted = {}
    plan = []
    for note in notes:
        if (approved.get(note.sources) == (note.body, note.conditions, note.author)
                and note.summary == note.body.split()[0] and not note.edges
                and note.kind == "Fix" and not note.derived_from and not note.spheres):
            predecessor = accepted.get(sources[4])
            proposed = predecessor and any(
                row["source"] == note.id and row["relation"] == "IMPROVES_ON"
                and row["target"] == predecessor.id for row in suggestions)
            if (prefer or proposed) and note.sources[0] == sources[n-3] and predecessor:
                prev = accepted[sources[4]].id
                note = replace(note, edges=(Edge("IMPROVES_ON", prev),), derived_from=(prev,))
            accepted[note.sources[0]] = note
        plan.append(note)
    return plan, list(accepted.values())


def issue(vault, approved, *, previous=None):
    states = vault.statuses(REV)
    for note in approved:
        if (states[note.id] == "VERIFIED" and vault.read(note.id) == note
                and previous and previous.get(note.id) == note.digest()):
            continue
        if states[note.id] != "PROPOSED":
            raise ValueError("conflicting evidence")
        vault.receipt(note.id, REV, "synthetic reviewer v1", 0, expected_digest=note.digest())
    return {note.id: note.digest() for note in approved}
