"""Immutable Markdown notes with a single line of JSON front matter."""
import hashlib
import json
import re
from dataclasses import asdict, dataclass

from .baselines import count

KINDS = {"Fix", "Fact", "Decision", "Constraint", "Scratchpad"}
RELATIONS = {"SUPERSEDES", "IMPROVES_ON", "ALTERNATIVE_TO", "DEPENDS_ON", "CONTRADICTS"}
KEY = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
SECRET = re.compile(
    r"(?i)(-----BEGIN .*PRIVATE KEY|\b(?:password|api[_-]?key|secret|(?:access[_-]?)?token)['\"]?\s*[:=]"
    r"|\b(?:https?|postgres(?:ql)?|mysql)://[^\s/@:]+:[^\s/@]+@|\bBearer\s+\S+|\b(?:ghp_|sk-)[\w-]{12,})"
)
# B2 fix: strip only unambiguous lowercase security-prose mentions before SECRET scan
# so benign notes like "redact bearer prefixes" are accepted without weakening Bearer token checks.
_BENIGN_BEARER_PROSE = re.compile(r"\b(?:redact|strip|mask|remove)\s+bearer\s+(?:prefixes?|headers?)\b", re.IGNORECASE)


def safe_key(key: str) -> str:
    if not isinstance(key, str) or not KEY.fullmatch(key):
        raise ValueError("expected a lowercase identifier")
    return key


def text(value: str) -> str:
    if (not isinstance(value, str) or not value.strip() or "\x00" in value
            or SECRET.search(_BENIGN_BEARER_PROSE.sub("", value))):
        raise ValueError("invalid text or possible credential")
    return value


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate key")
    return result


def encode(data) -> str:
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


@dataclass(frozen=True)
class Edge:
    relation: str
    target: str

    def __post_init__(self):
        if self.relation not in RELATIONS:
            raise ValueError("unknown relation")
        safe_key(self.target)


@dataclass(frozen=True)
class Note:
    id: str
    kind: str
    author: str
    agent: str
    summary: str
    body: str
    sources: tuple[str, ...]
    spheres: tuple[str, ...] = ()
    conditions: tuple[str, ...] = ()
    derived_from: tuple[str, ...] = ()
    edges: tuple[Edge, ...] = ()
    version: int = 1

    def __post_init__(self):
        safe_key(self.id)
        if type(self.version) is not int or self.version != 1 or self.kind not in KINDS:
            raise ValueError("unsupported note version or kind")
        for value in (self.author, self.agent, self.summary, self.body):
            text(value)
        if count(self.body) > 250 or not self.sources:
            raise ValueError("body too long or missing sources")
        for group in (self.sources, self.spheres, self.conditions, self.derived_from):
            if type(group) is not tuple or len(set(group)) != len(group):
                raise ValueError("expected distinct values")
            for value in group:
                text(value)
        for key in self.derived_from:
            safe_key(key)
        if type(self.edges) is not tuple or len(set(self.edges)) != len(self.edges):
            raise ValueError("expected distinct edges")
        for edge in self.edges:
            if not isinstance(edge, Edge) or edge.target == self.id:
                raise ValueError("invalid edge")
            if edge.relation == "IMPROVES_ON" and not self.conditions:
                raise ValueError("conditional improvement needs applicability tags")
        if self.id in self.derived_from:
            raise ValueError("self lineage")

    @classmethod
    def from_dict(cls, data):
        if not isinstance(data, dict):
            raise ValueError("expected note object")
        fields = dict(data)
        for key in ("sources", "spheres", "conditions", "derived_from", "edges"):
            if key in fields:
                if not isinstance(fields[key], list):
                    raise ValueError(f"expected array for {key}")
                fields[key] = tuple(fields[key])
        try:
            fields["edges"] = tuple(Edge(**edge) for edge in fields.get("edges", ()))
            return cls(**fields)
        except TypeError as error:
            raise ValueError("malformed note") from error

    def markdown(self) -> str:
        fields = asdict(self)
        body = fields.pop("body")
        return "---\n" + encode(fields) + "\n---\n" + body

    @classmethod
    def parse(cls, raw: str):
        header, separator, body = raw.partition("\n---\n")
        if not header.startswith("---\n") or not separator:
            raise ValueError("missing front matter")
        fields = json.loads(header[4:], object_pairs_hook=unique)
        if not isinstance(fields, dict) or "body" in fields or "version" not in fields:
            raise ValueError("invalid front matter")
        return cls.from_dict(dict(fields, body=body))

    def digest(self) -> str:
        return hashlib.sha256(self.markdown().encode()).hexdigest()


def compress(key: str, turns: list[dict], author: str, agent: str) -> Note:
    """Extract the last structured resolution. Never infer verification from text."""
    chosen = None
    seen = set()
    for turn in turns:
        if not isinstance(turn, dict) or set(turn) != {"id", "role", "text", "conditions"}:
            raise ValueError("malformed turn")
        source = safe_key(turn["id"])
        if source in seen or turn["role"] not in {"failed", "context", "injected", "resolution"}:
            raise ValueError("invalid source or role")
        seen.add(source)
        text(turn["text"])
        if not isinstance(turn["conditions"], list):
            raise ValueError("expected conditions")
        for condition in turn["conditions"]:
            text(condition)
        if turn["role"] == "resolution":
            chosen = turn
        elif turn["role"] == "failed":
            # C1 fix: an explicit later failure invalidates any prior un-superseded resolution.
            chosen = None
    if chosen is None:
        raise ValueError("no explicit resolution")
    return Note(key, "Fix", author, agent, chosen["text"].splitlines()[0], chosen["text"],
                (chosen["id"],), conditions=tuple(chosen["conditions"]))
