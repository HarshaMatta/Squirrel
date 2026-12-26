"""Task-wide search, atomic context groups and bounded, revocable evidence expansion."""
import json
import os
import re
import secrets
import time
from collections import defaultdict
from dataclasses import dataclass

from ..baselines import count, terms
from ..interface import check_budget
from ..notes import encode, safe_key, text
from . import approvals, scope
from .ranking import ordered, rank
from .records import digest

SCHEMA = """
CREATE TABLE IF NOT EXISTS claim_links(
 origin TEXT, relation TEXT, target TEXT, PRIMARY KEY(origin,relation,target));
CREATE INDEX IF NOT EXISTS links_target ON claim_links(target);
"""
ALLOCATIONS = ("adaptive", "fixed", "greedy", "complete")
SESSION_TTL = 300


@dataclass
class Item:
    card: dict
    evidence: dict | None = None
    requires: tuple = ()
    conflicts: tuple = ()
    alternatives: tuple = ()
    searchable_evidence: bool = True

    @property
    def searchable(self):
        parts = [self.card["text"], *self.card.get("conditions", [])]
        if self.searchable_evidence and self.evidence:
            parts.append(self.evidence.get("content", ""))
        return " ".join(parts)


@dataclass
class Session:
    actor: str
    expires: float
    remaining: int
    fingerprint: str
    refs: dict
    strong: bool
    live: bool = False
    compact: bool = False
    action: str | None = None


def cost(response):
    return count(encode({"result": response}))


def budgeted(response, budget):
    # Fixed-width decimal keeps the tokenizer cost independent of the resulting value.
    result = dict(response, remaining="000000")
    remaining = budget - cost(result)
    if remaining < 0:
        raise ValueError("insufficient budget")
    result["remaining"] = f"{remaining:06d}"
    return result


def group_drafts(items):
    """Keep related provisional excerpts together without asserting a contradiction."""
    provisional = {"draft", "proposed", "tentative", "preliminary", "disputed", "unapproved"}
    index = defaultdict(list)
    neighbors = defaultdict(set)
    for key, item in items.items():
        if item.card["status"] != "source":
            continue
        tokens = set(terms(item.searchable))
        if not tokens.intersection(provisional):
            continue
        tokens.update(re.findall(r'\w+(?:[.-]\w+)+', item.searchable.casefold()))
        matches = defaultdict(int)
        for token in sorted(tokens - provisional):
            if len(token) < 4 or token in {"with", "that", "this", "will", "from", "only", "must", "should"}:
                continue
            for other in index[token]:
                matches[other] += 1
            index[token].append(key)
        for other, n in matches.items():
            if n >= 2:
                neighbors[key].add(other)
                neighbors[other].add(key)
    for key, ids in neighbors.items():
        items[key].alternatives = tuple(sorted(ids, key=lambda other: content_key(items[other])))


def assess_claim(key, items, conditions=None):
    """Shared claim validity check across search and retrieve.

    Distinguishes own source freshness from transitive dependency/conflict validity.
    Never exposes missing/restricted/deleted target identifiers.
    """
    warnings = set()
    if key not in items:
        return dict(group=None, valid=False, validity="missing", warnings={"missing_dependency"})
    seen = set()
    stack = [key]
    group = []
    missing = False
    has_conflict = False
    dep_failed = False
    dep_incomplete = False
    dep_stale = False
    while stack:
        current = stack.pop()
        if current in seen:
            continue
        if current not in items:
            missing = True
            continue
        seen.add(current)
        group.append(current)
        node = items[current]
        if node.conflicts:
            has_conflict = True
            warnings.add("conflict")
        if conditions is not None and not set(node.card.get("conditions", ())) <= conditions:
            warnings.add("check_conditions")
        if node.card.get("scope") == "mixed":
            warnings.add("check_conditions")
        if node.alternatives:
            warnings.add("compare_drafts")
        if node.card["freshness"] != "current":
            warnings.add("check_freshness")
        if current != key:
            proc = node.card.get("processing")
            if proc == "failed":
                dep_failed = True
                warnings.add("check_freshness")
            elif proc in ("pending", "running") or node.card["freshness"] == "incomplete":
                dep_incomplete = True
                warnings.add("check_freshness")
            elif node.card["freshness"] != "current":
                dep_stale = True
                warnings.add("check_freshness")
        stack.extend(node.requires + node.conflicts + node.alternatives)
    if missing:
        warnings.add("missing_dependency")
        return dict(group=None, valid=False, validity="invalid_dependency", warnings=warnings)
    if dep_failed:
        validity = "failed_dependency"
    elif dep_incomplete:
        validity = "incomplete_dependency"
    elif dep_stale:
        validity = "stale_dependency"
    elif has_conflict:
        validity = "conflict"
    elif items[key].card["freshness"] != "current":
        validity = "stale"
    else:
        validity = "valid"
    return dict(group=group, valid=True, validity=validity, warnings=warnings)


def closure(key, items):
    return assess_claim(key, items)["group"]


_EPHEMERAL_KEYS = ("id", "revision", "latest", "chunk")
_EPHEMERAL_LISTS = ("requires", "conflicts")
_PLACEHOLDER_ID = "a" * 32


def content_key(item):
    """Stable tie-break key independent of random internal revision/claim IDs."""
    card = item.card
    body = item.evidence["content"] if card.get("detail") == "expand_for_full_excerpt" and item.evidence else card["text"]
    return (card.get("source", ""), card.get("locator", ""), card.get("status", ""), digest(body.encode()))


def _with_attribution(item):
    evidence = dict(item.evidence)
    if item.card.get("id"):
        evidence["attribution"] = {field: item.card[field] for field in ("id", "user", "agent")}
    return evidence


def _compact_card(card):
    out = dict(card)
    out.pop("agent", None)
    out.pop("user", None)
    if out.get("processing") == "complete" and out.get("freshness") == "current":
        out.pop("processing", None)
    return out


def _stable_card_cost(item, compact=False):
    card = _compact_card(item.card) if compact else dict(item.card)
    for field in _EPHEMERAL_KEYS:
        if field in card:
            card[field] = _PLACEHOLDER_ID
    for field in _EPHEMERAL_LISTS:
        if field in card:
            card[field] = [_PLACEHOLDER_ID for _ in card[field]]
    return count(encode(card))


def assemble(items, scores, conditions, allocation, budget, limit, session, *, fallback=False, compact=False):
    """Reserve caveats before evidence. Never emit a partial mandatory group."""
    if allocation not in ALLOCATIONS:
        raise ValueError("unknown allocation")
    warnings = {"keyword_fallback"} if fallback else set()

    tie = lambda k: content_key(items[k]) if k in items else (str(k), "", "", "")
    groups = []
    for key in ordered(scores, tie_key=tie):
        info = assess_claim(key, items, conditions)
        warnings.update(info["warnings"])
        if not info["valid"]:
            continue
        groups.append((key, info["group"]))
    if allocation in ("adaptive", "greedy"):
        def utility(pair):
            key, group = pair
            units = sum(_stable_card_cost(items[k], compact=compact) for k in group)
            return scores[key] / units ** (0.5 if allocation == "adaptive" else 1)
        groups.sort(key=lambda pair: (-utility(pair), content_key(items[pair[0]])))

    refs = {}
    cards = []
    delivered = set()
    overview = dict(status="clarify" if warnings else "context", warnings=sorted(warnings | {"incomplete_context"}),
                    items=cards, session=session, truncated=False)
    # A mandatory group may exceed a caller's overview limit even at full budget.
    for key, group in groups:
        if key in delivered:
            continue
        pending = [k for k in group if k not in delivered]
        batch = []
        for k in pending:
            item = items[k]
            card = _compact_card(item.card) if compact else dict(item.card)
            if item.requires:
                card["requires"] = list(item.requires)
            if item.conflicts:
                card["conflicts"] = list(item.conflicts)
            if item.evidence:
                if allocation == "complete":
                    card["evidence"] = _with_attribution(item) if compact else item.evidence
                else:
                    card["ref"] = len(cards)+len(batch)
            batch.append(card)
        proposal = dict(overview, items=cards+batch)
        quota = max(1, limit//3) if allocation == "fixed" else limit
        if (count(encode(batch)) > quota or
                cost(dict(proposal, remaining="000000")) > limit):
            overview["truncated"] = True
            continue
        for k, card in zip(pending, batch):
            if "ref" in card:
                refs[card["ref"]] = k
        cards.extend(batch)
        delivered.update(pending)
    if not overview["truncated"]:
        overview["warnings"] = sorted(warnings)
    if not cards:
        status = "insufficient_budget" if groups else ("clarify" if warnings else "abstain")
        overview = dict(status=status, items=[], warnings=sorted(warnings))
    elif not refs:
        overview.pop("session")
    if cost(dict(overview, remaining="000000")) > limit:
        overview = {"status": "insufficient_budget", "items": [], "warnings": sorted(warnings)}
        refs.clear()
    if cost(dict(overview, remaining="000000")) > limit:
        overview = {"status": "insufficient_budget", "items": []}
    if cost(dict(overview, remaining="000000")) > limit:
        raise ValueError("insufficient budget")
    return budgeted(overview, budget), refs


class Context:
    def _link_claim(self, actor, origin, requires, conflicts):
        for relation, ids in (("requires", requires), ("conflicts", conflicts)):
            if type(ids) is not list or len(ids)>32 or len(set(ids)) != len(ids):
                raise ValueError("invalid relationships")
            for target in ids:
                row = self.one("""SELECT s.name FROM claims c JOIN sources s ON s.id=c.source
                    WHERE c.id=? AND s.head=c.revision AND s.space=? AND s.task=? AND s.policy=?""",
                    safe_key(target), *self._scope(actor))
                if not row:
                    from .service import Unavailable
                    raise Unavailable()
                src = self._source(actor, row["name"])
                if self.one("""SELECT 1 FROM private_sources p JOIN claims c ON p.source=c.source
                               WHERE c.id IN (?,?)""", origin, target):
                    # Even a hidden reverse edge can reveal the existence of a private assertion.
                    if src["id"] != self.one("SELECT source FROM claims WHERE id=?", origin)[0]:
                        raise PermissionError()
                self.db.execute("INSERT INTO claim_links VALUES(?,?,?)", (origin, relation, target))

    def _dep_source_ids(self, root_source_id, visible_sources):
        """Transitive readable source IDs linked from root_source_id's claims."""
        visible_ids = {s["id"] for s in visible_sources}
        if root_source_id not in visible_ids:
            return set()
        claim_to_source = {
            r["id"]: r["source"]
            for r in self.db.execute("SELECT id,source FROM claims WHERE source IN ({})".format(
                ",".join("?" for _ in visible_ids)), tuple(visible_ids))
        }
        seen_claims = {cid for cid, sid in claim_to_source.items() if sid == root_source_id}
        stack = list(seen_claims)
        deps = set()
        while stack:
            cid = stack.pop()
            for r in self.db.execute(
                    """SELECT origin,target,relation FROM claim_links
                    WHERE origin=? OR (target=? AND relation='conflicts')""", (cid, cid)):
                other = r["target"] if r["origin"] == cid else r["origin"]
                other_src = claim_to_source.get(other)
                if other_src is None:
                    # Restricted/deleted/foreign claim: never leak its existence or state.
                    continue
                if other_src != root_source_id:
                    deps.add(other_src)
                if other not in seen_claims:
                    seen_claims.add(other)
                    stack.append(other)
        return deps

    def _visible(self, actor):
        return list(self.db.execute("""SELECT s.*, j.state, r.content, r.sha FROM sources s
            JOIN jobs j ON j.revision=s.head JOIN revisions r ON r.id=s.head
            WHERE s.space=? AND s.task=? AND s.policy=? AND s.deleted=0
            AND (s.restricted=0 OR s.owner=?) AND NOT EXISTS
            (SELECT 1 FROM private_sources p WHERE p.source=s.id AND p.actor<>?)
            ORDER BY s.name""", (*self._scope(actor), actor["user"], actor["id"])))

    def _items(self, actor, sources, strong):
        items = {}
        links = defaultdict(list)
        for src in sources:
            name, head = src["name"], src["head"]
            base = dict(source=name, revision=head, processing=src["state"],
                        freshness="current" if src["state"]=="complete" else "incomplete")
            raw = src["content"].encode()
            if digest(raw) != src["sha"]:
                raise ValueError("corrupt original")
            parts = list(self.db.execute("SELECT * FROM spans WHERE revision=? ORDER BY start", (head,)))
            if not parts:
                parts = [dict(id=head, start=0, end=len(raw), locator="whole", sha=src["sha"], label="")]
            claims = self.db.execute("""SELECT c.*,g.agent,g.user,t.span FROM claims c
                JOIN grants g ON g.id=c.actor LEFT JOIN citations t ON t.claim=c.id
                WHERE c.source=? ORDER BY c.rowid""", (src["id"],))
            for c in claims:
                current = c["revision"] == head
                if not current and strong:
                    continue
                card = dict(base, id=c["id"], text=c["assertion"], status="attributed",
                            conditions=json.loads(c["conditions"]), agent=c["agent"], user=c["user"])
                if not current:
                    card.update(revision=c["revision"], latest=head, freshness="stale")
                if c["span"] is None:
                    card["provenance"] = "whole_document"
                evidence = self._inspect(actor, name, c["revision"], c["span"])
                if c["span"]:
                    span = self.one("SELECT locator FROM spans WHERE id=? AND revision=?", c["span"], c["revision"])
                    if span:
                        evidence["locator"] = span["locator"]
                    evidence["chunk"] = c["span"]
                # Attributed claims match only their own assertion and conditions.
                # Source passages stay independently indexed and discoverable regardless
                # of claim coverage, chunking strategy, or document length.
                items[c["id"]] = Item(card, evidence, searchable_evidence=False)
                for r in self.db.execute("""SELECT * FROM claim_links WHERE origin=?
                        OR (target=? AND relation='conflicts') ORDER BY rowid""", (c["id"],c["id"])):
                    other = r["target"] if r["origin"]==c["id"] else r["origin"]
                    links[c["id"], r["relation"]].append(other)

            for part in parts:
                excerpt = raw[part["start"]:part["end"]]
                if digest(excerpt)!=part["sha"]:
                    raise ValueError("corrupt excerpt")
                body = excerpt.decode()
                card = dict(base, text=body, status=part["label"] or "source", locator=part["locator"])
                if part["id"]!=head:
                    card["chunk"] = part["id"]
                evidence = None
                if count(body) > 96:
                    # Do not clip a rule ahead of an exception. Offer the entire excerpt.
                    evidence = dict(content=body, revision=head, freshness=base["freshness"],
                                    processing=src["state"], locator=part["locator"])
                    card.update(text="", detail="expand_for_full_excerpt")
                items[part["id"]] = Item(card, evidence)
            if not strong:
                for dep in self._dependencies(actor, name):
                    data = dict(base, text=dep["assertion"], conditions=dep["conditions"],
                                status="unverified", freshness="stale")
                    items[digest(encode(dep).encode())] = Item(data, dep)
        for key, item in items.items():
            item.requires = tuple(links[key,"requires"])
            item.conflicts = tuple(links[key,"conflicts"])
        for shared in self._shared(actor):
            data = shared.copy()
            data["text"] = data.pop("assertion")
            items[digest(encode(shared).encode())] = Item(data)
        # Prevent an exact-text raw source chunk from re-exposing a claim withheld
        # for a missing/restricted/deleted dependency (A1 x A2 boundary).
        # Source chunks containing any additional text stay independently discoverable.
        withheld_by_source = defaultdict(set)
        for key, item in items.items():
            if item.card["status"] == "attributed" and not assess_claim(key, items)["valid"]:
                withheld_by_source[item.card["source"]].add(item.card["text"].strip().casefold())
        for key in list(items):
            item = items[key]
            if item.card["status"] != "source":
                continue
            body = (item.evidence["content"] if item.evidence else item.card["text"]).strip().casefold()
            if body in withheld_by_source.get(item.card["source"], ()):
                del items[key]
        group_drafts(items)
        return items

    @staticmethod
    def _fingerprint(items):
        return digest(encode([[key, item.card, item.requires, item.conflicts, item.evidence]
                              for key, item in items.items()]).encode())

    def _filter_non_live(self, sources, items):
        """Exclude save-time tagged non_live records before ranking/packing. Keep unknown."""
        by_locator, whole = scope.load_scopes(self.db, sources)
        if not by_locator:
            return items
        allowed = {}
        for key, item in items.items():
            card = item.card
            src = card.get("source")
            rev = card.get("revision")
            locator = card.get("locator")
            if locator is None and item.evidence:
                locator = item.evidence.get("locator")
            if locator is not None:
                tag = by_locator.get((src, rev, locator))
            else:
                tag = whole.get((src, rev), by_locator.get((src, rev, "whole")))
            if tag == "mixed":
                card["scope"] = "mixed"
            if tag == "non_live":
                continue
            allowed[key] = item
        return allowed

    def prepare_index(self, token, *, live=False):
        """Optional local warmup after ingestion for one specific reading grant."""
        from .hybrid import Index, candidates
        from .service import FreshnessUnavailable
        if os.environ.get("SQUIRREL_HYBRID") != "1":
            raise ValueError("hybrid search disabled")
        if type(live) is not bool or not isinstance(token, str):
            raise ValueError("invalid index request")
        key = digest(token.encode())

        def snapshot():
            actor = self._auth(key, "read")
            sources = self._visible(actor)
            if any(src["state"] != "complete" for src in sources):
                raise FreshnessUnavailable()
            items = self._items(actor, sources, True)
            return self._filter_non_live(sources, items) if live else items

        with self.changed:
            items = snapshot()
            fingerprint = self._fingerprint(items)
            if not hasattr(self, "hybrid"):
                self.hybrid = Index()
            index = self.hybrid
        _, pending = index._dense(key, None, candidates(items))
        with self.changed:
            if index is not self.hybrid or self._fingerprint(snapshot()) != fingerprint:
                raise FreshnessUnavailable()
            index.publish(pending, "prepared", "index")
            return len(pending)

    def _search(self, key, query, budget=400, strategy="lexical", allocation="adaptive",
                conditions=None, overview_budget=None, mode="progressive", timeout_ms=1000,
                compact=False, hybrid_limit=8, action=None):
        from .service import FreshnessUnavailable
        check_budget(budget)
        limit = budget if overview_budget is None else overview_budget
        check_budget(limit)
        if limit > budget or budget > 999999 or mode not in ("progressive", "strong"):
            raise ValueError("invalid limits")
        if type(timeout_ms) is not int or not 0 <= timeout_ms <= 5000:
            raise ValueError("invalid timeout")
        if conditions is not None and type(conditions) is not list:
            raise ValueError("invalid conditions")
        if type(compact) is not bool:
            raise ValueError("invalid compact option")
        if type(hybrid_limit) is not int or not 1 <= hybrid_limit <= 64:
            raise ValueError("invalid hybrid_limit")
        tags = {text(t) for t in conditions or []}
        if action is not None:
            text(action)
        text(query)
        strong = mode == "strong"
        deadline = time.monotonic()+timeout_ms/1000
        if getattr(self.changed, "_is_owned", lambda: False)():
            raise RuntimeError("cannot run hybrid search while holding service lock")

        def finalize(actor, active_items, scores, fallback, search_ns, visible):
            session = secrets.token_hex(16).translate(str.maketrans("0123456789", "ghijklmnop"))
            t_asm = time.perf_counter_ns()
            result, refs = assemble(active_items, scores, tags, allocation, budget, limit, session,
                                    fallback=fallback, compact=compact)
            if action is not None and result.get("items"):
                selected = {item["source"] for item in result["items"]}
                scoped = [src for src in visible if src["name"] in selected]
                result["approval"] = approvals.decision(
                    self._approval_rules(scoped), selected, operation=action,
                    aliases=self.approval_aliases, operations=self.approval_operations)
                # Keep the approval signal inside the caller's serialized budget.
                if cost(result) > budget:
                    result = dict(status="insufficient_budget", approval=result["approval"], items=[])
                    refs = {}
                result = budgeted(result, budget)
            asm_ns = time.perf_counter_ns() - t_asm
            if refs:
                now = time.monotonic()
                while self.sessions and (len(self.sessions) >= 256 or next(iter(self.sessions.values())).expires <= now):
                    self.sessions.pop(next(iter(self.sessions)))
                self.sessions[session] = Session(key, now + SESSION_TTL, int(result["remaining"]),
                                                 self._fingerprint(active_items), refs, strong, "live" in tags, compact, action)
            self._audit(actor, "search", "allow")
            if hasattr(self, "_metrics_lock") and hasattr(self, "metrics"):
                with self._metrics_lock:
                    self.metrics["search_calls"] += 1
                    self.metrics["search_ns"] += search_ns
                    self.metrics["assembly_calls"] += 1
                    self.metrics["assembly_ns"] += asm_ns
            return result

        use_hybrid = strategy in ("rerank", "union") and os.environ.get("SQUIRREL_HYBRID") == "1"
        with self.changed:
            waited = False
            while True:
                actor = self._auth(key, "read")
                sources = self._visible(actor)
                if waited and time.monotonic() >= deadline:
                    raise FreshnessUnavailable()
                if not strong or all(s["state"] == "complete" for s in sources):
                    break
                remaining = deadline - time.monotonic()
                if remaining <= 0 or self.stop.is_set() or any(s["state"] == "failed" for s in sources):
                    raise FreshnessUnavailable()
                waited = True
                self.changed.wait(remaining)
            items = self._items(actor, sources, strong)
            if "live" in tags:
                items = self._filter_non_live(sources, items)
            if not use_hybrid:
                t_search = time.perf_counter_ns()
                scores = rank(query, items, strategy)
                search_ns = time.perf_counter_ns() - t_search
                return finalize(actor, items, scores, False, search_ns, sources)
            from .hybrid import Index
            if not hasattr(self, "hybrid"):
                self.hybrid = Index()
            hybrid_index = self.hybrid
            snapshot = self._fingerprint(items)

        t_search = time.perf_counter_ns()
        scores, pending, route = hybrid_index.search(key, query, items, strategy=strategy, limit=hybrid_limit)
        search_ns = time.perf_counter_ns() - t_search
        with self.changed:
            actor = self._auth(key, "read")
            current_sources = self._visible(actor)
            current = self._items(actor, current_sources, strong)
            if "live" in tags:
                current = self._filter_non_live(current_sources, current)
            if hybrid_index is not getattr(self, "hybrid", None) or self._fingerprint(current) != snapshot:
                raise FreshnessUnavailable()
            hybrid_index.publish(pending, route, strategy)
            return finalize(actor, current, scores, route == "keyword_fallback", search_ns, current_sources)

    def _expand(self, actor, session, ref, action=None):
        from .service import Unavailable
        state = self.sessions.get(safe_key(session))
        if (not state or state.actor!=actor["id"] or state.expires<=time.monotonic()
                or type(ref) is not int or ref not in state.refs):
            raise Unavailable()
        sources = self._visible(actor)
        items = self._items(actor, sources, state.strong)
        if state.live:
            items = self._filter_non_live(sources, items)
        if self._fingerprint(items)!=state.fingerprint:
            del self.sessions[session]
            raise Unavailable()
        item = items[state.refs[ref]]
        response = dict(status="evidence", ref=ref, source=item.card["source"],
                        evidence=_with_attribution(item) if state.compact else item.evidence)
        action = state.action if action is None else action
        if action is not None:
            text(action)
            name = item.card["source"]
            scoped = [src for src in sources if src["name"] == name]
            response["approval"] = approvals.decision(
                self._approval_rules(scoped), {name}, operation=action,
                aliases=self.approval_aliases, operations=self.approval_operations)
        if cost(dict(response, remaining="000000"))>state.remaining:
            response = dict(status="insufficient_budget")
        result = budgeted(response, state.remaining)
        state.remaining = int(result["remaining"])
        del state.refs[ref]
        if not state.refs:
            del self.sessions[session]
        return result
