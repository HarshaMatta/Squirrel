"""Versioned readiness evaluation over authorized visible sources only."""
from . import approvals
from .context import assess_claim

VERSION = "1.0"
ABSTAIN_QUESTION = "Can you supply the required current approval or supporting evidence?"


def deny_response():
    return {
        "version": VERSION,
        "decision": "deny",
        "reason_codes": ["denied"],
        "missing": [],
        "question": "",
    }


def abstain_response():
    return {
        "version": VERSION,
        "decision": "abstain",
        "reason_codes": ["missing_support"],
        "missing": ["supporting_evidence"],
        "question": ABSTAIN_QUESTION,
    }


def ready_response():
    return {
        "version": VERSION,
        "decision": "ready",
        "reason_codes": ["verified"],
        "missing": [],
        "question": "",
    }


def clarify_response(reason_code, missing, question):
    return {
        "version": VERSION,
        "decision": "clarify",
        "reason_codes": [reason_code],
        "missing": list(missing),
        "question": question,
    }


def evaluate_readiness(
    *,
    delivery=None,
    retrieval=None,
    items=None,
    visible=(),
    approval_rules=(),
    source=None,
    operation=None,
    conditions=None,
    approval_aliases=None,
    approval_operations=(),
):
    """Compute a privacy-preserving readiness decision using only visible sources."""
    items = items or {}
    visible_names = {s["name"] for s in visible}
    tags = set(conditions or ())
    warnings = set()
    valid_sources = set()
    conflict_sources = set()
    scope_sources = set()
    stale_sources = set()

    if source is not None:
        if source not in visible_names:
            return abstain_response()
        source_keys = [k for k, it in items.items() if it.card.get("source") == source]
        if not source_keys:
            return abstain_response()
        valid_keys = []
        for k in source_keys:
            info = assess_claim(k, items, tags)
            if not info["valid"]:
                continue
            valid_keys.append(k)
            warnings.update(info["warnings"])
            for gk in info["group"]:
                node = items[gk]
                src_name = node.card.get("source")
                if src_name not in visible_names:
                    continue
                valid_sources.add(src_name)
                if node.conflicts:
                    conflict_sources.add(src_name)
                if node.card.get("scope") == "mixed" or not set(node.card.get("conditions", ())) <= tags:
                    scope_sources.add(src_name)
                if node.card.get("freshness") != "current" or node.card.get("processing") != "complete":
                    stale_sources.add(src_name)
        if not valid_keys:
            return abstain_response()
        if retrieval:
            warnings.update(retrieval.get("warnings") or ())
    else:
        delivered_items = (delivery or {}).get("items") or []
        warnings.update((delivery or {}).get("warnings") or ())
        if not delivered_items and not (warnings & {"conflict", "check_conditions", "check_freshness"}):
            return abstain_response()
        valid_sources = {it["source"] for it in delivered_items if it.get("source") in visible_names}
        for k, node in items.items():
            src_name = node.card.get("source")
            if src_name not in valid_sources:
                continue
            if node.conflicts:
                conflict_sources.add(src_name)
            if node.card.get("scope") == "mixed" or not set(node.card.get("conditions", ())) <= tags:
                scope_sources.add(src_name)
            if node.card.get("freshness") != "current" or node.card.get("processing") != "complete":
                stale_sources.add(src_name)

    if "conflict" in warnings:
        cited = sorted(conflict_sources or valid_sources) or ["supporting_evidence"]
        return clarify_response(
            "conflict",
            cited,
            f"Conflicting records found in {', '.join(cited)}; which current authority resolves the conflict?",
        )

    if "check_conditions" in warnings:
        cited = sorted(scope_sources or valid_sources) or ["supporting_evidence"]
        return clarify_response(
            "scope",
            cited,
            f"Conditions or scope require clarification in {', '.join(cited)}; which conditions apply to this operation?",
        )

    if "check_freshness" in warnings:
        cited = sorted(stale_sources or valid_sources) or ["supporting_evidence"]
        return clarify_response(
            "refresh_support",
            cited,
            f"Support in {', '.join(cited)} is stale or incomplete; can you confirm or refresh the current revision?",
        )

    approval_options = dict(operation=operation, aliases=approval_aliases, operations=approval_operations)
    approval = approvals.decision(approval_rules, valid_sources, **approval_options)
    if approval["reason"] != "ok":
        cited = [src for src in sorted(valid_sources)
                 if approvals.decision(approval_rules, {src}, **approval_options)["reason"] != "ok"]
        response = clarify_response(approval["reason"], cited,
                                    f"{', '.join(cited)}. {approval['question']}")
        response["approval_state"] = approval["state"]
        return response

    if not valid_sources:
        return abstain_response()

    return ready_response()
