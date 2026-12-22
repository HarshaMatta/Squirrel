"""Private local files are authoritative. SQLite is a disposable search index."""
import json
import os
import sqlite3
import stat
from contextlib import closing
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

from .notes import Note, encode, safe_key, text, unique


def publish(path: Path, raw: str) -> None:
    # Hard link publishes the complete record without replacing an existing key.
    with NamedTemporaryFile(dir=path.parent) as tmp:
        tmp.write(raw.encode())
        tmp.flush()
        os.fsync(tmp.fileno())
        os.link(tmp.name, path)


class Vault:
    def __init__(self, root: Path):
        if root.is_symlink():
            raise ValueError("vault must be a private directory")
        self.root = root.resolve()
        if (self.root.is_relative_to(Path(__file__).resolve().parents[1])
                or any((p / ".git").exists() for p in (self.root, *self.root.parents))):
            raise ValueError("keep local vault outside source repositories")
        for path in (self.root, self.root / "notes", self.root / "receipts", self.root / "outcomes"):
            path.mkdir(mode=0o700, parents=True, exist_ok=True)
            info = path.stat()
            if path.is_symlink() or stat.S_IMODE(info.st_mode) & 0o077 or info.st_uid != os.getuid():
                raise PermissionError("vault directories must be private and owner-controlled")

    def read(self, key: str) -> Note:
        path = self.root / "notes" / (safe_key(key) + ".md")
        if path.is_symlink():
            raise ValueError("unexpected symlink")
        note = Note.parse(path.read_bytes().decode())
        if note.id != key:
            raise ValueError("note identity mismatch")
        return note

    def notes(self) -> dict[str, Note]:
        return {p.stem: self.read(p.stem) for p in sorted((self.root / "notes").glob("*.md"))}

    def write(self, note: Note) -> None:
        for key in note.derived_from:
            self.read(key)
        for edge in note.edges:
            target = self.read(edge.target)
            if edge.relation == "SUPERSEDES" and set(note.conditions) != set(target.conditions):
                raise ValueError("use IMPROVES_ON for narrower scope")
        publish(self.root / "notes" / (note.id + ".md"), note.markdown())

    def record(self, category: str, data: dict) -> str:
        if category not in {"receipts", "outcomes"}:
            raise ValueError("unknown record")
        key = uuid4().hex
        publish(self.root / category / (key + ".json"), encode(data))
        return key

    def receipt(self, key: str, revision: str, command: str, exit_code: int) -> str:
        note = self.read(key)
        if type(exit_code) is not int:
            raise ValueError("invalid exit code")
        return self.record("receipts", dict(note=key, digest=note.digest(), revision=text(revision),
                                           command=text(command), exit_code=exit_code))

    def outcome(self, key: str, retrieval: str, result: str) -> str:
        if result not in {"helpful", "unused", "harmful"}:
            raise ValueError("unknown outcome")
        return self.record("outcomes", dict(note=key, digest=self.read(key).digest(),
                                           retrieval=safe_key(retrieval), result=result))

    def statuses(self, revision: str) -> dict[str, str]:
        notes = self.notes()
        states = {key: "PROPOSED" for key in notes}
        for path in sorted((self.root / "receipts").glob("*.json")):
            if path.is_symlink():
                raise ValueError("unexpected symlink")
            row = json.loads(path.read_bytes(), object_pairs_hook=unique)
            if (not isinstance(row, dict) or set(row) != {
                    "note", "digest", "revision", "command", "exit_code"}
                    or type(row["exit_code"]) is not int):
                raise ValueError("bad receipt")
            key = safe_key(row["note"])
            text(row["command"])
            text(row["revision"])
            if row["exit_code"] == 0:
                if row["digest"] == notes[key].digest() and row["revision"] == text(revision):
                    states[key] = "VERIFIED"
                elif states[key] != "VERIFIED":
                    states[key] = "UNCONFIRMED"
        return states

    def rebuild(self) -> int:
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
            os.replace(path, target)
        finally:
            path.unlink(missing_ok=True)
        return len(notes)

    def lookup(self, query: str) -> list[str]:
        """Literal substring lookup. Stale indexes are rejected until rebuilt."""
        path = self.root / "index.sqlite"
        if path.is_symlink() or not path.is_file():
            raise ValueError("run rebuild first")
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            if dict(db.execute("SELECT id,digest FROM notes")) != {
                    key: n.digest() for key, n in self.notes().items()}:
                raise ValueError("stale index, run rebuild")
            return [key for key, in db.execute(
                "SELECT id FROM notes WHERE instr(content, ?) > 0 ORDER BY id",
                (text(query).casefold(),))]
