"""Fixed sentence-level dependency proposal layered on context_hardened (Sprint 21l).

Fixes diagnosed defects from Sprint 21k without fixture dictionaries:
1. Split hyphenated entity tokens into individual normalized stems (no space-joined keys).
2. Preserve double-s stems (e.g. `crossing` stays `crossing`/`cross`, not `cros`).
3. Exclude common SI/unit/acronym noise from proper-noun extraction.
4. Exclude generic meta-words (`result`, `level`, `place`, etc.) from solely satisfying
   non-key term matching, and guard bare cardinal `"one"` against weak incidental matches.
5. Expand general English declarative verbs and compound spelled-out integers
   (e.g. `three hundred`, `one hundred twenty`), and ignore secondary percentages when
   the question does not ask about percent/percentage.
6. Keep competing-entity identifier conflict checks fail-closed.
"""

from collections import Counter
import re
import unicodedata

from context21j import _COMMON, _HEADING, _MISSING
from hardened21l import _HARDENED_SKIP, _entity_id_tokens, match_hardened
from recover import _ASSIGNMENT, _LIMIT, _normalize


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

# Generic meta-words that must NOT satisfy the beyond-field-key query-term check alone.
_GENERIC_META = frozenset(
    "area base case cases change changes check checks data form forms info item "
    "items level levels line lines mode modes note notes part parts place point "
    "points rate rates read reads result results side sides size sizes step steps "
    "time times type types unit units".split()
)

_LEAD_STOP = frozenset(
    "a an after at before by can could do does during for from how in is it its "
    "on or over please should the through to under using via was were what when "
    "where which who will with would".split()
)

_UNIT_NOISE = frozenset(
    "ac amp amps ampere amperes bar celsius cm cpu dc dns fahrenheit ft gpu group "
    "hr hrs http https hz json kpa kg km kw lb lbs led mah mb mpa ms mw nm ntu "
    "pa pct percent percentage pid ppm psi ram rpm sdk sec secs sql tc tcp tls "
    "udp utc volt volts watt watts xml".split()
)

_VERB_BOUNDARY = frozenset(
    "accept accepts add adds allow allows are assign assigns be been being build "
    "builds call calls can carry carries close closes come comes confirm confirms "
    "connect connects consist consists contain contains count counts cover covers "
    "create creates decide decides default defaults deliver delivers depend depends "
    "display displays do does drain drains drive drives emit emits enforce enforces "
    "enter enters expect expects export exports fall falls feed feeds find finds "
    "flow flows forward forwards get gets give gives go goes guarantee guarantees "
    "handle handles has have hold holds include includes indicate indicates is "
    "keep keeps lead leads leave leaves lift lifts line lines list lists live lives "
    "load loads log logs maintain maintains make makes mean means mount mounts move "
    "moves need needs open opens own owns pack packs pick picks power powers "
    "produce produces provide provides purge purges put puts read reads receive "
    "receives rely relies report reports require requires reside resides retain "
    "retains return returns route routes run runs save saves send sends separate "
    "separates serve serves set sets ship ships should show shows shut shuts sit "
    "sits span spans start starts stay stays stop stops store stores support "
    "supports switch switches take takes target targets tell tells trigger triggers "
    "trip trips update updates use uses wait waits was wear wears were will work "
    "works would write writes".split()
)

_HAS_VERB = re.compile(
    r"\b(?:is|are|was|were|be|has|have|uses|used|takes|runs|run|goes|sends|writes|"
    r"stores|saves|routes|connects|drains|logs|lives|sets|picks|holds|hold|held|"
    r"forwards|assigns|confirms|handles|owns|reads|exports|switches|closes|opens|"
    r"triggers|trips|reports|ships|defaults|keeps|retains|caps|accepts|supports|"
    r"enforces|requires|expects|targets|mounts|averages|divides|turns|discharges|"
    r"receives|collects|checks|blocks|reserves|operates|processes|serves|emits|"
    r"builds|publishes|buffers|retries|drops|skips|limits|bounds|waits|stops|"
    r"starts|alerts|notifies|allocates|places|puts|sits|stands|travels|flows|"
    r"passes|enters|exits|moves|shifts|tracks|measures|records|samples|outputs|"
    r"produces|reaches|hits|matches|applies|carries|delivers|transfers|uploads|"
    r"downloads|syncs|replicates|mirrors|polls|clears|flushes|cools|heats|seals|"
    r"locks|guards|verifies|validates|enables|disables|calls|binds|listens|powered|"
    r"driven|made|built|placed|stored|kept|sent|written|routed|mounted|installed|"
    r"connected|triggered|averaged|configured|assigned|managed|handled|owned|"
    r"confirmed|capped|limited|bounded|backed|drained|fed|relies|rely|relied|"
    r"wears|wear|wore|lifts|lift|wakes|wake|sleeps|sleep|repeats|repeat|spans|"
    r"span|covers|cover|protects|protect|polishes|polished|filters|filtered|"
    r"grips|grip|damps|damp|chills|chill|freezes|freeze|thaws|thaw|fills|fill|"
    r"pumps|pump|rotates|rotate|swings|swing|blows|blow|sprays|spray|coats|coat|"
    r"lines|lined|clamps|clamp|drops|drop|rises|rise|falls|fall|lies|depends|"
    r"depend|consists|remains|remain|stays|stay|crosses|cross|follows|follow|"
    r"separates|separate|groups|group|permits|permit|prevents|prevent|spins|spin|"
    r"pushes|push|pulls|pull|presses|press|releases|release|latches|latch|engages|"
    r"engage|fires|fire|ignites|ignite|burns|burn|glows|glow|flashes|flash|sounds|"
    r"sound|rings|ring|transmits|transmit|broadcasts|broadcast|attaches|attach|"
    r"fastens|fasten|bears|bear|loads|load|packs|pack|houses|house|contains|contain|"
    r"includes|include|provides|provide|supplies|supply|generates|generate|"
    r"maintains|maintain|preserves|preserve|draws|draw|feeds|feed|guarantees|"
    r"guarantee|resides|reside|rests|rest|cycles|cycle|triggers|trigger|controls|"
    r"control|regulates|regulate|circulates|circulate|isolates|isolate|balances|"
    r"balance|clamps|clamp|biases|bias|doses|dose|injects|inject|bleeds|bleed|"
    r"vents|vent|alarms|alarm|trips|trip)\b",
    re.I,
)

_SMALL_NUM = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
    "seventeen": 17, "eighteen": 18, "nineteen": 19,
}
_TENS_NUM = {
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
    "seventy": 70, "eighty": 80, "ninety": 90,
}
_SCALE_NUM = {"hundred": 100, "thousand": 1000, "million": 1_000_000}
_SPECIAL_NUM = {"dozen": 12, "fortnight": 14, "pair": 2}
_ALL_NUM_WORDS = set(_SMALL_NUM) | set(_TENS_NUM) | set(_SCALE_NUM) | set(_SPECIAL_NUM)

_ONE_WEAK_FOLLOW = frozenset(
    "decimal place places way ways side sides part parts time times more less "
    "other another each of or end per bit".split()
)
_PERCENT_PHRASE = re.compile(
    r"(?:\b\d+(?:,\d{3})*(?:\.\d+)?\s*%|\b(?:[a-z\-]+\s+){1,2}(?:percent|percentage)\b)",
    re.I,
)
_UNIT_DIGITS = re.compile(r"(?<![A-Za-z0-9_])(\d+(?:,\d{3})*)(?![A-Za-z0-9_])")
_CAP_SPAN = re.compile(r"\b(?:[A-Z][a-zA-Z0-9\-]*(?:\s+[A-Z][a-zA-Z0-9\-]*)*)\b")
_POSSESSIVE = re.compile(r"\b([A-Za-z][A-Za-z0-9\-]*(?:\s+[A-Za-z][A-Za-z0-9\-]*){0,3})'s\b")
_THE_NP = re.compile(r"\bthe\s+([a-zA-Z0-9\-]+(?:\s+[a-zA-Z0-9\-]+){0,3})", re.I)
_SENT_START_WORDS = _LEAD_STOP | frozenset({"for", "in", "on", "at", "by", "from", "to", "with"})
_ASSIGNMENT_DELIM = re.compile(r"(?::=|[:=](?!=))")
_NON_ALPHA_KEEP_SENT = re.compile(r"\b(?:percent|percentage)\b|%", re.I)
_SKIP_EXTRA = re.compile(
    r"\b(?:isn't|aren't|wasn't|weren't|doesn't|don't|didn't|won't|cannot|can't)\b",
    re.I,
)


def _stem(token: str) -> str:
    """Conservative English suffix stripping preserving double-s stems."""
    if len(token) > 5 and token.endswith("ies"):
        return token[:-3] + "y"
    if len(token) > 5 and token.endswith("ing"):
        base = token[:-3]
        if len(base) > 3 and base[-1] == base[-2] and base[-1] != "s":
            base = base[:-1]
        return base
    if len(token) > 4 and token.endswith("ed"):
        base = token[:-2]
        if len(base) > 3 and base[-1] == base[-2] and base[-1] != "s":
            base = base[:-1]
        return base
    if len(token) > 4 and token.endswith("es") and token[-3] in "sxzho":
        return token[:-2]
    if len(token) > 4 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def _split_subtokens(text: str) -> list[str]:
    """Split text into individual alphanumeric lowercase tokens (splitting hyphens)."""
    return _normalize(text).split()


def _tokens(text: str) -> list[str]:
    return [tok for tok in _split_subtokens(text) if tok not in _COMMON]


def _stems(text: str) -> set[str]:
    return {_stem(tok) for tok in _tokens(text)}


def _extract_entities(question: str, all_field_words: set[str]) -> tuple[list[set[str]], set[str], set[str]]:
    """Return (entity_groups, entity_anchors, entity_ids) with hyphenated tokens split cleanly."""
    q_clean = question.strip().rstrip("?")
    proper_tokens: set[str] = set()
    proper_groups: list[set[str]] = []

    for idx, match in enumerate(_CAP_SPAN.finditer(q_clean)):
        raw_words = match.group(0).split()
        while raw_words and raw_words[0].casefold() in _SENT_START_WORDS:
            raw_words = raw_words[1:]
        if not raw_words:
            continue
        kept: list[str] = []
        for w in raw_words:
            # Split hyphenated words individually so "Kestrel-5X" -> ["kestrel", "5x"].
            parts = _split_subtokens(w)
            for p in parts:
                if p in _COMMON or p in _QUESTION_GENERIC or p in _UNIT_NOISE or p in _VERB_BOUNDARY:
                    continue
                if idx == 0 and match.start() == 0 and len(raw_words) == 1 and _stem(p) in all_field_words:
                    continue
                kept.append(_stem(p))
        if kept:
            grp = set(kept)
            proper_groups.append(grp)
            proper_tokens.update(grp)

    phrase_groups: list[set[str]] = []
    for match in _POSSESSIVE.finditer(q_clean):
        words: list[str] = []
        for raw in match.group(1).split():
            low = raw.casefold()
            if low in _COMMON or low in _QUESTION_GENERIC or low in _LEAD_STOP:
                words = []
                continue
            for p in _split_subtokens(raw):
                if p not in _UNIT_NOISE:
                    words.append(_stem(p))
        if words:
            phrase_groups.append(set(words))

    for match in _THE_NP.finditer(q_clean):
        words = []
        for raw in match.group(1).split():
            low = raw.casefold()
            if low in _LEAD_STOP or low in _VERB_BOUNDARY or low in _QUESTION_GENERIC or low in _COMMON:
                break
            parts = _split_subtokens(raw)
            if any(p in _UNIT_NOISE for p in parts):
                break
            words.extend(_stem(p) for p in parts)
        if words and not (set(words) <= all_field_words):
            phrase_groups.append(set(words))

    groups: list[set[str]] = []
    for g in proper_groups + phrase_groups:
        if g and g not in groups:
            groups.append(g)
    filtered = [g for g in groups if not any(g < other for other in groups)]

    if proper_tokens:
        anchors = set(proper_tokens)
        for g in filtered:
            if g & proper_tokens:
                anchors.update(g)
    else:
        anchors = set().union(*filtered) if filtered else set()

    # Track numeric/alphanumeric entity identifier tokens for competitor swap detection.
    q_ids = _entity_id_tokens(" ".join(anchors)) | _entity_id_tokens(q_clean)
    # Keep only IDs that actually appear in the entity anchors (avoid incidental question numbers).
    entity_ids = q_ids & anchors
    return filtered, anchors, entity_ids


def _target_clause_terms(
    question: str,
    target_field: str,
    requested: list[str],
    entity_anchors: set[str],
) -> tuple[set[str], set[str]]:
    """Return (non_key_terms, key_terms) excluding generic meta-words from non_key_terms."""
    target_stems = _stems(target_field)
    other_stems = set()
    for name in requested:
        if name != target_field:
            other_stems.update(_stems(name))

    clauses = [c.strip() for c in _CLAUSE_SPLIT.split(question.rstrip("?")) if c.strip()]
    if not clauses:
        clauses = [question.rstrip("?")]

    if len(clauses) > 1:
        scores = []
        for c in clauses:
            cs = _stems(c)
            t_hit = len(cs & target_stems)
            o_hit = len(cs & (other_stems - target_stems))
            scores.append((t_hit - o_hit, t_hit, o_hit, c))
        if any(s[0] > 0 for s in scores):
            selected_clauses = [s[3] for s in scores if s[0] >= 0 and not (s[2] > 0 and s[1] == 0)]
        else:
            non_other = [s[3] for s in scores if not (s[2] > 0 and s[1] == 0)]
            selected_clauses = non_other if non_other else clauses
    else:
        selected_clauses = clauses

    clause_text = " ".join(selected_clauses)
    generic_stems = {_stem(w) for w in _QUESTION_GENERIC} | {_stem(w) for w in _LEAD_STOP}
    meta_stems = {_stem(w) for w in _GENERIC_META}
    verb_noise = generic_stems | {"use", "used", "need", "take", "give", "make", "get", "keep", "have", "set"}

    non_key_terms = set()
    for raw in _split_subtokens(clause_text):
        if raw in _COMMON or raw in _QUESTION_GENERIC or raw in _LEAD_STOP or raw in _GENERIC_META:
            continue
        st = _stem(raw)
        if st in entity_anchors or st in verb_noise or st in meta_stems:
            continue
        if st in other_stems and st not in target_stems:
            continue
        if st not in target_stems:
            non_key_terms.add(st)

    key_terms = {st for st in target_stems if st not in entity_anchors and st not in verb_noise}
    return non_key_terms, key_terms


def _parse_word_number_runs(text: str) -> set[str]:
    """Parse contiguous English spelled-out numbers (e.g. 'three hundred', 'ninety-five')."""
    values: set[str] = set()
    # Replace hyphens inside word-numbers with spaces so we parse uniformly.
    raw_words = re.findall(r"[a-z]+", text.casefold())
    i = 0
    n = len(raw_words)
    while i < n:
        w = raw_words[i]
        if w not in _ALL_NUM_WORDS:
            i += 1
            continue
        # Guard bare "one" followed by weak non-quantity noun (e.g. "one decimal place").
        if w == "one" and i + 1 < n and raw_words[i + 1] in _ONE_WEAK_FOLLOW:
            i += 1
            continue
        if w in _SPECIAL_NUM:
            values.add(str(_SPECIAL_NUM[w]))
            i += 1
            continue
        total = 0
        current = 0
        j = i
        while j < n:
            tok = raw_words[j]
            if tok == "and" and j + 1 < n and raw_words[j + 1] in _ALL_NUM_WORDS and current >= 100:
                j += 1
                continue
            if tok in _SMALL_NUM:
                current += _SMALL_NUM[tok]
            elif tok in _TENS_NUM:
                current += _TENS_NUM[tok]
            elif tok in _SCALE_NUM:
                scale = _SCALE_NUM[tok]
                if scale == 100:
                    current = (current or 1) * 100
                else:
                    total += (current or 1) * scale
                    current = 0
            else:
                break
            j += 1
        final = total + current
        # Filter out lone "one" when followed by nothing useful (already checked _ONE_WEAK_FOLLOW).
        values.add(str(final))
        i = j
    return values


def _extract_int_values(
    sentence: str,
    question_wants_percent: bool,
    entity_ids: set[str] | None = None,
) -> set[str]:
    """Extract normalized cardinal numeric values, ignoring entity codes and secondary %."""
    text = sentence if question_wants_percent else _PERCENT_PHRASE.sub(" ", sentence)
    # Mask hyphenated entity/model tags like "North-3", "Delta-2", "PolarCrate-7", "Ward-19".
    text = re.sub(r"\b[A-Za-z][A-Za-z0-9]*-\d+[A-Za-z]*\b", " ", text)
    # Also mask bare numeric entity IDs when immediately preceded by a capitalized entity label.
    if entity_ids:
        for eid in entity_ids:
            if eid.isdigit():
                text = re.sub(r"\b[A-Z][A-Za-z0-9]*\s+" + re.escape(eid) + r"\b", " ", text)
    values: set[str] = set()
    for match in _UNIT_DIGITS.finditer(text):
        values.add(match.group(1).replace(",", ""))
    values.update(_parse_word_number_runs(text))
    return values


def _value_compatible(
    sentence: str,
    field_type: str,
    question_wants_percent: bool,
    entity_ids: set[str] | None = None,
) -> tuple[bool, str | None]:
    cleaned = sentence.strip()
    if not cleaned or cleaned.endswith("?"):
        return False, None
    norm = _normalize(cleaned)
    if norm in _MISSING:
        return False, None
    ftype = (field_type or "str").casefold().strip()
    if ftype == "int":
        nums = _extract_int_values(cleaned, question_wants_percent, entity_ids)
        if len(nums) == 1:
            return True, next(iter(nums))
        return False, None
    if not _HAS_VERB.search(cleaned):
        return False, None
    content = _tokens(cleaned)
    if len(content) < 4:
        return False, None
    return True, norm


def _iter_sentences(body: str):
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
        heading_skip = any(_HARDENED_SKIP.search(title) or _SKIP_EXTRA.search(title) for _, title in headings)
        scope_text = " ".join(title for _, title in headings)
        line_clean = re.sub(r"^\s*(?:[-*+]\s+|\d+[.)]\s+)", "", line_norm)
        for sent in _SENTENCE_SPLIT.split(line_clean):
            sent = sent.strip()
            if not sent or sent.endswith("?"):
                continue
            if _ASSIGNMENT_DELIM.search(sent) and _ASSIGNMENT.fullmatch(sent):
                continue
            skipped = heading_skip or bool(_HARDENED_SKIP.search(sent) or _SKIP_EXTRA.search(sent))
            yield sent, scope_text, skipped


def _entity_match(
    sent_stems: set[str],
    scope_stems: set[str],
    sent_text: str,
    entity_groups: list[set[str]],
    entity_anchors: set[str],
    entity_ids: set[str],
) -> tuple[bool, int, bool]:
    if not entity_anchors:
        return False, 0, False
    combined = sent_stems | scope_stems
    # Reject competing identifier tokens paired with shared entity words.
    if entity_ids:
        sent_ids = _entity_id_tokens(sent_text)
        missing_ids = entity_ids - sent_ids
        if missing_ids:
            # Allow missing ID only if it's in scope (e.g. heading).
            missing_ids = entity_ids - (_entity_id_tokens(sent_text) | (scope_stems & entity_ids))
            if missing_ids:
                return False, 0, bool(sent_ids & (_entity_id_tokens(sent_text) - entity_ids))
    hits = len(entity_anchors & combined)
    if hits == 0:
        return False, 0, False

    competing_swap = False
    needed = len(entity_anchors)
    if needed == 1:
        matched = hits == 1
    elif needed == 2:
        matched = hits == 2
    else:
        matched = hits >= needed - 1
        if matched and hits < needed:
            missing = entity_anchors - combined
            sent_caps = {
                _stem(p)
                for m in _CAP_SPAN.finditer(sent_text)
                for w in m.group(0).split()
                if w.casefold() not in _SENT_START_WORDS
                for p in _split_subtokens(w)
                if p not in _UNIT_NOISE
            }
            if (sent_caps - entity_anchors) and missing:
                competing_swap = True
                matched = False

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


def context_hardened_sentence(
    question: str,
    fields: dict[str, str],
    heads: dict[str, str],
    baseline: list[str],
    *,
    diagnostics: dict | None = None,
) -> list[str]:
    """Run context_hardened assignment recovery, then fixed sentence proposals."""
    baseline_set = set(baseline)
    if len(baseline) > _LIMIT or len(baseline_set) != len(baseline) or baseline_set - heads.keys():
        return []

    diag = _new_diagnostics()
    requested, matches, supporters = match_hardened(question, fields, heads, baseline_set)
    if not requested:
        if diagnostics is not None:
            diagnostics.update(diag)
        return baseline.copy()

    field_types = {_normalize(k): v for k, v in fields.items() if _normalize(k) in requested}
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

    # Stage 2: fixed sentence proposal ONLY for fields with ZERO assignment matches.
    all_field_words = set()
    for name in requested:
        all_field_words.update(_stems(name))
    entity_groups, entity_anchors, entity_ids = _extract_entities(question, all_field_words)
    wants_percent = bool(_NON_ALPHA_KEEP_SENT.search(question))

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
                    sent_stems, scope_stems, sent, entity_groups, entity_anchors, entity_ids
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
                if non_key_terms and non_key_hits == 0:
                    diag["rejected"]["no_query_term"] += 1
                    continue
                if not non_key_terms and key_hits == 0:
                    diag["rejected"]["no_query_term"] += 1
                    continue

                compat, val = _value_compatible(sent, field_type, wants_percent, entity_ids)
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
