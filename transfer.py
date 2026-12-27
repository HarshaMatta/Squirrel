"""S18.10-P2 live known-passage delivery verification using strict expansion rendering.

Copied from frozen fusion-18/transfer.py with outputs routed strictly to
expansion-private-18-10 and card rendering delegated to expansion_render.render_reply.
Historical S18.9 inputs and results are read-only and never modified.
"""
import re
from pathlib import Path

from rebuild import *
from fusion import ObservedIndex
from expansion_render import render_reply
from memengine.v2.service import Service
from memengine.v2.approvals import Extractor

D = W / "candidate-18-14-private"
F = W / "fusion-private"
EXCLUDE = re.compile(
    r"held[ -]out|holdout|\bblind\b|independent evaluator|credential|secret|private (?:data|path)|/Users/|/home/",
    re.I,
)
COMMAND = re.compile(
    r"^(?:\$ |cd |git |python(?:3)?[ .]|ollama |export |source |unset |SQUIRREL_)",
    re.I,
)


def paragraphs(path, raw):
    fence = False
    block = []
    for number, line in enumerate(raw.decode("utf-8").splitlines() + [""], 1):
        marker = line.lstrip().startswith(("```", "~~~"))
        boundary = marker or fence or not line.strip() or line.lstrip().startswith("#")
        if boundary and block:
            start = block[0][0]
            text = "\n".join(line for _, line in block)
            if not EXCLUDE.search(text) and not all(COMMAND.match(line.strip()) for _, line in block):
                key = "r" + hashlib.sha256(f"{path}:{start}".encode()).hexdigest()[:20]
                yield key, dict(path=path, start=start, end=block[-1][0], text=text)
            block = []
        if marker:
            fence = not fence
        elif not boundary:
            block.append((number, line))
    assert not fence, path


def corpus():
    plan = load(D / "prior-plan.json")
    manifest = load(G / "reviews/transfer-18.9.json")
    assert sha(G / "reviews/transfer-18.9.json") == plan["transfer"]
    blobs = {}
    for path, expected_hash in sorted(manifest["files"].items()):
        raw = subprocess.check_output(["git", "show", manifest["commit"] + ":" + path])
        assert hashlib.sha256(raw).hexdigest() == expected_hash
        blobs.update(paragraphs(path, raw))
    assert len(blobs) >= 20
    targets = []
    for stem, n, direct, paraphrase in manifest["tasks"]:
        matches = [
            key
            for key, doc in blobs.items()
            if doc["path"] == f"docs/handoffs/{stem}.md" and doc["start"] <= n <= doc["end"]
        ]
        assert len(matches) == 1, (stem, n)
        targets.append(dict(key=matches[0], direct=direct, paraphrase=paraphrase, document=stem))
    return blobs, targets


def verify_preconditions():
    pre = load(D / "manifest-pre.json")
    plan = load(D / "prior-plan.json")
    assert sha(G / "reviews/protocol-18.10.md") == pre["new_protocol"]["protocol_18_10_sha256"]
    assert sha(G / "reviews/transfer-18.9.json") == pre["historical"]["transfer_manifest_sha256"]
    assert sha(F / "plan.json") == pre["historical"]["s18_9_plan_sha256"]
    assert sha(D / "prior-plan.json") == pre["historical"]["s18_9_plan_sha256"]
    assert plan["schedule"] == pre["schedule"]
    assert subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip() == pre["candidate"]
    blobs, targets = corpus()
    assert len(blobs) == pre["paragraph_count"] == 34
    assert len(targets) == pre["target_count"] == 12
    for key, doc in blobs.items():
        digest = hashlib.sha256(doc["text"].encode("utf-8")).hexdigest()
        assert digest == pre["paragraph_hashes"][key]["sha256"], key
    return pre, plan, blobs, targets


def run():
    pre, plan, blobs, targets = verify_preconditions()
    assert agent.models() == plan["models"]
    for out_name in ("setup.json", "sources.json", "transfer.jsonl"):
        assert not (D / out_name).exists(), f"refusing to overwrite {out_name}"

    expected_texts = {k: doc["text"] for k, doc in blobs.items()}
    revisions = {}
    providers = {arm: Local() for arm in ("C", "weighted")}
    indexes = {arm: ObservedIndex(p, weighted=arm == "weighted") for arm, p in providers.items()}
    put = {}
    run_scripts = {
        name: sha(ROOT / name)
        for name in ("expansion_render.py", "transfer.py", "transfer_score.py", "fusion.py", "rebuild.py", "test_expansion_repair.py")
        if (ROOT / name).exists()
    }
    freeze_sha = sha(G / "reviews/freeze-18.10.md")

    with tempfile.TemporaryDirectory(dir="/private/tmp") as tmp, patch.dict(
        __import__("os").environ, {"SQUIRREL_HYBRID": "1"}
    ):
        with Service(Path(tmp) / "db", approval_extractor=Extractor("deterministic")) as service:
            scope = ("workspace", "handoff", "policy")
            service.set_rights("writer", *scope, {"submit", "read"})
            service.set_rights("reader", *scope, {"read"})
            writer = service.delegate("writer", "writer", *scope, {"submit", "read"})
            reader = service.delegate("reader", "reader", *scope, {"read"})
            started = now()
            for key, doc in blobs.items():
                result = service.call(writer, "submit", key=key, source=key, parent=None, content=doc["text"])
                assert service.run_one()
                assert service.call(writer, "job", job=result["job"])["state"] == "complete"
                revisions[key] = result["revision"]
            ingestion = now() - started
            for arm, index in indexes.items():
                service.hybrid = index
                started = now()
                service.prepare_index(reader)
                put[arm] = dict(seconds=now() - started, tokens=providers[arm].log.tokens)

            store(
                D / "setup.json",
                dict(
                    sprint="Sprint 18.10",
                    protocol="S18.10-P2",
                    candidate=pre["candidate"],
                    freeze_18_10_sha256=freeze_sha,
                    manifest_pre_sha256=sha(D / "manifest-pre.json"),
                    scripts=run_scripts,
                    paragraphs=len(blobs),
                    ingestion=ingestion,
                    prepare=put,
                ),
            )
            store(
                D / "sources.json",
                dict(
                    targets=targets,
                    locators={k: {p: v for p, v in doc.items() if p != "text"} for k, doc in blobs.items()},
                ),
            )
            with (D / "transfer.jsonl").open("x") as journal:
                for block, variant, order in plan["schedule"]:
                    target = targets[block]
                    query = target[variant]
                    for arm in order:
                        provider = providers[arm]
                        service.hybrid = indexes[arm]
                        tokens_before = provider.log.tokens
                        t0 = now()
                        reply = candidate.search(service, reader, query)
                        search_seconds = now() - t0
                        assert indexes[arm].order is not None
                        ranked = indexes[arm].order
                        rendered = render_reply(
                            service,
                            reader,
                            reply,
                            expected_texts=expected_texts,
                            expected_revisions=revisions,
                            legacy_truthy=False,
                        )
                        elapsed = search_seconds + rendered["expansion_seconds"]
                        record = dict(
                            block=block,
                            variant=variant,
                            arm=arm,
                            ranked=ranked,
                            delivered=rendered["delivered"],
                            cards=rendered["cards"],
                            expansion_calls=rendered["expansion_calls"],
                            zero_ref_seen=rendered["zero_ref_seen"],
                            zero_ref_expanded=rendered["zero_ref_expanded"],
                            remaining_start=rendered["remaining_start"],
                            remaining_end=rendered["remaining_end"],
                            search_seconds=search_seconds,
                            expansion_seconds=rendered["expansion_seconds"],
                            all_expansion_seconds=rendered["all_expansion_seconds"],
                            seconds=elapsed,
                            tokens=provider.log.tokens - tokens_before,
                        )
                        print(json.dumps(record), file=journal, flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "check":
        pre, plan, docs, targets = verify_preconditions()
        print(
            f"OK: {len(docs)} paragraphs, {len(targets)} targets, "
            f"{len(plan['schedule']) * 2} scheduled searches, 0 inference calls"
        )
    elif sys.argv[1] == "run":
        run()
    else:
        raise ValueError(f"unsupported mode: {sys.argv[1]}")
