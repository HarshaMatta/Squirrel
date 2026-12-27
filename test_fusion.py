import itertools
import os
import sys
import unittest
from dataclasses import replace
from unittest.mock import patch

from fusion import ORDINARY_MERGE, ObservedIndex, weighted_merge
from rebuild import Local, W, fixtures, load


class FusionTest(unittest.TestCase):
    def test_prefix_and_protected_streams(self):
        lexical=[f'L{i}' for i in range(1,9)]
        dense=[f'D{i}' for i in range(1,9)]
        small=list(weighted_merge(lexical,dense,dense_first_on_empty_lexical=True))
        self.assertEqual(small,['L1','D1','L2','D2','L3','L4','D3','L5'])
        self.assertTrue({'L1','L3','D3'}<=set(small))
        self.assertIn('D4',ORDINARY_MERGE(lexical,dense,dense_first_on_empty_lexical=True))
        self.assertNotIn('D4',small)
        complete=list(weighted_merge(lexical,dense,limit=16,dense_first_on_empty_lexical=True))
        self.assertEqual(sum(x.startswith('L') for x in complete[:10]),6)
        self.assertEqual(complete[:8],small)

    def test_overlap_and_exhaustion(self):
        permutations=[(),*itertools.permutations('abcd',2),*itertools.permutations('abcd')]
        for left,right in itertools.product(permutations,repeat=2):
            expected=list(ORDINARY_MERGE(left,right,limit=5,dense_first_on_empty_lexical=True))
            self.assertEqual(expected,list(weighted_merge(left,right,limit=5,dense_first_on_empty_lexical=True)))
            result=list(weighted_merge(left,right,limit=10,dense_first_on_empty_lexical=True))
            self.assertEqual(set(result),set(left)|set(right))
            self.assertEqual(len(result),len(set(result)))
        self.assertEqual(list(weighted_merge(['a','a','b'],['a','a','b'],
                                            dense_first_on_empty_lexical=True)),['a','b'])

    def test_protected_ledger_service(self):
        sys.path.append(str(W/'module-18'))
        import controls
        plan=load(W/'module-private/plan.json')
        fixture=replace(fixtures()[next(iter(plan['schedule']))].fixture,ticket='Ledger handoff',
                        files={path:'' for path in controls.PATHS})
        with patch.dict(os.environ), patch.object(controls,'ModuleIndex',lambda provider,paths:ObservedIndex(provider,weighted=True)):
            result=controls.run_control(fixture,'protected')
            self.assertEqual(result['delivered'],{'C':list(range(8)),'module':list(range(8))})
            result=controls.run_control(fixture,'keyed')
            self.assertEqual(result['delivered']['C'],result['delivered']['module'])
