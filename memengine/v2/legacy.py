"""Read a quiescent V1 vault without opening Vault or triggering journal recovery."""
import json

from ..graph import Graph
from ..notes import Note, safe_key, unique
from .records import Chunk, Claim, Entity, Evidence, Link, Receipt, Revision, digest, export


def migrate(root, workspace, policy, *, policies):
    if not isinstance(policies, (set, frozenset)) or policy not in policies:
        raise PermissionError("unauthorized source")
    if root.is_symlink() or any((root / name).is_symlink() for name in ("notes", "receipts")):
        raise ValueError("unsafe vault")
    if not (root / "notes").is_dir() or (root / ".publish-v1").exists():
        raise ValueError("need a complete, recovered V1 vault")
    rows, blobs, notes = [], {}, {}
    for path in sorted((root / "notes").glob("*.md")):
        if path.is_symlink():
            raise ValueError("unexpected symlink")
        raw = path.read_bytes()
        note = Note.parse(raw.decode())
        if note.id != path.stem:
            raise ValueError("note identity mismatch")
        notes[note.id] = note
        key = digest(raw)
        blobs[key] = raw
        rows.extend([
            Revision("r-" + key[:48], policy, note.id, "v1-markdown", None, key),
            Chunk("c-" + key[:48], policy, "r-" + key[:48], 0, len(raw), "whole note", "v1", key),
            Entity("e-" + key[:48], policy, "v1-note", note.summary),
            Claim(note.id, policy, "e-" + key[:48], note.body, note.author, note.kind,
                  note.conditions, status="unverified"),
        ])
        rows.append(Evidence("n-" + key[:48], policy, note.id, "supports", "c-" + key[:48],
                             "V1 recorded this assertion", note.id))
        for i, ref in enumerate(note.sources):
            rows.append(Evidence(f"s-{key[:48]}-{i}", policy, note.id, "unresolved",
                                 None, ref, note.id))
        edges = [(e.relation, e.target) for e in note.edges]
        edges.extend(("derived_from", target) for target in note.derived_from)
        for i, (relation, target) in enumerate(edges):
            rows.append(Link(f"l-{key[:48]}-{i}", policy, note.id, relation, target))
    Graph(notes)
    for path in sorted((root / "receipts").glob("*.json")):
        if path.is_symlink():
            raise ValueError("unexpected symlink")
        data = json.loads(path.read_bytes(), object_pairs_hook=unique)
        if not isinstance(data, dict) or set(data) != {"note", "digest", "command", "revision", "exit_code"}:
            raise ValueError("invalid V1 receipt")
        note = notes.get(safe_key(data["note"]))
        if note is None or note.digest() != data["digest"]:
            raise ValueError("receipt does not match V1 note")
        rows.append(Receipt("p-" + safe_key(path.stem), policy, note.id, data["revision"],
                            data["command"], data["exit_code"], data["digest"]))
    return export(workspace, rows, blobs, policies=policies)
