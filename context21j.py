"""Bounded field recovery over current, authorized record text."""

from collections import Counter
import re
import unicodedata

from recover import _ASSIGNMENT, _LIMIT, _SKIP, _normalize


_COMMON = frozenset(
    "a an and are as at be by can could do does for from has have how i in is it "
    "its me of on or please should that the their this to use was were what when "
    "where which who will with would you your give need provide tell find return "
    "show list current".split()
)
_MISSING = {"", "none", "unknown", "n a", "tbd"}
_HEADING = re.compile(r"^\s*(#{1,6})\s+(.*)$")
_INLINE = re.compile(r"[,;]\s*(?=[\w `*\-–—]+?\s*(?::=|[:=](?!=)))")
_QUALIFIER = re.compile(r"\s+(?:for|of|in|on)\s+", re.I)


def _words(text: str) -> set[str]:
    # Normalize simple plural forms so labels and questions use the same vocabulary.
    return {
        word[:-1] if len(word) > 4 and word.endswith("s") and not word.endswith("ss") else word
        for word in _normalize(text).split()
        if word not in _COMMON
    }


def _inline_pattern(field: str) -> re.Pattern:
    parts = r"[ _\-]+".join(map(re.escape, field.split()))
    return re.compile(r"(?<![\w.\-])" + parts + r"(?![\w\-])\s*=(?!=)\s*([^,;\n=]+)", re.I)


def _assignments(body: str, inline: dict[str, re.Pattern]):
    headings: list[tuple[int, str]] = []
    fenced = False
    for line in body.splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
            continue
        if fenced:
            continue
        heading = _HEADING.match(line)
        if heading:
            level = len(heading[1])
            while headings and headings[-1][0] >= level:
                headings.pop()
            headings.append((level, heading[2]))
            continue
        if _SKIP.search(line) or line.lstrip().startswith(">"):
            continue
        if any(_SKIP.search(title) for _, title in headings):
            continue

        scope = _words(" ".join(title for _, title in headings))
        for fragment in _INLINE.split(unicodedata.normalize("NFKC", line)):
            match = _ASSIGNMENT.fullmatch(fragment)
            explicit = set()
            if match and _normalize(match["value"]) not in _MISSING:
                name = match["name"]
                label, *qualifier = (
                    [name] if _normalize(name) in inline else _QUALIFIER.split(name, maxsplit=1)
                )
                qualified_words = _words(" ".join(qualifier))
                yield label, scope, qualified_words, match["value"].strip().casefold()
                explicit.add(_normalize(label))
            for field, pattern in inline.items():
                if field in explicit:
                    continue
                for assignment in pattern.finditer(fragment):
                    value = assignment[1].strip().casefold()
                    if _normalize(value) not in _MISSING:
                        yield field, scope, set(), value


def _rank(
    field: str, label: str, scope: set[str], qualifier: set[str], query: set[str],
    context_words: set[str],
) -> tuple[int, int] | None:
    field_words = _words(field)
    label_words = _words(label)
    context_matches = len((scope | qualifier | (label_words - field_words)) & context_words)
    if qualifier and not (qualifier & context_words):
        return None
    if _normalize(label) == field:
        return context_matches, 2
    if not (field_words & label_words):
        return None
    if field_words <= label_words and context_matches:
        return context_matches, 2
    scope_matches = (scope | qualifier) & (context_words - label_words)
    if (label_words - field_words) & query and scope_matches:
        return context_matches, 1
    return None


def context(
    question: str, fields: dict[str, str], heads: dict[str, str], baseline: list[str]
) -> list[str]:
    """Prefer structurally scoped assignments and abstain on tied evidence."""
    baseline_set = set(baseline)
    if len(baseline) > _LIMIT or len(baseline_set) != len(baseline) or baseline_set - heads.keys():
        return []

    names = Counter(map(_normalize, fields))
    requested = [name for name, count in names.items() if name and count == 1]
    if not requested:
        return baseline.copy()
    inline = {name: _inline_pattern(name) for name in requested}
    query = _words(question)
    context_words = query - _words(" ".join(requested))
    matches = {name: {} for name in requested}
    supporters = set()
    for source, body in heads.items():
        for label, scope, qualifier, value in _assignments(body, inline):
            for name in requested:
                rank = _rank(name, label, scope, qualifier, query, context_words)
                if rank is None:
                    continue
                matches[name].setdefault(source, []).append((rank, value))
                if source in baseline_set:
                    supporters.add(source)

    result = baseline.copy()
    added = 0
    for evidence in matches.values():
        if not evidence:
            continue
        strongest = max(rank for assignments in evidence.values() for rank, _ in assignments)
        leaders = {
            source: {value for rank, value in assignments if rank == strongest}
            for source, assignments in evidence.items()
            if any(rank == strongest for rank, _ in assignments)
        }
        if len(leaders) != 1:
            continue
        (source, values), = leaders.items()
        if len(values) != 1 or source in result:
            continue
        if len(result) == _LIMIT:
            replaceable = [
                index for index in range(3, len(result))
                if result[index] in baseline_set - supporters
            ]
            if not replaceable:
                break
            result.pop(replaceable[-1])
        result.append(source)
        added += 1
        if added == 2:
            break
    return result
