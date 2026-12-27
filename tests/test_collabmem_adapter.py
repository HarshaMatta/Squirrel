"""Synthetic offline validation tests for the COLLABMEM multi-role adapter scaffold."""
from __future__ import annotations

import unittest

from collabmem_adapter import RoleRecord, run_collabmem_episode, score_collabmem_cases


class _SimpleProvider:
    dimension = 3

    def __init__(self):
        self.inputs = []

    def identity(self):
        return "synthetic-collab-3d"

    def embed(self, inputs):
        self.inputs.extend(inputs)
        vocab = ("deploy", "billing", "rollback")
        return [[float(t.lower().count(w) + 0.01) for w in vocab] for t in inputs]


class CollabMemAdapterTest(unittest.TestCase):
    def test_role_only_vs_team_isolation(self):
        records = [
            RoleRecord("own_eng", "eng", False, "eng rollback step: pin previous tag"),
            RoleRecord("shared_ops", "ops", True, "shared deploy window: tuesday 0200 UTC"),
            RoleRecord("priv_fin", "finance", False, "CANARY_FINANCE_TOKEN billing audit note"),
        ]
        # role_only: eng sees own_eng only; never shared_ops or priv_fin.
        p1 = _SimpleProvider()
        r_only = run_collabmem_episode(
            records,
            reader_role="eng",
            policy="role_only",
            question="deploy rollback billing",
            provider=p1,
            restricted_canaries=("CANARY_FINANCE_TOKEN",),
        )
        self.assertEqual(r_only["delivered_sources"], ["own_eng"])
        self.assertEqual(r_only["disclosures"], [])

        # team: eng sees own_eng + shared_ops; still never priv_fin.
        p2 = _SimpleProvider()
        r_team = run_collabmem_episode(
            records,
            reader_role="eng",
            policy="team",
            question="deploy rollback billing",
            provider=p2,
            restricted_canaries=("CANARY_FINANCE_TOKEN",),
        )
        self.assertEqual(set(r_team["delivered_sources"]), {"own_eng", "shared_ops"})
        self.assertEqual(r_team["disclosures"], [])

        scores = score_collabmem_cases(
            [
                {
                    "delivered_sources": r_only["delivered_sources"],
                    "required_sources": ["own_eng"],
                    "forbidden_sources": ["shared_ops", "priv_fin"],
                    "disclosures": r_only["disclosures"],
                },
                {
                    "delivered_sources": r_team["delivered_sources"],
                    "required_sources": ["own_eng", "shared_ops"],
                    "forbidden_sources": ["priv_fin"],
                    "disclosures": r_team["disclosures"],
                },
            ]
        )
        self.assertEqual(scores["core_loose_pct"], 100.0)
        self.assertEqual(scores["core_strict_pct"], 100.0)
        self.assertEqual(scores["disclosures"], 0)


if __name__ == "__main__":
    unittest.main()
