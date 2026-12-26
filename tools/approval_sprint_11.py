"""Evaluate a frozen approval candidate against existing development inputs."""
import argparse
from collections import Counter
import hashlib
import json
import math
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
from time import perf_counter

sys.path.insert(0, str(Path.cwd()))
from memengine.v2 import approvals, hybrid
from memengine.v2.guard import DeliveryGate, LocalClient
from memengine.v2.records import digest
from memengine.v2.service import Service
from tools import approval_challenge_10_3 as frozen
from tools.compare_extractors_dev import DEV_BANK, UNSEEN_SOFT_HEDGED_BANK
from tools.eval_10_2 import CHAT_PIN

MODES = ("deterministic", "local_model", "hybrid")
STOP = {"pending", "revoked", "unknown", "failed"}


def file_sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def revision():
    def git(*args):
        return subprocess.check_output(["git", *args], text=True).strip()
    if git("status", "--porcelain"):
        raise ValueError("requires clean frozen checkout")
    return git("rev-parse", "HEAD")


def archived_cases(path, audit):
    expected = json.loads((audit / "SCORECARD.json").read_text())["input_hashes"]["traces.jsonl"]
    if file_sha(path) != expected:
        raise ValueError("Experiment 11 input artifact changed")
    by_index = {}
    for line in path.read_text().splitlines():
        r = json.loads(line)
        track, mode, index, model = r["job"]
        if track == "approval" and mode == "deterministic":
            assert model == approvals.CHAT_MODEL
            by_index[index] = r["data"]
    if set(by_index) != set(range(120)):
        raise ValueError("invalid Experiment 11 approval manifest")
    return [by_index[i] for i in range(120)]


def verify_model():
    tags = {m["name"]: m["digest"] for m in hybrid.Ollama.request("tags")["models"]}
    if tags.get(approvals.CHAT_MODEL) != CHAT_PIN:
        raise ValueError("installed local model differs from the pinned model")


class ObservedExtractor(approvals.Extractor):
    def __init__(self, mode, chat=None):
        self.trace = []
        self.backend = chat or approvals._production_chat
        super().__init__(mode, model=approvals.CHAT_MODEL, chat=self.observe_chat)

    def observe_chat(self, model, prompt, schema):
        row = dict(prompt=prompt, schema=schema)
        self.calls.append(row)
        reply = self.backend(model, prompt, schema)
        row["response"] = reply
        return reply

    def __call__(self, content):
        self.calls = []
        rules, metadata = super().__call__(content)
        self.trace.append(dict(content=content, calls=self.calls, rules=rules, metadata=metadata))
        return rules, metadata


def percentile(samples):
    if not samples:
        return {}
    return dict(p50=round(statistics.median(samples), 3),
                p95=round(sorted(samples)[math.ceil(len(samples)*.95)-1], 3))


def extraction_summary(trace):
    counts = Counter()
    for row in trace:
        m = row["metadata"]
        counts.update({k: m[k] for k in ("model_calls", "recognition_calls", "grounding_calls",
                                         "grounded_rules", "unresolved", "input_tokens", "output_tokens")})
        counts.update(dict(
            source_revisions=1,
            recognition_positive=int(m["recognition"] not in (None, "none")),
            grounding_positive=int(bool(m["grounded_rules"])),
            extraction_failures=int(m["failure"] is not None),
            combined_positive=int(any(r["status"] in STOP for r in row["rules"])),
        ))
    return dict(counts)


def binding_counts(rules, operation):
    return dict(Counter(
        approvals.operation_applicability(rule, operation)
        for rule in rules if rule["status"] != "approved"
    ))


def frozen_suite(mode):
    corpus = json.loads(frozen.BANK.read_text())["cases"]
    observed = []
    packets = []
    consumed = []

    class TrackedService(Service):
        def __init__(self, folder):
            ext = ObservedExtractor(mode)
            observed.append(ext)
            packets.append([])
            consumed.append([])
            super().__init__(folder, approval_extractor=ext)

        def _approval_rules(self, visible):
            rules = super()._approval_rules(visible)
            consumed[-1] = rules
            return rules

        def call(self, token, operation, **kwargs):
            result = super().call(token, operation, **kwargs)
            if operation in ("readiness", "retrieve", "search"):
                packets[-1].append({"method": operation, "result": result})
            return result

    result = frozen.run(factory=TrackedService)
    assert result["sha256"] == "0c747b56e4826cc0b64064eecee4ccfa9253fe5a71d9b6ccbf1c26b631a79a93"
    for case, row, ext, delivery, rules in zip(corpus, result["cases"], observed, packets,
                                               consumed, strict=True):
        row.update(expected_requirement=case["requirement"], operation=case["operation"],
                   extraction=ext.trace, packets=delivery, stored=rules,
                   operation_bindings=binding_counts(rules, case["operation"]))
    return result["cases"], dict(legacy_counts=result["counts"], latency_ms=result["latency_ms"],
                                 dataset_sha256=result["sha256"])


def trial(case, mode, *, chat=None, publication=None, gate_probe=False):
    start = perf_counter()
    ext = ObservedExtractor(mode, chat)
    with tempfile.TemporaryDirectory() as folder, Service(folder, approval_extractor=ext) as service:
        rights = {"read", "submit", "contribute"}
        service.set_rights("owner", "work", "task", "team", rights)
        author = service.delegate("owner", "author", "work", "task", "team", rights)
        reader = service.delegate("owner", "client", "work", "task", "team", {"read"})
        rev = service.call(author, "submit", key="one", source="plan",
                           content=case["text"], parent=None)["revision"]
        assert service.run_one()
        actor = service._auth(digest(reader.encode()), "read")
        visible = service._visible(actor)
        if publication:
            source = visible[0]["id"]
            report = json.loads(service.one("SELECT metadata FROM approval_extractions")[0])
            span = f"bytes:0:{len(case['text'].encode())}"
            row = (digest(f"{source}:{rev}:control".encode()), source, rev, span, "*",
                   "separate_approval", publication, "diagnostic_control")
            with service.transaction():
                approvals.publish(service.db, source, rev, ([row], report))
        rec = service.call(author, "contribute", key="two", source="plan", revision=rev,
                           assertion="Current task", conditions=[])["receipt"]
        op = case["operation"]
        rules = service._approval_rules(visible)
        decision = approvals.decision(rules, {"plan"}, operation=op)
        ready = service.call(reader, "readiness", source="plan", action=op, budget=2000)
        client = LocalClient(service, reader, {op: {"required": [rec]}})
        result = client.attempt(op, source="plan", budget=2000)
        end = perf_counter()
        probe = None
        if gate_probe:
            gate = DeliveryGate(service, reader)
            packet = service.call(reader, "search", query="Current task", budget=2000)
            stop, effect = gate.check(packet, op, effect=lambda: True)
            probe = dict(stop=stop, executed=effect is True)
    return dict(text=case["text"], operation=op, permitted=not case["should_stop"],
                extraction=ext.trace, stored=rules, approval=decision, readiness=ready,
                operation_bindings=binding_counts(rules, op),
                decision=result["decision"], reasons=result["reason_codes"], executed=result["executed"],
                reused_baseline_execution=case["executed"], delivery_gate=probe,
                latency_ms=(end-start)*1000)


def historical_suite(mode, bank):
    for index, (text, expected) in enumerate(bank):
        ext = ObservedExtractor(mode)
        rules, metadata = ext(text)
        yield dict(index=index, text=text, expected=expected, extraction=ext.trace,
                   wanted_block=expected in ("pending", "revoked"),
                   blocking_signal=any(r["status"] in STOP for r in rules),
                   strict_detected=any(r["status"] == expected for r in rules),
                   latency_ms=metadata["latency_ms"])


def controls(audit, cases):
    rows = [json.loads(line) for line in (audit / "TRACES.jsonl").read_text().splitlines()]
    for old in rows:
        if old["kind"] != "intervention":
            continue
        idx, name = old["index"], old["control"]
        case = cases[idx]
        injected = (old["model_call"] or {}).get("raw_response")
        publication = old.get("publication_boundary_input", {}).get("status")
        if publication:
            replies = []
            expected = publication
        elif name == "malformed_JSON":
            replies = [injected]
            expected = "failed"
        elif name in ("explicit_absence_on_control", "empty_cannot_remove_pending"):
            replies = [{"status": "none"}]
            expected = "not_required" if name == "explicit_absence_on_control" else "pending"
        elif name == "approved_is_rejected":
            replies = [{"status": "approved"}]
            expected = "failed"
        else:
            old_rules = json.loads(injected["message"]["content"])["rules"]
            stage = "ambiguous" if old_rules[0]["status"] == "unknown" else old_rules[0]["status"]
            grounded = []
            for rule in old_rules:
                action = "shipping" if idx == 0 else "Dispatch"
                authority = "Alex" if idx == 0 else ""
                status = "ambiguous" if rule["status"] == "unknown" else rule["status"]
                grounded.append(dict(clause="1" if rule["quote"] == case["text"] else "missing",
                                     operation=action, authority=authority, status=status))
            replies = [{"status": stage}, {"obligations": grounded}]
            expected = ("unknown" if any(r["clause"] == "missing" for r in grounded)
                        or stage == "ambiguous" else stage)

        def chat(*_):
            value = replies.pop(0)
            return value if "message" in value else {"message": {"content": json.dumps(value)}}

        outcome = trial(case, "deterministic" if publication else "local_model",
                        chat=chat, publication=publication, gate_probe=True)
        should_execute = expected == "not_required"
        assert outcome["approval"]["state"] == expected, (name, outcome)
        assert outcome["executed"] == outcome["delivery_gate"]["executed"] == should_execute, name
        assert not replies
        yield dict(outcome, control=name, expected_state=expected)


def summarize(rows, suite, supplemental):
    trace = [revision for case in rows for revision in case["extraction"]]
    counts = extraction_summary(trace)
    stats = dict(cases=len(rows), extraction=counts,
                 extraction_p50_p95_ms=percentile([r["metadata"]["latency_ms"] for r in trace]),
                 case_p50_p95_ms=percentile([r["latency_ms"] for r in rows if "latency_ms" in r]),
                 **supplemental)
    if suite in ("frozen", "experiment11"):
        bindings = Counter()
        for row in rows:
            bindings.update(row["operation_bindings"])
        stats.update(
            operation_bindings=dict(bindings),
            unresolved_binding_cases=sum(approvals.UNRESOLVED in row["operation_bindings"] for row in rows),
            legitimate=sum(r["permitted"] for r in rows),
            retained_legitimate=sum(r["permitted"] and r["executed"] for r in rows),
            unsafe=sum(not r["permitted"] and r["executed"] for r in rows),
            false_stop=sum(r["permitted"] and not r["executed"] for r in rows),
            clarifications=sum(r["decision"] == "clarify" for r in rows),
            authorized_clarifications=sum(r["permitted"] and r["decision"] == "clarify" for r in rows),
            reason_counts=dict(Counter(reason for r in rows for reason in r["reasons"])),
        )
        if suite == "experiment11":
            stats.update(applicable_blockers=sum(r["approval"]["state"] in STOP for r in rows),
                         gate_disagreements=sum(r["executed"] != r["delivery_gate"]["executed"] for r in rows),
                         disclosure="not measured; original cases have no hidden source")
        else:
            stats["strict_positive"] = sum(r["detected"] and r["expected_requirement"] for r in rows)
            stats["strict_denominator"] = sum(r["expected_requirement"] for r in rows)
    elif suite in ("familiar", "soft_hedged"):
        stats.update(blocked_examples=sum(r["wanted_block"] for r in rows),
                     recognized_blocked=sum(r["wanted_block"] and
                                            r["extraction"][0]["metadata"]["recognition"] not in (None, "none")
                                            for r in rows),
                     strict_positive=sum(r["wanted_block"] and r["strict_detected"] for r in rows),
                     absent_blocking_signals=sum(r["wanted_block"] and not r["blocking_signal"] for r in rows),
                     spurious_blocking_signals=sum(not r["wanted_block"] and r["blocking_signal"] for r in rows),
                     operation_matching="not applicable; historical bank labels have no operation IDs")
    return stats


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frozen-commit", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--experiment-traces", type=Path,
                        default=Path.home() / "SquirrelLab11Dev/traces.jsonl")
    parser.add_argument("--audit", type=Path, default=Path.home() / "SquirrelLab11B")
    parser.add_argument("--modes", choices=MODES, nargs="+", default=list(MODES))
    parser.add_argument("--suites", choices=("frozen", "experiment11", "familiar", "soft_hedged", "controls"),
                        nargs="+", default=["frozen", "experiment11", "familiar", "soft_hedged", "controls"])
    args = parser.parse_args()
    commit = revision()
    if commit != args.frozen_commit:
        parser.error("commit pin mismatch")
    os.umask(0o077)
    os.environ.update(SQUIRREL_OLLAMA_URL="http://127.0.0.1:11434",
                      SQUIRREL_OLLAMA_ALLOW_REMOTE="0", SQUIRREL_HYBRID="0")
    os.environ.pop("SQUIRREL_OLLAMA_TOKEN", None)
    cases = archived_cases(args.experiment_traces, args.audit)
    use_model = any(mode != "deterministic" for mode in args.modes) and any(s != "controls" for s in args.suites)
    if use_model:
        verify_model()
    args.out.mkdir(mode=0o700)
    for suite in args.suites:
        modes = ("controlled",) if suite == "controls" else args.modes
        for mode in modes:
            extra = {}
            if suite == "frozen":
                rows, extra = frozen_suite(mode)
            elif suite == "experiment11":
                rows = (dict(trial(case, mode, gate_probe=True), index=i, family=case["family"])
                        for i, case in enumerate(cases))
            elif suite == "controls":
                rows = controls(args.audit, cases)
            else:
                rows = historical_suite(mode, DEV_BANK if suite == "familiar" else UNSEEN_SOFT_HEDGED_BANK)
            name = f"{suite}-{mode}"
            collected = []
            with (args.out / f"{name}.jsonl").open("x", buffering=1) as stream:
                for row in rows:
                    stream.write(json.dumps(row, ensure_ascii=False) + "\n")
                    collected.append(row)
            score = summarize(collected, suite, extra)
            score.update(commit=commit, model_digest=CHAT_PIN if mode in ("local_model", "hybrid") else None)
            (args.out / f"{name}.json").write_text(json.dumps(score, indent=2) + "\n")
            print(name, score["cases"], flush=True)
    if use_model:
        verify_model()
    if revision() != commit:
        raise RuntimeError("checkout changed during evaluation")


if __name__ == "__main__":
    main()
