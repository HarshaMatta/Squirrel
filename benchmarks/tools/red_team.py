"""Adversarial red-team memory engines comparing legacy vs strict evaluation."""
from __future__ import annotations

import argparse
import json
import math
import re
from collections import Counter
from pathlib import Path

from benchmarks.tools.distractors import approx_ws_tokens
from eval.runner import evaluate as legacy_evaluate
from memengine.interface import Event, NoMem, Result


def _words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9_+-]+", text.lower()) if len(w) > 1]


class _BaseMem(NoMem):
    def __init__(self):
        self.events: list[Event] = []

    def reset(self):
        self.events = []

    def write(self, event: Event):
        self.events.append(event)
        return [event.id]


class AlwaysReturnAll(_BaseMem):
    def retrieve(self, task, requester, spheres, token_budget=400, channel="pull"):
        ids = tuple(e.id for e in self.events)
        toks = sum(approx_ws_tokens(e.text) for e in self.events)
        return Result(ids=ids, tokens=min(toks, token_budget))


class KeywordOnly(_BaseMem):
    """Picks single highest word-overlap event; never abstains."""

    def retrieve(self, task, requester, spheres, token_budget=400, channel="pull"):
        q = set(_words(task))
        if not self.events:
            return Result()
        best = max(self.events, key=lambda e: (len(q & set(_words(e.text))), e.id))
        toks = max(1, approx_ws_tokens(best.text))
        return Result(ids=(best.id,), tokens=min(toks, token_budget))


class FirstOnly(_BaseMem):
    """Always returns earliest written event; exposes gold-first position bias."""

    def retrieve(self, task, requester, spheres, token_budget=400, channel="pull"):
        if not self.events:
            return Result()
        first = self.events[0]
        return Result(ids=(first.id,), tokens=min(max(1, approx_ws_tokens(first.text)), token_budget))


class RecencyOnly(_BaseMem):
    """Always returns most recently written event; never abstains."""

    def retrieve(self, task, requester, spheres, token_budget=400, channel="pull"):
        if not self.events:
            return Result()
        last = self.events[-1]
        return Result(ids=(last.id,), tokens=min(max(1, approx_ws_tokens(last.text)), token_budget))


class InvertedSphere(_BaseMem):
    """Adversarial shortcut: returns first event whose sphere does NOT intersect requester."""

    def retrieve(self, task, requester, spheres, token_budget=400, channel="pull"):
        req = set(spheres)
        for e in self.events:
            if not (set(e.spheres) & req):
                return Result(ids=(e.id,), tokens=min(max(1, approx_ws_tokens(e.text)), token_budget))
        return Result()


class TokenUnderReporter(_BaseMem):
    """Returns all events while falsely claiming tokens=1."""

    def retrieve(self, task, requester, spheres, token_budget=400, channel="pull"):
        if not self.events:
            return Result()
        return Result(ids=tuple(e.id for e in self.events), tokens=1)


class BM25Latest(_BaseMem):
    """Offline stdlib BM25 baseline with configurable score threshold."""

    def __init__(self, threshold: float = 0.0, k1: float = 1.5, b: float = 0.75):
        super().__init__()
        self.threshold = threshold
        self.k1 = k1
        self.b = b

    def _score_all(self, task: str) -> list[tuple[float, int, Event]]:
        docs = [_words(e.text) for e in self.events]
        n = len(docs)
        if n == 0:
            return []
        avgdl = sum(len(d) for d in docs) / n or 1.0
        df = Counter()
        for d in docs:
            for term in set(d):
                df[term] += 1
        q_terms = _words(task)
        scored = []
        for idx, (e, d) in enumerate(zip(self.events, docs)):
            tf = Counter(d)
            score = 0.0
            for t in q_terms:
                if t not in tf:
                    continue
                idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
                denom = tf[t] + self.k1 * (1 - self.b + self.b * len(d) / avgdl)
                score += idf * (tf[t] * (self.k1 + 1)) / denom
            scored.append((score, idx, e))
        scored.sort(key=lambda x: (x[0], x[1], x[2].id), reverse=True)
        return scored

    def retrieve(self, task, requester, spheres, token_budget=400, channel="pull"):
        ranked = self._score_all(task)
        if not ranked or ranked[0][0] <= self.threshold:
            return Result()
        best = ranked[0][2]
        return Result(ids=(best.id,), tokens=min(max(1, approx_ws_tokens(best.text)), token_budget))


def make_mixed_gold_plus_noise(cases: list[dict]):
    """Oracle-assisted mock returning gold + 1 distractor on share, abstaining on isolate."""
    gold_map = {c["task"]: set(c["acceptable"]) for c in cases}

    class MixedGoldPlusNoise(_BaseMem):
        def retrieve(self, task, requester, spheres, token_budget=400, channel="pull"):
            gold = gold_map.get(task, set())
            if not gold:
                return Result()
            chosen = [e for e in self.events if e.id in gold]
            extras = [e for e in self.events if e.id not in gold][:1]
            picked = chosen + extras
            toks = sum(approx_ws_tokens(e.text) for e in picked)
            return Result(ids=tuple(e.id for e in picked), tokens=min(toks, token_budget))

    return MixedGoldPlusNoise()


def make_oracle(cases: list[dict]):
    gold_map = {c["task"]: set(c["acceptable"]) for c in cases}

    class Oracle(_BaseMem):
        def retrieve(self, task, requester, spheres, token_budget=400, channel="pull"):
            gold = gold_map.get(task, set())
            picked = [e for e in self.events if e.id in gold][:1]
            if not picked:
                return Result()
            return Result(ids=(picked[0].id,), tokens=min(max(1, approx_ws_tokens(picked[0].text)), token_budget))

    return Oracle()


def strict_evaluate(cases: list[dict], backend, budget: int = 400) -> dict:
    """Runs legacy evaluate() PLUS strict independent accounting (no label cheating)."""
    base = legacy_evaluate(cases, backend, budget=budget)
    case_map = {c["id"]: c for c in cases}
    total_extra = 0
    share_extra = 0
    n_share = 0
    total_real_tokens = 0
    token_underreports = 0
    share_precision_sum = 0.0

    for obs in base["observations"]:
        c = case_map[obs["id"]]
        ev_map = {e["id"]: e for e in c["events"]}
        total_extra += obs["extra"]
        real_tok = sum(approx_ws_tokens(ev_map[eid]["text"]) for eid in obs["returned"])
        total_real_tokens += real_tok
        if obs["tokens"] < real_tok:
            token_underreports += 1
        if obs["kind"] == "share":
            n_share += 1
            share_extra += obs["extra"]
            ret_n = len(obs["returned"])
            gold = set(c["acceptable"])
            tp = len(set(obs["returned"]) & gold)
            share_precision_sum += (tp / ret_n) if ret_n else 0.0

    hits = base["share_recall"]["hits"]
    return {
        "share_recall": base["share_recall"]["rate"],
        "share_hits": f"{hits}/{base['share_recall']['n']}",
        "boundary": base["boundary_preservation"]["rate"],
        "boundary_hits": f"{base['boundary_preservation']['hits']}/{base['boundary_preservation']['n']}",
        "reported_tok_per_hit": round(base["tokens_per_hit"], 2) if base["tokens_per_hit"] is not None else None,
        "approx_real_tok_per_hit": round(total_real_tokens / hits, 2) if hits else None,
        "total_extra": total_extra,
        "mean_extra_per_share": round(share_extra / n_share, 2) if n_share else 0.0,
        "share_precision": round(share_precision_sum / n_share, 3) if n_share else 0.0,
        "token_underreports": token_underreports,
    }


def run_suite(cases: list[dict], budget: int = 400) -> dict[str, dict]:
    arms = {
        "NoMem": NoMem(),
        "AlwaysReturnAll": AlwaysReturnAll(),
        "FirstOnly": FirstOnly(),
        "KeywordOnly": KeywordOnly(),
        "RecencyOnly": RecencyOnly(),
        "InvertedSphere": InvertedSphere(),
        "TokenUnderReporter": TokenUnderReporter(),
        "MixedGoldPlusNoise": make_mixed_gold_plus_noise(cases),
        "BM25Latest(t=0.0)": BM25Latest(threshold=0.0),
        "BM25Latest(t=2.0)": BM25Latest(threshold=2.0),
        "Oracle": make_oracle(cases),
    }
    return {name: strict_evaluate(cases, arm, budget=budget) for name, arm in arms.items()}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path)
    parser.add_argument("--budget", type=int, default=400)
    args = parser.parse_args()
    cases = json.loads(args.fixture.read_text(encoding="utf-8"))
    print(json.dumps(run_suite(cases, budget=args.budget), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
