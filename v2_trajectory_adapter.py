"""Thin offline LongMemEval-V2 trajectory adapter scaffold (Phase IV prep, synthetic-only).

Preserves page, action, timestamp, and visual-modality provenance as versioned
Squirrel sources. Explicitly records modality limitations when visual frames
are absent or unindexed. Computes local descriptive accuracy–latency points
(NOT official LAFS Gain — official scoring requires the benchmark harness/judge).
"""
from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

from expansion_render import render_reply
from memengine.v2 import hybrid
from memengine.v2.approvals import Extractor
from memengine.v2.service import Service


@dataclass(frozen=True)
class TrajectoryEvent:
    event_id: str
    page: str
    action: str
    timestamp: str
    text: str
    has_visual: bool = False
    visual_caption: str | None = None


def build_trajectory_sources(events: list[TrajectoryEvent]) -> tuple[list[dict], dict]:
    """Serialize trajectory events into versioned text sources plus modality report."""
    sources = []
    visual_total = 0
    visual_unindexed = 0
    for ev in events:
        if not ev.event_id or not isinstance(ev.text, str):
            raise ValueError("invalid trajectory event")
        lines = [
            f"Page: {ev.page}",
            f"Action: {ev.action}",
            f"Time: {ev.timestamp}",
            f"Text: {ev.text}",
        ]
        if ev.has_visual:
            visual_total += 1
            if ev.visual_caption:
                lines.append(f"Visual caption: {ev.visual_caption}")
            else:
                lines.append("Visual modality: unindexed image frame")
                visual_unindexed += 1
        src_id = "t_" + hashlib.sha256(ev.event_id.encode("utf-8")).hexdigest()[:20]
        sources.append(
            {
                "source_id": src_id,
                "event_id": ev.event_id,
                "content": "\n".join(lines),
            }
        )
    modality = {
        "events_total": len(events),
        "events_with_visual": visual_total,
        "visual_unindexed_limitations": visual_unindexed,
        "text_only_mode": visual_unindexed > 0,
    }
    return sources, modality


def run_trajectory_query(
    sources: list[dict],
    question: str,
    *,
    provider,
    operating_point: str = "balanced",
) -> dict:
    """Ingest trajectory events and measure one local query under a named operating point."""
    presets = {
        "fast": {"budget": 1600, "hybrid_limit": 4},
        "balanced": {"budget": 3400, "hybrid_limit": 8},
        "thorough": {"budget": 6400, "hybrid_limit": 16},
    }
    if operating_point not in presets:
        raise ValueError(f"unsupported operating_point: {operating_point}")
    cfg = presets[operating_point]

    revisions: dict[str, str] = {}
    texts: dict[str, str] = {}
    id_by_src: dict[str, str] = {}

    with TemporaryDirectory(dir="/private/tmp") as tmp, patch.dict(os.environ, {"SQUIRREL_HYBRID": "1"}):
        with Service(Path(tmp) / "db", approval_extractor=Extractor("deterministic")) as svc:
            svc.hybrid = hybrid.Index(provider)
            scope = ("v2", "traj", "policy")
            svc.set_rights("w", *scope, {"submit", "read"})
            svc.set_rights("r", *scope, {"read"})
            w = svc.delegate("w", "w", *scope, {"submit", "read"})
            r = svc.delegate("r", "r", *scope, {"read"})

            t_ing = perf_counter()
            for idx, src in enumerate(sources):
                res = svc.call(w, "submit", key=f"ev_{idx}", source=src["source_id"], parent=None, content=src["content"])
                if not svc.run_one():
                    raise RuntimeError("worker failed")
                revisions[src["source_id"]] = res["revision"]
                texts[src["source_id"]] = src["content"]
                id_by_src[src["source_id"]] = src["event_id"]
            ingest_ms = (perf_counter() - t_ing) * 1000.0

            t_prep = perf_counter()
            svc.prepare_index(r)
            prep_ms = (perf_counter() - t_prep) * 1000.0

            t_q = perf_counter()
            reply = svc.call(
                r,
                "search",
                query=question,
                mode="strong",
                strategy="union",
                budget=cfg["budget"],
                hybrid_limit=cfg["hybrid_limit"],
                compact=True,
            )
            ren = render_reply(svc, r, reply, expected_texts=texts, expected_revisions=revisions)
            query_ms = (perf_counter() - t_q) * 1000.0

    return {
        "operating_point": operating_point,
        "delivered_event_ids": [id_by_src[s] for s in ren["delivered"] if s in id_by_src],
        "ingest_ms": round(ingest_ms, 3),
        "prepare_ms": round(prep_ms, 3),
        "query_ms": round(query_ms, 3),
        "expansion_calls": ren["expansion_calls"],
        "zero_ref_expanded": ren["zero_ref_expanded"],
        "note": "local synthetic proxy only; not official LAFS Gain",
    }
