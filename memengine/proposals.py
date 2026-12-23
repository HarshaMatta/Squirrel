"""Opt-in controlled-language candidates. No verification authority."""
import json
import re
from dataclasses import asdict, dataclass, replace
from hashlib import sha256

from .graph import Graph
from .notes import Note, encode, text, unique


@dataclass(frozen=True)
class Claim:
    thread: str
    content: str
    author: str
    origin: str
    polarity: str = "unknown"
    scope: tuple = ()
    exclusions: tuple = ()
    qualifiers: tuple = ()
    evidence: tuple = ()
    retractions: tuple = ()
    candidates: tuple = ()
    version: int = 1

    def __post_init__(self):
        if type(self.version) is not int or self.version != 1:
            raise ValueError("proposal version")
        if self.polarity not in ("positive", "negative", "unknown"):
            raise ValueError("polarity")
        for field in (self.thread, self.content, self.author, self.origin):
            text(field)
        for group in (self.scope, self.exclusions, self.qualifiers,
                      self.evidence, self.retractions, self.candidates):
            if type(group) is not tuple or len(set(group)) != len(group):
                raise ValueError("proposal list")
            for item in group:
                text(item)

    def dump(self):
        return encode(asdict(self))

    @classmethod
    def load(cls, raw):
        fields = json.loads(raw, object_pairs_hook=unique)
        if not isinstance(fields, dict) or set(fields) != set(cls.__dataclass_fields__):
            raise ValueError("proposal fields")
        return cls(**{k: tuple(v) if isinstance(v, list) else v for k, v in fields.items()})

    def decision(self):
        if self.retractions:
            return "rejected:withdrawn"
        if self.exclusions or self.candidates or self.polarity == "unknown":
            return "deferred:review"
        if not self.evidence:
            return "deferred:unsupported"
        return "accepted:proposed"

    def note(self):
        if self.decision() != "accepted:proposed":
            raise ValueError("cannot project")
        key = "p" + sha256(self.dump().encode()).hexdigest()[:24]
        return Note(key, "Constraint" if self.polarity == "negative" else "Fix",
                    self.author, "proposal-v1", self.thread,
                    self.content, (self.origin, *self.qualifiers, *self.evidence),
                    conditions=self.scope)


def extract(turns, *, simple=False):
    claims, pending, log = [], {}, []
    prefix = sha256()
    for i, turn in enumerate(turns, 1):
        if set(turn) != {"turn", "speaker", "role", "text"} or type(turn["turn"]) is not int or turn["turn"] != i:
            raise ValueError("history only")
        author, role, line = (text(turn[k]) for k in ("speaker", "role", "text"))
        prefix.update(encode(turn).encode())
        ref = f"{prefix.hexdigest()}#{i}"
        if role not in ("user", "engineer"):
            log.append((ref, "ignored:role"))
            continue
        match = re.fullmatch(r"(\w+) resolved with (\w+)", line)
        if match and role == "engineer":
            topic = match[1]
            pending[topic] = len(claims)
            claims.append(Claim(topic, line, author, ref, "positive"))
            continue
        if role == "user" and re.fullmatch(r"Never use \w+ for \w+", line):
            claims.append(Claim(line.split()[-1], line, author, ref, "negative"))
            continue
        # Preserve user constraints as review-only proposals even when affirmative.
        if role == "user" and re.fullmatch(r"Always use \w+ for \w+", line):
            claims.append(Claim(line.split()[-1], line, author, ref, "positive"))
            continue
        topic = line.split()[0]
        if simple or topic not in pending:
            log.append((ref, "deferred:unbound"))
            continue
        index = pending[topic]
        claim = claims[index]
        scope = re.fullmatch(r"\w+ (only for|except) (\w+(?: \w+)*)", line)
        if scope:
            field = "scope" if scope[1] == "only for" else "exclusions"
            tags = tuple(dict.fromkeys((*getattr(claim, field), *scope[2].split())))
            claims[index] = replace(claim, qualifiers=claim.qualifiers + (ref,),
                                    evidence=(), **{field: tags})
        elif line == topic + " passed" and role == "engineer":
            claims[index] = replace(claim, evidence=claim.evidence + (ref,))
        elif line == topic + " failed with " + claim.content.split()[-1]:
            claims[index] = replace(claim, retractions=(ref,))
            del pending[topic]
        else:
            log.append((ref, "deferred:ambiguous"))
            claims[index] = replace(claim, candidates=claim.candidates + (ref,))
    return claims, log


def compress(claims, admit=Claim.decision):
    notes, decisions = {}, []
    for claim in claims:
        reason = admit(claim)
        if reason == "accepted:proposed":
            key = (claim.thread, claim.content, claim.scope, claim.author, claim.polarity)
            if key in notes:
                reason = "deferred:duplicate"
            else:
                notes[key] = claim.note()
        decisions.append((claim.origin, reason))
    return list(notes.values()), decisions


def publish_batch(vault, notes, *, apply=False):
    """Single writer. Preflight every prefix. Retry identical immutable writes."""
    known = vault.notes()
    todo = []
    for note in notes:
        if Note.parse(note.markdown()) != note:
            raise ValueError("lossy projection")
        if note.id in known:
            if known[note.id] != note:
                raise ValueError("id collision")
            continue
        known[note.id] = note
        Graph(known)
        todo.append(note)
    if apply:
        for note in todo:
            vault.write(note)
    return [n.id for n in todo]
