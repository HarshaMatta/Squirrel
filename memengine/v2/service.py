"""M2 single-process, durable workspace service. No network or model dependency."""
import fcntl
import json
import os
import secrets
import sqlite3
import threading
import time
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from ..baselines import count
from ..interface import check_budget
from ..notes import encode, safe_key, text
from . import approvals, capture, catalog, context, ingestion, readiness, scope
from .records import Chunk, Claim, Entity, Evidence, Revision, digest, export

SCHEMA = """
CREATE TABLE IF NOT EXISTS rights(
 user TEXT, space TEXT, task TEXT, policy TEXT, actions TEXT NOT NULL,
 PRIMARY KEY(user,space,task,policy));
CREATE TABLE IF NOT EXISTS grants(
 id TEXT PRIMARY KEY, user TEXT, agent TEXT, space TEXT, task TEXT, policy TEXT,
 actions TEXT, active INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS sources(
 id TEXT PRIMARY KEY, space TEXT, task TEXT, policy TEXT, name TEXT, owner TEXT,
 head TEXT, version INTEGER, restricted INTEGER, deleted INTEGER,
 UNIQUE(space,task,policy,name));
CREATE TABLE IF NOT EXISTS revisions(
 id TEXT PRIMARY KEY, source TEXT, parent TEXT, content TEXT, sha TEXT);
CREATE TABLE IF NOT EXISTS jobs(
 id TEXT PRIMARY KEY, source TEXT, revision TEXT UNIQUE, actor TEXT,
 state TEXT, attempts INTEGER, error TEXT, queued REAL, started REAL);
CREATE INDEX IF NOT EXISTS ready ON jobs(state,queued);
CREATE TABLE IF NOT EXISTS chunks(
 revision TEXT PRIMARY KEY, id TEXT UNIQUE, sha TEXT, size INTEGER);
CREATE TABLE IF NOT EXISTS claims(
 id TEXT PRIMARY KEY, source TEXT, revision TEXT, actor TEXT, assertion TEXT, conditions TEXT);
CREATE TABLE IF NOT EXISTS requests(
 actor TEXT, key TEXT, fingerprint TEXT, source TEXT, response TEXT, PRIMARY KEY(actor,key));
CREATE TABLE IF NOT EXISTS audit(
 at REAL, user TEXT, agent TEXT, action TEXT, decision TEXT);
"""
ACTIONS = {"read", "submit", "contribute", "restrict", "delete"}
STORE_TABLES = (
    "rights", "grants", "sources", "revisions", "jobs", "chunks", "claims",
    "requests", "audit", "formats", "private_sources", "spans", "citations",
    "decisions", "dependencies", "rules", "claim_links", "source_scopes",
    "source_approvals", "approval_extractions", "source_claims",
)
MAX_ATTEMPTS = 3


class Conflict(Exception):
    pass


class Unavailable(Exception):
    pass


class FreshnessUnavailable(Exception):
    pass


_ID_ALPHA = str.maketrans("0123456789abcdef", "abcdefghijklmnop")


def identity():
    # Fixed-width alpha-only IDs prevent random hex runs from shifting offline token counts.
    return uuid4().hex.translate(_ID_ALPHA)


def actions(values):
    if not isinstance(values, (set, list, frozenset)) or not set(values) <= ACTIONS:
        raise ValueError("invalid actions")
    return encode(sorted(set(values)))


def extract(content):
    # One lossless chunk. No implicit assertion or verification.
    raw = content.encode()
    return len(raw), digest(raw)


class Service(catalog.Catalog, context.Context):
    def __init__(self, directory, *, processor=extract, approval_extractor=None, approval_aliases=None,
                 approval_operations=()):
        self.approval_aliases = approvals.validate_aliases(approval_aliases)
        self.approval_operations = approvals.validate_operations(approval_operations)
        self.approval_extractor = approval_extractor or approvals.Extractor(
            os.environ.get("SQUIRREL_APPROVAL_METHOD", "deterministic"),
            model=os.environ.get("SQUIRREL_APPROVAL_MODEL"))
        root = Path(directory)
        if root.is_symlink() or any((p / ".git").exists() for p in (root.resolve(), *root.resolve().parents)):
            raise PermissionError("private storage required outside Git")
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        info = root.stat()
        if info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise PermissionError("private directory required")
        path = root / "service.sqlite"
        if path.is_symlink():
            raise PermissionError("unsafe store")
        self.fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        self.changed = threading.Condition()
        self.stop = threading.Event()
        self.sessions = {}
        self.metrics = Counter()
        self._metrics_lock = threading.Lock()
        self.worker = None
        self.processor = processor
        try:
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
            self.db.row_factory = sqlite3.Row
            self.db.execute("PRAGMA synchronous=FULL")
            self.db.execute("PRAGMA secure_delete=ON")
            self.db.executescript(SCHEMA + catalog.SCHEMA + context.SCHEMA + scope.SCHEMA + approvals.SCHEMA + capture.SCHEMA)
            with self.transaction():
                self.db.execute("""UPDATE jobs SET state=CASE WHEN attempts>=? THEN 'failed'
                    ELSE 'pending' END,error='interrupted' WHERE state='running'""", (MAX_ATTEMPTS,))
        except BaseException:
            if hasattr(self, "db"):
                self.db.close()
            os.close(self.fd)
            raise

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.stop.set()
        with self.changed:
            self.changed.notify_all()
        if self.worker:
            self.worker.join()
        self.db.close()
        os.close(self.fd)

    @contextmanager
    def transaction(self):
        with self.changed:
            self.db.execute("BEGIN IMMEDIATE")
            try:
                yield
                self.db.commit()
            except BaseException:
                self.db.rollback()
                raise

    def one(self, sql, *params):
        return self.db.execute(sql, params).fetchone()

    def _audit(self, actor, action, decision):
        self.db.execute("INSERT INTO audit VALUES(?,?,?,?,?)", (
            time.time(), actor["user"] if actor else None, actor["agent"] if actor else None,
            action, decision))

    # Owner control plane. These methods are never dispatched by the agent transport.
    def set_rights(self, user, space, task, policy, permissions):
        scope = tuple(map(safe_key, (user, space, task, policy)))
        with self.transaction():
            self.db.execute("INSERT OR REPLACE INTO rights VALUES(?,?,?,?,?)",
                            (*scope, actions(permissions)))
            if hasattr(self, "hybrid"):
                grant_ids = [r[0] for r in self.db.execute(
                    "SELECT id FROM grants WHERE user=? AND space=? AND task=? AND policy=?", scope)]
                self.hybrid.invalidate_actors(grant_ids)
                scope_grant_ids = [r[0] for r in self.db.execute(
                    "SELECT id FROM grants WHERE space=? AND task=? AND policy=?", scope[1:])]
                self.hybrid.invalidate_source(None, scope_grant_ids)
            self._audit(dict(user=user, agent="owner"), "rights", "allow")
            self.changed.notify_all()

    def delegate(self, user, agent, space, task, policy, permissions):
        scope = tuple(map(safe_key, (user, space, task, policy)))
        token = secrets.token_urlsafe(32)
        allowed = actions(permissions)
        with self.transaction():
            rights = self.one("SELECT actions FROM rights WHERE user=? AND space=? AND task=? AND policy=?", *scope)
            if not rights or not set(permissions) <= set(json.loads(rights[0])):
                raise PermissionError()
            self.db.execute("""INSERT INTO grants(id,user,agent,space,task,policy,actions)
                VALUES(?,?,?,?,?,?,?)""", (digest(token.encode()), user, safe_key(agent),
                                            space, task, policy, allowed))
            self._audit(dict(user=user, agent=agent), "delegate", "allow")
        return token

    def revoke(self, token):
        with self.transaction():
            key = digest(token.encode())
            actor = self.one("SELECT * FROM grants WHERE id=?", key)
            if not actor:
                raise Unavailable()
            self.db.execute("UPDATE grants SET active=0 WHERE id=?", (key,))
            if hasattr(self, "hybrid"):
                self.hybrid.invalidate_actor(key)
                scope_grant_ids = [r[0] for r in self.db.execute(
                    "SELECT id FROM grants WHERE space=? AND task=? AND policy=?", self._scope(actor))]
                self.hybrid.invalidate_source(None, scope_grant_ids)
            self._audit(actor, "revoke", "allow")
            self.changed.notify_all()

    def visibility_counts(self, token):
        """Authorized read-only counts for status displays (requires read).

        This is the public alternative to reading authorization/visibility
        internals from product code.  It returns counts only: no source text,
        names, claims, or audit data, and performs no database writes.
        """
        if not isinstance(token, str):
            raise PermissionError()
        key = digest(token.encode())
        with self.changed:
            actor = self._auth(key, "read")
            visible = self._visible(actor)
            tables = {row[0] for row in self.db.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
        states = Counter(item["state"] for item in visible)
        missing = sorted(set(STORE_TABLES) - tables)
        return {
            "visible": {
                "sources": len(visible),
                "pending_jobs": states["pending"] + states["running"],
                "failed_jobs": states["failed"],
            },
            "incomplete_sources": len(visible) - states["complete"],
            "store": {"schema_ok": not missing, "missing_tables": missing},
        }

    def visibility_sources(self, token):
        """Authorized read-only metadata for visible sources (requires read).

        Returns one ordered metadata record per visible source.  It exposes no
        source text, claims, identities or audit data and performs no database
        writes.  Visibility follows the same rules as search and inspect
        (scope, restriction, deleted tombstones, private event sources).
        """
        if not isinstance(token, str):
            raise PermissionError()
        key = digest(token.encode())
        with self.changed:
            actor = self._auth(key, "read")
            visible = self._visible(actor)
            formats = {}
            if visible:
                marks = ",".join("?" for _ in visible)
                for row in self.db.execute(
                        f"SELECT revision,kind,strategy FROM formats WHERE revision IN ({marks})",
                        tuple(item["head"] for item in visible)):
                    formats[row["revision"]] = (row["kind"], row["strategy"])
            result = []
            for item in visible:
                kind, strategy = formats.get(item["head"], (None, None))
                state = item["state"]
                result.append({
                    "source": item["name"],
                    "revision": item["head"],
                    "version": item["version"],
                    "processing": state,
                    "freshness": "current" if state == "complete" else "incomplete",
                    "kind": kind or "text",
                    "strategy": strategy or "whole",
                    "restricted": bool(item["restricted"]),
                })
        return result

    def _auth(self, key, action):
        actor = self.one("""SELECT g.*,r.actions AS rights FROM grants g JOIN rights r
            USING(user,space,task,policy) WHERE g.id=? AND active=1""", key)
        if not actor or any(action not in json.loads(actor[k]) for k in ("actions", "rights")):
            raise PermissionError()
        return actor

    @staticmethod
    def _scope(actor):
        return actor["space"], actor["task"], actor["policy"]

    def _source(self, actor, name):
        src = self.one("""SELECT * FROM sources WHERE space=? AND task=? AND policy=?
            AND name=? AND deleted=0 AND (restricted=0 OR owner=?)
            AND NOT EXISTS (SELECT 1 FROM private_sources p WHERE p.source=sources.id AND p.actor<>?)""",
                       *self._scope(actor), safe_key(name), actor["user"], actor["id"])
        if not src:
            raise Unavailable()
        return src

    def _submit(self, actor, source, parent, content, kind="text", strategy=None, metadata=None):
        metadata = {} if metadata is None else metadata
        strategy = ingestion.settings(kind, strategy, metadata)
        if len(encode(metadata).encode()) > 65536:
            raise ValueError("metadata too large")
        safe_key(source)
        text(content)
        if len(content.encode()) > 65536:
            raise ValueError("source too large")
        if parent is not None:
            self._auth(actor["id"], "read")
        if parent is None:
            try:
                self.db.execute("INSERT INTO sources VALUES(?,?,?,?,?,?,NULL,0,0,0)",
                                (identity(), *self._scope(actor), source, actor["user"]))
            except sqlite3.IntegrityError:
                raise Conflict() from None
        else:
            safe_key(parent)
        src = self._source(actor, source)
        if parent != src["head"]:
            raise Conflict()
        sid = src["id"]
        if parent:
            prior = self.one("""SELECT r.content,j.id,f.kind,f.strategy,f.metadata FROM revisions r
                JOIN jobs j ON j.revision=r.id LEFT JOIN formats f ON f.revision=r.id WHERE r.id=?""", parent)
            if kind != (prior["kind"] or "text"):
                raise Conflict()
            if (prior["content"], prior["strategy"] or "whole", prior["metadata"] or "{}") == (
                    content, strategy, encode(metadata)):
                return dict(revision=parent, job=prior["id"], version=src["version"])
            if kind == "repository" and strategy == "changes":
                ingestion.plan(content, kind, strategy, metadata, previous=prior["content"])
        elif kind in ("conversation", "activity"):
            self.db.execute("INSERT INTO private_sources VALUES(?,?)", (sid, actor["id"]))
        self.db.execute("DELETE FROM dependencies WHERE target=?", (sid,))
        if parent and hasattr(self, "hybrid"):
            self.hybrid.invalidate_revision(parent)
            if self.one("SELECT 1 FROM private_sources WHERE source=?", sid):
                grant_ids = [r[0] for r in self.db.execute(
                    "SELECT id FROM grants WHERE space=? AND task=? AND policy=?", self._scope(actor))]
                self.hybrid.invalidate_source(None, grant_ids)
        scope.remove(self.db, sid)
        approvals.remove(self.db, sid)
        capture.remove(self.db, sid)
        rev, job = identity(), identity()
        self.db.execute("INSERT INTO formats VALUES(?,?,?,?,NULL)", (rev, kind, strategy, encode(metadata)))
        self.db.execute("INSERT INTO revisions VALUES(?,?,?,?,?)",
                        (rev, sid, parent, content, digest(content.encode())))
        self.db.execute("UPDATE sources SET head=?,version=version+1 WHERE id=?", (rev, sid))
        self.db.execute("""UPDATE jobs SET state='superseded' WHERE source=?
            AND state IN ('running','pending')""", (sid,))
        self.db.execute("INSERT INTO jobs VALUES(?,?,?,?,'pending',0,NULL,?,NULL)",
                        (job, sid, rev, actor["id"], time.time()))
        return dict(revision=rev, job=job, version=src["version"]+1)

    def _span(self, chunk, revision):
        return self.one("""SELECT start,end,sha FROM spans WHERE id=? AND revision=?
            UNION ALL SELECT 0,size,sha FROM chunks WHERE id=? AND revision=?""",
                        safe_key(chunk), revision, chunk, revision)

    def _contribute(self, actor, source, revision, assertion, conditions, chunk=None,
                    requires=None, conflicts=None):
        src = self._source(actor, source)
        if src["head"] != revision:
            raise Conflict()
        if (type(conditions) is not list or len(conditions) > 64
                or len({text(c) for c in conditions}) != len(conditions)
                or len(encode([assertion, conditions]).encode()) > 65536):
            raise ValueError("invalid conditions")
        key = identity()
        self.db.execute("INSERT INTO claims VALUES(?,?,?,?,?,?)",
                        (key, src["id"], revision, actor["id"], text(assertion), encode(conditions)))
        if chunk is not None:
            if not self._span(chunk, revision):
                raise Unavailable()
            self.db.execute("INSERT INTO citations VALUES(?,?)", (key, chunk))
        self._link_claim(actor, key, [] if requires is None else requires,
                         [] if conflicts is None else conflicts)
        return dict(receipt=key, revision=revision, status="attributed")

    def _change(self, actor, action, source, version, retain=False):
        src = self._source(actor, source)
        if type(version) is not int or version != src["version"]:
            raise Conflict()
        sid = src["id"]
        if type(retain) is not bool or (retain and action != "delete"):
            raise ValueError("invalid retention option")
        is_private = bool(self.one("SELECT 1 FROM private_sources WHERE source=?", sid))
        if not retain:
            self.db.execute("DELETE FROM dependencies WHERE origin=?", (sid,))
        scope.remove(self.db, sid)
        capture.remove(self.db, sid)
        if action == "restrict":
            self.db.execute("UPDATE sources SET restricted=1,version=version+1 WHERE id=?", (sid,))
        else:
            self.db.execute("UPDATE sources SET deleted=1,version=version+1 WHERE id=?", (sid,))
            self.db.execute("DELETE FROM dependencies WHERE target=?", (sid,))
            approvals.remove(self.db, sid)
            catalog.remove(self.db, sid)
            self.db.execute("DELETE FROM chunks WHERE revision IN (SELECT id FROM revisions WHERE source=?)", (sid,))
            self.db.execute("DELETE FROM revisions WHERE source=?", (sid,))
            self.db.execute("DELETE FROM claims WHERE source=?", (sid,))
            self.db.execute("UPDATE jobs SET state='superseded' WHERE source=?", (sid,))
        if hasattr(self, "hybrid"):
            grant_ids = [r[0] for r in self.db.execute(
                "SELECT id FROM grants WHERE space=? AND task=? AND policy=?", self._scope(actor))]
            self.hybrid.invalidate_source(source, grant_ids)
            if is_private:
                self.hybrid.invalidate_source(None, grant_ids)
        return dict(version=version+1)

    def call(self, token, operation, **args):
        if operation not in {"submit", "contribute", "restrict", "delete", "job", "inspect", "retrieve", "parts", "shared", "dependencies", "search", "expand", "readiness"}:
            raise ValueError("unknown operation")
        if not isinstance(token, str):
            raise PermissionError()
        key = digest(token.encode())
        action = operation if operation in ACTIONS else "read"
        actor = None
        try:
            if operation == "search":
                return self._search(key, **args)
            if operation == "retrieve":
                return self._retrieve(key, **args)
            if operation == "readiness":
                return self._readiness(key, **args)
            with self.transaction():
                actor = self._auth(key, action)
                if operation == "expand":
                    result = self._expand(actor, **args)
                elif operation == "dependencies":
                    result = self._dependencies(actor, **args)
                elif operation == "parts":
                    result = self._parts(actor, **args)
                elif operation == "shared":
                    result = self._shared(actor, **args)
                elif operation == "job":
                    result = self._job(actor, **args)
                elif operation == "inspect":
                    result = self._inspect(actor, **args)
                elif operation in ("restrict", "delete"):
                    result = self._change(actor, operation, **args)
                else:
                    if operation == "contribute":
                        self._auth(key, "read")
                    req = safe_key(args.pop("key"))
                    fp = digest(encode([operation, args]).encode())
                    old = self.one("SELECT * FROM requests WHERE actor=? AND key=?", key, req)
                    if old:
                        self._source(actor, old["source"])
                        if old["fingerprint"] != fp:
                            raise Conflict()
                        result = json.loads(old["response"])
                    else:
                        func = self._submit if operation == "submit" else self._contribute
                        result = func(actor, **args)
                        self.db.execute("INSERT INTO requests VALUES(?,?,?,?,?)",
                                        (key, req, fp, args["source"], encode(result)))
                self._audit(actor, operation, "allow")
                self.changed.notify_all()
                return result
        except (PermissionError, Unavailable, Conflict, FreshnessUnavailable, ValueError, TypeError, KeyError):
            with self.transaction():
                actor = self.one("SELECT * FROM grants WHERE id=?", key)
                self._audit(actor, operation, "deny")
            raise

    def _job(self, actor, job):
        item = self.one("""SELECT j.*,s.name FROM jobs j JOIN sources s ON s.id=j.source
            WHERE j.id=? AND s.space=? AND s.task=? AND s.policy=?""", safe_key(job), *self._scope(actor))
        if not item:
            raise Unavailable()
        self._source(actor, item["name"])
        return {k: item[k] for k in ("state", "revision", "attempts", "error")}

    def _inspect(self, actor, source, revision, chunk=None, captured=False):
        src = self._source(actor, source)
        row = self.one("SELECT content,sha FROM revisions WHERE source=? AND id=?",
                       src["id"], safe_key(revision))
        if not row or digest(row["content"].encode()) != row["sha"]:
            raise Unavailable()
        job = self.one("SELECT state FROM jobs WHERE revision=?", revision)
        content = row["content"]
        if chunk is not None:
            span = self._span(chunk, revision)
            if not span:
                raise Unavailable()
            raw = content.encode()[span["start"]:span["end"]]
            if digest(raw) != span["sha"]:
                raise Unavailable()
            content = raw.decode()
        result = dict(content=content, revision=revision, latest=src["head"], processing=job[0],
                      freshness="current" if src["head"] == revision else "stale")
        if type(captured) is not bool:
            raise ValueError("invalid capture option")
        if captured:
            result["captured"] = []
            if src["head"] == revision and job[0] == "complete":
                current = dict(src, content=row["content"], state=job[0])
                matches = [dict(item, status="unverified") for item in
                           capture.load_captured_claims(self.db, [current])
                           if chunk is None or item["span"] == span["locator"]]
                result["captured"] = matches[:64]
                result["captured_truncated"] = len(matches) > 64
        return result

    def _retrieve(self, key, source, query="", budget=400, mode="progressive", timeout_ms=1000, action=None):
        check_budget(budget)
        if mode not in ("progressive", "strong") or type(timeout_ms) is not int or not 0 <= timeout_ms <= 5000:
            raise ValueError("invalid consistency options")
        if not isinstance(query, str):
            raise ValueError("invalid query")
        deadline = time.monotonic() + timeout_ms/1000
        waited = False
        with self.changed:
            while True:
                actor = self._auth(key, "read")
                src = self._source(actor, source)
                sources = self._visible(actor)
                dep_ids = self._dep_source_ids(src["id"], sources)
                watch = [s for s in sources if s["id"] == src["id"] or s["id"] in dep_ids]
                job = self.one("SELECT state FROM jobs WHERE revision=?", src["head"])
                if waited and time.monotonic() >= deadline:
                    raise FreshnessUnavailable()
                if mode == "progressive" or (job["state"] == "complete"
                                             and all(s["state"] == "complete" for s in watch)):
                    break
                remaining = deadline - time.monotonic()
                if (remaining <= 0 or job["state"] == "failed"
                        or any(s["state"] == "failed" for s in watch) or self.stop.is_set()):
                    raise FreshnessUnavailable()
                waited = True
                self.changed.wait(remaining)
            items = self._items(actor, sources, mode == "strong")
            result = dict(source=source, revision=src["head"], version=src["version"],
                          processing=job["state"], freshness="current" if job["state"] == "complete"
                          else "incomplete", claims=[], truncated=False)
            if action is not None:
                text(action)
                result["approval"] = approvals.decision(
                    self._approval_rules(watch), {s["name"] for s in watch},
                    operation=action, aliases=self.approval_aliases, operations=self.approval_operations)
            warnings = set()
            rows = self.db.execute("""SELECT c.*, g.agent, g.user FROM claims c JOIN grants g ON c.actor=g.id
                WHERE c.source=? ORDER BY (c.revision=?) DESC,c.rowid DESC""", (src["id"], src["head"]))
            for row in rows:
                current = row["revision"] == src["head"]
                if not current and mode == "strong":
                    continue
                if query.casefold() not in row["assertion"].casefold():
                    continue
                info = context.assess_claim(row["id"], items)
                warnings.update(info["warnings"])
                if not info["valid"]:
                    continue
                entry = dict(id=row["id"], assertion=row["assertion"],
                    user=row["user"], agent=row["agent"], conditions=json.loads(row["conditions"]),
                    revision=row["revision"], freshness="current" if current else "stale",
                    validity=info["validity"], status="attributed")
                node = items.get(row["id"])
                if node and node.requires:
                    entry["requires"] = list(node.requires)
                if node and node.conflicts:
                    entry["conflicts"] = list(node.conflicts)
                citation = self.one("SELECT span FROM citations WHERE claim=?", row["id"])
                if citation:
                    entry["chunk"] = citation[0]
                result["claims"].append(entry)
                probe = dict(result, warnings=sorted(warnings)) if warnings else result
                if count(encode(probe)) > budget:
                    result["claims"].pop()
                    result["truncated"] = True
                    break
            if warnings:
                result["warnings"] = sorted(warnings)
            if count(encode(result)) > budget:
                raise ValueError("insufficient budget")
            self._audit(actor, "retrieve", "allow")
            return result

    def _readiness(self, key, *, query=None, source=None, operation=None, action=None,
                   conditions=None, budget=650, mode="strong", strategy="union"):
        op = operation if operation is not None else action
        if query is None and source is None:
            raise ValueError("query or source required")
        if query is not None and not isinstance(query, str):
            raise ValueError("invalid query")
        if query is not None:
            text(query)
        if source is not None:
            safe_key(source)
        if op is not None and (type(op) is not str or not op):
            raise ValueError("invalid operation")
        if conditions is not None and type(conditions) is not list:
            raise ValueError("invalid conditions")
        if mode not in ("progressive", "strong") or strategy not in ("lexical", "bm25", "graph", "rerank", "union"):
            raise ValueError("invalid readiness options")
        check_budget(budget)
        tags = {text(t) for t in conditions or []}
        if source is not None:
            try:
                retrieval = self._retrieve(key, source, query=query or "", budget=budget, mode=mode)
            except Unavailable:
                with self.changed:
                    actor = self.one("SELECT * FROM grants WHERE id=?", key)
                    self._audit(actor, "readiness", "allow")
                return readiness.abstain_response()
            except FreshnessUnavailable:
                with self.changed:
                    actor = self._auth(key, "read")
                    visible = self._visible(actor)
                    stale = sorted({s["name"] for s in visible if s["state"] != "complete"}
                                   | ({source} if any(s["name"] == source for s in visible) else set()))
                    self._audit(actor, "readiness", "allow")
                cited = stale or ["supporting_evidence"]
                return readiness.clarify_response(
                    "refresh_support",
                    cited,
                    f"Support in {', '.join(cited)} is stale or incomplete; can you confirm or refresh the current revision?",
                )
            with self.changed:
                actor = self._auth(key, "read")
                visible = self._visible(actor)
                items = self._items(actor, visible, mode == "strong")
                if "live" in tags:
                    items = self._filter_non_live(visible, items)
                rules = self._approval_rules(visible)
                res = readiness.evaluate_readiness(
                    retrieval=retrieval, items=items, visible=visible, approval_rules=rules,
                    source=source, operation=op, conditions=tags, approval_aliases=self.approval_aliases,
                    approval_operations=self.approval_operations,
                )
                self._audit(actor, "readiness", "allow")
                return res

        try:
            # First identify the relevant support. An unrelated queued job must
            # not prevent this readiness decision. Current evidence is validated below.
            delivery = self._search(key, query, budget=budget, strategy=strategy,
                                    conditions=conditions, mode="progressive")
        except FreshnessUnavailable:
            with self.changed:
                actor = self._auth(key, "read")
                visible = self._visible(actor)
                stale = sorted({s["name"] for s in visible if s["state"] != "complete"})
                self._audit(actor, "readiness", "allow")
            cited = stale or ["supporting_evidence"]
            return readiness.clarify_response(
                "refresh_support",
                cited,
                f"Support in {', '.join(cited)} is stale or incomplete; can you confirm or refresh the current revision?",
            )
        with self.changed:
            actor = self._auth(key, "read")
            visible = self._visible(actor)
            items = self._items(actor, visible, mode == "strong")
            if "live" in tags:
                items = self._filter_non_live(visible, items)
            rules = self._approval_rules(visible)
            res = readiness.evaluate_readiness(
                delivery=delivery, items=items, visible=visible, approval_rules=rules,
                operation=op, conditions=tags, approval_aliases=self.approval_aliases,
                approval_operations=self.approval_operations,
            )
            self._audit(actor, "readiness", "allow")
            return res

    def _approval_rules(self, sources):
        return approvals.load_approvals(self.db, sources, extractor=self.approval_extractor)

    def refresh_approvals(self, token, source):
        """Re-index a current revision without replacing its content or receipts."""
        key = digest(token.encode())
        with self.changed:
            self._auth(key, "submit")
            actor = self._auth(key, "read")
            src = self._source(actor, source)
            record = self.one("""SELECT r.source, r.id AS revision, r.content, r.sha, j.state
                FROM revisions r JOIN jobs j ON j.revision=r.id WHERE r.id=?""", src["head"])
            if not record or record["state"] != "complete":
                raise FreshnessUnavailable()
            if digest(record["content"].encode()) != record["sha"]:
                raise Unavailable()
            extractor = self.approval_extractor
            if not isinstance(extractor, approvals.Extractor):
                raise ValueError("refresh requires the versioned approval extractor")
        extraction = approvals.extract_revision(record, extractor)
        with self.transaction():
            self._auth(key, "submit")
            current = self._source(self._auth(key, "read"), source)
            if (current["head"] != record["revision"] or current["version"] != src["version"]
                    or self.approval_extractor is not extractor):
                raise FreshnessUnavailable()
            approvals.publish(self.db, record["source"], record["revision"], extraction)
        return dict(revision=record["revision"], extraction_failed=bool(extraction[1]["failure"]))

    def _eligible(self, job):
        try:
            actor = self._auth(job["actor"], "submit")
            src = self._source(actor, job["name"])
        except (PermissionError, Unavailable):
            return False
        return src["id"] == job["source"] and src["head"] == job["revision"]

    def run_one(self):
        with self.transaction():
            job = self.one("""SELECT j.*,s.name,r.content,r.sha,f.kind,f.strategy,f.metadata,old.content AS previous FROM jobs j
                JOIN sources s ON s.id=j.source JOIN revisions r ON r.id=j.revision
                LEFT JOIN formats f ON f.revision=r.id LEFT JOIN revisions old ON old.id=r.parent
                WHERE state='pending' ORDER BY queued,j.rowid LIMIT 1""")
            if not job:
                return False
            if not self._eligible(job):
                self.db.execute("UPDATE jobs SET state='failed',error='ineligible' WHERE id=?", (job["id"],))
                self.changed.notify_all()
                return True
            self.db.execute("""UPDATE jobs SET state='running',attempts=attempts+1,started=?
                WHERE id=?""", (time.time(), job["id"]))
        try:
            size, sha = self.processor(job["content"])
            success = (size, sha) == extract(job["content"]) and sha == job["sha"]
            result = ingestion.plan(job["content"], job["kind"] or "text", job["strategy"],
                                    json.loads(job["metadata"] or "{}"), job["previous"])
            approval_rows = approvals.extract_job(job, result, self.approval_extractor) if success else []
            capture_rows = capture.extract_job(job, result) if success else []
        except Exception:
            success = False
        with self.transaction():
            current = self.one("SELECT state,attempts FROM jobs WHERE id=?", job["id"])
            if current["state"] != "running":
                return True
            if not self._eligible(job):
                state, error = "failed", "ineligible"
            elif not success:
                state = "failed" if current["attempts"] >= MAX_ATTEMPTS else "pending"
                error = "processing failed"
            else:
                self.db.execute("INSERT INTO chunks VALUES(?,?,?,?)", (job["revision"], identity(), sha, size))
                catalog.publish(self.db, job, result)
                scope.index_job(self.db, job, result)
                approvals.publish(self.db, job["source"], job["revision"], approval_rows)
                capture.publish(self.db, job["source"], capture_rows)
                state, error = "complete", None
            self.db.execute("UPDATE jobs SET state=?,error=? WHERE id=?", (state, error, job["id"]))
            self.changed.notify_all()
        return True

    def start(self):
        def loop():
            while not self.stop.is_set():
                if not self.run_one():
                    with self.changed:
                        self.changed.wait_for(lambda: self.stop.is_set() or self.one(
                            "SELECT 1 FROM jobs WHERE state='pending'"), timeout=1)
        if self.worker:
            raise RuntimeError("worker already started")
        self.worker = threading.Thread(target=loop, name="squirrel-worker")
        self.worker.start()

    def snapshot(self, token, source):
        """Owner-side bridge to M1, limited to one readable source and its history."""
        with self.changed:
            actor = self._auth(digest(token.encode()), "read")
            src = self._source(actor, source)
            policy = src["policy"]
            rows = [Entity(src["id"], policy, "source", source)]
            blobs, chunks = {}, {}
            for r in self.db.execute("""SELECT r.*,c.id AS chunk,c.size,f.kind,f.strategy FROM revisions r
                LEFT JOIN formats f ON f.revision=r.id
                LEFT JOIN chunks c ON c.revision=r.id WHERE r.source=?""", (src["id"],)):
                blobs[r["sha"]] = r["content"].encode()
                rows.append(Revision(r["id"], policy, src["id"], r["kind"] or "text", r["parent"], r["sha"]))
                if r["chunk"]:
                    whole = None
                    for span in self.db.execute("SELECT * FROM spans WHERE revision=?", (r["id"],)):
                        if span["start"] == 0 and span["end"] == r["size"]:
                            whole = span["id"]
                        rows.append(Chunk(span["id"], policy, r["id"], span["start"], span["end"],
                                          span["locator"], r["strategy"]+"-v1", span["sha"]))
                    chunks[r["id"]] = whole or r["chunk"]
                    if not whole or self.one("SELECT 1 FROM citations WHERE span=?", r["chunk"]):
                        rows.append(Chunk(r["chunk"], policy, r["id"], 0, r["size"], "whole", "text-v1", r["sha"]))
            for r in self.db.execute("""SELECT c.*,g.user,g.agent FROM claims c JOIN grants g
                ON g.id=c.actor WHERE c.source=?""", (src["id"],)):
                rows.append(Claim(r["id"], policy, src["id"], r["assertion"],
                                  r["user"]+"/"+r["agent"], "proposal", tuple(json.loads(r["conditions"])),
                                  validity=r["revision"]))
                citation = self.one("SELECT span FROM citations WHERE claim=?", r["id"])
                part = citation[0] if citation else chunks.get(r["revision"])
                rows.append(Evidence("ref-"+r["id"], policy, r["id"], "unresolved",
                                     part, "Agent citation pending verification", r["revision"]))
            self._audit(actor, "snapshot", "allow")
            return export(src["space"], rows, blobs, policies={policy})
