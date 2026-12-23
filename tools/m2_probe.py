"""macOS end-to-end local transport check. No external clients or real data."""
import json
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

from memengine.notes import encode

CLIENT = """
import sys,json
from pathlib import Path
from memengine.v2.server import request
db = Path(sys.argv[2]) / "service.sqlite"
try:
    db.read_bytes()
except PermissionError:
    pass
else:
    raise RuntimeError("client could access private store")
for line in sys.stdin:
    print(json.dumps(request(sys.argv[1], **json.loads(line))), flush=True)
"""


@contextmanager
def pipe(command):
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as proc:
        def send(**args):
            if args:
                proc.stdin.write(encode(args)+"\n")
                proc.stdin.flush()
            line = proc.stdout.readline()
            if not line:
                raise RuntimeError("peer stopped")
            return json.loads(line)
        try:
            yield send
        finally:
            proc.stdin.close()
            proc.wait(timeout=10)
            if proc.returncode:
                raise RuntimeError("peer failed")


def check(value):
    if not value:
        raise RuntimeError("isolation probe failed")


def probe():
    with tempfile.TemporaryDirectory(dir="/private/tmp") as tmp:
        root = Path(tmp) / "private"
        path = Path(tmp) / "agent.sock"
        profile = f'(version 1)(allow default)(deny file-read* file-write* (subpath "{root}"))'
        client = ["sandbox-exec", "-p", profile, sys.executable, "-c", CLIENT, str(path), str(root)]
        with pipe([sys.executable, "-m", "memengine.v2.server", str(root), str(path)]) as owner:
            check(owner() == {"ready": True})
            check(path.stat().st_mode & 0o777 == 0o600)
            tokens = []
            for user, agent, permissions in [("ana", "writer", ["read", "submit"]),
                                              ("ben", "reviewer", ["read", "contribute"])]:
                args = dict(user=user, permissions=permissions, space="work", policy="team", task="demo")
                check(owner(operation="rights", **args) == {"result": None})
                tokens.append(owner(operation="delegate", agent=agent, **args)["result"])
            a, b = tokens
            with pipe(client) as writer, pipe(client) as reviewer:
                rev = writer(token=a, operation="submit", source="test", content="Legacy example",
                             key="start", parent=None)["result"]["revision"]
                check(reviewer(token=b, operation="inspect", source="test",
                               revision=rev)["result"]["content"] == "Legacy example")
                check(reviewer(token=b, operation="delete", source="test", version=1) == {"error":"denied"})
                check("result" in reviewer(token=b, operation="contribute", source="test",
                    revision=rev, assertion="Check encoding", key="finding", conditions=["legacy"]))
                query = dict(operation="retrieve", source="test", mode="strong")
                check(writer(token=a, **query)["result"]["claims"][0]["agent"] == "reviewer")
                lookup = dict(operation="search", query="encoding", strategy="fusion", budget=1000)
                context = reviewer(token=b, **lookup)["result"]
                check("check_conditions" in context["warnings"])
                follow = dict(operation="expand", session=context["session"], ref=context["items"][0]["ref"])
                check(writer(token=a, **follow) == {"error":"unavailable"})
                check(reviewer(token=b, **follow)["result"]["evidence"]["content"] == "Legacy example")
                follow["session"] = reviewer(token=b, **lookup)["result"]["session"]
                check(owner(operation="revoke", token=b) == {"result": None})
                check(reviewer(token=b, **follow) == {"error":"denied"})
                check(reviewer(token=b, **query) == {"error":"denied"})
                check(writer(token=a, **query)["result"]["revision"] == rev)
    print("PASS: two sandboxed local processes, write-back, two denied file reads, scoped expansion, revocation")


if __name__ == "__main__":
    probe()
