"""Two-process synthetic replay. Reader only receives a task and a vault."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from memengine.proposals import publish_batch
from memengine.vault import Vault

from .intelligence_cases import answer, load
from .intelligence_review import REV, issue, review
from .intelligence_run import write


def demo():
    history = load("history")[1]
    tasks = load("tasks")[6:12]
    keys = load("keys")[6:12]
    with tempfile.TemporaryDirectory() as root:
        vault = Vault(Path(root))
        notes, decisions = write(history, "reviewed")
        plan, accepted = review(history, notes, True)
        publish_batch(vault, plan, apply=True)
        replay = publish_batch(vault, plan, apply=True)

        def ask(index, expected):
            task = tasks[index]
            raw = subprocess.check_output(
                [sys.executable, "-m", "memengine", "--vault", root, "pull",
                 task["query"], "--revision", REV,
                 *[arg for tag in task["conditions"] for arg in ("--condition", tag)]])
            result = json.loads(raw)
            got = answer(task["query"], result["context"])
            cards = result["cards"]
            sources = [vault.read(c["id"]).sources for c in cards]
            return dict(task=task, context=result["context"], sources=sources,
                        passed=got["value"] == expected and len(cards) == int(expected != "default"),
                        answer=got, inactive=result["inactive"], scores=result["scores"],
                        reason="matched" if cards else "no verified in-scope lexical hit")

        before = ask(0, "default")
        issue(vault, accepted)
        checks = [ask(i, keys[i]["value"]) for i in (0, 1, 2, 5)]
        improvement = accepted[-1]
        # A changed downstream simulator only supports the original material.
        code = int(improvement.body.split()[-1] != keys[0]["value"])
        vault.receipt(improvement.id, REV, "legacy material compatibility", code,
                      expected_digest=improvement.digest())
        after = ask(2, keys[0]["value"])
        return dict(history=history, decisions=decisions, replay_writes=replay,
                    before=before, checks=checks, failed_check=code, fallback=after)


if __name__ == "__main__":
    report = demo()
    print(json.dumps(report, indent=2))
    if not all(x["passed"] for x in [report["before"], *report["checks"], report["fallback"]]):
        raise SystemExit(1)
