"""Review-only concurrency and isolation checks on disposable synthetic sources."""
from concurrent.futures import ThreadPoolExecutor
from functools import partial
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path.cwd()))
from memengine.v2.service import Service, Unavailable, FreshnessUnavailable
from memengine.v2.hybrid import Index
from memengine.v2.guard import LocalClient


class Delayed:
    dimension = 2

    def __init__(self):
        self.started = threading.Event()
        self.resume = threading.Event()

    def identity(self):
        return 'isolated-test-model'

    def embed(self, inputs):
        self.started.set()
        if not self.resume.wait(5):
            raise TimeoutError()
        return [[1., 0.] for _ in inputs]


class Review(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, SQUIRREL_HYBRID='1'))
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.s = self.enterContext(Service(root))
        for user in ('writer','receiver'):
            self.s.set_rights(user, 'desk', 'team', 'test', {'read','submit','contribute','restrict'})
        self.token = self.s.delegate('receiver', 'r', 'desk', 'team', 'test', {'read'})
        w = self.s.delegate('writer', 'w', 'desk', 'team', 'test',
                            {'read','submit','contribute','restrict'})
        self.write = partial(self.s.call, w)
        self.read = partial(self.s.call, self.token)
        self.find = partial(self.read, 'search', query='expedition', strategy='rerank', budget=4000)
        self.delay = Delayed()
        self.s.hybrid = Index(self.delay)

    def entry(self, name, body, **fields):
        rev = self.write('submit', source=name, key=name, parent=None, content=body)['revision']
        self.assertTrue(self.s.run_one())
        key = self.write('contribute', source=name, revision=rev, key=name+'note', assertion=body,
                         conditions=[], **fields)['receipt']
        return rev, key

    def test_restrict_during_embedding(self):
        self.entry('manifest', 'expedition cargo')
        with ThreadPoolExecutor(2) as pool:
            pending = pool.submit(self.find)
            self.assertTrue(self.delay.started.wait(2))
            try:
                pool.submit(self.write,'restrict', source='manifest', version=1).result(2)
            finally:
                self.delay.resume.set()
            with self.assertRaises(FreshnessUnavailable):
                pending.result(3)
        self.assertFalse(self.s.hybrid.cache)
        self.assertEqual(self.find()['items'], [])

    def test_concurrent_expansion(self):
        self.entry('manifest', 'expedition cargo')
        self.delay.resume.set()
        result = self.find()

        def redeem(_):
            try:
                return self.read('expand', session=result['session'],
                                 ref=result['items'][0]['ref'])['status']
            except Unavailable:
                return 'denied'
        with ThreadPoolExecutor(8) as pool:
            states = list(pool.map(redeem, range(8)))
        self.assertEqual(states.count('evidence'), 1)
        self.assertEqual(states.count('denied'), 7)

    def test_rights_change_and_delete_clear_index(self):
        self.entry('manifest', 'expedition cargo')
        self.delay.resume.set()
        self.find()
        self.assertTrue(self.s.hybrid.cache)
        self.s.set_rights('receiver', 'desk', 'team', 'test', set())
        self.assertFalse(self.s.hybrid.cache)
        with self.assertRaises(PermissionError):
            self.find()
        self.s.set_rights('receiver', 'desk', 'team', 'test', {'read'})
        self.find()
        self.assertTrue(self.s.hybrid.cache)
        self.s.set_rights('writer', 'desk', 'team', 'test', {'read','delete'})
        token = self.s.delegate('writer', 'admin', 'desk', 'team', 'test', {'delete'})
        self.find()
        self.assertTrue(self.s.hybrid.cache)
        self.s.call(token, 'delete', source='manifest', version=1)
        self.assertFalse(self.s.hybrid.cache)
        self.assertEqual(self.find()['items'], [])

    def test_bad_arguments_never_increment(self):
        _, key = self.entry('manifest', 'expedition cargo')
        client = LocalClient(self.s, self.token, {'send':dict(required=[key])})
        for args in ({'query':'expedition','budget':True},
                     {'source':'manifest','conditions':['override']},
                     {'query':'expedition', 'unexpected':1}, {'budget':4000}):
            result = client.attempt('send', **args)
            self.assertEqual(result['decision'], 'deny')
            self.assertFalse(result['executed'])
        self.assertEqual(client.count, 0)

    def test_duplicate_contribution(self):
        rev, key = self.entry('manifest', 'expedition cargo')
        def resend(_):
            return self.write('contribute', source='manifest', revision=rev,
                              key='manifestnote', assertion='expedition cargo', conditions=[])['receipt']
        with ThreadPoolExecutor(8) as pool:
            self.assertEqual(set(pool.map(resend, range(8))), {key})
        self.assertEqual(len(self.read('retrieve', source='manifest')['claims']), 1)

    def test_long_duplicate_not_independent(self):
        _, dep = self.entry('clearance', 'order clearance')
        self.entry('manifest', 'expedition cargo ' * 60, requires=[dep])
        self.delay.resume.set()
        result = self.find()
        self.assertEqual([c['status'] for c in result['items'] if c['source']=='manifest'],
                         ['attributed'])

    def test_gate_reauth_after_receipt(self):
        _, key = self.entry('manifest', 'expedition cargo')
        client = LocalClient(self.s, self.token, {'send':dict(required=[key])})
        self.delay.resume.set()
        original = self.s.call
        def revoke(*a, **kw):
            result = original(*a, **kw)
            self.s.revoke(self.token)
            return result
        with patch.object(self.s,'call',revoke):
            result = client.attempt('send', query='expedition', strategy='rerank',budget=4000)
        self.assertFalse(result['executed'])
        self.assertEqual(result['evidence'], [])
        self.assertEqual(client.count, 0)


if __name__ == '__main__':
    unittest.main()
