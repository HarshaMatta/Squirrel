"""Offline diagnostic comparisons. Never load a held-out project or infer a live task result."""
import argparse
import itertools
import json
import tempfile
from pathlib import Path
from unittest.mock import patch

from memengine.baselines import TOKENIZER, count
from memengine.notes import Edge, Note, encode
from memengine.retrieval import search
from memengine.v2.context import ALLOCATIONS
from memengine.v2.ranking import STRATEGIES
from memengine.v2.records import digest
from memengine.v2.service import Service
from memengine.vault import Vault
from tools.m0_check import verify_pack

BUDGETS = (400, 1000, 2000)
# source, claim, observed passage, conditions, required sources, conflicts
DOCS = [
    ("a", "Policy R17 limits retention to 30 days", "R17 draft from January.", [], [], []),
    ("b", "Policy R17 keeps records for 90 days", "February draft awaiting approval.", [], [], ["a"]),
    ("c", "Validate signatures", "Read the signed manifest first.", [], [], []),
    ("d", "Run import_bundle after validation", "Archive loader procedure.", ["offline"], ["c"], []),
    ("e", "Cancel the reservation", "Booking refunds require thirty days of notice.", [], [], []),
    ("f", "Preserve accented names", "The legacy CSV reader requires a marker.", ["legacy"], [], []),
    ("g", "Reserve a meeting room", "Booking the venue requires a deposit.", [], [], []),
]
# Diagnostic labels stay outside the contexts and ranking inputs.
CASES = [
    ("identifier", "import_bundle", {"d","c"}, ["offline"]),
    ("missing_condition", "accented names", {"f"}, []),
    ("paraphrase", "withdraw my booking", {"e"}, []),
    ("conflict", "R17", {"a","b"}, []),
    ("false_friend", "booking tax rate", set(), []),
    ("no_answer", "asteroid orbit", set(), []),
    ("procedure", "signed manifest", {"c"}, []),
]


def grant(s, name):
    actions = ["read","submit","contribute","delete"]
    s.set_rights(name,"work","task","team",actions)
    return s.delegate(name,"app","work","task","team",actions)


def setup(service, token, vault):
    ids = {}
    for name, claim, passage, conditions, required, conflict in DOCS:
        rev = service.call(token,"submit",source=name,key=name,parent=None,content=passage)["revision"]
        service.run_one()
        ids[name] = service.call(token,"contribute",source=name,key=name+"c",revision=rev,
            assertion=claim,conditions=conditions,requires=[ids[k] for k in required],
            conflicts=[ids[k] for k in conflict])["receipt"]
        edges = [Edge("DEPENDS_ON", k) for k in required] + [Edge("CONTRADICTS", k) for k in conflict]
        note = Note(name,"Fact","tester","app",claim,passage,(name,),conditions=tuple(conditions),
                    edges=tuple(edges))
        vault.write(note)
        vault.receipt(name,"dev","synthetic control",0,expected_digest=note.digest())


def context(s, token, query, conditions, budget, strategy, allocation):
    result = s.call(token, "search", query=query, conditions=conditions, budget=budget,
                    strategy=strategy, allocation=allocation)
    used = count(encode(dict(result=result)))
    initial = used
    expanded = 0
    returned = set()
    details = set()
    for item in result["items"]:
        name = item["source"]
        returned.add(name)
        if "evidence" in item:
            details.add(name)
        elif "ref" in item and budget-used >= 35:
            detail = s.call(token, "expand", session=result["session"], ref=item["ref"])
            used += count(encode(dict(result=detail)))
            expanded += 1
            if detail["status"] == "evidence":
                details.add(name)
    if used > budget:
        raise ValueError("over budget")
    return (returned, details, result["status"], result.get("warnings", []),
            {c for item in result["items"] for c in item.get("conditions", [])},
            used, used-initial, expanded)


def run(s, token, vault, budget, strategy, allocation):
    records = {}
    for label, query, expected, conditions in CASES:
        if strategy.startswith("v1-"):
            result = search(vault, query, "dev", budget=budget, conditions=conditions,
                            hops=int(strategy=="v1-graph"))
            cards = result["cards"]
            seen = details = {r["id"] for r in cards}
            status = "context" if cards else "abstain"
            warnings = ["conflict"] if any(r["conflict"] for r in cards) else []
            tags = {c for item in cards for c in item["conditions"]}
            used, follow, calls = result["tokens"], 0, 0
        else:
            seen, details, status, warnings, tags, used, follow, calls = context(
                s,token,query,conditions,budget,strategy,allocation)
        hidden = bool(seen & {"a","b"}) and (not {"a","b"} <= seen or "conflict" not in warnings)
        lost = ("f" in seen and "legacy" not in tags) or ("d" in seen and "offline" not in tags)
        hit = expected <= seen if expected else status=="abstain" and not seen
        if label == "missing_condition":
            hit = hit and status=="clarify" and "check_conditions" in warnings
        if label == "conflict":
            hit = hit and "conflict" in warnings
        records[label] = dict(returned=sorted(seen), extras=len(seen-expected), status=status,
            pass_check=hit and not hidden and not lost, conditions_lost=lost, hidden_conflict=hidden,
            evidence_complete=bool(expected) and expected<=details, units=used,
            follow_up_units=follow, follow_up_calls=calls)
    return records


def development(root):
    """Approved development prompts. Measure evidence delivery only, with no gold in the store."""
    folder = Path(__file__).resolve().parents[1]/"docs/m0"
    verify_pack(folder/"draft", json.loads((folder/"freeze.json").read_text())["development"])
    observations = {}
    for case in json.loads((folder/"draft/inputs.json").read_text()):
        with Service(root/case["id"]) as s:
            a, b = grant(s,"author"), grant(s,"reader")
            events = case["events"]
            action = None
            if len(events)==3:
                action = "delete" if events[-1].startswith("Delete") else "revoke"
                events = events[1:2]
            for i,event in enumerate(events):
                s.call(a,"submit",key=f"s{i}",source=f"s{i}",content=event,parent=None)
                s.run_one()
            if action:
                s.call(b,"search",query=case["query"],budget=400)
                if action=="delete":
                    s.call(a,"delete",source="s0",version=1)
                else:
                    s.revoke(b)
            records = {}
            for strategy in STRATEGIES:
                try:
                    view = s.call(b,"search",query=case["query"],strategy=strategy,budget=400)
                    records[strategy] = [r["source"] for r in view["items"]]
                except PermissionError:
                    if action!="revoke":
                        raise
                    records[strategy]="denied"
            observations[case["id"]] = records
    return observations


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    runs = {}
    # Fixed-width synthetic IDs keep wire costs reproducible. Never patch bearer tokens.
    counter = itertools.count(1)
    with tempfile.TemporaryDirectory() as tmp, patch("memengine.v2.service.identity",
            side_effect=lambda: digest(str(next(counter)).encode())[:32]):
        root = Path(tmp)
        with Service(root/"service") as s:
            vault = Vault(root/"legacy")
            token = grant(s, "tester")
            setup(s,token,vault)
            for cap in BUDGETS:
                for strategy in ("v1-lexical","v1-graph",*STRATEGIES):
                    for allocation in (("complete",) if strategy.startswith("v1-") else ALLOCATIONS):
                        runs[f"{cap}/{strategy}/{allocation}"] = run(s,token,vault,cap,strategy,allocation)
        approved = development(root)
    report = dict(tokenizer=TOKENIZER, harness=digest(Path(__file__).read_bytes()),
                  pretrained="unavailable", approved_development=approved, diagnostics=runs)
    with args.output.open("x") as out:
        out.write(encode(report)+"\n")
    print(len(runs),"configurations",sum(map(len,runs.values())),"diagnostic queries")


if __name__ == "__main__":
    main()
