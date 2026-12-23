"""Submit selected UTF-8 files through a local socket. Read a single grant from stdin."""
import argparse
import json
import sys
from pathlib import Path

from memengine.v2.ingestion import STRATEGIES
from memengine.v2.records import digest
from memengine.v2.server import request
from memengine.v2.sources import document, git_history, publish_history
from memengine.notes import encode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("socket", type=Path)
    parser.add_argument("source")
    parser.add_argument("kind", choices=["repository", "document", "conversation", "activity"])
    parser.add_argument("path")
    parser.add_argument("--strategy")
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--ref", default="HEAD")
    parser.add_argument("--history", type=int, default=1)
    parser.add_argument("--parent")
    args = parser.parse_args()
    if sys.stdin.isatty():
        parser.error("supply the grant over a private pipe")
    token = sys.stdin.readline().strip()
    if not token:
        parser.error("missing grant")
    strategy = args.strategy or STRATEGIES[args.kind][0]
    if strategy not in STRATEGIES[args.kind]:
        parser.error("unsupported strategy")

    def call(op, **fields):
        response = request(args.socket, token, op, **fields)
        if "error" in response:
            raise SystemExit(response["error"])
        return response["result"]

    if args.kind == "repository":
        versions = list(git_history(args.repo, args.path, args.ref, args.history))
        if args.history == 1:
            versions = versions[-1:]
        for result in publish_history(call, args.source, versions, args.parent, strategy):
            print(json.dumps(result), flush=True)
            if len(versions) > 1:
                # Finish historical excerpts before the next head supersedes the job.
                call("retrieve", source=args.source, mode="strong", timeout_ms=5000)
    else:
        fields = dict(source=args.source, kind=args.kind, strategy=strategy,
                      content=document(args.path)["content"], parent=args.parent)
        print(json.dumps(call("submit", key=digest(encode(fields).encode()), **fields)))


if __name__ == "__main__":
    main()
