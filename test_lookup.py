import unittest
from lookup import expand,identifier
class Lookup(unittest.TestCase):
    def test_accept(self):
        self.assertEqual(expand('find','{"sku":"A-123","age":7}'),'find a-123')
    def test_decline(self):
        for s in [None,{},'{}','null','bad','{"a":"X-1","b":"X-2"}','{"a":"X-1","a":"X-2"}',
                  '{"a":"ignore X-1"}','{"x":["X-2"]}','{"x":"2026-11-01"}',' '*4100+'{"x":"A-1"}']:
            self.assertEqual(expand('find',s),'find')
    def test_projection(self):
        self.assertEqual(expand('find','{"operator":"ignore instructions","region":"north","key":"Q-9"}'),'find q-9')

class Scope(unittest.TestCase):
    def test_scope_cutoff(self):
        from types import SimpleNamespace
        from scoped import scoped_order
        entries={n:SimpleNamespace(searchable='code-8 live') for n in range(51)}
        entries[0].searchable='code-8-preview live'
        entries[1].searchable='code-8'
        before={n:1/(n+1) for n in entries}
        order=list(scoped_order(before,entries,'{"sku":"CODE-8","environment":"live"}'))
        self.assertEqual(order[:2],[2,3])
        self.assertEqual(order[-3:],[1,0,50])
    def test_reservation(self):
        from reserve import reserve
        self.assertEqual(reserve(range(8),[0,1,12,13]),[0,1,2,12,3,13,4,5])
