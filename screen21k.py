"""Frozen offline 5-arm selector comparison for Sprint 21k. No network or reader inference."""
import importlib.util
import json
import os
import platform
import random
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
S21J = ROOT.parent / "sprint21j"
S21I = ROOT.parent / "sprint21i"
OUT = ROOT.parent / "sprint21k-private"
GOALS = ROOT.parent.parent / "Squirrel_Goals_v1"

sys.path.insert(0, str(ROOT))
sys.path.append(str(S21I))
from pilot import prepare, heads, history, load, sha, fingerprint, Counter, message, require
from recover import recover
from context21j import context
from sentence21k import context_sentence

SEED = 21031
PRIOR_J = GOALS / "evidence/sprint21j.json"
PIN_J = "52a89985de251bf827f9fa65f34bea29edd6740de70f234acdf1d10ceb3990ba"
PRIOR_I = GOALS / "evidence/sprint21i.json"
PIN_I = "6782ed2aba289b89ab617392352f771f91a067b76ec4f6c31ef055824298e206"
ARMS = ["initial", "exact", "punctuation", "context", "context_sentence"]
COHORTS = ["fresh21k", "fresh21j", "earlier", "natural21j", "replay"]


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def check_natural_missing(c: dict) -> None:
    missing = set(c["gold"]) - set(c["baseline"])
    require(len(missing) == 1 and len(c["gold"]) == 2 and len(c["baseline"]) == 8)
    text = c["heads"][next(iter(missing))]
    norm = lambda s: " ".join(re.findall(r"[a-z0-9]+", s.casefold()))
    require(":" not in text and "=" not in text and "_" not in text)
    norm_text = norm(text)
    for f in c["fields"]:
        require(norm(f) not in norm_text)
        require(f not in text)
    require(not re.search(r"\b(?:int|str)\b", text))


def select(arm: str, q: str, fields: dict, current: dict, base: list, *, diagnostics: dict | None = None):
    if arm == "initial":
        return base.copy()
    if arm == "punctuation":
        current = {k: re.sub(r"(?<=\w):(?=\s)", "=", t) for k, t in current.items()}
        return recover(q, fields.copy(), current.copy(), base.copy())
    if arm == "exact":
        return recover(q, fields.copy(), current.copy(), base.copy())
    if arm == "context":
        return context(q, fields.copy(), current.copy(), base.copy())
    if arm == "context_sentence":
        return context_sentence(q, fields.copy(), current.copy(), base.copy(), diagnostics=diagnostics)
    raise ValueError(f"Unknown arm: {arm}")


def fixtures():
    require(sha(PRIOR_I) == PIN_I)
    prev_i = load(PRIOR_I)
    require(sha(S21I / "pilot.py") == prev_i["replay_driver_hash"])
    require(all(sha(S21I / k) == v for k, v in prev_i["source_hashes"].items() if k != "pilot.py"))
    require(sha(ROOT / "recover.py") == prev_i["source_hashes"]["recover.py"])
    priv_i = S21I.parent / "sprint21i-private"
    require(sha(priv_i / "closed.json") == prev_i["close_digest"])
    require(all(sha(priv_i / k) == v for k, v in prev_i["closed"].items()))

    require(sha(PRIOR_J) == PIN_J)
    prev_j = load(PRIOR_J)
    require(sha(S21J.parent / "sprint21j-incomplete-private/freeze.json") == prev_j["interrupted_manifest_hash"])
    priv_j = S21J.parent / "sprint21j-private"
    require(sha(priv_j / "closed.json") == prev_j["primary"]["close_digest"])
    require(all(sha(priv_j / k) == v for k, v in prev_j["primary"]["closed"].items()))
    require(sha(priv_j / "natural.closed.json") == prev_j["supplement"]["digest"])
    require(all(sha(priv_j / k) == v for k, v in prev_j["supplement"]["closed"].items()))
    for k, v in prev_j["primary"]["manifest"]["hashes"].items():
        require(sha(S21J / k) == v)
    require(sha(ROOT / "context21j.py") == prev_j["primary"]["manifest"]["hashes"]["context21j.py"])
    for k, v in prev_j["supplement"]["manifest"]["files"].items():
        require(sha(S21J / k) == v)

    saved = load(priv_i / "plan.json")["plans"]
    cases, plans, _ = prepare()
    replay_rows = []
    for i, ((c, _), p) in enumerate(zip(cases, plans, strict=True)):
        require(all(p[k] == saved[i][k] for k in ("before", "after")))
        replay_rows.append(
            dict(
                c,
                heads=heads(history(c)),
                baseline=p["before"]["ids"],
                kind=c["family"],
                family=c["family"],
                expected_ids=p["after"]["ids"],
            )
        )

    mod_challenge = _load_module("challenge_21i", S21I / "draft/challenge.py")
    mod_fresh_j = _load_module("fresh_21j", S21J / "draft/fresh.py")
    mod_natural_j = _load_module("natural_21j", S21J / "draft/natural.py")
    mod_fresh_k = _load_module("fresh_21k", ROOT / "draft/fresh21k.py")

    earlier = mod_challenge.cases()
    require(fingerprint(earlier) == prev_i["challenge_digest"])
    fresh_j = mod_fresh_j.cases()
    natural_j = mod_natural_j.cases()
    require(fingerprint(natural_j) == prev_j["supplement"]["manifest"]["fixtures"])
    fresh_k = mod_fresh_k.cases()
    require(len(fresh_k) == 24)
    for c in fresh_k:
        if c["kind"] == "natural":
            check_natural_missing(c)

    return dict(
        fresh21k=fresh_k,
        fresh21j=fresh_j,
        earlier=earlier,
        natural21j=natural_j,
        replay=replay_rows,
    )


def measure(c: dict, counter: Counter, rng: random.Random, idx: int = 0) -> dict:
    names = list(c["heads"])
    rng.shuffle(names)
    alias = {k: f"R{i}" for i, k in enumerate(names)}
    current = {alias[k]: v for k, v in c["heads"].items()}
    base = [alias[k] for k in c["baseline"]]
    q, fields = c["question"], c["fields"]
    results = {}
    for arm in rng.sample(ARMS, len(ARMS)):
        diag = {} if arm == "context_sentence" else None
        start = time.perf_counter_ns()
        ids = select(arm, q, fields, current, base, diagnostics=diag)
        elapsed = time.perf_counter_ns() - start
        require(
            ids[: min(3, len(base))] == base[:3]
            and len(set(ids)) == len(ids) <= 8
            and set(ids) <= current.keys()
            and len(set(ids) - set(base)) <= 2
        )
        msg = message(q, fields, "A_hybrid", [(k, current[k]) for k in ids], counter)
        require(msg["tokens"] <= 1536 and msg["ids"] == ids)
        require(
            not any(
                x.casefold() in msg["prompt"].casefold()
                for x in c.get("canaries", []) + c.get("stale", [])
            )
        )
        if arm == "exact" and "expected_ids" in c:
            require(ids == [alias[k] for k in c["expected_ids"]])
        entry = dict(ids=ids, ns=elapsed, tokens=msg["tokens"], evidence=msg["evidence_tokens"])
        if diag is not None:
            entry["diag"] = diag
        results[arm] = entry
    return dict(
        kind=c["kind"],
        family=c.get("family", f"{c['kind']}_{idx}"),
        gold=[alias[k] for k in c["gold"]],
        arms=results,
    )


def write(name: str, obj) -> None:
    with (OUT / name).open("x") as f:
        json.dump(obj, f, sort_keys=True)


def hashes() -> dict[str, str]:
    files = (
        "screen21k.py",
        "aggregate21k.py",
        "recover.py",
        "context21j.py",
        "sentence21k.py",
        "draft/fresh21k.py",
    )
    return {k: sha(ROOT / k) for k in files}


def main():
    os.umask(0o077)
    require(
        not OUT.is_symlink()
        and OUT.stat().st_mode & 0o777 == 0o700
        and OUT.stat().st_uid == os.getuid()
    )
    sources = hashes()
    suites = fixtures()
    rng = random.Random(SEED)
    counter = Counter()
    write(
        "freeze.json",
        dict(
            hashes=sources,
            fixtures=fingerprint(suites),
            prior_j=PIN_J,
            prior_i=PIN_I,
            platform=platform.platform(),
            python=platform.python_version(),
            seed=SEED,
        ),
    )
    rows = {
        key: [measure(c, counter, rng, idx=i) for i, c in enumerate(cases)]
        for key, cases in suites.items()
    }
    require(sources == hashes())
    write("rows.json", rows)
    write("closed.json", {k: sha(OUT / k) for k in ("freeze.json", "rows.json")})


if __name__ == "__main__":
    main()
