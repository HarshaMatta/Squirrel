"""Typed note graph. Truth constraints apply even when traversal is ablated."""
from collections import deque
from collections.abc import Iterable

from .notes import Note, RELATIONS

EVOLUTION = {"SUPERSEDES", "IMPROVES_ON"}
LINKS = RELATIONS | {"LINEAGE"}


class Graph:
    def __init__(self, notes: dict[str, Note]):
        self.notes = dict(notes)
        self.links = {key: set() for key in notes}
        self.successors = {key: set() for key in notes}
        self.conflicts = {key: set() for key in notes}
        self.requires = {key: set() for key in notes}
        directed = {key: set() for key in notes}
        for key, note in notes.items():
            if note.id != key:
                raise ValueError("wrong graph key")
            pairs = [(e.relation, e.target) for e in note.edges]
            pairs.extend(("LINEAGE", parent) for parent in note.derived_from)
            for relation, other in pairs:
                if other not in notes:
                    raise ValueError(f"dangling reference {other}")
                self.links[key].add((relation, other))
                self.links[other].add((relation, key))
                if relation in EVOLUTION | {"LINEAGE", "DEPENDS_ON"}:
                    directed[key].add(other)
                if relation in EVOLUTION:
                    if relation == "SUPERSEDES" and set(note.conditions) != set(notes[other].conditions):
                        raise ValueError("scope mismatch")
                    # Conditions describe each complete version scope independently.
                    # A v3-only improvement can point at a v2-only predecessor.
                    self.successors[other].add(key)
                if relation == "CONTRADICTS":
                    self.conflicts[other].add(key)
                    self.conflicts[key].add(other)
                if relation == "DEPENDS_ON":
                    self.requires[key].add(other)
        self.order = []
        pending = {key: len(refs) for key, refs in directed.items()}
        ready = deque(sorted(k for k in pending if not pending[k]))
        while ready:
            key = ready.popleft()
            self.order.append(key)
            for _, neighbor in sorted(self.links[key]):
                if key in directed[neighbor]:
                    directed[neighbor].remove(key)
                    pending[neighbor] -= 1
                    if not pending[neighbor]:
                        ready.append(neighbor)
        if len(self.order) != len(notes):
            raise ValueError("lineage, dependency or evolution cycle")

    def traverse(self, seeds: Iterable[str], hops: int = 2, disabled=(), limit=None,
                 *, width=None, scores=None, allowed=None):
        """Breadth first by default. Optional beam keeps the best nodes at each depth."""
        disabled = set(disabled)
        if (type(hops) is not int or hops < 0 or not disabled <= LINKS
                or (width is not None and (type(width) is not int or width < 1))
                or (limit is not None and (type(limit) is not int or limit < 0))):
            raise ValueError("invalid traversal settings")
        allowed = set(self.notes) if allowed is None else set(allowed)
        scores = {} if scores is None else scores
        frontier = set(seeds)
        if not frontier <= allowed <= self.notes.keys():
            raise ValueError("unknown or excluded seed")
        distances = {}
        for depth in range(hops + 1):
            if not frontier:
                break
            ranked = sorted(frontier, key=lambda k: (-scores.get(k, 0), k))
            current = ranked[:width]
            if limit is not None:
                current = current[:limit - len(distances)]
            distances.update(dict.fromkeys(current, depth))
            if depth == hops or len(distances) == limit:
                break
            frontier = {neighbor for key in current for relation, neighbor in self.links[key]
                        if relation not in disabled and neighbor in allowed and neighbor not in distances}
        return distances

    def active(self, states: dict[str, str], conditions: set[str]) -> set[str]:
        eligible = set()
        for key in self.order:
            if (states[key] == "VERIFIED" and set(self.notes[key].conditions) <= conditions
                    and self.requires[key] <= eligible):
                eligible.add(key)
        # Fail closed if an exact dependency has since been retired.
        # An intermediate version may be out of scope. Propagate replacement
        # across verified chains, without trusting a proposed intermediate.
        replaced = set()
        for key in reversed(self.order):
            if any(child in eligible or (child in replaced and states[child] == "VERIFIED")
                   for child in self.successors[key]):
                replaced.add(key)
        active = eligible - replaced
        for key in self.order:
            if not self.requires[key] <= active:
                active.discard(key)
        return active

    def conflict_group(self, key: str, active: set[str]) -> list[str]:
        group = {key}
        queue = [key]
        while queue:
            new = (self.conflicts[queue.pop()] & active) - group
            queue.extend(new)
            group.update(new)
        return sorted(group)
