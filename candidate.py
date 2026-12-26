"""Opt-in local retrieval client for already approved request projections.

Never pass a filesystem path or unprojected private document. Existing service
authorization and snapshot revalidation remain mandatory for every search.
"""
from contextvars import ContextVar

from memengine.v2.hybrid import Index
from lookup import expand
from scoped import scoped_order
from reserve import reserve

_request=ContextVar("squirrel_lookup",default=None)


class LookupIndex(Index):
    def search(self, actor, query, items, *, strategy="rerank", limit=8, _borrowed=None):
        config=_request.get()
        if config is None or config[0]!=query or strategy!="union":
            return super().search(actor,query,items,strategy=strategy,limit=limit,_borrowed=_borrowed)
        _,ticket,projection,mode=config
        scores,pending,route=super().search(actor,query,items,strategy=strategy,limit=max(50,limit),_borrowed=_borrowed)
        if route!="hybrid":
            return {k:1/(pos+1) for pos,k in enumerate(list(scores)[:limit])},pending,route
        order=scoped_order(scores,items,projection)
        selected=list(order)[:limit]
        if mode=="M":
            original,other,status=super().search(actor,ticket,items,strategy=strategy,limit=limit,_borrowed=pending)
            if status!="hybrid":
                return {k:1/(pos+1) for pos,k in enumerate(selected)},pending,status
            pending.update(other)
            selected=reserve(order,original,limit)
        return {k:1/(pos+1) for pos,k in enumerate(selected)},pending,route


def search(service, grant, ticket, projected_request=None, *, mode="E"):
    if mode not in {"E","K","R","M"}:
        raise ValueError("unsupported retrieval mode")
    query=expand(ticket,projected_request) if mode!="E" else ticket
    scoped=query!=ticket and mode in {"R","M"}
    if scoped and not isinstance(service.hybrid,LookupIndex):
        raise RuntimeError("lookup index required")
    token=_request.set((query,ticket,projected_request,mode) if scoped else None)
    try:
        reply=service.call(grant,"search",query=query,mode="strong",strategy="union",
                           budget=3400,hybrid_limit=8,compact=True)
        if "keyword_fallback" in reply.get("warnings",[]):
            raise RuntimeError("query embedding unavailable")
        return reply
    finally:
        _request.reset(token)
