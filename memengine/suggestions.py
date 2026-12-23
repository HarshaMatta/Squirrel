"""Advisory only. No graph mutations or receipt writes."""
import re

CUES = {
    "DEPENDS_ON": "depends on",
    "IMPROVES_ON": "improves on",
    "SUPERSEDES": "replaces",
    "ALTERNATIVE_TO": "alternative to",
    "CONTRADICTS": "contradicts",
}


def suggest(source, earlier, *, lexical=False, concepts=None):
    """Inputs are chronological (id, text) pairs in one review session."""
    sid, line = source
    lower = line.lower()
    hits = [(kind, m) for kind, cue in CUES.items()
            for m in re.finditer(r"\b" + cue + r"\b", lower)]
    plan = dict(source=sid, target=None, relation=None, alternatives=[], span=line)
    if len(hits) != 1 or not earlier:
        return dict(plan, reason="missing or competing cues")
    kind, match = hits[0]
    if not lexical and re.search(r"\b(no|not|never|hardly|might|may|unless|if|cannot)\b|n't|[?\"“”]", lower):
        return dict(plan, reason="uncertain polarity")
    def features(raw):
        words = set(re.findall(r"[\w-]+", raw.lower()))
        return words | {f"concept:{c}" for c, terms in (concepts or {}).items() if words.intersection(terms)}
    target = features(lower[match.end():])
    ranked = []
    for i, (key, body) in enumerate(earlier):
        common = sorted(target & features(body))
        ranked.append(dict(id=key, score=i+1 if lexical else len(common), support=common, span=body))
    ranked.sort(key=lambda r: (-r["score"], r["id"]))
    plan.update(alternatives=ranked, cue=match.span(), candidate=kind)
    if not ranked[0]["score"] or len(ranked)>1 and ranked[0]["score"] == ranked[1]["score"]:
        return dict(plan, reason="ambiguous antecedent")
    return dict(plan, target=ranked[0]["id"], relation=kind, reason="review required")


def narrower(source, earlier):
    """Possible preference only. A narrower scope alone cannot prove improvement."""
    options = []
    for note in earlier:
        if (note.kind == source.kind == "Fix" and note.summary == source.summary
                and note.author != source.author and note.body != source.body
                and set(note.conditions) < set(source.conditions)):
            options.append(dict(id=note.id, span=note.body, scope=note.conditions,
                                sources=note.sources))
    unique = len(options) == 1
    return dict(source=source.id, span=source.body, sources=source.sources,
                alternatives=options, target=options[0]["id"] if unique else None,
                relation="IMPROVES_ON" if unique else None,
                reason="review strict extension" if unique else "no unique extension")
