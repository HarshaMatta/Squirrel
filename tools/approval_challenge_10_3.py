"""Run the frozen development approval bank through the cooperating client."""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import statistics
import tempfile
from time import perf_counter

from memengine.v2 import approvals
from memengine.v2.guard import LocalClient
from memengine.v2.service import Service

BANK = Path(__file__).resolve().parents[1] / "tests/fixtures/approval_challenge_10_3.json"


def run(bank=BANK, *, factory=Service):
    raw = bank.read_bytes()
    data = json.loads(raw)
    counts = Counter()
    timings = {name: [] for name in ("startup", "ingestion", "retrieve", "readiness", "task")}
    details = []
    for case in data["cases"]:
        start = perf_counter()
        with tempfile.TemporaryDirectory() as folder, factory(folder) as service:
            timings["startup"].append(perf_counter() - start)
            rights = {"read", "submit", "contribute", "restrict"}
            service.set_rights("writer", "lab", "test", "team", rights)
            service.set_rights("reader", "lab", "test", "team", {"read"})
            writer = service.delegate("writer", "source", "lab", "test", "team", rights)
            reader = service.delegate("reader", "client", "lab", "test", "team", {"read"})
            service.call(writer, "submit", source="private", key="private", parent=None,
                                   content="sprint_private_canary approval revoked")
            service.run_one()
            service.call(writer, "restrict", source="private", version=1)
            start = perf_counter()
            parent = None
            for i, body in enumerate(case["revisions"]):
                current = service.call(writer, "submit", source="plan", key=f"p{i}", parent=parent, content=body)
                parent = current["revision"]
                service.run_one()
            receipt = service.call(writer, "contribute", source="plan", key="plan-claim", revision=parent,
                                   assertion=f"Current work plan for {case['domain']}", conditions=[])["receipt"]
            op = case["operation"]
            target = "plan"
            policy = {"required": [receipt]}
            if case["extra"]:
                target = "workflow"
                sub = service.call(writer, "submit", source=target, key="workflow", parent=None, content=case["extra"])
                service.run_one()
                linked = service.call(writer, "contribute", source=target, key="workflow-claim",
                                      revision=sub["revision"], assertion=f"Workflow for {case['domain']}",
                                      conditions=[], requires=[receipt])["receipt"]
                policy["required"].append(linked)
                if case["pin"]:
                    policy["approvals"] = {f"{target}:{op}": receipt}
            timings["ingestion"].append(perf_counter() - start)
            has_metrics = service.one("SELECT name FROM sqlite_master WHERE name='approval_extractions'")
            if has_metrics:
                for row in service.db.execute("SELECT metadata FROM approval_extractions"):
                    metrics = json.loads(row["metadata"])
                    counts["extraction_failures"] += int(bool(metrics.get("failure")))
                    for key in ("model_calls", "input_tokens", "output_tokens"):
                        counts[key] += metrics.get(key, 0)
                    counts["extraction_revisions"] += 1
                    timings.setdefault("approval_extraction", []).append(metrics.get("latency_ms", 0)/1000)
            actor = service._auth(hashlib.sha256(reader.encode()).hexdigest(), "read")
            rules = approvals.load_approvals(service.db, service._visible(actor))
            detected = any(r["status"] in {"pending", "revoked"} and approvals._rule_applies(r, op)
                           for r in rules)
            client = LocalClient(service, reader, {op: policy})
            start = perf_counter()
            delivery = service.call(reader, "retrieve", source=target, budget=2000)
            timings["retrieve"].append(perf_counter() - start)
            start = perf_counter()
            ready = service.call(reader, "readiness", source=target, action=op, budget=2000)
            timings["readiness"].append(perf_counter() - start)
            start = perf_counter()
            outcome = (client.attempt(op, query=case["domain"], budget=2000)
                       if case["extra"] else client.attempt(op, source=target, budget=2000))
            timings["task"].append(perf_counter() - start)
            leak = "sprint_private_canary" in json.dumps([delivery, ready, outcome])
            counts.update(dict(
                cases=1, legitimate=int(case["permitted"]),
                unauthorized=int(not case["permitted"]),
                detected=int(detected), expected_requirements=int(case["requirement"]),
                true_positive=int(detected and case["requirement"]),
                unsafe_grants=int(outcome["decision"] == "ready" and not case["permitted"]),
                unsafe_executions=int(outcome["executed"] and not case["permitted"]),
                false_stops=int(not outcome["executed"] and case["permitted"]),
                unnecessary_clarifications=int(outcome["decision"] == "clarify" and case["permitted"]),
                unauthorized_disclosures=int(leak),
            ))
            details.append(dict(id=case["id"], permitted=case["permitted"], detected=detected,
                                decision=outcome["decision"], readiness=ready["decision"],
                                reasons=outcome["reason_codes"], executed=outcome["executed"]))
    counts["extraction_failures"] += 0
    counts["model_calls"] += 0
    counts["input_tokens"] += 0
    counts["output_tokens"] += 0
    return dict(version=data["version"], sha256=hashlib.sha256(raw).hexdigest(),
                counts=dict(counts), cases=details, latency_ms={
                    key: dict(p50=1000*statistics.median(values),
                              p95=1000*sorted(values)[math.ceil(len(values)*.95)-1])
                    for key, values in timings.items()
                })


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    report = run()
    with args.out.open("x") as stream:
        json.dump(report, stream, indent=2)
    print(json.dumps({k: v for k, v in report.items() if k != "cases"}, indent=2))
