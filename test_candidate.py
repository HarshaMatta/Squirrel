"""Synthetic tests for the standalone opt-in adapter. No model or fixture imports."""
from unittest import TestCase
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
from candidate import LookupIndex, search, _request
from memengine.v2.service import Service

class Provider:
    dimension=3
    def __init__(self):
        self.inputs=[]
    def identity(self):
        return "offline"
    def embed(self, inputs):
        self.inputs.extend(inputs)
        return [[1.,0.,0.] for _ in inputs]

class Boundaries(TestCase):
    def test_revision_and_revocation(self):
        with TemporaryDirectory() as folder, patch.dict('os.environ',SQUIRREL_HYBRID='1'), Service(Path(folder)/'store') as svc:
            provider=Provider()
            svc.hybrid=LookupIndex(provider)
            rights={'read','submit'}
            def grant(user,space):
                scope=(space,'tasks','rules')
                svc.set_rights(user,*scope,rights)
                return svc.delegate(user,'client',*scope,rights)
            reader=grant('reader','allowed')
            private=grant('owner','other')
            def submit(token,key,text,parent=None):
                obj=svc.call(token,'submit',source='catalog',key=key,content=text,parent=parent)
                self.assertTrue(svc.run_one())
                return obj['revision']
            submit(private,'hidden','warehouse rack-32 confidential')
            prev=submit(reader,'one','warehouse rack-32 obsolete')
            req='{"sku":"rack-32","region":"east"}'
            for mode in 'EKRM':
                result=search(svc,reader,'warehouse',req,mode=mode)
                self.assertIn('obsolete',str(result))
                self.assertNotIn('confidential',str([provider.inputs,result,svc.hybrid.cache]))
                self.assertIsNone(_request.get())
            submit(reader,'two','warehouse rack-32 current east',prev)
            body=str(search(svc,reader,'warehouse',req,mode='M'))
            self.assertIn('current east',body)
            self.assertNotIn('obsolete',body)
            svc.revoke(reader)
            self.assertFalse(svc.hybrid.cache)
            calls=len(provider.inputs)
            with self.assertRaises(PermissionError):
                search(svc,reader,'warehouse',req,mode='M')
            self.assertEqual(calls,len(provider.inputs))
            self.assertIsNone(_request.get())
