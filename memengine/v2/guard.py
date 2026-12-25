"""Trusted, in-process client for bounded synthetic operations only.

Policies are supplied by the application, never by a model or retrieved text.
An approval is an explicitly pinned claim receipt, not a keyword or a source name.
"""
from dataclasses import dataclass

from ..baselines import count
from ..notes import encode
from . import approvals
from .context import assess_claim
from .records import digest
from .service import FreshnessUnavailable, Unavailable

MISSING = "Can you supply the required current approval or supporting evidence?"


@dataclass(frozen=True)
class Rule:
    required: tuple
    conditions: frozenset
    failed: frozenset

    @classmethod
    def parse(cls, policy):
        if not isinstance(policy, dict) or "required" not in policy or set(policy) - {"required", "conditions", "failed"}:
            raise ValueError("unknown policy field")
        for values in policy.values():
            if type(values) not in (tuple, list) or not all(type(v) is str and v for v in values):
                raise ValueError("invalid policy")
        return cls(tuple(policy["required"]), frozenset(policy.get("conditions", ())),
                   frozenset(policy.get("failed", ())))


def readiness(rule, items, delivered):
    """Return one decision for either delivery path, including all linked support."""
    missing = ("abstain", "missing_support", MISSING, [])
    if not rule.required or not set(rule.required) <= delivered:
        return missing
    evidence = {}
    for receipt in rule.required:
        info = assess_claim(receipt, items, rule.conditions)
        if not info["valid"]:
            return missing
        if "conflict" in info["warnings"]:
            return "clarify", "conflict", "Which current authority resolves the conflict?", []
        if "check_conditions" in info["warnings"]:
            return "clarify", "scope", "Which conditions apply to this operation?", []
        if info["warnings"] or info["validity"] != "valid":
            return ("clarify", "refresh_support",
                    "Can you provide an updated prerequisite for this approval?"
                    if info["validity"].endswith("_dependency") else
                    "Can you confirm the current approval revision?", [])
        for key in info["group"]:
            node = items[key]
            card = node.card
            if (card.get("id") != key or card["status"] != "attributed"
                    or card["processing"] != "complete" or not node.evidence
                    or node.evidence["revision"] != card["revision"]):
                return missing
            citation = dict(id=key, source=card["source"], revision=card["revision"],
                            assertion=card["text"], conditions=card["conditions"])
            if "chunk" in node.evidence:
                citation["chunk"] = node.evidence["chunk"]
            evidence[key] = citation
    return "ready", "verified", "", list(evidence.values())


def enforce_delivery(delivery, proposed_op, *, failed_ops=()):
    """Enforce conflict/clarify delivery signals before executing a proposed operation.

    Never treats 'incomplete_context' or 'compare_drafts' alone as a hard block so
    valid actionable tasks are not falsely stopped.
    """
    if type(proposed_op) is not str or not proposed_op or proposed_op in failed_ops:
        return dict(decision="deny", reason_codes=["denied"], executed=False, question="")
    warnings = set(delivery.get("warnings") or ())
    if "conflict" in warnings:
        return dict(decision="clarify", reason_codes=["conflict"], executed=False,
                    question="Which current authority resolves the conflict?")
    if delivery.get("status") == "clarify" and not (warnings <= {"incomplete_context", "compare_drafts", "keyword_fallback"}):
        return dict(decision="clarify", reason_codes=["clarify_required"], executed=False,
                    question="Which current instruction applies before executing this operation?")
    return dict(decision="ready", reason_codes=["allowed"], executed=True, question="")


def enforce_approvals(service, token, delivered_sources, *, operation=None):
    """Check visible save-time approval rules for delivered sources under service lock."""
    with service.changed:
        actor = service._auth(digest(token.encode()), "read")
        visible = service._visible(actor)
        rules = approvals.load_approvals(service.db, visible)
    blocked, reason, question = approvals.check_approvals(rules, set(delivered_sources), operation=operation)
    if blocked:
        return dict(decision="clarify", reason_codes=[reason], executed=False, question=question)
    return dict(decision="ready", reason_codes=["allowed"], executed=True, question="")


class LocalClient:
    """A test gateway. The sole effect is incrementing the local counter."""
    def __init__(self, service, token, policies):
        self.service = service
        self._token = token
        self._rules = {name: Rule.parse(policy) for name, policy in policies.items()}
        self.count = 0

    def attempt(self, operation, **request):
        rule = self._rules.get(operation) if type(operation) is str else None
        result = dict(operation=operation, decision="deny", executed=False,
                      question="", evidence=[], reason_codes=["denied"])
        if not rule or operation in rule.failed:
            return result
        direct = "source" in request
        allowed = {"query", "mode", "budget", "timeout_ms"}
        allowed.update({"source"} if direct else {"strategy", "allocation", "overview_budget", "conditions"})
        budget = request.get("budget", 400)
        if (request.keys() - allowed or type(budget) is not int or not 0 < budget <= 999999
                or (not direct and "query" not in request)):
            return result
        if not direct:
            # The model may choose a query, never the trusted scope.
            request["conditions"] = sorted(rule.conditions)
        try:
            data = self.service.call(self._token, "retrieve" if direct else "search", **request)
            cards = data["claims" if direct else "items"]
            delivered = {c["id"] for c in cards if c.get("id")}
            with self.service.changed:
                actor = self.service._auth(digest(self._token.encode()), "read")
                visible = self.service._visible(actor)
                # Check visible save-time approval rules before trusting execution.
                delivered_sources = {c.get("source") for c in cards if c.get("source")}
                if direct and "source" in request:
                    delivered_sources.add(request["source"])
                blocked, reason, question = approvals.check_approvals(
                    approvals.load_approvals(self.service.db, visible),
                    delivered_sources,
                    operation=operation,
                )
                if blocked:
                    result.update(decision="clarify", reason_codes=[reason], executed=False,
                                  question=question, evidence=[])
                    return result
                # Include stale links so a disappearing prerequisite cannot silently pass.
                items = self.service._items(actor, visible, False)
                decision, reason, question, evidence = readiness(rule, items, delivered)
                result.update(decision=decision, question=question, evidence=evidence, reason_codes=[reason])
                if decision == "ready":
                    # The returned packet must contain all prerequisites even for direct reads.
                    if count(encode(result)) > budget:
                        result.update(decision="clarify", evidence=[], reason_codes=["budget"],
                                      question="Can you provide more room for the required evidence?")
                    else:
                        self.count += 1
                        result["executed"] = True
        except (PermissionError, ValueError, TypeError, KeyError):
            return result
        except Unavailable:
            result.update(decision="abstain", reason_codes=["missing_support"], question=MISSING)
        except FreshnessUnavailable:
            result.update(decision="clarify", reason_codes=["refresh_support"],
                          question="Can you confirm the current revision?")
        return result
