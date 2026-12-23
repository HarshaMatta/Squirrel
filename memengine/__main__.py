"""Local vault commands. Read JSON input from stdin for write and compress."""
import argparse
import json
import sqlite3
import sys
from dataclasses import asdict
from pathlib import Path

from .writer import ingest
from .compression import propose
from .notes import Note, compress, unique
from .retrieval import search
from .vault import Vault, evidence_revision


def parser():
    root = argparse.ArgumentParser(description=__doc__)
    root.add_argument("--vault", required=True, type=Path)
    root.add_argument("--evidence", action="append", type=Path, default=[],
                      help="bind revision to this local file (repeat for every query)")
    commands = root.add_subparsers(required=True, dest="action")
    writer = commands.add_parser("ingest", help="plan conversational proposals, stdin JSON turns")
    writer.add_argument("--conversation", required=True)
    writer.add_argument("--apply", action="store_true")
    commands.add_parser("write")
    commands.add_parser("rebuild").add_argument("--fts", action="store_true")
    lookup = commands.add_parser("lookup")
    lookup.add_argument("query")
    lookup.add_argument("--fts", action="store_true")
    commands.add_parser("read").add_argument("key")
    for action in ("compress", "propose"):
        comp = commands.add_parser(action)
        comp.add_argument("key")
        comp.add_argument("--author", required=True)
        comp.add_argument("--agent", required=True)
    receipt = commands.add_parser("receipt", help="record an observed result, never execute it")
    receipt.add_argument("key")
    receipt.add_argument("--command", required=True)
    receipt.add_argument("--exit-code", required=True, type=int)
    receipt.add_argument("--revision", required=True)
    receipt.add_argument("--expected-digest", required=True,
                         help="required note digest binding when recording verification receipts")
    outcome = commands.add_parser("outcome")
    outcome.add_argument("key")
    outcome.add_argument("retrieval")
    outcome.add_argument("--requester", required=True)
    outcome.add_argument("--revision", required=True)
    outcome.add_argument("--require-issued", action="store_true",
                         help="deprecated no-op; issued retrieval binding is now always enforced")
    advice = commands.add_parser("advice")
    advice.add_argument("--revision", required=True)
    advice.add_argument("--require-issued", action="store_true",
                        help="deprecated no-op; issued retrieval binding is now always enforced")
    outcome.add_argument("result", choices=["helpful", "unused", "harmful"])
    commands.add_parser("status").add_argument("--revision", required=True)
    for name in ("search", "push", "pull"):
        query = commands.add_parser(name)
        query.add_argument("task")
        query.add_argument("--revision", required=True)
        query.add_argument("--condition", action="append", default=[])
        query.add_argument("--sphere", action="append", default=[])
        query.add_argument("--budget", type=int, default=400)
        query.add_argument("--threshold", type=float)
        query.add_argument("--hops", type=int, default=0)
        query.add_argument("--disable", action="append", default=[])
        query.add_argument("--width", type=int)
        query.add_argument("--limit", type=int)
        query.add_argument("--record-retrieval", help="persist issued retrieval ID for S5 outcome binding")
        query.add_argument("--requester", help="caller identity recorded with --record-retrieval")
    return root


def execute(args):
    if args.evidence:
        if not hasattr(args, "revision"):
            raise ValueError("evidence requires a revision-aware command")
        args.revision = evidence_revision(args.revision, args.evidence)
    vault = Vault(args.vault)
    match args.action:
        case "ingest":
            turns = json.load(sys.stdin, object_pairs_hook=unique)
            if not isinstance(turns, list):
                raise ValueError("expected a JSON turn array")
            return ingest(vault, turns, args.conversation, apply=args.apply)
        case "propose":
            log = json.load(sys.stdin, object_pairs_hook=unique)
            return asdict(propose(log, args.key, args.author, args.agent))
        case "write" | "compress":
            data = json.load(sys.stdin, object_pairs_hook=unique)
            note = (Note.from_dict(data) if args.action == "write"
                    else compress(args.key, data, args.author, args.agent))
            vault.write(note)
            return {"id": note.id, "digest": note.digest()}
        case "read":
            return asdict(vault.read(args.key))
        case "rebuild":
            return {"indexed": vault.rebuild(full_text=args.fts)}
        case "lookup":
            return vault.lookup(args.query, full_text=args.fts)
        case "receipt":
            return {"receipt": vault.receipt(args.key, args.revision, args.command, args.exit_code,
                                             expected_digest=args.expected_digest)}
        case "outcome":
            return {"outcome": vault.outcome(args.key, args.retrieval, args.result, args.requester,
                                             revision=args.revision, require_issued=True)}
        case "advice":
            return vault.advice(args.revision, require_issued=True)
        case "status":
            return vault.statuses(args.revision)
        case "search" | "pull" | "push":
            channel = "push" if args.action == "push" else "pull"
            res = search(vault, args.task, args.revision, conditions=args.condition,
                         spheres=args.sphere, threshold=args.threshold, budget=args.budget,
                         hops=args.hops, disabled=args.disable, limit=args.limit,
                         width=args.width, channel=channel)
            if args.record_retrieval:
                if not args.requester:
                    raise ValueError("--record-retrieval requires --requester")
                vault.issue_retrieval(
                    args.record_retrieval,
                    args.revision,
                    [c["id"] for c in res["cards"]],
                    args.requester,
                    channel=channel,
                )
                res["retrieval_id"] = args.record_retrieval
            return res
        case _:
            raise ValueError("unknown command")


def main() -> None:
    cli = parser()
    try:
        print(json.dumps(execute(cli.parse_args()), ensure_ascii=False, allow_nan=False))
    except (ValueError, TypeError, OSError, KeyError, sqlite3.Error) as error:
        cli.error(str(error))


if __name__ == "__main__":
    main()
