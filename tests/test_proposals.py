import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from memengine.proposals import Claim, compress, extract, publish_batch
from memengine.vault import Vault


class ProposalTests(unittest.TestCase):
    def setUp(self):
        self.turns = json.loads(Path("eval/dev_v1/history.json").read_text())[0]
        self.claims, self.log = extract(self.turns)
        self.notes, _ = compress(self.claims)
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.vault = Vault(Path(root.name))

    def test_scope(self):
        self.assertTrue(self.claims[0].retractions)
        self.assertEqual(len(self.notes), 29)
        self.assertEqual(self.notes[1].conditions, ("silk",))
        self.assertEqual(self.notes[-1].conditions, ("silk", "v3"))
        self.assertEqual(self.claims[-2].polarity, "negative")
        self.assertEqual(self.claims[-2].author, "U")
        self.assertEqual(len(compress(self.claims * 2)[0]), 29)

    def test_format(self):
        for c in self.claims:
            self.assertEqual(Claim.load(c.dump()), c)
        with self.assertRaises(ValueError):
            replace(self.claims[0], version=True)
        with self.assertRaises(ValueError):
            replace(self.claims[-1], exclusions=("v2",)).note()

    def test_private(self):
        with self.assertRaises(ValueError):
            extract([dict(self.turns[0], gold=True)])
        for line in ['"loom resolved with satin"', 'Never use copper for lamps']:
            self.assertFalse(extract([dict(self.turns[0], text=line)])[0])
        self.assertFalse(compress(extract(self.turns[:7])[0])[0][1:])

    def test_retry(self):
        a, b = self.notes[:2]
        with self.assertRaises(ValueError):
            publish_batch(self.vault, [a, replace(a, body="oops")], apply=True)
        publish_batch(self.vault, [a])
        self.assertFalse(self.vault.notes())
        write = self.vault.write
        def interrupt(n):
            if n == b:
                raise InterruptedError
            write(n)
        with patch.object(self.vault, "write", interrupt), self.assertRaises(InterruptedError):
            publish_batch(self.vault, [a, b], apply=True)
        self.assertEqual(publish_batch(self.vault, [a, b], apply=True), [b.id])
        self.assertEqual(publish_batch(self.vault, [a, b], apply=True), [])
        self.assertEqual(set(self.vault.statuses("r").values()), {"PROPOSED"})

    def test_review_is_frozen(self):
        from eval.intelligence_review import review, issue
        tampered = [dict(t) for t in self.turns]
        tampered[4]["text"] = "loom resolved with copper"
        with self.assertRaises(ValueError):
            review(tampered, self.notes, True)
        plan, approved = review(self.turns, self.notes, True)
        publish_batch(self.vault, plan, apply=True)
        ledger = issue(self.vault, approved)
        issue(self.vault, approved, previous=ledger)
        self.assertEqual(len(list((self.vault.root / "receipts").glob("*.json"))), len(approved))

    def test_fabricated_receipt(self):
        from eval.intelligence_run import pull
        from eval.intelligence_review import REV
        note = self.notes[1]
        self.vault.write(note)
        self.vault.receipt(note.id, REV, "fabricated", 0, expected_digest=note.digest())
        with self.assertRaises(ValueError):
            pull(self.vault, {}, dict(query="loom", conditions=["silk"]), 400)
