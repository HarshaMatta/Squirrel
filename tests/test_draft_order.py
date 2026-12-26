"""Order follows visible provenance, never random span IDs."""
from unittest import TestCase
from memengine.v2.context import Item,group_drafts,assess_claim

def order(keys):
    items={}
    for key,(source,locator,text) in zip(keys,[('shared','A','red'),('shared','B','blue'),('next','C','green'),('main','Z','purple')],strict=True):
        items[key]=Item(dict(status='source',source=source,locator=locator,
                             freshness='current',text=f'Draft catalog warehouse {text}'))
    group_drafts(items)
    return [items[x].card['text'] for x in assess_claim(keys[-1],items,set())['group']]

class DraftOrder(TestCase):
    def test_permutations(self):
        self.assertEqual(order(['3','1','2','0']),order(['1','3','2','0']))
        self.assertEqual(len(set(order('abcd'))),4)

    def test_distinct_bodies_same_locator(self):
        def run(ids):
            items={k:Item(dict(text=f'Draft catalog warehouse {v}',source='same',locator='same',status='source'))
                   for k,v in zip(ids,['red','blue','green'])}
            group_drafts(items)
            return [items[k].card['text'] for k in items[ids[-1]].alternatives]
        self.assertEqual(run('abc'),run('bac'))
