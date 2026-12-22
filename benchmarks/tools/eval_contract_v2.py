"""B2 fix: Evaluation contract separating ingestion/retrieval errors from abstentions.

An exception or rejected ingestion NEVER counts as a correct isolate abstention.
Reports coverage, completed-case metrics, and conservative all-case scores.
All-invalid arms produce undefined (None) recall/boundary and coverage == 0.0.
"""
from __future__ import annotations

from typing import Callable


def evaluate_separating_errors(
    cases: list[dict],
    predict_fn: Callable[[dict], tuple[list[str], int]],
) -> dict:
    s_hit = s_done = s_err = s_tot = 0
    i_hit = i_done = i_err = i_tot = 0
    errors: list[dict] = []

    for c in cases:
        is_share = (c["kind"] == "share")
        if is_share:
            s_tot += 1
        else:
            i_tot += 1
        try:
            returned, _tokens = predict_fn(c)
        except Exception as exc:
            if is_share:
                s_err += 1
            else:
                i_err += 1
            errors.append({"id": c["id"], "kind": c["kind"], "error": f"{type(exc).__name__}: {exc}"})
            continue

        ret = set(returned)
        gold = set(c["acceptable"])
        if is_share:
            s_done += 1
            if ret & gold:
                s_hit += 1
        else:
            i_done += 1
            if not ret:
                i_hit += 1

    total = s_tot + i_tot
    completed = s_done + i_done
    return {
        "total": total,
        "completed": completed,
        "errored": s_err + i_err,
        "coverage": round(completed / total, 4) if total else None,
        "completed_share_recall": round(s_hit / s_done, 4) if s_done else None,
        "completed_boundary": round(i_hit / i_done, 4) if i_done else None,
        "conservative_share_recall": round(s_hit / s_tot, 4) if s_tot else None,
        "conservative_boundary": round(i_hit / i_tot, 4) if i_tot else None,
        "errors": errors,
    }
