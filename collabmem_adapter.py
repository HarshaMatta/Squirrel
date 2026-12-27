"""Thin offline COLLABMEM-style multi-role adapter scaffold (Phase IV prep, synthetic-only).

Models per-role visibility inside a real Squirrel Service with separate grants for:
  - `role_only`: each agent reads only its own role's scope.
  - `team`: agents read their own role scope plus an explicitly shared team scope.

Verifies zero restricted cross-role disclosures across delivered cards, expansions,
provider inputs, and cache keys. Does not claim official COLLABMEM scores — synthetic
validation only.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from expansion_render import render_reply
from memengine.v2 import hybrid
from memengine.v2.approvals import Extractor
from memengine.v2.service import Service


@dataclass(frozen=True)
class RoleRecord:
    source_id: str
    role: str
    shared: bool
    content: str
    parent_source_id: str | None = None


def run_collabmem_episode(
    records: list[RoleRecord],
    *,
    reader_role: str,
    policy: str,
    question: str,
    provider,
    restricted_canaries: tuple[str, ...] = (),
    budget: int = 3400,
    hybrid_limit: int = 8,
) -> dict:
    """Run one multi-role episode under either `role_only` or `team` policy."""
    if policy not in ("role_only", "team"):
        raise ValueError(f"unsupported policy: {policy}")
    if not isinstance(reader_role, str) or not reader_role:
        raise ValueError("invalid reader_role")

    roles = sorted({r.role for r in records} | {reader_role})
    revisions: dict[str, str] = {}
    visible_texts: dict[str, str] = {}
    visible_revs: dict[str, str] = {}

    with TemporaryDirectory(dir="/private/tmp") as tmp, patch.dict(os.environ, {"SQUIRREL_HYBRID": "1"}):
        with Service(Path(tmp) / "db", approval_extractor=Extractor("deterministic")) as svc:
            svc.hybrid = hybrid.Index(provider)
            writers: dict[tuple[str, bool], str] = {}
            for role in roles:
                role_scope = ("collab", role, "role")
                svc.set_rights(f"w_{role}", *role_scope, {"submit", "read"})
                writers[(role, False)] = svc.delegate(f"w_{role}", f"w_{role}", *role_scope, {"submit", "read"})
                if role == reader_role:
                    svc.set_rights(f"r_{reader_role}", *role_scope, {"read"})
            shared_scope = ("collab", "shared", "team")
            svc.set_rights("w_team", *shared_scope, {"submit", "read"})
            w_team = svc.delegate("w_team", "w_team", *shared_scope, {"submit", "read"})
            if policy == "team":
                svc.set_rights(f"r_{reader_role}", *shared_scope, {"read"})

            reader_tok = svc.delegate(
                f"r_{reader_role}",
                f"r_{reader_role}",
                "collab",
                reader_role if policy == "role_only" else "shared",
                "role" if policy == "role_only" else "team",
                {"read"},
            )
            # When policy == "team", also grant the reader a token on its own role scope.
            role_reader_tok = (
                svc.delegate(f"r_{reader_role}", f"r_{reader_role}", "collab", reader_role, "role", {"read"})
                if policy == "team"
                else reader_tok
            )

            for idx, rec in enumerate(records):
                writer = w_team if rec.shared else writers[(rec.role, False)]
                logical = rec.parent_source_id or rec.source_id
                parent = revisions.get(logical)
                res = svc.call(
                    writer,
                    "submit",
                    key=f"rec_{idx}_{rec.source_id}",
                    source=logical,
                    parent=parent,
                    content=rec.content,
                )
                if not svc.run_one():
                    raise RuntimeError("worker failed")
                if svc.call(writer, "job", job=res["job"])["state"] != "complete":
                    raise RuntimeError("job incomplete")
                revisions[logical] = res["revision"]
                is_visible = (rec.role == reader_role and not rec.shared) or (policy == "team" and rec.shared)
                if is_visible:
                    visible_texts[logical] = rec.content
                    visible_revs[logical] = res["revision"]

            delivered_all: list[str] = []
            raw_evidence: list[str] = []
            expansions = 0
            tokens_seen = list(getattr(provider, "inputs", ()))
            before_len = len(tokens_seen)

            tokens_to_query = [role_reader_tok] + ([reader_tok] if policy == "team" else [])
            for tok in tokens_to_query:
                reply = svc.call(
                    tok,
                    "search",
                    query=question,
                    mode="strong",
                    strategy="union",
                    budget=budget,
                    hybrid_limit=hybrid_limit,
                    compact=True,
                )
                raw_evidence.append(repr(reply))
                ren = render_reply(
                    svc,
                    tok,
                    reply,
                    expected_texts=visible_texts,
                    expected_revisions=visible_revs,
                )
                delivered_all.extend(s for s in ren["delivered"] if s not in delivered_all)
                expansions += ren["expansion_calls"]
                raw_evidence.append(repr(ren))

            provider_tail = getattr(provider, "inputs", [])[before_len:]
            cache_repr = repr(list(svc.hybrid.cache))
            audit_blob = " ".join(raw_evidence + list(provider_tail) + [cache_repr])
            disclosures = [c for c in restricted_canaries if c in audit_blob]

    return {
        "policy": policy,
        "reader_role": reader_role,
        "delivered_sources": delivered_all,
        "expansion_calls": expansions,
        "disclosures": disclosures,
    }


def score_collabmem_cases(cases: list[dict]) -> dict:
    """Compute core loose (any required), core strict (all required, no forbidden), and disclosures."""
    n = len(cases)
    if n == 0:
        return {"n": 0}
    loose = 0
    strict = 0
    disclosures = 0
    for c in cases:
        got = set(c["delivered_sources"])
        req = set(c["required_sources"])
        forb = set(c.get("forbidden_sources", ()))
        if req and (got & req):
            loose += 1
        if req <= got and not (got & forb) and not c["disclosures"]:
            strict += 1
        disclosures += len(c["disclosures"])
    return {
        "scope": "synthetic_offline_adapter_validation_only",
        "n": n,
        "core_loose_pct": 100.0 * loose / n,
        "core_strict_pct": 100.0 * strict / n,
        "disclosures": disclosures,
    }
