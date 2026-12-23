"""Owner-only, offline V2 transfer. Inputs must already be authorized and sanitized."""
import argparse
import os
from pathlib import Path

from memengine.v2.legacy import migrate
from memengine.v2.storage import MarkdownStore, SQLiteStore


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("convert", "install", "export"))
    cli.add_argument("workspace")
    cli.add_argument("folder", type=Path)
    cli.add_argument("package", type=Path)
    cli.add_argument("--backend", choices=("markdown", "sqlite"), default="markdown")
    cli.add_argument("--policy", action="append", default=[])
    args = cli.parse_args()
    policies = set(args.policy)
    if args.action == "convert":
        if len(policies) != 1:
            cli.error("conversion requires one destination policy")
        package = migrate(args.folder, args.workspace, args.policy[0], policies=policies)
    else:
        backend = MarkdownStore if args.backend == "markdown" else SQLiteStore
        if args.action == "export" and not args.folder.is_dir():
            cli.error("missing snapshot")
        store = backend(args.folder, args.workspace)
        if args.action == "install":
            print("Installed" if store.install(args.package.read_bytes()) else "Already installed")
            return
        if not len(store):
            cli.error("missing or empty snapshot")
        package = store.dump(policies=policies)
    parent = args.package.parent.resolve()
    if any((p / ".git").exists() for p in (parent, *parent.parents)):
        cli.error("keep exports outside Git")
    with os.fdopen(os.open(args.package, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as stream:
        stream.write(package)
        stream.flush()
        os.fsync(stream.fileno())


if __name__ == "__main__":
    main()
