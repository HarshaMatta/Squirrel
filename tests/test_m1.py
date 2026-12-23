import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from memengine.notes import Edge, Note
from memengine.v2.legacy import migrate
from memengine.v2.records import (
    Chunk, Claim, Entity, Evidence, Link, Receipt, Revision, digest, export, load, validate,
)
from memengine.v2.storage import MarkdownStore, SQLiteStore
from memengine.vault import Vault

STORES = (MarkdownStore, SQLiteStore)
ALL = {"private", "team"}


def example():
    # Synthetic schema probes only. Never read any M0 held-out inputs.
    rows, blobs = [], {}
    for key, kind, body, condition, exclusion in [
        ("code", "repository", "Use BOM", "legacy", "modern"),
        ("venue", "agreement", "Limit capacity to 80", "indoors", "outdoors"),
    ]:
        prefix = "Café\r\n".encode()
        raw = prefix + body.encode() + b"\r\n"
        blobs[digest(raw)] = raw
        rows.extend([
            Revision(key, "private", key, kind, None, digest(raw)),
            Chunk(key+"-part", "private", key, len(prefix), len(raw)-2, "section 1",
                  "plain-v1", digest(body.encode())),
            Entity(key+"-item", "team", kind, key),
            Claim(key+"-rule", "team", key+"-item", body, "tester", "constraint",
                  (condition,), (exclusion,), "verified"),
            Evidence(key+"-proof", "private", key+"-rule", "supports", key+"-part",
                     "observed", key),
            Link(key+"-link", "team", key+"-rule", "applies_to", key+"-item", (key+"-proof",)),
        ])
    return rows, blobs


class Contract(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.rows, self.blobs = example()
        self.package = export("demo", self.rows, self.blobs, policies=ALL)

    def test_interoperability_and_rebinding(self):
        for i, cls in enumerate(STORES):
            path = self.root / str(i)
            first = cls(path, "demo")
            self.assertTrue(first.install(self.package))
            reopened = cls(path, "demo")
            self.assertFalse(reopened.install(self.package))
            self.assertEqual(reopened.dump(policies=ALL), self.package)
            with self.assertRaises(PermissionError):
                reopened.dump(policies={"team"})
            with self.assertRaises(ValueError):
                cls(path, "other")
            other = STORES[1-i](self.root / f"copy{i}", "demo")
            other.install(reopened.dump(policies=ALL))
            for key, expected, yes, no in [("code", b"Use BOM", "legacy", "modern"),
                                           ("venue", b"Limit capacity to 80", "indoors", "outdoors")]:
                for store in (first, reopened, other):
                    self.assertIsNone(store.resolve(key+"-part", key))
                    self.assertIsNone(store.resolve(key+"-part", key, policies={"team"}))
                    self.assertIsNone(store.resolve(key+"-part", "wrong", policies=ALL))
                    self.assertEqual(store.resolve(key+"-part", key, policies=ALL), expected)
                    self.assertFalse(store.applicable(key+"-item", {yes}))
                    self.assertFalse(store.applicable(key+"-item", set(), policies=ALL))
                    self.assertFalse(store.applicable(key+"-item", {yes, no}, policies=ALL))
                    self.assertEqual(store.applicable(key+"-item", {yes}, policies={"team"}),
                                     [key+"-rule"])

    def test_import_is_atomic_and_immutable(self):
        for cls in STORES:
            path = self.root / cls.__name__
            store = cls(path, "demo")
            with patch.object(store, "_publish", side_effect=OSError):
                with self.assertRaises(OSError):
                    store.install(self.package)
            self.assertEqual(len(cls(path, "demo")), 0)
            with ThreadPoolExecutor(4) as pool:
                results = list(pool.map(lambda _: cls(path, "demo").install(self.package), range(4)))
            self.assertEqual(sum(results), 1)
            with self.assertRaisesRegex(ValueError, "conflict"):
                store.install(export("demo", [], {}, policies=ALL))
            self.assertEqual(cls(path, "demo").dump(policies=ALL), self.package)

    def test_content_corruption_and_backend_mismatch(self):
        for i, cls in enumerate(STORES):
            path = self.root / str(i)
            cls(path, "demo").install(self.package)
            with self.assertRaises(ValueError):
                STORES[1-i](path, "demo")
            (path / next(iter(self.blobs))).write_bytes(b"tampered")
            with self.assertRaisesRegex(ValueError, "corrupt original"):
                cls(path, "demo")

    def test_manifest_corruption(self):
        MarkdownStore(self.root, "demo").install(self.package)
        md = self.root / "snapshot.md"
        md.write_bytes(md.read_bytes().replace(b"legacy", b"modern"))
        with self.assertRaises(ValueError):
            MarkdownStore(self.root, "demo")
        path = self.root / "sql"
        SQLiteStore(path, "demo").install(self.package)
        with closing(sqlite3.connect(path / "catalog.sqlite")) as db, db:
            db.execute("DELETE FROM records WHERE id='venue-link'")
        with self.assertRaises(ValueError):
            SQLiteStore(path, "demo")

    def test_validation(self):
        rev, part, entity, claim, evidence, link = self.rows[:6]
        for bad in [replace(rev, parent="venue"), replace(rev, parent="code"),
                    replace(part, end=1000), replace(part, policy="team"), replace(part, start=True),
                    replace(part, revision="venue"), replace(part, sha256="bad"),
                    replace(claim, subject="missing"), replace(claim, status="trusted"),
                    replace(evidence, stance="opposes"), replace(link, evidence=("missing",))]:
            with self.subTest(row=bad), self.assertRaises(ValueError):
                validate("demo", [bad if r.id == bad.id else r for r in self.rows], self.blobs)
        with self.assertRaises(ValueError):
            validate("demo", self.rows + [entity], self.blobs)
        secret = b"api_key=example"
        with self.assertRaisesRegex(ValueError, "credential"):
            export("demo", [replace(rev, sha256=digest(secret))], {digest(secret): secret}, policies=ALL)

    def test_version_and_unknown_fields(self):
        from memengine.notes import encode
        for mutate in [lambda m: m.update(version=3), lambda m: m.update(unknown=True),
                       lambda m: m["records"][0]["data"].update(extra=True)]:
            obj = json.loads(self.package)
            mutate(obj["manifest"])
            obj["sha256"] = digest(encode(obj["manifest"]).encode())
            with self.assertRaises(ValueError):
                load(encode(obj))
        with self.assertRaises(ValueError):
            MarkdownStore(self.root, "other").install(self.package)

    def test_revision_addressing(self):
        raw = b"Use UTF-8"
        key = digest(raw)
        self.rows.extend([Revision("later", "private", "code", "repository", "code", key),
                          Chunk("new", "private", "later", 0, len(raw), "file", "v2", key)])
        self.blobs[key] = raw
        store = MarkdownStore(self.root, "demo")
        store.install(export("demo", self.rows, self.blobs, policies=ALL))
        self.assertIsNone(store.resolve("code-part", "later", policies=ALL))
        self.assertEqual(store.resolve("new", "later", policies=ALL), raw)
        self.assertEqual(store.resolve("code-part", "code", policies=ALL), b"Use BOM")

    def test_legacy_is_read_only(self):
        vault = Vault(self.root / "v1")
        a = Note("a", "Fact", "Ada", "one", "Summary", "Legacy export", ("opaque",))
        b = replace(a, id="b", conditions=("modern",), derived_from=("a",),
                    edges=(Edge("IMPROVES_ON", "a"),))
        vault.batch([a, b], apply=True)
        vault.receipt("a", "rev", "test", 0, expected_digest=a.digest())

        def snapshot():
            return {p: p.read_bytes() for p in vault.root.rglob("*") if p.is_file()}

        before = snapshot()
        package = migrate(vault.root, "demo", "private", policies=ALL)
        self.assertEqual(before, snapshot())
        self.assertEqual(package, migrate(vault.root, "demo", "private", policies=ALL))
        _, rows, blobs = load(package)
        self.assertIn(a.markdown().encode(), blobs.values())
        self.assertEqual([r.note_digest for r in rows if isinstance(r, Receipt)], [a.digest()])
        self.assertEqual({r.relation for r in rows if isinstance(r, Link)}, {"IMPROVES_ON", "derived_from"})
        self.assertEqual([r.conditions for r in rows if isinstance(r, Claim)], [(), ("modern",)])
        self.assertTrue(all(r.status == "unverified" for r in rows if isinstance(r, Claim)))
        self.assertEqual(sum(isinstance(r, Evidence) and r.chunk is None for r in rows), 2)
        (vault.root / "notes/a.md").write_text(replace(a, body="Changed").markdown())
        with self.assertRaisesRegex(ValueError, "receipt"):
            migrate(vault.root, "demo", "private", policies=ALL)
        (vault.root / ".publish-v1").write_text("[]")
        with self.assertRaisesRegex(ValueError, "recovered"):
            migrate(vault.root, "demo", "private", policies=ALL)

    def test_transfer_cli(self):
        import subprocess
        import sys
        vault = Vault(self.root / "legacy")
        vault.write(Note("a", "Fact", "A", "one", "Example", "data", ("source",)))
        original = self.root / "in.json"
        copy = self.root / "out.json"
        path = self.root / "store"

        def run(action, folder, package, *flags):
            return subprocess.check_output([sys.executable, "-m", "tools.m1_transfer",
                                            action, "demo", folder, package, *flags])

        run("convert", vault.root, original, "--policy", "private")
        self.assertEqual(original.stat().st_mode & 0o777, 0o600)
        self.assertEqual(run("install", path, original, "--backend", "sqlite"), b"Installed\n")
        self.assertEqual(run("install", path, original, "--backend", "sqlite"), b"Already installed\n")
        run("export", path, copy, "--backend", "sqlite", "--policy", "private")
        self.assertEqual(original.read_bytes(), copy.read_bytes())

    def test_process_exit_across_publication(self):
        import subprocess
        import sys
        script = """
import os, sys
from pathlib import Path
from memengine.v2.storage import MarkdownStore, SQLiteStore
store = dict(md=MarkdownStore, sql=SQLiteStore)[sys.argv[1]](Path(sys.argv[2]), "demo")
publish = store._publish
def crash(raw):
    if sys.argv[3] == "after":
        publish(raw)
    os._exit(73)
store._publish = crash
store.install(sys.stdin.buffer.read())
"""
        for cls, key in zip(STORES, ("md", "sql")):
            for phase in ("before", "after"):
                path = self.root / (key + phase)
                result = subprocess.run([sys.executable, "-c", script, key, path, phase],
                                        input=self.package)
                self.assertEqual(result.returncode, 73)
                recovered = cls(path, "demo")
                self.assertEqual(len(recovered), len(self.rows) if phase == "after" else 0)
                self.assertEqual(recovered.install(self.package), phase == "before")
                self.assertEqual(recovered.dump(policies=ALL), self.package)
