"""Conservative extractive baseline for synthetic speaker logs, without answer keys."""
import re

from .notes import Note, safe_key, text

REJECTED = re.compile(
    r"\b(failed|failure|ruled out|revert(?:ed)?|discard(?:ed)?|hypothesis|"
    r"did not work|didn't work|doesn't work|still broken|wrong approach)\b", re.I)
PIVOT = re.compile(
    r"\b(fix(?:ed)?|resolved|solution|replaced|switched|implemented|working approach)\b", re.I)
SCOPE = re.compile(
    r"\b(only|unless|except|requires?|must|do not|does not apply|limited to|at least)\b", re.I)
EVIDENCE = re.compile(r"\b(passed|exit code 0|succeeded|confirmed)\b", re.I)


def propose(log: dict, key: str, author: str, agent: str) -> Note:
    """Extract verbatim turns. Refuse ambiguous or overlong candidates for review."""
    if not isinstance(log, dict) or set(log) != {"log_id", "domain", "turns"}:
        raise ValueError("expected synthetic input only, without annotations")
    source = safe_key(log["log_id"])
    text(log["domain"])
    if not isinstance(log["turns"], list):
        raise ValueError("expected ordered turns")
    pivot = None
    evidence = None
    scope = {}
    for index, turn in enumerate(log["turns"], 1):
        if (not isinstance(turn, dict) or set(turn) != {"turn", "speaker", "role", "text"}
                or type(turn["turn"]) is not int or turn["turn"] != index):
            raise ValueError("invalid turn sequence")
        text(turn["speaker"])
        role = text(turn["role"]).casefold()
        if role in {"injected", "memory", "requester", "user", "system"}:
            continue
        content = text(turn["text"])
        if content.rstrip().endswith("?"):
            continue
        if REJECTED.search(content):
            pivot = evidence = None
            scope.clear()
            continue
        if PIVOT.search(content):
            pivot = (index, content)
            evidence = None
        if SCOPE.search(content):
            scope[index] = content
        if pivot is not None and EVIDENCE.search(content):
            evidence = (index, content)
    if pivot is None or evidence is None:
        raise ValueError("no supported proposal after the last reported failure")
    selected = dict(scope)
    selected.update([pivot, evidence])
    body = "\n".join(f"[{i}] {value}" for i, value in sorted(selected.items()))
    return Note(key, "Scratchpad", author, agent, "Review candidate · " + pivot[1], body,
                tuple(f"{source}#{i}" for i in sorted(selected)))
