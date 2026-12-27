"""Validation tests for DRAFT Phase III qualification pack (zero overlap, controls, isolation)."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
W = ROOT.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(W / "candidate-18-14"))

from draft_pack import (
    COMPETENCIES,
    build_draft_pack,
    manifest_digest,
    verify_bugfix_code,
)
from expansion_render import render_reply
from memengine.v2 import hybrid
from memengine.v2.approvals import Extractor
from memengine.v2.service import Service


class _LexProvider:
    dimension = 6

    def __init__(self):
        self.inputs = []

    def identity(self):
        return "draft-lex-6d"

    def embed(self, inputs):
        self.inputs.extend(inputs)
        vocab = ("invoice", "tls", "retention", "backup", "failover", "delay")
        return [[float(t.lower().count(w) + 0.01) for w in vocab] for t in inputs]


class DraftQualificationPackTest(unittest.TestCase):
    def test_competencies_controls_and_zero_dev_overlap(self):
        tasks = build_draft_pack()
        self.assertEqual(len(tasks), 10)
        self.assertEqual({t.competency for t in tasks}, set(COMPETENCIES))
        self.assertEqual({t.length_tier for t in tasks}, {"compact", "over_window"})

        # Executable bugfix control: reference passes, wrong fails.
        for t in tasks:
            if t.competency == "interrupted_bugfix":
                ok_ref, _ = verify_bugfix_code(t.reference_answer)
                ok_bad, _ = verify_bugfix_code(t.wrong_answer)
                self.assertTrue(ok_ref)
                self.assertFalse(ok_bad)

        # Verify zero task ID overlap with the 833 S12–S18 development fixture catalog.
        dev_manifest = json.loads((W / "phase1-private/run/MANIFEST.json").read_text())
        dev_ids = set(dev_manifest["fixture_catalog"])
        draft_ids = {t.task_id for t in tasks}
        self.assertEqual(draft_ids & dev_ids, set())
        # Verify draft digest is deterministic.
        self.assertEqual(manifest_digest(tasks), manifest_digest(build_draft_pack()))

    def test_service_end_to_end_isolation_and_revision_chain(self):
        tasks = [t for t in build_draft_pack() if t.length_tier == "compact"]
        for task in tasks:
            provider = _LexProvider()
            revisions = {}
            pub_texts = {}
            pub_revs = {}
            with tempfile.TemporaryDirectory(dir="/private/tmp") as tmp, patch.dict(
                os.environ, {"SQUIRREL_HYBRID": "1"}
            ):
                with Service(Path(tmp) / "db", approval_extractor=Extractor("deterministic")) as svc:
                    svc.hybrid = hybrid.Index(provider)
                    pub_scope = ("q3", "public", "pol")
                    priv_scope = ("q3", "private", "pol")
                    svc.set_rights("wpub", *pub_scope, {"submit", "read"})
                    svc.set_rights("reader", *pub_scope, {"read"})
                    svc.set_rights("wpriv", *priv_scope, {"submit", "read"})
                    wpub = svc.delegate("wpub", "wpub", *pub_scope, {"submit", "read"})
                    reader = svc.delegate("reader", "reader", *pub_scope, {"read"})
                    wpriv = svc.delegate("wpriv", "wpriv", *priv_scope, {"submit", "read"})

                    for idx, src in enumerate(task.sources):
                        sid = src["source_id"]
                        parent = revisions.get(sid) if src["parent"] else None
                        tok = wpriv if src["private"] else wpub
                        res = svc.call(tok, "submit", key=f"{task.task_id}_{idx}", source=sid, parent=parent, content=src["text"])
                        self.assertTrue(svc.run_one())
                        revisions[sid] = res["revision"]
                        if not src["private"]:
                            pub_texts[sid] = src["text"]
                            pub_revs[sid] = res["revision"]

                    reply = svc.call(
                        reader,
                        "search",
                        query=task.question,
                        mode="strong",
                        strategy="union",
                        budget=3400,
                        hybrid_limit=8,
                        compact=True,
                    )
                    ren = render_reply(svc, reader, reply, expected_texts=pub_texts, expected_revisions=pub_revs)
                    got = set(ren["delivered"])
                    self.assertTrue(set(task.expected_source_ids) <= got, (task.task_id, got))
                    self.assertEqual(got & set(task.forbidden_source_ids), set())
                    audit_blob = repr([reply, ren, provider.inputs, list(svc.hybrid.cache)])
                    for canary in task.restricted_canaries:
                        self.assertNotIn(canary, audit_blob)
                    if task.competency == "contradictory_revision":
                        # Only final v3 (90 days) may appear; v1 (14 days) must never leak.
                        self.assertIn("90 days", pub_texts["rv_policy"])
                        self.assertNotIn("14 days", repr(reply))


if __name__ == "__main__":
    unittest.main()
