"""Small-corpus retrieval research controls. Inputs must already be authorized."""
import math
from collections import Counter, defaultdict

from ..baselines import BM25Latest, terms
from ..interface import Event

STRATEGIES = ("lexical", "bm25", "graph", "distributional", "fusion", "rerank", "union")


def ordered(scores, tie_key=None):
    # Preserve deterministic content/corpus order for ties rather than random IDs.
    if tie_key is None:
        return sorted(scores, key=scores.get, reverse=True)
    return sorted(scores, key=lambda k: (-scores[k], tie_key(k)))


def distributional(query, docs):
    """Cosine over sparse word contexts learned only from this request's visible text."""
    contexts = defaultdict(Counter)
    for tokens in docs.values():
        for i, word in enumerate(tokens):
            for other in tokens[max(0, i-3):i+4]:
                if word != other:
                    contexts[word][other] += 1

    def vector(words):
        result = Counter()
        for word in sorted(set(words)):
            result[word] += 1
            counts = contexts.get(word)
            if counts:
                total = counts.total()
                for neighbor, n in counts.most_common(16):
                    result[neighbor] += n / total
        return result

    q = vector(query)
    qnorm = math.hypot(*q.values())
    scores = {}
    for key, words in docs.items():
        vec = vector(words)
        denom = qnorm * math.hypot(*vec.values())
        if denom:
            score = math.fsum(v * q[k] for k, v in vec.items()) / denom
            if score >= 0.15:
                scores[key] = score
    return scores


def rank(query, items, strategy):
    if strategy not in STRATEGIES:
        raise ValueError("unknown ranking strategy")
    words = set(terms(query))
    if not words:
        return {}
    docs = {k: terms(item.searchable) for k, item in items.items()}
    overlap = {k: len(words.intersection(d))/len(words) for k, d in docs.items()}
    lexical = {k: v for k, v in overlap.items() if v >= 0.25}
    if strategy == "lexical":
        return lexical
    if strategy == "graph":
        # V1 pull scoring with one-hop propagation over explicitly declared edges.
        scores = lexical.copy()
        for key, item in items.items():
            for neighbor in item.requires + item.conflicts:
                if neighbor in items and key in lexical:
                    scores.setdefault(neighbor, 0.125)
                if neighbor in lexical:
                    scores.setdefault(key, 0.125)
        return scores
    if strategy == "distributional":
        return distributional(words, docs)
    bm = BM25Latest()
    for key, item in items.items():
        bm.write(Event(id=key, author="source", spheres=(), text=item.searchable))
    ranked = [e.id for e in bm.rank(query)]
    if strategy in ("bm25", "union"):
        return {k: 1/i for i, k in enumerate(ranked, 1)}
    scores = Counter()
    def _tie(k):
        c = items[k].card
        return (c.get("source", ""), c.get("locator", ""), c.get("status", ""), items[k].searchable)
    for candidates in (ordered(lexical, _tie), ranked, ordered(distributional(words, docs), _tie)):
        for i, key in enumerate(candidates, 1):
            scores[key] += 1/(60+i)
    if strategy == "rerank":
        for key in list(scores):
            coverage = overlap[key]
            if coverage < 0.5:
                del scores[key]
                continue
            literal = query.casefold() in items[key].searchable.casefold()
            scores[key] += coverage + int(literal)
    return dict(scores)
