"""Project Squirel — Memory Intelligence 04: Structured Claim Schema & Store.

Explicit, formatting-independent representation separating:
  - claim & polarity
  - applicability conditions (+ excluded_conditions)
  - exact evidence command & integer exit status
  - source turn references (claim turn + distant condition preamble + evidence)
  - dependencies & contradictions
  - verification state
  - invalidation history (non-destructive audit trail)
"""
from __future__ import annotations

import json
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Literal

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from research.tokenizer import count_tokens

Polarity = Literal["positive", "negative"]
VerificationState = Literal["VERIFIED", "POLICY", "PROPOSED", "REVOKED", "DEAD_END"]


@dataclass(frozen=True)
class EvidenceRef:
    command: str
    exit_code: int
    turn_id: str

    def __post_init__(self) -> None:
        if type(self.exit_code) is not int:
            raise TypeError(f"exit_code must be int, got {type(self.exit_code).__name__}")
        if not isinstance(self.command, str) or not self.command.strip():
            raise ValueError("evidence.command must be non-empty")


@dataclass(frozen=True)
class InvalidationEvent:
    turn_id: str
    reason: str
    evidence_command: str | None = None
    exit_code: int | None = None
    superseded_by: str | None = None


@dataclass(frozen=True)
class StructuredClaim:
    claim_id: str
    scope: str
    claim: str
    polarity: Polarity
    applies_when: tuple[str, ...]
    excluded_conditions: tuple[str, ...] = ()
    evidence: EvidenceRef | None = None
    source_turns: tuple[str, ...] = ()
    dependencies: tuple[str, ...] = ()
    contradictions: tuple[str, ...] = ()
    verification_state: VerificationState = "PROPOSED"
    invalidation_history: tuple[InvalidationEvent, ...] = ()

    def is_deliverable_active(self) -> bool:
        """Active recommendation states only (REVOKED/PROPOSED/DEAD_END never serve as positive advice)."""
        return self.verification_state in ("VERIFIED", "POLICY")

    def to_dict(self) -> dict:
        return asdict(self)

    def serialized_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":"), ensure_ascii=False)


@dataclass
class StructuredMemoryStore:
    """In-memory structured claim repository with compact token accounting."""

    claims: dict[str, StructuredClaim] = field(default_factory=dict)

    def put(self, claim: StructuredClaim) -> None:
        self.claims[claim.claim_id] = claim

    def active_claims(self) -> list[StructuredClaim]:
        return [c for c in self.claims.values() if c.is_deliverable_active()]

    def all_claims(self) -> list[StructuredClaim]:
        return list(self.claims.values())

    def storage_tokens(self, *, active_only: bool = False) -> int:
        pool = self.active_claims() if active_only else self.all_claims()
        return sum(count_tokens(c.serialized_json() + "\n") for c in pool)

    def compact_tokens(self, *, active_only: bool = True) -> int:
        """Compact serialized form omitting empty optional fields (mirrors real wire format)."""
        pool = self.active_claims() if active_only else self.all_claims()
        total = 0
        for c in pool:
            d = {k: v for k, v in c.to_dict().items() if v not in ((), [], None, "")}
            total += count_tokens(json.dumps(d, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n")
        return total

    def tuple_tokens(self, *, active_only: bool = True) -> int:
        """Keyless positional tuple wire format (avoids repeating JSON field names)."""
        pool = self.active_claims() if active_only else self.all_claims()
        total = 0
        for c in pool:
            ev = [c.evidence.command, c.evidence.exit_code] if c.evidence else None
            row = [c.claim_id, c.scope, c.polarity[0], list(c.applies_when), ev, c.verification_state[0], list(c.source_turns), c.claim]
            total += count_tokens(json.dumps(row, separators=(",", ":"), ensure_ascii=False) + "\n")
        return total
