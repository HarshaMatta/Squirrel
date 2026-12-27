"""Minimal dependency-free PEP 517 backend for local Squirrel wheel builds.

The repository has no build dependency, so local packaging uses only the
Python standard library.  Public command::

    python3.12 -m pip wheel --no-deps --no-build-isolation --wheel-dir dist .

Nothing is uploaded or published by this backend.
"""
from __future__ import annotations

import base64
import hashlib
import os
import re
import tarfile
import tempfile
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_BUILD_DEPENDENCIES = []


def _project():
    with open(ROOT / "pyproject.toml", "rb") as handle:
        data = tomllib.load(handle)
    project = data["project"]
    for key in ("name", "version"):
        if not isinstance(project.get(key), str) or not project[key]:
            raise ValueError(f"pyproject.toml project.{key} is required")
    return project


def _normalize(name):
    return re.sub(r"[-_.]+", "_", name).lower()


def _dist_info(project):
    return f"{_normalize(project['name'])}-{project['version']}.dist-info"


def _metadata(project):
    lines = [
        "Metadata-Version: 2.1",
        f"Name: {project['name']}",
        f"Version: {project['version']}",
    ]
    if project.get("description"):
        lines.append(f"Summary: {project['description']}")
    if project.get("requires-python"):
        lines.append(f"Requires-Python: {project['requires-python']}")
    for dependency in project.get("dependencies", []):
        lines.append(f"Requires-Dist: {dependency}")
    return ("\n".join(lines) + "\n").encode("utf-8")


def _wheel_file():
    return (b"Wheel-Version: 1.0\nGenerator: squirrel-local-build\n"
            b"Root-Is-Purelib: true\nTag: py3-none-any\n")


def _entry_points(project):
    scripts = project.get("scripts", {})
    if not scripts:
        return None
    lines = ["[console_scripts]"]
    lines.extend(f"{name} = {target}" for name, target in sorted(scripts.items()))
    return ("\n".join(lines) + "\n").encode("utf-8")


def _dist_info_files(project):
    info = _dist_info(project)
    files = {
        f"{info}/METADATA": _metadata(project),
        f"{info}/WHEEL": _wheel_file(),
    }
    entries = _entry_points(project)
    if entries is not None:
        files[f"{info}/entry_points.txt"] = entries
    files[f"{info}/top_level.txt"] = b"memengine\n"
    return files


def _package_files():
    files = []
    package_root = ROOT / "memengine"
    for path in sorted(package_root.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        if path.is_symlink():
            raise ValueError(f"unexpected symlink in package: {path}")
        files.append((path.relative_to(ROOT).as_posix(), path.read_bytes()))
    return files


def _record_line(name, data):
    digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode("ascii")
    return f"{name},sha256={digest},{len(data)}"


def _zip_info(name):
    info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    info.create_system = 3
    info.external_attr = 0o100644 << 16
    return info


def _write_wheel(target, project):
    files = list(_package_files())
    files.extend(sorted(_dist_info_files(project).items()))
    dist_info = _dist_info(project)
    record_name = f"{dist_info}/RECORD"
    record_lines = [_record_line(name, data) for name, data in files]
    record_lines.append(f"{record_name},,")
    record_bytes = ("\n".join(record_lines) + "\n").encode("utf-8")
    files.append((record_name, record_bytes))
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in files:
            archive.writestr(_zip_info(name), data)


def get_requires_for_build_wheel(config_settings=None):
    return list(_BUILD_DEPENDENCIES)


def get_requires_for_build_sdist(config_settings=None):
    return list(_BUILD_DEPENDENCIES)


def prepare_metadata_for_build_wheel(metadata_directory, config_settings=None):
    project = _project()
    info = _dist_info(project)
    target = Path(metadata_directory) / info
    target.mkdir(parents=True, exist_ok=True)
    for name, data in _dist_info_files(project).items():
        (target / Path(name).name).write_bytes(data)
    return info


def build_wheel(wheel_directory, config_settings=None, metadata_directory=None):
    project = _project()
    filename = f"{_normalize(project['name'])}-{project['version']}-py3-none-any.whl"
    destination = Path(wheel_directory)
    destination.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=".squirrel-wheel-", suffix=".tmp",
                                              dir=str(destination))
    os.close(descriptor)
    try:
        _write_wheel(Path(temporary), project)
        os.replace(temporary, destination / filename)
    finally:
        try:
            Path(temporary).unlink()
        except OSError:
            pass
    return filename


def build_sdist(sdist_directory, config_settings=None):
    project = _project()
    base = f"{_normalize(project['name'])}-{project['version']}"
    filename = f"{base}.tar.gz"
    destination = Path(sdist_directory)
    destination.mkdir(parents=True, exist_ok=True)
    paths = [ROOT / "pyproject.toml", ROOT / "README.md", ROOT / "tools" / "squirrel_build.py"]
    paths.extend(path for path in sorted((ROOT / "memengine").rglob("*.py"))
                 if "__pycache__" not in path.parts)
    with tarfile.open(destination / filename, "w:gz") as archive:
        for path in paths:
            info = archive.gettarinfo(str(path), arcname=f"{base}/{path.relative_to(ROOT).as_posix()}")
            info.mtime = 0
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            with open(path, "rb") as handle:
                archive.addfile(info, handle)
    return filename
