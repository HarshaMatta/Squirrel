"""Offline UTF-8 source adapters. All spans use original, half-open byte offsets."""
import ast
import difflib
import json
import re
from dataclasses import dataclass

from ..notes import encode, safe_key, text, unique
from ..writer import analyze
from .records import digest


@dataclass(frozen=True)
class Span:
    start: int
    end: int
    locator: str
    label: str = ""


@dataclass(frozen=True)
class Plan:
    spans: tuple[Span, ...]
    diagnostics: tuple[str, ...] = ()


def lines(content):
    offset = 0
    for number, line in enumerate(content.splitlines(keepends=True), 1):
        yield number, offset, line
        offset += len(line.encode())


def partitions(content, boundaries):
    size = len(content.encode())
    points = sorted({0, size, *boundaries})
    return tuple(Span(lo, hi, f"bytes:{lo}-{hi}") for lo, hi in zip(points, points[1:]))


def windows(content, width=256, overlap=0):
    if not 0 <= overlap < width:
        raise ValueError("invalid overlap")
    spans = []
    start = 0
    for pos in range(0, len(content), width - overlap):
        chunk = content[pos:pos+width]
        end = start + len(chunk.encode())
        spans.append(Span(start, end, f"bytes:{start}-{end}"))
        if pos + width >= len(content):
            break
        start += len(chunk[:width-overlap].encode())
    return tuple(spans)


def headings(content):
    fence = None
    offsets = []
    for _, offset, line in lines(content):
        mark = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)", line)
        if mark:
            run = mark[1]
            if fence is None:
                fence = run
            elif run.startswith(fence) and not mark[2].strip():
                fence = None
        elif fence is None and re.match(r"^ {0,3}#{1,6}(?:\s|$)", line):
            offsets.append(offset)
    return partitions(content, offsets)


def repository(content, strategy, meta, previous):
    if set(meta) != {"path", "commit"} or not re.fullmatch("[0-9a-f]{40}|[0-9a-f]{64}", text(meta["commit"])):
        raise ValueError("expected Git path and full commit")
    path = text(meta["path"])
    if any(p in ("", ".", "..") for p in path.split("/")):
        raise ValueError("invalid path")
    source_lines = list(lines(content))
    offsets = [offset for _, offset, _ in source_lines] + [len(content.encode())]
    warnings = []
    boundaries = offsets[::40]
    if strategy == "syntax" and path.endswith(".py"):
        try:
            nodes = ast.parse(content).body
            boundaries = [offsets[min([n.lineno, *(d.lineno for d in n.decorator_list)])-1]
                          for n in nodes if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))]
        except (SyntaxError, ValueError, RecursionError):
            warnings.append("syntax unavailable, used line ranges")
    elif strategy == "changes" and previous is not None:
        old = previous.splitlines(keepends=True)
        new = [line for _, _, line in source_lines]
        matcher = difflib.SequenceMatcher(None, old, new)
        boundaries = [offsets[i] for tag, _, _, a, b in matcher.get_opcodes()
                      if tag != "equal" for i in (a, b)]
    elif strategy != "lines":
        warnings.append("no syntax or parent, used line ranges")
    index = {v: i for i, v in enumerate(offsets)}
    spans = tuple(Span(s.start, s.end, f'{meta["commit"]}:{path}#L{index[s.start]+1}-L{index[s.end]}')
                  for s in partitions(content, boundaries))
    return Plan(spans, tuple(warnings))


def events(content, kind, strategy):
    spans, records, topics = [], [], []
    for _, start, line in lines(content):
        item = json.loads(line, object_pairs_hook=unique)
        if type(item) is not dict:
            raise ValueError("expected object per line")
        text(item.get("text"))
        if kind == "conversation":
            number = item.get("turn")
            if type(number) is not int or number < 0 or (records and number <= records[-1]["turn"]):
                raise ValueError("turns must increase")
            if item.get("role") not in ("assistant", "user", "tool", "engineer"):
                raise ValueError("invalid role")
            text(item.get("speaker"))
            topics.append(safe_key(item.pop("topic", "default")))
            if set(item) - {"turn", "role", "speaker", "text", "evidence", "decision"}:
                raise ValueError("unknown turn field")
            locator = f"turn:{number}"
            label = "turn"
        else:
            if set(item) - {"id", "type", "text", "exit_code", "decision"}:
                raise ValueError("unknown activity field")
            locator = "event:" + safe_key(item.get("id"))
            label = item.get("type")
            if label not in ("decision", "attempt", "failure", "test", "next"):
                raise ValueError("invalid activity")
            if label == "test":
                if type(item.get("exit_code")) is not int:
                    raise ValueError("test requires observed exit code")
                label = "reported_failure" if item["exit_code"] else "reported_pass"
            elif "exit_code" in item:
                raise ValueError("unexpected result")
        if "decision" in item:
            if (kind == "activity" and label != "decision") or (
                    kind == "conversation" and item["role"] != "user"):
                raise ValueError("invalid decision origin")
            safe_key(item.pop("decision"))
        records.append(item)
        spans.append(Span(start, start+len(line.encode()), locator, label))
    if len({s.locator for s in spans}) != len(spans):
        raise ValueError("duplicate event")
    if strategy == "topics":
        return Plan(partitions(content, [s.start for i, s in enumerate(spans)
                                         if i and topics[i] != topics[i-1]]))
    if strategy == "proposals":
        proposals = analyze(records, "private")
        return Plan(tuple(spans), (f"{len(proposals)} experimental proposals, none published",))
    return Plan(tuple(spans))


STRATEGIES = {
    "text": ("whole",),
    "repository": ("syntax", "lines", "changes"),
    "document": ("headings", "fixed", "overlap"),
    "conversation": ("turns", "topics", "proposals"),
    "activity": ("events",),
    "ranges": ("explicit",),
}


def settings(kind, strategy, metadata):
    if type(kind) is not str or kind not in STRATEGIES or type(metadata) is not dict:
        raise ValueError("unsupported source")
    if strategy is None:
        strategy = STRATEGIES[kind][0]
    if strategy not in STRATEGIES[kind] or (kind not in ("repository", "ranges") and metadata):
        raise ValueError("unsupported strategy or metadata")
    text(encode(metadata))
    return strategy


def plan(content, kind, strategy=None, metadata=None, previous=None):
    meta = {} if metadata is None else metadata
    strategy = settings(kind, strategy, meta)
    raw = text(content).encode()
    if kind == "repository":
        result = repository(content, strategy, meta, previous)
    elif kind in ("conversation", "activity"):
        result = events(content, kind, strategy)
    elif kind == "ranges":
        if set(meta) != {"ranges"} or type(meta["ranges"]) is not list:
            raise ValueError("expected ordered range descriptors")
        parts = []
        for item in meta["ranges"]:
            if type(item) is not dict or set(item) != {"start", "end", "locator"}:
                raise ValueError("invalid range descriptor")
            parts.append(Span(item["start"], item["end"], text(item["locator"])))
        result = Plan(tuple(parts))
    elif strategy == "headings":
        result = Plan(headings(content))
    elif strategy in ("fixed", "overlap"):
        result = Plan(windows(content, overlap=48 if strategy == "overlap" else 0))
    else:
        result = Plan((Span(0, len(raw), "whole"),))
    if not 0 < len(result.spans) <= 2048:
        raise ValueError("invalid chunk count")
    for part in result.spans:
        if (type(part.start) is not int or type(part.end) is not int
                or not 0 <= part.start < part.end <= len(raw)):
            raise ValueError("invalid range")
        raw[part.start:part.end].decode()
        text(part.locator)
    if len(set(result.spans)) != len(result.spans):
        raise ValueError("duplicate spans")
    return result


_ID_ALPHA = str.maketrans("0123456789abcdef", "abcdefghijklmnop")


def chunk_id(revision, strategy, part):
    return digest(encode([revision, strategy, part.start, part.end, part.locator]).encode()).translate(_ID_ALPHA)
