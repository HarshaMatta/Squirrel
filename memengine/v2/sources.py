"""Client-side loaders. Paths and Git commands are never interpreted by the service."""
import re
import subprocess
from pathlib import Path

from ..notes import encode, safe_key, text
from .records import digest


def transcript(events):
    """Create a new original from structured input. Existing JSONL should be sent verbatim."""
    return "".join(encode(item) + "\n" for item in events)


def document(path):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError("expected a regular file")
    return dict(kind="document", content=text(path.read_bytes().decode()))


def git_history(root, path, ref="HEAD", limit=24):
    """One selected tracked path, oldest first, across Git-detected renames."""
    if not 1 <= limit <= 256 or any(p in ("", ".", "..") for p in path.split("/")):
        raise ValueError("invalid history selection")
    if any(ord(c) < 32 or c in '"\\' for c in path):
        raise ValueError("unsupported Git path")

    def git(*args):
        return subprocess.check_output(["git", "--no-pager", "--literal-pathspecs",
                                        "-c", "core.quotePath=false", "-C", str(root), *args],
                                       timeout=20)

    tip = git("rev-parse", "--verify", "--end-of-options", ref+"^{commit}").decode().strip()
    log = git("log", "-z", "--follow", "--no-ext-diff", "--format=%H", "--name-only",
              f"--max-count={limit}", tip, "--", path).split(b"\0")
    entries = [entry.decode().removeprefix("\n") for entry in log if entry]
    if not entries or len(entries) % 2:
        raise ValueError("missing or ambiguous path history")
    history = list(zip(entries[::2], entries[1::2]))
    if history[0][1] != path:
        raise ValueError("unexpected history")
    # A selected commit can postdate the last edit. Preserve the exact selection.
    if history[0][0] != tip:
        history.insert(0, (tip, path))
    for commit, name in reversed(history):
        if not re.fullmatch("[a-f0-9]{40}|[a-f0-9]{64}", commit):
            raise ValueError("invalid commit")
        entry = git("ls-tree", "-z", commit, "--", name)
        if not entry.startswith((b"100644 blob ", b"100755 blob ")):
            raise ValueError("expected a tracked regular file")
        blob = entry.split(b"\t", 1)[0].split()[2].decode()
        if int(git("cat-file", "-s", blob)) > 65536:
            raise ValueError("source too large")
        raw = git("cat-file", "blob", blob)
        yield dict(kind="repository", content=text(raw.decode()),
                   metadata=dict(path=name, commit=commit))


def publish_history(call, source, versions, parent=None, strategy="syntax"):
    """Replay a stable selection, or pass only new versions after the known parent."""
    safe_key(source)
    for version in versions:
        request = dict(source=source, parent=parent, strategy=strategy, **version)
        result = call("submit", key=digest(encode(request).encode()), **request)
        parent = result["revision"]
        yield result
