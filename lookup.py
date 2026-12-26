"""Opt-in query expansion over a caller-projected, query-safe request only."""
import re
import json

def _unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError('duplicate field')
    return dict(pairs)

def identifier(request):
    if not isinstance(request,str) or len(request)>4096 or len(request.encode('utf8','replace'))>4096:
        return None
    try:
        data=json.loads(request,object_pairs_hook=_unique)
    except (ValueError,RecursionError):
        return None
    if not isinstance(data,dict):
        return None
    values={v.casefold() for v in data.values() if isinstance(v,str)
            and re.fullmatch(r'[a-zA-Z]{1,16}-[0-9]{1,12}',v)}
    return next(iter(values)) if len(values)==1 else None

def expand(ticket,request):
    key=identifier(request)
    return ticket+' '+key if key else ticket
