"""Local-only tie-breaking signals from an explicitly projected request."""
import json
import re
from lookup import identifier

def scoped_order(scores,items,request):
    key=identifier(request)
    if not key:
        return scores
    fields=json.loads(request)
    values={v.casefold() for name in ('region','environment')
            if isinstance(v:=fields.get(name),str) and re.fullmatch('[a-zA-Z]{2,24}',v)}
    def priority(k):
        words=set(re.findall(r'[\w-]+',items[k].searchable.casefold()))
        return -(1+len(words & values)) if key in words else 0
    keys=list(scores)
    keys[:50]=sorted(keys[:50],key=priority)
    return {k:1/(1+n) for n,k in enumerate(keys)}
