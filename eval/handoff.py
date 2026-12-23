"""Synthetic process-to-process handoff in a temporary vault."""
import json
import subprocess
import sys
from tempfile import TemporaryDirectory


def demo():
    with TemporaryDirectory() as root:
        def call(*args, data=None):
            raw = subprocess.check_output(
                [sys.executable, "-m", "memengine", "--vault", root, *args],
                input=json.dumps(data).encode())
            return json.loads(raw)

        def receipt(key, digest, check):
            code = subprocess.run([sys.executable, "-c", check], check=False).returncode
            if code:
                raise RuntimeError("synthetic evidence failed")
            call("receipt", key, "--command", f"python -c {check!r}",
                 "--exit-code", str(code), "--revision", "demo",
                 "--expected-digest", digest)

        def ask(*tags):
            reply = call("pull", "legacy CSV", "--revision", "demo", *tags)
            return [card["id"] for card in reply["cards"]]

        turns = [dict(id="try", role="failed", text="ASCII dropped accents.", conditions=[]),
                 dict(id="fix", role="resolution", text="Legacy CSV uses UTF-8 with BOM.",
                      conditions=[])]
        legacy_meta = call("compress", "legacy", "--author", "a", "--agent", "writer", data=turns)
        before = ask()
        receipt("legacy", legacy_meta["digest"],
                "s='café'; assert s.encode('utf-8-sig').startswith(bytes.fromhex('efbbbf'))")
        handoff_reply = call("pull", "legacy CSV", "--revision", "demo",
                             "--record-retrieval", "demo-pull", "--requester", "reviewer")
        handoff = [card["id"] for card in handoff_reply["cards"]]
        call("outcome", "legacy", "demo-pull", "helpful",
             "--requester", "reviewer", "--revision", "demo")
        v3_meta = call("write", data=dict(id="v3", kind="Fix", author="b", agent="reviewer",
                                          summary="Legacy CSV v3", body="Use UTF-8 for the v3 reader.",
                                          sources=["roundtrip"], conditions=["v3"], derived_from=["legacy"],
                                          edges=[dict(relation="IMPROVES_ON", target="legacy")]))
        receipt("v3", v3_meta["digest"],
                "s='café'; assert s.encode('utf-8').decode('utf-8')==s")
        return dict(proposed=before, handoff=handoff, v2=ask("--condition", "v2"),
                    v3=ask("--condition", "v3"), unknown=ask(),
                    unrelated=call("push", "database timeout", "--revision", "demo")["cards"],
                    index=call("rebuild"), lookup=call("lookup", "BOM"))


if __name__ == "__main__":
    print(json.dumps(demo(), indent=2))
