"""Phase 4 research prototype: corpus-size-invariant abstention scoring vs raw BM25.

Directly tests mitigation of the BM25 IDF collapse discovered in retrieval_eval.py
(where boundary dropped 0.821 -> 0.000 at +200 distractor tokens).
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter
from pathlib import Path

from benchmarks.tools.audit_quality import STOPWORDS
from benchmarks.tools.distractors import approx_ws_tokens, inject_distractors
from eval.runner import evaluate
from memengine.interface import Event, NoMem, Result


def _content_terms(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9_+-]+", text.lower()) if len(w) > 1 and w not in STOPWORDS]


class _ScoringBase(NoMem):
    def __init__(self, threshold: float):
        self.threshold = threshold
        self.events: list[Event] = []

    def reset(self):
        self.events = []

    def write(self, event: Event):
        self.events.append(event)
        return [event.id]

    def _bm25_scores(self, task: str) -> list[tuple[float, int, Event]]:
        docs = [_content_terms(e.text) for e in self.events]
        n = len(docs)
        if n == 0:
            return []
        avgdl = sum(len(d) for d in docs) / n or 1.0
        df = Counter()
        for d in docs:
            for t in set(d):
                df[t] += 1
        q_terms = _content_terms(task)
        scored = []
        for idx, (e, d) in enumerate(zip(self.events, docs)):
            tf = Counter(d)
            s = 0.0
            for t in q_terms:
                if t not in tf:
                    continue
                idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
                s += idf * (tf[t] * 2.5) / (tf[t] + 1.5 * (0.25 + 0.75 * len(d) / avgdl))
            scored.append((s, idx, e))
        scored.sort(key=lambda x: (x[0], x[1], x[2].id), reverse=True)
        return scored

    def _pick(self, task: str) -> Event | None:
        raise NotImplementedError

    def retrieve(self, task, requester, spheres, token_budget=400, channel="pull"):
        ev = self._pick(task)
        if ev is None:
            return Result()
        return Result(ids=(ev.id,), tokens=min(max(1, approx_ws_tokens(ev.text)), token_budget))


class RawBM25(_ScoringBase):
    def _pick(self, task: str) -> Event | None:
        ranked = self._bm25_scores(task)
        return ranked[0][2] if ranked and ranked[0][0] >= self.threshold else None


class QueryCoverage(_ScoringBase):
    """IDF-free fraction of query content terms present in doc (invariant to corpus size N)."""

    def _pick(self, task: str) -> Event | None:
        q = set(_content_terms(task))
        if not q or not self.events:
            return None
        best = max(
            ((len(q & set(_content_terms(e.text))) / len(q), idx, e) for idx, e in enumerate(self.events)),
            key=lambda x: (x[0], x[1], x[2].id),
        )
        return best[2] if best[0] >= self.threshold else None


class BM25MarginRatio(_ScoringBase):
    """Relative top-1 vs top-2 margin: (s1 - s2) / (s1 + eps). Cancels uniform IDF scaling."""

    def _pick(self, task: str) -> Event | None:
        ranked = self._bm25_scores(task)
        if not ranked or ranked[0][0] <= 0.0:
            return None
        s1 = ranked[0][0]
        s2 = ranked[1][0] if len(ranked) > 1 else 0.0
        margin = (s1 - s2) / (s1 + 1e-9)
        return ranked[0][2] if margin >= self.threshold else None


class HybridCoverageMargin(_ScoringBase):
    """Combines N-invariant query coverage with top-1/top-2 separation margin."""

    def _pick(self, task: str) -> Event | None:
        q = set(_content_terms(task))
        ranked = self._bm25_scores(task)
        if not q or not ranked or ranked[0][0] <= 0.0:
            return None
        top = ranked[0][2]
        cov = len(q & set(_content_terms(top.text))) / len(q)
        s1 = ranked[0][0]
        s2 = ranked[1][0] if len(ranked) > 1 else 0.0
        margin = (s1 - s2) / (s1 + 1e-9)
        combined = cov * (0.5 + 0.5 * margin)
        return top if combined >= self.threshold else None


def run_comparison(cases: list[dict], budgets: list[int] | None = None) -> dict:
    budgets = budgets or [0, 200, 400, 800, 1600]
    arms = [
        ("RawBM25(t=2.0)", RawBM25, 2.0),
        ("QueryCoverage(t=0.25)", QueryCoverage, 0.25),
        ("BM25MarginRatio(t=0.35)", BM25MarginRatio, 0.35),
        ("HybridCovMargin(t=0.20)", HybridCoverageMargin, 0.20),
    ]
    out: dict[str, list[dict]] = {}
    for name, cls, thr in arms:
        rows = []
        for extra in budgets:
            swept = inject_distractors(cases, extra_tokens=extra, seed=20261222)
            res = evaluate(swept, cls(thr))
            rows.append({
                "extra_tokens": extra,
                "share_recall": round(res["share_recall"]["rate"], 3),
                "boundary": round(res["boundary_preservation"]["rate"], 3),
            })
        out[name] = rows
    return out


def main() -> int:
    root = Path(__file__).resolve().parent.parent.parent
    exp = json.loads((root / "benchmarks/drafts/tier1_expanded_v1.json").read_text(encoding="utf-8"))
    print(json.dumps(run_comparison(exp), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
