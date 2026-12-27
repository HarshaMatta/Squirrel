"""Hardened context assignment recovery (opt-in Sprint 21l arm).

Fixes three diagnosed precision/parsing defects in context21j while keeping
context21j.py itself unchanged:
1. Preserve entity/context prefix across inline splits (`,`, `;`, `|`).
2. Safely parse colon-, pipe-, arrow-prefixed entity lines and `[Header]` blocks.
3. Skip `pending`/unresolved/archived/unapproved/legacy predicates and headings,
   and guard `is` assignments against unresolved prose predicates.

No sentence proposer, fixture dictionaries, answer-derived terms, or ID cues.
"""

from collections import Counter
import re
import unicodedata

from context21j import _COMMON, _HEADING, _MISSING, _inline_pattern, _words
from recover import _ASSIGNMENT, _LIMIT, _SKIP, _normalize


_HARDENED_SKIP = re.compile(
    _SKIP.pattern
    + r"|\b(?:pending|awaiting|unconfirmed|undecided|tentative|proposed|proposal|"
      r"draft|archived|abandoned|unreleased|unapproved|legacy|discontinued|"
      r"bench-only|replay-only|dry-run|dry\s+run|cancelled|canceled|tbd|unknown|"
      r"still\s+open|under\s+review|to\s+be\s+determined|to\s+be\s+confirmed|"
      r"prior\s+to|used\s+to)\b",
    re.I,
)

_IS_UNRESOLVED = re.compile(
    r"^(?:still|being|pending|awaiting|not|no\s+longer|under|to\s+be|subject\s+to|"
    r"scheduled|estimated|tentatively|currently\s+pending|yet\s+to)\b",
    re.I,
)

_BRACKET_HEADER = re.compile(r"^\s*\[([^\]\n:=]{2,80})\]\s*$")
_INLINE_SPLIT = re.compile(r"[,;|]\s*(?=[\w `*\-–—]+?\s*(?::=|[:=](?!=)))")
_PIPE_SPLIT = re.compile(r"\s*\|\s*")
_ARROW_SPLIT = re.compile(r"\s*->\s*")
_KV_RE = re.compile(r"^\s*(?:[-*+]\s+|\d+[.)]\s+)?(?P<name>[\w `*\-–—]+?)\s*(?::=|[:=](?!=))\s*(?P<value>.+?)\s*$")
_PREFIXED_KV = re.compile(r"^(?P<prefix>[^:=\n]+?)\s*:\s+(?P<rest>[\w `*\-–—]+?\s*(?::=|[:=](?!=))\s*.+)$")
_QUALIFIER = re.compile(r"\s+(?:for|of|in|on)\s+", re.I)
_SCOPE_STOP = frozenset(
    "sheet card record note notes profile spec specs hardware telemetry settings "
    "setting config configuration active current live maintenance bench service "
    "build power frame press unit manual memo register".split()
)
_ID_TOKEN = re.compile(r"^(?:[a-z]+\d+|\d+[a-z]+|\d+)$")
_LABEL_PAIR = re.compile(r"\b([a-z][a-z0-9]*)\s+([a-z]?\d+[a-z]?)\b", re.I)


def _norm_tokens(text: str) -> list[str]:
    return _normalize(text).split()


def _entity_id_tokens(text: str) -> set[str]:
    """Return distinctive model/number/code tokens (e.g. b9, 5x, r4, 19)."""
    toks = _norm_tokens(text)
    out = set()
    for t in toks:
        if _ID_TOKEN.match(t):
            out.add(t)
    return out


def _clean_scope_words(text: str) -> set[str]:
    return {w for w in _words(text) if w not in _SCOPE_STOP}


def _scope_has_id_conflict(
    scope_text: str,
    question: str,
    q_ids: set[str],
    q_clean_words: set[str],
) -> bool:
    """Detect competing model/unit codes sharing an entity brand word.

    Example: question asks about `HearthLine B9` (`b9`), scope says `HearthLine B7` (`b7`).
    """
    if not q_ids or not scope_text:
        return False
    s_words = _clean_scope_words(scope_text)
    s_ids = _entity_id_tokens(scope_text)
    if not s_ids:
        return False
    # If scope shares at least one non-generic word with the question AND carries
    # an ID token not present in the question while missing the question's ID token(s),
    # treat as a competing entity variant.
    shared_non_id = (s_words & q_clean_words) - q_ids - s_ids
    extra_ids = s_ids - q_ids
    missing_ids = q_ids - s_ids
    if extra_ids and missing_ids and (shared_non_id or len(q_ids) >= 1):
        # Also verify the extra ID is not purely a benign date/year like 2026 or rev 1.
        non_year_extra = {x for x in extra_ids if not (x.isdigit() and 1990 <= int(x) <= 2100)}
        if non_year_extra and shared_non_id:
            return True
    # Check adjacent "<brand> <code/letter>" patterns (e.g. "Block C" vs "Block A").
    q_pairs = {(a.casefold(), b.casefold()) for a, b in _LABEL_PAIR.findall(question)}
    s_pairs = {(a.casefold(), b.casefold()) for a, b in _LABEL_PAIR.findall(scope_text)}
    for brand, code in s_pairs:
        for qb, qc in q_pairs:
            if brand == qb and code != qc:
                return True
    # Check single-letter suffix tags like "Block-C" vs "Block-A".
    q_hyphen = re.findall(r"\b([a-z]{3,})-([a-z0-9]{1,3})\b", question.casefold())
    s_hyphen = re.findall(r"\b([a-z]{3,})-([a-z0-9]{1,3})\b", scope_text.casefold())
    for brand, tag in s_hyphen:
        for qb, qt in q_hyphen:
            if brand == qb and tag != qt:
                return True
    return False


def _extract_line_prefix(line: str, requested_set: set[str]) -> tuple[str, str]:
    """Peel an entity/context prefix from a line if followed by `->`, `|`, or `prefix: kv`.

    Returns (prefix_text, remainder_text).
    """
    stripped = unicodedata.normalize("NFKC", line).strip()
    if "->" in stripped:
        parts = _ARROW_SPLIT.split(stripped, maxsplit=1)
        if len(parts) == 2 and _KV_RE.match(parts[1]):
            return parts[0].strip(), parts[1].strip()
    if "|" in stripped:
        parts = _PIPE_SPLIT.split(stripped)
        if len(parts) >= 2:
            first = parts[0].strip()
            # If the first segment is a bare label/entity prefix (not itself a requested field assignment),
            # preserve it as context for all remaining pipe-separated assignments.
            first_kv = _KV_RE.match(first)
            if first_kv is None:
                return first, " | ".join(p for p in parts[1:] if p.strip())
            if _normalize(first_kv["name"]) not in requested_set:
                # e.g. "Unit profile = SkyLoop Block-C | subcool_delta_k = 7"
                return first, " | ".join(p for p in parts[1:] if p.strip())
    prefixed = _PREFIXED_KV.match(stripped)
    if prefixed:
        prefix = prefixed["prefix"].strip()
        rest = prefixed["rest"].strip()
        # Ensure prefix is not itself a requested field key.
        if _normalize(prefix) not in requested_set:
            return prefix, rest
    return "", stripped


def _assignments_hardened(body: str, inline: dict[str, re.Pattern], requested_set: set[str]):
    """Yield (label, scope_words, scope_text, qualifier_words, qualifier_text, value, op_is_word)."""
    headings: list[tuple[int, str]] = []
    fenced = False
    for raw_line in body.splitlines():
        if raw_line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
            continue
        if fenced:
            continue
        heading = _HEADING.match(raw_line)
        if heading:
            level = len(heading[1])
            while headings and headings[-1][0] >= level:
                headings.pop()
            headings.append((level, heading[2]))
            continue
        bracket = _BRACKET_HEADER.match(raw_line)
        if bracket:
            # Treat standalone `[Entity sheet]` header as a deep heading scope.
            while headings and headings[-1][0] >= 7:
                headings.pop()
            headings.append((7, bracket[1]))
            continue
        if not raw_line.strip():
            continue
        if _HARDENED_SKIP.search(raw_line) or raw_line.lstrip().startswith(">"):
            continue
        if any(_HARDENED_SKIP.search(title) for _, title in headings):
            continue

        heading_text = " ".join(title for _, title in headings)
        prefix_text, remainder = _extract_line_prefix(raw_line, requested_set)
        if prefix_text and _HARDENED_SKIP.search(prefix_text):
            continue
        full_scope_text = f"{heading_text} {prefix_text}".strip()
        scope_words = _words(full_scope_text)

        # Split fragments preserving line-level entity/context prefix on every fragment.
        fragments = _INLINE_SPLIT.split(remainder)
        for fragment in fragments:
            frag = fragment.strip().rstrip(".")
            if not frag:
                continue
            explicit = set()
            match = _ASSIGNMENT.fullmatch(frag)
            if match:
                val_raw = match["value"].strip()
                between = frag[match.end("name") : match.start("value")]
                op_is_word = not bool(re.search(r":=|[:=]", between))
                if op_is_word and _IS_UNRESOLVED.match(val_raw):
                    continue
                if _normalize(val_raw) not in _MISSING:
                    name = match["name"]
                    # If the prefix wasn't already peeled off and name itself has "Prefix: field", peel it.
                    if ":" in name and _normalize(name) not in inline:
                        sub_p, sub_n = name.rsplit(":", 1)
                        local_scope_text = f"{full_scope_text} {sub_p}".strip()
                        local_scope_words = _words(local_scope_text)
                        name = sub_n.strip()
                    else:
                        local_scope_text = full_scope_text
                        local_scope_words = scope_words
                    label, *qualifier = (
                        [name] if _normalize(name) in inline else _QUALIFIER.split(name, maxsplit=1)
                    )
                    qual_text = " ".join(qualifier)
                    qualified_words = _words(qual_text)
                    yield label, local_scope_words, local_scope_text, qualified_words, qual_text, val_raw.casefold(), op_is_word
                    explicit.add(_normalize(label))
            for field, pattern in inline.items():
                if field in explicit:
                    continue
                for assignment in pattern.finditer(frag):
                    value = assignment[1].strip().rstrip(".").casefold()
                    if _normalize(value) not in _MISSING:
                        yield field, scope_words, full_scope_text, set(), "", value, False
                # Also check inline `field: val` or `field := val` inside non-matching fragments.
                parts = r"[ _\-]+".join(map(re.escape, field.split()))
                colon_pat = re.compile(
                    r"(?<![\w.\-])" + parts + r"(?![\w\-])\s*(?::=|:(?=\s))\s*([^,;|=\n]+)",
                    re.I,
                )
                for assignment in colon_pat.finditer(frag):
                    value = assignment[1].strip().rstrip(".").casefold()
                    if _normalize(value) not in _MISSING:
                        yield field, scope_words, full_scope_text, set(), "", value, False


def _rank_hardened(
    field: str,
    label: str,
    scope_words: set[str],
    scope_text: str,
    qualifier_words: set[str],
    qualifier_text: str,
    query: set[str],
    context_words: set[str],
    question: str,
    q_ids: set[str],
    q_clean_words: set[str],
) -> tuple[int, int] | None:
    # Fail-closed on competing entity identifier inside scope or inline qualifier.
    combined_scope_text = f"{scope_text} {qualifier_text}".strip()
    if combined_scope_text and _scope_has_id_conflict(combined_scope_text, question, q_ids, q_clean_words):
        return None
    field_words = _words(field)
    label_words = _words(label)
    context_matches = len((scope_words | qualifier_words | (label_words - field_words)) & context_words)
    if qualifier_words and not (qualifier_words & context_words):
        return None
    if _normalize(label) == field:
        return context_matches, 2
    if not (field_words & label_words):
        return None
    if field_words <= label_words and context_matches:
        return context_matches, 2
    scope_matches = (scope_words | qualifier_words) & (context_words - label_words)
    if (label_words - field_words) & query and scope_matches:
        return context_matches, 1
    return None


def match_hardened(
    question: str,
    fields: dict[str, str],
    heads: dict[str, str],
    baseline_set: set[str],
) -> tuple[list[str], dict[str, dict[str, list[tuple[tuple[int, int], str]]]], set[str]]:
    """Run hardened assignment extraction & ranking. Returns (requested, matches, supporters)."""
    names = Counter(map(_normalize, fields))
    requested = [name for name, count in names.items() if name and count == 1]
    if not requested:
        return [], {}, set()
    requested_set = set(requested)
    inline = {name: _inline_pattern(name) for name in requested}
    query = _words(question)
    context_words = query - _words(" ".join(requested))
    q_ids = _entity_id_tokens(question)
    q_clean_words = {w for w in context_words if w not in _SCOPE_STOP}
    matches: dict[str, dict[str, list[tuple[tuple[int, int], str]]]] = {name: {} for name in requested}
    supporters: set[str] = set()
    for source, body in heads.items():
        for (
            label,
            scope_words,
            scope_text,
            qual_words,
            qual_text,
            value,
            _op_is_word,
        ) in _assignments_hardened(body, inline, requested_set):
            for name in requested:
                rank = _rank_hardened(
                    name,
                    label,
                    scope_words,
                    scope_text,
                    qual_words,
                    qual_text,
                    query,
                    context_words,
                    question,
                    q_ids,
                    q_clean_words,
                )
                if rank is None:
                    continue
                matches[name].setdefault(source, []).append((rank, value))
                if source in baseline_set:
                    supporters.add(source)
    return requested, matches, supporters


def context_hardened(
    question: str,
    fields: dict[str, str],
    heads: dict[str, str],
    baseline: list[str],
) -> list[str]:
    """Hardened assignment-only recovery arm (no sentence proposals)."""
    baseline_set = set(baseline)
    if len(baseline) > _LIMIT or len(baseline_set) != len(baseline) or baseline_set - heads.keys():
        return []
    requested, matches, supporters = match_hardened(question, fields, heads, baseline_set)
    if not requested:
        return baseline.copy()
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
