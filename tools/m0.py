"""Replay pinned local Squirrel controls twice, isolated from working files."""
import argparse
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PINS = ROOT / "docs/m0/revisions.json"
BASE = "feat/memory-intelligence-v1.1"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def trace_digest(path, expected):
    # Aggregate scores can hide a regression cancelled by a rescue.
    h = hashlib.sha256()
    seen = set()
    with path.open() as stream:
        for line in stream:
            row = json.loads(line)
            key = tuple(row[k] for k in ("arm", "cap", "trial", "task"))
            if key in seen:
                raise ValueError(f"Duplicate trial {key}")
            seen.add(key)
            for metric in ("ms", "cold_ms", "warm_ms"):
                row.pop(metric, None)
            h.update(json.dumps(row, sort_keys=True, allow_nan=False).encode() + b"\n")
    if not seen or len(seen) != expected:
        raise ValueError("Incomplete trace")
    return h.hexdigest()


def replay(commit, log, seed):
    log.mkdir()
    with tempfile.TemporaryDirectory(prefix="squirrel-m0-") as tmp:
        root = Path(tmp) / "source"
        root.mkdir()
        archive = root / "source.tar"
        subprocess.run(["git", "archive", "--format=tar", "-o", archive, commit],
                       cwd=ROOT, check=True)
        with tarfile.open(archive) as tar:
            tar.extractall(root, filter="data")
        env = dict(PATH=os.environ["PATH"], HOME=tmp, TMPDIR=tmp,
                   PYTHONHASHSEED=str(seed), PYTHONNOUSERSITE="1", LC_ALL="C")
        scores = {"inputs": {
            str(p.relative_to(root)): digest(p)
            for folder in ["eval/dev_v1", "eval/fixtures"]
            for p in sorted((root / folder).rglob("*")) if p.is_file()
        }}

        def run(name, *args):
            command = [sys.executable, "-m", *args]
            result = subprocess.run(command, cwd=root, env=env, capture_output=True,
                                    text=True, timeout=300)
            (log / (name + ".log")).write_text(result.stdout + result.stderr)
            if result.returncode:
                raise RuntimeError(f"{command} failed, see {log}/{name}.log")
            return result.stdout, result.stderr

        _, suite = run("tests", "unittest", "-v")
        passed = sorted(re.findall(r"^(.+?) \.\.\. ok$", suite, re.M))
        count = int(re.findall(r"Ran (\d+) tests?", suite)[-1])
        if not count or len(passed) != count:
            raise ValueError(f"Unaccounted tests in {log}/tests.log")
        scores["tests"] = count
        scores["test_ids_sha256"] = hashlib.sha256("\n".join(passed).encode()).hexdigest()
        smoke = json.loads(run("smoke", "eval.runner", "--backend", "no_mem",
                               "--tier", "1", "--mode", "fast")[0])
        rows = (root / "results/experiments.jsonl").read_text().splitlines()
        if len(rows) != 1 or json.loads(rows[0]) != smoke:
            raise ValueError("Smoke scoreboard mismatch")
        scores["smoke"] = {k: [smoke[k]["hits"], smoke[k]["n"]]
                           for k in ("share_recall", "boundary_preservation")}
        if (root / "eval/handoff.py").exists():
            scores["handoff"] = json.loads(run("handoff", "eval.handoff")[0])
        if (root / "eval/intelligence_run.py").exists():
            demo = json.loads(run("demo", "eval.intelligence_demo")[0])
            scores["demo"] = [x["passed"] for x in
                              [demo["before"], *demo["checks"], demo["fallback"]]]
            run("dev", "eval.intelligence_run", "--suite", "dev", "--offline",
                "--out", str(log / "dev"))
            report = json.loads((log / "dev/score.json").read_text())
            scores["dev"] = {arm: {k: v for k, v in counts.items() if not k.endswith("_ms")
                                   and k != "ms"} for arm, counts in report["totals"].items()}
            count = sum(arm["total"] for arm in report["totals"].values())
            scores["trace_sha256"] = trace_digest(log / "dev/traces.jsonl", count)
        (log / "scores.json").write_text(json.dumps(scores, sort_keys=True, indent=2) + "\n")
        return scores


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New directory for logs and scores")
    out = parser.parse_args().output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    pins = json.loads(PINS.read_text())
    report = dict(pins=pins, runner_sha256=digest(Path(__file__)), python=sys.version,
                  platform=platform.platform(), cpus=os.cpu_count(), dependencies=[],
                  seeds=[17, 83], results={})
    for name in ("main", "build/harness", BASE):
        print("Replaying", name, flush=True)
        runs = [replay(pins[name], out / f"{pins[name][:7]}-{seed}", seed)
                for seed in report["seeds"]]
        if runs[0] != runs[1]:
            raise ValueError(f"{name} replay differs, inspect both scores.json files")
        report["results"][name] = runs[0]
    (out / "manifest.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
