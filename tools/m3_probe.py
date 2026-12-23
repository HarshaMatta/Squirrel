"""Run all M3 client loaders against a disposable local service on macOS."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from memengine.v2.server import request
from memengine.v2.sources import transcript
from tools.m2_probe import check, pipe


def main():
    with tempfile.TemporaryDirectory(dir="/private/tmp") as tmp:
        folder = Path(tmp)
        root, socket = folder / "private", folder / "agent.sock"
        repo = folder / "repository"
        repo.mkdir()
        originals = {
            "document": "# Venue\r\nCafé downstairs.\r\n# Limit\r\n80 people.",
            "conversation": transcript([dict(turn=1, speaker="editor", role="user",
                                              text="Private detail.", decision="delay")]),
            "activity": transcript([dict(id="a1", type="failure", text="Build failed")]),
            "repository": "def price():\n    return 5\n",
        }
        for kind, content in originals.items():
            path = repo / "price.py" if kind == "repository" else folder / kind
            path.write_bytes(content.encode())
        for command in [["init", "-q"], ["add", "price.py"], ["commit", "-qm", "example"]]:
            subprocess.run(["git", "-C", repo, "-c", "user.name=Demo", "-c",
                            "user.email=demo@example.invalid", "-c", "commit.gpgsign=false",
                            "-c", "core.hooksPath=/dev/null", *command], check=True)
        (repo / "price.py").write_text("def price():\n    return 6\n")
        subprocess.run(["git", "-C", repo, "-c", "user.name=Demo", "-c",
                        "user.email=demo@example.invalid", "-c", "commit.gpgsign=false",
                        "-c", "core.hooksPath=/dev/null", "commit", "-qam", "change"], check=True)
        originals["repository"] = (repo / "price.py").read_text()
        profile = f'(version 1)(allow default)(deny file-read* file-write* (subpath "{root}"))'
        with pipe([sys.executable, "-m", "memengine.v2.server", str(root), str(socket)]) as owner:
            check(owner()["ready"])
            scope = dict(user="ada", space="demo", task="sample", policy="team", permissions=["read","submit"])
            check(owner(operation="rights", **scope)=={"result":None})
            token = owner(operation="delegate", agent="a", **scope)["result"]
            other = owner(operation="delegate", agent="b", **scope)["result"]
            check(owner(operation="disclosure_rule", token=token, source="conversation",
                        code="delay", assertion="Launch postponed.")=={"result":None})
            for kind, content in originals.items():
                args = ["price.py","--repo",str(repo),"--history","2"] if kind=="repository" else [str(folder / kind)]
                command = ["sandbox-exec", "-p", profile, sys.executable, "-m", "tools.m3_ingest",
                           str(socket), kind, kind, *args]
                outputs = [[json.loads(line) for line in subprocess.check_output(command, input=(token+"\n").encode()).splitlines()]
                           for _ in range(2)]
                check(outputs[0] == outputs[1])
                if kind == "repository":
                    check(len(outputs[0]) == 2)
                    old = request(socket, token, "parts", source=kind, revision=outputs[0][0]["revision"])
                    check(old["result"]["parts"] and old["result"]["freshness"] == "stale")
                revision = outputs[0][-1]["revision"]
                check(request(socket,token,"retrieve",source=kind,mode="strong")["result"]["revision"]==revision)
                params = dict(source=kind,revision=revision)
                view = request(socket,token,"parts",**params)["result"]
                check(view["parts"])
                for part in view["parts"]:
                    got = request(socket,token,"inspect",chunk=part["id"],**params)["result"]["content"]
                    check(got.encode()==content.encode()[part["start"]:part["end"]])
                if kind in ("activity","conversation"):
                    check(request(socket,other,"parts",**params)=={"error":"unavailable"})
            shared = request(socket,other,"shared")["result"]
            check(len(shared)==1 and shared[0]["assertion"]=="Launch postponed." and "Private" not in str(shared))
    print("PASS: four loaders, identical replays, exact excerpts and scoped disclosure")


if __name__ == "__main__":
    main()
