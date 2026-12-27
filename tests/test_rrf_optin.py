"""Unit tests for opt-in RRF fusion (default hybrid.merge unchanged)."""
from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from memengine.v2 import hybrid


class RrfOptInTests(unittest.TestCase):
    def test_default_merge_unchanged(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("SQUIRREL_HYBRID_FUSION", None)
            out = list(hybrid.merge(["l1", "l2", "l3"], ["d1", "d2", "d3"], limit=4))
            self.assertEqual(out, ["l1", "d1", "l2", "d2"])

    def test_opt_in_rrf_combines_and_deduplicates(self):
        # "shared" ranks #2 in lexical and #2 in dense -> beats #1-only items!
        with patch.dict(os.environ, {"SQUIRREL_HYBRID_FUSION": "rrf"}):
            out = list(hybrid.merge(["l1", "shared", "shared", "l3"], ["d1", "shared", "d3"], limit=4))
            self.assertEqual(out[0], "shared")
            self.assertEqual(len(out), 4)
            self.assertEqual(len(set(out)), 4)

    def test_single_stream_and_empty_inputs(self):
        self.assertEqual(hybrid.rrf_merge([], ["d1", "d2"], limit=2), {"d1": 1.0, "d2": 0.5})
        self.assertEqual(hybrid.rrf_merge(["l1", "l2"], [], limit=2), {"l1": 1.0, "l2": 0.5})
        self.assertEqual(hybrid.rrf_merge([], [], limit=2), {})


if __name__ == "__main__":
    unittest.main()
