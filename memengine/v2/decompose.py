"""Opt-in bounded query decomposition for Squirrel hybrid retrieval (Sprint 21c).

Explicitly opt-in via ``SQUIRREL_HYBRID_DECOMPOSE=1`` or ``Index(decompose=True)``.
Splits a compound question into at most two independent sub-queries ONLY on an
explicit clause boundary (``; ``, `` and which ``, `` and what ``, `` and how ``,
`` and where ``, `` and when ``, `` and who ``) when both sides contain at least
three meaningful words.

Single-clause queries pass through unchanged with zero extra work or embeddings.
"""
from __future__ import annotations

import os
import re

MAX_SUBQUERIES = 2

_SPLIT_PAT = re.compile(
    r"(?:;\s+|\s+and\s+(?=(?:which|what|how|where|when|who)\b))",
    re.IGNORECASE,
)
_STOP = frozenset({
    "the", "a", "an", "is", "are", "was", "were", "of", "to", "in", "for",
    "on", "at", "by", "with", "and", "or", "about", "what", "which", "who",
    "where", "when", "how",
})
_TRUTHY = frozenset({"1", "true", "yes", "on"})


def is_enabled() -> bool:
    """Return True when ``SQUIRREL_HYBRID_DECOMPOSE`` explicitly enables splitting."""
    return os.environ.get("SQUIRREL_HYBRID_DECOMPOSE", "").strip().lower() in _TRUTHY


def _meaningful_words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-zA-Z0-9_-]+", text.casefold()) if w not in _STOP]


def split_query(query: str) -> tuple[str, ...]:
    """Return 1 query (unchanged) or at most 2 independent sub-queries."""
    if not isinstance(query, str) or not query.strip():
        return (query,)
    parts = [p.strip(" ?.") for p in _SPLIT_PAT.split(query.strip(), maxsplit=MAX_SUBQUERIES - 1)]
    if len(parts) != 2:
        return (query,)
    left, right = parts
    if len(_meaningful_words(left)) >= 3 and len(_meaningful_words(right)) >= 3:
        return (left, right)
    return (query,)


def interleave_streams(streams: list[list[str]], *, limit: int) -> list[str]:
    """Round-robin unique merge preserving within-stream order across sub-queries."""
    out: list[str] = []
    seen: set[str] = set()
    iters = [iter(s) for s in streams]
    while len(out) < limit:
        progressed = False
        for it in iters:
            nxt = next((k for k in it if k not in seen), None)
            if nxt is not None:
                seen.add(nxt)
                out.append(nxt)
                progressed = True
                if len(out) >= limit:
                    break
        if not progressed:
            break
    return out
