"""Local JSON-lines transport. The parent process owns the administrative pipes."""
import argparse
import json
import os
import socket
import socketserver
import sys
from contextlib import contextmanager
import threading
from pathlib import Path

from ..notes import encode, unique
from .service import Conflict, FreshnessUnavailable, Service, Unavailable

LIMIT = 1024 * 1024
ERRORS = {PermissionError: "denied", Unavailable: "unavailable", Conflict: "conflict",
          FreshnessUnavailable: "freshness_unavailable", ValueError: "invalid",
          TypeError: "invalid", KeyError: "invalid", RecursionError: "invalid"}


def dispatch(raw, handler):
    try:
        if len(raw) > LIMIT or not raw.endswith(b"\n"):
            raise ValueError()
        request = json.loads(raw, object_pairs_hook=unique)
        if not isinstance(request, dict):
            raise ValueError()
        return dict(result=handler(**request))
    except Exception as exc:
        return dict(error=ERRORS.get(type(exc), "internal"))


class Client(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(8)
        raw = self.rfile.readline(LIMIT+1)
        if not raw:
            return
        reply = dispatch(raw, self.server.service.call)
        self.wfile.write((encode(reply)+"\n").encode())


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = False


def request(path, token, operation, **params):
    with socket.socket(socket.AF_UNIX) as conn:
        conn.settimeout(8)
        conn.connect(str(path))
        conn.sendall((encode(dict(token=token, operation=operation, **params))+"\n").encode())
        with conn.makefile("rb") as stream:
            return json.loads(stream.readline())


@contextmanager
def listen(path):
    if path.is_socket() and not path.is_symlink():
        # A crashed server may leave its socket behind. Never replace a live listener.
        with socket.socket(socket.AF_UNIX) as probe:
            probe.settimeout(1)
            try:
                probe.connect(str(path))
            except ConnectionRefusedError:
                path.unlink()
            else:
                raise FileExistsError("socket is in use")
    with Server(str(path), Client) as server:
        yield server


def serve(root, path):
    def admin(operation, **args):
        commands = {"rights": service.set_rights, "delegate": service.delegate, "revoke": service.revoke,
                    "disclosure_rule": service.disclosure_rule, "retain_for": service.retain_for}
        return commands[operation](**args)

    parent = path.parent.stat()
    if parent.st_uid != os.getuid() or parent.st_mode & 0o077:
        raise PermissionError("private socket directory required")
    if path.resolve().is_relative_to(root.resolve()):
        raise ValueError("keep client socket outside service storage")
    with Service(root) as service, listen(path) as server:
        server.service = service
        try:
            os.chmod(path, 0o600)
            service.start()
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                print(encode({"ready": True}), flush=True)
                for line in sys.stdin.buffer:
                    print(encode(dispatch(line, admin)), flush=True)
            finally:
                server.shutdown()
                thread.join()
        finally:
            path.unlink(missing_ok=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("socket", type=Path)
    args = cli.parse_args()
    os.umask(0o077)
    serve(args.root, args.socket)
