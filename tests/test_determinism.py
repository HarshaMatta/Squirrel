"""Verify normalized determinism across fresh Service instances with distinct random IDs."""
import tempfile
import unittest

from memengine.v2.normalize import normalize_delivery
from memengine.v2.service import Service


def _run_fixture(strategy):
    with tempfile.TemporaryDirectory() as folder, Service(folder) as s:
        rights = {"read", "submit", "contribute"}
        s.set_rights("owner", "lab", "work", "team", rights)
        w = s.delegate("owner", "sender", "lab", "work", "team", rights)
        r = s.delegate("owner", "receiver", "lab", "work", "team", {"read"})
        # Deliberate ties: identical score words across multiple sources.
        for name, text in (
            ("s_alpha", "build plan live: run keep_even, then sum."),
            ("s_beta", "build plan live: run keep_odd, then count."),
            ("s_gamma", "archive sample 1: run plus_two then max."),
            ("s_delta", "archive sample 2: run plus_two then sum."),
            ("s_eps", "archive sample 3: run minus_two then min."),
            ("s_zeta", "archive sample 4: run double then sum."),
        ):
            rev = s.call(w, "submit", source=name, key="sub_" + name, parent=None, content=text)["revision"]
            s.run_one()
            if name in ("s_alpha", "s_beta"):
                s.call(w, "contribute", source=name, key="cl_" + name,
                       revision=rev, assertion=text, conditions=[])
        return s.call(r, "search", query="build plan", budget=650, mode="strong", strategy=strategy)


class DeterminismTests(unittest.TestCase):
    def test_fresh_services_match_after_normalization(self):
        for strategy in ("lexical", "bm25", "graph", "rerank", "union"):
            first = normalize_delivery(_run_fixture(strategy))
            second = normalize_delivery(_run_fixture(strategy))
            self.assertEqual(first, second, f"drift detected for strategy={strategy}")


if __name__ == "__main__":
    unittest.main()
