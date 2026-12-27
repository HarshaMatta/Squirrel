"""Recover explicit field evidence from the current authorized snapshot."""

from collections import Counter
import re
import unicodedata

_LIMIT = 8
_SKIP = re.compile(
    r"\b(?:example|examples|obsolete|deprecated|retired|historical|superseded|"
    r"formerly|previously|hypothetical|sample|not|never|no longer)\b", re.I
)
_ASSIGNMENT = re.compile(
    r"^\s*(?:[-*+]\s+|\d+[.)]\s+)?"
    r"(?P<name>[\w `*\-–—]+?)"
    r"\s*(?::=|[:=](?!=)|\bis\s+defined\s+as\b|\bmeans\b|\bis\b)"
    r"\s*(?P<value>\S.*?)\s*$", re.I
)


def _normalize(name: str) -> str:
    name = unicodedata.normalize("NFKC", name).casefold()
    return " ".join(re.findall(r"[^\W_]+", name))


def recover(
    question: str, fields: dict[str, str], heads: dict[str, str], baseline: list[str], *, inline=True
) -> list[str]:
    """Select up to two distinct heads with unique missing-field evidence."""
    if len(baseline)>8 or len(set(baseline))!=len(baseline) or any(source not in heads for source in baseline):
        return []

    field_names = [_normalize(name) for name in fields]
    requested = {name for name, count in Counter(field_names).items() if name and count == 1}
    if not requested:
        return baseline.copy()

    candidates: dict[str, set[str | None]] = {name: set() for name in requested}
    supporters = set()
    patterns = {}
    if inline:
        for key in requested:
            parts = r"[ _\-]+".join(map(re.escape,key.split()))
            patterns[key]=re.compile(r"(?<![\w.\-])"+parts+r"(?![\w\-])\s*=(?!=)\s*([^,;\n=]+)",re.I)
    baseline_set = set(baseline)
    for source, body in heads.items():
        excluded_section = False
        source_values: dict[str, set[str]] = {}
        for line in body.splitlines():
            if line.lstrip().startswith("#"):
                excluded_section = bool(_SKIP.search(line))
                continue
            if excluded_section or _SKIP.search(line) or line.lstrip().startswith(">"):
                continue
            normalized=unicodedata.normalize("NFKC",line)
            matched=set()
            for key,pattern in patterns.items():
                for match in pattern.finditer(normalized):
                    value=match[1].strip().casefold()
                    if _normalize(value) not in {"","none","unknown","n a","tbd"}:
                        source_values.setdefault(key,set()).add(value)
                        matched.add(key)
            assignment = _ASSIGNMENT.fullmatch(line)
            if assignment is None:
                continue
            field = _normalize(assignment["name"])
            value = _normalize(assignment["value"])
            if field in matched or field not in requested or value in {"", "none", "unknown", "n a", "tbd"}:
                continue
            source_values.setdefault(field, set()).add(assignment["value"].strip().casefold())
        for field, values in source_values.items():
            if len(values) == 1:
                candidates[field].add(source)
            else:
                candidates[field].add(None)
            if source in baseline_set:
                supporters.add(source)

    result = baseline.copy()
    for field in field_names:
        matches = candidates.get(field, set())
        if len(matches) != 1:
            continue
        (source,) = matches
        if source is None or source in result:
            continue
        if len(result) == _LIMIT:
            replaceable = [
                index for index in range(3, len(result))
                if result[index] in baseline_set and result[index] not in supporters
            ]
            if not replaceable:
                break
            result.pop(replaceable[-1])
        result.append(source)
        if len(set(result) - baseline_set) == 2:
            break
    return result
