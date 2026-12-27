"""Reusable strict card-rendering and session-expansion helper (S18.10-P2).

No production service edits. Enforces field-presence checking for integer zero
references, strict type validation, one-time per-session redemption, current
freshness, matching source/revision, and exact UTF-8 passage equality.

Never reconstructs snippets from the corpus, substitutes a target, re-queries
on denial, or resets the session budget.
"""
from __future__ import annotations

import hashlib
from time import perf_counter

from memengine.v2.service import FreshnessUnavailable, Unavailable


def _sha256_utf8(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _parse_remaining(value) -> int | None:
    if isinstance(value, str) and value.isdigit():
        return int(value)
    if type(value) is int:
        return value
    return None


def _ref_kind(present: bool, ref) -> str:
    if not present:
        return "absent"
    if ref is None:
        return "none"
    if isinstance(ref, bool):
        return "bool"
    return type(ref).__name__


def render_reply(
    service,
    reader,
    reply: dict,
    *,
    expected_texts: dict[str, str],
    expected_revisions: dict[str, str],
    legacy_truthy: bool = False,
) -> dict:
    """Render all cards in a search reply using strict expansion rules.

    Returns a dict with:
      - delivered: list of source IDs whose rendered UTF-8 text exactly matched
      - cards: per-card sanitized diagnostic records (no raw text or tokens)
      - expansion_calls: number of service expand calls issued
      - expansion_seconds: elapsed seconds for successful expansions only
      - all_expansion_seconds: elapsed seconds across all expand calls
      - zero_ref_seen: count of cards carrying integer ref == 0
      - zero_ref_expanded: count of expand calls issued for ref == 0
      - remaining_start: initial remaining budget reported by search
      - remaining_end: final remaining budget after rendering
    """
    if not isinstance(reply, dict) or not isinstance(reply.get("items"), list):
        raise ValueError("malformed search reply: missing items list")

    session = reply.get("session")
    remaining = _parse_remaining(reply.get("remaining"))
    remaining_start = remaining
    spent_refs: set[tuple[str | None, int]] = set()

    delivered: list[str] = []
    cards: list[dict] = []
    expansion_calls = 0
    expansion_seconds = 0.0
    all_expansion_seconds = 0.0
    zero_ref_seen = 0
    zero_ref_expanded = 0

    for position, item in enumerate(reply["items"]):
        if not isinstance(item, dict):
            raise ValueError(f"malformed card at position {position}: expected dict")

        source = item.get("source")
        if not isinstance(source, str) or not source:
            raise ValueError(f"malformed card at position {position}: missing source")

        raw_text = item.get("text", "")
        if raw_text is None:
            raw_text = ""
        if not isinstance(raw_text, str):
            raise ValueError(f"malformed card at position {position}: non-string text")

        ref_present = "ref" in item
        ref_value = item.get("ref") if ref_present else None
        is_zero = ref_present and (type(ref_value) is int and ref_value == 0)
        if is_zero:
            zero_ref_seen += 1

        pre_remaining = remaining
        post_remaining = remaining
        requested_expansion = False
        status = "unknown"
        revision_match = False
        freshness_ok = item.get("freshness") == "current"
        exact = False
        body = ""
        card_expand_s = 0.0

        source_known = source in expected_texts and source in expected_revisions
        expected_text = expected_texts.get(source)
        expected_rev = expected_revisions.get(source)
        item_rev_match = source_known and item.get("revision") == expected_rev

        if not source_known:
            status = "unknown_source"
        elif not freshness_ok:
            status = "stale_card"
        elif not item_rev_match:
            status = "revision_mismatch"
        elif raw_text:
            body = raw_text
            revision_match = True
            status = "inline"
        else:
            # Empty inline text: decide whether to expand.
            should_attempt = bool(ref_value) if legacy_truthy else ref_present
            if not should_attempt:
                status = "missing_ref" if not ref_present else "skipped_falsy_ref"
            elif type(ref_value) is not int or ref_value < 0:
                # Reject bool (subclass of int), str, float, None, negative before lookup.
                status = "invalid_ref"
            elif (session, ref_value) in spent_refs:
                status = "duplicate_ref"
            elif not isinstance(session, str) or not session:
                status = "missing_session"
            else:
                requested_expansion = True
                expansion_calls += 1
                if ref_value == 0:
                    zero_ref_expanded += 1
                spent_refs.add((session, ref_value))

                t0 = perf_counter()
                try:
                    expanded = service.call(reader, "expand", session=session, ref=ref_value)
                except PermissionError:
                    card_expand_s = perf_counter() - t0
                    all_expansion_seconds += card_expand_s
                    status = "denied_permission"
                except FreshnessUnavailable:
                    card_expand_s = perf_counter() - t0
                    all_expansion_seconds += card_expand_s
                    status = "freshness_unavailable"
                except Unavailable:
                    card_expand_s = perf_counter() - t0
                    all_expansion_seconds += card_expand_s
                    status = "unavailable"
                else:
                    card_expand_s = perf_counter() - t0
                    all_expansion_seconds += card_expand_s
                    if not isinstance(expanded, dict):
                        raise ValueError(f"malformed expand response at position {position}")
                    exp_remaining = _parse_remaining(expanded.get("remaining"))
                    if exp_remaining is not None:
                        remaining = exp_remaining
                        post_remaining = remaining
                    exp_status = expanded.get("status")
                    if exp_status != "evidence":
                        status = exp_status if isinstance(exp_status, str) else "invalid_status"
                    elif expanded.get("source") != source:
                        status = "source_mismatch"
                    elif expanded.get("ref") != ref_value:
                        status = "ref_mismatch"
                    else:
                        evidence = expanded.get("evidence")
                        if not isinstance(evidence, dict):
                            status = "missing_evidence"
                        elif evidence.get("freshness") != "current":
                            status = "stale_evidence"
                        elif evidence.get("revision") != expected_rev:
                            status = "revision_mismatch"
                        else:
                            content = evidence.get("content", "")
                            if not isinstance(content, str):
                                status = "invalid_content"
                            else:
                                body = content
                                revision_match = True
                                status = "evidence"
                                expansion_seconds += card_expand_s

        # Hashing and exactness classification happen strictly outside timed sections.
        source_sha256 = _sha256_utf8(expected_text) if expected_text is not None else None
        body_sha256 = _sha256_utf8(body) if body else None
        if status in ("inline", "evidence") and revision_match and freshness_ok and expected_text is not None:
            exact = body.encode("utf-8") == expected_text.encode("utf-8")
            if exact:
                delivered.append(source)
            else:
                status = f"{status}_mismatch"

        cards.append(
            {
                "position": position,
                "source": source,
                "ref_present": ref_present,
                "ref_type": _ref_kind(ref_present, ref_value),
                "ref_is_zero": is_zero,
                "ref_value": ref_value if (type(ref_value) is int and ref_value >= 0) else None,
                "requested_expansion": requested_expansion,
                "status": status,
                "pre_remaining": pre_remaining,
                "post_remaining": post_remaining,
                "source_sha256": source_sha256,
                "revision_match": revision_match,
                "freshness_ok": freshness_ok,
                "body_sha256": body_sha256,
                "exact": exact,
                "expand_seconds": card_expand_s,
            }
        )

    return {
        "delivered": delivered,
        "cards": cards,
        "expansion_calls": expansion_calls,
        "expansion_seconds": expansion_seconds,
        "all_expansion_seconds": all_expansion_seconds,
        "zero_ref_seen": zero_ref_seen,
        "zero_ref_expanded": zero_ref_expanded,
        "remaining_start": remaining_start,
        "remaining_end": remaining,
    }
