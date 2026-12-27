"""Fresh services and model inputs from the original development queue."""
import sys,sqlite3,random,json,hashlib,tempfile,importlib.util,subprocess
from time import perf_counter as now
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch
from collections import Counter
import candidate
from memengine.v2 import context,hybrid
from lookup import expand
ROOT=Path(__file__).resolve().parent
W=ROOT.parent
P=W/'s18-private'
A=W/'phase1-private'
B=W/'phase2-private'
G=W.parent/'Squirrel_Goals_v1'
sys.path.insert(0,str(A/'standalone'))
from eval.sprint12_scale import runner,runtime,worker,inheritance
from eval.sprint12 import agent,memory
from eval.sprint12.agent import ref,canonical
def load(p):return json.loads(p.read_text())
def store(p,x):
    with p.open('x') as f:json.dump(x,f)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def rows(p):return [json.loads(s) for s in p.read_text().splitlines()]
m=load(A/'run/MANIFEST.json')
assert sha(A/'run/MANIFEST.json')=='e8eb5e2e9896e06d3fe95828137d6c0dbc5f52c7ac136ca9eb00cd7fb395e284'
assert Path(context.__file__).resolve()==ROOT/'memengine/v2/context.py'
legacy=W/'retrieval-15/memengine/v2/context.py'
assert sha(legacy)==m['hashes']['memengine/v2/context.py']
spec=importlib.util.spec_from_file_location('memengine.v2.legacy_context',legacy)
old=importlib.util.module_from_spec(spec);spec.loader.exec_module(old)
stable=context.group_drafts
db=sqlite3.connect(f"file:{A}/run/checkpoints/run.sqlite?immutable=1",uri=True)
prior={k:json.loads(j) for k,j in db.execute("select scenario,result from jobs where arm='sender'")}
sample=list(load(B/'plan.json')['order'])
drafts=[k for k,q in m['fixture_catalog'].items() if q['mechanism']=='distractors/label routing']
def fixtures():
    items={i.fixture.id:i for i in runner.scheduled('main',833)}
    for k,i in items.items():
        raw=canonical([asdict(i),[(n,asdict(e)) for n,e in runner.history(i)]])
        assert hashlib.sha256(raw.encode()).hexdigest()==m['fixture_catalog'][k]['hash']
    return items
def events(i):return worker.sender_events(i.fixture,runner.history(i),prior.get(i.fixture.id,{}))
class Log:
    def __init__(self):self.tokens=0
    def add(self,kind,**kw):self.tokens+=kw.get('tokens') or 0
class Local:
    dimension=768
    def __init__(self,vectors=None):
        self.vectors=vectors or {};self.log=Log();self.calls=[]
    def identity(self):return m['models'][agent.EMBED]
    def embed(self,inputs):
        self.calls.extend(inputs)
        missing=[x for x in inputs if x not in self.vectors]
        new=dict(zip(missing,runtime.embed(missing,self.log,'local') if missing else [],strict=True))
        return [list(new[x] if x in new else self.vectors[x]) for x in inputs]
def response(svc,reader,s,arm):
    reply=candidate.search(svc,reader,s.ticket,s.files.get('request.json'),mode='E' if arm=='E' else 'M')
    lines=[f"Squirrel view: {reply['status']}; warnings: {', '.join(reply.get('warnings', []))}"]
    seen=set()
    for item in reply['items']:
        body=item['text']
        if not body and 'ref' in item:
            body=svc.call(reader,'expand',session=reply['session'],ref=item['ref']).get('evidence',{}).get('content','')
        if body and body not in seen:
            seen.add(body)
            lines.append(f"{item['status']} ({item['freshness']}): {body}")
    return memory.pack(lines),reply
def build(i,arm,provider,timing=False):
    s=i.fixture;ev=events(i)
    tags={'['+ref(s.id,n)+']':n for n,e in ev if not e.private}
    hidden=[ref(s.id,n) for n,e in ev if e.private]
    rawsearch=hybrid.Index.search
    scope=candidate.scoped_order
    out={}
    def rank(keys,items):
        ids=[next(tags[w] for w in items[x].searchable.split() if w in tags) for x in keys]
        assert len(ids)==len(set(ids))
        out['rank']=ids
    def observe(self,actor,query,items,**kw):
        scores,pending,route=rawsearch(self,actor,query,items,**dict(kw,limit=max(50,len(items))))
        if 'rank' not in out:rank(scores,items)
        return (scores if kw['limit']==50 else dict(list(scores.items())[:kw['limit']])),pending,route
    def rerank(scores,items,request):
        scores=scope(scores,items,request);rank(scores,items)
        return scores
    with tempfile.TemporaryDirectory(dir='/private/tmp') as tmp, runtime.receiver_runtime('stability'),patch.object(context,'group_drafts',stable if arm=='S' else old.group_drafts):
        start=now()
        with memory.squirrel(s,ev,Path(tmp)/'store',Log(),'E',provider.identity()) as (svc,reader,_):
            svc.hybrid=candidate.LookupIndex(provider)
            out['ingestion']=now()-start
            if timing:
                for stage in ('cold','warm'):
                    t=now();body,reply=response(svc,reader,s,arm);out[stage]=now()-t
                    if stage=='cold':first=body
                    else:assert body==first
            else:
                with patch.object(hybrid.Index,'search',observe),patch.object(candidate,'scoped_order',rerank):
                    body,reply=response(svc,reader,s,arm)
            audit=str([body,reply,provider.calls,list(svc.hybrid.cache)])
            assert 'CANARY_' not in audit and not any(x in audit for x in hidden)
            out.update(body=body,ids=[n for tag,n in tags.items() if tag in body],tokens=provider.log.tokens)
            assert all(memory.line(s,n,dict(ev)[n]) in body for n in out['ids'])
    return out
def regenerate():
    items=fixtures()
    assert agent.models()==m['models']
    assert all(sha(A/'standalone'/p)==v for p,v in m['hashes'].items())
    rng=random.Random(18101)
    order=list(dict.fromkeys(sample+drafts+list(items)))
    assert len(order)==833 and len(drafts)==11
    store(P/'freeze.json',dict(sample=sample,drafts=drafts,order=order,models=m['models'],options=m['options'],protocol=sha(G/'reviews/freeze-18.1.md'),source=sha(Path(__file__)),engine=sha(Path(context.__file__))))
    with (P/'rebuild.jsonl').open('x') as f:
        for k in order:
            i=items[k];s=i.fixture
            t=now();inputs,_=inheritance.fingerprints(s,events(i),m['models'])
            query=expand(s.ticket,s.files.get('request.json'))
            if query!=s.ticket:inputs.append('search_query: '+query)
            log=Log();idx=dict(zip(inputs,runtime.embed(inputs,log,'reindex'),strict=True))
            row=dict(id=k,index_s=now()-t,tokens=log.tokens)
            arms=['M','S'] if k in drafts or k in sample or any(set(context.terms(e.text))&{'draft','proposed','tentative','preliminary','disputed','unapproved'} for n,e in events(i)) else ['S']
            if k in sample:arms.append('E')
            for arm in rng.sample(arms,len(arms)):
                row[arm]=[build(i,arm,Local(idx)) for _ in range(3 if k in drafts and arm!='E' else 1)]
            row['seconds']=now()-t
            print(json.dumps(row),file=f,flush=True)
if __name__=='__main__':regenerate()
