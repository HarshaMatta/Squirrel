"""Private local files are authoritative. SQLite is a disposable search index."""
import fcntl
import hashlib
import json
import os
import sqlite3
import stat
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

from .baselines import terms
from .graph import Graph
from .notes import Note, encode, safe_key, text, unique


def evidence_revision(revision: str, paths: list[Path]) -> str:
    """Bind a revision to files explicitly supplied by the operator on each call.

    Never open a path received through a note or an untrusted receipt.
    """
    text(revision)
    if not paths:
        return revision
    entries = {}
    for path in paths:
        if path.is_symlink() or not path.is_file() or path.name in entries:
            raise ValueError("evidence requires distinct regular filenames")
        with path.open("rb") as stream:
            entries[path.name] = hashlib.file_digest(stream, "sha256").hexdigest()
    return "snapshot-" + hashlib.sha256(encode([revision, entries]).encode()).hexdigest()


def publish(path: Path, raw: str) -> None:
    # Hard link publishes the complete record without replacing an existing key.
    with NamedTemporaryFile(dir=path.parent) as tmp:
        tmp.write(raw.encode())
        tmp.flush()
        os.fsync(tmp.fileno())
        os.link(tmp.name, path)
    # S4 hardening: fsync parent directory so the new directory entry is durable on POSIX.
    dir_flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
    dir_fd = os.open(path.parent, dir_flags)
    try:
        os.fsync(dir_fd)
    finally:
        os.close(dir_fd)


class Vault:
    def __init__(self, root: Path):
        if root.is_symlink():
            raise ValueError("vault must be a private directory")
        self.root = root.resolve()
        if (self.root.is_relative_to(Path(__file__).resolve().parents[1])
                or any((p / ".git").exists() for p in (self.root, *self.root.parents))):
            raise ValueError("keep local vault outside source repositories")
        for path in (self.root, self.root / "notes", self.root / "receipts", self.root / "outcomes", self.root / "retrievals"):
            path.mkdir(mode=0o700, parents=True, exist_ok=True)
            info = path.stat()
            if path.is_symlink() or stat.S_IMODE(info.st_mode) & 0o077 or info.st_uid != os.getuid():
                raise PermissionError("vault directories must be private and owner-controlled")

    @contextmanager
    def _locked(self):
        # All cooperating note readers/writers serialize through the vault directory.
        fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            journal = self.root / ".publish-v1"
            if journal.is_symlink():
                raise ValueError("invalid journal")
            if journal.exists():
                self._recover(journal, fd)
            yield journal, fd
        finally:
            os.close(fd)

    def _recover(self, journal, fd):
        data = json.loads(journal.read_bytes(), object_pairs_hook=unique)
        if not isinstance(data, list) or not data:
            raise ValueError("invalid transaction")
        notes = [Note.parse(raw) for raw in data]
        pending = self._prepare(notes)
        for note in pending:
            publish(self.root / "notes" / (note.id + ".md"), note.markdown())
        # A prior crash may have left linked but unsynced entries.
        directory = os.open(self.root / "notes", os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
        journal.unlink()
        os.fsync(fd)

    def _prepare(self, notes):
        known = self._notes()
        pending = []
        for note in notes:
            if Note.parse(note.markdown()) != note:
                raise ValueError("lossy projection")
            if note.id in known:
                if known[note.id] != note:
                    raise ValueError("id collision")
                continue
            known[note.id] = note
            pending.append(note)
        Graph(known)
        return pending

    def batch(self, notes, *, apply=False):
        if type(apply) is not bool:
            raise ValueError("explicit apply required")
        with self._locked() as (journal, fd):
            pending = self._prepare(notes)
            if pending and apply:
                # Durable publication decision. Failures after this point roll forward.
                publish(journal, encode([n.markdown() for n in pending]))
                self._recover(journal, fd)
            return [n.id for n in pending]

    def read(self, key: str) -> Note:
        with self._locked():
            return self._read(key)

    def _read(self, key: str) -> Note:
        path = self.root / "notes" / (safe_key(key) + ".md")
        if path.is_symlink():
            raise ValueError("unexpected symlink")
        note = Note.parse(path.read_bytes().decode())
        if note.id != key:
            raise ValueError("note identity mismatch")
        return note

    def notes(self) -> dict[str, Note]:
        with self._locked():
            return self._notes()

    def _notes(self):
        return {p.stem: self._read(p.stem) for p in sorted((self.root / "notes").glob("*.md"))}

    def write(self, note: Note) -> None:
        with self._locked():
            if not self._prepare([note]):
                raise FileExistsError(note.id)
            publish(self.root / "notes" / (note.id + ".md"), note.markdown())

    def _record(self, category: str, data: dict) -> str:
        if category not in {"receipts", "outcomes", "retrievals"}:
            raise ValueError("unknown record")
        key = uuid4().hex
        publish(self.root / category / (key + ".json"), encode(data))
        return key

    def issue_retrieval(self, retrieval: str, revision: str, returned_ids: list[str] | tuple[str, ...],
                        requester: str, *, channel: str = "pull") -> str:
        """S5 owner decision: persist an immutable issued retrieval record to bind outcomes."""
        rkey = safe_key(retrieval)
        text(revision)
        text(requester)
        if channel not in {"push", "pull"}:
            raise ValueError("unknown channel")
        returned = {}
        for nid in returned_ids:
            safe_key(nid)
            if nid in returned:
                raise ValueError(f"duplicate note id in retrieval: {nid}")
            returned[nid] = self.read(nid).digest()
        data = dict(retrieval=rkey, revision=revision, requester=requester,
                    channel=channel, returned=returned)
        publish(self.root / "retrievals" / (rkey + ".json"), encode(data))
        return rkey

    def read_retrieval(self, retrieval: str) -> dict:
        rkey = safe_key(retrieval)
        path = self.root / "retrievals" / (rkey + ".json")
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"unissued retrieval: {rkey}")
        row = json.loads(path.read_bytes(), object_pairs_hook=unique)
        if not isinstance(row, dict) or set(row) != {"retrieval", "revision", "requester", "channel", "returned"}:
            raise ValueError("malformed retrieval record")
        if row["retrieval"] != rkey:
            raise ValueError("retrieval identity mismatch")
        return row

    def receipt(self, key: str, revision: str, command: str, exit_code: int,
                *, expected_digest: str | None = None) -> str:
        note = self.read(key)
        digest = note.digest()
        if not isinstance(expected_digest, str) or not expected_digest.strip():
            raise ValueError(f"receipt for {key} requires expected_digest binding")
        if digest != expected_digest:
            raise ValueError(f"note digest changed for {key}")
        if type(exit_code) is not int:
            raise ValueError("invalid exit code")
        return self._record("receipts", dict(note=key, digest=digest, revision=text(revision),
                                           command=text(command), exit_code=exit_code))

    def outcome(self, key: str, retrieval: str, result: str, requester: str | None = None,
                *, revision: str | None = None, require_issued: bool = True) -> str:
        if result not in {"helpful", "unused", "harmful"}:
            raise ValueError("unknown outcome")
        note = self.read(key)
        digest = note.digest()
        rkey = safe_key(retrieval)
        if require_issued:
            if requester is None or revision is None:
                raise ValueError("issued outcome requires requester and revision")
            issued = self.read_retrieval(rkey)
            if issued["requester"] != text(requester):
                raise ValueError("outcome requester mismatch")
            if issued["revision"] != text(revision):
                raise ValueError("outcome revision mismatch")
            if key not in issued["returned"]:
                raise ValueError(f"note {key} was not returned in retrieval {rkey}")
            if issued["returned"][key] != digest:
                raise ValueError(f"note {key} digest mismatch for retrieval {rkey}")
        data = dict(note=key, digest=digest, retrieval=rkey,
                    requester=text(requester) if requester is not None else None, result=result)
        record_id = hashlib.sha256(encode([key, rkey]).encode()).hexdigest()
        publish(self.root / "outcomes" / (record_id + ".json"), encode(data))
        return record_id

    def _records(self, category):
        for path in sorted((self.root / category).glob("*.json")):
            if path.is_symlink():
                raise ValueError("unexpected symlink")
            row = json.loads(path.read_bytes(), object_pairs_hook=unique)
            if not isinstance(row, dict):
                raise ValueError("invalid record")
            yield row

    def statuses(self, revision: str, *, notes=None) -> dict[str, str]:
        text(revision)
        if notes is None:
            notes = self.notes()
        states = {key: "PROPOSED" for key in notes}
        failures = set()
        for row in self._records("receipts"):
            if (set(row) != {"note", "digest", "revision", "command", "exit_code"}
                    or type(row["exit_code"]) is not int):
                raise ValueError("bad receipt")
            key = safe_key(row["note"])
            text(row["command"])
            text(row["revision"])
            if key not in notes:
                raise ValueError(f"orphan receipt for missing note: {key}")
            current = row["digest"] == notes[key].digest() and row["revision"] == revision
            if row["exit_code"] == 0:
                if current:
                    states[key] = "VERIFIED"
                elif states[key] != "VERIFIED":
                    states[key] = "UNCONFIRMED"
            elif current:
                failures.add(key)
        for key in failures:
            if states[key] == "VERIFIED":
                states[key] = "UNCONFIRMED"
        return states

    def advice(self, revision: str, *, require_issued: bool = True) -> dict:
        """Surface evidence for human review. Never mutate routing or verification."""
        notes = self.notes()
        states = self.statuses(revision, notes=notes)
        counts = {key: dict(helpful=0, unused=0, harmful=0, cross_author=0) for key in notes}
        seen = set()
        for row in self._records("outcomes"):
            if set(row) != {"note", "digest", "retrieval", "result", "requester"}:
                raise ValueError("bad outcome")
            key = safe_key(row["note"])
            if key not in notes:
                raise ValueError(f"orphan outcome for missing note: {key}")
            pair = (key, safe_key(row["retrieval"]))
            if pair in seen or row["result"] not in {"helpful", "unused", "harmful"}:
                raise ValueError("duplicate or invalid outcome")
            seen.add(pair)
            if row["digest"] != notes[key].digest():
                continue
            if require_issued:
                rpath = self.root / "retrievals" / (pair[1] + ".json")
                if not rpath.exists() and not rpath.is_symlink():
                    # Historical unbound outcome preserved on disk; never influences promotion/demotion.
                    continue
                issued = self.read_retrieval(pair[1])
                if (issued["revision"] != revision
                        or issued["requester"] != row["requester"]
                        or issued["returned"].get(key) != row["digest"]):
                    continue
            counts[key][row["result"]] += 1
            if (row["result"] == "helpful" and row["requester"] is not None
                    and text(row["requester"]) != notes[key].author):
                counts[key]["cross_author"] += 1
        result = {}
        for key, values in counts.items():
            action = "keep"
            if values["harmful"] + values["unused"] >= 3:
                action = "review_demotion"
            elif states[key] == "VERIFIED" and values["cross_author"] and not values["harmful"]:
                action = "review_promotion"
            result[key] = dict(**values, status=states[key], action=action)
        return result

    def rebuild(self, *, full_text: bool = False) -> int:
        notes = self.notes()
        target = self.root / "index.sqlite"
        with NamedTemporaryFile(dir=self.root, delete=False) as tmp:
            path = Path(tmp.name)
        try:
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("CREATE TABLE notes (id TEXT PRIMARY KEY, digest TEXT, content TEXT)")
                db.executemany("INSERT INTO notes VALUES (?,?,?)", [
                    (key, n.digest(), (n.summary + "\n" + n.body).casefold())
                    for key, n in notes.items()])
                if full_text:
                    db.execute("CREATE VIRTUAL TABLE search USING fts5(id UNINDEXED, content)")
                    db.execute("INSERT INTO search SELECT id,content FROM notes")
            os.replace(path, target)
            dir_flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
            dir_fd = os.open(self.root, dir_flags)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
        finally:
            path.unlink(missing_ok=True)
        return len(notes)

    def lookup(self, query: str, *, full_text: bool = False) -> list[str]:
        """Literal substring or explicit FTS5 lookup. Stale indexes are rejected until rebuilt."""
        path = self.root / "index.sqlite"
        if path.is_symlink() or not path.is_file():
            raise ValueError("run rebuild first")
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            # S3 hardening: verify id, digest, AND derived content match authoritative Markdown.
            expected = {
                key: (n.digest(), (n.summary + "\n" + n.body).casefold())
                for key, n in self.notes().items()
            }
            actual = {
                row[0]: (row[1], row[2])
                for row in db.execute("SELECT id,digest,content FROM notes")
            }
            if actual != expected:
                raise ValueError("stale index, run rebuild")
            if full_text:
                if not db.execute("SELECT 1 FROM sqlite_master WHERE name='search'").fetchone():
                    raise ValueError("run rebuild --fts first")
                fts_rows = {row[0]: row[1] for row in db.execute("SELECT id,content FROM search")}
                if fts_rows != {k: v[1] for k, v in expected.items()}:
                    raise ValueError("stale or corrupt fts index, run rebuild --fts")
                # Quote literal terms. User text cannot become a MATCH expression.
                expression = " OR ".join(f'"{t}"' for t in sorted(set(terms(text(query)))) if t.strip("_"))
                if not expression:
                    return []
                return [key for key, in db.execute(
                    "SELECT id FROM search WHERE search MATCH ? ORDER BY rank, id", (expression,))]
            return [key for key, in db.execute(
                "SELECT id FROM notes WHERE instr(content, ?) > 0 ORDER BY id",
                (text(query).casefold(),))]
