"""Portable boundary. Engine inputs never contain evaluation labels."""
from dataclasses import dataclass
from typing import Literal, Protocol


@dataclass(frozen=True)
class Event:
    id: str
    author: str
    text: str
    spheres: tuple[str, ...]


@dataclass(frozen=True)
class Result:
    ids: tuple[str, ...] = ()
    tokens: int = 0


class MemoryBackend(Protocol):
    def reset(self) -> None: ...
    def write(self, event: Event) -> list[str]: ...
    def retrieve(self, task: str, requester: str, spheres: tuple[str, ...],
                 token_budget: int = 400, channel: Literal["push", "pull"] = "pull") -> Result: ...
    def read(self, note_id: str) -> Event: ...
    def add_receipt(self, receipt: dict) -> None: ...
    def record_outcome(self, retrieval_id: str, outcome: dict) -> None: ...


class NoMem:
    """Deliberate negative control. No persistent state or IO."""
    def reset(self):
        pass

    def write(self, event):
        return []

    def retrieve(self, task, requester, spheres, token_budget=400, channel="pull"):
        return Result()

    def read(self, note_id):
        raise KeyError(note_id)

    def add_receipt(self, receipt):
        raise NotImplementedError("NoMem has no receipts")

    def record_outcome(self, retrieval_id, outcome):
        raise NotImplementedError("NoMem has no outcomes")
