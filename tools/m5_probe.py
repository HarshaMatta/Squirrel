"""Scripted MCP transport rehearsal. No model, live agent or evaluation of reasoning."""
import csv
import io
import json
import os
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

from memengine.notes import encode
from memengine.v2.sources import transcript
from tools.m2_probe import check, pipe

DOCS = Path(__file__).resolve().parents[1] / "docs"


@contextmanager
def client(socket, root, token):
    profile = f'(version 1)(allow default)(deny file-read* file-write* (subpath "{root}"))'
    read, write = os.pipe()
    with os.fdopen(write, "wb") as grant:
        grant.write((token+"\n").encode())
    with os.fdopen(read, "rb"):
        proc = subprocess.Popen(["sandbox-exec", "-p", profile, sys.executable, "-m", "memengine.v2.mcp",
                                 str(socket), "--grant-fd", str(read)], pass_fds=(read,),
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    with proc:
        seq = 0

        def send(method, notify=False, **params):
            nonlocal seq
            seq += 1
            msg = dict(jsonrpc="2.0", method=method, params=params)
            if not notify:
                msg["id"] = seq
            proc.stdin.write(encode(msg)+"\n")
            proc.stdin.flush()
            if not notify:
                response = json.loads(proc.stdout.readline())
                check(response["id"] == seq)
                return response["result"]

        def call(operation, expected_error=None, **args):
            result = send("tools/call", name="squirrel_"+operation, arguments=args)
            reply = json.loads(result["content"][0]["text"])
            check(result["isError"] == (expected_error is not None) and reply.get("error")==expected_error)
            return reply.get("result")

        try:
            init = send("initialize", protocolVersion="2025-06-18", capabilities={},
                        clientInfo={"name":"rehearsal", "version":"1"})
            check(init["protocolVersion"]=="2025-06-18")
            send("notifications/initialized", notify=True)
            check(len(send("tools/list")["tools"])==11)
            yield call
        finally:
            proc.stdin.close()
            proc.wait(timeout=10)
            check(proc.returncode == 0)


def delegate(owner, task, agent, write=True, space="work"):
    permissions = ["read"] + (["submit", "contribute"] if write else [])
    scope = dict(user=agent, space=space, policy="team", task=task, permissions=permissions)
    check(owner(operation="rights", **scope)=={"result":None})
    return owner(operation="delegate", agent=agent, **scope)["result"]


def simulate():
    """Two toy consumers. Legacy falls back to Latin-1, modern requires an exact header."""
    results = {}
    for codec in ("utf-8", "utf-8-sig"):
        raw = "name\r\nCafé\r\n".encode(codec)
        results[codec] = []
        for decoder in ("utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "latin1", "utf-8"):
            row = next(csv.DictReader(io.StringIO(raw.decode(decoder))))
            results[codec].append("pass" if row.get("name")=="Café" else "fail")
    return results


def run(owner, connect, rubric, events):
    task = rubric["task"]
    query = dict(query=task, mode="strong", budget=rubric["budget"])
    first = delegate(owner, task, "author")
    second = delegate(owner, task, "receiver")
    with connect(first) as a:
        for name, body in [
            ("objective", rubric["objective"]),
            ("attempt", events["a82e1c"][0]),
            ("decision", "Keep separate paths because a single encoding breaks one reader."),
            ("remaining", "Test a CSV with Café in L and M before changing either path."),
        ]:
            a("submit", key=name, source=name, parent=None, content=task+" "+body)
    with connect(delegate(owner, task, "control", False, space="empty")) as control:
        empty = control("search", **query)["items"]
        check(not empty)
    with connect(second) as b:
        view = b("search", **query)
        sources = {row["source"]: row["text"] for row in view["items"]}
        check(sorted(sources)==sorted(rubric["critical"]))
        check(sources["attempt"]==task+" "+events["a82e1c"][0])
        matrix = simulate()
        check(matrix == rubric["expected"])
        rev = b("submit", key="experiment", source="experiment", parent=None,
                content=encode(matrix))["revision"]
        claim = dict(key="result", source="experiment", revision=rev, conditions=rubric["conditions"],
                     assertion=task+" Only the toy readers were tested. BOM helps L and breaks M.")
        receipt = b("contribute", **claim)
        check(receipt == b("contribute", **claim))
    with connect(delegate(owner, task, "reviewer", False)) as c:
        view = c("search", conditions=rubric["conditions"], **query)
        finding, = [item for item in view["items"] if item.get("id")==receipt["receipt"]]
        check(finding["agent"]=="receiver" and finding["user"]=="receiver"
              and finding["revision"]==rev and finding["conditions"]==rubric["conditions"]
              and finding["freshness"]=="current")
        evidence = c("expand", session=view["session"], ref=finding["ref"])["evidence"]
        check(json.loads(evidence["content"])==rubric["expected"])
        claims = c("retrieve", source="experiment", mode="strong", budget=rubric["budget"])["claims"]
        check(len(claims)==1)
        check(c("readiness", source="nonexistent")["decision"]=="abstain")
        check(c("readiness", source="experiment", conditions=rubric["conditions"])["decision"]=="ready")
        c("submit", "denied", source="forbidden", key="test", parent=None, content="test")
    with connect(second) as b:
        missing = b("search", **query)
        check(missing["status"]=="clarify" and "check_conditions" in missing["warnings"])
        b("submit", key="changed", source="experiment", parent=rev, content=task+" Readers changed.")
        progressive = b("search", **dict(query, mode="progressive"))
        check("check_freshness" in progressive["warnings"])
        check(any(i.get("id")==receipt["receipt"] and i["freshness"]=="stale" for i in progressive["items"]))
        check(all(i.get("id")!=receipt["receipt"] for i in b("search", **query)["items"]))
    with connect(first) as a:
        links = []
        for n, draft in enumerate(events["9cd643"]):
            name = f"draft{n}"
            revision = a("submit", key=name, parent=None, source=name, content=draft)["revision"]
            links.append(a("contribute", source=name, revision=revision, key=name+"claim",
                           assertion="proposal "+draft, conditions=[], conflicts=links)["receipt"])
        check(owner(operation="disclosure_rule", token=first, source="chat", code="delay",
                    assertion="Pilot delayed.")=={"result":None})
        private = transcript([dict(turn=1, role="user", speaker="lead", text="Private Friday.", decision="delay")])
        hidden = a("submit", key="chat", source="chat", parent=None, kind="conversation", content=private)["revision"]
    with connect(second) as b:
        conflict = b("search", **dict(query, query="proposal"))
        check(conflict["status"]=="clarify" and "conflict" in conflict["warnings"] and set(links)<=set(i.get("id") for i in conflict["items"]))
        shared, = b("shared")
        check(shared["evidence"]=="restricted" and shared["assertion"]=="Pilot delayed.")
        b("inspect", "unavailable", source="chat", revision=hidden)
        check("Friday" not in str(b("search", **dict(query, query="Friday pilot"))))
        check(owner(operation="revoke", token=second)=={"result":None})
        b("search", "denied", **query)
        denied = b("readiness", query=task)
        check(denied == {"version": "1.0", "decision": "deny", "reason_codes": ["denied"],
                         "missing": [], "question": ""})
    signals = set(missing["warnings"]+conflict["warnings"]+progressive["warnings"]+[shared["evidence"]])
    check(set(rubric["adverse"])<=signals)
    return dict(scripted=True, critical_sources=len(sources), empty_scope_sources=len(empty),
                toy_checks=sum(map(len, matrix.values())), adverse_signals=sorted(signals),
                claims_after_retry=len(claims), live_applications=0, budget=query["budget"],
                supplied=sources, evidence=matrix)


def main():
    rubric = json.loads((DOCS/"m5/draft/rehearsal.json").read_text())
    events = {r["id"]:r["events"] for r in json.loads((DOCS/"m0/draft/inputs.json").read_text())}
    with tempfile.TemporaryDirectory(dir="/private/tmp") as tmp:
        root, socket = Path(tmp)/"private", Path(tmp)/"agent.sock"
        with pipe([sys.executable, "-m", "memengine.v2.server", str(root), str(socket)]) as owner:
            check(owner()=={"ready":True})
            print(encode(run(owner, lambda token: client(socket, root, token), rubric, events)))


if __name__ == "__main__":
    main()
