"""Hardening 03 — End-to-end contract enforcement and regression tests."""
import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from memengine.baselines import count
from memengine.notes import Edge, Note
from memengine.retrieval import search
from memengine.vault import Vault


class TestContractEnforcement03(unittest.TestCase):
    def setUp(self):
        self._td = TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.root = Path(self._td.name)
        self.vault = Vault(self.root)

    def _cli(self, *args, data=None, check=True):
        return subprocess.run(
            [sys.executable, "-m", "memengine", "--vault", str(self.root), *args],
            input=None if data is None else json.dumps(data).encode("utf-8"),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=check,
        )

    def _add_verified(self, note: Note, revision: str = "rev1"):
        self.vault.write(note)
        return self.vault.receipt(note.id, revision, "pytest", 0, expected_digest=note.digest())

    def test_no_duplicate_cards_when_prereq_ranked_before_dependent(self):
        """Regression caught by Hardening 03 1,000-scenario SQLite parity suite (case 14/19)."""
        self._add_verified(Note("n0", "Fact", "alice", "a", "alpha base", "alpha rule 0", ("s",)))
        self._add_verified(
            Note("n1", "Fix", "alice", "a", "alpha dep", "alpha rule 1", ("s",), edges=(Edge("DEPENDS_ON", "n0"),))
        )
        res = search(self.vault, "alpha", "rev1", budget=400, channel="pull")
        ids = [c["id"] for c in res["cards"]]
        self.assertEqual(ids, ["n0", "n1"])
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(res["tokens"], count(res["context"]))
        self.assertEqual(res["deps_omitted"], {})
        # Issuing a retrieval over the returned card IDs must succeed without duplicate ID error.
        rkey = self.vault.issue_retrieval("ret-dup-check", "rev1", ids, "bob", channel="pull")
        self.assertEqual(sorted(self.vault.read_retrieval(rkey)["returned"]), ["n0", "n1"])

    def test_g3_prereq_ranked_first_with_oversize_conflict_does_not_leak_dependent(self):
        """If n0 is skipped (oversize conflict), n1 (DEPENDS_ON n0) must NOT be delivered alone."""
        self._add_verified(Note("n0", "Fact", "alice", "a", "alpha root", "alpha root", ("s",)))
        for i in range(3):
            self._add_verified(
                Note(f"c{i}", "Fact", "alice", "a", "other", "other body", ("s",), edges=(Edge("CONTRADICTS", "n0"),))
            )
        self._add_verified(
            Note("n1", "Fix", "alice", "a", "alpha child", "alpha child", ("s",), edges=(Edge("DEPENDS_ON", "n0"),))
        )
        res = search(self.vault, "alpha", "rev1", budget=99999, channel="pull")
        self.assertEqual(res["cards"], [])
        self.assertEqual(res["deps_omitted"], {})

    def test_g3_withholds_dependent_when_prereq_out_of_scope(self):
        """Regression caught by Hardening 03 parity suite (cases 21, 25, 31)."""
        self._add_verified(
            Note("n0", "Fact", "alice", "a", "scoped prereq", "beta prereq", ("s",), conditions=("c1", "c3"))
        )
        self._add_verified(
            Note("n4", "Fix", "alice", "a", "alpha rule", "alpha guidance", ("s",), edges=(Edge("DEPENDS_ON", "n0"),))
        )
        # Without c1,c3: n0 is out of scope -> n4 is excluded in Layer 1 (valid_usable)
        # and NEVER delivered without its prerequisite n0 (Case 882 / G3).
        res_empty = search(self.vault, "alpha", "rev1", conditions=(), budget=400, channel="pull")
        self.assertEqual(res_empty["cards"], [])
        self.assertEqual(res_empty["deps_omitted"], {})
        self.assertIn("n4", res_empty["inactive"])
        # With c1,c3: BOTH n0 and n4 are delivered atomically.
        res_scoped = search(self.vault, "alpha", "rev1", conditions=("c1", "c3"), budget=400, channel="pull")
        self.assertEqual(sorted(c["id"] for c in res_scoped["cards"]), ["n0", "n4"])
        self.assertEqual(res_scoped["deps_omitted"], {})
        self.assertEqual(res_scoped["tokens"], count(res_scoped["context"]))

    def test_cli_record_retrieval_and_require_issued_outcome_and_advice(self):
        n1 = Note("n1", "Fix", "alice", "a", "alpha fix", "use alpha", ("s",))
        n2 = Note("n2", "Fix", "alice", "a", "beta fix", "use beta", ("s",))
        self.vault.write(n1)
        self.vault.write(n2)
        # CLI receipt requires --expected-digest; rejects missing, blank, or mismatched digest
        no_dg = self._cli(
            "receipt", "n1", "--command", "ok", "--exit-code", "0", "--revision", "rev1",
            check=False,
        )
        self.assertNotEqual(no_dg.returncode, 0)
        bad_rc = self._cli(
            "receipt", "n1", "--command", "ok", "--exit-code", "0", "--revision", "rev1",
            "--expected-digest", "0" * 64, check=False,
        )
        self.assertNotEqual(bad_rc.returncode, 0)
        ok_rc = self._cli(
            "receipt", "n1", "--command", "ok", "--exit-code", "0", "--revision", "rev1",
            "--expected-digest", n1.digest(),
        )
        self.assertIn("receipt", json.loads(ok_rc.stdout))
        self.vault.receipt("n2", "rev1", "ok", 0, expected_digest=n2.digest())

        # --record-retrieval requires --requester
        no_req = self._cli("pull", "alpha", "--revision", "rev1", "--record-retrieval", "r1", check=False)
        self.assertNotEqual(no_req.returncode, 0)
        # Record valid retrieval for n1 only
        pulled = json.loads(
            self._cli("pull", "alpha", "--revision", "rev1", "--record-retrieval", "ret1", "--requester", "bob").stdout
        )
        self.assertEqual(pulled["retrieval_id"], "ret1")
        self.assertEqual([c["id"] for c in pulled["cards"]], ["n1"])

        # CLI outcome enforces issued binding BY DEFAULT (no --require-issued flag needed)
        for bad_args in (
            ("outcome", "n1", "fake-ret", "helpful", "--requester", "bob", "--revision", "rev1"),
            ("outcome", "n2", "ret1", "helpful", "--requester", "bob", "--revision", "rev1"),
            ("outcome", "n1", "ret1", "helpful", "--requester", "mallory", "--revision", "rev1"),
            ("outcome", "n1", "ret1", "helpful", "--requester", "bob", "--revision", "rev2"),
            ("outcome", "n1", "ret1", "helpful"),  # missing required --requester & --revision
            ("outcome", "n1", "fake-ret", "helpful", "--requester", "bob", "--revision", "rev1", "--require-issued"),
        ):
            res = self._cli(*bad_args, check=False)
            self.assertNotEqual(res.returncode, 0, msg=f"expected failure for {bad_args}")

        # Record valid issued outcome without passing deprecated --require-issued
        self._cli("outcome", "n1", "ret1", "helpful", "--requester", "bob", "--revision", "rev1")

        # Duplicate issued outcome must fail
        dup = self._cli(
            "outcome", "n1", "ret1", "helpful", "--requester", "bob", "--revision", "rev1",
            check=False,
        )
        self.assertNotEqual(dup.returncode, 0)

        # Simulate a historical unbound outcome file already stored on disk (NO migration/deletion)
        hist_id = self.vault.outcome("n2", "unissued-hist", "helpful", "bob", require_issued=False)
        hist_path = self.root / "outcomes" / f"{hist_id}.json"
        hist_bytes_before = hist_path.read_bytes()

        # Default advice (without --require-issued) counts n1 (bound) and IGNORES historical unbound n2
        default_adv = json.loads(self._cli("advice", "--revision", "rev1").stdout)
        self.assertEqual(default_adv["n1"]["helpful"], 1)
        self.assertEqual(default_adv["n1"]["action"], "review_promotion")
        self.assertEqual(default_adv["n2"]["helpful"], 0)
        self.assertEqual(default_adv["n2"]["action"], "keep")
        # Deprecated --require-issued flag remains accepted and identical
        strict_adv = json.loads(self._cli("advice", "--revision", "rev1", "--require-issued").stdout)
        self.assertEqual(strict_adv, default_adv)
        # Historical unbound outcome file preserved untouched on disk (non-destructive)
        self.assertEqual(hist_path.read_bytes(), hist_bytes_before)

    def test_evidence_integrity_defaults_and_stale_or_corrupt_records(self):
        n1 = Note("n1", "Fix", "alice", "a", "alpha fix", "use alpha", ("s",))
        n2 = Note("n2", "Fix", "alice", "a", "beta fix", "use beta", ("s",))
        self.vault.write(n1)
        self.vault.write(n2)
        # receipt() requires expected_digest by default
        with self.assertRaisesRegex(ValueError, "expected_digest"):
            self.vault.receipt("n1", "rev1", "pytest", 0)
        with self.assertRaisesRegex(ValueError, "expected_digest"):
            self.vault.receipt("n1", "rev1", "pytest", 0, expected_digest="   ")
        self.vault.receipt("n1", "rev1", "pytest", 0, expected_digest=n1.digest())
        self.vault.receipt("n2", "rev1", "pytest", 0, expected_digest=n2.digest())
        # outcome() defaults to require_issued=True
        with self.assertRaisesRegex(ValueError, "requester and revision"):
            self.vault.outcome("n1", "ret-x", "helpful")
        with self.assertRaisesRegex(ValueError, "unissued"):
            self.vault.outcome("n1", "ret-x", "helpful", "bob", revision="rev1")
        # Issue retrieval for n1 & n2, then tamper n2 on disk -> stale outcome rejected
        self.vault.issue_retrieval("ret-ok", "rev1", ["n1", "n2"], "bob")
        (self.root / "notes/n2.md").write_text(n2.markdown() + "tampered", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            self.vault.outcome("n2", "ret-ok", "helpful", "bob", revision="rev1")
        # Historical unbound outcomes (helpful AND unused) cannot promote or demote
        for idx in range(4):
            self.vault.outcome("n1", f"hist-{idx}", "unused", "bob", require_issued=False)
        adv = self.vault.advice("rev1")
        self.assertEqual(adv["n1"]["unused"], 0)
        self.assertEqual(adv["n1"]["action"], "keep")
        # Corrupt retrieval JSON file fails loudly instead of being silently ignored
        self.vault.outcome("n1", "corrupt-ret", "helpful", "bob", require_issued=False)
        (self.root / "retrievals/corrupt-ret.json").write_text("{broken", encoding="utf-8")
        with self.assertRaises(ValueError):
            self.vault.advice("rev1")

    def test_cli_width_is_forwarded_to_search(self):
        self._add_verified(Note("base", "Fact", "alice", "a", "alpha", "alpha base", ("s",)))
        for k in ("a", "b", "c"):
            self._add_verified(
                Note(k, "Fact", "alice", "a", "child", "other", ("s",), derived_from=("base",))
            )
        w1 = json.loads(
            self._cli("pull", "alpha", "--revision", "rev1", "--hops", "1", "--width", "1").stdout
        )
        # With width=1, beam expansion stops at base (depth 0 has width 1, depth 1 gets only 1 child)
        self.assertLessEqual(len(w1["hops"]), 2)
        w3 = json.loads(
            self._cli("pull", "alpha", "--revision", "rev1", "--hops", "1", "--width", "4").stdout
        )
        self.assertEqual(len(w3["hops"]), 4)

    def test_case_574_preserves_valid_prereq_and_delivers_conflict_bundle(self):
        """Case 574: IMPROVES_ON preference must NOT invalidate an otherwise valid prerequisite."""
        self._add_verified(Note("n0", "Fact", "alice", "a", "note n0 gamma", "guidance for gamma task rule zeroonly", ("s",)))
        self._add_verified(
            Note("n1", "Fix", "alice", "a", "note n1 alpha", "guidance for alpha task rule 1", ("s",),
                 edges=(Edge("DEPENDS_ON", "n0"),))
        )
        self._add_verified(
            Note("n3", "Fix", "alice", "a", "note n3 gamma", "guidance for gamma task rule 3", ("s",),
                 conditions=("c3",), edges=(Edge("IMPROVES_ON", "n0"), Edge("CONTRADICTS", "n1")))
        )
        full = search(self.vault, "guidance alpha", "rev1", conditions=("c1", "c3"), budget=400, channel="pull")
        cards_by_id = {c["id"]: c for c in full["cards"]}
        self.assertEqual(sorted(cards_by_id), ["n0", "n1", "n3"])
        self.assertTrue(cards_by_id["n1"]["conflict"])
        self.assertTrue(cards_by_id["n3"]["conflict"])
        self.assertFalse(cards_by_id["n0"]["conflict"])
        self.assertEqual(full["deps_omitted"], {})
        self.assertEqual(full["tokens"], count(full["context"]))
        # Tight budget withholds the entire conflict+prerequisite bundle atomically.
        tight = search(self.vault, "guidance alpha", "rev1", conditions=("c1", "c3"), budget=full["tokens"] - 1, channel="pull")
        self.assertEqual(tight["cards"], [])
        # Standalone query matching ONLY replaced n0 does not recommend n0 alone.
        pref = search(self.vault, "zeroonly", "rev1", conditions=("c1", "c3"), budget=400, channel="pull")
        self.assertEqual(pref["cards"], [])

    def test_case_882_excludes_out_of_scope_prereq_and_dependent_returns_improvement(self):
        """Case 882: out-of-scope n0 excludes dependent n1; independently valid n2 is returned."""
        self._add_verified(
            Note("n0", "Fact", "alice", "a", "note n0 gamma", "guidance for gamma task rule 0", ("s",),
                 conditions=("c3",))
        )
        self._add_verified(
            Note("n1", "Fix", "alice", "a", "note n1 gamma", "guidance for gamma task rule 1", ("s",),
                 edges=(Edge("DEPENDS_ON", "n0"),))
        )
        self._add_verified(
            Note("n2", "Fix", "alice", "a", "note n2 beta", "guidance for beta task rule 2", ("s",),
                 conditions=("c1",), edges=(Edge("IMPROVES_ON", "n0"), Edge("CONTRADICTS", "n1")))
        )
        res = search(self.vault, "guidance alpha", "rev1", conditions=("c1",), budget=120, channel="pull")
        self.assertEqual([c["id"] for c in res["cards"]], ["n2"])
        self.assertFalse(res["cards"][0]["conflict"])
        self.assertEqual(res["deps_omitted"], {})
        self.assertEqual(res["tokens"], count(res["context"]))


if __name__ == "__main__":
    unittest.main()
