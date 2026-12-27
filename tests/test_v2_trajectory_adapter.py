"""Synthetic tests for LongMemEval-V2 trajectory provenance and modality limits."""
from __future__ import annotations

import unittest

from v2_trajectory_adapter import (
    TrajectoryEvent,
    build_trajectory_sources,
    run_trajectory_query,
)


class _TrajProvider:
    dimension = 3

    def identity(self):
        return "synthetic-traj-3d"

    def embed(self, inputs):
        vocab = ("checkout", "coupon", "error")
        return [[float(t.lower().count(w) + 0.01) for w in vocab] for t in inputs]


class V2TrajectoryAdapterTest(unittest.TestCase):
    def test_provenance_modality_and_operating_points(self):
        events = [
            TrajectoryEvent("e1", "/cart", "click", "2026-05-01T10:00Z", "Applied coupon SAVE10", has_visual=True),
            TrajectoryEvent("e2", "/checkout", "submit", "2026-05-01T10:02Z", "Saw payment error 502", has_visual=True, visual_caption="Red banner showing 502"),
        ]
        sources, modality = build_trajectory_sources(events)
        self.assertEqual(modality["events_total"], 2)
        self.assertEqual(modality["events_with_visual"], 2)
        self.assertEqual(modality["visual_unindexed_limitations"], 1)
        self.assertTrue(modality["text_only_mode"])

        provider = _TrajProvider()
        res = run_trajectory_query(sources, "coupon checkout error", provider=provider, operating_point="balanced")
        self.assertEqual(set(res["delivered_event_ids"]), {"e1", "e2"})
        self.assertIn("not official LAFS Gain", res["note"])

        with self.assertRaises(ValueError):
            run_trajectory_query(sources, "coupon", provider=provider, operating_point="invalid")


if __name__ == "__main__":
    unittest.main()
