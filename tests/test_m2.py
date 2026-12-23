import subprocess
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from memengine.baselines import count
from memengine.notes import encode
from memengine.v2.records import Claim, load
from memengine.v2.server import dispatch
from memengine.v2.service import (
    ACTIONS, MAX_ATTEMPTS, Conflict, FreshnessUnavailable, Service, Unavailable, extract,
)


def grant(service, user, agent, permissions=ACTIONS, space="demo", task="export", policy="team"):
    service.set_rights(user, space, task, policy, permissions)
    return service.delegate(user, agent, space, task, policy, permissions)


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.s = self.enterContext(Service(self.root))
        self.a = grant(self.s, "ana", "author")
        self.b = grant(self.s, "ben", "reviewer", {"read", "contribute"})

    def submit(self, name="one", parent=None):
        return self.s.call(self.a, "submit", source="doc", key=name, parent=parent,
                           content="Content "+name)

    def read(self, **kwargs):
        return self.s.call(self.b, "retrieve", source="doc", **kwargs)

    def contribute(self, revision):
        return self.s.call(self.b, "contribute", key="note", source="doc", revision=revision,
                           assertion="Use a marker", conditions=["legacy only"])

    def test_identity_delegation_and_audit(self):
        job = self.submit()
        for options in (dict(space="other"), dict(task="other"), dict(policy="other")):
            t = grant(self.s, "eve", "agent", **options)
            for op, args in [("job", dict(job=job["job"])), ("retrieve", dict(source="doc")),
                             ("inspect", dict(source="doc", revision=job["revision"]))]:
                with self.assertRaises(Unavailable):
                    self.s.call(t, op, **args)
        with self.assertRaises(PermissionError):
            self.s.delegate("ben", "bad", "demo", "export", "team", ACTIONS)
        with self.assertRaises(PermissionError):
            self.s.call(self.b, "delete", source="doc", version=1)
        with self.assertRaises(PermissionError):
            self.s.call("fake", "retrieve", source="doc")
        self.contribute(job["revision"])
        claims = self.read()["claims"]
        self.assertEqual((claims[0]["user"], claims[0]["agent"]), ("ben", "reviewer"))
        audit = list(map(tuple, self.s.db.execute("SELECT * FROM audit")))
        self.assertIn("deny", str(audit))
        for private in ("Content one", "Use a marker", self.a, self.b):
            self.assertNotIn(private, str(audit))

    def test_atomic_requests(self):
        with ThreadPoolExecutor(6) as pool:
            results = list(pool.map(lambda _: self.submit(), range(12)))
        self.assertEqual(len({r["job"] for r in results}), 1)
        first = results[0]
        with self.assertRaises(Conflict):
            self.submit("two")
        with self.assertRaises(Conflict):
            self.submit("one", first["revision"])
        with self.assertRaises(Conflict):
            self.submit("two", "bad")
        self.assertEqual(self.contribute(first["revision"]), self.contribute(first["revision"]))
        self.assertEqual(len(self.read()["claims"]), 1)
        self.assertEqual(self.s.one("SELECT count(*) FROM jobs")[0], 1)
        self.assertEqual(self.s.one("SELECT count(*) FROM revisions")[0], 1)

    def test_rollback(self):
        with patch.object(self.s, "_audit", side_effect=RuntimeError()):
            with self.assertRaises(RuntimeError):
                self.submit()
        for table in ("sources", "jobs", "requests", "revisions"):
            self.assertEqual(self.s.one(f"SELECT count(*) FROM {table}")[0], 0)
        self.assertEqual(self.submit()["version"], 1)

    def test_progressive_and_strong(self):
        first = self.submit()["revision"]
        self.s.run_one()
        self.contribute(first)
        second = self.submit("two", first)
        self.assertEqual(self.read()["claims"][0]["freshness"], "stale")
        self.assertEqual(self.read()["revision"], second["revision"])
        evidence = self.s.call(self.b, "inspect", source="doc", revision=second["revision"])
        self.assertEqual(evidence["content"], "Content two")
        self.assertEqual(self.s.call(self.b, "inspect", source="doc", revision=first)["freshness"], "stale")
        with self.assertRaises(FreshnessUnavailable):
            self.read(mode="strong", timeout_ms=0)
        self.s.start()
        self.assertEqual(self.read(mode="strong")["claims"], [])
        self.assertEqual(self.read()["claims"][0]["revision"], first)
        self.assertEqual(self.read(query="unknown")["claims"], [])
        with self.assertRaises(ValueError):
            self.read(budget=1)
        capacity = count(encode(self.read()))
        self.assertTrue(self.read(budget=capacity-1)["truncated"])
        self.assertEqual(count(encode(self.read(budget=capacity))), capacity)
        _, rows, blobs = load(self.s.snapshot(self.b, "doc"))
        self.assertEqual(len(blobs), 2)
        proposal = next(r for r in rows if isinstance(r, Claim))
        self.assertEqual(proposal.status, "attributed")
        self.assertEqual(proposal.validity, first)

    def test_revocation_during_wait(self):
        self.submit()
        waiting = threading.Event()
        original = self.s.changed.wait

        def wait(timeout):
            waiting.set()
            return original(timeout)

        with patch.object(self.s.changed, "wait", wait), ThreadPoolExecutor(1) as pool:
            future = pool.submit(self.read, mode="strong", timeout_ms=2000)
            self.assertTrue(waiting.wait(1))
            self.s.revoke(self.b)
            with self.assertRaises(PermissionError):
                future.result(timeout=1)
        self.assertEqual(self.s.call(self.a, "retrieve", source="doc")["version"], 1)

    def test_wait_follows_new_revision(self):
        first = self.submit()["revision"]
        waiting = threading.Event()
        original = self.s.changed.wait

        def wait(timeout):
            waiting.set()
            return original(timeout)

        with patch.object(self.s.changed, "wait", wait), ThreadPoolExecutor(1) as pool:
            future = pool.submit(self.read, mode="strong", timeout_ms=2000)
            self.assertTrue(waiting.wait(1))
            second = self.submit("two", first)
            self.s.run_one()
            result = future.result(timeout=1)
        self.assertEqual(result["revision"], second["revision"])
        self.assertEqual(result["processing"], "complete")

    def test_wait_expires_and_rechecks_access(self):
        self.submit()
        with self.assertRaises(FreshnessUnavailable):
            self.read(mode="strong", timeout_ms=10)
        for mode in ("strong", "progressive"):
            self.s.set_rights("ben", "demo", "export", "team", set())
            with self.assertRaises(PermissionError):
                self.read(mode=mode, timeout_ms=0)

    def test_source_restricted_while_working(self):
        first = self.submit()["revision"]
        self.s.set_rights("ben", "demo", "export", "team", ACTIONS)
        submitter = self.s.delegate("ben", "uploader", "demo", "export", "team", ACTIONS)
        job = self.s.call(submitter, "submit", source="doc", key="second",
                          parent=first, content="Changed")
        def restrict(content):
            self.s.call(self.a, "restrict", source="doc", version=2)
            return extract(content)

        self.s.processor = restrict
        self.s.run_one()
        self.assertEqual(self.s.call(self.a, "job", job=job["job"])["error"], "ineligible")
        with self.assertRaises(Unavailable):
            self.read()

    def test_worker_races(self):
        first = self.submit()
        entered = threading.Event()
        release = threading.Event()

        def slow(content):
            if content == "Content one":
                entered.set()
                release.wait(3)
            return extract(content)

        self.s.processor = slow
        with ThreadPoolExecutor(1) as pool:
            old = pool.submit(self.s.run_one)
            try:
                self.assertTrue(entered.wait(1))
                self.assertEqual(self.read()["processing"], "running")
                second = self.submit("two", first["revision"])
                self.s.run_one()
                self.assertEqual(self.read(mode="strong")["revision"], second["revision"])
            finally:
                release.set()
            old.result()
        self.assertEqual(self.s.call(self.b, "job", job=first["job"])["state"], "superseded")
        self.assertEqual(self.s.one("SELECT count(*) FROM chunks")[0], 1)

    def test_delete_during_extraction(self):
        job = self.submit()
        self.contribute(job["revision"])
        self.read()

        def delete(content):
            self.s.call(self.a, "delete", source="doc", version=1)
            return extract(content)

        self.s.processor = delete
        self.s.run_one()
        for fn in (self.read, self.submit, lambda: self.s.snapshot(self.a, "doc"),
                   lambda: self.s.call(self.b, "inspect", source="doc", revision=job["revision"]),
                   lambda: self.s.call(self.b, "job", job=job["job"])):
            with self.assertRaises(Unavailable):
                fn()
        for table in ("chunks", "revisions", "claims"):
            self.assertEqual(self.s.one(f"SELECT count(*) FROM {table}")[0], 0)

    def test_rights_change_during_extraction(self):
        job = self.submit()

        def withdraw(content):
            self.s.set_rights("ana", "demo", "export", "team", {"read"})
            return extract(content)

        self.s.processor = withdraw
        self.s.run_one()
        self.assertEqual(self.s.call(self.b, "job", job=job["job"])["error"], "ineligible")
        self.assertEqual(self.s.one("SELECT count(*) FROM chunks")[0], 0)
        with self.assertRaises(PermissionError):
            self.submit()

    def test_restrict_and_replay(self):
        revision = self.submit()["revision"]
        self.contribute(revision)
        with self.assertRaises(Conflict):
            self.s.call(self.a, "restrict", source="doc", version=0)
        self.s.call(self.a, "restrict", source="doc", version=1)
        with self.assertRaises(Unavailable):
            self.read()
        with self.assertRaises(Unavailable):
            self.contribute(revision)
        self.assertEqual(self.s.call(self.a, "retrieve", source="doc")["version"], 2)

    def test_failed_job(self):
        def fail(content):
            raise ValueError("private detail")
        self.s.processor = fail
        job = self.submit()
        self.s.start()
        started = time.monotonic()
        with self.assertRaises(FreshnessUnavailable):
            self.read(mode="strong", timeout_ms=2000)
        self.assertLess(time.monotonic()-started, 2)
        status = self.s.call(self.b, "job", job=job["job"])
        self.assertEqual(status["attempts"], MAX_ATTEMPTS)
        self.assertEqual(status["state"], "failed")
        self.assertNotIn("private", str(status))

    def test_local_controls(self):
        with self.assertRaises(BlockingIOError):
            Service(self.root)
        self.assertEqual(dispatch(b'{"operation":"delegate","token":"x"}\n', self.s.call),
                         {"error": "invalid"})
        self.assertEqual(dispatch(b'{"token":"a","token":"b"}\n', self.s.call), {"error": "invalid"})
        data = dict(operation="submit", token=self.a, source="doc", parent=None,
                    content="text", key="id", user="other")
        self.assertEqual(dispatch((encode(data)+"\n").encode(), self.s.call), {"error": "invalid"})


class Restart(unittest.TestCase):
    def test_process_death(self):
        code = """
import os,sys
from memengine.v2.service import Service
s = Service(sys.argv[1])
if sys.argv[2] == 'during':
    s.processor = lambda _: os._exit(71)
s.run_one()
os._exit(72)
"""
        with tempfile.TemporaryDirectory() as folder:
            with Service(folder) as s:
                token = grant(s, "user", "app")
                args = dict(source="rule", parent=None, key="same", content="initial")
                response = s.call(token, "submit", **args)
            for phase, exit_code in (("during", 71), ("after", 72)):
                result = subprocess.run([sys.executable, "-c", code, folder, phase])
                self.assertEqual(result.returncode, exit_code)
            with Service(folder) as s:
                self.assertEqual(s.call(token, "submit", **args), response)
                self.assertEqual(s.call(token, "job", job=response["job"])["state"], "complete")
                self.assertFalse(s.run_one())
                self.assertEqual(s.one("SELECT count(*) FROM chunks")[0], 1)
