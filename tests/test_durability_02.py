"""Hardening 02: G2 fallback, G3 atomic bundles, S5 outcome integrity, B6 budget, and durability fault injection."""
from __future__ import annotations

import concurrent.futures
import json
import os
import random
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from memengine.baselines import count
from memengine.graph import Graph
from memengine.notes import Edge, Note
from memengine.retrieval import SearchSession, search
from memengine.vault import Vault
from tests.test_vault import example


def spec_active_lfp(notes: dict[str, Note], states: dict[str, str], conditions: set[str]) -> set[str]:
    """Independent mathematical reference specification for G2 (least fixed point, no Graph.order)."""
    retired = set()
    for k, n in notes.items():
        if any(
            states[c] == "VERIFIED" and set(notes[c].conditions) <= conditions
            for c, cn in notes.items()
            if any(e.relation == "SUPERSEDES" and e.target == k for e in cn.edges)
        ):
            retired.add(k)

    deps_ok: set[str] = set()
    changed = True
    while changed:
        changed = False
        for k, n in notes.items():
            if k in deps_ok or k in retired or states[k] != "VERIFIED":
                continue
            reqs = {e.target for e in n.edges if e.relation == "DEPENDS_ON"}
            if reqs <= deps_ok:
                deps_ok.add(k)
                changed = True

    usable: set[str] = set()
    changed = True
    while changed:
        changed = False
        for k, n in notes.items():
            if k in usable or k not in deps_ok:
                continue
            reqs = {e.target for e in n.edges if e.relation == "DEPENDS_ON"}
            if set(n.conditions) <= conditions and reqs <= usable:
                usable.add(k)
                changed = True
    replaced: set[str] = set()
    changed = True
    while changed:
        changed = False
        for k in notes:
            if k in replaced:
                continue
            imp_children = [
                c for c, cn in notes.items()
                if any(e.relation == "IMPROVES_ON" and e.target == k for e in cn.edges)
            ]
            if any(c in usable or (c in replaced and c in deps_ok) for c in imp_children):
                replaced.add(k)
                changed = True

    return usable - replaced


class Hardening02OwnerDecisions(unittest.TestCase):
    def setUp(self):
        td = TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)
        self.v = Vault(self.root)

    def _add(self, note: Note, rev: str = "r"):
        self.v.write(note)
        self.v.receipt(note.id, rev, "synthetic", 0, expected_digest=note.digest())

    def test_g2_unusable_upgrade_falls_back_to_valid_base(self):
        # Exact Astra G2 4-node counterexample:
        # base(alpha), dep(z), upgrade(alpha, fast, IMPROVES_ON base, DEPENDS_ON dep)
        # dep2(zz, SUPERSEDES dep) -> upgrade unusable -> MUST fall back to base!
        self._add(Note("base", "Fix", "a", "x", "base alpha", "alpha", ("s",)))
        self._add(Note("dep", "Fact", "a", "x", "dep z", "z", ("s",)))
        self._add(Note(
            "upgrade", "Fix", "a", "x", "upgrade alpha", "alpha fast", ("s",),
            conditions=("fast",),
            edges=(Edge("IMPROVES_ON", "base"), Edge("DEPENDS_ON", "dep")),
        ))
        self.assertEqual(sorted(c["id"] for c in search(self.v, "alpha", "r", conditions=["fast"])["cards"]), ["dep", "upgrade"])
        self._add(Note("dep2", "Fact", "a", "x", "dep2 zz", "zz", ("s",), edges=(Edge("SUPERSEDES", "dep"),)))
        # Fast MUST now fall back to valid base instead of returning empty!
        self.assertEqual([c["id"] for c in search(self.v, "alpha", "r", conditions=["fast"])["cards"]], ["base"])
        self.assertEqual([c["id"] for c in search(self.v, "alpha", "r")["cards"]], ["base"])

    def test_g2_revoked_base_stays_unavailable(self):
        self._add(Note("base", "Fix", "a", "x", "alpha", "alpha", ("s",)))
        self._add(Note("revoked", "Fix", "a", "x", "alpha v2", "alpha revoked", ("s",), edges=(Edge("SUPERSEDES", "base"),)))
        self.assertEqual([c["id"] for c in search(self.v, "alpha", "r")["cards"]], ["revoked"])

    def test_g2_property_matches_independent_lfp_spec(self):
        rng = random.Random(20261222)
        for trial in range(150):
            n = rng.randint(3, 8)
            ids = [f"k{i}" for i in range(n)]
            notes: dict[str, Note] = {}
            for i, nid in enumerate(ids):
                edges = []
                conds = ()
                if i > 0 and rng.random() < 0.75:
                    t = rng.choice(ids[:i])
                    rel = rng.choice(["SUPERSEDES", "IMPROVES_ON", "DEPENDS_ON"])
                    if rel == "SUPERSEDES":
                        conds = notes[t].conditions
                    elif rel == "IMPROVES_ON":
                        conds = (rng.choice(["c1", "c2"]),)
                    edges.append(Edge(rel, t))
                    if i > 1 and rng.random() < 0.35:
                        t2 = rng.choice([x for x in ids[:i] if x != t])
                        edges.append(Edge("DEPENDS_ON", t2))
                notes[nid] = Note(nid, "Fix", "a", "x", f"s {nid}", f"b {nid}", ("src",), conditions=conds, edges=tuple(edges))
            states = {nid: rng.choice(["VERIFIED", "VERIFIED", "PROPOSED", "UNCONFIRMED"]) for nid in ids}
            ctx = set(rng.sample(["c1", "c2"], rng.randint(0, 2)))
            got = Graph(notes).active(states, ctx)
            exp = spec_active_lfp(notes, states, ctx)
            self.assertEqual(got, exp, f"trial {trial}: got={got} exp={exp}")

            # Unrelated note addition MUST NOT change prior active membership
            extra = Note("unrelated99", "Fact", "a", "x", "zz", "zz", ("src",))
            notes2 = {**notes, "unrelated99": extra}
            states2 = {**states, "unrelated99": "VERIFIED"}
            self.assertEqual(Graph(notes2).active(states2, ctx) - {"unrelated99"}, exp)

    def test_g3_and_b6_mandatory_dep_bundle_atomic_and_full_budget(self):
        self._add(Note("dep", "Fact", "a", "x", "mandatory prerequisite", "required cert", ("s",)))
        self._add(Note("par", "Fix", "a", "x", "alpha solution", "use alpha", ("s",), edges=(Edge("DEPENDS_ON", "dep"),)))
        # Sufficient budget returns BOTH par AND dep atomically even at hops=0!
        full = search(self.v, "alpha", "r", hops=0, budget=400)
        self.assertEqual(sorted(c["id"] for c in full["cards"]), ["dep", "par"])
        self.assertEqual(full["deps_omitted"], {})
        # B6: exact delivered context token count matches count(context)
        self.assertEqual(full["tokens"], count(full["context"]))
        # Budget 1 token below full bundle MUST withhold BOTH (never deliver par without dep!)
        tight = search(self.v, "alpha", "r", hops=0, budget=full["tokens"] - 1)
        self.assertEqual(tight["cards"], [])
        self.assertIn("par", tight["incomplete_bundles"])

    def test_s5_outcome_requires_issued_retrieval_and_rejects_mismatches(self):
        self._add(Note("n1", "Fix", "alice", "x", "alpha", "alpha fix", ("s",)))
        self._add(Note("n2", "Fix", "alice", "x", "beta", "beta fix", ("s",)))
        # Fabricated unissued retrieval -> rejected
        with self.assertRaisesRegex(ValueError, "unissued"):
            self.v.outcome("n1", "fake-ret", "helpful", "bob", revision="r", require_issued=True)
        # Issue retrieval for n1 only, requester bob, revision r
        self.v.issue_retrieval("ret-1", "r", ["n1"], "bob", channel="pull")
        # Wrong note -> rejected
        with self.assertRaisesRegex(ValueError, "not returned"):
            self.v.outcome("n2", "ret-1", "helpful", "bob", revision="r", require_issued=True)
        # Wrong requester -> rejected
        with self.assertRaisesRegex(ValueError, "requester"):
            self.v.outcome("n1", "ret-1", "helpful", "charlie", revision="r", require_issued=True)
        # Wrong revision -> rejected
        with self.assertRaisesRegex(ValueError, "revision"):
            self.v.outcome("n1", "ret-1", "helpful", "bob", revision="other", require_issued=True)
        # Valid outcome succeeds once
        oid = self.v.outcome("n1", "ret-1", "helpful", "bob", revision="r", require_issued=True)
        self.assertTrue(oid)
        # Duplicate outcome -> rejected
        with self.assertRaises(FileExistsError):
            self.v.outcome("n1", "ret-1", "unused", "bob", revision="r", require_issued=True)
        # Tampered note digest -> rejected
        p = self.root / "notes/n1.md"
        p.write_text(p.read_text() + " tampered")
        self.v.issue_retrieval("ret-2", "r", ["n1"], "bob")
        # Old retrieval ret-1 stays bound to original digest -> raises digest mismatch!
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            self.v.outcome("n1", "ret-1", "helpful", "bob", revision="r", require_issued=True)


class Hardening02DurabilityFaultInjection(unittest.TestCase):
    def setUp(self):
        td = TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)
        self.v = Vault(self.root)

    def test_interrupted_write_leaves_no_note_and_cleans_temp(self):
        with patch("memengine.vault.os.fsync", side_effect=OSError("io error")):
            with self.assertRaises(OSError):
                self.v.write(example("fail1"))
        self.assertEqual(list((self.root / "notes").iterdir()), [])

    def test_interrupted_receipt_never_marks_verified(self):
        a = example("a")
        self.v.write(a)
        with patch("memengine.vault.os.link", side_effect=OSError("link failed")):
            with self.assertRaises(OSError):
                self.v.receipt("a", "r", "test", 0, expected_digest=a.digest())
        self.assertEqual(self.v.statuses("r")["a"], "PROPOSED")
        self.assertEqual(list((self.root / "receipts").iterdir()), [])

    def test_interrupted_rebuild_cleans_tmp_and_keeps_old_index(self):
        self.v.write(example("a"))
        self.v.rebuild(full_text=True)
        with patch("memengine.vault.os.replace", side_effect=OSError("replace failed")):
            with self.assertRaises(OSError):
                self.v.rebuild(full_text=True)
        # No stray temp files left in vault root
        tmps = [p for p in self.root.iterdir() if p.is_file() and p.name != "index.sqlite"]
        self.assertEqual(tmps, [])
        self.assertEqual(self.v.lookup("csv", full_text=True), ["a"])

    def test_corrupted_garbage_sqlite_fails_loudly_and_recovers(self):
        self.v.write(example("a"))
        (self.root / "index.sqlite").write_bytes(b"NOT A SQLITE DATABASE" * 20)
        with self.assertRaises(sqlite3.DatabaseError):
            self.v.lookup("csv")
        self.v.rebuild(full_text=True)
        self.assertEqual(self.v.lookup("csv", full_text=True), ["a"])

    def test_concurrent_readers_and_writers(self):
        seed = example("seed")
        self.v.write(seed)
        self.v.receipt("seed", "r", "ok", 0, expected_digest=seed.digest())
        sess = SearchSession(self.v)

        def writer(i: int):
            try:
                nt = example(f"w{i}")
                Vault(self.root).write(nt)
                Vault(self.root).receipt(nt.id, "r", "ok", 0, expected_digest=nt.digest())
                return "written"
            except (FileExistsError, ValueError):
                return "conflict"

        def reader(_: int):
            try:
                res = search(sess, "CSV", "r")
                return ("ok", res["tokens"])
            except RuntimeError:
                return ("retry", 0)

        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
            futs = [ex.submit(writer, i) for i in range(6)] + [ex.submit(reader, i) for i in range(12)]
            results = [f.result() for f in futs]
        self.assertTrue(any(r == "written" for r in results))
        # After quiescence, restart vault sees consistent state
        fresh = Vault(self.root)
        self.assertGreaterEqual(len(fresh.notes()), 2)
        self.assertTrue(all(st == "VERIFIED" for st in fresh.statuses("r").values()))

    def test_invalid_historical_receipt_json_rejected(self):
        self.v.write(example("a"))
        (self.root / "receipts/bad.json").write_text("{truncated", encoding="utf-8")
        with self.assertRaises(ValueError):
            self.v.statuses("r")

    def test_stale_session_reloads_after_external_receipt_failure(self):
        a = example("a")
        self.v.write(a)
        self.v.receipt("a", "r", "ok", 0, expected_digest=a.digest())
        sess = SearchSession(self.v)
        self.assertEqual([c["id"] for c in search(sess, "CSV", "r")["cards"]], ["a"])
        Vault(self.root).receipt("a", "r", "fail", 1, expected_digest=a.digest())
        self.assertEqual(search(sess, "CSV", "r")["cards"], [])


if __name__ == "__main__":
    unittest.main()
