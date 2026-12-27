"""Local experiment for lexical and dense interleaving."""
from itertools import cycle
from unittest.mock import patch

from candidate import LookupIndex, _request
from memengine.v2 import hybrid

ORDINARY_MERGE = hybrid.merge
SLOTS = (0,1,0,1,0,0,1,0,1,0)


def weighted_merge(lexical, semantic, *, limit=8, dense_first_on_empty_lexical=False):
    if not lexical or not semantic or not dense_first_on_empty_lexical:
        return ORDINARY_MERGE(lexical, semantic, limit=limit,
                              dense_first_on_empty_lexical=dense_first_on_empty_lexical)
    streams = tuple(iter(stream) for stream in (lexical, semantic))
    seen = {}
    for slot in cycle(SLOTS):
        for index in (slot,1-slot):
            key = next((key for key in streams[index] if key not in seen), None)
            if key is not None:
                seen[key] = 1/(len(seen)+1)
                break
        else:
            break
        if len(seen) >= limit:
            break
    return seen


class ObservedIndex(LookupIndex):
    def __init__(self, provider, weighted=False):
        super().__init__(provider)
        self.weighted = weighted
        self.order = None

    def search(self, actor, query, items, *, strategy="rerank", limit=8):
        self.order = None
        if strategy != "union" or _request.get() is not None:
            return super().search(actor,query,items,strategy=strategy,limit=limit)
        choose = weighted_merge if self.weighted else ORDINARY_MERGE

        def inspect(lexical, semantic, *, limit, dense_first_on_empty_lexical):
            selected = choose(lexical,semantic,limit=limit,
                              dense_first_on_empty_lexical=dense_first_on_empty_lexical)
            full = choose(lexical,semantic,limit=max(limit,len(items)),
                          dense_first_on_empty_lexical=dense_first_on_empty_lexical)
            assert list(selected)==list(full)[:limit]
            assert list(full)[:5]==list(ORDINARY_MERGE(lexical,semantic,limit=5,
                                dense_first_on_empty_lexical=dense_first_on_empty_lexical))
            self.order = [items[key].card["source"] for key in full]
            return selected

        with patch.object(hybrid,"merge",inspect):
            return super().search(actor,query,items,strategy=strategy,limit=limit)
