"""Offline grading of explicit composite retrieval predictions. No answering model."""
import argparse
import hashlib
import json
from pathlib import Path

from .runner import strings, decode

REQUIRE = {"require_all", "require_any", "require_ordered", "require_empty"}
OPTIONAL = {"forbid", "forbid_treating_as_positive"}
BASE = {"id", "type", "notes", "query", "rationale"}


def ids(values, known, *, nonempty=False):
    if (not strings(values) or len(values) != len(set(values))
            or (nonempty and not values) or not set(values) <= known):
        raise ValueError("invalid, duplicate or unknown note IDs")
    return set(values)


def validate_pack(data):
    if (not isinstance(data, dict) or data.get("status") != "DRAFT_UNAPPROVED"
            or data.get("benchmark_id") != "squirel-tier6-composite-v1"
            or not isinstance(data.get("cases"), list) or not data["cases"]):
        raise ValueError("expected composite v1 draft")
    cases = {}
    for case in data["cases"]:
        if (not isinstance(case, dict) or not BASE <= case.keys()
                or set(case) - BASE - REQUIRE - OPTIONAL or len(REQUIRE & case.keys()) != 1
                or not strings([case[k] for k in BASE - {"notes"}])
                or case["id"] in cases or not isinstance(case["notes"], list) or not case["notes"]):
            raise ValueError("invalid composite case or unsupported grading rule")
        known = set()
        for note in case["notes"]:
            if (not isinstance(note, dict) or not strings([note.get("id"), note.get("text")])
                    or note["id"] in known):
                raise ValueError("invalid composite note")
            known.add(note["id"])
        for key in (REQUIRE | OPTIONAL) & case.keys():
            if key == "require_empty":
                if case[key] is not True:
                    raise ValueError("expected explicit abstention")
            else:
                ids(case[key], known, nonempty=True)
        forbidden = set(case.get("forbid", []))
        if ((set(case.get("require_all", [])) | set(case.get("require_ordered", []))) & forbidden
                or ("require_any" in case and set(case["require_any"]) <= forbidden)):
            raise ValueError("unreachable requirements")
        cases[case["id"]] = case
    return cases


def grade(data, predictions):
    cases = validate_pack(data)
    if not isinstance(predictions, dict) or predictions.keys() != cases.keys():
        raise ValueError("predictions must cover exactly the listed cases")
    rows = []
    for key, case in cases.items():
        response = predictions[key]
        if (not isinstance(response, dict) or "returned" not in response
                or set(response) - {"returned", "positive"}):
            raise ValueError("invalid prediction")
        order = response["returned"]
        returned = ids(order, {n["id"] for n in case["notes"]})
        positive = ids(response.get("positive", []), returned)
        reasons = []
        if case.get("require_empty") and returned:
            reasons.append("failed abstention")
        if not set(case.get("require_all", [])) <= returned:
            reasons.append("missing required evidence")
        if "require_any" in case and not set(case["require_any"]) & returned:
            reasons.append("no acceptable alternative")
        if "require_ordered" in case:
            required = case["require_ordered"]
            if [i for i in order if i in required] != required:
                reasons.append("missing or misordered evidence")
        if set(case.get("forbid", [])) & returned:
            reasons.append("forbidden note")
        restricted = set(case.get("forbid_treating_as_positive", []))
        if restricted & returned and "positive" not in response:
            raise ValueError("explicit polarity required for restricted evidence")
        if restricted & positive:
            reasons.append("misapplied evidence")
        rows.append(dict(id=key, kind=case["type"], passed=not reasons, reasons=reasons))
    return dict(approved=False, passed=sum(r["passed"] for r in rows), n=len(rows), cases=rows)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("pack", type=Path)
    cli.add_argument("--predictions", type=Path)
    args = cli.parse_args()
    raw = args.pack.read_bytes()
    data = decode(raw)
    output = dict(pack_sha256=hashlib.sha256(raw).hexdigest(), validated=len(validate_pack(data)))
    if args.predictions:
        raw = args.predictions.read_bytes()
        output.update(predictions_sha256=hashlib.sha256(raw).hexdigest(), **grade(data, decode(raw)))
    print(json.dumps(output, indent=2))
