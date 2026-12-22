"""Offline pull controls. Input order is oldest to newest."""
import json
import math
import re
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from typing import Protocol

from .interface import Event, MemoryBackend, NoMem, Result

TOKENIZER = "squirel_offline_tok_v1"
SERIALIZER = "event-json-array-v1"
TOKEN = re.compile(r"[A-Za-z]+|[0-9]+|[^A-Za-z0-9\s]")


def count(text: str) -> int:
    """Offline proxy shared with research. Long words and numbers cost multiple units."""
    units = 0
    for match in TOKEN.finditer(text):
        size = match.end() - match.start()
        if match[0].isdigit():
            units += (size + 2) // 3
        elif size > 6:
            units += (size + 4) // 5
        else:
            units += 1
    return units


def serialize(event: Event) -> str:
    """One self-contained JSON line, including provenance and conditions in text."""
    return json.dumps(
        [event.id, event.author, event.spheres, event.text],
        separators=(",", ":"), ensure_ascii=False,
    ) + "\n"


def check_budget(budget: int) -> None:
    if type(budget) is not int or budget < 0:
        raise ValueError("invalid budget")


def pack(ranked: Iterable[Event], budget: int) -> Result:
    """Take a whole-note prefix. Never split a condition or skip a higher rank."""
    check_budget(budget)
    ids = []
    used = 0
    for event in ranked:
        cost = count(serialize(event))
        if used + cost > budget:
            break
        ids.append(event.id)
        used += cost
    return Result(tuple(ids), used)


class NaiveFullShare(NoMem):
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.events: dict[str, Event] = {}

    def write(self, event: Event) -> list[str]:
        if event.id in self.events:
            raise ValueError("duplicate event")
        self.events[event.id] = event
        return [event.id]

    def read(self, note_id: str) -> Event:
        return self.events[note_id]

    def rank(self, task: str) -> list[Event]:
        return list(self.events.values())

    def retrieve(self, task: str, requester: str, spheres: tuple[str, ...],
                 token_budget: int = 400, channel: str = "pull") -> Result:
        if channel != "pull":
            raise ValueError("only pull is supported")
        return pack(self.rank(task), token_budget)


def terms(text: str) -> list[str]:
    return re.findall(r"\w+", text.casefold())


class BM25Latest(NaiveFullShare):
    """Positive RSJ IDF, unique query terms, text only. Zero scores abstain."""
    k1 = 1.2
    b = 0.75

    def rank(self, task: str) -> list[Event]:
        query = sorted(set(terms(task)))
        docs = [(event, Counter(terms(event.text))) for event in self.events.values()]
        n = len(docs)
        if not n or not query:
            return []
        avg = sum(freq.total() for _, freq in docs) / n
        if not avg:
            return []
        df: Counter[str] = Counter()
        for _, freq in docs:
            df.update(freq.keys())
        scores = []
        for index, (event, freq) in enumerate(docs):
            norm = self.k1 * (1 - self.b + self.b * freq.total() / avg)
            score = math.fsum(
                math.log1p((n - df[t] + 0.5) / (df[t] + 0.5))
                * freq[t] * (self.k1 + 1) / (freq[t] + norm)
                for t in query if freq[t]
            )
            if score > 0:
                scores.append((-score, -index, event.id, event))
        return [entry[-1] for entry in sorted(scores)]


class HybridRerank(Protocol):
    """Future adapter stages. A runtime implementation also satisfies MemoryBackend."""
    def semantic_candidates(self, task: str, limit: int) -> Sequence[str]: ...
    def fuse(self, lexical: Sequence[str], semantic: Sequence[str]) -> Sequence[str]: ...
    def filter_superseded(self, ids: Sequence[str]) -> Sequence[str]: ...
    def rerank(self, task: str, candidates: Sequence[Event]) -> Sequence[tuple[str, float]]: ...


Factory = Callable[[], MemoryBackend]
REGISTRY: dict[str, Factory] = {
    "no_mem": NoMem, "naive_full_share": NaiveFullShare, "bm25_latest": BM25Latest,
}


def register(name: str, factory: Factory) -> None:
    if (not re.fullmatch("[a-z][a-z0-9_]*", name) or not callable(factory)
            or name in REGISTRY or name in {"oracle", "human_handoff", "hybrid_rerank"}):
        raise ValueError("invalid or reserved backend")
    REGISTRY[name] = factory
