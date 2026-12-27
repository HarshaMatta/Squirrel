"""Opt-in exact cosine retrieval. Only authorized snapshots enter this module."""
import http.client
import json
import math
import os
import sys
import threading
import time
from collections import OrderedDict, Counter
from urllib.parse import urlparse

from . import decompose as _decompose
from .ranking import rank, ordered
from .records import digest

MODEL = "nomic-embed-text:latest"
PIN = "0a109f422b47e3a30ba2b10eca18548e944e8a23073ee3f3e947efcf3c45e59f"
_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def ollama_config():
    """Resolve Ollama endpoint and auth headers, rejecting non-loopback hosts unless opted in."""
    raw_url = os.environ.get("SQUIRREL_OLLAMA_URL", "http://127.0.0.1:11434").strip()
    if not raw_url:
        raw_url = "http://127.0.0.1:11434"
    parsed = urlparse(raw_url)
    scheme = (parsed.scheme or "").lower()
    if scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("invalid SQUIRREL_OLLAMA_URL")
    if parsed.username or parsed.password:
        raise ValueError("credentials in SQUIRREL_OLLAMA_URL are not allowed")
    host = parsed.hostname
    if host.lower() not in _LOOPBACK_HOSTS and os.environ.get("SQUIRREL_OLLAMA_ALLOW_REMOTE", "0") != "1":
        raise ValueError("remote Ollama URL requires SQUIRREL_OLLAMA_ALLOW_REMOTE=1")
    port = parsed.port or (443 if scheme == "https" else 80)
    base_path = parsed.path.rstrip("/")
    headers = {"Content-Type": "application/json"}
    token = os.environ.get("SQUIRREL_OLLAMA_TOKEN", "")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return dict(scheme=scheme, host=host, port=port, base_path=base_path, headers=headers)


def ollama_connection(cfg, timeout=15):
    cls = http.client.HTTPSConnection if cfg["scheme"] == "https" else http.client.HTTPConnection
    return cls(cfg["host"], cfg["port"], timeout=timeout)


class Ollama:
    dimension = 768

    def __init__(self):
        self.metrics = Counter()
        self._metrics_lock = threading.Lock()

    @staticmethod
    def request(path, body=None):
        cfg = ollama_config()
        conn = ollama_connection(cfg, timeout=15)
        try:
            conn.request("GET" if body is None else "POST", f"{cfg['base_path']}/api/{path}",
                         None if body is None else json.dumps(body),
                         cfg["headers"])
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
        start = time.perf_counter_ns()
        response = self.request("embed", dict(model=MODEL, input=inputs, truncate=False))
        with self._metrics_lock:
            self.metrics["embedding_requests"] += 1
            self.metrics["embedding_inputs"] += len(inputs)
            self.metrics["embedding_ns"] += time.perf_counter_ns() - start
            self.metrics["embed_ms"] = round(self.metrics["embedding_ns"] / 1_000_000, 3)
            if type(response.get("prompt_eval_count")) is int:
                self.metrics["embedding_tokens"] += response["prompt_eval_count"]
            else:
                self.metrics["missing_token_counts"] += 1
        return response["embeddings"]


def unit(row, dimension):
    if (not isinstance(row, list) or len(row) != dimension or
            any(type(v) not in (float, int) for v in row)):
        raise ValueError("invalid vector")
    norm = math.hypot(*row)
    if not norm or not math.isfinite(norm):
        raise ValueError("invalid norm")
    return tuple(v/norm for v in row)


def _tie_key(items):
    def key(k):
        item = items[k]
        c = item.card
        body = item.evidence["content"] if c.get("detail") == "expand_for_full_excerpt" and item.evidence else c["text"]
        return (c.get("source", ""), c.get("locator", ""), c.get("status", ""), digest(body.encode()))
    return key


def candidates(items):
    # An identical source excerpt must not bypass the attributed claim's links.
    def signature(node):
        c = node.card
        body = node.evidence["content"] if c.get("detail") == "expand_for_full_excerpt" and node.evidence else c["text"]
        return c.get("source"), c["revision"], body.strip().casefold()

    claims = {signature(n) for n in items.values() if n.card.get("id") and n.card["freshness"] == "current"}
    return {k: n for k, n in items.items()
            if n.card["freshness"] == "current" and
            not (n.card["status"] == "source" and signature(n) in claims)}


def rrf_merge(lexical, semantic, *, limit=8, c=60):
    """Reciprocal Rank Fusion (opt-in via SQUIRREL_HYBRID_FUSION=rrf).

    Deduplicates within each stream, preserves single-stream fallback, and breaks
    exact score ties deterministically by best semantic rank then lexical rank.
    """
    scores = {}
    lex_pos = {}
    sem_pos = {}
    for pos, key in enumerate(dict.fromkeys(lexical), 1):
        lex_pos[key] = pos
        scores[key] = scores.get(key, 0.0) + 1.0 / (c + pos)
    for pos, key in enumerate(dict.fromkeys(semantic), 1):
        sem_pos[key] = pos
        scores[key] = scores.get(key, 0.0) + 1.0 / (c + pos)
    big = len(lex_pos) + len(sem_pos) + 1
    ranked = sorted(
        scores,
        key=lambda k: (-scores[k], sem_pos.get(k, big), lex_pos.get(k, big), str(k)),
    )[:limit]
    return {key: 1 / (1 + i) for i, key in enumerate(ranked)}


def merge(lexical, semantic, *, limit=8, dense_first_on_empty_lexical=False, fusion=None):
    mode = (os.environ.get("SQUIRREL_HYBRID_FUSION", "") if fusion is None else fusion).strip().lower()
    if mode == "rrf":
        return rrf_merge(lexical, semantic, limit=limit)
    if mode not in ("", "interleave"):
        raise ValueError("invalid hybrid fusion mode")
    # When lexical has no hits and dense_first_on_empty_lexical is enabled, take top dense hits directly.
    if dense_first_on_empty_lexical and not lexical:
        result = {}
        for key in semantic:
            if key not in result and len(result) < limit:
                result[key] = 1 / (1 + len(result))
        return result
    # Fill duplicate vacancies from the same list while both lists have hits.
    result = {}
    streams = (iter(lexical), iter(semantic))
    while len(result) < limit:
        size = len(result)
        for stream in streams:
            key = next((k for k in stream if k not in result), None)
            if key is not None and len(result) < limit:
                result[key] = 1 / (1 + len(result))
        if len(result) == size:
            break
    return result


def _default_max_cache():
    raw = os.environ.get("SQUIRREL_HYBRID_CACHE_MAX", "").strip()
    if not raw:
        return 2048
    if not raw.isdigit():
        raise ValueError("invalid SQUIRREL_HYBRID_CACHE_MAX")
    value = int(raw)
    if not 64 <= value <= 65536:
        raise ValueError("SQUIRREL_HYBRID_CACHE_MAX must be between 64 and 65536")
    return value


class Index:
    def __init__(self, provider=None, *, max_cache=None, fusion=None, decompose=None):
        self.provider = provider or Ollama()
        if max_cache is None:
            max_cache = _default_max_cache()
        if type(max_cache) is not int or not 64 <= max_cache <= 65536:
            raise ValueError("invalid max_cache")
        if fusion is not None:
            norm = fusion.strip().lower() if isinstance(fusion, str) else ""
            if norm not in ("interleave", "rrf", ""):
                raise ValueError("invalid fusion mode")
            fusion = norm or "interleave"
        if decompose is not None and type(decompose) is not bool:
            raise ValueError("invalid decompose flag")
        self.max_cache = max_cache
        self.fusion = fusion
        self.decompose = decompose
        self.cache = OrderedDict()
        self.lock = threading.Lock()
        self.model = None
        self.dimension = getattr(self.provider, "dimension", None)
        self.routes = Counter()

    def _dense(self, actor, query, items, *, borrowed=None):
        model = self.provider.identity()
        with self.lock:
            if self.model is not None and self.model != model:
                raise ValueError("changed model")
            dim = self.dimension
            keys = {k: (actor, model, dim, "nomic-v1", n.card.get("source"),
                        n.card["revision"], k, digest(n.searchable.encode()))
                    for k, n in items.items()}
            vectors = {}
            for k, key in keys.items():
                if key in self.cache:
                    self.cache.move_to_end(key)
                    vectors[k] = self.cache[key]
        # A second query may borrow unpublished vectors from this one snapshot.
        # Match every cache partition field, including principal, revision and text.
        # Publication still belongs to the caller after its authorization recheck.
        if borrowed:
            for k, key in keys.items():
                if k not in vectors and key in borrowed:
                    vectors[k] = borrowed[key]
        missing = [k for k in keys if k not in vectors]
        # Share computation within a grant only, retaining distinct provenance.
        unique = list(dict.fromkeys(items[k].searchable for k in missing))
        inputs = ["search_document: "+body for body in unique]
        if query is not None:
            inputs.insert(0, "search_query: "+query)
        if not inputs:
            return [], {}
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
        by_text = dict(zip(unique, rows if query is None else rows[1:], strict=True))
        vectors.update((k, by_text[items[k].searchable]) for k in missing)
        pending = {(*keys[k][:2], dim, *keys[k][3:]): vectors[k] for k in missing}
        if query is None:
            return [], pending
        if hasattr(math, "sumprod"):
            scores = {k: math.sumprod(rows[0], vectors[k]) for k in keys}
        else:
            scores = {k: math.fsum(a*b for a,b in zip(rows[0], vectors[k])) for k in keys}
        return ordered({k: score for k, score in scores.items() if score > 0}, _tie_key(items)), pending

    def _search_single(self, actor, query, pool, *, strategy, limit, borrowed):
        tie = _tie_key(pool)
        lexical = ordered(rank(query, pool, "bm25"), tie)
        dense_on_empty = strategy == "union"
        try:
            semantic, pending = self._dense(actor, query, pool, borrowed=borrowed)
        except (OSError, http.client.HTTPException, ValueError, TypeError, KeyError, OverflowError):
            return merge(lexical, [], limit=limit, dense_first_on_empty_lexical=False, fusion=self.fusion), {}, "keyword_fallback"
        return merge(lexical, semantic, limit=limit, dense_first_on_empty_lexical=dense_on_empty, fusion=self.fusion), pending, "hybrid"

    def search(self, actor, query, items, *, strategy="rerank", limit=8, _borrowed=None):
        if type(limit) is not int or limit < 1:
            raise ValueError("invalid limit")
        try:
            pool = candidates(items)
        except (KeyError, TypeError, AttributeError) as exc:
            # Corrupt source metadata cannot safely be used for keyword retrieval.
            raise ValueError("invalid evidence snapshot") from exc
        use_decomp = _decompose.is_enabled() if self.decompose is None else self.decompose
        if use_decomp and strategy == "union":
            subqueries = _decompose.split_query(query)
        else:
            subqueries = (query,)
        if len(subqueries) == 1:
            return self._search_single(actor, query, pool, strategy=strategy, limit=limit, borrowed=_borrowed)

        # Bounded opt-in decomposition: operates strictly on the already-authorized
        # ``pool``, borrows unpublished doc vectors across sub-queries, deduplicates
        # overlapping keys, preserves original provenance, and caps output at ``limit``.
        sub_limit = min(len(pool), max(limit * 4, 64)) if pool else limit
        merged_pending = dict(_borrowed or {})
        stream_keys = []
        overall_route = "hybrid"
        for sub_q in subqueries:
            sub_scores, sub_pending, sub_route = self._search_single(
                actor, sub_q, pool, strategy=strategy, limit=sub_limit, borrowed=merged_pending
            )
            if sub_route != "hybrid":
                overall_route = sub_route
            merged_pending.update(sub_pending)
            stream_keys.append(list(sub_scores))
        selected = _decompose.interleave_streams(stream_keys, limit=limit)
        new_pending = {k: v for k, v in merged_pending.items() if not _borrowed or k not in _borrowed}
        return {k: 1.0 / (pos + 1) for pos, k in enumerate(selected)}, new_pending, overall_route

    def invalidate_actor(self, actor_key):
        with self.lock:
            for key in list(self.cache):
                if key[0] == actor_key:
                    del self.cache[key]

    def invalidate_actors(self, actor_keys):
        targets = set(actor_keys)
        if not targets:
            return
        with self.lock:
            for key in list(self.cache):
                if key[0] in targets:
                    del self.cache[key]

    def invalidate_source(self, source_name, actor_keys=None):
        targets = None if actor_keys is None else set(actor_keys)
        if targets is not None and not targets:
            return
        with self.lock:
            for key in list(self.cache):
                if key[4] == source_name and (targets is None or key[0] in targets):
                    del self.cache[key]

    def invalidate_revision(self, revision):
        with self.lock:
            for key in list(self.cache):
                if key[5] == revision:
                    del self.cache[key]

    def invalidate(self):
        # The index is small and disposable. Drop every partition on scope changes.
        with self.lock:
            self.cache.clear()

    def publish(self, pending, route, strategy="rerank"):
        # Called under the service lock only after the second authorization.
        with self.lock:
            self.cache.update(pending)
            while len(self.cache) > self.max_cache:
                self.cache.popitem(last=False)
            self.routes[route] += 1
        if os.environ.get("SQUIRREL_TRACE") == "1":
            print(f"squirrel {strategy} route="+route, file=sys.stderr)
