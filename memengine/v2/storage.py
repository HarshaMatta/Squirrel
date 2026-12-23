"""M1 local snapshot stores. One immutable workspace per directory."""
import fcntl
import json
import os
import re
import sqlite3
from collections import defaultdict
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile

from ..notes import encode, safe_key, unique
from .records import Chunk, Claim, digest, export, load, manifest, restore


@contextmanager
def staged(path):
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        pending = Path(tmp.name)
    try:
        yield pending
        with pending.open("rb") as stream:
            os.fsync(stream.fileno())
        os.replace(pending, path)
    finally:
        pending.unlink(missing_ok=True)


def atomic(path, raw):
    with staged(path) as pending:
        pending.write_bytes(raw)


class SnapshotStore:
    def __init__(self, folder: Path, workspace: str):
        self.workspace = safe_key(workspace)
        self.root = folder.resolve()
        if folder.is_symlink() or any((p / ".git").exists() for p in self.root.parents):
            raise ValueError("use a private directory outside Git")
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        info = self.root.stat()
        if info.st_uid != os.getuid() or info.st_mode & 0o077 or (self.root / ".git").exists():
            raise PermissionError("store must be private")
        if (self.root / self.foreign).exists():
            raise ValueError("wrong snapshot backend")
        self._by_subject = defaultdict(list)
        self._index = {}
        self._blobs = {}
        self._reload()

    def _read(self):
        raise NotImplementedError

    def _publish(self, raw):
        raise NotImplementedError

    def _reload(self):
        raw = self._read()
        if raw is None:
            return
        header = json.loads(raw, object_pairs_hook=unique)
        if not isinstance(header, dict) or type(header.get("originals")) is not list:
            raise ValueError("invalid stored manifest")
        blobs = {}
        for key in header["originals"]:
            if not isinstance(key, str) or not re.fullmatch("[0-9a-f]{64}", key):
                raise ValueError("invalid content key")
            path = self.root / key
            if path.is_symlink():
                raise ValueError("unsafe original")
            blobs[key] = path.read_bytes()
        workspace, rows = restore(raw, blobs)
        if workspace != self.workspace:
            raise ValueError("workspace mismatch")
        self._index = {r.id: r for r in rows}
        self._by_subject.clear()
        for row in rows:
            if isinstance(row, Claim):
                self._by_subject[row.subject].append(row)
        self._blobs = blobs

    def install(self, package: bytes) -> bool:
        """Validate first. The manifest is the publication point. No grant is imported."""
        workspace, rows, blobs = load(package)
        if workspace != self.workspace:
            raise ValueError("workspace mismatch")
        raw = manifest(workspace, rows, blobs)
        fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            if (self.root / self.foreign).exists():
                raise ValueError("wrong snapshot backend")
            prior = self._read()
            if prior is not None:
                if prior != raw:
                    raise ValueError("immutable snapshot conflict")
                self._reload()
                return False
            for key, content in blobs.items():
                atomic(self.root / key, content)
            self._publish(raw)
            os.fsync(fd)
            self._reload()
            return True
        finally:
            os.close(fd)

    def __len__(self):
        return len(self._index)

    def dump(self, *, policies=frozenset()):
        return export(self.workspace, list(self._index.values()), self._blobs, policies=policies)

    def resolve(self, key, revision, *, policies=frozenset()):
        if not isinstance(policies, (set, frozenset)):
            raise TypeError("expected a policy set")
        row = self._index.get(key)
        if not isinstance(row, Chunk) or row.revision != revision or row.policy not in policies:
            return None
        return self._blobs[self._index[revision].sha256][row.start:row.end]

    def applicable(self, subject, conditions, *, policies=frozenset()):
        """Exact applicability check for parity tests, not a ranking or verification engine."""
        if not isinstance(policies, (set, frozenset)):
            raise TypeError("expected a policy set")
        entity = self._index.get(subject)
        if entity is None or entity.policy not in policies:
            return []
        return sorted(r.id for r in self._by_subject.get(subject, ())
                      if r.policy in policies
                      and set(r.conditions) <= conditions and not conditions.intersection(r.exclusions))


class MarkdownStore(SnapshotStore):
    foreign = "catalog.sqlite"

    def _read(self):
        path = self.root / "snapshot.md"
        if path.is_symlink():
            raise ValueError("unsafe manifest")
        if not path.exists():
            return None
        header, sep, body = path.read_bytes().decode().partition("\n---\n")
        if not header.startswith("---\n") or not sep or digest(body.encode()) != header[4:]:
            raise ValueError("corrupt Markdown snapshot")
        return body

    def _publish(self, raw):
        atomic(self.root / "snapshot.md", f"---\n{digest(raw.encode())}\n---\n{raw}".encode())


class SQLiteStore(SnapshotStore):
    foreign = "snapshot.md"

    def _read(self):
        path = self.root / "catalog.sqlite"
        if path.is_symlink():
            raise ValueError("unsafe database")
        if not path.exists():
            return None
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='snapshot'").fetchone():
                raise ValueError("missing catalog")
            items = db.execute("SELECT header, checksum FROM snapshot").fetchall()
            if len(items) != 1:
                raise ValueError("missing snapshot")
            item = items[0]
            data = json.loads(item[0], object_pairs_hook=unique)
            data["records"] = []
            for key, record in db.execute("SELECT id,data FROM records ORDER BY id"):
                row = json.loads(record, object_pairs_hook=unique)
                if row["data"]["id"] != key:
                    raise ValueError("record ID mismatch")
                data["records"].append(row)
            raw = encode(data)
            if digest(raw.encode()) != item[1]:
                raise ValueError("corrupt SQLite snapshot")
            return raw

    def _publish(self, raw):
        data = json.loads(raw)
        rows = data.pop("records")
        with staged(self.root / "catalog.sqlite") as pending:
            self._build(pending, raw, data, rows)

    @staticmethod
    def _build(path, raw, data, rows):
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE records(id TEXT PRIMARY KEY, data TEXT NOT NULL)")
            db.execute("CREATE TABLE snapshot(header TEXT NOT NULL, checksum TEXT NOT NULL)")
            db.executemany("INSERT INTO records VALUES (?,?)",
                           [(r["data"]["id"], encode(r)) for r in rows])
            db.execute("INSERT INTO snapshot VALUES (?,?)", (encode(data), digest(raw.encode())))
