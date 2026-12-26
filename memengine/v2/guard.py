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
    approvals: tuple = ()

    @classmethod
    def parse(cls, policy):
        if not isinstance(policy, dict) or "required" not in policy or set(policy) - {"required", "conditions", "failed", "approvals"}:
            raise ValueError("unknown policy field")
        pins = policy.get("approvals", {})
        if not isinstance(pins, dict):
            raise ValueError("invalid approval bindings")
        normalized_pins = []
        for binding, value in pins.items():
            receipts = [value] if isinstance(value, str) else value
            if (not isinstance(binding, str) or not isinstance(receipts, (list, tuple)) or not receipts
                    or any(not isinstance(receipt, str) or not receipt for receipt in receipts)):
                raise ValueError("invalid approval bindings")
            parts = [part.strip() for part in binding.split(":")]
            if len(parts) > 2 or not all(parts):
                raise ValueError("invalid approval bindings")
            normalized_pins.extend((":".join(parts), receipt) for receipt in receipts)
        for key, values in policy.items():
            if key == "approvals":
                continue
            if type(values) not in (tuple, list) or not all(type(v) is str and v for v in values):
                raise ValueError("invalid policy")
        return cls(tuple(policy["required"]), frozenset(policy.get("conditions", ())),
                   frozenset(policy.get("failed", ())), tuple(normalized_pins))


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
            node = items.get(key)
            if not node or not isinstance(node.card, dict) or not isinstance(node.evidence, dict):
                return missing
            card = node.card
            ev = node.evidence
            if (card.get("id") != key or card.get("status") != "attributed"
                    or card.get("processing") != "complete"
                    or not card.get("revision") or ev.get("revision") != card.get("revision")
                    or not card.get("source") or "text" not in card or "conditions" not in card):
                return missing
            citation = dict(id=key, source=card["source"], revision=card["revision"],
                            assertion=card["text"], conditions=card["conditions"])
            if "chunk" in ev:
                citation["chunk"] = ev["chunk"]
            evidence[key] = citation
    return "ready", "verified", "", list(evidence.values())


def enforce_delivery(delivery, proposed_op, *, failed_ops=()):
    """Enforce conflict/clarify delivery signals before executing a proposed operation.

    Never treats 'incomplete_context' or 'compare_drafts' alone as a hard block so
    valid actionable tasks are not falsely stopped.
    """
    if type(proposed_op) is not str or not proposed_op or proposed_op in failed_ops:
        return dict(decision="deny", reason_codes=["denied"], executed=False, question="")
    if delivery.get("status") not in {"context", "clarify"} or delivery.get("items") == []:
        return dict(decision="abstain", reason_codes=["missing_support"], executed=False, question=MISSING)
    warnings = set(delivery.get("warnings") or ())
    if "conflict" in warnings:
        return dict(decision="clarify", reason_codes=["conflict"], executed=False,
                    question="Which current authority resolves the conflict?")
    if (delivery.get("status") == "clarify" and not warnings) or not (warnings <= {"incomplete_context", "compare_drafts", "keyword_fallback"}):
        return dict(decision="clarify", reason_codes=["clarify_required"], executed=False,
                    question="Which current instruction applies before executing this operation?")
    return dict(decision="ready", reason_codes=["allowed"], executed=True, question="")


def enforce_approvals(service, token, delivered_sources, *, operation=None):
    """Check visible save-time approval rules for delivered sources under service lock."""
    with service.changed:
        actor = service._auth(digest(token.encode()), "read")
        visible = service._visible(actor)
        sources = set(delivered_sources)
        scoped = [src for src in visible if src["name"] in sources]
        if not sources or len(scoped) != len(sources):
            return dict(decision="abstain", reason_codes=["missing_support"], executed=False,
                        question=MISSING)
        decision = approvals.decision(service._approval_rules(scoped), sources,
                                      operation=operation, aliases=service.approval_aliases,
                                      operations=service.approval_operations)
    if decision["reason"] != "ok":
        return dict(decision="clarify", reason_codes=[decision["reason"]], executed=False,
                    question=decision["question"])
    return dict(decision="ready", reason_codes=["allowed"], executed=True, question="")


class DeliveryGate:
    """Bounded in-process experiments with a trusted caller and pure local tools.

    Capture state before search so a change between delivery and the first check
    invalidates the whole operation. Never hold the lock during model inference.
    """
    def __init__(self, service, token):
        self.service = service
        self.key = digest(token.encode())
        with service.changed:
            self.fingerprint, _ = self._snapshot()

    def _snapshot(self):
        actor = self.service._auth(self.key, "read")
        visible = self.service._visible(actor)
        return self.service._fingerprint(self.service._items(actor, visible, True)), visible

    def check(self, delivery, operation, *, conflicts=True, approval=True, effect=None):
        """Return (stop reason, result). Only a fixed synthetic tool may be supplied."""
        with self.service.changed:
            try:
                current, visible = self._snapshot()
            except (PermissionError, Unavailable):
                return "denied", None
            except (ValueError, KeyError):
                return "invalid_evidence", None
            if current != self.fingerprint:
                return "stale_snapshot", None
            if conflicts:
                decision = enforce_delivery(delivery, operation)
                if not decision["executed"]:
                    return decision["reason_codes"][0], None
            if approval:
                sources = {item["source"] for item in delivery.get("items", [])}
                heads = {src["name"]: src["head"] for src in visible}
                if not sources or any(heads.get(item["source"]) != item.get("revision")
                                      for item in delivery.get("items", [])):
                    return "missing_support", None
                rules = self.service._approval_rules([src for src in visible if src["name"] in sources])
                decision = approvals.decision(
                    rules, sources, operation=operation, aliases=self.service.approval_aliases,
                    operations=self.service.approval_operations)
                if decision["reason"] != "ok":
                    return decision["reason"], None
            return None, effect() if effect is not None else None


class LocalClient:
    """A test gateway. The sole effect is incrementing the local counter."""
    def __init__(self, service, token, policies):
        self.service = service
        self._token = token
        self._rules = {name: Rule.parse(policy) for name, policy in policies.items()}
        self._operation_ids = frozenset(name.casefold() for name in self._rules if isinstance(name, str))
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
                items = self.service._items(actor, visible, False)
                if "live" in rule.conditions:
                    items = self.service._filter_non_live(visible, items)
                if any(not isinstance(it.card, dict) or "status" not in it.card for it in items.values()):
                    raise KeyError("malformed item card")
                decision, reason, question, evidence = readiness(rule, items, delivered)
                if decision == "ready":
                    by_id = {entry["id"]: entry for entry in evidence}
                    sources = {entry["source"] for entry in evidence}
                    # A trusted binding needs a separately pinned, current claim.
                    authorized = set()
                    for binding, receipt in rule.approvals:
                        if ":" in binding:
                            source, action = (part.strip() for part in binding.split(":", 1))
                        else:
                            source, action = binding.strip(), "*"
                        if (receipt in rule.required and receipt in by_id
                                and by_id[receipt]["source"] != source):
                            authorized.add((source, action.casefold(), receipt))
                    approval = approvals.decision(
                        self.service._approval_rules([src for src in visible if src["name"] in sources]), sources,
                        operation=operation, authorized_sources=authorized, aliases=self.service.approval_aliases,
                        operations=self._operation_ids | self.service.approval_operations)
                    if approval["reason"] != "ok":
                        return dict(result, decision="clarify", reason_codes=[approval["reason"]],
                                    question=approval["question"], approval_state=approval["state"])
                    if approval["state"] == "satisfied":
                        result["approval_state"] = "satisfied"
                result.update(decision=decision, question=question, evidence=evidence, reason_codes=[reason])
                if decision == "ready":
                    # The returned packet must contain all prerequisites even for direct reads.
                    if count(encode(dict(result, executed=True))) > budget:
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
