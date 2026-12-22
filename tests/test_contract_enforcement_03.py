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
        return self.vault.receipt(note.id, revision, "pytest", 0)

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
        # Without c1,c3: n0 is out of scope -> n4 MUST be withheld rather than delivered without n0.
        res_empty = search(self.vault, "alpha", "rev1", conditions=(), budget=400, channel="pull")
        self.assertEqual(res_empty["cards"], [])
        self.assertEqual(res_empty["deps_omitted"], {})
        self.assertIn("n4", res_empty["incomplete_bundles"])
        self.assertEqual(res_empty["skipped"]["n4"], "missing active dependency")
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
        # CLI receipt --expected-digest rejects mismatch and accepts exact digest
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
        self.vault.receipt("n2", "rev1", "ok", 0)

        # --record-retrieval requires --requester
        no_req = self._cli("pull", "alpha", "--revision", "rev1", "--record-retrieval", "r1", check=False)
        self.assertNotEqual(no_req.returncode, 0)
        # Record valid retrieval for n1 only
        pulled = json.loads(
            self._cli("pull", "alpha", "--revision", "rev1", "--record-retrieval", "ret1", "--requester", "bob").stdout
        )
        self.assertEqual(pulled["retrieval_id"], "ret1")
        self.assertEqual([c["id"] for c in pulled["cards"]], ["n1"])

        # outcome --require-issued rejects unissued, wrong note, wrong requester, wrong revision
        for bad_args in (
            ("outcome", "n1", "fake-ret", "helpful", "--requester", "bob", "--revision", "rev1", "--require-issued"),
            ("outcome", "n2", "ret1", "helpful", "--requester", "bob", "--revision", "rev1", "--require-issued"),
            ("outcome", "n1", "ret1", "helpful", "--requester", "mallory", "--revision", "rev1", "--require-issued"),
            ("outcome", "n1", "ret1", "helpful", "--requester", "bob", "--revision", "rev2", "--require-issued"),
        ):
            res = self._cli(*bad_args, check=False)
            self.assertNotEqual(res.returncode, 0, msg=f"expected failure for {bad_args}")

        # Record valid issued outcome AND a legacy unissued outcome on n2
        self._cli("outcome", "n1", "ret1", "helpful", "--requester", "bob", "--revision", "rev1", "--require-issued")
        self._cli("outcome", "n2", "unissued-ret", "helpful", "--requester", "bob")

        # Duplicate issued outcome must fail
        dup = self._cli(
            "outcome", "n1", "ret1", "helpful", "--requester", "bob", "--revision", "rev1", "--require-issued",
            check=False,
        )
        self.assertNotEqual(dup.returncode, 0)

        # advice --require-issued counts n1 (issued) and ignores n2 (unissued)
        strict = json.loads(self._cli("advice", "--revision", "rev1", "--require-issued").stdout)
        self.assertEqual(strict["n1"]["helpful"], 1)
        self.assertEqual(strict["n1"]["action"], "review_promotion")
        self.assertEqual(strict["n2"]["helpful"], 0)
        self.assertEqual(strict["n2"]["action"], "keep")

        # Legacy advice without --require-issued still surfaces unissued n2 (documented optional diagnostic)
        legacy = json.loads(self._cli("advice", "--revision", "rev1").stdout)
        self.assertEqual(legacy["n2"]["helpful"], 1)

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


if __name__ == "__main__":
    unittest.main()
