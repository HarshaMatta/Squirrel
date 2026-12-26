"""Opt-in query expansion over a caller-projected, query-safe request only."""
import re
import json

def _unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError('duplicate field')
    return dict(pairs)

_NON_ID_FIELDS = frozenset({'region', 'environment'})

def parse_request(request):
    """Parse a projected JSON request once, rejecting duplicates, and extract a unique ID.

    Scope fields ('region', 'environment') are excluded from identifier scanning so values
    like 'prod-2' or 'staging-1' do not trigger false single-identifier ambiguity.
    """
    if not isinstance(request,str) or len(request)>4096 or len(request.encode('utf8','replace'))>4096:
        return None,None
    try:
        data=json.loads(request,object_pairs_hook=_unique)
    except (ValueError,RecursionError):
        return None,None
    if not isinstance(data,dict):
        return None,None
    values={v.casefold() for k,v in data.items()
            if k.casefold() not in _NON_ID_FIELDS and isinstance(v,str)
            and re.fullmatch(r'[a-zA-Z]{1,16}-[0-9]{1,12}',v)}
    key=next(iter(values)) if len(values)==1 else None
    return key,data

def identifier(request):
    key,_=parse_request(request)
    return key

def expand(ticket,request):
    key=identifier(request)
    return ticket+' '+key if key else ticket
