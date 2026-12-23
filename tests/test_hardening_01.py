"""Role A hardening tests: M2, S3, S4, G3, B2, C1, concurrency, durability, and property-based DAG invariance."""
from __future__ import annotations

import concurrent.futures
from contextlib import closing
import random
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from memengine.graph import Graph
from memengine.notes import Edge, Note, compress
from memengine.retrieval import search
from memengine.vault import Vault
from tests.test_vault import example


class RoleAHardening(unittest.TestCase):
    def setUp(self):
        td = TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)
        self.v = Vault(self.root)

    def test_m2_reject_string_conditions_and_spheres(self):
        a = example("a", conditions=("a",), spheres=("data",))
        self.v.write(a)
        self.v.receipt("a", "r", "test", 0, expected_digest=a.digest())
        # Bare string must NOT split into {"d", "a", "t"}!
        with self.assertRaises(ValueError):
            search(self.v, "CSV", "r", conditions="data")
        with self.assertRaises(ValueError):
            search(self.v, "CSV", "r", spheres="data")
        with self.assertRaises(ValueError):
            search(self.v, "CSV", "r", conditions=b"a")
        # Proper single-element collections behave accurately
        self.assertEqual(search(self.v, "CSV", "r", conditions=["data"])["cards"], [])
        self.assertEqual([c["id"] for c in search(self.v, "CSV", "r", conditions=["a"])["cards"]], ["a"])

    def test_s3_logical_content_tamper_and_fts_corruption_detected(self):
        self.v.write(example("a"))
        self.v.rebuild(full_text=True)
        # 1. Tamper ONLY derived content column while keeping (id, digest) intact!
        with closing(sqlite3.connect(self.root / "index.sqlite")) as db, db:
            db.execute("UPDATE notes SET content = 'bogus' WHERE id = 'a'")
        with self.assertRaisesRegex(ValueError, "stale"):
            self.v.lookup("bom")
        # Rebuild restores clean state
        self.v.rebuild(full_text=True)
        self.assertEqual(self.v.lookup("csv", full_text=True), ["a"])
        # 2. Delete FTS5 row while leaving notes table intact!
        with closing(sqlite3.connect(self.root / "index.sqlite")) as db, db:
            db.execute("DELETE FROM search WHERE id = 'a'")
        with self.assertRaisesRegex(ValueError, "fts"):
            self.v.lookup("csv", full_text=True)
        # 3. Interrupted os.replace preserves previous valid index
        self.v.rebuild(full_text=True)
        with patch("memengine.vault.os.replace", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.v.rebuild(full_text=True)
        self.assertEqual(self.v.lookup("csv", full_text=True), ["a"])

    def test_s4_orphan_receipt_and_outcome_typed_errors(self):
        a = example("a")
        self.v.write(a)
        self.v.receipt("a", "r", "test", 0, expected_digest=a.digest())
        self.v.issue_retrieval("ev1", "r", ["a"], "bob")
        self.v.outcome("a", "ev1", "helpful", "bob", revision="r")
        (self.root / "notes/a.md").unlink()
        with self.assertRaisesRegex(ValueError, "orphan receipt"):
            self.v.statuses("r")
        # Remove receipts to test standalone orphan outcome detection in advice()
        for rf in (self.root / "receipts").glob("*.json"):
            rf.unlink()
        with self.assertRaisesRegex(ValueError, "orphan outcome"):
            self.v.advice("r")

    def test_s4_expected_digest_toctou_guard(self):
        self.v.write(example("a"))
        good = self.v.read("a").digest()
        with self.assertRaisesRegex(ValueError, "digest changed"):
            self.v.receipt("a", "r", "test", 0, expected_digest="0" * 64)
        self.v.receipt("a", "r", "test", 0, expected_digest=good)
        self.assertEqual(self.v.statuses("r")["a"], "VERIFIED")

    def test_s4_concurrent_same_key_writes_one_winner(self):
        note = example("race")
        results = []

        def attempt():
            try:
                Vault(self.root).write(note)
                return "ok"
            except FileExistsError:
                return "exists"

        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
            results = list(ex.map(lambda _: attempt(), range(8)))
        self.assertEqual(results.count("ok"), 1)
        self.assertEqual(results.count("exists"), 7)
        self.assertEqual(self.v.read("race"), note)

    def test_b2_benign_bearer_prose_vs_real_credentials(self):
        # Benign security prose passes
        n = Note("b1", "Fact", "alice", "one", "Token audit", "Token audit logs redact bearer prefixes cleanly.", ("src",))
        self.v.write(n)
        self.assertEqual(self.v.read("b1").id, "b1")
        # Real bearer token shapes AND lookalike prefix trick stay strictly BLOCKED
        for bad in ("Bearer example", "Bearer eyJhbGciOiJIUzI1NiJ9", "redact Bearer sk_live_1234567890", "Authorization: Bearer abc123"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                Note("b2", "Fact", "alice", "one", "Bad", bad, ("src",))

    def test_c1_late_failed_turn_invalidates_prior_resolution(self):
        turns = [
            {"id": "t1", "role": "resolution", "text": "Use alpha", "conditions": ["v1"]},
            {"id": "t2", "role": "failed", "text": "alpha failed in prod", "conditions": []},
        ]
        with self.assertRaisesRegex(ValueError, "no explicit resolution"):
            compress("n1", turns, "alice", "one")
        # A subsequent resolution succeeds with the new fix only
        turns.append({"id": "t3", "role": "resolution", "text": "Use beta", "conditions": ["v1"]})
        note = compress("n1", turns, "alice", "one")
        self.assertEqual(note.body, "Use beta")
        self.assertEqual(note.sources, ("t3",))

    def test_g3_oversize_conflict_and_deps_omitted_diagnostics(self):
        # 4-way conflict exceeds 3-card ceiling -> explicit oversize_conflicts diagnostic
        self.v.write(example("c0"))
        self.v.receipt("c0", "r", "ok", 0, expected_digest=self.v.read("c0").digest())
        for i in range(1, 4):
            self.v.write(example(f"c{i}", edges=(Edge("CONTRADICTS", "c0"),)))
            self.v.receipt(f"c{i}", "r", "ok", 0, expected_digest=self.v.read(f"c{i}").digest())
        res = search(self.v, "CSV", "r", budget=99999)
        self.assertEqual(res["cards"], [])
        self.assertTrue(res["oversize_conflicts"])
        # Omitted prerequisite diagnostic at hops=0
        td2 = TemporaryDirectory()
        self.addCleanup(td2.cleanup)
        v2 = Vault(Path(td2.name))
        v2.write(Note("dep", "Fact", "a", "x", "unrelated dep", "dep body", ("s",)))
        v2.write(Note("par", "Fix", "a", "x", "CSV alpha", "use alpha", ("s",), edges=(Edge("DEPENDS_ON", "dep"),)))
        v2.receipt("dep", "r", "ok", 0, expected_digest=v2.read("dep").digest())
        v2.receipt("par", "r", "ok", 0, expected_digest=v2.read("par").digest())
        r0 = search(v2, "alpha", "r", hops=0)
        # Hardening 02 G3 owner decision: mandatory prerequisites accompany dependent notes atomically
        self.assertEqual(sorted(c["id"] for c in r0["cards"]), ["dep", "par"])
        self.assertEqual(r0["deps_omitted"], {})
        r1 = search(v2, "alpha", "r", hops=1)
        self.assertEqual(r1["deps_omitted"], {})
        # Tight budget withholds the entire bundle instead of delivering par without dep
        rt = search(v2, "alpha", "r", hops=0, budget=r0["tokens"] - 1)
        self.assertEqual(rt["cards"], [])
        self.assertIn("par", rt["incomplete_bundles"])

    def test_property_dag_permutation_and_rename_invariance(self):
        rng = random.Random(20261222)
        for trial in range(50):
            n = rng.randint(3, 7)
            ids = [f"n{i}" for i in range(n)]
            notes = {}
            for i, nid in enumerate(ids):
                edges = []
                if i > 0 and rng.random() < 0.7:
                    prev = rng.choice(ids[:i])
                    rel = rng.choice(["SUPERSEDES", "IMPROVES_ON", "DEPENDS_ON"])
                    conds = ("v1",) if rel == "IMPROVES_ON" else ()
                    if rel == "SUPERSEDES":
                        conds = notes[prev].conditions
                    edges.append(Edge(rel, prev))
                    notes[nid] = Note(nid, "Fix", "a", "x", f"s {nid}", f"b {nid}", ("src",), conditions=conds, edges=tuple(edges))
                else:
                    notes[nid] = Note(nid, "Fix", "a", "x", f"s {nid}", f"b {nid}", ("src",))
            states = {nid: "VERIFIED" if rng.random() < 0.85 else "PROPOSED" for nid in ids}
            cond_ctx = {"v1"} if rng.random() < 0.5 else set()
            ref_active = Graph(notes).active(states, cond_ctx)
            # Test shuffled insertion order
            perm = list(ids)
            rng.shuffle(perm)
            shuf_notes = {k: notes[k] for k in perm}
            self.assertEqual(Graph(shuf_notes).active(states, cond_ctx), ref_active, f"trial {trial} order drift")
            # Test bijective renaming
            renamed_ids = [f"r{len(ids)-1-i}_{rng.randint(10,99)}" for i in range(n)]
            rmap = dict(zip(ids, renamed_ids))
            r_notes = {
                rmap[k]: Note(
                    rmap[k], nt.kind, nt.author, nt.agent, nt.summary, nt.body, nt.sources,
                    conditions=nt.conditions,
                    edges=tuple(Edge(e.relation, rmap[e.target]) for e in nt.edges),
                )
                for k, nt in notes.items()
            }
            r_states = {rmap[k]: st for k, st in states.items()}
            self.assertEqual(Graph(r_notes).active(r_states, cond_ctx), {rmap[k] for k in ref_active}, f"trial {trial} rename drift")

    def test_schema_version_and_malformed_front_matter(self):
        self.v.write(example("a"))
        raw = (self.root / "notes/a.md").read_text()
        with self.assertRaises(ValueError):
            Note.parse(raw.replace('"version":1', '"version":99'))
        with self.assertRaises(ValueError):
            Note.parse('---\n{"version":1,"version":1}\n---\nbody')
        with self.assertRaises(ValueError):
            Note.parse("no front matter at all")
        with self.assertRaises(ValueError):
            Note.parse(raw + "\x00")


if __name__ == "__main__":
    unittest.main()
