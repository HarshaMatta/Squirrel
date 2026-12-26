"""Local-only tie-breaking signals from an explicitly projected request."""
import re
from lookup import parse_request

_SCOPE_VALUE = re.compile(r'[a-zA-Z][a-zA-Z0-9-]{0,30}[a-zA-Z0-9]')

def scoped_order(scores,items,request):
    key,fields=parse_request(request)
    if not key or not fields:
        return scores
    values={v.casefold() for name in ('region','environment')
            if isinstance(v:=fields.get(name),str) and _SCOPE_VALUE.fullmatch(v)}
    def priority(k):
        words=set(re.findall(r'[\w-]+',items[k].searchable.casefold()))
        return -(1+len(words & values)) if key in words else 0
    keys=list(scores)
    keys[:50]=sorted(keys[:50],key=priority)
    return {k:1/(1+n) for n,k in enumerate(keys)}
