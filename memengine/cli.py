"""Developer CLI for a local Squirrel workspace.

The CLI is a thin local adapter over the existing V2 service
(``memengine.v2.service.Service``).  It is the owner control plane when it
provisions rights, and a scoped client for every memory operation: each
operation delegates a short lived grant, calls ``Service.call`` with that
grant, and revokes the grant afterwards.  No bearer token is written to disk,
printed, or passed on a command line.

Run as::

    python3.12 -m memengine.cli --help
"""
from __future__ import annotations

import argparse
import json
import os
import shlex
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .backup import BACKUP_FORMAT, BackupError, create_bundle, extract_bundle
from .notes import encode, safe_key, text
from .v2 import ingestion
from .v2.ranking import STRATEGIES
from .v2.records import digest
from .v2.service import (
    ACTIONS,
    STORE_TABLES,
    Conflict,
    FreshnessUnavailable,
    Service,
    Unavailable,
)

CONFIG_NAME = "workspace.json"
STORE_DIR = "private"
CONFIG_SCHEMA = 1
ENGINE_VERSION = "0.0.1"
AGENT_NAME = "squirrel-cli"
CLI_VERSION = "0.1"

# Stable process exit codes.  Tests and scripts must not depend on internal
# exception types.
EXIT_OK = 0
EXIT_ERROR = 1
EXIT_USAGE = 2
EXIT_WORKSPACE = 3
EXIT_DENIED = 4
EXIT_UNAVAILABLE = 5
EXIT_CONFLICT = 6
EXIT_PROCESSING = 7

MAX_DOCUMENT_BYTES = 65536
MAX_QUERY_LIMIT = 50
MAX_SOURCE_LIMIT = 200
# conversation/activity sources are private to one live grant in the engine;
# a one-shot CLI invocation cannot read them back, so the CLI exposes kinds
# that remain readable across processes.
CLI_SOURCE_KINDS = ("text", "document", "repository", "ranges")
NO_MATCH_QUERY = "squirrel-metadata-probe-no-assertion-matches-7f3a"

HANDOFF_SINGLE = ("title", "description", "objective", "next_action")
HANDOFF_LISTS = (
    "completed",
    "outstanding",
    "decisions",
    "evidence",
    "implementation_files",
    "defects",
    "failed_approaches",
    "verification_commands",
    "test_results",
    "constraints",
    "required_approvals",
    "source_revisions",
    "uncertainties",
)
HANDOFF_FIELDS = HANDOFF_SINGLE + HANDOFF_LISTS

# Field order for the readable handoff document.
DOC_SECTIONS = (
    ("description", "Description"),
    ("objective", "Objective"),
    ("completed", "Completed"),
    ("outstanding", "Outstanding"),
    ("decisions", "Decisions"),
    ("evidence", "Evidence"),
    ("implementation_files", "Implementation files"),
    ("defects", "Known defects"),
    ("failed_approaches", "Failed approaches"),
    ("verification_commands", "Verification commands"),
    ("test_results", "Test results (agent-reported)"),
    ("constraints", "Constraints"),
    ("required_approvals", "Required approvals"),
    ("source_revisions", "Source revisions"),
    ("uncertainties", "Uncertainties"),
    ("next_action", "Next action"),
)

# Claim label order and mapping.  Claims are attributed engine records; the
# label prefix is how `resume` reconstructs handoff sections.
CLAIM_FIELDS = (
    ("title", "Title"),
    ("description", "Description"),
    ("objective", "Objective"),
    ("completed", "Completed"),
    ("outstanding", "Outstanding"),
    ("decisions", "Decision"),
    ("evidence", "Evidence"),
    ("implementation_files", "File"),
    ("defects", "Defect"),
    ("failed_approaches", "Failed approach"),
    ("verification_commands", "Verification command"),
    ("test_results", "Test result (agent-reported)"),
    ("constraints", "Constraint"),
    ("required_approvals", "Approval required"),
    ("source_revisions", "Source revision"),
    ("uncertainties", "Uncertainty"),
    ("next_action", "Next action"),
)
FIELD_LABELS = dict(CLAIM_FIELDS)


class CliError(Exception):
    """Expected operational error with a stable code and exit status."""

    def __init__(self, code, message, exit_code=EXIT_ERROR):
        super().__init__(message)
        self.code = code
        self.message = message
        self.exit_code = exit_code


class _UsageError(Exception):
    """Argument parsing failure raised instead of argparse's SystemExit."""


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise _UsageError(message)


def workspace_identity(space, task, policy):
    return digest(f"{space}\0{task}\0{policy}".encode())[:16]


def _utc_now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _validate_key(value, name):
    try:
        return safe_key(value)
    except ValueError:
        raise CliError(
            "invalid_input",
            f"{name} must be a lowercase identifier of 1-64 characters "
            "using letters, digits, '_' or '-'",
            EXIT_USAGE,
        ) from None


def _validate_text(value, name):
    if not isinstance(value, str) or not value.strip():
        raise CliError("invalid_input", f"{name} must not be empty", EXIT_USAGE)
    try:
        text(value)
    except ValueError:
        raise CliError(
            "invalid_input",
            f"{name} was rejected by the engine (empty text, NUL, or possible credential)",
            EXIT_USAGE,
        ) from None
    return value


# ---------------------------------------------------------------------------
# Workspace configuration


class Workspace:
    def __init__(self, root, project, space, task, policy, workspace_id, created_at, schema=CONFIG_SCHEMA):
        self.root = root
        self.project = project
        self.space = space
        self.task = task
        self.policy = policy
        self.workspace_id = workspace_id
        self.created_at = created_at
        self.schema = schema

    @property
    def store(self):
        return self.root / STORE_DIR

    @property
    def config_path(self):
        return self.root / CONFIG_NAME

    def identity(self):
        return {
            "workspace_id": self.workspace_id,
            "project": self.project,
            "space": self.space,
            "task": self.task,
            "policy": self.policy,
            "schema": self.schema,
            "created_at": self.created_at,
        }


def _root_from_args(args, *, for_init=False, project=None):
    raw = getattr(args, "workspace", None)
    if raw is None:
        env = os.environ.get("SQUIRREL_WORKSPACE", "").strip()
        if env:
            raw = Path(env)
    if raw is None:
        if for_init:
            raw = Path.home() / ".squirrel" / "workspaces" / project
        else:
            raise CliError(
                "workspace_missing",
                "no workspace selected: pass --workspace DIR or set SQUIRREL_WORKSPACE",
                EXIT_USAGE,
            )
    return Path(raw).expanduser().absolute()


def _read_config(root):
    root = Path(root)
    config = root / CONFIG_NAME
    store = root / STORE_DIR
    if not config.exists() and not config.is_symlink():
        if store.exists():
            raise CliError(
                "workspace_conflict",
                f"existing storage exists at {store} without {CONFIG_NAME}; refusing to guess",
                EXIT_WORKSPACE,
            )
        raise CliError("not_initialized", f"workspace is not initialized: {root}", EXIT_WORKSPACE)
    if config.is_symlink() or not config.is_file():
        raise CliError("invalid_config", f"{CONFIG_NAME} must be a regular file", EXIT_WORKSPACE)
    try:
        raw = config.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise CliError("invalid_config", f"cannot read {CONFIG_NAME}: {exc}", EXIT_WORKSPACE) from None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise CliError("invalid_config", f"{CONFIG_NAME} is not valid JSON: {exc.msg}", EXIT_WORKSPACE) from None
    if not isinstance(data, dict):
        raise CliError("invalid_config", f"{CONFIG_NAME} must contain a JSON object", EXIT_WORKSPACE)
    if "schema" not in data:
        raise CliError("invalid_config", f"{CONFIG_NAME} is missing 'schema'", EXIT_WORKSPACE)
    if data.get("schema") != CONFIG_SCHEMA or type(data.get("schema")) is not int:
        raise CliError(
            "unsupported_schema",
            f"unsupported workspace schema {data.get('schema')!r}; this CLI supports schema {CONFIG_SCHEMA}",
            EXIT_WORKSPACE,
        )
    for field in ("project", "space", "task", "policy", "workspace_id"):
        value = data.get(field)
        if not isinstance(value, str) or not value:
            raise CliError("invalid_config", f"{CONFIG_NAME} is missing or has an invalid '{field}'", EXIT_WORKSPACE)
    for field in ("project", "space", "task", "policy"):
        try:
            safe_key(data[field])
        except ValueError:
            raise CliError("invalid_config", f"{CONFIG_NAME} has an invalid '{field}'", EXIT_WORKSPACE) from None
    if data["space"] != data["project"]:
        raise CliError("invalid_config", f"{CONFIG_NAME} has inconsistent project and space", EXIT_WORKSPACE)
    expected_id = workspace_identity(data["space"], data["task"], data["policy"])
    if data["workspace_id"] != expected_id:
        raise CliError("invalid_config", f"{CONFIG_NAME} has an inconsistent workspace identity", EXIT_WORKSPACE)
    created_at = data.get("created_at")
    if not isinstance(created_at, str) or not created_at:
        raise CliError("invalid_config", f"{CONFIG_NAME} is missing or has an invalid 'created_at'", EXIT_WORKSPACE)
    return Workspace(root, data["project"], data["space"], data["task"], data["policy"],
                     data["workspace_id"], created_at, data["schema"])


def _write_config(ws):
    payload = {
        "schema": CONFIG_SCHEMA,
        "workspace_id": ws.workspace_id,
        "project": ws.project,
        "space": ws.space,
        "task": ws.task,
        "policy": ws.policy,
        "created_at": ws.created_at,
    }
    tmp = ws.root / ".workspace.json.tmp"
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(encode(payload) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, ws.config_path)
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass


def load_workspace(root):
    return _read_config(root)


@contextmanager
def open_service(ws):
    store = ws.store
    if not store.exists():
        raise CliError(
            "workspace_unusable",
            f"workspace storage is missing: {store}; run init again to recover an empty workspace",
            EXIT_WORKSPACE,
        )
    try:
        service = Service(store)
    except BlockingIOError:
        raise CliError(
            "workspace_busy",
            "workspace is in use by another Squirrel process; stop the running service or retry",
            EXIT_WORKSPACE,
        ) from None
    except PermissionError:
        raise CliError(
            "workspace_unusable",
            f"workspace storage is not private or is inside a Git working tree: {store}",
            EXIT_WORKSPACE,
        ) from None
    except (OSError, sqlite3.Error) as exc:
        raise CliError("workspace_unusable", f"cannot open workspace storage: {exc}", EXIT_WORKSPACE) from None
    try:
        yield service
    finally:
        service.__exit__(None, None, None)


# ---------------------------------------------------------------------------
# Authorization helpers


def parse_permissions(raw):
    if raw is None:
        return []
    if isinstance(raw, (list, tuple)):
        parts = list(raw)
    else:
        value = str(raw).strip()
        if value.lower() in ("", "none"):
            return []
        parts = [part.strip() for part in value.split(",")]
    if any(not part for part in parts):
        raise CliError("invalid_input", "empty permission in list", EXIT_USAGE)
    if len(set(parts)) != len(parts):
        raise CliError("invalid_input", "duplicate permission", EXIT_USAGE)
    unknown = sorted(set(parts) - ACTIONS)
    if unknown:
        raise CliError(
            "invalid_input",
            f"unknown permission(s): {', '.join(unknown)}; allowed: {', '.join(sorted(ACTIONS))}",
            EXIT_USAGE,
        )
    return sorted(parts)


def _delegate(service, ws, user, permissions):
    _validate_key(user, "identity")
    try:
        return service.delegate(user, AGENT_NAME, ws.space, ws.task, ws.policy, permissions)
    except PermissionError:
        raise CliError(
            "denied",
            f"identity '{user}' is not authorized for permissions: {', '.join(permissions) or 'none'}",
            EXIT_DENIED,
        ) from None
    except ValueError as exc:
        raise CliError("invalid_input", str(exc), EXIT_USAGE) from None


@contextmanager
def authorized(service, ws, user, permissions):
    token = _delegate(service, ws, user, permissions)
    try:
        yield token
    finally:
        try:
            service.revoke(token)
        except (PermissionError, Unavailable, ValueError):
            # Cleanup of an ephemeral grant must not hide the operation result.
            pass


def _api(service, token, operation, **params):
    try:
        return service.call(token, operation, **params)
    except PermissionError:
        raise CliError("denied", f"permission denied for {operation}", EXIT_DENIED) from None
    except Unavailable:
        raise CliError("unavailable", f"{operation}: resource not found or not accessible", EXIT_UNAVAILABLE) from None
    except Conflict:
        raise CliError("conflict", f"{operation}: conflict (stale revision or duplicate key)", EXIT_CONFLICT) from None
    except FreshnessUnavailable:
        raise CliError(
            "not_ready",
            f"{operation}: evidence is stale or still processing; check status or retry",
            EXIT_PROCESSING,
        ) from None
    except (ValueError, TypeError, KeyError) as exc:
        raise CliError("invalid_input", f"{operation}: {exc}", EXIT_USAGE) from None


def _head(service, token, source):
    """Return (head_revision, version) using the authorized retrieve path."""
    result = _api(service, token, "retrieve", source=source, query=NO_MATCH_QUERY,
                  budget=1000, mode="progressive")
    return result["revision"], result["version"]


def _optional_head(service, token, source):
    try:
        return _head(service, token, source)
    except CliError as exc:
        if exc.code == "unavailable":
            return None
        raise


def _settle(service, token, job, limit=1000):
    """Drive the existing engine worker until this job reaches a final state."""
    state = None
    for _ in range(limit):
        state = _api(service, token, "job", job=job)
        if state["state"] in ("complete", "failed", "superseded"):
            return state
        if not service.run_one():
            return _api(service, token, "job", job=job)
    raise CliError("processing_failed", "background processing did not settle within the step limit",
                   EXIT_PROCESSING)


def _require_processed(state):
    if state["state"] == "complete":
        return
    detail = state.get("error") or "no detail"
    raise CliError(
        "processing_failed",
        f"source processing ended in state '{state['state']}' after {state.get('attempts', 0)} attempt(s): {detail}",
        EXIT_PROCESSING,
    )


# ---------------------------------------------------------------------------
# Init, grant, restrict


def cmd_init(args):
    project = _validate_key(args.project, "project")
    task = _validate_key(args.task, "task")
    policy = _validate_key(args.policy, "policy")
    root = _root_from_args(args, for_init=True, project=project)
    if root.is_symlink():
        raise CliError("workspace_conflict", f"workspace path must not be a symlink: {root}", EXIT_WORKSPACE)
    if root.exists() and not root.is_dir():
        raise CliError("workspace_conflict", f"workspace path is not a directory: {root}", EXIT_WORKSPACE)

    already = False
    created_root = not root.exists()
    if (root / CONFIG_NAME).exists() or (root / CONFIG_NAME).is_symlink():
        existing = _read_config(root)
        if (existing.project, existing.task, existing.policy) != (project, task, policy):
            raise CliError(
                "workspace_conflict",
                f"workspace {root} is already initialized for project '{existing.project}' "
                f"(task '{existing.task}', policy '{existing.policy}'); refusing to overwrite",
                EXIT_WORKSPACE,
            )
        ws = existing
        already = True
    else:
        if root.exists():
            try:
                entries = list(root.iterdir())
            except OSError as exc:
                raise CliError("workspace_unusable", f"cannot inspect workspace directory: {exc}", EXIT_WORKSPACE) from None
            if entries:
                raise CliError(
                    "workspace_conflict",
                    f"workspace directory is not empty and is not a Squirrel workspace: {root}",
                    EXIT_WORKSPACE,
                )
        try:
            root.mkdir(parents=True, exist_ok=True)
            os.chmod(root, 0o700)
        except OSError as exc:
            raise CliError("workspace_unusable", f"cannot create workspace directory: {exc}", EXIT_WORKSPACE) from None
        ws = Workspace(root, project, project, task, policy,
                       workspace_identity(project, task, policy), _utc_now())

    store = ws.store
    if store.is_symlink():
        raise CliError("workspace_conflict", f"storage path must not be a symlink: {store}", EXIT_WORKSPACE)
    if store.exists() and not store.is_dir():
        raise CliError("workspace_conflict", f"storage path is not a directory: {store}", EXIT_WORKSPACE)
    created_store = not store.exists()
    try:
        if not store.exists():
            store.mkdir(mode=0o700)
        if (store.stat().st_mode & 0o077) != 0:
            os.chmod(store, 0o700)
    except OSError as exc:
        raise CliError("workspace_unusable", f"cannot prepare private storage: {exc}", EXIT_WORKSPACE) from None

    # Opening through the real Service creates the schema and enforces the
    # existing private-directory and outside-Git checks.  No data is invented.
    try:
        with Service(store):
            pass
    except (PermissionError, OSError, sqlite3.Error) as exc:
        # Do not leave empty directories behind when initialization fails.
        if created_store:
            try:
                store.rmdir()
            except OSError:
                pass
        if created_root:
            try:
                root.rmdir()
            except OSError:
                pass
        if isinstance(exc, PermissionError):
            message = f"private storage is rejected by the engine (permissions or inside a Git working tree): {store}"
        else:
            message = f"cannot initialize storage: {exc}"
        raise CliError("workspace_unusable", message, EXIT_WORKSPACE) from None

    if not already:
        _write_config(ws)
    # The owner identity is the only identity seeded, and only when no rights
    # row exists yet (fresh store or an empty store recreated by init).  An
    # existing owner rights row, including one set to no permissions, is never
    # overwritten.  Other identities receive rights only via `grant`.
    with open_service(ws) as service:
        existing_rights = service.one(
            "SELECT 1 FROM rights WHERE user=? AND space=? AND task=? AND policy=?",
            "owner", ws.space, ws.task, ws.policy)
        if not existing_rights:
            service.set_rights("owner", ws.space, ws.task, ws.policy,
                               ["read", "submit", "contribute", "restrict", "delete"])

    quoted = shlex.quote(str(root))
    return {
        "ok": True,
        "command": "init",
        "initialized": True,
        "already_initialized": already,
        "workspace": ws.identity(),
        "storage": {"backend": "sqlite", "private": True},
        "next_command": f"python3.12 -m memengine.cli --workspace {quoted} status",
    }


def cmd_grant(args):
    user = _validate_key(args.user, "identity")
    permissions = parse_permissions(args.permissions)
    root = _root_from_args(args)
    ws = load_workspace(root)
    with open_service(ws) as service:
        service.set_rights(user, ws.space, ws.task, ws.policy, permissions)
    return {
        "ok": True,
        "command": "grant",
        "user": user,
        "permissions": permissions,
        "workspace": ws.identity(),
        "note": "empty permissions revoke the identity's access on subsequent operations",
    }


def cmd_restrict(args):
    source = _validate_key(args.source, "source")
    root = _root_from_args(args)
    ws = load_workspace(root)
    with open_service(ws) as service:
        with authorized(service, ws, args.user, ["read", "restrict"]) as token:
            _, version = _head(service, token, source)
            result = _api(service, token, "restrict", source=source, version=version)
    return {
        "ok": True,
        "command": "restrict",
        "source": source,
        "version": result["version"],
        "previous_version": version,
        "restricted": True,
        "restricted_by": args.user,
        "visibility": "visible only to the source's original owner identity",
    }


# ---------------------------------------------------------------------------
# Lifecycle: delete, export/backup, verify, restore


def _bundle_file(raw_path):
    path = Path(raw_path).expanduser().absolute()
    if not path.exists() and not path.is_symlink():
        raise CliError("unavailable", f"backup bundle not found: {path}", EXIT_UNAVAILABLE)
    if path.is_symlink() or not path.is_file():
        raise CliError("invalid_backup", f"backup bundle must be a regular non-symlink file: {path}",
                       EXIT_USAGE)
    return path


def _load_bundle(bundle_path, staging_root):
    try:
        result = extract_bundle(bundle_path, staging_root)
    except BackupError as exc:
        raise CliError("invalid_backup", str(exc), EXIT_USAGE) from None
    try:
        staged = _read_config(staging_root)
    except CliError as exc:
        raise CliError("invalid_backup", f"backup workspace.json is invalid: {exc.message}",
                       EXIT_USAGE) from None
    if staged.identity() != result["manifest"]["workspace"]:
        raise CliError("invalid_backup",
                       "backup manifest workspace does not match workspace.json", EXIT_USAGE)
    return staged, result


def cmd_delete(args):
    source = _validate_key(args.source, "source")
    if not args.yes:
        raise CliError(
            "invalid_input",
            "delete is destructive and cannot be undone without a backup; pass --yes to confirm",
            EXIT_USAGE,
        )
    root = _root_from_args(args)
    ws = load_workspace(root)
    with open_service(ws) as service:
        with authorized(service, ws, args.user, ["read", "delete"]) as token:
            revision, version = _head(service, token, source)
            result = _api(service, token, "delete", source=source, version=version,
                          retain=bool(args.retain))
    return {
        "ok": True,
        "command": "delete",
        "source": source,
        "previous_revision": revision,
        "previous_version": version,
        "version": result["version"],
        "deleted": True,
        "retained_dependencies": bool(args.retain),
        "note": "hard-deleted source data and derivatives; source name remains a tombstone "
                "and cannot be reused without restoring a backup",
    }


def cmd_export(args):
    root = _root_from_args(args)
    ws = load_workspace(root)
    output = Path(args.path).expanduser().absolute()
    if output.exists() or output.is_symlink():
        raise CliError("conflict", f"refusing to overwrite existing path: {output}", EXIT_CONFLICT)
    parent = output.parent
    if not parent.is_dir():
        raise CliError("invalid_input", f"backup output directory does not exist: {parent}", EXIT_USAGE)
    try:
        if output.resolve().is_relative_to(ws.root.resolve()):
            raise CliError("invalid_input", "backup output must be outside the workspace directory",
                           EXIT_USAGE)
    except OSError as exc:
        raise CliError("invalid_input", f"cannot resolve backup output path: {exc}", EXIT_USAGE) from None
    with open_service(ws) as service:
        try:
            result = create_bundle(ws, service.db, output, created_at=_utc_now())
        except FileExistsError:
            raise CliError("conflict", f"refusing to overwrite existing path: {output}",
                           EXIT_CONFLICT) from None
        except FileNotFoundError as exc:
            raise CliError("invalid_input", f"backup output directory does not exist: {exc}",
                           EXIT_USAGE) from None
        except (BackupError, OSError) as exc:
            raise CliError("workspace_unusable", f"cannot create backup bundle: {exc}",
                           EXIT_WORKSPACE) from None
    return {
        "ok": True,
        "command": args.command,
        "exported": True,
        "format": BACKUP_FORMAT,
        "created_at": result["manifest"]["created_at"],
        "workspace": ws.identity(),
        "path": str(output),
        "sha256": result["sha256"],
        "size": result["size"],
        "files": result["manifest"]["files"],
        "sqlite": result["manifest"]["sqlite"],
        "note": "full owner-level backup bundle (unencrypted); includes all workspace memory, "
                "rights and audit metadata; keep the file owner-only",
    }


def cmd_verify(args):
    bundle = _bundle_file(args.bundle)
    with tempfile.TemporaryDirectory(prefix="squirrel-verify-") as stage:
        staged, result = _load_bundle(bundle, Path(stage))
    return {
        "ok": True,
        "command": "verify",
        "valid": True,
        "format": result["manifest"]["format"],
        "created_at": result["manifest"]["created_at"],
        "workspace": staged.identity(),
        "bundle": {
            "path": str(bundle),
            "sha256": result["bundle_sha256"],
            "size": result["bundle_size"],
        },
        "files": result["manifest"]["files"],
        "sqlite": result["sqlite"],
    }


def _missing_parents(root):
    missing = []
    ancestor = root.parent
    while not ancestor.exists() and ancestor != ancestor.parent:
        missing.append(ancestor)
        ancestor = ancestor.parent
    return missing


def cmd_restore(args):
    bundle = _bundle_file(args.bundle)
    root = _root_from_args(args)
    if root.is_symlink():
        raise CliError("workspace_conflict", f"target workspace must not be a symlink: {root}",
                       EXIT_WORKSPACE)
    if root.exists() and not root.is_dir():
        raise CliError("workspace_conflict", f"target workspace is not a directory: {root}",
                       EXIT_WORKSPACE)
    try:
        nonempty = root.exists() and any(root.iterdir())
        resolved = root.resolve()
    except OSError as exc:
        raise CliError("workspace_unusable", f"cannot inspect target workspace: {exc}",
                       EXIT_WORKSPACE) from None
    if nonempty:
        raise CliError("workspace_conflict",
                       f"target workspace is not empty; restore never overwrites an existing workspace: {root}",
                       EXIT_WORKSPACE)
    if any((parent / ".git").exists() for parent in (resolved, *resolved.parents)):
        raise CliError("workspace_unusable",
                       f"target workspace is inside a Git working tree: {root}", EXIT_WORKSPACE)

    with tempfile.TemporaryDirectory(prefix="squirrel-restore-") as stage:
        staged, result = _load_bundle(bundle, Path(stage))
        config_bytes = (Path(stage) / CONFIG_NAME).read_bytes()
        db_source = Path(stage) / STORE_DIR / "service.sqlite"
        created_parents = _missing_parents(root)
        created_root = not root.exists()
        prior_mode = None
        try:
            if root.exists():
                prior_mode = root.stat().st_mode & 0o777
        except OSError as exc:
            raise CliError("workspace_unusable", f"cannot inspect target workspace: {exc}",
                           EXIT_WORKSPACE) from None
        store = root / STORE_DIR
        config_path = root / CONFIG_NAME
        created_store = False
        config_written = False
        db_path = store / "service.sqlite"
        db_written = False
        try:
            root.mkdir(parents=True, exist_ok=True)
            os.chmod(root, 0o700)
            store.mkdir(mode=0o700)
            os.chmod(store, 0o700)
            created_store = True
            with open(config_path, "xb") as handle:
                handle.write(config_bytes)
            config_written = True
            os.chmod(config_path, 0o600)
            with open(db_source, "rb") as source, open(db_path, "xb") as handle:
                shutil.copyfileobj(source, handle, 1024 * 1024)
            db_written = True
            os.chmod(db_path, 0o600)
            # Let the real Service enforce private-directory, outside-Git and
            # schema acceptance; this may normalize interrupted job states.
            with Service(store):
                pass
        except BaseException as exc:  # cleanup partial restore, then report stably
            if db_written:
                try:
                    db_path.unlink()
                except OSError:
                    pass
            if config_written:
                try:
                    config_path.unlink()
                except OSError:
                    pass
            if created_store:
                shutil.rmtree(store, ignore_errors=True)
            if created_root:
                try:
                    root.rmdir()
                except OSError:
                    pass
            elif prior_mode is not None:
                try:
                    os.chmod(root, prior_mode)
                except OSError:
                    pass
            for parent in created_parents:
                try:
                    parent.rmdir()
                except OSError:
                    break
            if isinstance(exc, (CliError, KeyboardInterrupt)):
                raise
            if isinstance(exc, PermissionError):
                message = (f"cannot restore into target: storage is not private or is inside a Git "
                           f"working tree: {store}")
            elif isinstance(exc, (OSError, sqlite3.Error)):
                message = f"cannot restore workspace: {exc}"
            else:
                message = f"cannot restore workspace: {exc}"
            raise CliError("workspace_unusable", message, EXIT_WORKSPACE) from None
    return {
        "ok": True,
        "command": "restore",
        "restored": True,
        "target": str(root),
        "workspace": staged.identity(),
        "bundle": {
            "path": str(bundle),
            "sha256": result["bundle_sha256"],
            "size": result["bundle_size"],
        },
        "files": result["manifest"]["files"],
        "sqlite": result["sqlite"],
        "note": "restored into a fresh target; an existing workspace is never overwritten",
    }


# ---------------------------------------------------------------------------
# Remember


def _read_document(path_value):
    path = Path(path_value).expanduser()
    if path.is_symlink():
        raise CliError("invalid_input", "--file must not be a symlink", EXIT_USAGE)
    if not path.exists() or not path.is_file():
        raise CliError("invalid_input", f"--file is not a regular file: {path}", EXIT_USAGE)
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise CliError("invalid_input", f"cannot inspect --file: {exc}", EXIT_USAGE) from None
    if size > MAX_DOCUMENT_BYTES:
        raise CliError("invalid_input", f"--file is {size} bytes; maximum is {MAX_DOCUMENT_BYTES} bytes", EXIT_USAGE)
    if size == 0:
        raise CliError("invalid_input", "--file is empty", EXIT_USAGE)
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise CliError("invalid_input", f"cannot read --file: {exc}", EXIT_USAGE) from None
    try:
        content = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise CliError("invalid_input", "--file must be valid UTF-8 text", EXIT_USAGE) from None
    if "\x00" in content:
        raise CliError("invalid_input", "--file contains NUL bytes", EXIT_USAGE)
    return content


def cmd_remember(args):
    if (args.text is None) == (args.file is None):
        raise CliError("invalid_input", "supply either positional TEXT or --file PATH (not both)", EXIT_USAGE)
    if args.file is not None:
        content = _read_document(args.file)
        default_kind = "document"
    else:
        content = args.text
        default_kind = "text"
    _validate_text(content, "content")
    if len(content.encode("utf-8")) > MAX_DOCUMENT_BYTES:
        raise CliError("invalid_input", f"content exceeds {MAX_DOCUMENT_BYTES} bytes", EXIT_USAGE)
    kind = args.kind or default_kind
    strategy = args.strategy
    if strategy is not None and strategy not in ingestion.STRATEGIES[kind]:
        raise CliError("invalid_input",
                       f"strategy '{strategy}' is not supported for kind '{kind}'; "
                       f"allowed: {', '.join(ingestion.STRATEGIES[kind])}", EXIT_USAGE)
    metadata = {}
    if args.metadata is not None:
        from .cli_metadata import parse_metadata

        try:
            metadata = parse_metadata(args.metadata, MAX_DOCUMENT_BYTES)
        except ValueError as exc:
            raise CliError("invalid_input", f"invalid --metadata: {exc}", EXIT_USAGE) from None
    effective_strategy = strategy or ingestion.STRATEGIES[kind][0]

    if args.replace and args.parent:
        raise CliError("invalid_input", "use either --replace or --parent, not both", EXIT_USAGE)

    # The service validates repository changes with the current parent inside the submit transaction.
    compare_parent = (args.replace or args.parent) and kind == "repository" and effective_strategy == "changes"
    if not compare_parent:
        try:
            ingestion.plan(content, kind, effective_strategy, metadata)
        except ValueError as exc:
            raise CliError(
                "invalid_input",
                f"content or metadata is not valid for kind '{kind}' strategy '{effective_strategy}': {exc}",
                EXIT_USAGE,
            ) from None

    source = _validate_key(args.source, "source") if args.source else None
    if source is None:
        source = "note-" + digest(content.encode("utf-8"))[:16]

    root = _root_from_args(args)
    ws = load_workspace(root)
    with open_service(ws) as service:
        with authorized(service, ws, args.user, ["read", "submit"]) as token:
            parent = args.parent
            if args.parent:
                _validate_key(args.parent, "parent")
            if args.replace:
                head = _optional_head(service, token, source)
                if head is None:
                    raise CliError("unavailable", f"source '{source}' does not exist; omit --replace to create it",
                                   EXIT_UNAVAILABLE)
                parent = head[0]
            request = {
                "command": "remember", "source": source, "parent": parent,
                "kind": kind, "strategy": strategy, "content": content,
            }
            if args.metadata is not None:
                request["metadata"] = metadata
            key = args.key or digest(encode(request).encode())[:40]
            _validate_key(key, "key")
            params = dict(source=source, key=key, parent=parent, content=content, kind=kind)
            if strategy is not None:
                params["strategy"] = strategy
            if args.metadata is not None:
                params["metadata"] = metadata
            submitted = _api(service, token, "submit", **params)
            state = _settle(service, token, submitted["job"])
            if state["state"] != "complete":
                raise CliError(
                    "processing_failed",
                    f"source '{source}' was submitted as revision {submitted['revision']} but processing "
                    f"ended in state '{state['state']}': {state.get('error') or 'no detail'}",
                    EXIT_PROCESSING,
                )
    result = {
        "ok": True,
        "command": "remember",
        "source": source,
        "revision": submitted["revision"],
        "parent": parent,
        "version": submitted["version"],
        "job": submitted["job"],
        "processing": "complete",
        "kind": kind,
        "strategy": effective_strategy,
        "attribution": {"user": args.user, "agent": AGENT_NAME, "status": "attributed"},
    }
    if args.metadata is not None:
        result["metadata"] = metadata
    return result


# ---------------------------------------------------------------------------
# Search


def _run_search(service, token, *, query, budget, strategy, mode, timeout_ms, conditions,
                limit, source_filter=None):
    params = dict(query=query, budget=budget, strategy=strategy, allocation="adaptive",
                  mode=mode, timeout_ms=timeout_ms)
    if conditions:
        params["conditions"] = list(conditions)
    raw = _api(service, token, "search", **params)
    raw_items = list(raw.get("items", []))
    session = raw.get("session")
    matching = raw_items
    if source_filter is not None:
        matching = [item for item in raw_items if item.get("source") == source_filter]
    selected = matching[:limit]
    items = []
    for original in selected:
        card = dict(original)
        if "ref" in card:
            try:
                expanded = _api(service, token, "expand", session=session, ref=card["ref"])
                card["expanded_evidence"] = expanded.get("evidence")
                card["expansion_status"] = expanded.get("status")
            except CliError as exc:
                if exc.code in ("invalid_input", "unavailable"):
                    card["expansion_status"] = "insufficient_budget" if exc.code == "invalid_input" else "unavailable_or_changed"
                else:
                    raise
        items.append(card)
    result = {
        "ok": True,
        "command": "search",
        "status": raw.get("status"),
        "items": items,
        "warnings": raw.get("warnings", []),
        "truncated": bool(raw.get("truncated", False)),
        "remaining": raw.get("remaining"),
        "query": query,
        "strategy": strategy,
        "mode": mode,
        "budget": budget,
        "limit": limit,
        "limit_truncated": len(matching) > len(selected),
    }
    if source_filter is not None:
        result["source_filter"] = source_filter
        result["source_filter_matches"] = len(matching)
        result["source_filter_removed"] = len(raw_items) - len(matching)
    return result


def cmd_search(args):
    query = _validate_text(args.query, "query")
    if args.limit < 1 or args.limit > MAX_QUERY_LIMIT:
        raise CliError("invalid_input", f"--limit must be between 1 and {MAX_QUERY_LIMIT}", EXIT_USAGE)
    if not 1 <= args.budget <= 999999:
        raise CliError("invalid_input", "--budget must be between 1 and 999999", EXIT_USAGE)
    if not 0 <= args.timeout_ms <= 5000:
        raise CliError("invalid_input", "--timeout-ms must be between 0 and 5000", EXIT_USAGE)
    conditions = []
    for value in args.condition or []:
        _validate_text(value, "condition")
        conditions.append(value)
    source = _validate_key(args.source, "source") if args.source else None
    root = _root_from_args(args)
    ws = load_workspace(root)
    with open_service(ws) as service:
        with authorized(service, ws, args.user, ["read"]) as token:
            result = _run_search(
                service, token, query=query, budget=args.budget, strategy=args.strategy,
                mode=args.mode, timeout_ms=args.timeout_ms, conditions=conditions,
                limit=args.limit, source_filter=source,
            )
    return result


# ---------------------------------------------------------------------------
# Handoff and resume


def _empty_handoff_fields():
    fields = {key: None for key in HANDOFF_SINGLE}
    fields.update({key: [] for key in HANDOFF_LISTS})
    return fields


def _load_handoff_spec(path_value):
    path = Path(path_value).expanduser()
    if path.is_symlink() or not path.exists() or not path.is_file():
        raise CliError("invalid_input", f"--spec is not a regular file: {path}", EXIT_USAGE)
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise CliError("invalid_input", f"cannot read --spec: {exc}", EXIT_USAGE) from None
    if len(raw) > MAX_DOCUMENT_BYTES:
        raise CliError("invalid_input", f"--spec exceeds {MAX_DOCUMENT_BYTES} bytes", EXIT_USAGE)
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CliError("invalid_input", f"--spec must be UTF-8 JSON: {exc}", EXIT_USAGE) from None
    if not isinstance(data, dict):
        raise CliError("invalid_input", "--spec must contain a JSON object", EXIT_USAGE)
    unknown = sorted(set(data) - set(HANDOFF_FIELDS))
    if unknown:
        raise CliError("invalid_input", f"--spec has unknown fields: {', '.join(unknown)}", EXIT_USAGE)
    fields = _empty_handoff_fields()
    for key, value in data.items():
        if key in HANDOFF_SINGLE:
            if not isinstance(value, str):
                raise CliError("invalid_input", f"--spec field '{key}' must be a string", EXIT_USAGE)
            fields[key] = value
        else:
            if isinstance(value, str):
                values = [value]
            elif isinstance(value, list) and all(isinstance(item, str) for item in value):
                values = list(value)
            else:
                raise CliError("invalid_input", f"--spec field '{key}' must be a string or list of strings",
                               EXIT_USAGE)
            fields[key] = values
    return fields


def _collect_handoff_fields(args):
    fields = _empty_handoff_fields()
    if args.spec:
        fields = _load_handoff_spec(args.spec)
    for key in HANDOFF_SINGLE:
        value = getattr(args, key)
        if value is not None:
            fields[key] = value
    flag_map = {
        "completed": args.completed,
        "outstanding": args.outstanding,
        "decisions": args.decision,
        "evidence": args.evidence,
        "implementation_files": args.implementation_file,
        "defects": args.defect,
        "failed_approaches": args.failed_approach,
        "verification_commands": args.verification,
        "test_results": args.test_result,
        "constraints": args.constraint,
        "required_approvals": args.approval,
        "source_revisions": args.source_revision,
        "uncertainties": args.uncertainty,
    }
    for key, values in flag_map.items():
        if values:
            fields[key] = list(fields[key]) + list(values)
    for key in HANDOFF_SINGLE:
        if fields[key] is not None:
            _validate_text(fields[key], key)
    for key in HANDOFF_LISTS:
        cleaned = []
        for index, value in enumerate(fields[key]):
            _validate_text(value, f"{key}[{index}]")
            cleaned.append(value)
        if len(cleaned) > 64:
            raise CliError("invalid_input", f"field '{key}' accepts at most 64 items", EXIT_USAGE)
        fields[key] = cleaned
    if not fields["title"]:
        fields["title"] = "Handoff"
    if not any(fields[key] is not None for key in HANDOFF_SINGLE if key != "title") and not any(
            fields[key] for key in HANDOFF_LISTS):
        raise CliError(
            "invalid_input",
            "handoff requires at least one content field (for example --objective, --completed, "
            "--outstanding, --decision, --next, or --spec)",
            EXIT_USAGE,
        )
    return fields


def _render_handoff_document(ws, fields):
    lines = [f"# Handoff: {fields['title']}", "",
             "- schema: squirrel.handoff.v1",
             f"- task: {ws.task}", ""]
    for key, heading in DOC_SECTIONS:
        value = fields[key]
        if not value:
            continue
        lines.append(f"## {heading}")
        if isinstance(value, list):
            lines.extend(f"- {item}" for item in value)
        else:
            lines.append(value)
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _handoff_assertions(fields):
    assertions = []
    for key, label in CLAIM_FIELDS:
        value = fields[key]
        if not value:
            continue
        values = value if isinstance(value, list) else [value]
        for item in values:
            assertion = f"{label}: {item}"
            _validate_text(assertion, "handoff claim")
            if len(encode([assertion, []]).encode("utf-8")) > MAX_DOCUMENT_BYTES:
                raise CliError("invalid_input", "a handoff claim exceeds the engine size limit", EXIT_USAGE)
            assertions.append(assertion)
    if len(assertions) > 128:
        raise CliError("invalid_input", "handoff has more than 128 claims; consolidate list items", EXIT_USAGE)
    return assertions


def cmd_handoff(args):
    source = _validate_key(args.handoff_source, "handoff-source")
    fields = _collect_handoff_fields(args)
    root = _root_from_args(args)
    ws = load_workspace(root)
    document = _render_handoff_document(ws, fields)
    try:
        text(document)
    except ValueError:
        raise CliError("invalid_input", "handoff document was rejected by the engine "
                       "(empty, NUL, or possible credential)", EXIT_USAGE) from None
    if len(document.encode("utf-8")) > MAX_DOCUMENT_BYTES:
        raise CliError("invalid_input", f"handoff document exceeds {MAX_DOCUMENT_BYTES} bytes", EXIT_USAGE)
    assertions = _handoff_assertions(fields)

    with open_service(ws) as service:
        with authorized(service, ws, args.user, ["read", "submit", "contribute"]) as token:
            head = _optional_head(service, token, source)
            parent = head[0] if head else None
            existing = set()
            if head is not None:
                previous = _api(service, token, "retrieve", source=source, query="",
                                budget=200000, mode="strong")
                existing = {claim["assertion"] for claim in previous.get("claims", [])
                            if claim.get("freshness") == "current"}
            request = {"command": "handoff", "source": source, "parent": parent, "content": document}
            submit_key = digest(encode(request).encode())[:40]
            submitted = _api(service, token, "submit", source=source, key=submit_key,
                             parent=parent, content=document, kind="document")
            state = _settle(service, token, submitted["job"])
            if state["state"] != "complete":
                raise CliError(
                    "processing_failed",
                    f"handoff source '{source}' was submitted as revision {submitted['revision']} but "
                    f"processing ended in state '{state['state']}': {state.get('error') or 'no detail'}",
                    EXIT_PROCESSING,
                )
            revision = submitted["revision"]
            if revision != parent:
                existing = set()
            contributed = []
            reused = 0
            for assertion in assertions:
                if assertion in existing:
                    reused += 1
                    continue
                claim_key = digest(encode({"command": "handoff-claim", "source": source,
                                           "revision": revision, "assertion": assertion}).encode())[:40]
                receipt = _api(service, token, "contribute", source=source, revision=revision,
                               key=claim_key, assertion=assertion, conditions=[])
                contributed.append({"receipt": receipt["receipt"], "assertion": assertion})
    return {
        "ok": True,
        "command": "handoff",
        "source": source,
        "revision": revision,
        "parent": parent,
        "version": submitted["version"],
        "job": submitted["job"],
        "processing": "complete",
        "title": fields["title"],
        "claims": contributed,
        "reused_claims": reused,
        "attribution": {
            "status": "attributed",
            "note": "Handoff claims are agent-reported assertions, not independently verified results.",
        },
    }


def _parse_handoff_claims(claims):
    # The engine returns current claims before stale ones, each in reverse
    # insertion order.  Restore the order in which handoff fields were written
    # so the reconstructed lists match the sender's order.
    fields = _empty_handoff_fields()
    current_assertions = {claim.get("assertion", "") for claim in claims
                          if claim.get("freshness") == "current"}
    stale = []
    other = []
    for claim in reversed(list(claims)):
        assertion = claim.get("assertion", "")
        if claim.get("freshness") != "current":
            # A restated field keeps the same assertion text at the new head.
            # Its old-revision copy is history, not a superseded statement.
            if assertion in current_assertions:
                continue
            stale.append({
                "revision": claim.get("revision"),
                "assertion": assertion,
                "freshness": claim.get("freshness"),
                "validity": claim.get("validity"),
            })
            continue
        matched = None
        for key, label in CLAIM_FIELDS:
            prefix = label + ": "
            if assertion.startswith(prefix):
                matched = (key, assertion[len(prefix):])
                break
        if matched is None:
            other.append(assertion)
            continue
        key, value = matched
        if key in HANDOFF_SINGLE:
            if fields[key] is None:
                fields[key] = value
            else:
                other.append(assertion)
        else:
            fields[key].append(value)
    # De-duplicate repeated claims while preserving order.
    for key in HANDOFF_LISTS:
        seen = set()
        unique = []
        for value in fields[key]:
            if value not in seen:
                seen.add(value)
                unique.append(value)
        fields[key] = unique
    return fields, stale, other


def _unavailable_fields(fields):
    missing = []
    for key in HANDOFF_SINGLE:
        if not fields[key]:
            missing.append(key)
    for key in HANDOFF_LISTS:
        if not fields[key]:
            missing.append(key)
    return missing


def cmd_resume(args):
    if args.limit < 1 or args.limit > MAX_QUERY_LIMIT:
        raise CliError("invalid_input", f"--limit must be between 1 and {MAX_QUERY_LIMIT}", EXIT_USAGE)
    if not 1 <= args.budget <= 999999:
        raise CliError("invalid_input", "--budget must be between 1 and 999999", EXIT_USAGE)
    if args.query is not None:
        _validate_text(args.query, "query")
    source = _validate_key(args.handoff_source, "handoff-source")
    root = _root_from_args(args)
    ws = load_workspace(root)
    warnings = []
    related = None
    with open_service(ws) as service:
        with authorized(service, ws, args.user, ["read"]) as token:
            raw = None
            availability = "unavailable"
            try:
                raw = _api(service, token, "retrieve", source=source, query="",
                           budget=200000, mode="progressive")
                availability = "found"
            except CliError as exc:
                if exc.code != "unavailable":
                    raise
            fields = _empty_handoff_fields()
            stale, other = [], []
            if raw is not None:
                fields, stale, other = _parse_handoff_claims(raw.get("claims", []))
                if raw.get("truncated"):
                    warnings.append("handoff_claims_truncated")
                if raw.get("processing") not in (None, "complete"):
                    warnings.append("handoff_processing_incomplete")
            if args.query is not None:
                related = _run_search(
                    service, token, query=args.query, budget=args.budget, strategy="lexical",
                    mode="strong", timeout_ms=1000, conditions=None, limit=args.limit,
                )
            version = raw.get("version") if raw else None
            revision = raw.get("revision") if raw else None
            processing = raw.get("processing") if raw else None
            freshness = raw.get("freshness") if raw else None
    handoff = {
        "available": raw is not None,
        "source": source,
        "revision": revision,
        "version": version,
        "processing": processing,
        "freshness": freshness,
        "title": fields["title"],
        "description": fields["description"],
        "objective": fields["objective"],
        "decisions": fields["decisions"],
        "completed": fields["completed"],
        "outstanding": fields["outstanding"],
        "blockers": {
            "defects": fields["defects"],
            "uncertainties": fields["uncertainties"],
        },
        "constraints": fields["constraints"],
        "required_approvals": fields["required_approvals"],
        "evidence": fields["evidence"],
        "source_revisions": fields["source_revisions"],
        "implementation_files": fields["implementation_files"],
        "failed_approaches": fields["failed_approaches"],
        "verification_commands": fields["verification_commands"],
        "test_results": fields["test_results"],
        "next_action": fields["next_action"],
        "stale_claims": stale,
        "other_claims": other,
        "attribution": {
            "status": "attributed",
            "note": "Agent-reported state; not independently verified. Review evidence before acting.",
        },
        "unavailable_fields": _unavailable_fields(fields),
    }
    if raw is None:
        warnings.append("handoff_not_found_or_not_authorized")
    return {
        "ok": True,
        "command": "resume",
        "workspace": ws.identity(),
        "identity": args.user,
        "state": "handoff_found" if raw is not None else "handoff_unavailable",
        "handoff": handoff,
        "next_suggested_action": fields["next_action"],
        "related": related,
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# Show (bounded authorized record inspection)


def cmd_show(args):
    source = _validate_key(args.source, "source")
    if args.revision:
        _validate_key(args.revision, "revision")
    root = _root_from_args(args)
    ws = load_workspace(root)
    with open_service(ws) as service:
        with authorized(service, ws, args.user, ["read"]) as token:
            head = _optional_head(service, token, source)
            if head is None:
                raise CliError("unavailable", "show: resource not found or not accessible", EXIT_UNAVAILABLE)
            revision = args.revision or head[0]
            inspected = _api(service, token, "inspect", source=source, revision=revision)
            retrieval = _api(service, token, "retrieve", source=source, query="",
                             budget=200000, mode="progressive")
    return {
        "ok": True,
        "command": "show",
        "source": source,
        "revision": inspected["revision"],
        "latest": inspected["latest"],
        "freshness": inspected["freshness"],
        "processing": inspected["processing"],
        "content": inspected["content"],
        "head_version": retrieval["version"],
        "claims": retrieval.get("claims", []),
    }


# ---------------------------------------------------------------------------
# Status and doctor


def _retrieval_settings():
    return {
        "default_strategy": "lexical",
        "default_allocation": "adaptive",
        "default_mode": "strong",
        "available_strategies": list(STRATEGIES),
        "hybrid_enabled": os.environ.get("SQUIRREL_HYBRID") == "1",
        "hybrid_decompose_enabled": os.environ.get("SQUIRREL_HYBRID_DECOMPOSE", "").strip().lower()
        in ("1", "true", "yes", "on"),
        "hybrid_fusion_enabled": bool(os.environ.get("SQUIRREL_HYBRID_FUSION", "").strip()),
        "note": "Experimental hybrid retrieval is opt-in via environment variables.",
    }


def cmd_status(args):
    root = _root_from_args(args)
    ws = load_workspace(root)
    with open_service(ws) as service:
        with authorized(service, ws, args.user, ["read"]) as token:
            summary = service.visibility_counts(token)
    visible = summary["visible"]
    schema_ok = summary["store"]["schema_ok"]
    pending_count = visible["pending_jobs"]
    failed_count = visible["failed_jobs"]
    incomplete_count = summary["incomplete_sources"]
    warnings = []
    if not schema_ok:
        warnings.append({"code": "schema_incomplete",
                         "message": "expected engine tables are missing from the workspace store"})
    if failed_count:
        warnings.append({"code": "failed_jobs", "count": failed_count,
                         "message": "some visible sources failed processing; inspect them and resubmit"})
    if pending_count:
        warnings.append({"code": "pending_processing", "count": pending_count,
                         "message": "visible background work is pending or running"})
    if incomplete_count and not pending_count and not failed_count:
        warnings.append({"code": "incomplete_processing", "count": incomplete_count,
                         "message": "some visible sources are not fully processed"})
    retrieval = _retrieval_settings()
    if retrieval["hybrid_enabled"]:
        warnings.append({"code": "hybrid_enabled",
                         "message": "experimental hybrid retrieval is enabled; run doctor to verify local Ollama"})
    ready = schema_ok and not failed_count and not pending_count and not incomplete_count
    return {
        "ok": True,
        "command": "status",
        "workspace": dict(ws.identity(), initialized=True),
        "identity": args.user,
        "engine": {
            "version": ENGINE_VERSION,
            "cli_version": CLI_VERSION,
            "workspace_schema_supported": CONFIG_SCHEMA,
            "store_schema_ok": schema_ok,
        },
        "storage": {"backend": "sqlite", "private": True},
        "retrieval": retrieval,
        "capabilities": ["init", "status", "sources", "grant", "remember", "search",
                         "handoff", "resume", "show", "restrict", "delete", "export",
                         "backup", "verify", "restore", "doctor", "mcp-bridge"],
        "visible": {
            "sources": visible["sources"],
            "pending_jobs": visible["pending_jobs"],
            "failed_jobs": visible["failed_jobs"],
        },
        "readiness": {
            "status": "ready" if ready else "degraded",
            "warnings": warnings,
        },
    }


def cmd_sources(args):
    if not 1 <= args.limit <= MAX_SOURCE_LIMIT:
        raise CliError("invalid_input", f"--limit must be between 1 and {MAX_SOURCE_LIMIT}", EXIT_USAGE)
    if args.offset < 0:
        raise CliError("invalid_input", "--offset must be zero or greater", EXIT_USAGE)
    root = _root_from_args(args)
    ws = load_workspace(root)
    with open_service(ws) as service:
        with authorized(service, ws, args.user, ["read"]) as token:
            visible = service.visibility_sources(token)
    selected = visible[args.offset:args.offset + args.limit]
    return {
        "ok": True,
        "command": "sources",
        "identity": args.user,
        "total": len(visible),
        "offset": args.offset,
        "limit": args.limit,
        "returned": len(selected),
        "truncated": args.offset + len(selected) < len(visible),
        "sources": selected,
    }


def _check(name, status, detail, remediation=None):
    item = {"name": name, "status": status, "detail": detail}
    if remediation:
        item["remediation"] = remediation
    return item


def _ollama_probe():
    """Read-only local check used only when hybrid retrieval is enabled."""
    from .v2.hybrid import MODEL, PIN, ollama_config, ollama_connection
    try:
        cfg = ollama_config()
    except ValueError as exc:
        return False, f"invalid local Ollama configuration: {exc}"
    conn = None
    try:
        conn = ollama_connection(cfg, timeout=2)
        conn.request("GET", f"{cfg['base_path']}/api/tags", None, cfg["headers"])
        response = conn.getresponse()
        if response.status != 200:
            return False, f"Ollama returned HTTP {response.status}"
        payload = json.loads(response.read(1 << 20))
        models = payload.get("models", []) if isinstance(payload, dict) else []
        matched = any(item.get("name") == MODEL and item.get("digest") == PIN
                      for item in models if isinstance(item, dict))
        if not matched:
            return False, f"required embedding model {MODEL} with pinned digest is not available"
        return True, f"local Ollama has {MODEL} with the pinned digest"
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return False, f"local Ollama unavailable: {exc}"
    finally:
        if conn is not None:
            conn.close()


def cmd_doctor(args):
    checks = []
    # 1. Python runtime
    version = sys.version_info
    if version < (3, 11):
        checks.append(_check("python", "FAIL", f"Python {version.major}.{version.minor} is unsupported",
                             "Install Python 3.11 or newer (3.12 is the reference version)."))
    elif version < (3, 12):
        checks.append(_check("python", "PASS", f"Python {version.major}.{version.minor} (reference is 3.12)"))
    else:
        checks.append(_check("python", "PASS", f"Python {version.major}.{version.minor}"))

    # 2. Required modules (stdlib only; no third-party packages required)
    try:
        import memengine.v2.context  # noqa: F401
        import memengine.v2.ingestion  # noqa: F401
        import memengine.v2.mcp  # noqa: F401
        import memengine.v2.server  # noqa: F401
        import memengine.v2.service  # noqa: F401
        checks.append(_check("core_modules", "PASS", "memengine.v2 modules import successfully"))
    except Exception as exc:  # noqa: BLE001 - diagnostic must report, not crash
        checks.append(_check("core_modules", "FAIL", f"import failed: {exc}",
                             "Run from a clean checkout of the Squirrel package."))

    # Workspace location is optional for doctor; it must be safe before init.
    root = None
    try:
        raw = getattr(args, "workspace", None)
        if raw is None and os.environ.get("SQUIRREL_WORKSPACE", "").strip():
            raw = Path(os.environ["SQUIRREL_WORKSPACE"].strip())
        if raw is not None:
            root = Path(raw).expanduser().absolute()
    except OSError:
        root = None

    ws = None
    config_present = False
    config_broken = False
    if root is None:
        checks.append(_check("workspace_config", "NOT CONFIGURED",
                             "no workspace selected (pass --workspace DIR or set SQUIRREL_WORKSPACE)",
                             "Run init --project NAME --workspace DIR, or pass --workspace DIR to doctor."))
    else:
        config_path = root / CONFIG_NAME
        if config_path.exists() or config_path.is_symlink():
            config_present = True
            try:
                ws = _read_config(root)
                checks.append(_check("workspace_config", "PASS",
                                     f"initialized project '{ws.project}' (workspace {ws.workspace_id})"))
            except CliError as exc:
                config_broken = True
                checks.append(_check("workspace_config", "FAIL", exc.message,
                                     "Inspect or restore workspace.json; do not overwrite an unknown workspace."))
        elif (root / STORE_DIR).exists():
            config_broken = True
            checks.append(_check("workspace_config", "FAIL",
                                 f"{STORE_DIR}/ exists without {CONFIG_NAME}",
                                 "Do not delete data; restore the matching workspace configuration."))
        else:
            checks.append(_check("workspace_config", "NOT CONFIGURED",
                                 f"no workspace initialized at {root}",
                                 "Run init --project NAME --workspace DIR."))

    # 3/4. Storage availability and schema compatibility
    if root is None or not config_present:
        checks.append(_check("storage", "NOT CONFIGURED",
                             "workspace has not been initialized" if root else "no workspace selected"))
        if root is not None and not config_broken:
            ancestor = root
            while not ancestor.exists() and ancestor != ancestor.parent:
                ancestor = ancestor.parent
            if ancestor.exists() and not os.access(ancestor, os.W_OK):
                checks.append(_check("storage_writable", "FAIL",
                                     f"workspace location is not writable (nearest existing parent: {ancestor})",
                                     "Choose a writable workspace directory or fix permissions."))
    else:
        store = root / STORE_DIR
        if not store.exists():
            checks.append(_check("storage", "FAIL", f"private store directory is missing: {store}",
                                 "Re-run init with the same project identity to recreate an empty store."))
        elif store.is_symlink() or not store.is_dir():
            checks.append(_check("storage", "FAIL", f"storage path is not a private directory: {store}",
                                 "Move storage to a normal directory outside Git and set permissions to 0700."))
        elif (store.stat().st_mode & 0o077) != 0 or store.stat().st_uid != os.getuid():
            checks.append(_check("storage", "FAIL", f"storage directory is not private (mode must be 0700, owner-only): {store}",
                                 "chmod 700 the private storage directory."))
        else:
            checks.append(_check("storage", "PASS", "private SQLite storage directory is present and owner-only"))
        if not root.exists() or not os.access(root, os.W_OK):
            checks.append(_check("storage_writable", "FAIL", f"workspace directory is not writable: {root}",
                                 "Choose a writable workspace directory or fix ownership."))

    if ws is None:
        checks.append(_check("schema", "NOT CONFIGURED", "no readable initialized workspace to inspect"))
    else:
        db_path = ws.store / "service.sqlite"
        if db_path.is_symlink() or not db_path.is_file():
            checks.append(_check("schema", "FAIL", f"workspace database is missing or unsafe: {db_path}",
                                 "Re-run init to create an empty store, or restore the store from backup."))
        else:
            conn = None
            try:
                conn = sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True)
                tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                missing = sorted(set(STORE_TABLES) - tables)
                if missing:
                    checks.append(_check("schema", "FAIL", f"missing expected tables: {', '.join(missing)}",
                                         "Use a Squirrel version matching this workspace; do not edit the database by hand."))
                else:
                    checks.append(_check("schema", "PASS", "expected engine tables are present (schema compatible)"))
            except sqlite3.Error as exc:
                checks.append(_check("schema", "FAIL", f"cannot inspect workspace database read-only: {exc}",
                                     "Ensure no incompatible program is using the database and file permissions are valid."))
            finally:
                if conn is not None:
                    conn.close()

    # 5. Background work requirements
    if ws is None:
        checks.append(_check("background_processing", "NOT CONFIGURED",
                             "no initialized workspace; no daemon is required by this CLI"))
    else:
        try:
            conn = sqlite3.connect((ws.store / "service.sqlite").resolve().as_uri() + "?mode=ro", uri=True)
            try:
                rows = dict(conn.execute("SELECT state, COUNT(*) FROM jobs GROUP BY state").fetchall())
            finally:
                conn.close()
            pending = rows.get("pending", 0) + rows.get("running", 0)
            failed = rows.get("failed", 0)
            if pending:
                checks.append(_check("background_processing", "WARNING",
                                     f"{pending} job(s) are pending or running",
                                     "Run a write command (remember/handoff) or start the local service to process them."))
            elif failed:
                checks.append(_check("background_processing", "WARNING",
                                     f"{failed} job(s) failed processing",
                                     "Inspect the failed job error through the service/MCP and resubmit the source."))
            else:
                checks.append(_check("background_processing", "PASS",
                                     "no pending or failed jobs; no persistent daemon is required"))
        except sqlite3.Error as exc:
            checks.append(_check("background_processing", "WARNING", f"could not read job queue: {exc}",
                                 "Check the workspace database permissions."))

    # 6. Optional local embeddings and Ollama
    hybrid_enabled = os.environ.get("SQUIRREL_HYBRID") == "1"
    ollama_ok, ollama_detail = _ollama_probe()
    if hybrid_enabled:
        if ollama_ok:
            checks.append(_check("hybrid_embeddings", "PASS", ollama_detail))
        else:
            checks.append(_check("hybrid_embeddings", "FAIL",
                                 f"SQUIRREL_HYBRID=1 but {ollama_detail}",
                                 "Start local Ollama with the pinned model, or unset SQUIRREL_HYBRID to use lexical search."))
    else:
        checks.append(_check("hybrid_embeddings", "NOT CONFIGURED",
                             "experimental hybrid embeddings are opt-in and disabled; lexical search works without them",
                             "Set SQUIRREL_HYBRID=1 only after verifying local Ollama in doctor."))
    if ollama_ok:
        checks.append(_check("ollama", "PASS", ollama_detail))
    else:
        checks.append(_check("ollama", "NOT CONFIGURED",
                             f"optional local inference/embeddings not available ({ollama_detail})",
                             "Optional: start Ollama locally with the pinned embedding model; not required for basic operation."))

    # 7. CLI entry point and MCP availability
    checks.append(_check("cli_entry", "PASS",
                         "module entry point is running: python3.12 -m memengine.cli"))
    try:
        from .v2.mcp import CATALOG
        checks.append(_check("mcp", "PASS",
                             f"stdio MCP bridge available via 'mcp-bridge' ({len(CATALOG)} tools)"))
    except Exception as exc:  # noqa: BLE001
        checks.append(_check("mcp", "FAIL", f"MCP bridge unavailable: {exc}",
                             "Verify memengine.v2.mcp imports in this checkout."))

    summary = {status.lower().replace(" ", "_"): 0 for status in
               ("PASS", "WARNING", "FAIL", "NOT CONFIGURED", "NOT APPLICABLE")}
    for item in checks:
        summary[item["status"].lower().replace(" ", "_")] += 1
    failed = summary["fail"] > 0
    return {
        "ok": not failed,
        "command": "doctor",
        "checks": checks,
        "summary": summary,
        "healthy": not failed,
        "workspace": ws.identity() if ws else None,
    }


# ---------------------------------------------------------------------------
# MCP bridge launcher


def _short_temp_dir():
    for candidate in ("/private/tmp", "/tmp"):
        path = Path(candidate)
        if path.is_dir() and os.access(path, os.W_OK):
            return str(path)
    return tempfile.gettempdir()


def cmd_shared(args):
    from contextlib import ExitStack
    from . import shared

    try:
        if args.command == "connect":
            _validate_key(args.user, "identity")
            return shared.connect(args.runtime, args.user)
        ws = load_workspace(_root_from_args(args))
        if args.runtime.resolve().is_relative_to(ws.root.resolve()):
            raise CliError("invalid_input", "keep runtime outside the workspace", EXIT_USAGE)
        profiles = {}
        for spec in args.client:
            user, _, raw = spec.partition(":")
            _validate_key(user, "identity")
            permissions = parse_permissions(raw)
            if user in profiles or "read" not in permissions or not set(permissions) <= {
                "read", "submit", "contribute"
            }:
                raise CliError("invalid_input", "use unique identities with read and optional submit,contribute", EXIT_USAGE)
            profiles[user] = permissions
        with open_service(ws) as service, ExitStack() as stack:
            grants = {}
            for user, permissions in profiles.items():
                grants[user] = _delegate(service, ws, user, permissions)
                stack.callback(service.revoke, grants[user])
            return shared.run(service, args.runtime, grants)
    except PermissionError as exc:
        raise CliError("denied", str(exc), EXIT_DENIED) from None
    except (OSError, ValueError) as exc:
        raise CliError("workspace_unusable", str(exc), EXIT_WORKSPACE) from None


def cmd_mcp_bridge(args):
    """Expose the existing scoped MCP stdio bridge for one delegated identity.

    Starts the existing Unix-socket service as a child, delegates one temporary
    grant over the private owner pipe, and hands that grant to the existing
    ``memengine.v2.mcp`` adapter through descriptor 3.  Only JSON-RPC flows on
    stdout; diagnostics go to stderr.
    """
    root = _root_from_args(args)
    ws = load_workspace(root)
    permissions = parse_permissions(args.permissions)
    if "read" not in permissions:
        raise CliError("invalid_input", "MCP bridge permissions must include read", EXIT_USAGE)
    _validate_key(args.user, "identity")

    socket_dir = Path(tempfile.mkdtemp(prefix="sqm-", dir=_short_temp_dir()))
    os.chmod(socket_dir, 0o700)
    socket_path = socket_dir / "a.sock"
    if len(str(socket_path).encode("utf-8")) >= 100:
        shutil.rmtree(socket_dir, ignore_errors=True)
        raise CliError("workspace_unusable", "temporary socket path is too long for a Unix socket", EXIT_WORKSPACE)

    package_parent = str(Path(__file__).resolve().parents[1])
    env = dict(os.environ)
    env["PYTHONPATH"] = package_parent + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")

    server = None
    bridge = None
    server_log_path = socket_dir / "server.log"
    server_log = open(server_log_path, "wb")
    try:
        server = subprocess.Popen(
            [sys.executable, "-m", "memengine.v2.server", str(ws.store), str(socket_path)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=server_log, text=True, env=env,
        )
        ready_line = server.stdout.readline()
        if not ready_line:
            # Never surface the child's raw traceback on the stdio launcher;
            # give the user a short, stable diagnostic instead.
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()
            raise CliError("workspace_unusable",
                           "local service did not start (the workspace may be in use by another Squirrel process)",
                           EXIT_WORKSPACE)
        try:
            ready = json.loads(ready_line)
        except json.JSONDecodeError:
            ready = None
        if not isinstance(ready, dict) or ready.get("ready") is not True:
            raise CliError("workspace_unusable", "local service sent an unexpected startup message", EXIT_WORKSPACE)

        def admin(operation, **params):
            payload = dict(operation=operation, **params)
            try:
                server.stdin.write(encode(payload) + "\n")
                server.stdin.flush()
                line = server.stdout.readline()
            except (BrokenPipeError, OSError):
                line = ""
            if not line:
                raise CliError("workspace_unusable", "local service stopped unexpectedly", EXIT_WORKSPACE)
            reply = json.loads(line)
            if "error" in reply:
                code = reply["error"]
                exit_code = EXIT_DENIED if code == "denied" else (EXIT_USAGE if code == "invalid" else EXIT_ERROR)
                raise CliError(code, f"local service rejected {operation}: {code}", exit_code)
            return reply.get("result")

        try:
            token = admin("delegate", user=args.user, agent="mcp-bridge", space=ws.space,
                          task=ws.task, policy=ws.policy, permissions=permissions)
        except CliError as exc:
            raise CliError("denied" if exc.code == "denied" else exc.code,
                           f"cannot delegate identity '{args.user}' with permissions "
                           f"{', '.join(permissions)}: {exc.message}", exc.exit_code) from None
        if not isinstance(token, str) or not token:
            raise CliError("workspace_unusable", "local service returned no grant", EXIT_WORKSPACE)

        read_fd, write_fd = os.pipe()
        with os.fdopen(write_fd, "wb") as grant:
            grant.write((token + "\n").encode("ascii"))
        with os.fdopen(read_fd, "rb"):
            bridge = subprocess.Popen(
                [sys.executable, "-m", "memengine.v2.mcp", str(socket_path), "--grant-fd", str(read_fd)],
                pass_fds=(read_fd,), env=env,
            )
        # stdin/stdout of the bridge are inherited from this launcher so the
        # agent client speaks JSON-RPC directly to memengine.v2.mcp.
        return bridge.wait()
    finally:
        if bridge is not None and bridge.poll() is None:
            bridge.terminate()
            try:
                bridge.wait(timeout=5)
            except subprocess.TimeoutExpired:
                bridge.kill()
                bridge.wait()
        if server is not None:
            try:
                if server.stdin:
                    server.stdin.close()
            except OSError:
                pass
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.terminate()
                try:
                    server.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait()
        try:
            server_log.close()
        except OSError:
            pass
        shutil.rmtree(socket_dir, ignore_errors=True)


# ---------------------------------------------------------------------------
# Argument parser and output


def _add_common(parser, *, json_flag=True):
    parser.add_argument("-w", "--workspace", type=Path, default=argparse.SUPPRESS,
                        help="workspace directory (default: SQUIRREL_WORKSPACE env var)")
    if json_flag:
        parser.add_argument("--json", action="store_true", default=argparse.SUPPRESS,
                            help="emit one machine-readable JSON object on stdout")


def build_parser(prog="python -m memengine.cli"):
    parser = _Parser(
        prog=prog,
        description="Local Squirrel developer CLI over the existing V2 memory service.",
    )
    parser.add_argument("-w", "--workspace", type=Path, default=None,
                        help="workspace directory (default: SQUIRREL_WORKSPACE env var)")
    parser.add_argument("--json", action="store_true",
                        help="emit one machine-readable JSON object on stdout")
    parser.add_argument("--version", action="version", version=f"%(prog)s {CLI_VERSION}")
    sub = parser.add_subparsers(dest="command", metavar="COMMAND")

    p = sub.add_parser("init", help="initialize an isolated workspace")
    _add_common(p)
    p.add_argument("--project", required=True, help="project identity (lowercase identifier)")
    p.add_argument("--task", default="main", help="task scope (default: main)")
    p.add_argument("--policy", default="team", help="policy scope (default: team)")
    p.set_defaults(handler=cmd_init)

    p = sub.add_parser("status", help="show read-only workspace status")
    _add_common(p)
    p.add_argument("--as", dest="user", default="owner", help="identity to query as (default: owner)")
    p.set_defaults(handler=cmd_status)

    p = sub.add_parser("sources", help="list visible sources and their processing metadata")
    _add_common(p)
    p.add_argument("--as", dest="user", default="owner", help="identity to query as (default: owner)")
    p.add_argument("--limit", type=int, default=50, help="maximum sources to list (1-200, default: 50)")
    p.add_argument("--offset", type=int, default=0, help="number of sources to skip (default: 0)")
    p.set_defaults(handler=cmd_sources)

    p = sub.add_parser("grant", help="set an identity's permissions in the workspace (owner control)")
    _add_common(p)
    p.add_argument("user", help="identity name")
    p.add_argument("--permissions", default="read",
                   help="comma-separated: read,submit,contribute,restrict,delete; or 'none' to revoke")
    p.set_defaults(handler=cmd_grant)

    p = sub.add_parser("restrict", help="restrict a source to its owner identity")
    _add_common(p)
    p.add_argument("--source", required=True)
    p.add_argument("--as", dest="user", default="owner")
    p.set_defaults(handler=cmd_restrict)

    p = sub.add_parser("delete", help="hard-delete a source and its derivatives (destructive)")
    _add_common(p)
    p.add_argument("--source", required=True)
    p.add_argument("--yes", action="store_true", help="confirm destructive hard deletion")
    p.add_argument("--retain", action="store_true",
                   help="keep explicit retained dependency exceptions pointing at this source")
    p.add_argument("--as", dest="user", default="owner")
    p.set_defaults(handler=cmd_delete)

    p = sub.add_parser("export", aliases=["backup"],
                       help="export a full owner-level backup bundle (alias: backup)")
    _add_common(p)
    p.add_argument("path", help="destination bundle path (must not already exist)")
    p.set_defaults(handler=cmd_export)

    p = sub.add_parser("verify", help="verify a backup bundle without restoring it")
    _add_common(p)
    p.add_argument("bundle", help="backup bundle path")
    p.set_defaults(handler=cmd_verify)

    p = sub.add_parser("restore", help="restore a backup bundle into a fresh/empty workspace")
    _add_common(p)
    p.add_argument("bundle", help="backup bundle path")
    p.set_defaults(handler=cmd_restore)

    p = sub.add_parser("remember", help="record text or a local UTF-8 file as a source")
    _add_common(p)
    p.add_argument("text", nargs="?", help="text content (use --file for a file)")
    p.add_argument("--file", help="local UTF-8 file, at most 65536 bytes")
    p.add_argument("--source", help="stable lowercase source name (default: note-<content digest>)")
    p.add_argument("--kind", choices=list(CLI_SOURCE_KINDS),
                   help="source kind (default text, or document for --file)")
    p.add_argument("--strategy", help="ingestion strategy for the chosen kind")
    p.add_argument("--metadata", help="JSON object with engine metadata (required for repository/ranges kinds)")
    p.add_argument("--parent", help="exact current head revision for an update")
    p.add_argument("--replace", action="store_true", help="update the existing source using its current head")
    p.add_argument("--key", help="explicit idempotency key")
    p.add_argument("--as", dest="user", default="owner")
    p.set_defaults(handler=cmd_remember)

    p = sub.add_parser("search", help="search authorized project memory")
    _add_common(p)
    p.add_argument("query")
    p.add_argument("--as", dest="user", default="owner")
    p.add_argument("--source", help="only return results from this source name")
    p.add_argument("--condition", action="append", default=[], help="required applicability condition")
    p.add_argument("--strategy", choices=list(STRATEGIES), default="lexical")
    p.add_argument("--mode", choices=["strong", "progressive"], default="strong")
    p.add_argument("--budget", type=int, default=1000)
    p.add_argument("--timeout-ms", type=int, default=1000)
    p.add_argument("--limit", type=int, default=10, help="maximum result items to display (1-50)")
    p.set_defaults(handler=cmd_search)

    p = sub.add_parser("handoff", help="record the current engineering handoff state")
    _add_common(p)
    p.add_argument("--as", dest="user", default="owner")
    p.add_argument("--handoff-source", default="handoff", help="handoff source name (default: handoff)")
    p.add_argument("--spec", help="JSON file with handoff fields")
    p.add_argument("--title")
    p.add_argument("--description")
    p.add_argument("--objective")
    p.add_argument("--completed", action="append", default=[])
    p.add_argument("--outstanding", "--remaining", dest="outstanding", action="append", default=[])
    p.add_argument("--decision", action="append", default=[])
    p.add_argument("--evidence", action="append", default=[])
    p.add_argument("--implementation-file", "--file", dest="implementation_file", action="append", default=[])
    p.add_argument("--defect", action="append", default=[])
    p.add_argument("--failed-approach", action="append", default=[])
    p.add_argument("--verification", "--verify-command", dest="verification", action="append", default=[])
    p.add_argument("--test-result", action="append", default=[])
    p.add_argument("--constraint", action="append", default=[])
    p.add_argument("--approval", action="append", default=[])
    p.add_argument("--source-revision", action="append", default=[])
    p.add_argument("--uncertainty", action="append", default=[])
    p.add_argument("--next", "--next-action", dest="next_action")
    p.set_defaults(handler=cmd_handoff)

    p = sub.add_parser("resume", help="retrieve current handoff state and suggested next action")
    _add_common(p)
    p.add_argument("--as", dest="user", default="owner")
    p.add_argument("--handoff-source", default="handoff")
    p.add_argument("--query", help="optional additional task-wide search query for related context")
    p.add_argument("--budget", type=int, default=1000)
    p.add_argument("--limit", type=int, default=8)
    p.set_defaults(handler=cmd_resume)

    p = sub.add_parser("show", help="inspect one authorized source revision and its claims")
    _add_common(p)
    p.add_argument("--source", required=True)
    p.add_argument("--revision", help="revision id (default: current head)")
    p.add_argument("--as", dest="user", default="owner")
    p.set_defaults(handler=cmd_show)

    p = sub.add_parser("doctor", help="read-only environment and workspace diagnostics")
    _add_common(p)
    p.set_defaults(handler=cmd_doctor)

    p = sub.add_parser("serve", help="serve multiple scoped MCP clients on one local workspace")
    _add_common(p, json_flag=False)
    p.add_argument("--runtime", type=Path, required=True, help="new private directory outside the workspace")
    p.add_argument("--client", action="append", required=True, metavar="USER:PERMISSIONS")
    p.set_defaults(handler=cmd_shared)

    p = sub.add_parser("connect", help="connect an MCP stdio host to a running local server")
    p.add_argument("--runtime", type=Path, required=True)
    p.add_argument("--user", required=True)
    p.set_defaults(handler=cmd_shared)

    p = sub.add_parser("mcp-bridge",
                       help="run a scoped MCP stdio bridge for one identity (launches local service)")
    _add_common(p, json_flag=False)
    p.add_argument("--as", dest="user", default="owner")
    p.add_argument("--permissions", default="read",
                   help="permissions requested by the agent (must be granted first; default: read)")
    p.set_defaults(handler=cmd_mcp_bridge)
    return parser


def _print_json(payload):
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False))


def _print_human(result):
    command = result.get("command")
    if command == "init":
        ws = result["workspace"]
        state = "already initialized" if result["already_initialized"] else "initialized"
        print(f"workspace {state}: {ws['workspace_id']} (project {ws['project']}, task {ws['task']}, policy {ws['policy']})")
        print(f"next: {result['next_command']}")
    elif command == "status":
        ws = result["workspace"]
        print(f"workspace: {ws['project']} ({ws['workspace_id']}) task={ws['task']} policy={ws['policy']} as {result['identity']}")
        print(f"storage: {result['storage']['backend']} (private)")
        print(f"retrieval: default={result['retrieval']['default_strategy']} mode={result['retrieval']['default_mode']} "
              f"hybrid={'on' if result['retrieval']['hybrid_enabled'] else 'off (opt-in)'}")
        visible = result["visible"]
        print(f"visible: sources={visible['sources']} pending_jobs={visible['pending_jobs']} failed_jobs={visible['failed_jobs']}")
        print(f"readiness: {result['readiness']['status']}")
        for warning in result["readiness"]["warnings"]:
            print(f"  warning [{warning['code']}]: {warning['message']}")
    elif command == "sources":
        rows = result["sources"]
        if not rows:
            if result["total"]:
                print(f"no sources at offset {result['offset']} (total {result['total']} visible as {result['identity']})")
            else:
                print(f"no visible sources as {result['identity']}")
        else:
            first = result["offset"] + 1
            last = result["offset"] + len(rows)
            print(f"visible sources {first}-{last} of {result['total']} as {result['identity']}:")
            for item in rows:
                marker = " restricted" if item.get("restricted") else ""
                print(f"  {item['source']} @ {item['revision']} [{item['processing']}, "
                      f"{item['kind']}/{item['strategy']}, v{item['version']}{marker}]")
            if result["truncated"]:
                print("note: more sources exist; use --offset/--limit to page")
    elif command == "grant":
        perms = ", ".join(result["permissions"]) if result["permissions"] else "none (revoked)"
        print(f"identity '{result['user']}' permissions: {perms}")
    elif command == "restrict":
        print(f"restricted source '{result['source']}' (version {result['version']}); "
              "visible only to the source's original owner identity")
    elif command == "delete":
        print(f"deleted source '{result['source']}' (version {result['version']}, "
              f"retained_dependencies={str(result['retained_dependencies']).lower()}); "
              "source name remains a tombstone")
    elif command in ("export", "backup"):
        print(f"exported workspace backup to {result['path']} "
              f"(sha256 {result['sha256']}, {result['size']} bytes)")
        print("note: full owner-level backup; unencrypted; keep it owner-only")
    elif command == "verify":
        print(f"backup valid: {result['workspace']['project']} "
              f"({result['workspace']['workspace_id']}, {result['format']})")
        print(f"sqlite: {result['sqlite']['integrity_check']}; files: "
              f"{', '.join(sorted(result['files']))}")
    elif command == "restore":
        print(f"restored workspace {result['workspace']['project']} "
              f"({result['workspace']['workspace_id']}) to {result['target']}")
    elif command == "remember":
        print(f"recorded source '{result['source']}' revision {result['revision']} (version {result['version']}, "
              f"processing {result['processing']})")
    elif command == "handoff":
        print(f"recorded handoff '{result['source']}' revision {result['revision']} "
              f"(version {result['version']}, claims {len(result['claims'])}, reused {result['reused_claims']})")
        print("note: handoff claims are attributed agent reports, not independently verified.")
    elif command == "search":
        print(f"search status: {result['status']} (strategy {result['strategy']}, mode {result['mode']})")
        warnings = result.get("warnings") or []
        if warnings:
            print(f"warnings: {', '.join(warnings)}")
        items = result["items"]
        if not items:
            if result.get("source_filter"):
                print(f"no results in source '{result['source_filter']}'")
            else:
                print("no relevant evidence found")
        for index, item in enumerate(items, 1):
            freshness = item.get("freshness", "unknown")
            status = item.get("status", "unknown")
            print(f"{index}. {item.get('source', 'unknown')} @ {item.get('revision', 'unknown')} "
                  f"[{status}, {freshness}]")
            body = item.get("text") or ""
            evidence = item.get("expanded_evidence")
            if evidence and evidence.get("content"):
                body = evidence["content"]
            if item.get("id"):
                print(f"   claim: {item['id']} (user {item.get('user')}, agent {item.get('agent')})")
            if item.get("conditions"):
                print(f"   conditions: {', '.join(item['conditions'])}")
            if body:
                display = body if len(body) <= 1200 else body[:1200] + " ... [use --json for full text]"
                for line in display.splitlines():
                    print(f"   {line}")
        if result.get("truncated") or result.get("limit_truncated"):
            print("note: results were truncated")
    elif command == "resume":
        handoff = result["handoff"]
        print(f"workspace {result['workspace']['project']} ({result['workspace']['workspace_id']}) as {result['identity']}")
        if not handoff["available"]:
            print("handoff: unavailable (not found or not authorized)")
        else:
            print(f"handoff: {handoff['source']} revision {handoff['revision']} (version {handoff['version']}, "
                  f"processing {handoff['processing']})")
            print(f"title: {handoff['title']}")
            print(f"objective: {handoff['objective'] or 'unavailable'}")
            for label, key in (("decisions", "decisions"), ("completed", "completed"),
                               ("outstanding", "outstanding"), ("constraints", "constraints"),
                               ("evidence", "evidence"), ("required approvals", "required_approvals"),
                               ("verification commands", "verification_commands"),
                               ("next action", "next_action")):
                value = handoff.get(key)
                if isinstance(value, list):
                    if value:
                        print(f"{label}:")
                        for item in value:
                            print(f"  - {item}")
                elif value:
                    print(f"{label}: {value}")
            blockers = handoff["blockers"]
            if blockers["defects"] or blockers["uncertainties"]:
                print("blockers:")
                for item in blockers["defects"]:
                    print(f"  - defect: {item}")
                for item in blockers["uncertainties"]:
                    print(f"  - uncertainty: {item}")
            if handoff["stale_claims"]:
                print("superseded (stale) claims:")
                for claim in handoff["stale_claims"]:
                    print(f"  - [{claim['revision']}] {claim['assertion']}")
            if handoff["unavailable_fields"]:
                print(f"unavailable fields: {', '.join(handoff['unavailable_fields'])}")
        print("note: agent-reported state; not independently verified.")
        if result["warnings"]:
            print(f"warnings: {', '.join(result['warnings'])}")
        if result.get("related"):
            print("related context:")
            for item in result["related"]["items"]:
                print(f"  - {item.get('source')}: {(item.get('text') or '')[:200]}")
    elif command == "show":
        print(f"source '{result['source']}' revision {result['revision']} "
              f"[{result['freshness']}, {result['processing']}] latest={result['latest']}")
        print(result["content"], end="" if result["content"].endswith("\n") else "\n")
        if result["claims"]:
            print("claims:")
            for claim in result["claims"]:
                print(f"  - [{claim.get('freshness')}] {claim.get('assertion')}")
    elif command == "doctor":
        for check in result["checks"]:
            print(f"{check['status']:<15} {check['name']}: {check['detail']}")
            if check.get("remediation"):
                print(f"{'':<15} -> {check['remediation']}")
        print(f"healthy: {str(result['healthy']).lower()}")
    else:
        _print_json(result)


def _guess_command(tokens):
    for token in tokens:
        if token in ("init", "status", "sources", "grant", "restrict", "delete", "export",
                     "backup", "verify", "restore", "remember", "search", "handoff",
                     "resume", "show", "doctor", "mcp-bridge"):
            return token
    return None


def main(argv=None, *, prog="python -m memengine.cli"):
    parser = build_parser(prog)
    raw_argv = sys.argv[1:] if argv is None else list(argv)
    try:
        args = parser.parse_args(raw_argv)
    except _UsageError as exc:
        if "--json" in raw_argv:
            _print_json({"ok": False, "command": _guess_command(raw_argv),
                         "error": {"code": "invalid_arguments", "message": str(exc)}})
        else:
            parser.print_usage(sys.stderr)
            print(f"{parser.prog}: error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    if not args.command:
        parser.print_help(sys.stderr)
        return EXIT_USAGE
    if args.command in ("mcp-bridge", "connect", "serve"):
        try:
            return args.handler(args)
        except CliError as exc:
            print(f"error: {exc.message}", file=sys.stderr)
            return exc.exit_code
        except KeyboardInterrupt:
            return 130
        except Exception as exc:  # noqa: BLE001 - keep stdout clean for JSON-RPC
            if os.environ.get("SQUIRREL_DEBUG") == "1":
                raise
            print(f"error: internal error: {exc}", file=sys.stderr)
            return EXIT_ERROR
    try:
        result = args.handler(args)
    except CliError as exc:
        if getattr(args, "json", False):
            _print_json({"ok": False, "command": args.command,
                         "error": {"code": exc.code, "message": exc.message}})
        else:
            print(f"error: {exc.message}", file=sys.stderr)
        return exc.exit_code
    except KeyboardInterrupt:
        return 130
    except Exception as exc:  # noqa: BLE001 - expected CLI boundary
        if os.environ.get("SQUIRREL_DEBUG") == "1":
            raise
        if getattr(args, "json", False):
            _print_json({"ok": False, "command": args.command,
                         "error": {"code": "internal", "message": "unexpected internal error"}})
        else:
            print(f"error: unexpected internal error: {exc}", file=sys.stderr)
        return EXIT_ERROR
    if args.command == "doctor" and not result["healthy"]:
        if args.json:
            _print_json(result)
        else:
            _print_human(result)
        return EXIT_ERROR
    if getattr(args, "json", False):
        _print_json(result)
    else:
        _print_human(result)
    return EXIT_OK


def console_main():
    """Console-script entry point (``squirrel``)."""
    return main(prog="squirrel")


def mcp_console_main():
    """Console-script entry point (``squirrel-mcp``)."""
    return main(["mcp-bridge", *sys.argv[1:]], prog="squirrel-mcp")


if __name__ == "__main__":
    sys.exit(main())
