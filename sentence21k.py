"""Opt-in sentence-level dependency proposal layered on top of context21j.

Assignment handling from context21j remains unchanged. The sentence proposer
runs only for requested fields that produced zero assignment matches in
context21j, keeping tied or conflicting assignments fail-closed.

No fixture dictionaries, answer-derived terms, or ID cues are used.
"""

from collections import Counter
import re
import unicodedata

from context21j import _COMMON, _HEADING, _MISSING, _assignments, _inline_pattern, _rank
from recover import _ASSIGNMENT, _LIMIT, _SKIP, _normalize


_SENTENCE_SKIP = re.compile(
    _SKIP.pattern
    + r"|\b(?:pending|awaiting|unconfirmed|undecided|tentative|proposed|proposal|"
      r"draft|archived|abandoned|unreleased|legacy|bench-only|replay-only|"
      r"dry-run|dry\s+run|synthetic|test\s+load|cancelled|canceled|tbd|unknown|"
      r"none|used\s+to|still\s+open|under\s+review|to\s+be\s+determined|"
      r"to\s+be\s+confirmed|isn't|aren't|wasn't|weren't|doesn't|don't|didn't|"
      r"won't|cannot|can't)\b",
    re.I,
)

_SENTENCE_SPLIT = re.compile(r"(?<=[.!;])\s+")
_CLAUSE_SPLIT = re.compile(r"\s*(?:,\s*(?:and|or|but|while)\s+|\b(?:and|but|while)\b|;)\s*", re.I)

_QUESTION_GENERIC = frozenset(
    "about active also any away back both configuration config configured current "
    "currently does doing done down each get gets give gives has have having "
    "into keep keeps kind like list live long make makes many much name named "
    "need needs number numbers off one onto out over per set sets setting "
    "settings show shows spec specs state status still take takes tell tells "
    "than that them then there these they thing things this those total under "
    "up value values want wants way ways week weeks were what when where which "
    "while who whom whose will with within would year years your".split()
)

_LEAD_STOP = frozenset(
    "a an after at before by can could do does during for from how in is it its "
    "on or over please should the through to under using via was were what when "
    "where which who will with would".split()
)

_VERB_BOUNDARY = frozenset(
    "accept accepts add adds allow allows are assign assigns be been being build "
    "builds call calls can close closes come comes confirm confirms connect "
    "connects contain contains count counts create creates decide decides default "
    "defaults depend depends display displays do does drain drains drive drives "
    "emit emits enforce enforces enter enters expect expects export exports fall "
    "falls find finds forward forwards get gets give gives go goes handle handles "
    "has have hold holds include includes indicate indicates is keep keeps lead "
    "leads leave leaves list lists live lives load loads log logs make makes "
    "mean means mount mounts move moves need needs open opens own owns pick picks "
    "power powers produce produces provide provides purge purges put puts read "
    "reads receive receives report reports require requires retain retains return "
    "returns route routes run runs save saves send sends serve serves set sets "
    "ship ships should show shows shut shuts sit sits start starts stop stops "
    "store stores support supports switch switches take takes target targets tell "
    "tells trigger triggers trip trips update updates use uses wait waits was "
    "were will work works would write writes".split()
)

_NUMBER_WORDS = frozenset(
    "zero one two three four five six seven eight nine ten eleven twelve "
    "thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty thirty "
    "forty fifty sixty seventy eighty ninety hundred thousand million dozen "
    "fortnight pair".split()
)

_UNIT_DIGITS = re.compile(r"(?<![A-Za-z0-9_])(\d+(?:,\d{3})*)(?![A-Za-z0-9_])")
_HYPHEN_NUM = re.compile(
    r"\b(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)-"
    r"(?:one|two|three|four|five|six|seven|eight|nine)\b",
    re.I,
)
_WORD_NUM_MAP = {
    "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5",
    "six": "6", "seven": "7", "eight": "8", "nine": "9", "ten": "10",
    "eleven": "11", "twelve": "12", "thirteen": "13", "fourteen": "14",
    "fifteen": "15", "sixteen": "16", "seventeen": "17", "eighteen": "18",
    "nineteen": "19", "twenty": "20", "thirty": "30", "forty": "40",
    "fifty": "50", "sixty": "60", "seventy": "70", "eighty": "80", "ninety": "90",
    "dozen": "12", "fortnight": "14", "pair": "2",
}
_HAS_VERB = re.compile(
    r"\b(?:is|are|was|were|be|uses|used|takes|runs|run|goes|sends|writes|stores|"
    r"saves|routes|connects|drains|logs|lives|sets|picks|holds|forwards|assigns|"
    r"confirms|handles|owns|reads|exports|switches|closes|opens|triggers|trips|"
    r"reports|ships|defaults|keeps|retains|caps|accepts|supports|enforces|"
    r"requires|expects|targets|mounts|averages|divides|turns|discharges|"
    r"receives|collects|checks|blocks|reserves|operates|processes|serves|"
    r"emits|builds|publishes|forwards|buffers|retries|drops|skips|limits|"
    r"bounds|caps|waits|stops|starts|alerts|notifies|allocates|places|puts|"
    r"sits|stands|travels|flows|passes|enters|exits|moves|shifts|tracks|"
    r"measures|records|samples|writes|outputs|produces|reaches|hits|matches|"
    r"applies|carries|delivers|transfers|uploads|downloads|syncs|replicates|"
    r"mirrors|polls|clears|flushes|cools|heats|seals|locks|guards|verifies|"
    r"validates|enables|disables|runs|calls|binds|listens|listened|powered|"
    r"driven|made|built|placed|stored|kept|held|sent|written|routed|mounted|"
    r"installed|connected|triggered|averaged|configured|assigned|managed|"
    r"handled|owned|confirmed|capped|limited|bounded|backed|drained|fed)\b",
    re.I,
)
_CAP_SPAN = re.compile(r"\b(?:[A-Z][a-zA-Z0-9\-]*(?:\s+[A-Z][a-zA-Z0-9\-]*)*)\b")
_POSSESSIVE = re.compile(r"\b([A-Za-z][A-Za-z0-9\-]*(?:\s+[A-Za-z][A-Za-z0-9\-]*){0,3})'s\b")
_THE_NP = re.compile(r"\bthe\s+([a-zA-Z0-9\-]+(?:\s+[a-zA-Z0-9\-]+){0,3})", re.I)
_SENT_START_WORDS = _LEAD_STOP | frozenset({"for", "in", "on", "at", "by", "from", "to", "with"})
_ASSIGNMENT_DELIM = re.compile(r"(?::=|[:=](?!=))")


def _stem(token: str) -> str:
    """Apply conservative English suffix stripping for lexical matching."""
    if len(token) > 5 and token.endswith("ies"):
        return token[:-3] + "y"
    if len(token) > 5 and token.endswith("ing"):
        base = token[:-3]
        if len(base) > 3 and base[-1] == base[-2]:
            base = base[:-1]
        return base
    if len(token) > 4 and token.endswith("ed"):
        base = token[:-2]
        if len(base) > 3 and base[-1] == base[-2]:
            base = base[:-1]
        return base
    if len(token) > 4 and token.endswith("es") and token[-3] in "sxzho":
        return token[:-2]
    if len(token) > 4 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def _tokens(text: str) -> list[str]:
    norm = _normalize(text)
    return [tok for tok in norm.split() if tok not in _COMMON]


def _stems(text: str) -> set[str]:
    return {_stem(tok) for tok in _tokens(text)}


def _extract_entities(question: str, all_field_words: set[str]) -> tuple[list[set[str]], set[str]]:
    """Extract requested entity token groups (proper nouns and main noun phrases)."""
    q_clean = question.strip().rstrip("?")
    proper_tokens: set[str] = set()
    proper_groups: list[set[str]] = []

    for idx, match in enumerate(_CAP_SPAN.finditer(q_clean)):
        raw_words = match.group(0).split()
        # Strip leading sentence-start or interrogative words.
        while raw_words and raw_words[0].casefold() in _SENT_START_WORDS:
            raw_words = raw_words[1:]
        if not raw_words:
            continue
        # Preserve acronyms (all caps len >= 2) or proper words not strictly field/generic.
        kept = []
        for w in raw_words:
            low = w.casefold()
            if low in _COMMON or low in _QUESTION_GENERIC:
                continue
            if idx == 0 and match.start() == 0 and len(raw_words) == 1 and low in all_field_words:
                continue
            kept.append(_stem(_normalize(w)))
        kept = [k for k in kept if k]
        if kept:
            grp = set(kept)
            proper_groups.append(grp)
            proper_tokens.update(grp)

    phrase_groups: list[set[str]] = []
    # Possessive phrases like "slurry pump's" or "Maple's".
    for match in _POSSESSIVE.finditer(q_clean):
        words = []
        for raw in match.group(1).split():
            low = raw.casefold()
            if low in _COMMON or low in _QUESTION_GENERIC or low in _LEAD_STOP:
                words = []
                continue
            norm = _normalize(raw)
            if norm:
                words.append(_stem(norm))
        if words:
            phrase_groups.append(set(words))

    # Noun phrases introduced by "the ..." stopping at verbs/prepositions/field-only tails.
    for match in _THE_NP.finditer(q_clean):
        words = []
        for raw in match.group(1).split():
            low = raw.casefold()
            if low in _LEAD_STOP or low in _VERB_BOUNDARY or low in _QUESTION_GENERIC:
                break
            if low in _COMMON:
                break
            norm = _normalize(raw)
            if not norm:
                break
            words.append(_stem(norm))
        # Drop pure field-label phrases (e.g. "the sample interval").
        if words and not (set(words) <= all_field_words):
            phrase_groups.append(set(words))

    # Deduplicate groups while preserving longest/most-specific spans.
    groups: list[set[str]] = []
    for g in proper_groups + phrase_groups:
        if g and g not in groups:
            groups.append(g)

    # Filter proper groups that are strictly subsumed by another group unless they are distinct.
    filtered = [
        g for g in groups
        if not any(g < other for other in groups)
    ]
    # Primary entity anchor tokens: prefer proper nouns when present, otherwise noun phrases.
    if proper_tokens:
        # Also include any lowercase modifier immediately attached to the proper noun phrase
        # (e.g., "Harbor Pantry school drive" -> keep "school" and "drive" if in a "the ..." NP).
        anchors = set(proper_tokens)
        for g in filtered:
            if g & proper_tokens:
                anchors.update(g)
        return filtered, anchors
    return filtered, set().union(*filtered) if filtered else set()


def _target_clause_terms(
    question: str,
    target_field: str,
    requested: list[str],
    entity_anchors: set[str],
) -> tuple[set[str], set[str]]:
    """Return (non_key_terms, key_terms) from the question clause matching target_field."""
    target_stems = _stems(target_field)
    other_stems = set()
    for name in requested:
        if name != target_field:
            other_stems.update(_stems(name))

    clauses = [c.strip() for c in _CLAUSE_SPLIT.split(question.rstrip("?")) if c.strip()]
    if not clauses:
        clauses = [question.rstrip("?")]

    # Score clauses for affinity to target_field vs other fields.
    selected_clauses = []
    if len(clauses) > 1:
        scores = []
        for c in clauses:
            cs = _stems(c)
            t_hit = len(cs & target_stems)
            o_hit = len(cs & (other_stems - target_stems))
            scores.append((t_hit - o_hit, t_hit, o_hit, c))
        # Keep clauses that do not exclusively belong to another (already-known) field.
        if any(s[0] > 0 for s in scores):
            selected_clauses = [s[3] for s in scores if s[0] >= 0 and not (s[2] > 0 and s[1] == 0)]
        else:
            # Paraphrased target clause: drop clauses strictly dedicated to another field.
            non_other = [s[3] for s in scores if not (s[2] > 0 and s[1] == 0)]
            selected_clauses = non_other if non_other else clauses
    else:
        selected_clauses = clauses

    clause_text = " ".join(selected_clauses)
    generic_stems = {_stem(w) for w in _QUESTION_GENERIC} | {_stem(w) for w in _LEAD_STOP}
    verb_noise = generic_stems | {"use", "used", "need", "take", "give", "make", "get", "keep", "have", "set"}

    non_key_terms = set()
    for raw in _normalize(clause_text).split():
        if raw in _COMMON or raw in _QUESTION_GENERIC or raw in _LEAD_STOP:
            continue
        st = _stem(raw)
        if st in entity_anchors or st in verb_noise:
            continue
        if st in other_stems and st not in target_stems:
            continue
        if st not in target_stems:
            non_key_terms.add(st)

    # Fallback: if the clause only had single tokens shared with field name parts, keep non-entity field stems
    # separately for ranking (while still requiring non_key_terms if available).
    key_terms = {st for st in target_stems if st not in entity_anchors and st not in verb_noise}
    return non_key_terms, key_terms


def _extract_int_values(sentence: str) -> set[str]:
    """Extract normalized cardinal numeric values expressed in a sentence."""
    values: set[str] = set()
    # Check hyphenated number words first (e.g. "forty-six") to avoid splitting into two numbers.
    masked = sentence
    for match in _HYPHEN_NUM.finditer(sentence):
        parts = match.group(0).casefold().split("-")
        total = int(_WORD_NUM_MAP[parts[0]]) + int(_WORD_NUM_MAP[parts[1]])
        values.add(str(total))
    masked = _HYPHEN_NUM.sub(" ", masked)

    for match in _UNIT_DIGITS.finditer(masked):
        values.add(match.group(1).replace(",", ""))

    for token in re.findall(r"[a-z]+", masked.casefold()):
        if token in _WORD_NUM_MAP:
            values.add(_WORD_NUM_MAP[token])
    return values


def _value_compatible(sentence: str, field_type: str) -> tuple[bool, str | None]:
    """Check whether an individual sentence carries a value compatible with field_type."""
    cleaned = sentence.strip()
    if not cleaned or cleaned.endswith("?"):
        return False, None
    norm = _normalize(cleaned)
    if norm in _MISSING:
        return False, None
    ftype = (field_type or "str").casefold().strip()
    if ftype == "int":
        nums = _extract_int_values(cleaned)
        if len(nums) == 1:
            return True, next(iter(nums))
        if len(nums) > 1:
            # Ambiguous/hedged multiple numbers in the same sentence.
            # Prefer refusing only when no clean single number exists.
            return False, None
        return False, None
    # For "str" (or unknown type): require a declarative clause with sufficient substance.
    if not _HAS_VERB.search(cleaned):
        return False, None
    content = _tokens(cleaned)
    if len(content) < 4:
        return False, None
    return True, norm


def _iter_sentences(body: str):
    """Yield (sentence, scope_text, skipped) tuples for individual sentences in body."""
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
        stripped = raw_line.strip()
        if not stripped or stripped.startswith(">"):
            continue
        line_norm = unicodedata.normalize("NFKC", stripped)
        heading_skip = any(_SENTENCE_SKIP.search(title) for _, title in headings)
        scope_text = " ".join(title for _, title in headings)
        # Skip bullet/list markers cleanly without altering content.
        line_clean = re.sub(r"^\s*(?:[-*+]\s+|\d+[.)]\s+)", "", line_norm)
        for sent in _SENTENCE_SPLIT.split(line_clean):
            sent = sent.strip()
            if not sent or sent.endswith("?"):
                continue
            # Skip lines that are explicit key: value / key = value assignments.
            if _ASSIGNMENT_DELIM.search(sent) and _ASSIGNMENT.fullmatch(sent):
                continue
            skipped = heading_skip or bool(_SENTENCE_SKIP.search(sent))
            yield sent, scope_text, skipped


def _entity_match(
    sent_stems: set[str],
    scope_stems: set[str],
    sent_text: str,
    entity_groups: list[set[str]],
    entity_anchors: set[str],
) -> tuple[bool, int, bool]:
    """Check whether sentence/scope matches requested entity without obvious competitor swap.

    Returns (matched, hit_count, competing_swap).
    """
    if not entity_anchors:
        return False, 0, False
    combined = sent_stems | scope_stems
    hits = len(entity_anchors & combined)
    if hits == 0:
        return False, 0, False

    # Check if the sentence mentions a competing proper-noun token directly adjacent to a shared head.
    competing_swap = False
    needed = len(entity_anchors)
    if needed == 1:
        matched = hits == 1
    elif needed == 2:
        # Require both tokens for 2-word entities to prevent cross-entity collisions
        # (e.g., "washdown pump" vs "slurry pump", "side louvers" vs "roof vent").
        matched = hits == 2
    else:
        # For 3+ word entities, allow at most 1 dropped descriptor only if sentence has no
        # unrecognized capitalized competing word substituting for the missing anchor.
        matched = hits >= needed - 1
        if matched and hits < needed:
            # Check for proper-noun substitution inside the sentence.
            missing = entity_anchors - combined
            sent_caps = {
                _stem(_normalize(w))
                for m in _CAP_SPAN.finditer(sent_text)
                for w in m.group(0).split()
                if w.casefold() not in _SENT_START_WORDS and _normalize(w)
            }
            # If the sentence introduces a capitalized word not in the requested entity, treat as competing.
            if (sent_caps - entity_anchors) and missing:
                competing_swap = True
                matched = False

    # Even if hits == needed, ensure every multi-word proper-noun group is not partially contradicted.
    if matched and entity_groups:
        best_group_coverage = max(len(g & combined) / len(g) for g in entity_groups)
        if best_group_coverage < 0.66:
            matched = False
    return matched, hits, competing_swap


def _new_diagnostics() -> dict:
    return {
        "proposed": 0,
        "selected": 0,
        "delivered": 0,
        "rejected": {
            "already_assigned": 0,
            "entity_absent": 0,
            "competing_entity_swap": 0,
            "negated_or_outdated": 0,
            "no_query_term": 0,
            "type_mismatch": 0,
            "competing_entity_tie": 0,
            "intra_source_conflict": 0,
            "already_in_baseline": 0,
            "budget_full": 0,
        },
        "fields": {},
        "field_proposed": {},
    }


def context_sentence(
    question: str,
    fields: dict[str, str],
    heads: dict[str, str],
    baseline: list[str],
    *,
    diagnostics: dict | None = None,
) -> list[str]:
    """Run context21j assignment recovery, then opt-in sentence proposals for unresolved fields."""
    baseline_set = set(baseline)
    if len(baseline) > _LIMIT or len(baseline_set) != len(baseline) or baseline_set - heads.keys():
        return []

    diag = _new_diagnostics()
    names = Counter(map(_normalize, fields))
    requested = [name for name, count in names.items() if name and count == 1]
    if not requested:
        if diagnostics is not None:
            diagnostics.update(diag)
        return baseline.copy()

    # Stage 1: exact context21j assignment handling (unchanged).
    field_types = {_normalize(k): v for k, v in fields.items() if _normalize(k) in requested}
    inline = {name: _inline_pattern(name) for name in requested}
    # Use context21j's exact _words behavior for assignment ranking parity.
    from context21j import _words as _c21j_words
    q_words = _c21j_words(question)
    context_words = q_words - _c21j_words(" ".join(requested))
    matches = {name: {} for name in requested}
    supporters = set()
    for source, body in heads.items():
        for label, scope, qualifier, value in _assignments(body, inline):
            for name in requested:
                rank = _rank(name, label, scope, qualifier, q_words, context_words)
                if rank is None:
                    continue
                matches[name].setdefault(source, []).append((rank, value))
                if source in baseline_set:
                    supporters.add(source)

    result = baseline.copy()
    added = 0
    for name, evidence in matches.items():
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

    # Stage 2: opt-in sentence proposal ONLY for fields with ZERO assignment matches.
    all_field_words = set()
    for name in requested:
        all_field_words.update(_stems(name))
    entity_groups, entity_anchors = _extract_entities(question, all_field_words)

    for name in requested:
        if matches[name]:
            diag["rejected"]["already_assigned"] += 1
            diag["fields"][name] = "already_assigned"
            continue

        non_key_terms, key_terms = _target_clause_terms(question, name, requested, entity_anchors)
        if not entity_anchors or not (non_key_terms or key_terms):
            diag["fields"][name] = "insufficient_question_terms"
            continue

        field_type = field_types.get(name, "str")
        # Map source -> list of (rank_tuple, extracted_value)
        candidates: dict[str, list[tuple[tuple[int, int, int], str]]] = {}
        field_prop = 0

        for source, body in heads.items():
            for sent, scope_text, skipped in _iter_sentences(body):
                sent_stems = _stems(sent)
                scope_stems = _stems(scope_text)
                non_key_hits = len(non_key_terms & sent_stems)
                key_hits = len(key_terms & sent_stems)
                total_term_hits = non_key_hits + key_hits
                ent_ok, ent_hits, comp_swap = _entity_match(
                    sent_stems, scope_stems, sent, entity_groups, entity_anchors
                )

                if skipped:
                    if ent_ok and total_term_hits > 0:
                        diag["rejected"]["negated_or_outdated"] += 1
                    continue

                if comp_swap:
                    if total_term_hits > 0:
                        diag["rejected"]["competing_entity_swap"] += 1
                    continue

                if not ent_ok:
                    if total_term_hits > 0:
                        diag["rejected"]["entity_absent"] += 1
                    continue

                # Require question terms beyond the field key when available.
                if non_key_terms and non_key_hits == 0:
                    diag["rejected"]["no_query_term"] += 1
                    continue
                if not non_key_terms and key_hits == 0:
                    diag["rejected"]["no_query_term"] += 1
                    continue

                compat, val = _value_compatible(sent, field_type)
                if not compat or val is None:
                    diag["rejected"]["type_mismatch"] += 1
                    continue

                diag["proposed"] += 1
                field_prop += 1
                rank = (ent_hits, non_key_hits, key_hits)
                candidates.setdefault(source, []).append((rank, val))

        diag["field_proposed"][name] = field_prop
        if not candidates:
            diag["fields"][name] = "no_proposal"
            continue

        strongest = max(r for items in candidates.values() for r, _ in items)
        leaders = {
            source: {v for r, v in items if r == strongest}
            for source, items in candidates.items()
            if any(r == strongest for r, _ in items)
        }
        if len(leaders) != 1:
            diag["rejected"]["competing_entity_tie"] += 1
            diag["fields"][name] = "competing_entity_tie"
            continue

        (winner, values), = leaders.items()
        if field_type.casefold().strip() == "int" and len(values) > 1:
            diag["rejected"]["intra_source_conflict"] += 1
            diag["fields"][name] = "intra_source_conflict"
            continue
        if len(values) != 1 and field_type.casefold().strip() != "str":
            diag["rejected"]["intra_source_conflict"] += 1
            diag["fields"][name] = "intra_source_conflict"
            continue

        if winner in result:
            if winner in baseline_set:
                supporters.add(winner)
            diag["rejected"]["already_in_baseline"] += 1
            diag["fields"][name] = "already_in_baseline"
            continue

        diag["selected"] += 1
        if added >= 2:
            diag["rejected"]["budget_full"] += 1
            diag["fields"][name] = "budget_full"
            continue
        if len(result) == _LIMIT:
            replaceable = [
                index for index in range(3, len(result))
                if result[index] in baseline_set - supporters
            ]
            if not replaceable:
                diag["rejected"]["budget_full"] += 1
                diag["fields"][name] = "budget_full"
                continue
            result.pop(replaceable[-1])
        result.append(winner)
        added += 1
        diag["delivered"] += 1
        diag["fields"][name] = "delivered"

    if diagnostics is not None:
        diagnostics.update(diag)
    return result
