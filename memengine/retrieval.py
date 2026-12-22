"""Deterministic, explainable retrieval over verified local notes."""
import math

from .baselines import count, terms
from .interface import check_budget
from .graph import Graph
from .notes import encode, text
from .vault import Vault


def search(vault: Vault, task: str, revision: str, *, conditions=(), spheres=(),
           budget: int = 400, channel: str = "pull", threshold: float | None = None,
           hops: int = 0, disabled=(), limit=None, width=None) -> dict:
    check_budget(budget)
    if channel not in {"push", "pull"}:
        raise ValueError("unknown channel")
    if threshold is None:
        threshold = 0.6 if channel == "push" else 0.25
    if type(threshold) not in (int, float) or not math.isfinite(threshold) or not 0 <= threshold <= 1:
        raise ValueError("invalid threshold")
    query = set(terms(text(task)))
    graph = Graph(vault.notes())
    states = vault.statuses(text(revision), notes=graph.notes)
    active = graph.active(states, set(conditions))
    scores = {}
    for key in sorted(active):
        note = graph.notes[key]
        matches = query & set(terms(note.summary + " " + note.body))
        score = len(matches) / max(1, len(query))
        if spheres and note.spheres and not set(spheres).intersection(note.spheres):
            score *= 0.9
        scores[key] = score
    seeds = {key for key, score in scores.items() if score > 0 and score >= threshold}
    distances = graph.traverse(seeds, hops, disabled, limit, width=width,
                               scores=scores, allowed=active)
    ranks = {key: max(scores[key], 0.5 ** depth * threshold)
             for key, depth in distances.items() if key in active}
    # A graph neighbor cannot override the relevance gate on push.
    ranked = sorted(ranks, key=lambda k: (-ranks[k], k))
    cards, context, skipped = [], "", {}
    seen = set()
    for key in ranked:
        if key in seen:
            continue
        if channel == "push" and key not in seeds:
            skipped[key] = "below threshold"
            continue
        group = graph.conflict_group(key, active)
        seen.update(group)
        batch = []
        for member in group:
            note = graph.notes[member]
            card = dict(id=member, summary=note.summary, conditions=list(note.conditions),
                        status="VERIFIED", conflict=len(group) > 1)
            if channel == "pull":
                card["body"] = note.body
            batch.append(card)
        candidate = context + "".join(encode(c) + "\n" for c in batch)
        if len(cards) + len(batch) > 3 or count(candidate) > budget:
            skipped[key] = "group exceeds cap"
            continue
        cards.extend(batch)
        context = candidate
    return dict(cards=cards, context=context, tokens=count(context), channel=channel,
                threshold=threshold, scores=scores, hops=distances, skipped=skipped,
                inactive=sorted(set(states) - active))
