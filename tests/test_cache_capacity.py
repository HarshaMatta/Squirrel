"""Unit tests for configurable LRU cache capacity in memengine.v2.hybrid.Index."""
from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from memengine.v2.hybrid import Index


class _StubProvider:
    dimension = 3

    def identity(self):
        return "cap-test"

    def embed(self, inputs):
        return [[1.0, 0.0, 0.0] for _ in inputs]


class CacheCapacityTests(unittest.TestCase):
    def test_default_and_custom_capacity(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("SQUIRREL_HYBRID_CACHE_MAX", None)
            idx_default = Index(_StubProvider())
            self.assertEqual(idx_default.max_cache, 2048)

        idx_large = Index(_StubProvider(), max_cache=4096)
        self.assertEqual(idx_large.max_cache, 4096)
        pending = {
            ("a", "cap-test", 3, "nomic-v1", f"s{i}", f"r{i}", f"k{i}", f"d{i}"): (1.0, 0.0, 0.0)
            for i in range(2250)
        }
        idx_large.publish(pending, "hybrid")
        self.assertEqual(len(idx_large.cache), 2250)

        # Default cap evicts down to 2048.
        idx_default.publish(pending, "hybrid")
        self.assertEqual(len(idx_default.cache), 2048)

    def test_env_override_and_validation(self):
        with patch.dict(os.environ, {"SQUIRREL_HYBRID_CACHE_MAX": "512"}):
            self.assertEqual(Index(_StubProvider()).max_cache, 512)
        for bad in (0, -1, 16, 100000, True, "512"):
            with self.assertRaises(ValueError):
                Index(_StubProvider(), max_cache=bad)
        for bad_env in ("abc", "10", "999999", "-5"):
            with patch.dict(os.environ, {"SQUIRREL_HYBRID_CACHE_MAX": bad_env}):
                with self.assertRaises(ValueError):
                    Index(_StubProvider())


if __name__ == "__main__":
    unittest.main()
