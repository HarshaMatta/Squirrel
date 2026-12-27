"""Owner-level workspace backup bundles built over the existing SQLite store.

A bundle is a zip archive containing the workspace configuration, one
consistent SQLite snapshot of the existing V2 store, and a manifest with
SHA-256 digests and sizes.  This module does not reimplement memory,
authorization, or retrieval: it only copies, validates, and extracts the
existing store files.  Bundles are unencrypted and intended for the local
workspace owner; see ``docs/product/LIFECYCLE_AND_BACKUP.md``.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import tempfile
import zipfile
import zlib
from pathlib import Path

from .v2.service import STORE_TABLES

BACKUP_FORMAT = "squirrel.backup.v1"
BUNDLE_MEMBERS = ("manifest.json", "workspace.json", "service.sqlite")
MAX_MANIFEST_BYTES = 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 2 * 1024 * 1024 * 1024
_SHA_RE = re.compile(r"^[0-9a-f]{64}$")


class BackupError(ValueError):
    """Invalid, incomplete, or unsupported backup bundle."""


def _sha256_file(path):
    hasher = hashlib.sha256()
    size = 0
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            hasher.update(chunk)
            size += len(chunk)
    return hasher.hexdigest(), size


def _manifest_bytes(manifest):
    return (json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")


def _zip_info(name):
    info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    info.create_system = 3
    info.external_attr = 0o100600 << 16
    return info


def _write_bytes_member(archive, name, data):
    info = _zip_info(name)
    info.file_size = len(data)
    archive.writestr(info, data)


def _write_file_member(archive, name, path):
    info = _zip_info(name)
    info.file_size = Path(path).stat().st_size
    with open(path, "rb") as source, archive.open(info, "w") as target:
        shutil.copyfileobj(source, target, 1024 * 1024)


def inspect_sqlite(path):
    """Read-only integrity and schema check for a SQLite store file."""
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise BackupError("SQLite store is missing or not a regular file")
    try:
        connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    except sqlite3.Error as exc:
        raise BackupError(f"cannot open SQLite store: {exc}") from None
    try:
        rows = [row[0] for row in connection.execute("PRAGMA integrity_check")]
        if rows != ["ok"]:
            detail = "; ".join(str(row) for row in rows[:3]) or "unknown failure"
            raise BackupError(f"SQLite integrity check failed: {detail}")
        tables = {row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        missing = sorted(set(STORE_TABLES) - tables)
        if missing:
            raise BackupError("backup database is missing expected tables: " + ", ".join(missing))
        return {"integrity_check": "ok", "schema_ok": True}
    except sqlite3.Error as exc:
        raise BackupError(f"cannot inspect SQLite store: {exc}") from None
    finally:
        connection.close()


def create_bundle(workspace, service_db, output_path, *, created_at):
    """Write one consistent bundle without overwriting an existing path."""
    output_path = Path(output_path)
    if output_path.exists() or output_path.is_symlink():
        raise FileExistsError(str(output_path))
    parent = output_path.parent
    if not parent.is_dir():
        raise FileNotFoundError(str(parent))
    temp_root = Path(tempfile.mkdtemp(prefix="squirrel-backup-"))
    os.chmod(temp_root, 0o700)
    temp_zip = None
    try:
        snapshot = temp_root / "service.sqlite"
        destination = sqlite3.connect(str(snapshot))
        try:
            service_db.backup(destination)
        finally:
            destination.close()
        os.chmod(snapshot, 0o600)
        inspect_sqlite(snapshot)

        config_bytes = Path(workspace.config_path).read_bytes()
        db_sha, db_size = _sha256_file(snapshot)
        manifest = {
            "format": BACKUP_FORMAT,
            "created_at": created_at,
            "workspace": workspace.identity(),
            "files": {
                "workspace.json": {"sha256": hashlib.sha256(config_bytes).hexdigest(),
                                   "size": len(config_bytes)},
                "service.sqlite": {"sha256": db_sha, "size": db_size},
            },
            "sqlite": {"integrity_check": "ok", "schema_ok": True},
        }
        manifest_raw = _manifest_bytes(manifest)

        descriptor, temp_name = tempfile.mkstemp(prefix=".squirrel-backup-", suffix=".tmp",
                                                 dir=str(parent))
        os.close(descriptor)
        temp_zip = Path(temp_name)
        os.chmod(temp_zip, 0o600)
        with zipfile.ZipFile(temp_zip, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            _write_bytes_member(archive, "manifest.json", manifest_raw)
            _write_bytes_member(archive, "workspace.json", config_bytes)
            _write_file_member(archive, "service.sqlite", snapshot)

        # Link into place so an existing destination is never overwritten.
        os.link(temp_zip, output_path)
        os.unlink(temp_zip)
        temp_zip = None
        bundle_sha, bundle_size = _sha256_file(output_path)
        return {"manifest": manifest, "sha256": bundle_sha, "size": bundle_size}
    finally:
        if temp_zip is not None:
            try:
                temp_zip.unlink()
            except OSError:
                pass
        shutil.rmtree(temp_root, ignore_errors=True)


def _validate_manifest(manifest):
    if type(manifest) is not dict or set(manifest) != {
            "format", "created_at", "workspace", "files", "sqlite"}:
        raise BackupError("backup manifest has an unexpected shape")
    if manifest["format"] != BACKUP_FORMAT:
        raise BackupError(f"unsupported backup format: {manifest['format']!r}")
    if not isinstance(manifest["created_at"], str) or not manifest["created_at"]:
        raise BackupError("backup manifest has an invalid created_at")
    if type(manifest["workspace"]) is not dict:
        raise BackupError("backup manifest has an invalid workspace")
    if manifest["sqlite"] != {"integrity_check": "ok", "schema_ok": True}:
        raise BackupError("backup manifest has an invalid sqlite summary")
    files = manifest["files"]
    if type(files) is not dict or set(files) != {"workspace.json", "service.sqlite"}:
        raise BackupError("backup manifest has an invalid file list")
    total = 0
    for name, meta in files.items():
        if type(meta) is not dict or set(meta) != {"sha256", "size"}:
            raise BackupError(f"backup manifest has invalid metadata for {name}")
        if not isinstance(meta["sha256"], str) or not _SHA_RE.fullmatch(meta["sha256"]):
            raise BackupError(f"backup manifest has an invalid digest for {name}")
        if type(meta["size"]) is not int or meta["size"] < 0:
            raise BackupError(f"backup manifest has an invalid size for {name}")
        total += meta["size"]
    if total > MAX_UNCOMPRESSED_BYTES:
        raise BackupError("backup archive exceeds the supported uncompressed size")


def extract_bundle(bundle_path, staging_root):
    """Validate a bundle and extract it into a private staging directory.

    ``staging_root`` gets ``workspace.json`` and ``private/service.sqlite``;
    the caller validates the workspace configuration and moves the files to a
    final target if desired.  The caller owns and removes ``staging_root``.
    """
    bundle_path = Path(bundle_path)
    if bundle_path.is_symlink() or not bundle_path.is_file():
        raise BackupError("backup bundle is missing or not a regular file")
    try:
        archive = zipfile.ZipFile(bundle_path, "r")
    except (zipfile.BadZipFile, OSError, EOFError) as exc:
        raise BackupError(f"not a valid backup archive: {exc}") from None
    try:
        with archive:
            infos = archive.infolist()
            names = [info.filename for info in infos]
            if len(names) != len(set(names)) or set(names) != set(BUNDLE_MEMBERS):
                raise BackupError("backup archive members are invalid or incomplete")
            by_name = {info.filename: info for info in infos}
            for info in infos:
                if (info.is_dir() or info.flag_bits & 0x1
                        or info.file_size < 0 or info.file_size > MAX_UNCOMPRESSED_BYTES):
                    raise BackupError(f"backup archive member is unsafe: {info.filename}")
            manifest_info = by_name["manifest.json"]
            if manifest_info.file_size > MAX_MANIFEST_BYTES:
                raise BackupError("backup manifest is too large")
            try:
                manifest = json.loads(archive.read(manifest_info).decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise BackupError(f"backup manifest is not valid JSON: {exc}") from None
            _validate_manifest(manifest)

            staging_root = Path(staging_root)
            store = staging_root / "private"
            store.mkdir(mode=0o700, exist_ok=True)
            os.chmod(store, 0o700)
            destinations = {
                "workspace.json": staging_root / "workspace.json",
                "service.sqlite": store / "service.sqlite",
            }
            for name in ("workspace.json", "service.sqlite"):
                info = by_name[name]
                meta = manifest["files"][name]
                if info.file_size != meta["size"]:
                    raise BackupError(f"backup member size mismatch for {name}")
                hasher = hashlib.sha256()
                size = 0
                destination = destinations[name]
                with archive.open(info, "r") as source, open(destination, "xb") as target:
                    while chunk := source.read(1024 * 1024):
                        size += len(chunk)
                        if size > meta["size"]:
                            raise BackupError(f"backup member is larger than declared: {name}")
                        hasher.update(chunk)
                        target.write(chunk)
                os.chmod(destination, 0o600)
                if size != meta["size"] or hasher.hexdigest() != meta["sha256"]:
                    raise BackupError(f"backup member checksum mismatch for {name}")
            sqlite_info = inspect_sqlite(destinations["service.sqlite"])
    except (zipfile.BadZipFile, OSError, EOFError, RuntimeError, NotImplementedError,
            zlib.error) as exc:
        raise BackupError(f"cannot read backup archive: {exc}") from None
    bundle_sha, bundle_size = _sha256_file(bundle_path)
    return {"manifest": manifest, "sqlite": sqlite_info,
            "bundle_sha256": bundle_sha, "bundle_size": bundle_size}
