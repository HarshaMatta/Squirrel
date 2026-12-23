"""Recheck the independent writer audit twice without editing the audit worktree."""
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

from tools.m0 import BASE, PINS, ROOT


def check():
    pins = json.loads(PINS.read_text())
    audit = pins["audit/writer-v11-01"]
    subprocess.run(["git", "diff", "--exit-code", pins[BASE], audit, "--", "memengine"],
                   cwd=ROOT, check=True)
    archive = subprocess.check_output(["git", "archive", audit], cwd=ROOT)
    for seed in (17, 83):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "source"
            with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
                tar.extractall(root, filter="data")
            folder = root / "audit/writer_v11"
            expected = {p: json.loads(p.read_text()) for p in folder.glob("results_*.json")}
            if len(expected) != 3:
                raise ValueError("Missing frozen results")
            for path in expected:
                path.unlink()  # Only the copies in this disposable archive.
            subprocess.run([sys.executable, str(folder / "evaluate.py")], check=True,
                           cwd=root, stdout=subprocess.DEVNULL, timeout=120,
                           env=dict(HOME=tmp, PATH=os.environ["PATH"], TMPDIR=tmp,
                                    PYTHONNOUSERSITE="1", PYTHONHASHSEED=str(seed)))
            for path, data in expected.items():
                if json.loads(path.read_text()) != data:
                    raise ValueError(f"Independent audit differs at {path.name}")
            print(f"Seed {seed} reproduced all three frozen reports")
    return expected[folder / "results_summary.json"]


if __name__ == "__main__":
    summary = check()
    print(json.dumps({"inputs": summary["freeze_verified"],
                      "counts": summary["v11"]["counts"]}, indent=2))
