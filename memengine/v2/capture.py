"""Save-time clause-level claim extraction (raw text only, never self-authorizing).

Extracted rows live in `source_claims` and never populate `claims` or grant
`attributed` receipts. All reads strictly filter to authorized current heads.
"""
import json
import re

from ..notes import encode
from . import scope
from .records import digest

SCHEMA = """
CREATE TABLE IF NOT EXISTS source_claims(
    id TEXT PRIMARY KEY,
    source TEXT,
    revision TEXT,
    span TEXT,
    assertion TEXT,
    polarity TEXT,
    negated INTEGER,
    scope TEXT,
    conditions TEXT,
    uncertain INTEGER,
    origin TEXT
);
CREATE INDEX IF NOT EXISTS claims_by_source ON source_claims(source, revision);
"""

_NEGATION = re.compile(
    r"\b(?:"
    r"not|never|no|none|neither|nor|cannot|can't|won't|don't|doesn't|didn't|"
    r"shouldn't|mustn't|isn't|aren't|wasn't|weren't|without|forbid(?:den|s)?|"
    r"prohibit(?:ed|s)?|disallow(?:ed|s)?|do\s+not|must\s+not|should\s+not|"
    r"fail(?:ed|s)?|failure|broken|unable"
    r")\b",
    re.IGNORECASE,
)

_UNCERTAIN = re.compile(
    r"\b(?:"
    r"maybe|perhaps|might|may|could|possibly|probably|unclear|unknown|unsure|"
    r"tentative|proposed|preliminary|draft|wip|work\s+in\s+progress|"
    r"approx(?:imately)?|seemingly|apparently|unconfirmed|pending|tbd|"
    r"disputed|unapproved"
    r")\b",
    re.IGNORECASE,
)

_CONDITIONS = re.compile(
    r"\b("
    r"(?:only\s+(?:if|when|after|for)|if|when|unless|until|without|"
    r"provided(?:\s+that)?|after|before)\s+[^,.;!?]+"
    r")",
    re.IGNORECASE,
)


def extract_claims(content, *, kind="text", span_label="", exit_code=None):
    """Extract clause-level claims preserving polarity, negation, scope, conditions, and uncertainty."""
    if not isinstance(content, str) or not content.strip():
        return []
    out = []
    for raw_clause in re.findall(r"[^.!?\n;]+[?!.\n;]*", content):
        has_question = "?" in raw_clause
        clause = raw_clause.strip(" \t\r\n.!?;")
        if not clause:
            continue
        negated = bool(_NEGATION.search(clause)) or (
            exit_code is not None and exit_code != 0
        ) or span_label in ("failure", "reported_failure")
        conditions = sorted({
            " ".join(m.group(1).strip(" \t\r\n,.").split()).casefold()
            for m in _CONDITIONS.finditer(clause)
            if m.group(1).strip(" \t\r\n,.")
        })
        uncertain = has_question or bool(_UNCERTAIN.search(clause)) or span_label == "attempt"
        out.append(dict(
            assertion=clause,
            polarity="negative" if negated else "positive",
            negated=negated,
            scope=scope.classify_scope(clause),
            conditions=conditions,
            uncertain=uncertain,
            origin="capture-v1",
        ))
    return out


def _span_claims(body, kind, span_label):
    if kind in ("conversation", "activity"):
        items = []
        for line in body.splitlines():
            if not line.strip():
                continue
            obj = json.loads(line)
            items.extend(extract_claims(
                obj.get("text", ""),
                kind=kind,
                span_label=span_label,
                exit_code=obj.get("exit_code"),
            ))
        return items
    return extract_claims(body, kind=kind, span_label=span_label)


def extract_job(job, result):
    """Extract save-time source_claims rows for a newly completed revision."""
    raw = job["content"].encode()
    sid = job["source"]
    rev = job["revision"]
    kind = job["kind"] or "text"
    rows = []
    for part in result.spans:
        body = raw[part.start:part.end].decode(errors="replace")
        for idx, item in enumerate(_span_claims(body, kind, part.label)):
            cid = digest(f"{sid}:{rev}:{part.locator}:{idx}:{item['assertion']}".encode())
            rows.append((
                cid,
                sid,
                rev,
                part.locator,
                item["assertion"],
                item["polarity"],
                int(item["negated"]),
                item["scope"],
                encode(item["conditions"]),
                int(item["uncertain"]),
                item["origin"],
            ))
    return rows


def publish(db, sid, rows):
    remove(db, sid)
    db.executemany("INSERT INTO source_claims VALUES(?,?,?,?,?,?,?,?,?,?,?)", rows)


def remove(db, sid):
    db.execute("DELETE FROM source_claims WHERE source=?", (sid,))


def load_captured_claims(db, visible_sources):
    """Return captured claims for readable current heads only without writing during reads."""
    if not visible_sources:
        return []
    by_id = {s["id"]: s["name"] for s in visible_sources}
    heads = {s["id"]: s["head"] for s in visible_sources}
    placeholders = ",".join("?" for _ in by_id)
    out = []
    tagged = set()
    for row in db.execute(
        f"SELECT id, source, revision, span, assertion, polarity, negated, scope, conditions, uncertain, origin "
        f"FROM source_claims WHERE source IN ({placeholders}) ORDER BY rowid",
        tuple(by_id),
    ):
        if row["revision"] != heads[row["source"]]:
            continue
        name = by_id[row["source"]]
        tagged.add(name)
        out.append(dict(
            id=row["id"],
            source=name,
            revision=row["revision"],
            span=row["span"],
            assertion=row["assertion"],
            polarity=row["polarity"],
            negated=bool(row["negated"]),
            scope=row["scope"],
            conditions=json.loads(row["conditions"]),
            uncertain=bool(row["uncertain"]),
            origin=row["origin"],
        ))
    for src in visible_sources:
        if src["name"] in tagged or src["state"] != "complete":
            continue
        raw = src["content"].encode()
        parts = db.execute(
            "SELECT start, end, locator, label FROM spans WHERE revision=? ORDER BY start",
            (src["head"],),
        ).fetchall()
        fmt = db.execute("SELECT kind FROM formats WHERE revision=?", (src["head"],)).fetchone()
        kind = fmt["kind"] if fmt and fmt["kind"] else "text"
        for start, end, locator, label in parts or [(0, len(raw), "whole", "")]:
            body = raw[start:end].decode(errors="replace")
            for idx, item in enumerate(_span_claims(body, kind, label)):
                cid = digest(f"{src['id']}:{src['head']}:{locator}:{idx}:{item['assertion']}".encode())
                out.append(dict(item, id=cid, source=src["name"], revision=src["head"], span=locator))
    return out
