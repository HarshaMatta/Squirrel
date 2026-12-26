from unittest import TestCase
from memengine.v2.hybrid import Index
from memengine.v2.context import Item
from test_candidate import Provider

class PendingReuse(TestCase):
    def test_pending_is_local_and_partitioned(self):
        provider=Provider()
        index=Index(provider)
        card=dict(source='data',revision='v1',text='active inventory',status='source',freshness='current')
        def call(user='reader',**updates):
            provider.inputs.clear()
            return index.search(user,'inventory',{'unit':Item(card | updates)},strategy='union',_borrowed=pending)
        pending={}
        order,pending,route=call()
        self.assertEqual(route,'hybrid')
        self.assertTrue(pending)
        self.assertEqual(len(provider.inputs),2)
        self.assertEqual(call(),(order,{},'hybrid'))
        self.assertEqual(provider.inputs,['search_query: inventory'])
        for change in [dict(user='other'),dict(revision='v2'),dict(text='changed'),dict(source='other')]:
            self.assertTrue(call(**change)[1])
            self.assertEqual(len(provider.inputs),2)
        self.assertFalse(index.cache)
