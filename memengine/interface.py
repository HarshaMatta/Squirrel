"""Portable boundary. Engine inputs never contain evaluation labels."""
from dataclasses import dataclass
from typing import Literal, Protocol

Channel = Literal["push", "pull"]


def check_budget(budget: int) -> None:
    if type(budget) is not int or budget < 0:
        raise ValueError("invalid budget")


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
                 token_budget: int = 400, channel: Channel = "pull") -> Result: ...
    def read(self, note_id: str) -> Event: ...
    def add_receipt(self, receipt: dict) -> None: ...
    def record_outcome(self, retrieval_id: str, outcome: dict) -> None: ...


class NoMem:
    """Deliberate negative control. No persistent state or IO."""
    def reset(self) -> None:
        pass

    def write(self, event: Event) -> list[str]:
        return []

    def retrieve(self, task: str, requester: str, spheres: tuple[str, ...],
                 token_budget: int = 400, channel: Channel = "pull") -> Result:
        check_budget(token_budget)
        if channel not in ("push", "pull"):
            raise ValueError("invalid channel")
        return Result()

    def read(self, note_id: str) -> Event:
        raise KeyError(note_id)

    def add_receipt(self, receipt: dict) -> None:
        raise NotImplementedError("NoMem has no receipts")

    def record_outcome(self, retrieval_id: str, outcome: dict) -> None:
        raise NotImplementedError("NoMem has no outcomes")
