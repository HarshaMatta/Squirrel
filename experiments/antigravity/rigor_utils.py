"""Shared statistical, hashing, and experiment-ledger utilities for Wave 3+.

Provides deterministic canonical hashing, Wilson 95% intervals (delegating to
`research.tokenizer.wilson95`), bootstrap confidence intervals, paired bootstrap
comparisons, and deduplicated JSONL experiment recording with strict NaN/Inf rejection.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import math
import random
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

from research.tokenizer import wilson95

_DEFAULT_WILSON_Z = 1.959964


def _validate_finite_floats(vals: Sequence[float], name: str = "vals") -> list[float]:
    clean: list[float] = []
    for i, x in enumerate(vals):
        if isinstance(x, bool) or not isinstance(x, (int, float)):
            raise ValueError(f"{name}[{i}] must be a finite real number, got {x!r}")
        fx = float(x)
        if not math.isfinite(fx):
            raise ValueError(f"{name}[{i}] must be finite (no NaN/Inf), got {x!r}")
        clean.append(fx)
    return clean


def _percentile(sorted_vals: list[float], q: float) -> float:
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    pos = q * (len(sorted_vals) - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return sorted_vals[lo]
    frac = pos - lo
    return sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac


def sha256_obj(obj: Any) -> str:
    """Return canonical JSON SHA-256 hex digest (rejecting NaN/Inf)."""
    canonical = json.dumps(
        obj,
        sort_keys=True,
        ensure_ascii=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def sha256_file(path: Path | str) -> str:
    """Return byte-exact SHA-256 hex digest of a file."""
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def wilson_ci(hits: int, total: int, z: float = _DEFAULT_WILSON_Z) -> dict[str, Any]:
    """Compute Wilson score CI, delegating default z=1.959964 to `research.tokenizer.wilson95`."""
    if isinstance(hits, bool) or isinstance(total, bool) or not isinstance(hits, int) or not isinstance(total, int):
        raise ValueError(f"hits and total must be integers, got hits={hits!r}, total={total!r}")
    if total <= 0:
        raise ValueError(f"total must be > 0, got {total}")
    if hits < 0 or hits > total:
        raise ValueError(f"hits must satisfy 0 <= hits <= total, got hits={hits}, total={total}")
    if isinstance(z, bool) or not isinstance(z, (int, float)) or not math.isfinite(float(z)) or float(z) <= 0.0:
        raise ValueError(f"z must be a finite positive number, got {z!r}")

    zf = float(z)
    if abs(zf - _DEFAULT_WILSON_Z) < 1e-12:
        ci_low, ci_high = wilson95(hits, total)
    else:
        p = hits / total
        d = 1.0 + zf * zf / total
        center = (p + zf * zf / (2.0 * total)) / d
        radius = zf * math.sqrt((p * (1.0 - p) + zf * zf / (4.0 * total)) / total) / d
        ci_low = round(max(0.0, center - radius), 4)
        ci_high = round(min(1.0, center + radius), 4)

    return {
        "hits": hits,
        "total": total,
        "rate": round(hits / total, 4),
        "ci_low": ci_low,
        "ci_high": ci_high,
    }


def mean_std_ci(vals: Sequence[float], n_boot: int = 1000, seed: int = 42) -> dict[str, Any]:
    """Compute mean, sample std (ddof=1), and 95% percentile bootstrap CI."""
    if isinstance(n_boot, bool) or not isinstance(n_boot, int) or n_boot <= 0:
        raise ValueError(f"n_boot must be a positive integer, got {n_boot!r}")
    clean = _validate_finite_floats(vals, name="vals")
    n = len(clean)
    if n == 0:
        return {
            "n": 0,
            "mean": None,
            "std": None,
            "ci95_low": None,
            "ci95_high": None,
        }
    if n == 1:
        v = clean[0]
        return {
            "n": 1,
            "mean": v,
            "std": 0.0,
            "ci95_low": v,
            "ci95_high": v,
        }

    mean = sum(clean) / n
    var = sum((x - mean) ** 2 for x in clean) / (n - 1)
    std = math.sqrt(var)

    rng = random.Random(seed)
    boot_means = sorted(sum(rng.choices(clean, k=n)) / n for _ in range(n_boot))
    return {
        "n": n,
        "mean": mean,
        "std": std,
        "ci95_low": _percentile(boot_means, 0.025),
        "ci95_high": _percentile(boot_means, 0.975),
    }


def paired_bootstrap_diff(
    a: Sequence[float],
    b: Sequence[float],
    n_boot: int = 1000,
    seed: int = 42,
) -> dict[str, Any]:
    """Compute paired mean delta (a - b), 95% bootstrap CI, and win/tie/loss counts."""
    if isinstance(n_boot, bool) or not isinstance(n_boot, int) or n_boot <= 0:
        raise ValueError(f"n_boot must be a positive integer, got {n_boot!r}")
    clean_a = _validate_finite_floats(a, name="a")
    clean_b = _validate_finite_floats(b, name="b")
    if len(clean_a) != len(clean_b):
        raise ValueError(f"Paired sequences must have equal length, got len(a)={len(clean_a)}, len(b)={len(clean_b)}")

    n = len(clean_a)
    if n == 0:
        return {
            "n": 0,
            "mean_diff": None,
            "ci95_low": None,
            "ci95_high": None,
            "wins": 0,
            "ties": 0,
            "losses": 0,
        }

    diffs = [ai - bi for ai, bi in zip(clean_a, clean_b)]
    for i, d in enumerate(diffs):
        if not math.isfinite(d):
            raise ValueError(f"Difference at index {i} overflowed to non-finite value {d!r}")

    wins = sum(1 for d in diffs if d > 0.0)
    ties = sum(1 for d in diffs if d == 0.0)
    losses = sum(1 for d in diffs if d < 0.0)

    stats = mean_std_ci(diffs, n_boot=n_boot, seed=seed)
    return {
        "n": n,
        "mean_diff": stats["mean"],
        "ci95_low": stats["ci95_low"],
        "ci95_high": stats["ci95_high"],
        "wins": wins,
        "ties": ties,
        "losses": losses,
    }


def record_experiment(
    exp_id: str,
    track: str,
    script: str,
    config: dict[str, Any],
    dataset_hashes: dict[str, str],
    metrics: dict[str, Any],
    summary: str,
    repro_cmd: str,
    out_path: Path | str | None = None,
    ledger_path: Path | str | None = None,
) -> dict[str, Any]:
    """Validate, optionally save, and optionally deduplicate-append an experiment record."""
    config_sha256 = sha256_obj(config)
    record: dict[str, Any] = {
        "exp_id": exp_id,
        "track": track,
        "script": script,
        "utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "config": config,
        "config_sha256": config_sha256,
        "dataset_hashes": dataset_hashes,
        "metrics": metrics,
        "summary": summary,
        "repro_cmd": repro_cmd,
    }

    # Validate strict JSON compliance (allow_nan=False) before any disk I/O.
    pretty_json = json.dumps(record, indent=2, ensure_ascii=True, allow_nan=False) + "\n"
    compact_json = json.dumps(record, separators=(",", ":"), ensure_ascii=True, allow_nan=False)

    if out_path is not None:
        out_p = Path(out_path)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(pretty_json, encoding="utf-8")

    dataset_hashes_sha256 = sha256_obj(dataset_hashes)
    if ledger_path is not None:
        ledger_p = Path(ledger_path)
        ledger_p.parent.mkdir(parents=True, exist_ok=True)
        # B5 fix: advisory flock + dedup on (exp_id, config_sha256, dataset_hashes_sha256) + fsync
        with ledger_p.open("a+", encoding="utf-8") as f:
            fcntl.flock(f.fileno(), fcntl.LOCK_EX)
            try:
                f.seek(0)
                raw = f.read()
                seen_keys: set[tuple[Any, Any, Any]] = set()
                needs_leading_newline = bool(raw and not raw.endswith("\n"))
                for line_no, line in enumerate(raw.splitlines(), start=1):
                    stripped = line.strip()
                    if not stripped:
                        continue
                    try:
                        row = json.loads(stripped)
                    except json.JSONDecodeError as exc:
                        raise ValueError(f"Invalid JSON on line {line_no} of {ledger_p}: {exc}") from exc
                    dh_sha = sha256_obj(row.get("dataset_hashes", {}))
                    seen_keys.add((row.get("exp_id"), row.get("config_sha256"), dh_sha))
                if (exp_id, config_sha256, dataset_hashes_sha256) not in seen_keys:
                    if needs_leading_newline:
                        f.write("\n")
                    f.write(compact_json + "\n")
                    f.flush()
                    os.fsync(f.fileno())
            finally:
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)

    return record
