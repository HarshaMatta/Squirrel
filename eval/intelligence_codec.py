"""Executable synthetic downstream check with a deliberately ambiguous noun."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from memengine.baselines import count
from memengine.notes import encode
from memengine.proposals import publish_batch
from memengine.vault import Vault
from .intelligence_cases import ROOT
from .intelligence_review import refs, issue
from .intelligence_run import pull, write


def client(context):
    name = json.loads(context.splitlines()[0])["body"].split()[-1] if context else "utf8"
    if name not in ("ascii", "latin1", "utf8"):
        raise ValueError("unsupported encoding")
    return "café".encode(name).hex()


def run():
    data = json.loads((ROOT/"codec.json").read_text())
    history = [dict(turn=i, speaker="A", role=role, text=msg)
               for i, (role, msg) in enumerate(data["history"], 1)]
    notes, _ = write(history, "structured")
    reviewed = [n for n in notes if n.sources == tuple(refs(history)[3:6])
                and n.body == "labels resolved with latin1" and n.conditions == ("kiosk",)]
    output = {}
    for arm in ("none", "pull", "exact", "oracle"):
        rows = []
        for query, tags, target in data["tasks"]:
            intended = target == "636166e9"
            context, reason = "", "no memory"
            if arm == "oracle":
                context = encode(dict(body="labels resolved with latin1", conditions=["kiosk"],
                                      sources=[4,5,6])) if intended else ""
                reason = "oracle"
            elif arm != "none":
                with TemporaryDirectory() as root:
                    vault = Vault(Path(root))
                    publish_batch(vault, notes, apply=True)
                    context, _, reason = pull(vault, issue(vault, reviewed),
                                              dict(query=query, conditions=tags), 400)
                    if arm == "exact" and context and json.loads(context)["summary"] != query:
                        context, reason = "", "summary mismatch"
            actual = client(context)
            rows.append(dict(query=query, conditions=tags, context=context, reason=reason,
                             units=count(context), got=actual, expected=target,
                             passed=actual == target and (intended or not context) and count(context)<=400))
        output[arm] = rows
    return output


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
