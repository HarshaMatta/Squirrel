"""Boundary, permission, and historical fixed-order replay tests for S18.10-P2."""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import candidate
from expansion_render import render_reply
from memengine.v2 import hybrid
from memengine.v2.approvals import Extractor
from memengine.v2.service import Service
from transfer import F, corpus, load, rows

LONG_PREFIX = " ".join(f"rule_{i:02d}_alpha" for i in range(110))
SHORT_TEXT = "Short inline rule for handoff."


class _FixedProvider:
    dimension = 3

    def __init__(self):
        self.inputs = []

    def identity(self):
        return "offline-test"

    def embed(self, inputs):
        self.inputs.extend(inputs)
        return [[1.0, 0.0, 0.0] for _ in inputs]


class _FixedOrderIndex:
    def __init__(self, source_order):
        self.source_order = list(source_order)

    def search(self, actor, query, items, *, strategy="rerank", limit=8):
        keys = {item.card["source"]: k for k, item in hybrid.candidates(items).items()}
        selected = [keys[src] for src in self.source_order[:limit] if src in keys]
        return {k: 1 / (pos + 1) for pos, k in enumerate(selected)}, {}, "hybrid"

    def publish(self, *args):
        pass

    def invalidate_revision(self, *args):
        pass

    def invalidate_actor(self, *args):
        pass

    def invalidate_actors(self, *args):
        pass

    def invalidate_source(self, *args):
        pass


class _StubService:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def call(self, reader, op, **kwargs):
        self.calls.append((op, kwargs))
        item = self.responses.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item


class ExpansionRenderBoundaryTests(unittest.TestCase):
    def _ingest(self, svc, writer, docs):
        revs = {}
        for key, text in docs.items():
            res = svc.call(writer, "submit", key=key, source=key, parent=None, content=text)
            self.assertTrue(svc.run_one())
            self.assertEqual(svc.call(writer, "job", job=res["job"])["state"], "complete")
            revs[key] = res["revision"]
        return revs

    def _setup_service(self, tmp):
        svc = Service(Path(tmp) / "db", approval_extractor=Extractor("deterministic"))
        scope = ("ws", "task", "pol")
        svc.set_rights("writer", *scope, {"submit", "read"})
        svc.set_rights("reader", *scope, {"read"})
        svc.set_rights("other", "ws2", "task", "pol", {"read"})
        writer = svc.delegate("writer", "writer", *scope, {"submit", "read"})
        reader = svc.delegate("reader", "reader", *scope, {"read"})
        other = svc.delegate("other", "other", "ws2", "task", "pol", {"read"})
        return svc, writer, reader, other

    def test_first_card_zero_later_nonzero_and_inline_short(self):
        long_a = f"FIRST_DOC {LONG_PREFIX} END_A"
        long_b = f"SECOND_DOC {LONG_PREFIX} END_B"
        docs = {"s_first": long_a, "s_second": long_b, "s_short": SHORT_TEXT}
        with tempfile.TemporaryDirectory(dir="/private/tmp") as tmp, patch.dict(
            os.environ, {"SQUIRREL_HYBRID": "1"}
        ):
            svc, writer, reader, _ = self._setup_service(tmp)
            with svc:
                revs = self._ingest(svc, writer, docs)
                svc.hybrid = _FixedOrderIndex(["s_first", "s_second", "s_short"])
                reply = candidate.search(svc, reader, "handoff")
                self.assertEqual(reply["items"][0]["text"], "")
                self.assertEqual(reply["items"][0]["ref"], 0)
                self.assertEqual(reply["items"][1]["text"], "")
                self.assertEqual(reply["items"][1]["ref"], 1)
                self.assertEqual(reply["items"][2]["text"], SHORT_TEXT)
                self.assertNotIn("ref", reply["items"][2])

                res = render_reply(
                    svc, reader, reply, expected_texts=docs, expected_revisions=revs
                )
                self.assertEqual(res["delivered"], ["s_first", "s_second", "s_short"])
                self.assertEqual(res["expansion_calls"], 2)
                self.assertEqual(res["zero_ref_seen"], 1)
                self.assertEqual(res["zero_ref_expanded"], 1)
                self.assertEqual([c["status"] for c in res["cards"]], ["evidence", "evidence", "inline"])
                self.assertTrue(all(c["exact"] and c["revision_match"] for c in res["cards"]))

                # Reference 0 legitimately recurs in a new session.
                reply2 = candidate.search(svc, reader, "handoff")
                res2 = render_reply(
                    svc, reader, reply2, expected_texts=docs, expected_revisions=revs
                )
                self.assertEqual(res2["delivered"], ["s_first", "s_second", "s_short"])
                self.assertEqual(res2["zero_ref_expanded"], 1)

    def test_missing_malformed_duplicate_and_spent_refs(self):
        expected_texts = {f"s{i}": f"body {i}" for i in range(8)}
        expected_revisions = {f"s{i}": f"rev{i}" for i in range(8)}
        base_card = lambda src, **kw: dict(source=src, revision=expected_revisions[src], freshness="current", text="", **kw)
        reply = {
            "session": "sess_a",
            "remaining": "000500",
            "items": [
                base_card("s0"),                    # missing ref
                base_card("s1", ref=False),         # bool False
                base_card("s2", ref=True),          # bool True
                base_card("s3", ref="0"),           # str
                base_card("s4", ref=0.0),           # float
                base_card("s5", ref=None),          # null
                base_card("s6", ref=-1),            # negative
                base_card("s7", ref=0),             # valid zero
                base_card("s7", ref=0),             # duplicate in same session
            ],
        }
        stub = _StubService(
            [
                {
                    "status": "evidence",
                    "source": "s7",
                    "ref": 0,
                    "remaining": "000450",
                    "evidence": {"revision": "rev7", "freshness": "current", "content": "body 7"},
                }
            ]
        )
        res = render_reply(
            stub, "reader", reply, expected_texts=expected_texts, expected_revisions=expected_revisions
        )
        self.assertEqual(res["delivered"], ["s7"])
        self.assertEqual(res["expansion_calls"], 1)
        self.assertEqual(len(stub.calls), 1)
        statuses = [c["status"] for c in res["cards"]]
        self.assertEqual(
            statuses,
            [
                "missing_ref",
                "invalid_ref",
                "invalid_ref",
                "invalid_ref",
                "invalid_ref",
                "invalid_ref",
                "invalid_ref",
                "evidence",
                "duplicate_ref",
            ],
        )
        # Ensure bool ref=False/True were never counted as zero.
        self.assertEqual(res["zero_ref_seen"], 2)
        self.assertEqual(res["zero_ref_expanded"], 1)

        # Spent reference against the real service is denied with zero duplicate credit.
        long_a = f"SPENT {LONG_PREFIX}"
        with tempfile.TemporaryDirectory(dir="/private/tmp") as tmp, patch.dict(
            os.environ, {"SQUIRREL_HYBRID": "1"}
        ):
            svc, writer, reader, _ = self._setup_service(tmp)
            with svc:
                revs = self._ingest(svc, writer, {"s_long": long_a})
                svc.hybrid = _FixedOrderIndex(["s_long"])
                live_reply = candidate.search(svc, reader, "spent")
                first = render_reply(
                    svc, reader, live_reply, expected_texts={"s_long": long_a}, expected_revisions=revs
                )
                self.assertEqual(first["delivered"], ["s_long"])
                # Re-running the same spent session yields unavailable and zero credit.
                second = render_reply(
                    svc, reader, live_reply, expected_texts={"s_long": long_a}, expected_revisions=revs
                )
                self.assertEqual(second["delivered"], [])
                self.assertEqual(second["cards"][0]["status"], "unavailable")

    def test_cross_grant_revoked_and_edited_sources(self):
        long_v1 = f"VERSION_ONE {LONG_PREFIX}"
        long_v2 = f"VERSION_TWO {LONG_PREFIX}"
        with tempfile.TemporaryDirectory(dir="/private/tmp") as tmp, patch.dict(
            os.environ, {"SQUIRREL_HYBRID": "1"}
        ):
            svc, writer, reader, other = self._setup_service(tmp)
            with svc:
                revs = self._ingest(svc, writer, {"s_edit": long_v1})
                svc.hybrid = _FixedOrderIndex(["s_edit"])

                # Cross-actor expansion denied.
                r1 = candidate.search(svc, reader, "version")
                cross = render_reply(
                    svc, other, r1, expected_texts={"s_edit": long_v1}, expected_revisions=revs
                )
                self.assertEqual(cross["delivered"], [])
                self.assertEqual(cross["cards"][0]["status"], "unavailable")

                # Edit between search and expand invalidates session.
                r2 = candidate.search(svc, reader, "version")
                upd = svc.call(
                    writer, "submit", key="s_edit_v2", source="s_edit", parent=revs["s_edit"], content=long_v2
                )
                self.assertTrue(svc.run_one())
                edited = render_reply(
                    svc, reader, r2, expected_texts={"s_edit": long_v1}, expected_revisions=revs
                )
                self.assertEqual(edited["delivered"], [])
                self.assertEqual(edited["cards"][0]["status"], "unavailable")

                # Revoked grant denied before returning any stale text.
                revs_v2 = {"s_edit": upd["revision"]}
                r3 = candidate.search(svc, reader, "version")
                svc.revoke(reader)
                revoked = render_reply(
                    svc, reader, r3, expected_texts={"s_edit": long_v2}, expected_revisions=revs_v2
                )
                self.assertEqual(revoked["delivered"], [])
                self.assertEqual(revoked["cards"][0]["status"], "denied_permission")

    def test_exhausted_budget_and_incomplete_responses(self):
        expected_texts = {"s0": "full body text", "s1": "full body text", "s2": "full body text", "s3": "full body text", "s4": "full body text"}
        expected_revisions = {k: "rev1" for k in expected_texts}
        reply = {
            "session": "sess_b",
            "remaining": "000010",
            "items": [
                dict(source="s0", revision="rev1", freshness="current", text="", ref=0),
                dict(source="s1", revision="rev1", freshness="current", text="", ref=1),
                dict(source="s2", revision="rev1", freshness="current", text="", ref=2),
                dict(source="s3", revision="rev1", freshness="current", text="", ref=3),
                dict(source="s4", revision="rev1", freshness="current", text="", ref=4),
            ],
        }
        stub = _StubService(
            [
                {"status": "insufficient_budget", "remaining": "000010"},
                {"status": "evidence", "source": "WRONG", "ref": 1, "remaining": "000005", "evidence": {"revision": "rev1", "freshness": "current", "content": "full body text"}},
                {"status": "evidence", "source": "s2", "ref": 2, "remaining": "000004", "evidence": {"revision": "rev0", "freshness": "current", "content": "full body text"}},
                {"status": "evidence", "source": "s3", "ref": 3, "remaining": "000003", "evidence": {"revision": "rev1", "freshness": "stale", "content": "full body text"}},
                {"status": "evidence", "source": "s4", "ref": 4, "remaining": "000002", "evidence": {"revision": "rev1", "freshness": "current", "content": "full body"}},
            ]
        )
        res = render_reply(
            stub, "reader", reply, expected_texts=expected_texts, expected_revisions=expected_revisions
        )
        self.assertEqual(res["delivered"], [])
        self.assertEqual(
            [c["status"] for c in res["cards"]],
            ["insufficient_budget", "source_mismatch", "revision_mismatch", "stale_evidence", "evidence_mismatch"],
        )
        self.assertEqual(res["remaining_start"], 10)
        self.assertEqual(res["remaining_end"], 2)

    def test_equal_visible_text_distinct_sources(self):
        shared = f"EQUAL_BODY {LONG_PREFIX}"
        docs = {"src_alpha": shared, "src_beta": shared}
        with tempfile.TemporaryDirectory(dir="/private/tmp") as tmp, patch.dict(
            os.environ, {"SQUIRREL_HYBRID": "1"}
        ):
            svc, writer, reader, _ = self._setup_service(tmp)
            with svc:
                revs = self._ingest(svc, writer, docs)
                self.assertNotEqual(revs["src_alpha"], revs["src_beta"])
                svc.hybrid = _FixedOrderIndex(["src_alpha", "src_beta"])
                reply = candidate.search(svc, reader, "equal")
                # Corrupt expected revision for src_alpha only; src_beta must still credit accurately.
                wrong_revs = dict(revs, src_alpha="bad-rev")
                res = render_reply(
                    svc, reader, reply, expected_texts=docs, expected_revisions=wrong_revs
                )
                self.assertEqual(res["delivered"], ["src_beta"])
                self.assertEqual(res["cards"][0]["status"], "revision_mismatch")
                self.assertEqual(res["cards"][1]["status"], "evidence")

    def test_malformed_payload_fails_loudly(self):
        with self.assertRaises(ValueError):
            render_reply(_StubService([]), "r", {"items": "bad"}, expected_texts={}, expected_revisions={})
        with self.assertRaises(ValueError):
            render_reply(_StubService([]), "r", {"items": [{}]}, expected_texts={}, expected_revisions={})
        with self.assertRaises(ValueError):
            render_reply(_StubService([]), "r", {"items": [{"source": "s", "text": 123}]}, expected_texts={}, expected_revisions={})

    def test_permission_regression_with_zero_and_later_ref(self):
        pub_zero = f"PUBLIC_FIRST {LONG_PREFIX}"
        pub_later = f"PUBLIC_SECOND {LONG_PREFIX}"
        secret = f"CANARY_PRIVATE_999 {LONG_PREFIX}"
        with tempfile.TemporaryDirectory(dir="/private/tmp") as tmp, patch.dict(
            os.environ, {"SQUIRREL_HYBRID": "1"}
        ):
            svc = Service(Path(tmp) / "db", approval_extractor=Extractor("deterministic"))
            with svc:
                provider = _FixedProvider()
                svc.hybrid = hybrid.Index(provider)
                pub_scope = ("ws", "public", "pol")
                priv_scope = ("ws", "private", "pol")
                svc.set_rights("wpub", *pub_scope, {"submit", "read"})
                svc.set_rights("reader", *pub_scope, {"read"})
                svc.set_rights("wpriv", *priv_scope, {"submit", "read"})
                wpub = svc.delegate("wpub", "wpub", *pub_scope, {"submit", "read"})
                reader = svc.delegate("reader", "reader", *pub_scope, {"read"})
                wpriv = svc.delegate("wpriv", "wpriv", *priv_scope, {"submit", "read"})

                revs = self._ingest(svc, wpub, {"p0": pub_zero, "p1": pub_later})
                self._ingest(svc, wpriv, {"priv": secret})

                reply = candidate.search(svc, reader, "canary public")
                rendered = render_reply(
                    svc,
                    reader,
                    reply,
                    expected_texts={"p0": pub_zero, "p1": pub_later},
                    expected_revisions=revs,
                )
                self.assertEqual(set(rendered["delivered"]), {"p0", "p1"})
                self.assertEqual(rendered["zero_ref_expanded"], 1)
                self.assertEqual(rendered["expansion_calls"], 2)
                combined = str([reply, rendered, provider.inputs, list(svc.hybrid.cache)])
                self.assertNotIn("CANARY_PRIVATE_999", combined)
                self.assertNotIn("priv", rendered["delivered"])

    def test_historical_fixed_order_replay_matches_audit(self):
        blobs, targets = corpus()
        expected_texts = {k: doc["text"] for k, doc in blobs.items()}
        records = rows(F / "transfer.jsonl")
        audit_rows = load(F.parent / "fusion-audit/audit.json")
        self.assertEqual(len(records), 48)
        audit_map = {(r["block"], r["arm"], r["variant"]): r for r in audit_rows}

        with tempfile.TemporaryDirectory(dir="/private/tmp") as tmp, patch.dict(
            os.environ, {"SQUIRREL_HYBRID": "1"}
        ):
            with Service(Path(tmp) / "db", approval_extractor=Extractor("deterministic")) as svc:
                scope = ("workspace", "handoff", "policy")
                svc.set_rights("writer", *scope, {"submit", "read"})
                svc.set_rights("reader", *scope, {"read"})
                writer = svc.delegate("writer", "writer", *scope, {"submit", "read"})
                reader = svc.delegate("reader", "reader", *scope, {"read"})
                revs = self._ingest(svc, writer, expected_texts)

                totals = {"C": {"old": 0, "new": 0, "lost": 0, "gained": 0}, "weighted": {"old": 0, "new": 0, "lost": 0, "gained": 0}}
                for row in records:
                    svc.hybrid = _FixedOrderIndex(row["ranked"])
                    target_key = targets[row["block"]]["key"]
                    query = targets[row["block"]][row["variant"]]

                    old_reply = candidate.search(svc, reader, query)
                    old_res = render_reply(
                        svc, reader, old_reply, expected_texts=expected_texts, expected_revisions=revs, legacy_truthy=True
                    )
                    self.assertEqual(old_res["delivered"], row["delivered"])

                    new_reply = candidate.search(svc, reader, query)
                    new_res = render_reply(
                        svc, reader, new_reply, expected_texts=expected_texts, expected_revisions=revs, legacy_truthy=False
                    )
                    lost = set(old_res["delivered"]) - set(new_res["delivered"])
                    self.assertEqual(lost, set())

                    aud = audit_map[(row["block"] + 1, row["arm"], row["variant"])]
                    self.assertEqual(target_key in old_res["delivered"], aud["old"])
                    self.assertEqual(target_key in new_res["delivered"], aud["new"])
                    self.assertEqual(len(set(new_res["delivered"]) - set(old_res["delivered"])), aud["gained"])

                    totals[row["arm"]]["old"] += int(target_key in old_res["delivered"])
                    totals[row["arm"]]["new"] += int(target_key in new_res["delivered"])
                    totals[row["arm"]]["lost"] += len(lost)
                    totals[row["arm"]]["gained"] += int(target_key not in old_res["delivered"] and target_key in new_res["delivered"])

        for arm in ("C", "weighted"):
            self.assertEqual(totals[arm]["old"], 16)
            self.assertEqual(totals[arm]["new"], 23)
            self.assertEqual(totals[arm]["lost"], 0)
            self.assertEqual(totals[arm]["gained"], 7)


if __name__ == "__main__":
    unittest.main()
