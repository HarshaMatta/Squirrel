"""Deterministic, explainable retrieval over verified local notes."""
import math
import os
import stat

from .baselines import count, terms
from .interface import check_budget
from .graph import Graph
from .notes import encode, text
from .vault import Vault


class SearchSession:
    """Optional single-caller cache for a trusted local, immutable-file vault."""

    def __init__(self, vault: Vault):
        self.vault = vault
        self._snapshot = None

    def _fingerprint(self, revision):
        entries = {}
        for folder, suffix in (("notes", ".md"), ("receipts", ".json")):
            path = self.vault.root / folder
            if path.is_symlink():
                raise ValueError("unexpected symlink")
            with os.scandir(path) as files:
                for item in files:
                    if not item.name.endswith(suffix):
                        continue
                    info = item.stat(follow_symlinks=False)
                    if not stat.S_ISREG(info.st_mode):
                        raise ValueError("expected regular memory file")
                    entries[folder, item.name] = (info.st_dev, info.st_ino, info.st_size,
                                                  info.st_mtime_ns, info.st_ctime_ns)
        return revision, entries

    def _load(self, revision):
        current = self._fingerprint(revision)
        if self._snapshot is None or current != self._snapshot[0]:
            graph = Graph(self.vault.notes())
            states = self.vault.statuses(revision, notes=graph.notes)
            words = {k: set(terms(n.summary + " " + n.body)) for k, n in graph.notes.items()}
            if current != self._fingerprint(revision):
                raise RuntimeError("vault changed during snapshot, retry")
            self._snapshot = (current, graph, states, words)
        return self._snapshot[1:]


def _tag_set(values, name: str) -> set[str]:
    """M2 fix: reject bare str/bytes so Python never splits characters into tags."""
    if isinstance(values, (str, bytes, bytearray)):
        raise ValueError(f"{name} must be a collection of tags, not {type(values).__name__}")
    try:
        items = list(values)
    except TypeError as exc:
        raise ValueError(f"{name} must be an iterable of tags") from exc
    return {text(v) for v in items}


def search(vault: Vault | SearchSession, task: str, revision: str, *, conditions=(), spheres=(),
           budget: int = 400, channel: str = "pull", threshold: float | None = None,
           hops: int = 0, disabled=(), limit=None, width=None) -> dict:
    check_budget(budget)
    if channel not in {"push", "pull"}:
        raise ValueError("unknown channel")
    if threshold is None:
        threshold = 0.6 if channel == "push" else 0.25
    if type(threshold) not in (int, float) or not math.isfinite(threshold) or not 0 <= threshold <= 1:
        raise ValueError("invalid threshold")
    cond_set = _tag_set(conditions, "conditions")
    sphere_set = _tag_set(spheres, "spheres")
    query = set(terms(text(task)))
    text(revision)
    if isinstance(vault, SearchSession):
        graph, states, words = vault._load(revision)
    else:
        graph = Graph(vault.notes())
        states = vault.statuses(revision, notes=graph.notes)
        words = None
    valid_usable, preferred = graph.evaluate(states, cond_set)
    scores = {}
    for key in sorted(preferred):
        note = graph.notes[key]
        matches = query & (words[key] if words is not None else set(terms(note.summary + " " + note.body)))
        score = len(matches) / max(1, len(query))
        if sphere_set and note.spheres and not sphere_set.intersection(note.spheres):
            score *= 0.9
        scores[key] = score
    seeds = {key for key, score in scores.items() if score > 0 and score >= threshold}
    distances = graph.traverse(seeds, hops, disabled, limit, width=width,
                               scores=scores, allowed=preferred)
    ranks = {key: max(scores[key], 0.5 ** depth * threshold)
             for key, depth in distances.items() if key in preferred}
    # A graph neighbor cannot override the relevance gate on push.
    ranked = sorted(ranks, key=lambda k: (-ranks[k], k))
    cards, context, skipped = [], "", {}
    oversize_conflicts = {}
    incomplete_bundles = {}
    delivered = set()
    attempted = set()
    for key in ranked:
        if key in delivered or key in attempted:
            continue
        attempted.add(key)
        if channel == "push" and key not in seeds:
            skipped[key] = "below threshold"
            continue
        # G3 owner decision (separating validity, preference, and deliverability):
        # - DEPENDS_ON prerequisites resolve over `valid_usable` (IMPROVES_ON preference
        #   does NOT invalidate an otherwise valid prerequisite — Case 574).
        # - CONTRADICTS companions resolve over `preferred` (out-of-scope prerequisites
        #   and their dependents are excluded — Case 882).
        # - If any transitive prerequisite is outside `valid_usable` OR the full serialized
        #   bundle exceeds card cap / token budget (B6), withhold the entire bundle.
        group = graph.mandatory_bundle(key, preferred, valid=valid_usable)
        conflict_only = graph.conflict_group(key, preferred)
        missing_prereqs = set()
        stack = list(group)
        seen_closure = set(group)
        while stack:
            cur = stack.pop()
            for req in graph.requires[cur]:
                if req not in valid_usable:
                    missing_prereqs.add(req)
                elif req not in seen_closure:
                    seen_closure.add(req)
                    stack.append(req)
        if missing_prereqs:
            skipped[key] = "missing active dependency"
            incomplete_bundles[key] = sorted(missing_prereqs)
            continue
        # Only emit and charge members not already delivered (never duplicate cards or
        # drop a prerequisite that was merely skipped in an earlier bundle).
        missing = [member for member in group if member not in delivered]
        if not missing:
            continue
        batch = []
        for member in missing:
            note = graph.notes[member]
            card = dict(id=member, summary=note.summary, conditions=list(note.conditions),
                        status="VERIFIED", conflict=bool(graph.conflicts[member] & preferred))
            if channel == "pull":
                card["body"] = note.body
            batch.append(card)
        candidate = context + "".join(encode(c) + "\n" for c in batch)
        if len(cards) + len(batch) > 3 or count(candidate) > budget:
            skipped[key] = "group exceeds cap"
            if len(conflict_only) > 1:
                oversize_conflicts[key] = list(conflict_only)
            if len(group) > len(conflict_only):
                incomplete_bundles[key] = list(group)
            continue
        delivered.update(missing)
        cards.extend(batch)
        context = candidate
    returned_ids = {c["id"] for c in cards}
    deps_omitted = {
        cid: sorted(graph.requires[cid] - returned_ids)
        for cid in sorted(returned_ids)
        for _ in (0,)
        if graph.requires[cid] - returned_ids
    }
    return dict(cards=cards, context=context, tokens=count(context), channel=channel,
                threshold=threshold, scores=scores, hops=distances, skipped=skipped,
                oversize_conflicts=oversize_conflicts, incomplete_bundles=incomplete_bundles,
                deps_omitted=deps_omitted,
                inactive=sorted(set(states) - preferred))
