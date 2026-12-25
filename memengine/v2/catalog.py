"""Additive M3 tables. M2 revisions without adapter metadata retain whole-text semantics."""
import json

from ..notes import encode, safe_key, text
from .ingestion import chunk_id
from .records import digest

SCHEMA = """
CREATE TABLE IF NOT EXISTS formats(
 revision TEXT PRIMARY KEY, kind TEXT, strategy TEXT, metadata TEXT, diagnostics TEXT);
CREATE TABLE IF NOT EXISTS private_sources(source TEXT PRIMARY KEY, actor TEXT);
CREATE TABLE IF NOT EXISTS spans(
 id TEXT PRIMARY KEY, revision TEXT, start INTEGER, end INTEGER, locator TEXT, sha TEXT, label TEXT);
CREATE INDEX IF NOT EXISTS by_revision ON spans(revision,start);
CREATE TABLE IF NOT EXISTS citations(claim TEXT PRIMARY KEY, span TEXT);
CREATE TABLE IF NOT EXISTS decisions(revision TEXT, code TEXT, PRIMARY KEY(revision,code));
CREATE TABLE IF NOT EXISTS dependencies(
 target TEXT, target_revision TEXT, origin TEXT, original_revision TEXT, author TEXT,
 assertion TEXT, conditions TEXT, original_sha TEXT, PRIMARY KEY(target,origin,assertion,conditions));
CREATE TABLE IF NOT EXISTS rules(
 actor TEXT, name TEXT, code TEXT, assertion TEXT, PRIMARY KEY(actor,name,code));
"""


def publish(db, job, result):
    revision = job["revision"]
    raw = job["content"].encode()
    db.execute("UPDATE formats SET diagnostics=? WHERE revision=?",
               (encode(result.diagnostics), revision))
    for part in result.spans:
        db.execute("INSERT INTO spans VALUES(?,?,?,?,?,?,?)", (
            chunk_id(revision, job["strategy"], part), revision, part.start, part.end,
            part.locator, digest(raw[part.start:part.end]), part.label))
    if job["kind"] in ("conversation", "activity"):
        for line in job["content"].splitlines():
            code = json.loads(line).get("decision")
            if code:
                db.execute("INSERT OR IGNORE INTO decisions VALUES(?,?)", (revision, code))


def remove(db, sid):
    for table in ("spans", "formats", "decisions"):
        db.execute(f"DELETE FROM {table} WHERE revision IN (SELECT id FROM revisions WHERE source=?)", (sid,))
    db.execute("DELETE FROM citations WHERE claim IN (SELECT id FROM claims WHERE source=?)", (sid,))
    db.execute("""DELETE FROM rules WHERE actor IN (SELECT actor FROM private_sources WHERE source=?)
        AND name=(SELECT name FROM sources WHERE id=?)""", (sid, sid))
    db.execute("DELETE FROM private_sources WHERE source=?", (sid,))


class Catalog:
    def retain_for(self, token, source, claim, target):
        """Owner-approved, narrow exception for an active dependency in this policy."""
        with self.transaction():
            actor = self._auth(digest(token.encode()), "read")
            origin = self._source(actor, source)
            work = self._source(actor, target)
            if (source == target or origin["restricted"] or work["restricted"]
                    or self.one("SELECT 1 FROM private_sources WHERE source IN (?,?)",
                                origin["id"], work["id"])):
                raise PermissionError()
            row = self.one("""SELECT c.*,r.sha,g.user FROM claims c JOIN revisions r ON c.revision=r.id
                JOIN grants g ON g.id=c.actor WHERE c.id=? AND c.source=? AND c.revision=?""",
                safe_key(claim), origin["id"], origin["head"])
            if not row:
                raise ValueError("expected current claim")
            self.db.execute("INSERT OR REPLACE INTO dependencies VALUES(?,?,?,?,?,?,?,?)",
                            (work["id"], work["head"], origin["id"], origin["head"], row["user"],
                             row["assertion"], row["conditions"], row["sha"]))
            self._audit(actor, "retain_for", "allow")

    def _dependencies(self, actor, source):
        work = self._source(actor, source)
        results = []
        for dep in self.db.execute("""SELECT d.* FROM dependencies d JOIN sources s ON s.id=d.origin
                WHERE d.target=? AND d.target_revision=? AND s.restricted=0
                AND (s.deleted=1 OR s.head<>d.original_revision)""", (work["id"], work["head"])):
            # Exact matches are leads only. A second report cannot verify the first.
            matches = self.db.execute("""SELECT DISTINCT s.name FROM claims c JOIN sources s
                ON s.id=c.source AND s.head=c.revision JOIN grants g ON g.id=c.actor
                JOIN revisions r ON r.id=c.revision JOIN jobs j ON j.revision=c.revision
                WHERE s.space=? AND s.task=? AND s.policy=? AND s.deleted=0 AND s.restricted=0
                AND s.id NOT IN (?,?) AND NOT EXISTS (SELECT 1 FROM private_sources p WHERE p.source=s.id)
                AND c.assertion=? AND c.conditions=? AND g.user<>? AND r.sha<>? AND j.state='complete'
                ORDER BY s.name""", (*self._scope(actor), dep["origin"], work["id"], dep["assertion"],
                                      dep["conditions"], dep["author"], dep["original_sha"]))
            results.append(dict(needed_by=source, revision=work["head"], status="unverified",
                                freshness="stale", processing="checked", assertion=dep["assertion"],
                                conditions=json.loads(dep["conditions"]), candidates=[r[0] for r in matches]))
        return results

    def disclosure_rule(self, token, source, code, assertion):
        """Owner pipe only. Never interpolate a submitted field into approved wording."""
        with self.transaction():
            actor = self._auth(digest(token.encode()), "submit")
            key = actor["id"], safe_key(source), safe_key(code)
            if assertion is None:
                self.db.execute("DELETE FROM rules WHERE actor=? AND name=? AND code=?", key)
            else:
                self.db.execute("INSERT OR REPLACE INTO rules VALUES(?,?,?,?)", (*key, text(assertion)))
            if hasattr(self, "hybrid"):
                grant_ids = [r[0] for r in self.db.execute(
                    "SELECT id FROM grants WHERE space=? AND task=? AND policy=?", self._scope(actor))]
                self.hybrid.invalidate_source(None, grant_ids)
            self._audit(actor, "disclosure_rule", "allow")

    def _shared(self, actor):
        # Each rule is bound to one submitting grant, logical source and decision code.
        # Visibility follows the head pointer, so stale, deleted and restricted rows vanish immediately.
        rows = self.db.execute("""SELECT DISTINCT r.assertion FROM sources s
            JOIN private_sources p ON p.source=s.id JOIN decisions d ON d.revision=s.head
            JOIN rules r ON r.actor=p.actor AND r.name=s.name AND r.code=d.code
            JOIN grants g ON g.id=p.actor AND g.active=1
            JOIN rights u ON u.user=g.user AND u.space=g.space AND u.task=g.task AND u.policy=g.policy
            WHERE s.space=? AND s.task=? AND s.policy=? AND s.deleted=0 AND s.restricted=0
              AND instr(u.actions,'"submit"')>0 ORDER BY r.assertion""", self._scope(actor))
        return [dict(assertion=row[0], status="attributed", evidence="restricted",
                     freshness="current", revision="restricted", processing="complete") for row in rows]

    def _parts(self, actor, source, revision, offset=0):
        src = self._source(actor, source)
        if type(offset) is not int or offset < 0:
            raise ValueError("invalid offset")
        info = self.one("""SELECT j.state, f.* FROM revisions r JOIN jobs j ON j.revision=r.id
            LEFT JOIN formats f ON f.revision=r.id WHERE r.source=? AND r.id=?""",
                        src["id"], safe_key(revision))
        if not info:
            from .service import Unavailable
            raise Unavailable()
        if info["kind"] is None and info["state"] == "complete":
            legacy = self.one("""SELECT id,0 AS start,size AS end,'whole' AS locator,sha,'' AS label
                FROM chunks WHERE revision=?""", revision)
            data = [legacy] if legacy and not offset else []
        else:
            data = self.db.execute("""SELECT id,start,end,locator,sha,label FROM spans
            WHERE revision=? ORDER BY start,end,id LIMIT 65 OFFSET ?""", (revision, offset)).fetchall()
        return dict(revision=revision, latest=src["head"], processing=info["state"],
                    freshness="current" if revision == src["head"] else "stale",
                    diagnostics=json.loads(info["diagnostics"] or "[]"),
                    kind=info["kind"] or "text", strategy=info["strategy"] or "whole",
                    parts=[dict(r) for r in data[:64]], next_offset=offset+64 if len(data)>64 else None)
