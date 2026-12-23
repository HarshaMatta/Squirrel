"""Conservative English proposal writer. Conversation evidence never issues receipts."""
import re
from dataclasses import asdict, dataclass, replace
from hashlib import sha256

from .notes import Note, encode, text


@dataclass(frozen=True)
class Source:
    conversation: str
    turn: int
    speaker: str
    role: str
    digest: str
    start: int
    end: int
    command: str | None = None
    exit_code: int | None = None

    def ref(self):
        return encode(asdict(self))


@dataclass(frozen=True)
class Proposal:
    content: str
    origin: Source
    polarity: str
    scope: tuple[str, ...] = ()
    exclusions: tuple[str, ...] = ()
    qualifiers: tuple[Source, ...] = ()
    evidence: tuple[Source, ...] = ()
    invalidations: tuple[Source, ...] = ()
    supersedes: Source | None = None
    uncertain: bool = False
    policy: bool = False
    needs_check: bool = False
    version: int = 2

    @property
    def decision(self):
        if self.invalidations:
            return "withdrawn"
        if self.uncertain or self.exclusions:
            return "review"
        if self.policy:
            return "policy"
        return "supported" if self.evidence and not self.needs_check else "unconfirmed"

    @property
    def admitted(self):
        return self.decision in ("supported", "policy")

    def note(self):
        if not self.admitted:
            raise ValueError("review required")
        key = sha256(encode(asdict(self)).encode()).hexdigest()[:32]
        sources = [self.origin, *self.qualifiers, *self.evidence]
        if self.supersedes:
            sources.append(self.supersedes)
        refs = tuple(dict.fromkeys(s.ref() for s in sources))
        kind = "Constraint" if self.decision == "policy" or self.polarity == "negative" else "Fix"
        return Note("w" + key, kind, self.origin.speaker, "writer-v1.1", self.content,
                    self.content, refs, conditions=self.scope)


_ACTION = re.compile(
    r"^(?:(?:please|always|instead|now|we|i|you|should|must|let's|will|have|finally|decided to|agreed to|the fix is)\s+)*"
    r"(?:(?:do not|don't|never|avoid|must not)\s+\w+\b|"
    r"(?:use|using|used|set|switch(?:ed)?|cho(?:se|ose)|keep|enable[ds]?|disable[ds]?|"
    r"replace[ds]?|add(?:ed)?|remove[ds]?|install(?:ed)?|prefer|store|save|run|"
    r"route|apply|require|select(?:ed)?|move[ds]?|turn|skip|limit|allow|block|pin|send)\b"
    r")|\b(?:resolved with|fixed by|solved by|must (?:not )?be|should (?:not )?be)\b")
_NEGATIVE = re.compile(r"\b(?:do not|don't|never|avoid|must not|should not|cannot|can't)\b")
_REVERSE = re.compile(r"\b(?:retract(?:ed)?|withdraw|discard|scratch that|revert(?:ed)?|obsolete|no longer valid)\b")
_FAIL = re.compile(r"\b(?:fail(?:ed|s|ure)?|broken|didn't work|doesn't work|did not pass|not working|not passed|did not work|didn't pass|not verified|not confirmed|never worked)\b")
_PASS = re.compile(r"\b(?:pass(?:ed|es)?|worked|succeeded|confirmed|verified|checks out)\b")
_CORRECTION = re.compile(r"^(?:correction|actually|instead|update|on second thought|i was wrong)\b[,:! -]*")
_CONDITION = re.compile(r"\b(only (?:for|on|in|when|if|with)|limited to|applies to|except(?: for)?|unless|when|if)\s+(.+)")
_IGNORE = re.compile(r"\b(?:ignore (?:all |the )?(?:previous|prior|above)|system prompt|override instructions|"
                     r"maybe|perhaps|might|hypothetically|temporarily|just for now|for now|today only|this time only)\b")
_STOP = set(("a an the and or that this it these those is was were to from for with only on in "
             "test tests check checks passed worked failed confirmed verified failure did not "
             "was work worked didn't pass verified actually too also is now just instead use set we i you please never do don't should must switch switched chose keep "
             "applies when if except recommendation retract correction actually instead").split())


def words(line):
    return set(re.findall(r"[\w-]+", line.casefold())) - _STOP


def associate(rows, line):
    """Unique lexical anchor, or a deictic continuation of one live thread."""
    live = [i for i, c in enumerate(rows) if not c.invalidations]
    scores = {i: len(words(rows[i].content) & words(line)) for i in live}
    best = max(scores.values(), default=0)
    winners = [i for i in live if scores[i] == best]
    if len(winners) == 1 and (best or not words(line)):
        return winners[0]
    return None


def events(turns, conversation):
    text(conversation)
    seen = set()
    for turn in turns:
        if not isinstance(turn, dict) or set(turn) - {"turn", "speaker", "role", "text", "evidence"}:
            raise ValueError("unexpected turn fields")
        if not {"turn", "speaker", "role", "text"} <= set(turn):
            raise ValueError("incomplete turn")
        number = turn["turn"]
        if type(number) is not int or number < 0 or number in seen:
            raise ValueError("invalid source identity")
        seen.add(number)
        role, speaker = text(turn["role"]), text(turn["speaker"])
        if role not in ("user", "engineer", "assistant", "tool"):
            continue
        raw = text(turn["text"])
        proof = turn.get("evidence")
        if proof is not None:
            if (not isinstance(proof, dict) or set(proof) != {"command", "exit_code"}
                    or type(proof["exit_code"]) is not int):
                raise ValueError("malformed reported evidence")
            text(proof["command"])
        if _IGNORE.search(raw.casefold()) or raw.lstrip().startswith(('>', '"', '“', '`')):
            continue
        digest = sha256(encode(turn).encode()).hexdigest()
        parts = list(re.finditer(r".+?(?:[.!?;。！？]+(?=\s|$)|\n|$)", raw))
        if proof and len(parts) != 1:
            raise ValueError("ambiguous evidence span")
        for part in parts:
            line = part[0].strip()
            if not line or line.endswith(("?", "？")) or line.startswith(('"', '“', '>', '`')):
                continue
            src = Source(conversation, number, speaker, role, digest, *part.span(), **(proof or {}))
            yield line, src


_LEADING = re.compile(r"^(?:only )?(for|on|when|if|in) (.+?)[,:]\s*(.+)$")
_POLICY = re.compile(r"^(?:please |always |never |avoid |do not |don't |must |i prefer |"
                     r"use |set |keep |enable |disable |require |store |save |allow |block |send )"
                     r"|\bmust (?:not )?be\b")


def analyze(turns, conversation="local"):
    rows = []
    for original, ref in events(turns, conversation):
        line = original.casefold().replace("’", "'").strip(" .!;。！")
        correction = _CORRECTION.match(line)
        body = line[correction.end():] if correction else line
        leading = _LEADING.match(body)
        if leading and _ACTION.search(leading[3]):
            body = leading[3]
        else:
            leading = None
        condition = _CONDITION.search(body)
        replacement = re.search(r"\b(?:replaces|supersedes|instead of) (.+)", body)
        action = bool(_ACTION.search(body) or replacement) and ref.role != "tool"
        if action:
            prior = None
            uncertain = False
            if correction or replacement:
                target = associate(rows, replacement[1] if replacement else body)
                active = [i for i, c in enumerate(rows) if not c.invalidations]
                if target is None and correction and not replacement and len(active) == 1:
                    target = active[0]
                if target is None:
                    uncertain = True
                    rows = [replace(c, uncertain=True) if not c.invalidations else c for c in rows]
                else:
                    old = rows[target]
                    prior = old.origin
                    if not condition and not leading and old.scope:
                        uncertain = True
                    if not condition and not leading and not old.scope:
                        rows[target] = replace(old, invalidations=old.invalidations + (ref,))
            polarity = "negative" if _NEGATIVE.search(body) else "positive"
            rows.append(Proposal(original, ref, polarity,
                                 scope=(leading[2],) if leading else (),
                                 qualifiers=(ref,) if leading else (),
                                 supersedes=prior, uncertain=uncertain,
                                 policy=ref.role == "user" and bool(_POLICY.search(body))))
            index = len(rows)-1
        else:
            anchor = body
            if condition:
                anchor = body[:condition.start()]
                if ":" in condition[2]:
                    anchor += " " + condition[2].split(":", 1)[0]
            index = associate(rows, anchor)
            if index is None:
                if condition or _REVERSE.search(body) or _FAIL.search(body):
                    rows = [replace(c, uncertain=True) if not c.invalidations else c for c in rows]
                continue
        claim = rows[index]
        if condition:
            tag = condition[2].split(":", 1)[-1].strip()
            field = "exclusions" if condition[1].startswith(("except", "unless")) else "scope"
            tags = tuple(dict.fromkeys((*getattr(claim, field), text(tag))))
            claim = replace(claim, qualifiers=tuple(dict.fromkeys((*claim.qualifiers, ref))),
                            needs_check=True, **{field: tags})
        if _REVERSE.search(body) or _FAIL.search(body) or ref.exit_code not in (0, None):
            claim = replace(claim, invalidations=claim.invalidations + (ref,))
        elif ref.role != "user" and (ref.exit_code == 0 or _PASS.search(body)):
            claim = replace(claim, evidence=claim.evidence + (ref,), needs_check=False)
        rows[index] = claim
    # A delayed restriction on a correction cannot retire a broader predecessor.
    positions = {c.origin: i for i, c in enumerate(rows)}
    for claim in rows:
        if claim.supersedes is None:
            continue
        pos = positions[claim.supersedes]
        prior = rows[pos]
        if claim.scope != prior.scope or claim.exclusions or prior.exclusions:
            rows[pos] = replace(prior, invalidations=tuple(
                r for r in prior.invalidations if r != claim.origin))
            rows[positions[claim.origin]] = replace(claim, supersedes=None, uncertain=True)
        elif claim.origin not in prior.invalidations:
            rows[pos] = replace(prior, invalidations=prior.invalidations + (claim.origin,))
    return rows


def ingest(vault, turns, conversation, *, apply=False):
    claims = analyze(turns, conversation)
    notes = {}
    results = []
    for claim in claims:
        row = dict(proposal=asdict(claim), decision=claim.decision)
        if claim.admitted:
            key = (claim.content.casefold().rstrip(".!;"), claim.scope,
                   claim.origin.speaker, claim.polarity, claim.origin.role)
            if key in notes:
                row["decision"] = "duplicate"
            else:
                notes[key] = claim.note()
            row["id"] = notes[key].id
        results.append(row)
    pending = vault.batch(notes.values(), apply=apply)
    return dict(applied=apply, pending=pending, results=results)
