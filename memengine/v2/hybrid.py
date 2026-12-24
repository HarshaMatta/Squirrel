"""Opt-in exact cosine retrieval. Only authorized snapshots enter this module."""
import http.client
import json
import math
import os
import sys
import threading
from collections import OrderedDict, Counter

from .ranking import rank, ordered
from .records import digest

MODEL = "nomic-embed-text:latest"
PIN = "0a109f422b47e3a30ba2b10eca18548e944e8a23073ee3f3e947efcf3c45e59f"


class Ollama:
    dimension = 768

    @staticmethod
    def request(path, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", 11434, timeout=15)
        try:
            conn.request("GET" if body is None else "POST", "/api/"+path,
                         None if body is None else json.dumps(body),
                         {"Content-Type": "application/json"})
            response = conn.getresponse()
            if response.status != 200:
                raise ValueError("embedding provider unavailable")
            return json.loads(response.read(4 << 20))
        finally:
            conn.close()

    def identity(self):
        if not any(m["name"] == MODEL and m["digest"] == PIN
                   for m in self.request("tags")["models"]):
            raise ValueError("unrecognized model")
        return PIN

    def embed(self, inputs):
        return self.request("embed", dict(model=MODEL, input=inputs, truncate=False))["embeddings"]


def unit(row, dimension):
    if (not isinstance(row, list) or len(row) != dimension or
            any(type(v) not in (float, int) for v in row)):
        raise ValueError("invalid vector")
    norm = math.hypot(*row)
    if not norm or not math.isfinite(norm):
        raise ValueError("invalid norm")
    return tuple(v/norm for v in row)


def candidates(items):
    # An identical source excerpt must not bypass the attributed claim's links.
    def signature(node):
        c = node.card
        body = node.evidence["content"] if c.get("detail") == "expand_for_full_excerpt" else c["text"]
        return c.get("source"), c["revision"], body.strip().casefold()

    claims = {signature(n) for n in items.values() if n.card.get("id") and n.card["freshness"] == "current"}
    return {k: n for k, n in items.items()
            if n.card["freshness"] == "current" and
            not (n.card["status"] == "source" and signature(n) in claims)}


def merge(lexical, semantic):
    # Fill duplicate vacancies from the same list while both lists have hits.
    result = {}
    streams = (iter(lexical), iter(semantic))
    while len(result) < 8:
        size = len(result)
        for stream in streams:
            key = next((k for k in stream if k not in result), None)
            if key is not None and len(result) < 8:
                result[key] = 1 / (1 + len(result))
        if len(result) == size:
            break
    return result


class Index:
    def __init__(self, provider=None):
        self.provider = provider or Ollama()
        self.cache = OrderedDict()
        self.lock = threading.Lock()
        self.model = None
        self.dimension = getattr(self.provider, "dimension", None)
        self.routes = Counter()

    def _dense(self, actor, query, items):
        model = self.provider.identity()
        with self.lock:
            if self.model is not None and self.model != model:
                raise ValueError("changed model")
            dim = self.dimension
            keys = {k: (actor, model, dim, "nomic-v1", n.card.get("source"),
                        n.card["revision"], k, digest(n.searchable.encode()))
                    for k, n in items.items()}
            vectors = {k: self.cache[key] for k, key in keys.items() if key in self.cache}
        missing = [k for k in keys if k not in vectors]
        inputs = ["search_query: "+query] + ["search_document: "+items[k].searchable for k in missing]
        rows = []
        for start in range(0, len(inputs), 32):
            batch = inputs[start:start+32]
            data = self.provider.embed(batch)
            if not isinstance(data, list) or len(data) != len(batch):
                raise ValueError("invalid batch")
            dim = dim or len(data[0])
            rows.extend(unit(row, dim) for row in data)
        if self.provider.identity() != model:
            raise ValueError("model changed mid-request")
        with self.lock:
            if self.model is not None and (self.model, self.dimension) != (model, dim):
                raise ValueError("model drift")
            self.model, self.dimension = model, dim
        vectors.update(zip(missing, rows[1:], strict=True))
        pending = {(*keys[k][:2], dim, *keys[k][3:]): vectors[k] for k in missing}
        scores = {k: math.fsum(a*b for a,b in zip(rows[0], vectors[k])) for k in keys}
        return ordered({k: score for k, score in scores.items() if score > 0}), pending

    def search(self, actor, query, items):
        try:
            pool = candidates(items)
        except (KeyError, TypeError, AttributeError) as exc:
            # Corrupt source metadata cannot safely be used for keyword retrieval.
            raise ValueError("invalid evidence snapshot") from exc
        lexical = ordered(rank(query, pool, "bm25"))
        try:
            semantic, pending = self._dense(actor, query, pool)
        except (OSError, http.client.HTTPException, ValueError, TypeError, KeyError, OverflowError):
            return merge(lexical, []), {}, "keyword_fallback"
        return merge(lexical, semantic), pending, "hybrid"

    def invalidate(self):
        # The index is small and disposable. Drop every partition on scope changes.
        with self.lock:
            self.cache.clear()

    def publish(self, pending, route):
        # Called under the service lock only after the second authorization.
        with self.lock:
            self.cache.update(pending)
            while len(self.cache) > 2048:
                self.cache.popitem(last=False)
            self.routes[route] += 1
        if os.environ.get("SQUIRREL_TRACE") == "1":
            print("squirrel rerank route="+route, file=sys.stderr)
