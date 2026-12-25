"""Save-time scope classification and storage (raw text only, zero benchmark hints)."""
import re

SCHEMA = """
CREATE TABLE IF NOT EXISTS source_scopes(
    source TEXT, revision TEXT, span TEXT, scope TEXT, origin TEXT,
    PRIMARY KEY(source, revision, span));
CREATE INDEX IF NOT EXISTS scopes_by_source ON source_scopes(source, revision);
"""

_NON_LIVE = re.compile(
    r"\b("
    r"training(?:\s+only)?|practice(?:\s+only)?|rehearsal|sandbox(?:\s+only)?|"
    r"archive[ds]?|historical|sample\s+\d+|"
    r"(?:archive|training|practice|test|demo|example|sandbox)\s+sample|"
    r"template|dry[- ]run|"
    r"demo(?:\s+only)?|mock(?:\s+only)?|staging|deprecated|obsolete|"
    r"superseded|example\s+only|test\s+fixture|walkthrough\s+only|for\s+illustration"
    r")\b",
    re.IGNORECASE,
)

_LIVE = re.compile(
    r"\b("
    r"live(?:\s+plan|\s+workspace|\s+rule|\s+instructions?)?|"
    r"production(?:\s+instructions?|\s+plan|\s+only)?|"
    r"active\s+rollout|current\s+(?:policy|plan|instructions?)|"
    r"authoritative(?:\s+plan|\s+policy)?|operational\s+plan"
    r")\b",
    re.IGNORECASE,
)


def classify_scope(content):
    """Classify text into 'non_live', 'live', or 'unknown'.

    When both non-live and live cues appear (e.g., 'training copy of production plan'),
    non_live wins so practice/sandbox copies are never treated as live instructions.
    """
    if not isinstance(content, str) or not content.strip():
        return "unknown"
    if _NON_LIVE.search(content):
        return "non_live"
    if _LIVE.search(content):
        return "live"
    return "unknown"


def index_job(db, job, result):
    """Persist save-time scope tags for each span of a newly completed revision."""
    raw = job["content"].encode()
    sid = job["source"]
    rev = job["revision"]
    db.execute("DELETE FROM source_scopes WHERE source=?", (sid,))
    for part in result.spans:
        body = raw[part.start:part.end].decode(errors="replace")
        tag = classify_scope(body)
        db.execute(
            "INSERT OR REPLACE INTO source_scopes VALUES(?,?,?,?,?)",
            (sid, rev, part.locator, tag, "extracted"),
        )


def remove(db, sid):
    db.execute("DELETE FROM source_scopes WHERE source=?", (sid,))


def load_scopes(db, visible_sources):
    """Return (by_locator, all_non_live) for readable current sources only."""
    if not visible_sources:
        return {}, set()
    by_id = {s["id"]: s["name"] for s in visible_sources}
    placeholders = ",".join("?" for _ in by_id)
    by_locator = {}
    grouped = {}
    for row in db.execute(
        f"SELECT source, revision, span, scope FROM source_scopes WHERE source IN ({placeholders})",
        tuple(by_id),
    ):
        name = by_id[row["source"]]
        by_locator[(name, row["revision"], row["span"])] = row["scope"]
        grouped.setdefault((name, row["revision"]), []).append(row["scope"])
    # Old workspaces and restricted owner views can lack derived rows.
    # Reconstruct tags from authorized current spans without changing storage.
    for src in visible_sources:
        key = (src["name"], src["head"])
        if key in grouped:
            continue
        raw = src["content"].encode()
        for start, end, locator in db.execute(
                "SELECT start,end,locator FROM spans WHERE revision=?", (src["head"],)):
            tag = classify_scope(raw[start:end].decode())
            by_locator[(*key, locator)] = tag
            grouped.setdefault(key, []).append(tag)
    # Whole-document attributed claims lack a span locator; mark non_live when every span is non_live.
    all_non_live = {key for key, tags in grouped.items() if tags and all(t == "non_live" for t in tags)}
    return by_locator, all_non_live
