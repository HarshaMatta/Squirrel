"""Strict JSON parsing for the product CLI metadata argument."""

import json

from .notes import encode, unique


def _reject_constant(_constant: str) -> None:
    raise ValueError("metadata numbers must be finite")


def parse_metadata(raw: str, limit: int) -> dict:
    """Parse a JSON object within the input and canonical UTF-8 byte limits."""
    try:
        if len(raw.encode("utf-8")) > limit:
            raise ValueError(f"metadata exceeds {limit} bytes")
        metadata = json.loads(raw, object_pairs_hook=unique, parse_constant=_reject_constant)
        if not isinstance(metadata, dict):
            raise ValueError("metadata must be a JSON object")
        if len(encode(metadata).encode("utf-8")) > limit:
            raise ValueError(f"canonical metadata exceeds {limit} bytes")
    except UnicodeEncodeError:
        raise ValueError("metadata must be valid UTF-8") from None
    except RecursionError:
        raise ValueError("metadata is too deeply nested") from None
    return metadata
