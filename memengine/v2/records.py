"""One authorized workspace snapshot. Byte ranges are zero-based and half-open."""
import base64
import hashlib
import json
import re
from dataclasses import asdict, dataclass, fields

from ..notes import SECRET, encode, safe_key, text, unique


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


@dataclass(frozen=True)
class Revision:
    id: str
    policy: str
    source: str
    kind: str
    parent: str | None
    sha256: str


@dataclass(frozen=True)
class Chunk:
    id: str
    policy: str
    revision: str
    start: int
    end: int
    locator: str
    parser: str
    sha256: str


@dataclass(frozen=True)
class Entity:
    id: str
    policy: str
    kind: str
    name: str


@dataclass(frozen=True)
class Claim:
    id: str
    policy: str
    subject: str
    assertion: str
    author: str
    kind: str
    conditions: tuple[str, ...] = ()
    exclusions: tuple[str, ...] = ()
    status: str = "attributed"
    validity: str = "unspecified"


@dataclass(frozen=True)
class Evidence:
    id: str
    policy: str
    claim: str
    stance: str
    chunk: str | None
    observation: str
    origin: str


@dataclass(frozen=True)
class Link:
    id: str
    policy: str
    left: str
    relation: str
    right: str
    evidence: tuple[str, ...] = ()
    validity: str = "unspecified"


@dataclass(frozen=True)
class Receipt:
    id: str
    policy: str
    claim: str
    revision: str
    command: str
    exit_code: int
    note_digest: str


TYPES = {t.__name__: t for t in (Revision, Chunk, Entity, Claim, Evidence, Link, Receipt)}
ARRAYS = {"conditions", "exclusions", "evidence"}


def unpack(kind, data):
    cls = TYPES.get(text(kind))
    if cls is None or type(data) is not dict or set(data) != {f.name for f in fields(cls)}:
        raise ValueError("unknown record type or fields")
    values = data.copy()
    for key in ARRAYS.intersection(data):
        if type(data[key]) is not list:
            raise ValueError("expected array")
        values[key] = tuple(data[key])
    return cls(**values)


def validate_fields(row):
    if type(row) not in TYPES.values():
        raise ValueError("unknown record")
    safe_key(row.id)
    safe_key(row.policy)
    for name, value in vars(row).items():
        if name in ARRAYS:
            if type(value) is not tuple or len({text(x) for x in value}) != len(value):
                raise ValueError("expected distinct strings")
        elif name in {"start", "end", "exit_code"}:
            if type(value) is not int:
                raise ValueError("expected integer")
        elif name not in {"parent", "chunk"} or value is not None:
            text(value)


def validate(workspace, rows, blobs):
    safe_key(workspace)
    index = {}
    for row in rows:
        validate_fields(row)
        if row.id in index:
            raise ValueError("duplicate record")
        index[row.id] = row

    def require(key, cls):
        if not isinstance(index.get(key), cls):
            raise ValueError("missing or mistyped reference")
        return index[key]

    revisions = {r.id: r for r in rows if isinstance(r, Revision)}
    if {r.sha256 for r in revisions.values()} != set(blobs):
        raise ValueError("missing or unreferenced content")
    for key, raw in blobs.items():
        if type(raw) is not bytes or digest(raw) != key:
            raise ValueError("corrupt original")
        if SECRET.search(raw.decode("utf-8", errors="ignore")):
            raise ValueError("possible credential in source")
    visited = set()
    for rev in revisions.values():
        chain = set()
        while rev.id not in visited:
            if rev.id in chain:
                raise ValueError("revision cycle")
            chain.add(rev.id)
            if rev.parent is None:
                break
            parent = require(rev.parent, Revision)
            if parent.source != rev.source:
                raise ValueError("foreign parent")
            rev = parent
        visited.update(chain)

    for row in rows:
        if isinstance(row, Chunk):
            rev = require(row.revision, Revision)
            raw = blobs[rev.sha256]
            if row.policy != rev.policy or not 0 <= row.start < row.end <= len(raw):
                raise ValueError("invalid chunk policy or range")
            if digest(raw[row.start:row.end]) != row.sha256:
                raise ValueError("corrupt excerpt")
        elif isinstance(row, Claim):
            require(row.subject, Entity)
            if row.status not in ("attributed", "hypothesis", "unverified", "verified", "disputed"):
                raise ValueError("invalid trust status")
        elif isinstance(row, Evidence):
            require(row.claim, Claim)
            if row.stance not in ("supports", "opposes", "unresolved"):
                raise ValueError("invalid stance")
            if row.chunk is None:
                if row.stance != "unresolved":
                    raise ValueError("missing excerpt")
            else:
                chunk = require(row.chunk, Chunk)
                if row.policy != chunk.policy:
                    raise ValueError("evidence policy mismatch")
        elif isinstance(row, Link):
            require(row.left, (Entity, Claim))
            require(row.right, (Entity, Claim))
            if row.left == row.right:
                raise ValueError("self link")
            for key in row.evidence:
                require(key, Evidence)
        elif isinstance(row, Receipt):
            claim = require(row.claim, Claim)
            if row.policy != claim.policy or not re.fullmatch("[0-9a-f]{64}", row.note_digest):
                raise ValueError("invalid receipt")
    # V1 receipts are historical attestations. Bind them to the original bytes.
    originals = {(r.source, r.sha256) for r in revisions.values() if r.kind == "v1-markdown"}
    for row in rows:
        if isinstance(row, Receipt) and (row.claim, row.note_digest) not in originals:
            raise ValueError("receipt missing original note")
    supported = {r.claim for r in rows if isinstance(r, Evidence) and r.stance == "supports"}
    if any(isinstance(r, Claim) and r.status == "verified" and r.id not in supported for r in rows):
        raise ValueError("verified claim lacks support")
    return index


def records(rows):
    return [{"type": type(r).__name__, "data": asdict(r)} for r in sorted(rows, key=lambda r: r.id)]


def manifest(workspace, rows, blobs):
    validate(workspace, rows, blobs)
    return encode(dict(version=2, workspace=workspace, records=records(rows),
                       originals=sorted(blobs)))


def restore(raw, blobs):
    data = json.loads(raw, object_pairs_hook=unique)
    if type(data) is not dict or type(data.get("version")) is not int or data["version"] != 2:
        raise ValueError("unsupported manifest version")
    if set(data) != {"version", "workspace", "records", "originals"}:
        raise ValueError("unknown manifest fields")
    if type(data["records"]) is not list or data["originals"] != sorted(blobs):
        raise ValueError("invalid manifest")
    rows = []
    for item in data["records"]:
        if type(item) is not dict or set(item) != {"type", "data"}:
            raise ValueError("invalid record envelope")
        rows.append(unpack(item["type"], item["data"]))
    validate(data["workspace"], rows, blobs)
    return data["workspace"], rows


def export(workspace, rows, blobs, *, policies):
    """Administrative full snapshot only. Never silently drop restricted dependencies."""
    rows = list(rows)
    if not isinstance(policies, (set, frozenset)) or not {r.policy for r in rows} <= policies:
        raise PermissionError("incomplete export authorization")
    raw = manifest(workspace, rows, blobs)
    return encode(dict(manifest=json.loads(raw), sha256=digest(raw.encode()),
                       blobs={k: base64.b64encode(v).decode() for k, v in blobs.items()})).encode()


def load(package):
    obj = json.loads(package, object_pairs_hook=unique)
    if type(obj) is not dict or set(obj) != {"manifest", "sha256", "blobs"}:
        raise ValueError("invalid package")
    raw = encode(obj["manifest"])
    if digest(raw.encode()) != obj["sha256"] or type(obj["blobs"]) is not dict:
        raise ValueError("manifest mismatch")
    if any(type(v) is not str for v in obj["blobs"].values()):
        raise ValueError("invalid binary encoding")
    blobs = {k: base64.b64decode(v, validate=True)
             for k, v in obj["blobs"].items()}
    return *restore(raw, blobs), blobs
