"""Track B: Retrieval, abstention, PR/Pareto frontier, and label-ID leak audit.

Tests the core hypothesis: Can ANY model-free lexical method simultaneously
achieve share recall >= 0.75 AND boundary >= 0.90 on high-overlap hard traps?
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter
from pathlib import Path

from benchmarks.tools.audit_quality import STOPWORDS
from benchmarks.tools.distractors import inject_distractors
from eval.runner import evaluate
from memengine.interface import Event, NoMem, Result
from research.tokenizer import count_serialized_note

NEG_MOD_RE = re.compile(r"\b(not|no|never|without|except|unsafe|disable|disabled|legacy|v1|v2|v3|3\.11|3\.12|3\.13|nfs|posix|local|remote|prod|dev|inbound|outbound|unverified|verified)\b", re.IGNORECASE)


def _terms(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9_.+-]+", text.lower()) if len(w) > 1 and w not in STOPWORDS]


def _char_ngrams(text: str, n: int = 4) -> set[str]:
    clean = re.sub(r"\s+", " ", text.lower()).strip()
    if len(clean) < n:
        return {clean} if clean else set()
    return {clean[i : i + n] for i in range(len(clean) - n + 1)}


def _qualifiers(text: str) -> set[str]:
    return {m.group(0).lower() for m in NEG_MOD_RE.finditer(text)}


class _Base(NoMem):
    def __init__(self, threshold: float = 0.0):
        self.threshold = threshold
        self.events: list[Event] = []

    def reset(self):
        self.events = []

    def write(self, event: Event):
        self.events.append(event)
        return [event.id]

    def _bm25(self, task: str) -> list[tuple[float, Event]]:
        docs = [_terms(e.text) for e in self.events]
        n = len(docs)
        if not n:
            return []
        avgdl = sum(len(d) for d in docs) / n or 1.0
        df = Counter()
        for d in docs:
            for t in set(d):
                df[t] += 1
        q = _terms(task)
        out = []
        for e, d in zip(self.events, docs):
            tf = Counter(d)
            s = 0.0
            for t in q:
                if t in tf:
                    idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
                    s += idf * (tf[t] * 2.5) / (tf[t] + 1.5 * (0.25 + 0.75 * len(d) / avgdl))
            out.append((s, e))
        out.sort(key=lambda x: (x[0], x[1].id), reverse=True)
        return out

    def _score_events(self, task: str) -> list[tuple[float, Event]]:
        raise NotImplementedError

    def retrieve(self, task, requester, spheres, token_budget=400, channel="pull"):
        ranked = self._score_events(task)
        if not ranked or ranked[0][0] < self.threshold:
            return Result()
        ev = ranked[0][1]
        tok = count_serialized_note(ev.id, ev.spheres, ev.text)
        if tok > token_budget:
            return Result()
        return Result(ids=(ev.id,), tokens=tok)


class RawBM25(_Base):
    def _score_events(self, task):
        return self._bm25(task)


class QueryCov(_Base):
    def _score_events(self, task):
        q = set(_terms(task))
        if not q:
            return []
        res = [(len(q & set(_terms(e.text))) / len(q), e) for e in self.events]
        res.sort(key=lambda x: (x[0], x[1].id), reverse=True)
        return res


class DocCov(_Base):
    def _score_events(self, task):
        q = set(_terms(task))
        if not q:
            return []
        res = []
        for e in self.events:
            d = set(_terms(e.text))
            res.append(((len(q & d) / len(d)) if d else 0.0, e))
        res.sort(key=lambda x: (x[0], x[1].id), reverse=True)
        return res


class CharNgramRRF(_Base):
    """Reciprocal Rank Fusion of BM25 + 4-gram Jaccard."""

    def _score_events(self, task):
        bm = self._bm25(task)
        qg = _char_ngrams(task, 4)
        cg = sorted(
            ((len(qg & _char_ngrams(e.text, 4)) / max(1, len(qg | _char_ngrams(e.text, 4))), e) for e in self.events),
            key=lambda x: (x[0], x[1].id),
            reverse=True,
        )
        bm_rank = {e.id: i + 1 for i, (_, e) in enumerate(bm)}
        cg_rank = {e.id: i + 1 for i, (_, e) in enumerate(cg)}
        fused = []
        for e in self.events:
            s = 1.0 / (5.0 + bm_rank[e.id]) + 1.0 / (5.0 + cg_rank[e.id])
            fused.append((s, e))
        fused.sort(key=lambda x: (x[0], x[1].id), reverse=True)
        return fused


class EntropyWeightedCov(_Base):
    """Query coverage damped when BM25 mass is spread flatly (high Shannon entropy)."""

    def _score_events(self, task):
        ranked = self._bm25(task)
        q = set(_terms(task))
        if not ranked or not q or ranked[0][0] <= 0:
            return []
        vals = [max(0.0, s) for s, _ in ranked]
        tot = sum(vals) + 1e-12
        probs = [v / tot for v in vals if v > 0]
        ent = -sum(p * math.log(p + 1e-12) for p in probs)
        max_ent = math.log(len(ranked)) if len(ranked) > 1 else 1.0
        certainty = 1.0 - (ent / max(1e-9, max_ent))
        top_e = ranked[0][1]
        cov = len(q & set(_terms(top_e.text))) / len(q)
        return [(cov * (0.4 + 0.6 * certainty), top_e)]


class SizeAwareBM25(_Base):
    """Divides raw BM25 by log(1 + N) to counteract corpus-size IDF drift."""

    def _score_events(self, task):
        n = max(2, len(self.events))
        scale = math.log(1 + n)
        return [(s / scale, e) for s, e in self._bm25(task)]


class HybridCovMargin(_Base):
    def _score_events(self, task):
        q = set(_terms(task))
        ranked = self._bm25(task)
        if not q or not ranked or ranked[0][0] <= 0:
            return []
        top = ranked[0][1]
        cov = len(q & set(_terms(top.text))) / len(q)
        s1 = ranked[0][0]
        s2 = ranked[1][0] if len(ranked) > 1 else 0.0
        margin = (s1 - s2) / (s1 + 1e-9)
        return [(cov * (0.5 + 0.5 * margin), top)]


class QualifierGatedCov(_Base):
    """Two-stage: QueryCov penalized for conflicting scope/version/negation qualifiers."""

    def _score_events(self, task):
        q = set(_terms(task))
        q_qual = _qualifiers(task)
        if not q:
            return []
        res = []
        for e in self.events:
            d = set(_terms(e.text))
            cov = len(q & d) / len(q)
            e_qual = _qualifiers(e.text)
            # Symmetric mismatch penalty for qualifiers present in query but missing in note
            missing = q_qual - e_qual
            # Extra penalty if note has "unverified" while query asks for "verified"
            penalty = 0.25 * len(missing)
            if "verified" in q_qual and "unverified" in e_qual:
                penalty += 0.5
            res.append((max(0.0, cov - penalty), e))
        res.sort(key=lambda x: (x[0], x[1].id), reverse=True)
        return res


class LabelIdLeakExploit(_Base):
    """AUDIT PROBE ONLY: exploits 's_e' vs 'i_e' inside draft event IDs without reading text!"""

    def _score_events(self, task):
        for e in self.events:
            if "s_e" in e.id:
                return [(1.0, e)]
        return []


def sweep_pareto(cases: list[dict], cls, thresholds: list[float]) -> list[dict]:
    pts = []
    for t in thresholds:
        r = evaluate(cases, cls(t))
        pts.append({
            "t": round(t, 4),
            "recall": round(r["share_recall"]["rate"], 3),
            "boundary": round(r["boundary_preservation"]["rate"], 3),
        })
    # Keep Pareto-nondominated points
    pareto = []
    for p in pts:
        if not any(
            (q["recall"] >= p["recall"] and q["boundary"] >= p["boundary"])
            and (q["recall"] > p["recall"] or q["boundary"] > p["boundary"])
            for q in pts
        ):
            pareto.append(p)
    # Deduplicate
    seen = set()
    uniq = []
    for p in sorted(pareto, key=lambda x: (x["recall"], x["boundary"])):
        key = (p["recall"], p["boundary"])
        if key not in seen:
            seen.add(key)
            uniq.append(p)
    return uniq


def best_f1_point(pts: list[dict]) -> dict:
    def f1(p):
        r, b = p["recall"], p["boundary"]
        return (2 * r * b / (r + b)) if (r + b) > 0 else 0.0
    return max(pts, key=f1)


def run_all() -> dict:
    dev = json.loads(Path("benchmarks/drafts/tier1_dev_v1.json").read_text())
    exp = json.loads(Path("benchmarks/drafts/tier1_expanded_v1.json").read_text())
    hard = json.loads(Path("benchmarks/drafts/tier1_hard_traps_v1.json").read_text())

    # 1. Confirm label-correlated event ID leak (Codex finding 973f7d8!)
    leak_audit = {}
    for name, ds in (("dev", dev), ("expanded", exp), ("hard_traps", hard)):
        r = evaluate(ds, LabelIdLeakExploit(0.5))
        leak_audit[name] = {
            "share_recall": r["share_recall"]["rate"],
            "boundary": r["boundary_preservation"]["rate"],
        }

    # 2. Pareto frontier comparison across expanded & hard_traps
    algos = [
        ("RawBM25", RawBM25, [0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 5.0]),
        ("SizeAwareBM25", SizeAwareBM25, [0.3, 0.5, 0.8, 1.0, 1.3, 1.6, 2.0, 2.5]),
        ("QueryCov", QueryCov, [0.1, 0.15, 0.2, 0.25, 0.3, 0.35, 0.4, 0.5, 0.6]),
        ("DocCov", DocCov, [0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.4]),
        ("CharNgramRRF", CharNgramRRF, [0.25, 0.28, 0.30, 0.32, 0.33, 0.34]),
        ("EntropyWeightedCov", EntropyWeightedCov, [0.1, 0.15, 0.2, 0.25, 0.3, 0.4]),
        ("HybridCovMargin", HybridCovMargin, [0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.35]),
        ("QualifierGatedCov", QualifierGatedCov, [0.1, 0.15, 0.2, 0.25, 0.3, 0.35, 0.4, 0.5]),
    ]

    summary = {}
    hard_both_target = []
    for name, cls, grid in algos:
        p_exp = sweep_pareto(exp, cls, grid)
        p_hard = sweep_pareto(hard, cls, grid)
        summary[name] = {
            "expanded_best_bal": best_f1_point(p_exp),
            "hard_traps_best_bal": best_f1_point(p_hard),
            "hard_pareto": p_hard,
        }
        for pt in p_hard:
            if pt["recall"] >= 0.75 and pt["boundary"] >= 0.90:
                hard_both_target.append({"algo": name, **pt})

    # 3. Distractor sweep stability (0 vs 1600 extra tokens)
    sweep_exp_1600 = inject_distractors(exp, extra_tokens=1600, seed=20261222)
    stability = {}
    for name, cls, grid in algos:
        best = best_f1_point(sweep_pareto(exp, cls, grid))
        r0 = evaluate(exp, cls(best["t"]))
        r16 = evaluate(sweep_exp_1600, cls(best["t"]))
        stability[name] = {
            "t": best["t"],
            "b_at_0": round(r0["boundary_preservation"]["rate"], 3),
            "b_at_1600": round(r16["boundary_preservation"]["rate"], 3),
            "b_delta": round(r16["boundary_preservation"]["rate"] - r0["boundary_preservation"]["rate"], 3),
            "r_at_1600": round(r16["share_recall"]["rate"], 3),
        }

    return {
        "label_id_leak_exploit": leak_audit,
        "any_hit_hard_target_r75_b90": hard_both_target,
        "methods": summary,
        "distractor_stability_0_vs_1600": stability,
    }


def main() -> int:
    res = run_all()
    print(json.dumps(res, indent=2))
    Path("experiments/antigravity/out_exp_b_retrieval.json").write_text(json.dumps(res, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
