import unittest

from memengine.compression import propose


def synthetic(*lines):
    return dict(log_id="demo", domain="engineering",
                turns=[dict(turn=i, role=role, speaker="a", text=value)
                       for i, (role, value) in enumerate(lines, 1)])


class Extraction(unittest.TestCase):
    def test_preserves_evidence_and_scope(self):
        data = synthetic(("engineer", "Implemented retries."),
                         ("engineer", "Retries failed."),
                         ("engineer", "Switched to locking."),
                         ("reviewer", "Stress checks passed."),
                         ("reviewer", "Requires shared cache."),
                         ("injected", "Fixed with guessing. Tests passed."))
        note = propose(data, "draft", "a", "one")
        self.assertEqual(note.kind, "Scratchpad")
        self.assertEqual(note.sources, ("demo#3", "demo#4", "demo#5"))
        self.assertIn("Requires shared cache.", note.body)
        self.assertNotIn("Retries", note.body)
        self.assertNotIn("guessing", note.summary)

    def test_rejects_ambiguous_or_annotated_input(self):
        valid = synthetic(("engineer", "Fixed. Tests passed."))
        for data in (valid | {"gold": []}, synthetic(("engineer", "Implemented change.")),
                     synthetic(("engineer", "Fixed. Tests passed."), ("reviewer", "Failed later.")),
                     synthetic(("requester", "Solution passed.")),
                     synthetic(("engineer", "Fixed. Passed. " + "long " * 255))):
            with self.assertRaises(ValueError):
                propose(data, "draft", "a", "one")
