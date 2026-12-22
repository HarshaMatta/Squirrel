"""Pinned deterministic offline tokenizer for Nightshift 03 experiments.

`tiktoken` is not installed in this environment. Rather than silently guessing,
this module defines an explicit, versioned, deterministic regex subword proxy
(`squirel_offline_tok_v1`) that separates words, numbers, punctuation, and
splits long camelCase/snake_case/alphanumeric runs into ~4-char chunks to
approximate BPE token counts without over- or under-counting code identifiers.

Always label counts produced by this module with `TOKENIZER_ID`.
"""
from __future__ import annotations

import hashlib
import math
import re

TOKENIZER_ID = "squirel_offline_tok_v1"
_TOKEN_RE = re.compile(r"[A-Za-z]+|[0-9]+|[^\sA-Za-z0-9]|\s+")


def tokenize(text: str) -> list[str]:
    tokens: list[str] = []
    for piece in _TOKEN_RE.findall(text):
        if piece.isspace():
            continue
        if len(piece) <= 6 or not piece.isalpha():
            # Split very long non-space numbers/symbols softly
            if piece.isdigit() and len(piece) > 3:
                tokens.extend(piece[i : i + 3] for i in range(0, len(piece), 3))
            else:
                tokens.append(piece)
        else:
            # Approximate BPE splitting on long alpha words (~5 chars/piece)
            chunk = 5
            tokens.extend(piece[i : i + chunk] for i in range(0, len(piece), chunk))
    return tokens


def count_tokens(text: str) -> int:
    return len(tokenize(text))


def count_serialized_note(note_id: str, spheres: tuple[str, ...] | list[str], text: str) -> int:
    """Count full serialized payload including headers/metadata delimiters."""
    header = f"[{note_id} | spheres={','.join(spheres)}]\n"
    return count_tokens(header + text)


def tokenizer_fingerprint() -> str:
    sample = "utf-8-sig OPENBLAS_NUM_THREADS=1 Idempotency-Key 2026-12-22T05:00:00Z"
    return hashlib.sha256(f"{TOKENIZER_ID}:{tokenize(sample)}".encode("utf-8")).hexdigest()[:12]


def wilson95(hits: int, n: int) -> tuple[float, float]:
    if n <= 0:
        return (0.0, 1.0)
    z = 1.959964
    p = hits / n
    d = 1 + z * z / n
    center = (p + z * z / (2 * n)) / d
    radius = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n) / d
    return (round(max(0.0, center - radius), 4), round(min(1.0, center + radius), 4))


def one_sided_lower95_zero_fail(n: int) -> float:
    return 0.05 ** (1.0 / n) if n > 0 else 0.0
