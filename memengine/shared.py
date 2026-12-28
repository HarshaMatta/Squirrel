"""One owner-operated service, private per-profile sockets, stdio MCP clients."""
from contextlib import ExitStack
from hashlib import sha256
import os
import secrets
import signal
import stat
import sys
import threading

from .notes import encode, safe_key
from .v2 import mcp, server


class Endpoint:
    """Only the server knows the grant. The caller cannot override it."""

    def __init__(self, service, grant):
        self._service = service
        self._grant = grant

    def call(self, token, operation, **params):
        if token != 'local' or 'squirrel_' + operation not in mcp.CATALOG:
            raise PermissionError()
        return self._service.call(self._grant, operation, **params)


def _prefix(user):
    return sha256(safe_key(user).encode()).hexdigest()[:16] + '-'


def _private(path, kind):
    info = path.lstat()
    if not kind(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise PermissionError('expected a private owner-only runtime and socket')


def connect(runtime, user):
    _private(runtime, stat.S_ISDIR)
    paths = list(runtime.glob(_prefix(user) + '*.sock'))
    if len(paths) != 1:
        raise PermissionError('no unique running endpoint for this identity')
    path = paths[0]
    _private(path, stat.S_ISSOCK)
    # Pin the random endpoint name for this process. A restart needs a new client.
    mcp.serve(mcp.Bridge(str(path), 'local'), sys.stdin.buffer, sys.stdout)
    return 0


def run(service, runtime, grants):
    """Caller holds the workspace lock and revokes grants on exit."""
    parent = runtime.parent.stat()
    if (parent.st_uid not in (0, os.getuid()) or
            (parent.st_mode & 0o022 and not parent.st_mode & stat.S_ISVTX)):
        raise PermissionError('use a trusted parent for the runtime directory')
    if any((p / '.git').exists() for p in runtime.resolve().parents):
        raise ValueError('choose a runtime outside Git')
    paths = [runtime / (_prefix(user) + secrets.token_hex(6) + '.sock') for user in grants]
    if any(len(os.fsencode(p)) >= 104 for p in paths):
        raise ValueError('runtime path too long for a Unix socket, use a short local path')
    stop = threading.Event()
    with ExitStack() as stack:
        for sig in (signal.SIGTERM, signal.SIGINT):
            previous = signal.signal(sig, lambda *_: stop.set())
            stack.callback(signal.signal, sig, previous)
        runtime.mkdir(mode=0o700)
        stack.callback(runtime.rmdir)
        _private(runtime, stat.S_ISDIR)
        listeners = []
        for path, grant in zip(paths, grants.values(), strict=True):
            listener = stack.enter_context(server.listen(path))
            stack.callback(path.unlink, missing_ok=True)
            path.chmod(0o600)
            listener.service = Endpoint(service, grant)
            listeners.append(listener)
        service.start()
        for listener in listeners:
            thread = threading.Thread(target=listener.serve_forever, args=(0.05,))
            thread.start()
            stack.callback(thread.join)
            stack.callback(listener.shutdown)
        print(encode(dict(ready=True, clients=len(grants))), flush=True)
        stop.wait()
    return 0
