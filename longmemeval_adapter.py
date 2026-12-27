"""Thin offline LongMemEval adapter scaffold for Squirrel (Phase IV prep, synthetic-only).

Maps LongMemEval-shaped session histories (sessions, turns, timestamps, speaker roles)
to versioned Squirrel Service sources inside an isolated grant.

Label isolation contract:
  - `answer_session_ids` and `answer` text stay exclusively inside the scorer.
  - Ingestion and search receive only session records and the bare question string.
  - Uses `expansion_render.render_reply` so integer reference 0 is expanded safely.
  - Empty-gold (abstention) queries are reported separately, never scored as fake 100%.

No external downloads, network calls, or benchmark data bundled.
"""
from __future__ import annotations

import hashlib
import math
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from expansion_render import render_reply
from memengine.v2 import hybrid
from memengine.v2.approvals import Extractor
from memengine.v2.service import Service

CATEGORIES = (
    "extraction",
    "preference",
    "temporal",
    "update",
    "multi-session",
    "abstention",
)


@dataclass(frozen=True)
class SessionSource:
    """Ingestable session view with zero answer labels."""

    source_id: str
    session_id: str
    timestamp: str
    content: str
    supersedes_session_id: str | None = None


def format_session_text(session_id: str, timestamp: str, turns: list[dict]) -> str:
    """Serialize turns with explicit timestamp and speaker roles as UTF-8 prose."""
    lines = [f"Session timestamp: {timestamp}"]
    for turn in turns:
        role = str(turn["role"]).strip().lower()
        if role not in ("user", "assistant", "system"):
            raise ValueError(f"unsupported speaker role: {role}")
        body = str(turn["content"])
        lines.append(f"{role}: {body}")
    return "\n".join(lines)


def build_ingestable_sources(example: dict) -> list[SessionSource]:
    """Strip all scorer-only fields and return versioned SessionSource records.

    Explicitly ignores `answer`, `answer_session_ids`, and `question_type`.
    If a session carries `supersedes_session_id`, it is ingested as a new revision
    on the superseded logical source key so Squirrel preserves revision authority.
    """
    sessions = example.get("haystack_sessions")
    dates = example.get("haystack_dates")
    ids = example.get("haystack_session_ids")
    if not (isinstance(sessions, list) and isinstance(dates, list) and isinstance(ids, list)):
        raise ValueError("malformed LongMemEval example: missing haystack lists")
    if not (len(sessions) == len(dates) == len(ids)):
        raise ValueError("malformed LongMemEval example: haystack length mismatch")

    meta = example.get("session_updates") or {}
    logical_key: dict[str, str] = {}
    out: list[SessionSource] = []
    for sid, date, turns in zip(ids, dates, sessions, strict=True):
        if not isinstance(sid, str) or not sid:
            raise ValueError("invalid session id")
        supersedes = meta.get(sid)
        if supersedes is not None and supersedes in logical_key:
            src_id = logical_key[supersedes]
        else:
            src_id = "s_" + hashlib.sha256(sid.encode("utf-8")).hexdigest()[:20]
        logical_key[sid] = src_id
        out.append(
            SessionSource(
                source_id=src_id,
                session_id=sid,
                timestamp=str(date),
                content=format_session_text(sid, str(date), turns),
                supersedes_session_id=supersedes,
            )
        )
    return out


class _ObservedHybridIndex(hybrid.Index):
    """Wraps hybrid.Index to capture pre-assembly ranked source order without changing scores."""

    def __init__(self, provider):
        super().__init__(provider)
        self.last_order: list[str] = []

    def search(self, actor, query, items, *, strategy="rerank", limit=8, _borrowed=None):
        self.last_order = []
        scores, pending, route = super().search(
            actor, query, items, strategy=strategy, limit=max(limit, len(items)), _borrowed=_borrowed
        )
        self.last_order = [items[k].card["source"] for k in scores]
        return dict(list(scores.items())[:limit]), pending, route


def retrieve_for_example(
    sources: list[SessionSource],
    question: str,
    *,
    provider,
    budget: int = 3400,
    hybrid_limit: int = 8,
    strategy: str = "union",
) -> dict:
    """Ingest versioned sources into an isolated temp Service and execute one search.

    Only `sources` and `question` cross into the engine — never any label fields.
    """
    if not isinstance(question, str) or not question.strip():
        raise ValueError("empty question")

    revisions: dict[str, str] = {}
    head_texts: dict[str, str] = {}
    session_to_source: dict[str, str] = {}
    head_session: dict[str, str] = {}

    import os
    from unittest.mock import patch

    with TemporaryDirectory(dir="/private/tmp") as tmp, patch.dict(os.environ, {"SQUIRREL_HYBRID": "1"}):
        with Service(Path(tmp) / "db", approval_extractor=Extractor("deterministic")) as svc:
            svc.hybrid = _ObservedHybridIndex(provider)
            scope = ("lme", "eval", "policy")
            svc.set_rights("writer", *scope, {"submit", "read"})
            svc.set_rights("reader", *scope, {"read"})
            writer = svc.delegate("writer", "writer", *scope, {"submit", "read"})
            reader = svc.delegate("reader", "reader", *scope, {"read"})

            for idx, src in enumerate(sources):
                parent = revisions.get(src.source_id)
                res = svc.call(
                    writer,
                    "submit",
                    key=f"turn_{idx}_{src.session_id}",
                    source=src.source_id,
                    parent=parent,
                    content=src.content,
                )
                if not svc.run_one():
                    raise RuntimeError("ingestion worker failed")
                if svc.call(writer, "job", job=res["job"])["state"] != "complete":
                    raise RuntimeError("ingestion job did not complete")
                revisions[src.source_id] = res["revision"]
                head_texts[src.source_id] = src.content
                session_to_source[src.session_id] = src.source_id
                head_session[src.source_id] = src.session_id

            reply = svc.call(
                reader,
                "search",
                query=question,
                mode="strong",
                strategy=strategy,
                budget=budget,
                hybrid_limit=hybrid_limit,
                compact=True,
            )
            ranked_sources = list(svc.hybrid.last_order)
            rendered = render_reply(
                svc,
                reader,
                reply,
                expected_texts=head_texts,
                expected_revisions=revisions,
            )
            cache_keys = [repr(k) for k in svc.hybrid.cache]

    return {
        "ranked_sessions": [head_session[s] for s in ranked_sources if s in head_session],
        "delivered_sessions": [head_session[s] for s in rendered["delivered"] if s in head_session],
        "expansion_calls": rendered["expansion_calls"],
        "zero_ref_expanded": rendered["zero_ref_expanded"],
        "session_to_source": session_to_source,
        "head_session": head_session,
        "warnings": list(reply.get("warnings", [])),
        "cache_keys": cache_keys,
        "card_statuses": [c["status"] for c in rendered["cards"]],
    }


def score_retrieval(examples: list[dict], results: list[dict], *, k: int = 10) -> dict:
    """Scorer-only retrieval evaluation with empty-gold abstention separated cleanly."""
    if len(examples) != len(results):
        raise ValueError("examples/results length mismatch")
    if k < 1:
        raise ValueError("k must be >= 1")

    by_cat: dict[str, list[dict]] = defaultdict(list)
    abstention_rows: list[dict] = []

    for ex, res in zip(examples, results, strict=True):
        cat = ex["question_type"]
        if cat not in CATEGORIES:
            raise ValueError(f"unknown category: {cat}")
        gold = list(dict.fromkeys(ex.get("answer_session_ids") or []))
        ranked = res["ranked_sessions"][:k]
        delivered = set(res["delivered_sessions"])

        if not gold:
            # Never emit fake perfect recall on empty-gold abstention queries.
            abstention_rows.append(
                {
                    "id": ex["question_id"],
                    "retrieved_count": len(ranked),
                    "delivered_count": len(delivered),
                    "abstained": len(delivered) == 0,
                }
            )
            continue

        gold_set = set(gold)
        hits_at_k = sum(1 for sid in ranked if sid in gold_set)
        recall_k = hits_at_k / len(gold_set)
        complete_delivery = int(gold_set <= delivered)
        first_rank = next((i + 1 for i, sid in enumerate(ranked) if sid in gold_set), None)
        mrr_k = 1.0 / first_rank if first_rank else 0.0
        dcg = sum(1.0 / math.log2(i + 2) for i, sid in enumerate(ranked) if sid in gold_set)
        ideal_n = min(len(gold_set), k)
        idcg = sum(1.0 / math.log2(i + 2) for i in range(ideal_n))
        ndcg_k = dcg / idcg if idcg > 0 else 0.0

        row = {
            "id": ex["question_id"],
            "recall_k": recall_k,
            "complete_delivery": complete_delivery,
            "mrr_k": mrr_k,
            "ndcg_k": ndcg_k,
        }
        by_cat[cat].append(row)

    def _agg(rows: list[dict]) -> dict:
        n = len(rows)
        if n == 0:
            return {"n": 0}
        return {
            "n": n,
            "recall_k": sum(r["recall_k"] for r in rows) / n,
            "complete_delivery": sum(r["complete_delivery"] for r in rows) / n,
            "mrr_k": sum(r["mrr_k"] for r in rows) / n,
            "ndcg_k": sum(r["ndcg_k"] for r in rows) / n,
        }

    all_non_empty = [r for rows in by_cat.values() for r in rows]
    abst_n = len(abstention_rows)
    return {
        "scope": "synthetic_offline_adapter_validation_only",
        "k": k,
        "overall_non_empty": _agg(all_non_empty),
        "by_category": {cat: _agg(by_cat[cat]) for cat in CATEGORIES if cat != "abstention" and by_cat[cat]},
        "abstention": {
            "n": abst_n,
            "abstained": sum(r["abstained"] for r in abstention_rows),
            "inappropriate_deliveries": sum(r["delivered_count"] > 0 for r in abstention_rows),
            "rows": abstention_rows,
        },
        "counts": dict(Counter(ex["question_type"] for ex in examples)),
    }
