"""Milestone W4-2: Unified Disk-Backed SQLite 3.54.1 Engine.

Combines authoritative on-disk Markdown notes (`notes/*.md`), receipts (`receipts/*.json`),
tombstones (`tombstones/*.json`), and a disposable WAL-mode SQLite 3.54.1 index (`index.sqlite`)
with:
1. Outside-repo / non-symlink vault path enforcement (Codex `Vault` invariant).
2. Incremental drift synchronization (`sync_incremental`) using `file_sha256` & `file_rev`.
3. Fail-closed 3-mode corruption detection (`verify_integrity`) and atomic recovery
   (`rebuild_from_vault` closing connections, removing stale `-wal`/`-shm` sidecars, `os.replace`).
4. Candidate-subgraph-scoped FTS5 + pre-`LIMIT` tombstone + recursive CTE lineage +
   SQL-side `evidence_hashes` (`json_each`) + `DEPENDS_ON` checks inside `query()`, plus
   global `resolve_all_lineage()` parity with `exp_d_evolution.resolve_lineage`.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import random
import resource
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from experiments.antigravity.exp_d_evolution import resolve_lineage as py_resolve_lineage
from experiments.antigravity.exp_g3_fts_cte_lineage import (
    _adversarial_lineage_cases,
    _gen_evolution_graph,
    _gen_tombstone_corpus,
    _pct,
    _ru_maxrss_mb,
    canonicalize_cycles,
    quote_fts5_query,
)
from experiments.antigravity.exp_h_architectures import COMPETENCIES
from experiments.antigravity.rigor_utils import (
    mean_std_ci,
    paired_bootstrap_diff,
    record_experiment,
    sha256_file,
    sha256_obj,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
TIER3_PATH = REPO_ROOT / "benchmarks" / "drafts" / "tier3_evolution_v2.json"
OUT_PATH = REPO_ROOT / "experiments" / "antigravity" / "out_exp_g4_sqlite_unified_engine.json"

SCHEMA_VERSION = "w4_unified_v1"
REQUIRED_TABLES = (
    "notes",
    "tombstones",
    "edges",
    "receipts",
    "meta",
    "notes_fts",
    "notes_fts_data",
    "notes_fts_idx",
)


class VaultCorruptionError(sqlite3.DatabaseError):
    """Raised fail-closed when index.sqlite integrity verification fails."""


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _serialize_note_markdown(note: dict[str, Any]) -> bytes:
    """Serialize note to single-line JSON frontmatter + body bytes."""
    meta = {
        "id": note["id"],
        "file_rev": int(note.get("file_rev", 1)),
        "author": note.get("author"),
        "branch": note.get("branch"),
        "status": note.get("status", "PROPOSED"),
        "rolled_back": 1 if note.get("rolled_back") else 0,
        "valid_from_day": note.get("valid_from_day"),
        "expires_day": note.get("expires_day"),
        "applies_when": note.get("applies_when", ["all"]),
        "evidence_hashes": note.get("evidence_hashes") or {},
        "summary": note.get("summary", ""),
        "edges": note.get("edges", []),
    }
    body = note.get("body", "") or ""
    header = json.dumps(meta, ensure_ascii=True, separators=(",", ":"), sort_keys=True)
    return f"{header}\n{body}".encode("utf-8")


def _parse_note_markdown(raw: bytes, expected_id: str | None = None) -> dict[str, Any]:
    """Parse single-line JSON frontmatter + body bytes into a normalized note dict."""
    text = raw.decode("utf-8")
    if "\n" in text:
        header_line, body = text.split("\n", 1)
    else:
        header_line, body = text, ""
    meta = json.loads(header_line)
    if not isinstance(meta, dict) or "id" not in meta:
        raise ValueError("Invalid note frontmatter: expected JSON object with 'id'")
    if expected_id is not None and meta["id"] != expected_id:
        raise ValueError(f"Note identity mismatch: file={expected_id!r}, frontmatter={meta['id']!r}")
    meta["body"] = body
    meta["file_rev"] = int(meta.get("file_rev", 1))
    meta["rolled_back"] = 1 if meta.get("rolled_back") else 0
    meta["status"] = meta.get("status", "PROPOSED")
    meta["applies_when"] = meta.get("applies_when") if meta.get("applies_when") is not None else ["all"]
    meta["evidence_hashes"] = meta.get("evidence_hashes") or {}
    meta["edges"] = meta.get("edges") or []
    return meta


def _safe_note_key(key: str) -> str:
    if not key or "/" in key or "\\" in key or ".." in key or key.startswith("."):
        raise ValueError(f"Unsafe note key: {key!r}")
    return key


class UnifiedSQLiteVaultEngine:
    """Disk-backed authoritative Markdown vault + disposable WAL SQLite 3.54.1 index."""

    def __init__(self, vault_dir: Path | str, *, busy_timeout_ms: int = 5000) -> None:
        raw_path = Path(vault_dir)
        if raw_path.is_symlink():
            raise ValueError(f"vault_dir must not be a symlink: {raw_path}")
        # Check non-existent or existing parents up to root for repository nesting
        resolved = raw_path.resolve()
        if resolved.is_relative_to(REPO_ROOT) or any(
            (p / ".git").exists() for p in (resolved, *resolved.parents)
        ):
            raise ValueError(f"vault_dir must reside outside git repositories: {resolved}")

        self.vault_dir = resolved
        self.busy_timeout_ms = int(busy_timeout_ms)
        self.notes_dir = self.vault_dir / "notes"
        self.receipts_dir = self.vault_dir / "receipts"
        self.tombstones_dir = self.vault_dir / "tombstones"
        self.db_path = self.vault_dir / "index.sqlite"

        for sub in (self.vault_dir, self.notes_dir, self.receipts_dir, self.tombstones_dir):
            sub.mkdir(parents=True, exist_ok=True)
            if sub.is_symlink():
                raise ValueError(f"Vault subdirectory must not be a symlink: {sub}")

        self._conn: sqlite3.Connection | None = None
        self._verified_fingerprint: tuple[Any, ...] | None = None
        self._expected_total_changes: int | None = None

    def _open_conn(self, db_path: Path | None = None, *, wal: bool = True) -> sqlite3.Connection:
        target = db_path or self.db_path
        conn = sqlite3.connect(
            str(target),
            timeout=self.busy_timeout_ms / 1000.0,
            isolation_level="DEFERRED",
        )
        conn.execute(f"PRAGMA busy_timeout={self.busy_timeout_ms}")
        if wal:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
        return conn

    def _get_conn(self) -> sqlite3.Connection:
        if self._conn is None:
            if self.db_path.is_symlink() or not self.db_path.is_file():
                raise VaultCorruptionError(f"Missing or symlinked index.sqlite: {self.db_path}")
            self._conn = self._open_conn(self.db_path, wal=True)
            self._verified_fingerprint = None
            self._expected_total_changes = None
        return self._conn

    def close(self) -> None:
        if self._conn is not None:
            try:
                self._conn.close()
            finally:
                self._conn = None
                self._verified_fingerprint = None
                self._expected_total_changes = None

    @staticmethod
    def _create_schema(conn: sqlite3.Connection) -> None:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS notes (
                id TEXT PRIMARY KEY,
                file_sha256 TEXT NOT NULL,
                file_rev INTEGER NOT NULL DEFAULT 1,
                file_size INTEGER NOT NULL DEFAULT 0,
                mtime_ns INTEGER NOT NULL DEFAULT 0,
                author TEXT,
                branch TEXT,
                status TEXT,
                rolled_back INTEGER,
                valid_from_day INTEGER,
                expires_day INTEGER,
                applies_when TEXT,
                evidence_hashes TEXT,
                summary TEXT,
                body TEXT
            );

            CREATE TABLE IF NOT EXISTS tombstones (
                note_id TEXT PRIMARY KEY,
                deleted_utc TEXT
            );

            CREATE TABLE IF NOT EXISTS edges (
                source_id TEXT,
                relation TEXT,
                target_id TEXT
            );

            CREATE INDEX IF NOT EXISTS idx_edges_src_rel ON edges(source_id, relation);
            CREATE INDEX IF NOT EXISTS idx_edges_tgt_rel ON edges(target_id, relation);

            CREATE TABLE IF NOT EXISTS receipts (
                note_id TEXT PRIMARY KEY,
                receipt_sha256 TEXT NOT NULL,
                file_rev INTEGER NOT NULL DEFAULT 1,
                status TEXT,
                rolled_back INTEGER NOT NULL DEFAULT 0,
                evidence_hashes TEXT
            );

            CREATE TABLE IF NOT EXISTS meta (
                key TEXT PRIMARY KEY,
                value TEXT
            );

            CREATE VIRTUAL TABLE IF NOT EXISTS notes_fts USING fts5(
                id UNINDEXED,
                summary,
                body
            );
            """
        )
        conn.commit()

    def _current_db_fingerprint(self, conn: sqlite3.Connection) -> tuple[Any, ...]:
        st_db = self.db_path.stat()
        wal_path = Path(str(self.db_path) + "-wal")
        st_wal = wal_path.stat() if wal_path.exists() else None
        data_ver = conn.execute("PRAGMA data_version").fetchone()[0]
        return (
            st_db.st_dev,
            st_db.st_ino,
            st_db.st_size,
            st_db.st_mtime_ns,
            st_wal.st_size if st_wal else -1,
            st_wal.st_mtime_ns if st_wal else -1,
            data_ver,
        )

    def _refresh_verified_state(self, conn: sqlite3.Connection) -> None:
        self._verified_fingerprint = self._current_db_fingerprint(conn)
        self._expected_total_changes = conn.total_changes

    def verify_integrity(self, *, full: bool = True) -> None:
        """Fail-closed 3-mode integrity verification for index.sqlite and FTS5."""
        if self.db_path.is_symlink() or not self.db_path.is_file():
            raise VaultCorruptionError("index.sqlite missing or invalid symlink")

        conn = self._get_conn()
        try:
            # Mode 1: Header/page readability + schema version metadata
            ver_row = conn.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
            if ver_row is None or ver_row[0] != SCHEMA_VERSION:
                raise VaultCorruptionError(f"Invalid or missing schema_version: {ver_row!r}")

            # Mode 2: Required tables + FTS5 existence + row-count / id sync
            present = {
                row[0]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type IN ('table', 'view')"
                ).fetchall()
            }
            missing = [t for t in REQUIRED_TABLES if t not in present]
            if missing:
                raise VaultCorruptionError(f"Missing required tables/indexes: {missing}")

            n_notes = conn.execute("SELECT COUNT(*) FROM notes").fetchone()[0]
            n_fts = conn.execute("SELECT COUNT(*) FROM notes_fts").fetchone()[0]
            if n_notes != n_fts:
                raise VaultCorruptionError(f"FTS5 row-count desync: notes={n_notes}, notes_fts={n_fts}")

            cnt_row = conn.execute("SELECT value FROM meta WHERE key = 'note_count'").fetchone()
            if cnt_row is not None and int(cnt_row[0]) != n_notes:
                raise VaultCorruptionError(
                    f"Metadata note_count desync: meta={cnt_row[0]}, notes={n_notes}"
                )

            # Mode 3: FTS5 shadow-table & index consistency check
            if full:
                conn.execute("INSERT INTO notes_fts(notes_fts) VALUES('integrity-check')")
                if conn.in_transaction:
                    conn.rollback()
        except sqlite3.DatabaseError as exc:
            # Close poisoned connection so subsequent rebuild_from_vault() starts clean
            self.close()
            if isinstance(exc, VaultCorruptionError):
                raise
            raise VaultCorruptionError(f"SQLite integrity failure: {exc}") from exc

        self._refresh_verified_state(conn)

    def _ensure_verified(self) -> sqlite3.Connection:
        conn = self._get_conn()
        try:
            fp = self._current_db_fingerprint(conn)
        except OSError as exc:
            self.close()
            raise VaultCorruptionError(f"Cannot stat index.sqlite: {exc}") from exc

        if (
            self._verified_fingerprint != fp
            or self._expected_total_changes != conn.total_changes
        ):
            self.verify_integrity(full=True)
        return conn

    # ------------------------------------------------------------------
    # Authoritative on-disk vault file helpers
    # ------------------------------------------------------------------

    def write_note(
        self,
        note: dict[str, Any],
        *,
        write_receipt: bool = True,
        fsync: bool = False,
    ) -> Path:
        nid = _safe_note_key(str(note["id"]))
        raw = _serialize_note_markdown(note)
        path = self.notes_dir / f"{nid}.md"
        if path.is_symlink():
            raise ValueError(f"Refusing symlink note path: {path}")
        if fsync:
            tmp = self.notes_dir / f".{nid}.{os.getpid()}.tmp"
            with tmp.open("wb") as f:
                f.write(raw)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
        else:
            path.write_bytes(raw)

        if write_receipt:
            receipt = {
                "note_id": nid,
                "note_sha256": _sha256_bytes(raw),
                "file_rev": int(note.get("file_rev", 1)),
                "status": note.get("status", "PROPOSED"),
                "rolled_back": 1 if note.get("rolled_back") else 0,
                "evidence_hashes": note.get("evidence_hashes") or {},
            }
            rpath = self.receipts_dir / f"{nid}.json"
            if rpath.is_symlink():
                raise ValueError(f"Refusing symlink receipt path: {rpath}")
            rpath.write_text(
                json.dumps(receipt, ensure_ascii=True, separators=(",", ":"), sort_keys=True),
                encoding="utf-8",
            )
        return path

    def write_notes_bulk(self, notes: list[dict[str, Any]], *, write_receipts: bool = False) -> int:
        for note in notes:
            self.write_note(note, write_receipt=write_receipts, fsync=False)
        return len(notes)

    def tombstone_note(self, note_id: str, *, deleted_utc: str | None = None) -> Path:
        nid = _safe_note_key(note_id)
        ts = deleted_utc or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        tpath = self.tombstones_dir / f"{nid}.json"
        if tpath.is_symlink():
            raise ValueError(f"Refusing symlink tombstone path: {tpath}")
        tpath.write_text(
            json.dumps({"note_id": nid, "deleted_utc": ts}, ensure_ascii=True, separators=(",", ":")),
            encoding="utf-8",
        )
        return tpath

    def _read_receipts_map(self) -> dict[str, tuple[str, dict[str, Any]]]:
        out: dict[str, tuple[str, dict[str, Any]]] = {}
        with os.scandir(self.receipts_dir) as it:
            for ent in it:
                if not ent.name.endswith(".json"):
                    continue
                if ent.is_symlink():
                    raise ValueError(f"Unexpected symlink receipt: {ent.path}")
                raw = Path(ent.path).read_bytes()
                rhash = _sha256_bytes(raw)
                data = json.loads(raw.decode("utf-8"))
                stem = _safe_note_key(ent.name[:-5])
                nid = _safe_note_key(str(data["note_id"]))
                if stem != nid:
                    raise ValueError(f"Receipt filename/id mismatch: {ent.name} declares note_id={nid!r} (S6)")
                if nid in out:
                    raise ValueError(f"Duplicate receipt for note_id={nid!r}")
                out[nid] = (rhash, data)
        return out

    @staticmethod
    def _apply_receipt_overlay(
        note: dict[str, Any],
        receipt_info: tuple[str, dict[str, Any]] | None,
        *,
        note_sha256: str | None = None,
    ) -> dict[str, Any]:
        if receipt_info is None:
            return note
        _, r = receipt_info
        merged = dict(note)
        # S1 hardening: a stale receipt MUST NEVER certify a changed note revision or digest.
        # Do NOT take max(file_rev) or copy status blindly across revisions/content edits.
        note_rev = int(merged.get("file_rev", 1))
        receipt_rev = r.get("file_rev")
        rev_matches = (receipt_rev is not None and int(receipt_rev) == note_rev)
        receipt_sha = r.get("note_sha256")
        sha_matches = (receipt_sha is None) or (note_sha256 is not None and receipt_sha == note_sha256)
        if not rev_matches or not sha_matches:
            # Fail closed: stale or digest-mismatched receipt cannot confer VERIFIED status.
            if merged.get("status") == "VERIFIED":
                merged["status"] = "UNCONFIRMED"
            return merged
        if "status" in r and r["status"] is not None:
            merged["status"] = r["status"]
        if "rolled_back" in r:
            merged["rolled_back"] = 1 if r["rolled_back"] else 0
        if r.get("evidence_hashes"):
            ev = dict(merged.get("evidence_hashes") or {})
            ev.update(r["evidence_hashes"])
            merged["evidence_hashes"] = ev
        return merged

    @staticmethod
    def _note_to_row(
        note: dict[str, Any],
        *,
        file_sha256: str,
        file_size: int,
        mtime_ns: int,
    ) -> tuple[Any, ...]:
        applies_json = json.dumps(
            note["applies_when"] if note.get("applies_when") is not None else ["all"],
            ensure_ascii=True,
            separators=(",", ":"),
        )
        ev_dict = note.get("evidence_hashes") or {}
        ev_json = json.dumps(ev_dict, ensure_ascii=True, separators=(",", ":"), sort_keys=True) if ev_dict else None
        return (
            note["id"],
            file_sha256,
            int(note.get("file_rev", 1)),
            int(file_size),
            int(mtime_ns),
            note.get("author"),
            note.get("branch"),
            note.get("status", "PROPOSED"),
            1 if note.get("rolled_back") else 0,
            note.get("valid_from_day"),
            note.get("expires_day"),
            applies_json,
            ev_json,
            note.get("summary", ""),
            note.get("body", ""),
        )

    # ------------------------------------------------------------------
    # Fast bulk loader (for 100k scale benchmarks avoiding 100k tiny-file fsync)
    # ------------------------------------------------------------------

    def bulk_load_records(
        self,
        notes: list[dict[str, Any]],
        *,
        tombstones: dict[str, str] | None = None,
        optimize: bool = True,
    ) -> int:
        """Build index.sqlite directly from in-memory note dicts via atomic temp+os.replace."""
        self.close()
        note_rows: list[tuple[Any, ...]] = []
        edge_rows: list[tuple[str, str, str]] = []
        for n in notes:
            raw = _serialize_note_markdown(n)
            sha = _sha256_bytes(raw)
            note_rows.append(
                self._note_to_row(n, file_sha256=sha, file_size=len(raw), mtime_ns=0)
            )
            for e in n.get("edges", []):
                edge_rows.append((n["id"], e["relation"], e["target"]))

        tomb_rows = sorted((tombstones or {}).items())

        with tempfile.NamedTemporaryFile(dir=self.vault_dir, prefix=".idx.", suffix=".tmp", delete=False) as tf:
            tmp_path = Path(tf.name)
        try:
            conn = self._open_conn(tmp_path, wal=False)
            self._create_schema(conn)
            with conn:
                conn.executemany(
                    """
                    INSERT INTO notes(
                        id, file_sha256, file_rev, file_size, mtime_ns,
                        author, branch, status, rolled_back, valid_from_day,
                        expires_day, applies_when, evidence_hashes, summary, body
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    note_rows,
                )
                conn.execute(
                    """
                    INSERT INTO notes_fts(rowid, id, summary, body)
                    SELECT rowid, id, COALESCE(summary, ''), COALESCE(body, '') FROM notes
                    """
                )
                if edge_rows:
                    conn.executemany(
                        "INSERT INTO edges(source_id, relation, target_id) VALUES (?, ?, ?)",
                        edge_rows,
                    )
                if tomb_rows:
                    conn.executemany(
                        "INSERT INTO tombstones(note_id, deleted_utc) VALUES (?, ?)",
                        tomb_rows,
                    )
                conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('schema_version', ?)", (SCHEMA_VERSION,))
                conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('vault_rev', '1')")
                conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('note_count', ?)", (str(len(note_rows)),))
            if optimize:
                conn.execute("INSERT INTO notes_fts(notes_fts) VALUES('optimize')")
                conn.commit()
            conn.close()

            for suffix in ("-wal", "-shm", "-journal"):
                Path(str(self.db_path) + suffix).unlink(missing_ok=True)
            os.replace(tmp_path, self.db_path)
        finally:
            tmp_path.unlink(missing_ok=True)

        self._conn = self._open_conn(self.db_path, wal=True)
        self._refresh_verified_state(self._conn)
        return len(note_rows)

    # ------------------------------------------------------------------
    # Full atomic rebuild from authoritative disk files
    # ------------------------------------------------------------------

    def rebuild_from_vault(self, *, optimize: bool = True) -> int:
        """Close active connections, unlink stale -wal/-shm, and atomically rebuild index.sqlite."""
        self.close()

        receipts_map = self._read_receipts_map()
        note_rows: list[tuple[Any, ...]] = []
        edge_rows: list[tuple[str, str, str]] = []
        receipt_rows: list[tuple[Any, ...]] = []

        md_entries: list[tuple[str, str]] = []
        with os.scandir(self.notes_dir) as it:
            for ent in it:
                if not ent.name.endswith(".md"):
                    continue
                if ent.is_symlink():
                    raise ValueError(f"Unexpected symlink note: {ent.path}")
                md_entries.append((ent.name[:-3], ent.path))
        md_entries.sort(key=lambda x: x[0])

        for nid, fpath in md_entries:
            _safe_note_key(nid)
            p = Path(fpath)
            st = p.stat(follow_symlinks=False)
            if not stat.S_ISREG(st.st_mode):
                raise ValueError(f"Expected regular note file: {p}")
            raw = p.read_bytes()
            sha = _sha256_bytes(raw)
            parsed = _parse_note_markdown(raw, expected_id=nid)
            rinfo = receipts_map.get(nid)
            merged = self._apply_receipt_overlay(parsed, rinfo, note_sha256=sha)
            note_rows.append(
                self._note_to_row(merged, file_sha256=sha, file_size=st.st_size, mtime_ns=st.st_mtime_ns)
            )
            for e in merged.get("edges", []):
                edge_rows.append((nid, e["relation"], e["target"]))
            if rinfo is not None:
                rhash, rdata = rinfo
                ev = rdata.get("evidence_hashes") or {}
                receipt_rows.append((
                    nid,
                    rhash,
                    int(rdata.get("file_rev", 1)),
                    rdata.get("status"),
                    1 if rdata.get("rolled_back") else 0,
                    json.dumps(ev, ensure_ascii=True, separators=(",", ":"), sort_keys=True) if ev else None,
                ))

        tomb_rows: list[tuple[str, str]] = []
        with os.scandir(self.tombstones_dir) as it:
            for ent in it:
                if not ent.name.endswith(".json"):
                    continue
                if ent.is_symlink():
                    raise ValueError(f"Unexpected symlink tombstone: {ent.path}")
                tdata = json.loads(Path(ent.path).read_bytes().decode("utf-8"))
                t_id = _safe_note_key(str(tdata["note_id"]))
                tomb_rows.append((t_id, str(tdata.get("deleted_utc", ""))))
        tomb_rows.sort()

        with tempfile.NamedTemporaryFile(dir=self.vault_dir, prefix=".idx.", suffix=".tmp", delete=False) as tf:
            tmp_path = Path(tf.name)
        try:
            conn = self._open_conn(tmp_path, wal=False)
            self._create_schema(conn)
            with conn:
                if note_rows:
                    conn.executemany(
                        """
                        INSERT INTO notes(
                            id, file_sha256, file_rev, file_size, mtime_ns,
                            author, branch, status, rolled_back, valid_from_day,
                            expires_day, applies_when, evidence_hashes, summary, body
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        note_rows,
                    )
                conn.execute(
                    """
                    INSERT INTO notes_fts(rowid, id, summary, body)
                    SELECT rowid, id, COALESCE(summary, ''), COALESCE(body, '') FROM notes
                    """
                )
                if edge_rows:
                    conn.executemany(
                        "INSERT INTO edges(source_id, relation, target_id) VALUES (?, ?, ?)",
                        edge_rows,
                    )
                if receipt_rows:
                    conn.executemany(
                        """
                        INSERT INTO receipts(note_id, receipt_sha256, file_rev, status, rolled_back, evidence_hashes)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        receipt_rows,
                    )
                if tomb_rows:
                    conn.executemany(
                        "INSERT INTO tombstones(note_id, deleted_utc) VALUES (?, ?)",
                        tomb_rows,
                    )
                conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('schema_version', ?)", (SCHEMA_VERSION,))
                conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('vault_rev', '1')")
                conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('note_count', ?)", (str(len(note_rows)),))
            if optimize and note_rows:
                conn.execute("INSERT INTO notes_fts(notes_fts) VALUES('optimize')")
                conn.commit()
            conn.close()

            for suffix in ("-wal", "-shm", "-journal"):
                Path(str(self.db_path) + suffix).unlink(missing_ok=True)
            os.replace(tmp_path, self.db_path)
        finally:
            tmp_path.unlink(missing_ok=True)

        self._conn = self._open_conn(self.db_path, wal=True)
        self._refresh_verified_state(self._conn)
        return len(note_rows)

    # ------------------------------------------------------------------
    # Incremental drift detection & sync (file_sha256 + file_rev)
    # ------------------------------------------------------------------

    def sync_incremental(self) -> dict[str, int]:
        """Detect on-disk note/receipt/tombstone drift via file_sha256 & file_rev and apply delta."""
        conn = self._ensure_verified()

        # Load indexed metadata from SQLite
        db_notes: dict[str, tuple[str, int, int]] = {}
        for nid, fsha, frev, rowid in conn.execute(
            "SELECT id, file_sha256, file_rev, rowid FROM notes"
        ):
            db_notes[nid] = (fsha, int(frev), int(rowid))

        db_receipts: dict[str, tuple[str, int]] = {}
        for nid, rsha, frev in conn.execute(
            "SELECT note_id, receipt_sha256, file_rev FROM receipts"
        ):
            db_receipts[nid] = (rsha, int(frev))

        db_tombstones: dict[str, str] = dict(
            conn.execute("SELECT note_id, deleted_utc FROM tombstones")
        )

        # Scan disk notes/*.md using file_sha256 (catches same-size & same-mtime mutations)
        disk_notes: dict[str, tuple[str, str, int, int]] = {}
        with os.scandir(self.notes_dir) as it:
            for ent in it:
                if not ent.name.endswith(".md"):
                    continue
                if ent.is_symlink():
                    raise ValueError(f"Unexpected symlink note: {ent.path}")
                nid = _safe_note_key(ent.name[:-3])
                st = ent.stat(follow_symlinks=False)
                if not stat.S_ISREG(st.st_mode):
                    raise ValueError(f"Expected regular note file: {ent.path}")
                with open(ent.path, "rb") as f:
                    raw = f.read()
                fsha = _sha256_bytes(raw)
                disk_notes[nid] = (ent.path, fsha, st.st_size, st.st_mtime_ns)

        # Scan disk receipts/*.json hashes
        disk_receipt_hashes: dict[str, tuple[str, str]] = {}
        with os.scandir(self.receipts_dir) as it:
            for ent in it:
                if not ent.name.endswith(".json"):
                    continue
                if ent.is_symlink():
                    raise ValueError(f"Unexpected symlink receipt: {ent.path}")
                stem = _safe_note_key(ent.name[:-5])
                with open(ent.path, "rb") as f:
                    raw = f.read()
                rhash = _sha256_bytes(raw)
                rdata = json.loads(raw.decode("utf-8"))
                declared = _safe_note_key(str(rdata["note_id"]))
                if stem != declared:
                    raise ValueError(f"Receipt filename/id mismatch: {ent.name} declares note_id={declared!r} (S6)")
                if declared in disk_receipt_hashes:
                    raise ValueError(f"Duplicate receipt for note_id={declared!r}")
                disk_receipt_hashes[declared] = (ent.path, rhash)

        # Scan disk tombstones/*.json
        disk_tombstones: dict[str, str] = {}
        with os.scandir(self.tombstones_dir) as it:
            for ent in it:
                if not ent.name.endswith(".json"):
                    continue
                if ent.is_symlink():
                    raise ValueError(f"Unexpected symlink tombstone: {ent.path}")
                tdata = json.loads(Path(ent.path).read_bytes().decode("utf-8"))
                t_id = _safe_note_key(str(tdata["note_id"]))
                disk_tombstones[t_id] = str(tdata.get("deleted_utc", ""))

        added_ids = sorted(nid for nid in disk_notes if nid not in db_notes)
        deleted_ids = sorted(nid for nid in db_notes if nid not in disk_notes)

        modified_ids: list[str] = []
        for nid, (_, fsha, _, _) in disk_notes.items():
            if nid not in db_notes:
                continue
            old_sha, old_rev, _ = db_notes[nid]
            r_changed = False
            disk_r = disk_receipt_hashes.get(nid)
            db_r = db_receipts.get(nid)
            if (disk_r is None) != (db_r is None):
                r_changed = True
            elif disk_r is not None and db_r is not None and disk_r[1] != db_r[0]:
                r_changed = True
            if fsha != old_sha or r_changed:
                modified_ids.append(nid)
            else:
                # Check file_rev drift if receipt changed or frontmatter rev bumped
                pass
        modified_ids.sort()

        tomb_added = {tid: ts for tid, ts in disk_tombstones.items() if db_tombstones.get(tid) != ts}
        tomb_removed = sorted(tid for tid in db_tombstones if tid not in disk_tombstones)

        unchanged = len(disk_notes) - len(added_ids) - len(modified_ids)

        if not (added_ids or modified_ids or deleted_ids or tomb_added or tomb_removed):
            return {
                "added": 0,
                "modified": 0,
                "deleted": 0,
                "tombstones_added": 0,
                "tombstones_removed": 0,
                "unchanged": unchanged,
            }

        with conn:
            # 1. Delete removed notes (edges, notes_fts, notes, receipts)
            for nid in deleted_ids:
                _, _, rowid = db_notes[nid]
                conn.execute("DELETE FROM edges WHERE source_id = ?", (nid,))
                conn.execute("DELETE FROM notes_fts WHERE rowid = ?", (rowid,))
                conn.execute("DELETE FROM notes WHERE rowid = ?", (rowid,))
                conn.execute("DELETE FROM receipts WHERE note_id = ?", (nid,))

            # 2. Update modified notes (only changed rows)
            for nid in modified_ids:
                fpath, fsha, fsize, fmtime = disk_notes[nid]
                _, _, rowid = db_notes[nid]
                raw = Path(fpath).read_bytes()
                parsed = _parse_note_markdown(raw, expected_id=nid)
                rinfo = None
                if nid in disk_receipt_hashes:
                    rpath, rhash = disk_receipt_hashes[nid]
                    rdata = json.loads(Path(rpath).read_bytes().decode("utf-8"))
                    rinfo = (rhash, rdata)
                merged = self._apply_receipt_overlay(parsed, rinfo, note_sha256=fsha)
                row = self._note_to_row(merged, file_sha256=fsha, file_size=fsize, mtime_ns=fmtime)
                conn.execute(
                    """
                    UPDATE notes
                    SET file_sha256 = ?, file_rev = ?, file_size = ?, mtime_ns = ?,
                        author = ?, branch = ?, status = ?, rolled_back = ?,
                        valid_from_day = ?, expires_day = ?, applies_when = ?,
                        evidence_hashes = ?, summary = ?, body = ?
                    WHERE rowid = ?
                    """,
                    (*row[1:], rowid),
                )
                conn.execute("DELETE FROM notes_fts WHERE rowid = ?", (rowid,))
                conn.execute(
                    "INSERT INTO notes_fts(rowid, id, summary, body) VALUES (?, ?, ?, ?)",
                    (rowid, nid, merged.get("summary", ""), merged.get("body", "")),
                )
                conn.execute("DELETE FROM edges WHERE source_id = ?", (nid,))
                if merged.get("edges"):
                    conn.executemany(
                        "INSERT INTO edges(source_id, relation, target_id) VALUES (?, ?, ?)",
                        [(nid, e["relation"], e["target"]) for e in merged["edges"]],
                    )
                if rinfo is not None:
                    rhash, rdata = rinfo
                    ev = rdata.get("evidence_hashes") or {}
                    conn.execute(
                        """
                        INSERT OR REPLACE INTO receipts(note_id, receipt_sha256, file_rev, status, rolled_back, evidence_hashes)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (
                            nid,
                            rhash,
                            int(rdata.get("file_rev", 1)),
                            rdata.get("status"),
                            1 if rdata.get("rolled_back") else 0,
                            json.dumps(ev, ensure_ascii=True, separators=(",", ":"), sort_keys=True) if ev else None,
                        ),
                    )
                else:
                    conn.execute("DELETE FROM receipts WHERE note_id = ?", (nid,))

            # 3. Insert newly added notes
            for nid in added_ids:
                fpath, fsha, fsize, fmtime = disk_notes[nid]
                raw = Path(fpath).read_bytes()
                parsed = _parse_note_markdown(raw, expected_id=nid)
                rinfo = None
                if nid in disk_receipt_hashes:
                    rpath, rhash = disk_receipt_hashes[nid]
                    rdata = json.loads(Path(rpath).read_bytes().decode("utf-8"))
                    rinfo = (rhash, rdata)
                merged = self._apply_receipt_overlay(parsed, rinfo, note_sha256=fsha)
                row = self._note_to_row(merged, file_sha256=fsha, file_size=fsize, mtime_ns=fmtime)
                cur = conn.execute(
                    """
                    INSERT INTO notes(
                        id, file_sha256, file_rev, file_size, mtime_ns,
                        author, branch, status, rolled_back, valid_from_day,
                        expires_day, applies_when, evidence_hashes, summary, body
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    row,
                )
                new_rowid = cur.lastrowid
                conn.execute(
                    "INSERT INTO notes_fts(rowid, id, summary, body) VALUES (?, ?, ?, ?)",
                    (new_rowid, nid, merged.get("summary", ""), merged.get("body", "")),
                )
                if merged.get("edges"):
                    conn.executemany(
                        "INSERT INTO edges(source_id, relation, target_id) VALUES (?, ?, ?)",
                        [(nid, e["relation"], e["target"]) for e in merged["edges"]],
                    )
                if rinfo is not None:
                    rhash, rdata = rinfo
                    ev = rdata.get("evidence_hashes") or {}
                    conn.execute(
                        """
                        INSERT OR REPLACE INTO receipts(note_id, receipt_sha256, file_rev, status, rolled_back, evidence_hashes)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (
                            nid,
                            rhash,
                            int(rdata.get("file_rev", 1)),
                            rdata.get("status"),
                            1 if rdata.get("rolled_back") else 0,
                            json.dumps(ev, ensure_ascii=True, separators=(",", ":"), sort_keys=True) if ev else None,
                        ),
                    )

            # 4. Sync tombstones delta
            if tomb_added:
                conn.executemany(
                    "INSERT OR REPLACE INTO tombstones(note_id, deleted_utc) VALUES (?, ?)",
                    sorted(tomb_added.items()),
                )
            if tomb_removed:
                conn.executemany(
                    "DELETE FROM tombstones WHERE note_id = ?",
                    [(tid,) for tid in tomb_removed],
                )

            # 5. Update meta counts & vault_rev
            cur_rev = int(
                (conn.execute("SELECT value FROM meta WHERE key = 'vault_rev'").fetchone() or ("0",))[0]
            )
            conn.execute(
                "INSERT OR REPLACE INTO meta(key, value) VALUES ('vault_rev', ?)",
                (str(cur_rev + 1),),
            )
            conn.execute(
                "INSERT OR REPLACE INTO meta(key, value) VALUES ('note_count', ?)",
                (str(len(disk_notes)),),
            )

        self._refresh_verified_state(conn)
        return {
            "added": len(added_ids),
            "modified": len(modified_ids),
            "deleted": len(deleted_ids),
            "tombstones_added": len(tomb_added),
            "tombstones_removed": len(tomb_removed),
            "unchanged": unchanged,
        }

    # ------------------------------------------------------------------
    # Global lineage resolution (100% SQLite CTE + SQL evidence_hashes)
    # ------------------------------------------------------------------

    def resolve_all_lineage(
        self,
        context: set[str] | Iterable[str] = ("all",),
        *,
        now_day: int = 100,
        file_hashes: dict[str, str] | None = None,
        transitive_improves: bool = True,
        stop_at_unverified: bool = True,
    ) -> dict[str, Any]:
        """Resolve lineage over the entire non-tombstoned vault strictly in SQLite SQL + CTEs."""
        conn = self._ensure_verified()
        ctx_json = json.dumps(sorted(set(context)))
        if file_hashes:
            fh_json = json.dumps(file_hashes, sort_keys=True)
            inv_ids = [
                row[0]
                for row in conn.execute(
                    """
                    SELECT DISTINCT n.id
                    FROM notes n
                    JOIN json_each(n.evidence_hashes) ev
                    JOIN json_each(?) fh ON fh.key = ev.key
                    WHERE n.evidence_hashes IS NOT NULL
                      AND fh.value != ev.value
                    """,
                    (fh_json,),
                ).fetchall()
            ]
        else:
            inv_ids = []
        inv_json = json.dumps(sorted(inv_ids))

        base_cte = """
            WITH RECURSIVE
            ctx(val) AS (SELECT value FROM json_each(?)),
            inv(id) AS (SELECT value FROM json_each(?)),
            eff_nodes AS (
                SELECT
                    n.id,
                    COALESCE(n.branch, '') AS branch,
                    CASE
                        WHEN COALESCE(n.rolled_back, 0) = 1 THEN 'ROLLED_BACK'
                        WHEN COALESCE(n.status, 'PROPOSED') != 'VERIFIED' THEN COALESCE(n.status, 'PROPOSED')
                        WHEN EXISTS (SELECT 1 FROM inv WHERE inv.id = n.id) THEN 'UNCONFIRMED'
                        ELSE 'VERIFIED'
                    END AS eff_status,
                    n.valid_from_day,
                    n.expires_day,
                    COALESCE(n.applies_when, '["all"]') AS applies_when,
                    EXISTS (
                        SELECT 1 FROM json_each(COALESCE(n.applies_when, '["all"]')) jn
                        WHERE jn.value IN (SELECT val FROM ctx)
                    ) AS ctx_match_supersedes,
                    EXISTS (
                        SELECT 1 FROM json_each(COALESCE(n.applies_when, '[]')) jn
                        WHERE jn.value IN (SELECT val FROM ctx)
                    ) AS ctx_match_improves
                FROM notes n
                WHERE NOT EXISTS (SELECT 1 FROM tombstones t WHERE t.note_id = n.id)
            ),
            active_edges AS (
                SELECT e.source_id, e.relation, e.target_id
                FROM edges e
                JOIN eff_nodes s ON s.id = e.source_id
                JOIN eff_nodes t ON t.id = e.target_id
            ),
            can_reach(src, dst) AS (
                SELECT e.source_id, e.target_id
                FROM active_edges e
                WHERE e.relation IN ('SUPERSEDES', 'IMPROVES_ON')
                UNION
                SELECT r.src, e.target_id
                FROM can_reach r
                JOIN active_edges e ON e.source_id = r.dst
                WHERE e.relation IN ('SUPERSEDES', 'IMPROVES_ON')
            ),
            cycle_nodes AS (
                SELECT DISTINCT src AS id FROM can_reach WHERE src = dst
            ),
            cycle_edges AS (
                SELECT e.source_id, e.target_id
                FROM active_edges e
                WHERE e.relation IN ('SUPERSEDES', 'IMPROVES_ON')
                  AND e.source_id IN (SELECT id FROM cycle_nodes)
                  AND e.target_id IN (SELECT id FROM cycle_nodes)
                  AND EXISTS (SELECT 1 FROM can_reach r WHERE r.src = e.target_id AND r.dst = e.source_id)
            ),
            cyc(start_id, cur_id, path) AS (
                SELECT
                    e.source_id,
                    e.target_id,
                    ',' || json_quote(e.source_id) || ',' || json_quote(e.target_id) || ','
                FROM cycle_edges e
                WHERE (e.target_id = e.source_id OR e.target_id > e.source_id)
                UNION ALL
                SELECT
                    c.start_id,
                    e.target_id,
                    c.path || json_quote(e.target_id) || ','
                FROM cyc c
                JOIN cycle_edges e ON e.source_id = c.cur_id
                WHERE c.cur_id != c.start_id
                  AND (
                      e.target_id = c.start_id
                      OR (e.target_id > c.start_id AND instr(c.path, ',' || json_quote(e.target_id) || ',') = 0)
                  )
            ),
            cycle_paths AS (
                SELECT DISTINCT path FROM cyc WHERE cur_id = start_id
            ),
            step1_dropped AS (
                SELECT id FROM eff_nodes
                WHERE eff_status = 'ROLLED_BACK'
                   OR (expires_day IS NOT NULL AND ? > expires_day)
                   OR (valid_from_day IS NOT NULL AND ? < valid_from_day)
            ),
            step2_dropped AS (
                SELECT t.id AS id
                FROM active_edges e
                JOIN eff_nodes s ON s.id = e.source_id
                JOIN eff_nodes t ON t.id = e.target_id
                WHERE e.relation = 'SUPERSEDES'
                  AND s.id NOT IN (SELECT id FROM cycle_nodes)
                  AND s.id NOT IN (SELECT id FROM step1_dropped)
                  AND s.eff_status = 'VERIFIED'
                  AND t.eff_status != 'ROLLED_BACK'
                  AND (
                      EXISTS (SELECT 1 FROM json_each(s.applies_when) js WHERE js.value = 'all')
                      OR NOT EXISTS (
                          SELECT 1 FROM json_each(t.applies_when) jt
                          WHERE jt.value NOT IN (SELECT value FROM json_each(s.applies_when))
                      )
                      OR (s.ctx_match_supersedes = 1 AND t.ctx_match_supersedes = 1)
                  )
                UNION
                SELECT s.id AS id
                FROM active_edges e
                JOIN eff_nodes s ON s.id = e.source_id
                JOIN eff_nodes t ON t.id = e.target_id
                WHERE e.relation = 'SUPERSEDES'
                  AND s.id NOT IN (SELECT id FROM cycle_nodes)
                  AND s.id NOT IN (SELECT id FROM step1_dropped)
                  AND s.eff_status != 'VERIFIED'
                  AND t.eff_status = 'VERIFIED'
            ),
            step12_dropped AS (
                SELECT id FROM step1_dropped
                UNION
                SELECT id FROM step2_dropped
            ),
            improves_closure(start_id, cur_id, cur_branch, cur_status) AS (
                SELECT s.id, t.id, t.branch, t.eff_status
                FROM eff_nodes s
                JOIN active_edges e ON e.source_id = s.id AND e.relation = 'IMPROVES_ON'
                JOIN eff_nodes t ON t.id = e.target_id
                WHERE s.eff_status = 'VERIFIED'
                  AND s.id NOT IN (SELECT id FROM cycle_nodes)
                  AND s.id NOT IN (SELECT id FROM step12_dropped)
                  AND t.id NOT IN (SELECT id FROM cycle_nodes)
                  AND t.id != s.id
                  AND (s.branch = '' OR t.branch = '' OR s.branch = t.branch)
                UNION
                SELECT ic.start_id, t.id, t.branch, t.eff_status
                FROM improves_closure ic
                JOIN active_edges e ON e.source_id = ic.cur_id AND e.relation = 'IMPROVES_ON'
                JOIN eff_nodes t ON t.id = e.target_id
                WHERE ? = 1
                  AND (? = 0 OR ic.cur_status = 'VERIFIED')
                  AND t.id NOT IN (SELECT id FROM cycle_nodes)
                  AND t.id != ic.start_id
                  AND (ic.cur_branch = '' OR t.branch = '' OR ic.cur_branch = t.branch)
            ),
            step3_dropped AS (
                SELECT CASE WHEN s.ctx_match_improves = 1 THEN anc.id ELSE s.id END AS id
                FROM improves_closure ic
                JOIN eff_nodes s ON s.id = ic.start_id
                JOIN eff_nodes anc ON anc.id = ic.cur_id
                WHERE anc.id NOT IN (SELECT id FROM step12_dropped)
                  AND s.ctx_match_improves != anc.ctx_match_improves
            ),
            all_dropped AS (
                SELECT id FROM step12_dropped
                UNION
                SELECT id FROM step3_dropped
            )
        """
        params = (
            ctx_json,
            inv_json,
            now_day,
            now_day,
            1 if transitive_improves else 0,
            1 if stop_at_unverified else 0,
        )
        node_rows = conn.execute(
            base_cte
            + """
            SELECT
                n.id,
                n.eff_status,
                CASE WHEN EXISTS (SELECT 1 FROM all_dropped d WHERE d.id = n.id) THEN 1 ELSE 0 END AS is_dropped
            FROM eff_nodes n
            ORDER BY n.id
            """,
            params,
        ).fetchall()
        cycle_rows = conn.execute(base_cte + "SELECT path FROM cycle_paths ORDER BY path", params).fetchall()

        statuses: dict[str, str] = {}
        active: list[str] = []
        dropped: list[str] = []
        for nid, eff_status, is_dropped in node_rows:
            statuses[nid] = eff_status
            if is_dropped:
                dropped.append(nid)
            else:
                active.append(nid)

        cycles: list[list[str]] = []
        for (p,) in cycle_rows:
            inner = p.strip(",")
            if inner:
                parts = json.loads(f"[{inner}]")
                if parts:
                    cycles.append(parts)

        return {
            "active": sorted(active),
            "dropped": sorted(dropped),
            "statuses": statuses,
            "cycles": canonicalize_cycles(cycles),
        }

    # ------------------------------------------------------------------
    # Candidate-subgraph-scoped FTS5 + Tombstone + CTE Query Engine
    # ------------------------------------------------------------------

    def query(
        self,
        query_text: str,
        context: set[str] | Iterable[str] = ("all",),
        *,
        now_day: int = 100,
        file_hashes: dict[str, str] | None = None,
        limit: int = 10,
        candidate_multiplier: int = 4,
        transitive_improves: bool = True,
        stop_at_unverified: bool = True,
        include_dependencies: bool = True,
        require_deps_satisfied: bool = False,
        filter_by_scope: bool = False,
        include_valid_replaced_deps: bool = False,
    ) -> list[dict[str, Any]]:
        """Execute literal FTS5 + pre-LIMIT tombstones + subgraph-scoped CTE lineage query."""
        conn = self._ensure_verified()
        fts_q = quote_fts5_query(query_text, operator="OR")
        if not fts_q or limit <= 0:
            return []

        cand_limit = max(limit * candidate_multiplier, 32)
        ctx_json = json.dumps(sorted(set(context)))

        # Step 1 (SQLite FTS5 + pre-LIMIT tombstones + optional pre-LIMIT scope/status/validity filter)
        ctx_set = sorted(set(context))
        scope_filter_sql = ""
        seed_params: list[Any] = [fts_q]
        if filter_by_scope and "all" not in ctx_set:
            scope_filter_sql += (
                " AND EXISTS (SELECT 1 FROM notes nn, json_each(COALESCE(nn.applies_when, '[\"all\"]')) jw"
                " WHERE nn.id = notes_fts.id AND (jw.value = 'all' OR jw.value IN (SELECT value FROM json_each(?))))"
            )
            seed_params.append(json.dumps(ctx_set))
        seed_params.append(cand_limit)
        sub_extra_sql = ""
        if include_valid_replaced_deps:
            sub_extra_sql = """
                UNION
                SELECT e.target_id
                FROM sub_nodes s
                JOIN edges e ON e.source_id = s.id AND e.relation = 'CONTRADICTS'
                WHERE NOT EXISTS (SELECT 1 FROM tombstones t WHERE t.note_id = e.target_id)
                UNION
                SELECT e.source_id
                FROM sub_nodes s
                JOIN edges e ON e.target_id = s.id AND e.relation = 'CONTRADICTS'
                WHERE NOT EXISTS (SELECT 1 FROM tombstones t WHERE t.note_id = e.source_id)
            """
        sub_rows = conn.execute(
            f"""
            WITH RECURSIVE
            cand_seeds(id, bm25_score) AS (
                SELECT notes_fts.id, bm25(notes_fts)
                FROM notes_fts
                WHERE notes_fts MATCH ?
                  AND NOT EXISTS (SELECT 1 FROM tombstones t WHERE t.note_id = notes_fts.id)
                  {scope_filter_sql}
                ORDER BY bm25(notes_fts), notes_fts.id
                LIMIT ?
            ),
            sub_nodes(id) AS (
                SELECT id FROM cand_seeds
                UNION
                SELECT e.target_id
                FROM sub_nodes s
                JOIN edges e ON e.source_id = s.id AND e.relation IN ('SUPERSEDES', 'IMPROVES_ON', 'DEPENDS_ON')
                WHERE NOT EXISTS (SELECT 1 FROM tombstones t WHERE t.note_id = e.target_id)
                UNION
                SELECT e.source_id
                FROM sub_nodes s
                JOIN edges e ON e.target_id = s.id AND e.relation IN ('SUPERSEDES', 'IMPROVES_ON')
                WHERE NOT EXISTS (SELECT 1 FROM tombstones t WHERE t.note_id = e.source_id)
                {sub_extra_sql}
            )
            SELECT sn.id, cs.bm25_score
            FROM sub_nodes sn
            LEFT JOIN cand_seeds cs ON cs.id = sn.id
            """,
            (seed_params),
        ).fetchall()

        if not sub_rows:
            return []

        sub_ids = [r[0] for r in sub_rows]
        seed_scores = {r[0]: r[1] for r in sub_rows if r[1] is not None}
        if not seed_scores:
            return []

        sub_json = json.dumps(sub_ids)
        seed_json = json.dumps(
            [{"id": nid, "bm25_score": score} for nid, score in seed_scores.items()],
            separators=(",", ":"),
        )

        # Step 2 (SQLite json_each evaluation of notes.evidence_hashes vs caller file_hashes on subgraph)
        if file_hashes:
            fh_json = json.dumps(file_hashes, sort_keys=True)
            inv_ids = [
                row[0]
                for row in conn.execute(
                    """
                    SELECT DISTINCT n.id
                    FROM json_each(?) sn
                    JOIN notes n ON n.id = sn.value
                    JOIN json_each(n.evidence_hashes) ev
                    JOIN json_each(?) fh ON fh.key = ev.key
                    WHERE n.evidence_hashes IS NOT NULL
                      AND fh.value != ev.value
                    """,
                    (sub_json, fh_json),
                ).fetchall()
            ]
        else:
            inv_ids = []
        inv_json = json.dumps(sorted(inv_ids))

        # Compute step12 + broken_deps cleanly in a standalone query to avoid SQLite
        # CTE subquery nesting limits (Hardening 03).
        pre_rows = conn.execute(
            """
            WITH RECURSIVE
            ctx(val) AS (SELECT value FROM json_each(?)),
            inv(id) AS (SELECT value FROM json_each(?)),
            eff_nodes AS (
                SELECT
                    n.id,
                    CASE
                        WHEN COALESCE(n.rolled_back, 0) = 1 THEN 'ROLLED_BACK'
                        WHEN COALESCE(n.status, 'PROPOSED') != 'VERIFIED' THEN COALESCE(n.status, 'PROPOSED')
                        WHEN EXISTS (SELECT 1 FROM inv WHERE inv.id = n.id) THEN 'UNCONFIRMED'
                        ELSE 'VERIFIED'
                    END AS eff_status,
                    n.valid_from_day,
                    n.expires_day,
                    COALESCE(n.applies_when, '["all"]') AS applies_when,
                    NOT EXISTS (
                        SELECT 1 FROM json_each(COALESCE(n.applies_when, '["all"]')) jn
                        WHERE jn.value != 'all' AND jn.value NOT IN (SELECT val FROM ctx)
                    ) AS ctx_match_all
                FROM notes n
                WHERE n.id IN (SELECT value FROM json_each(?))
                  AND NOT EXISTS (SELECT 1 FROM tombstones t WHERE t.note_id = n.id)
            ),
            can_reach(src, dst) AS (
                SELECT e.source_id, e.target_id
                FROM edges e JOIN eff_nodes s ON s.id = e.source_id JOIN eff_nodes t ON t.id = e.target_id
                WHERE e.relation IN ('SUPERSEDES', 'IMPROVES_ON')
                UNION
                SELECT r.src, e.target_id
                FROM can_reach r JOIN edges e ON e.source_id = r.dst JOIN eff_nodes t ON t.id = e.target_id
                WHERE e.relation IN ('SUPERSEDES', 'IMPROVES_ON')
            ),
            cycle_nodes AS (SELECT DISTINCT src AS id FROM can_reach WHERE src = dst),
            step1_dropped AS (
                SELECT id FROM eff_nodes
                WHERE eff_status = 'ROLLED_BACK'
                   OR (expires_day IS NOT NULL AND ? > expires_day)
                   OR (valid_from_day IS NOT NULL AND ? < valid_from_day)
            ),
            step2_dropped AS (
                SELECT t.id AS id
                FROM edges e JOIN eff_nodes s ON s.id = e.source_id JOIN eff_nodes t ON t.id = e.target_id
                WHERE e.relation = 'SUPERSEDES'
                  AND s.id NOT IN (SELECT id FROM cycle_nodes)
                  AND s.id NOT IN (SELECT id FROM step1_dropped)
                  AND s.eff_status = 'VERIFIED'
                  AND t.eff_status != 'ROLLED_BACK'
                  AND s.ctx_match_all = 1
                UNION
                SELECT s.id AS id
                FROM edges e JOIN eff_nodes s ON s.id = e.source_id JOIN eff_nodes t ON t.id = e.target_id
                WHERE e.relation = 'SUPERSEDES'
                  AND s.id NOT IN (SELECT id FROM cycle_nodes)
                  AND s.id NOT IN (SELECT id FROM step1_dropped)
                  AND s.eff_status != 'VERIFIED'
                  AND t.eff_status = 'VERIFIED'
            ),
            s12 AS (SELECT id FROM step1_dropped UNION SELECT id FROM step2_dropped),
            broken_deps(id) AS (
                SELECT e.source_id
                FROM edges e JOIN eff_nodes s ON s.id = e.source_id LEFT JOIN eff_nodes t ON t.id = e.target_id
                WHERE e.relation = 'DEPENDS_ON'
                  AND (t.id IS NULL OR t.eff_status != 'VERIFIED' OR t.id IN (SELECT id FROM s12))
                UNION
                SELECT e.source_id
                FROM broken_deps bd JOIN edges e ON e.target_id = bd.id AND e.relation = 'DEPENDS_ON'
                JOIN eff_nodes s ON s.id = e.source_id
            ),
            scope_broken_deps(id) AS (
                SELECT e.source_id
                FROM edges e JOIN eff_nodes s ON s.id = e.source_id LEFT JOIN eff_nodes t ON t.id = e.target_id
                WHERE e.relation = 'DEPENDS_ON'
                  AND (
                      t.id IS NULL
                      OR t.eff_status != 'VERIFIED'
                      OR t.id IN (SELECT id FROM s12)
                      OR t.ctx_match_all = 0
                  )
                UNION
                SELECT e.source_id
                FROM scope_broken_deps sbd JOIN edges e ON e.target_id = sbd.id AND e.relation = 'DEPENDS_ON'
                JOIN eff_nodes s ON s.id = e.source_id
            )
            SELECT id, 1 AS kind FROM broken_deps
            UNION ALL
            SELECT id, 2 AS kind FROM scope_broken_deps
            UNION ALL
            SELECT id, 3 AS kind FROM s12
            """,
            (ctx_json, inv_json, sub_json, now_day, now_day),
        ).fetchall()
        broken_set = {r[0] for r in pre_rows if r[1] == 1}
        scope_broken_set = {r[0] for r in pre_rows if r[1] == 2}
        retired_set = {r[0] for r in pre_rows if r[1] == 3}
        broken_json = json.dumps(sorted(broken_set))
        scope_broken_json = json.dumps(sorted(scope_broken_set))

        # Step 3 (Candidate-subgraph-scoped CTE lineage + DEPENDS_ON + CONTRADICTS)
        lineage_sql = """
            WITH RECURSIVE
            ctx(val) AS (SELECT value FROM json_each(?)),
            inv(id) AS (SELECT value FROM json_each(?)),
            broken_deps(id) AS (SELECT value FROM json_each(?)),
            scope_broken_deps(id) AS (SELECT value FROM json_each(?)),
            eff_nodes AS (
                SELECT
                    n.id,
                    COALESCE(n.branch, '') AS branch,
                    CASE
                        WHEN COALESCE(n.rolled_back, 0) = 1 THEN 'ROLLED_BACK'
                        WHEN COALESCE(n.status, 'PROPOSED') != 'VERIFIED' THEN COALESCE(n.status, 'PROPOSED')
                        WHEN EXISTS (SELECT 1 FROM inv WHERE inv.id = n.id) THEN 'UNCONFIRMED'
                        ELSE 'VERIFIED'
                    END AS eff_status,
                    n.valid_from_day,
                    n.expires_day,
                    COALESCE(n.applies_when, '["all"]') AS applies_when,
                    NOT EXISTS (
                        SELECT 1 FROM json_each(COALESCE(n.applies_when, '["all"]')) jn
                        WHERE jn.value != 'all' AND jn.value NOT IN (SELECT val FROM ctx)
                    ) AS ctx_match_all
                FROM notes n
                WHERE n.id IN (SELECT value FROM json_each(?))
                  AND NOT EXISTS (SELECT 1 FROM tombstones t WHERE t.note_id = n.id)
            ),
            can_reach(src, dst) AS (
                SELECT e.source_id, e.target_id
                FROM edges e
                JOIN eff_nodes s ON s.id = e.source_id
                JOIN eff_nodes t ON t.id = e.target_id
                WHERE e.relation IN ('SUPERSEDES', 'IMPROVES_ON')
                UNION
                SELECT r.src, e.target_id
                FROM can_reach r
                JOIN edges e ON e.source_id = r.dst
                JOIN eff_nodes t ON t.id = e.target_id
                WHERE e.relation IN ('SUPERSEDES', 'IMPROVES_ON')
            ),
            cycle_nodes AS (
                SELECT DISTINCT src AS id FROM can_reach WHERE src = dst
            ),
            step1_dropped AS (
                SELECT id FROM eff_nodes
                WHERE eff_status = 'ROLLED_BACK'
                   OR (expires_day IS NOT NULL AND ? > expires_day)
                   OR (valid_from_day IS NOT NULL AND ? < valid_from_day)
            ),
            step2_dropped AS (
                SELECT t.id AS id
                FROM edges e
                JOIN eff_nodes s ON s.id = e.source_id
                JOIN eff_nodes t ON t.id = e.target_id
                WHERE e.relation = 'SUPERSEDES'
                  AND s.id NOT IN (SELECT id FROM cycle_nodes)
                  AND s.id NOT IN (SELECT id FROM step1_dropped)
                  AND s.eff_status = 'VERIFIED'
                  AND t.eff_status != 'ROLLED_BACK'
                  AND s.ctx_match_all = 1
                UNION
                SELECT s.id AS id
                FROM edges e
                JOIN eff_nodes s ON s.id = e.source_id
                JOIN eff_nodes t ON t.id = e.target_id
                WHERE e.relation = 'SUPERSEDES'
                  AND s.id NOT IN (SELECT id FROM cycle_nodes)
                  AND s.id NOT IN (SELECT id FROM step1_dropped)
                  AND s.eff_status != 'VERIFIED'
                  AND t.eff_status = 'VERIFIED'
            ),
            step12_dropped AS (
                SELECT id FROM step1_dropped
                UNION
                SELECT id FROM step2_dropped
            ),
            improves_closure(start_id, cur_id, cur_branch, cur_status) AS (
                SELECT s.id, t.id, t.branch, t.eff_status
                FROM eff_nodes s
                JOIN edges e ON e.source_id = s.id AND e.relation = 'IMPROVES_ON'
                JOIN eff_nodes t ON t.id = e.target_id
                WHERE s.eff_status = 'VERIFIED'
                  AND s.ctx_match_all = 1
                  AND s.id NOT IN (SELECT id FROM cycle_nodes)
                  AND s.id NOT IN (SELECT id FROM step12_dropped)
                  AND s.id NOT IN (SELECT id FROM scope_broken_deps)
                  AND t.id NOT IN (SELECT id FROM cycle_nodes)
                  AND t.id != s.id
                  AND (s.branch = '' OR t.branch = '' OR s.branch = t.branch)
                UNION
                SELECT ic.start_id, t.id, t.branch, t.eff_status
                FROM improves_closure ic
                JOIN edges e ON e.source_id = ic.cur_id AND e.relation = 'IMPROVES_ON'
                JOIN eff_nodes t ON t.id = e.target_id
                WHERE ? = 1
                  AND (? = 0 OR ic.cur_status = 'VERIFIED')
                  AND ic.cur_id NOT IN (SELECT id FROM step12_dropped)
                  AND ic.cur_id NOT IN (SELECT id FROM broken_deps)
                  AND t.id NOT IN (SELECT id FROM cycle_nodes)
                  AND t.id != ic.start_id
                  AND (ic.cur_branch = '' OR t.branch = '' OR ic.cur_branch = t.branch)
            ),
            step3_dropped AS (
                -- Hardening 03: match E Graph.active() — any usable IMPROVES_ON descendant
                -- replaces its ancestor(s) across verified, unretired, deps-intact links.
                SELECT DISTINCT ic.cur_id AS id
                FROM improves_closure ic
                WHERE ic.cur_id NOT IN (SELECT id FROM step12_dropped)
            )
            SELECT
                en.id,
                en.eff_status,
                CASE WHEN EXISTS (SELECT 1 FROM step3_dropped s3 WHERE s3.id = en.id) THEN 1 ELSE 0 END AS is_replaced,
                CASE WHEN EXISTS (SELECT 1 FROM cycle_nodes cn WHERE cn.id = en.id) THEN 1 ELSE 0 END AS in_cycle,
                en.ctx_match_all AS scope_match
            FROM eff_nodes en
        """
        lin_rows = conn.execute(
            lineage_sql,
            (
                ctx_json,
                inv_json,
                broken_json,
                scope_broken_json,
                sub_json,
                now_day,
                now_day,
                1 if transitive_improves else 0,
                1 if stop_at_unverified else 0,
            ),
        ).fetchall()

        node_state_list = []
        for nid, eff_status, is_replaced, in_cycle, scope_match in lin_rows:
            is_retired = 1 if nid in retired_set else 0
            is_dropped = 1 if (is_retired or is_replaced) else 0
            is_valid_usable = (
                1
                if (
                    eff_status == "VERIFIED"
                    and scope_match == 1
                    and is_retired == 0
                    and nid not in scope_broken_set
                )
                else 0
            )
            is_preferred = 1 if (is_valid_usable == 1 and is_replaced == 0) else 0
            node_state_list.append(
                {
                    "id": nid,
                    "eff_status": eff_status,
                    "is_dropped": is_dropped,
                    "in_cycle": in_cycle,
                    "scope_match": scope_match,
                    "is_retired": is_retired,
                    "is_replaced": is_replaced,
                    "is_valid_usable": is_valid_usable,
                    "is_preferred": is_preferred,
                }
            )
        node_state_json = json.dumps(node_state_list, separators=(",", ":"))

        # Step 4 (SQLite recursive DEPENDS_ON closure + CONTRADICTS + final ranking & LIMIT)
        final_sql = """
            WITH RECURSIVE
            ns(id, eff_status, is_dropped, in_cycle, scope_match, is_retired, is_replaced, is_valid_usable, is_preferred) AS (
                SELECT
                    json_extract(value, '$.id'),
                    json_extract(value, '$.eff_status'),
                    json_extract(value, '$.is_dropped'),
                    json_extract(value, '$.in_cycle'),
                    json_extract(value, '$.scope_match'),
                    json_extract(value, '$.is_retired'),
                    json_extract(value, '$.is_replaced'),
                    json_extract(value, '$.is_valid_usable'),
                    json_extract(value, '$.is_preferred')
                FROM json_each(?)
            ),
            seeds(id, bm25_score) AS (
                SELECT
                    json_extract(value, '$.id'),
                    json_extract(value, '$.bm25_score')
                FROM json_each(?)
            ),
            deps_closure(root_id, dep_id) AS (
                SELECT e.source_id, e.target_id
                FROM edges e
                JOIN ns s ON s.id = e.source_id
                WHERE e.relation = 'DEPENDS_ON'
                  AND e.target_id != e.source_id
                UNION
                SELECT dc.root_id, e.target_id
                FROM deps_closure dc
                JOIN edges e ON e.source_id = dc.dep_id
                WHERE e.relation = 'DEPENDS_ON'
                  AND e.target_id != dc.root_id
            ),
            active_cands AS (
                SELECT
                    ns.id,
                    ns.eff_status,
                    ns.in_cycle,
                    ns.scope_match,
                    ns.is_retired,
                    ns.is_replaced,
                    ns.is_valid_usable,
                    ns.is_preferred,
                    seeds.bm25_score,
                    0 AS via_dependency,
                    CASE WHEN EXISTS (
                        SELECT 1 FROM deps_closure dc
                        LEFT JOIN ns dn ON dn.id = dc.dep_id
                        WHERE dc.root_id = ns.id
                          AND (dn.id IS NULL OR dn.eff_status != 'VERIFIED' OR dn.is_retired = 1)
                    ) THEN 0 ELSE 1 END AS deps_satisfied
                FROM seeds
                JOIN ns ON ns.id = seeds.id
                WHERE ns.is_dropped = 0
            ),
            dep_surfaces AS (
                SELECT
                    ns.id,
                    ns.eff_status,
                    ns.in_cycle,
                    ns.scope_match,
                    ns.is_retired,
                    ns.is_replaced,
                    ns.is_valid_usable,
                    ns.is_preferred,
                    0.0 AS bm25_score,
                    1 AS via_dependency,
                    CASE WHEN EXISTS (
                        SELECT 1 FROM deps_closure dc
                        LEFT JOIN ns dn ON dn.id = dc.dep_id
                        WHERE dc.root_id = ns.id
                          AND (dn.id IS NULL OR dn.eff_status != 'VERIFIED' OR dn.is_retired = 1)
                    ) THEN 0 ELSE 1 END AS deps_satisfied
                FROM deps_closure dc
                JOIN active_cands ac ON ac.id = dc.root_id
                JOIN ns ON ns.id = dc.dep_id
                WHERE ? = 1
                  AND (? = 0 OR ac.deps_satisfied = 1)
                  AND ((? = 0 AND ns.is_dropped = 0) OR (? = 1 AND ns.is_valid_usable = 1))
                  AND NOT EXISTS (SELECT 1 FROM active_cands ac2 WHERE ac2.id = ns.id)
                GROUP BY ns.id
            ),
            conflict_surfaces AS (
                SELECT
                    ns.id,
                    ns.eff_status,
                    ns.in_cycle,
                    ns.scope_match,
                    ns.is_retired,
                    ns.is_replaced,
                    ns.is_valid_usable,
                    ns.is_preferred,
                    0.0 AS bm25_score,
                    1 AS via_dependency,
                    1 AS deps_satisfied
                FROM edges e
                JOIN active_cands ac ON (ac.id = e.source_id OR ac.id = e.target_id)
                JOIN ns ON ns.id = CASE WHEN ac.id = e.source_id THEN e.target_id ELSE e.source_id END
                WHERE ? = 1
                  AND e.relation = 'CONTRADICTS'
                  AND ac.is_preferred = 1
                  AND ns.is_preferred = 1
                  AND NOT EXISTS (SELECT 1 FROM active_cands ac2 WHERE ac2.id = ns.id)
                  AND NOT EXISTS (SELECT 1 FROM dep_surfaces ds2 WHERE ds2.id = ns.id)
                GROUP BY ns.id
            ),
            conflict_dep_surfaces AS (
                SELECT
                    ns.id,
                    ns.eff_status,
                    ns.in_cycle,
                    ns.scope_match,
                    ns.is_retired,
                    ns.is_replaced,
                    ns.is_valid_usable,
                    ns.is_preferred,
                    0.0 AS bm25_score,
                    1 AS via_dependency,
                    1 AS deps_satisfied
                FROM deps_closure dc
                JOIN conflict_surfaces cs ON cs.id = dc.root_id
                JOIN ns ON ns.id = dc.dep_id
                WHERE ? = 1
                  AND ns.is_valid_usable = 1
                  AND NOT EXISTS (SELECT 1 FROM active_cands ac2 WHERE ac2.id = ns.id)
                  AND NOT EXISTS (SELECT 1 FROM dep_surfaces ds2 WHERE ds2.id = ns.id)
                  AND NOT EXISTS (SELECT 1 FROM conflict_surfaces cs2 WHERE cs2.id = ns.id)
                GROUP BY ns.id
            ),
            combined AS (
                SELECT * FROM active_cands
                UNION ALL
                SELECT * FROM dep_surfaces
                UNION ALL
                SELECT * FROM conflict_surfaces
                UNION ALL
                SELECT * FROM conflict_dep_surfaces
            ),
            deps_agg AS (
                SELECT root_id AS id, json_group_array(dep_id) AS dependencies_json
                FROM (SELECT DISTINCT root_id, dep_id FROM deps_closure ORDER BY root_id, dep_id)
                GROUP BY root_id
            ),
            unmet_deps_agg AS (
                SELECT root_id AS id, json_group_array(dep_id) AS unmet_dependencies_json
                FROM (
                    SELECT DISTINCT dc.root_id, dc.dep_id
                    FROM deps_closure dc
                    LEFT JOIN ns dn ON dn.id = dc.dep_id
                    WHERE dn.id IS NULL OR dn.eff_status != 'VERIFIED' OR dn.is_retired = 1
                    ORDER BY dc.root_id, dc.dep_id
                )
                GROUP BY root_id
            ),
            contradicts_agg AS (
                SELECT id, json_group_array(other_id) AS contradicts_json
                FROM (
                    SELECT e.source_id AS id, e.target_id AS other_id
                    FROM edges e JOIN ns ON ns.id = e.source_id
                    WHERE e.relation = 'CONTRADICTS'
                    UNION
                    SELECT e.target_id AS id, e.source_id AS other_id
                    FROM edges e JOIN ns ON ns.id = e.target_id
                    WHERE e.relation = 'CONTRADICTS'
                    ORDER BY 1, 2
                )
                GROUP BY id
            )
            SELECT
                c.id,
                c.eff_status,
                COALESCE(n.branch, '') AS branch,
                n.file_rev,
                COALESCE(n.applies_when, '["all"]') AS applies_when,
                n.summary,
                n.body,
                c.bm25_score,
                c.via_dependency,
                c.scope_match,
                c.in_cycle,
                c.deps_satisfied,
                COALESCE(da.dependencies_json, '[]') AS dependencies_json,
                COALESCE(uda.unmet_dependencies_json, '[]') AS unmet_dependencies_json,
                COALESCE(ca.contradicts_json, '[]') AS contradicts_json,
                c.is_retired,
                c.is_replaced,
                c.is_valid_usable,
                c.is_preferred
            FROM combined c
            JOIN notes n ON n.id = c.id
            LEFT JOIN deps_agg da ON da.id = c.id
            LEFT JOIN unmet_deps_agg uda ON uda.id = c.id
            LEFT JOIN contradicts_agg ca ON ca.id = c.id
            WHERE (? = 0 OR c.deps_satisfied = 1)
              AND (? = 0 OR c.scope_match = 1)
            ORDER BY c.via_dependency ASC, c.bm25_score ASC, c.id ASC
            LIMIT ?
        """

        rows = conn.execute(
            final_sql,
            (
                node_state_json,
                seed_json,
                1 if include_dependencies else 0,
                1 if require_deps_satisfied else 0,
                1 if include_valid_replaced_deps else 0,
                1 if include_valid_replaced_deps else 0,
                1 if include_valid_replaced_deps else 0,
                1 if include_valid_replaced_deps else 0,
                1 if require_deps_satisfied else 0,
                1 if filter_by_scope else 0,
                limit,
            ),
        ).fetchall()

        results: list[dict[str, Any]] = []
        for r in rows:
            results.append(
                {
                    "id": r[0],
                    "eff_status": r[1],
                    "branch": r[2],
                    "file_rev": r[3],
                    "applies_when": json.loads(r[4]),
                    "summary": r[5],
                    "body": r[6],
                    "bm25_score": r[7],
                    "via_dependency": bool(r[8]),
                    "scope_match": bool(r[9]),
                    "in_cycle": bool(r[10]),
                    "deps_satisfied": bool(r[11]),
                    "dependencies": json.loads(r[12]),
                    "unmet_dependencies": json.loads(r[13]),
                    "contradicts": json.loads(r[14]),
                    "is_retired": bool(r[15]),
                    "is_replaced": bool(r[16]),
                    "is_valid_usable": bool(r[17]),
                    "is_preferred": bool(r[18]),
                }
            )
        return results

    def retrieve_verified(
        self,
        query_text: str,
        context: set[str] | Iterable[str] = ("all",),
        *,
        now_day: int = 100,
        file_hashes: dict[str, str] | None = None,
        budget: int = 400,
        max_cards: int = 3,
        channel: str = "pull",
        threshold: float | None = None,
        limit: int = 200,
    ) -> dict[str, Any]:
        """Dedicated verified context delivery API (distinct from unrestricted inspector `query()`).

        Guarantees:
        - PROPOSED, UNCONFIRMED, and ROLLED_BACK notes NEVER enter returned cards.
        - Transitive DEPENDS_ON and CONTRADICTS companions travel atomically or the bundle is withheld.
        - Full serialized JSON payload (IDs, summary, conditions, conflict flag, body) is budgeted.
        - G2 fallback: unusable IMPROVES_ON upgrades (broken deps) cannot retire valid predecessors.
        """
        import re
        from research.tokenizer import count_tokens

        if channel not in {"push", "pull"}:
            raise ValueError("unknown channel")
        if threshold is None:
            threshold = 0.6 if channel == "push" else 0.25
        ctx_set = set(context)
        if not ctx_set:
            ctx_set = set()
        raw_rows = self.query(
            query_text,
            context=ctx_set or ("__none__",),
            now_day=now_day,
            file_hashes=file_hashes,
            limit=limit,
            candidate_multiplier=8,
            transitive_improves=True,
            stop_at_unverified=True,
            include_dependencies=True,
            require_deps_satisfied=True,
            filter_by_scope=True,
            include_valid_replaced_deps=True,
        )
        # Strict post-CTE 3-layer separation:
        # - Layer 1 (validity): valid_usable = VERIFIED, unretired, in scope, all deps valid & in scope.
        #   IMPROVES_ON preference NEVER invalidates an otherwise valid prerequisite (Case 574).
        # - Layer 2 (preference): preferred = valid_usable minus nodes suppressed by IMPROVES_ON.
        #   Out-of-scope prerequisites and their dependents are excluded (Case 882).
        valid_usable: dict[str, dict[str, Any]] = {}
        preferred: dict[str, dict[str, Any]] = {}
        for r in raw_rows:
            if r["eff_status"] != "VERIFIED" or not r["deps_satisfied"] or not r["scope_match"]:
                continue
            if not r["is_valid_usable"]:
                continue
            valid_usable[r["id"]] = r
            if r["is_preferred"]:
                preferred[r["id"]] = r

        # Layer 3 (deliverability): rank seeds strictly from `preferred`; close DEPENDS_ON over
        # `valid_usable` and CONTRADICTS over `preferred`.
        q_terms = set(re.findall(r"[a-z0-9]+", query_text.lower()))
        scores: dict[str, float] = {}
        for nid, r in preferred.items():
            d_terms = set(re.findall(r"[a-z0-9]+", (r["summary"] + " " + r["body"]).lower()))
            scores[nid] = len(q_terms & d_terms) / max(1, len(q_terms))
        ranked = sorted(preferred.keys(), key=lambda k: (-scores[k], k))

        cards: list[dict[str, Any]] = []
        lines: list[str] = []
        delivered: set[str] = set()
        attempted: set[str] = set()
        skipped: dict[str, str] = {}
        for nid in ranked:
            if nid in delivered or nid in attempted:
                continue
            attempted.add(nid)
            if scores[nid] <= 0 or scores[nid] < threshold:
                skipped[nid] = "below threshold"
                continue
            # Closure over valid_usable deps + preferred active conflicts
            bundle = {nid}
            stack = [nid]
            unsatisfied_dep = False
            while stack:
                cur = stack.pop()
                for dep in valid_usable[cur]["dependencies"]:
                    if dep not in valid_usable:
                        unsatisfied_dep = True
                        break
                    if dep not in bundle:
                        bundle.add(dep)
                        stack.append(dep)
                if unsatisfied_dep:
                    break
                for conf in valid_usable[cur]["contradicts"]:
                    if conf in preferred and conf not in bundle:
                        bundle.add(conf)
                        stack.append(conf)
            if unsatisfied_dep:
                skipped[nid] = "missing eligible dependency"
                continue
            ordered = [mid for mid in sorted(bundle) if mid not in delivered]
            if not ordered:
                continue
            batch = []
            for mid in ordered:
                mr = valid_usable[mid]
                card = {
                    "id": mid,
                    "summary": mr["summary"],
                    "conditions": [c for c in mr["applies_when"] if c != "all"],
                    "status": "VERIFIED",
                    "conflict": any(c in preferred for c in mr["contradicts"]),
                }
                if channel == "pull":
                    card["body"] = mr["body"]
                batch.append(card)
            batch_lines = [json.dumps(c, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n" for c in batch]
            candidate_ctx = "".join(lines + batch_lines)
            if len(cards) + len(batch) > max_cards or count_tokens(candidate_ctx) > budget:
                skipped[nid] = "bundle exceeds cap"
                continue
            delivered.update(ordered)
            cards.extend(batch)
            lines.extend(batch_lines)

        final_ctx = "".join(lines)
        return {
            "cards": cards,
            "context": final_ctx,
            "tokens": count_tokens(final_ctx),
            "channel": channel,
            "threshold": threshold,
            "skipped": skipped,
        }


# ----------------------------------------------------------------------
# Experiment 1: 10/10 exp_h Competency Parity via SQLite Alone
# ----------------------------------------------------------------------

def run_exp_h_competency_parity() -> dict[str, Any]:
    """Verify all 10 exp_h_architectures.COMPETENCIES via UnifiedSQLiteVaultEngine SQLite queries."""
    t3v2 = json.loads(TIER3_PATH.read_text(encoding="utf-8"))
    t3_notes = [dict(n, body=n.get("summary", "")) for n in t3v2["nodes"]]

    checks: dict[str, bool] = {}
    details: dict[str, Any] = {}

    with tempfile.TemporaryDirectory() as d:
        root = Path(d)

        # Vault A: tier3_evolution_v2.json
        v_t3 = UnifiedSQLiteVaultEngine(root / "vault_t3")
        v_t3.write_notes_bulk(t3_notes, write_receipts=True)
        v_t3.rebuild_from_vault()

        # 1. atomic_lookup (including special FTS5 tokens like utf-8-sig / TLS 1.2+)
        q_atom = v_t3.query("utf-8-sig BOM legacy CSV", context={"legacy_importer_v1"}, limit=5)
        checks["atomic_lookup"] = any(r["id"] == "n_csv_v1" for r in q_atom)
        details["atomic_lookup_ids"] = [r["id"] for r in q_atom]

        # 2. supersession_drops_old
        q_sup = v_t3.query("TLS 1.1 fallback webhook clients", context={"all"}, limit=10)
        sup_ids = [r["id"] for r in q_sup]
        checks["supersession_drops_old"] = ("n_tls_new" in sup_ids and "n_tls_old" not in sup_ids)
        details["supersession_ids"] = sup_ids

        # 3. unverified_cannot_supersede
        q_unv = v_t3.query("TLS certificate checks handshake audit", context={"all"}, limit=10)
        unv_ids = [r["id"] for r in q_unv]
        checks["unverified_cannot_supersede"] = ("n_tls_new" in unv_ids and "n_unverified_sup" not in unv_ids)
        details["unverified_sup_ids"] = unv_ids

        # 4. conditional_v1_preserved & 5. transitive_chain_v3
        q_v1 = v_t3.query("CSV importer UTF-8 encoding", context={"legacy_importer_v1"}, limit=10)
        v1_ids = [r["id"] for r in q_v1]
        checks["conditional_v1_preserved"] = ("n_csv_v1" in v1_ids)
        checks["transitive_chain_v3"] = ("n_csv_v3" not in v1_ids and "n_csv_v2" not in v1_ids)
        details["csv_v1_ctx_ids"] = v1_ids

        # 10. multi_hop_dependency (positive + negative unmet dependency check)
        q_dep = v_t3.query("Redis mutex prod worker pool_timeout", context={"multi_process", "prod"}, limit=10)
        dep_ids = [r["id"] for r in q_dep]
        redis_prod_hit = next((r for r in q_dep if r["id"] == "n_cache_redis_prod"), None)
        dep_pos_ok = (
            redis_prod_hit is not None
            and redis_prod_hit["deps_satisfied"] is True
            and set(redis_prod_hit["dependencies"]) == {"n_redis_tls_dep", "n_ca_bundle"}
            and {"n_cache_redis_prod", "n_redis_tls_dep", "n_ca_bundle"}.issubset(set(dep_ids))
        )

        # Negative multi-hop check: expire/tombstone n_ca_bundle and confirm unmet_dependencies flagged
        v_dep_fail = UnifiedSQLiteVaultEngine(root / "vault_dep_fail")
        v_dep_fail.write_notes_bulk(t3_notes, write_receipts=True)
        v_dep_fail.tombstone_note("n_ca_bundle")
        v_dep_fail.rebuild_from_vault()
        q_dep_fail = v_dep_fail.query(
            "Redis mutex prod worker pool_timeout",
            context={"multi_process", "prod"},
            limit=10,
            require_deps_satisfied=False,
        )
        fail_hit = next((r for r in q_dep_fail if r["id"] == "n_cache_redis_prod"), None)
        q_dep_blocked = v_dep_fail.query(
            "Redis mutex prod worker pool_timeout",
            context={"multi_process", "prod"},
            limit=10,
            require_deps_satisfied=True,
        )
        dep_neg_ok = (
            fail_hit is not None
            and fail_hit["deps_satisfied"] is False
            and "n_ca_bundle" in fail_hit["unmet_dependencies"]
            and all(r["id"] != "n_cache_redis_prod" for r in q_dep_blocked)
        )
        checks["multi_hop_dependency"] = dep_pos_ok and dep_neg_ok
        details["multi_hop_dependency"] = {
            "returned_ids": dep_ids,
            "pos_ok": dep_pos_ok,
            "neg_ok": dep_neg_ok,
        }
        v_dep_fail.close()
        v_t3.close()

        # 6. branch_anti_propagation
        v_br = UnifiedSQLiteVaultEngine(root / "vault_br")
        v_br.write_notes_bulk([
            {"id": "a", "status": "VERIFIED", "applies_when": ["v1"], "branch": "main", "summary": "codec rule alpha", "body": "codec rule alpha", "edges": []},
            {"id": "b", "status": "VERIFIED", "applies_when": ["v2_linux"], "branch": "linux", "summary": "codec rule beta", "body": "codec rule beta", "edges": [{"relation": "IMPROVES_ON", "target": "a"}]},
            {"id": "c", "status": "VERIFIED", "applies_when": ["v2_macos"], "branch": "macos", "summary": "codec rule gamma", "body": "codec rule gamma", "edges": [{"relation": "IMPROVES_ON", "target": "b"}]},
        ])
        v_br.rebuild_from_vault()
        q_br = v_br.query("codec rule", context={"v2_macos"}, limit=10)
        br_ids = {r["id"] for r in q_br}
        checks["branch_anti_propagation"] = ("a" in br_ids and "c" in br_ids)
        details["branch_ids"] = sorted(br_ids)
        v_br.close()

        # 7. rollback_restores_v1
        v_rb = UnifiedSQLiteVaultEngine(root / "vault_rb")
        v_rb.write_notes_bulk([
            {"id": "v1", "status": "VERIFIED", "applies_when": ["all"], "summary": "auth config v1", "body": "auth config v1", "edges": []},
            {"id": "v2", "status": "VERIFIED", "applies_when": ["all"], "rolled_back": True, "summary": "auth config v2", "body": "auth config v2", "edges": [{"relation": "SUPERSEDES", "target": "v1"}]},
        ])
        v_rb.rebuild_from_vault()
        q_rb = v_rb.query("auth config", context={"all"}, limit=10)
        rb_ids = [r["id"] for r in q_rb]
        checks["rollback_restores_v1"] = (rb_ids == ["v1"])
        details["rollback_ids"] = rb_ids
        v_rb.close()

        # 8. temporal_expiration
        v_tm = UnifiedSQLiteVaultEngine(root / "vault_tm")
        v_tm.write_notes_bulk([
            {"id": "old", "status": "VERIFIED", "applies_when": ["all"], "expires_day": 10, "summary": "token policy old", "body": "token policy old", "edges": []},
            {"id": "cur", "status": "VERIFIED", "applies_when": ["all"], "expires_day": 200, "summary": "token policy current", "body": "token policy current", "edges": []},
        ])
        v_tm.rebuild_from_vault()
        q_tm = v_tm.query("token policy", context={"all"}, now_day=100, limit=10)
        tm_ids = [r["id"] for r in q_tm]
        checks["temporal_expiration"] = (tm_ids == ["cur"])
        details["temporal_ids"] = tm_ids
        v_tm.close()

        # 9. evidence_invalidation (SQL-side json_each check on notes.evidence_hashes vs file_hashes)
        v_ev = UnifiedSQLiteVaultEngine(root / "vault_ev")
        v_ev.write_notes_bulk([
            {"id": "f1", "status": "VERIFIED", "applies_when": ["all"], "evidence_hashes": {"a.py": "1"}, "summary": "bound artifact rule", "body": "bound artifact rule", "edges": []},
            {"id": "f2", "status": "VERIFIED", "applies_when": ["all"], "summary": "baseline artifact rule", "body": "baseline artifact rule", "edges": []},
            {"id": "f3", "status": "VERIFIED", "applies_when": ["all"], "evidence_hashes": {"a.py": "1"}, "summary": "stale superseder artifact rule", "body": "stale superseder artifact rule", "edges": [{"relation": "SUPERSEDES", "target": "f2"}]},
        ])
        v_ev.rebuild_from_vault()
        q_ev_match = v_ev.query("artifact rule", context={"all"}, file_hashes={"a.py": "1"}, limit=10)
        q_ev_drift = v_ev.query("artifact rule", context={"all"}, file_hashes={"a.py": "2"}, limit=10)
        drift_map = {r["id"]: r["eff_status"] for r in q_ev_drift}
        # f1 & f3 downgrade to UNCONFIRMED; f3 (now UNCONFIRMED) cannot supersede VERIFIED f2 -> f2 restored!
        checks["evidence_invalidation"] = (
            drift_map.get("f1") == "UNCONFIRMED"
            and "f2" in drift_map
            and "f3" not in drift_map
            and any(r["id"] == "f3" and r["eff_status"] == "VERIFIED" for r in q_ev_match)
        )
        details["evidence_drift_statuses"] = drift_map
        v_ev.close()

    ordered_checks = {k: bool(checks.get(k, False)) for k in COMPETENCIES}
    passed = sum(1 for v in ordered_checks.values() if v)
    return {
        "passed": f"{passed}/{len(COMPETENCIES)}",
        "passed_count": passed,
        "total": len(COMPETENCIES),
        "all_passed": passed == len(COMPETENCIES),
        "checks": ordered_checks,
        "details": details,
    }


# ----------------------------------------------------------------------
# Experiment 2: Global Lineage Equivalence (>= 65/65)
# ----------------------------------------------------------------------

def run_lineage_equivalence() -> dict[str, Any]:
    """Verify exact parity of UnifiedSQLiteVaultEngine.resolve_all_lineage vs py_resolve_lineage."""
    t3v2 = json.loads(TIER3_PATH.read_text(encoding="utf-8"))
    t3_nodes = {n["id"]: n for n in t3v2["nodes"]}
    t3_contexts: list[tuple[str, set[str]]] = [(q["id"], set(q["context"])) for q in t3v2["queries"]]
    t3_contexts.append(("ctx_all", {"all"}))
    t3_contexts.append(("ctx_empty", set()))

    checks: list[dict[str, Any]] = []
    mismatches: list[dict[str, Any]] = []

    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        eng_t3 = UnifiedSQLiteVaultEngine(root / "eq_t3")
        eng_t3.write_notes_bulk(t3v2["nodes"], write_receipts=True)
        eng_t3.rebuild_from_vault()

        for label, ctx in t3_contexts:
            for transitive in (True, False):
                for stop_unv in (True, False):
                    py_out = py_resolve_lineage(
                        t3_nodes, ctx, transitive_improves=transitive, stop_at_unverified=stop_unv
                    )
                    sql_out = eng_t3.resolve_all_lineage(
                        ctx, transitive_improves=transitive, stop_at_unverified=stop_unv
                    )
                    eq = (
                        sql_out["active"] == py_out["active"]
                        and sql_out["dropped"] == py_out["dropped"]
                        and sql_out["statuses"] == py_out["statuses"]
                        and sql_out["cycles"] == canonicalize_cycles(py_out["cycles"])
                    )
                    entry = {
                        "suite": "tier3_evolution_v2",
                        "case": f"{label}|trans={transitive}|stop_unv={stop_unv}",
                        "equivalent": eq,
                    }
                    checks.append(entry)
                    if not eq:
                        mismatches.append({**entry, "py": py_out, "sql": sql_out})
        eng_t3.close()

        # Adversarial cases + extra valid_from / receipt-overlay / tombstone cases
        adv_cases = list(_adversarial_lineage_cases())
        adv_cases.append({
            "name": "valid_from_day_future_and_exact_boundary",
            "nodes": {
                "a": {"id": "a", "status": "VERIFIED", "applies_when": ["all"], "valid_from_day": 100, "expires_day": 100, "edges": []},
                "b": {"id": "b", "status": "VERIFIED", "applies_when": ["all"], "valid_from_day": 101, "edges": []},
            },
            "context": {"all"},
            "now_day": 100,
            "transitive": True,
            "stop_at_unverified": True,
        })
        adv_cases.append({
            "name": "evidence_partial_match_still_verified",
            "nodes": {
                "e1": {"id": "e1", "status": "VERIFIED", "applies_when": ["all"], "evidence_hashes": {"a.py": "111", "b.py": "222"}, "edges": []},
                "e2": {"id": "e2", "status": "VERIFIED", "applies_when": ["all"], "evidence_hashes": {"a.py": "111", "b.py": "999"}, "edges": []},
            },
            "context": {"all"},
            "now_day": 100,
            "file_hashes": {"a.py": "111", "b.py": "222"},
            "transitive": True,
            "stop_at_unverified": True,
        })

        for idx, case in enumerate(adv_cases):
            eng_adv = UnifiedSQLiteVaultEngine(root / f"eq_adv_{idx}")
            eng_adv.write_notes_bulk(list(case["nodes"].values()), write_receipts=True)
            eng_adv.rebuild_from_vault()
            f_hashes = case.get("file_hashes")
            py_out = py_resolve_lineage(
                case["nodes"],
                case["context"],
                now_day=case["now_day"],
                file_hashes=f_hashes,
                transitive_improves=case["transitive"],
                stop_at_unverified=case["stop_at_unverified"],
            )
            sql_out = eng_adv.resolve_all_lineage(
                case["context"],
                now_day=case["now_day"],
                file_hashes=f_hashes,
                transitive_improves=case["transitive"],
                stop_at_unverified=case["stop_at_unverified"],
            )
            eng_adv.close()
            eq = (
                sql_out["active"] == py_out["active"]
                and sql_out["dropped"] == py_out["dropped"]
                and sql_out["statuses"] == py_out["statuses"]
                and sql_out["cycles"] == canonicalize_cycles(py_out["cycles"])
            )
            entry = {"suite": "adversarial", "case": case["name"], "equivalent": eq}
            checks.append(entry)
            if not eq:
                mismatches.append({**entry, "py": py_out, "sql": sql_out})

    passed = sum(1 for c in checks if c["equivalent"])
    return {
        "total_checks": len(checks),
        "passed": passed,
        "all_equivalent": passed == len(checks),
        "mismatches": mismatches,
    }


# ----------------------------------------------------------------------
# Experiment 3: N=10,000 Real On-Disk .md Incremental Drift Sync Benchmark
# ----------------------------------------------------------------------

def run_incremental_drift_benchmark(n_notes: int = 10_000, n_trials: int = 7, seed: int = 42) -> dict[str, Any]:
    """Write 10k real .md files, apply 1% drift (0.5% same-size mutate, 0.25% add, 0.25% delete),
    and compare sync_incremental() vs rebuild_from_vault() across repeated paired runs."""
    base_notes, needles, decoy_indices = _gen_tombstone_corpus(n_notes, seed=seed)
    n_mutate = max(1, int(0.005 * n_notes))   # 50
    n_add = max(1, int(0.0025 * n_notes))     # 25
    n_delete = max(1, int(0.0025 * n_notes))  # 25

    sync_latencies_ms: list[float] = []
    rebuild_latencies_ms: list[float] = []
    sync_query_lats_ms: list[float] = []
    rebuild_query_lats_ms: list[float] = []
    drift_detected_exact = True
    stale_hits_sync = 0
    stale_hits_rebuild = 0
    exact_query_parity = 0
    same_size_same_mtime_detected = False
    file_rev_drift_detected = False
    sample_sync_counts: dict[str, int] = {}

    decoy_set = set(decoy_indices)
    protected_valid = {vid for _, vids, _ in needles for vid in vids}
    protected_idx = {int(vid.split("_")[1]) for vid in protected_valid}
    eligible = [i for i in range(n_notes) if i not in decoy_set and i not in protected_idx]

    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        vault_sync = UnifiedSQLiteVaultEngine(root / "vault_sync")
        vault_reb = UnifiedSQLiteVaultEngine(root / "vault_reb")

        # Write initial 10,000 .md files on both vaults (+ tombstones on deprecated decoys)
        vault_sync.write_notes_bulk(base_notes, write_receipts=False)
        vault_reb.write_notes_bulk(base_notes, write_receipts=False)
        for didx in decoy_indices:
            did = f"note_{didx:06d}"
            vault_sync.tombstone_note(did, deleted_utc="2026-12-22T09:00:00Z")
            vault_reb.tombstone_note(did, deleted_utc="2026-12-22T09:00:00Z")
        vault_sync.rebuild_from_vault()
        vault_reb.rebuild_from_vault()

        next_add_seq = 0
        # Track currently existing eligible IDs in both vaults
        live_eligible = list(eligible)
        rng = random.Random(seed + 101)

        for trial in range(n_trials):
            rng.shuffle(live_eligible)
            mut_ids = [f"note_{i:06d}" for i in live_eligible[:n_mutate]]
            del_ids = [f"note_{i:06d}" for i in live_eligible[n_mutate : n_mutate + n_delete]]
            live_eligible = live_eligible[n_mutate + n_delete :]

            add_notes: list[dict[str, Any]] = []
            for a_i in range(n_add):
                new_id = f"added_{trial:02d}_{next_add_seq:04d}"
                next_add_seq += 1
                add_notes.append(
                    {
                        "id": new_id,
                        "file_rev": 1,
                        "author": "drift_gen",
                        "branch": "main",
                        "status": "VERIFIED",
                        "rolled_back": 0,
                        "valid_from_day": 1,
                        "expires_day": 1000,
                        "applies_when": ["all"],
                        "summary": f"Added drift note {new_id}",
                        "body": f"zqaddeddrift_{trial}_{a_i} incremental addition",
                        "edges": [],
                    }
                )

            # Mutate bodies with exact same byte length (and preserve mtime on first 10!)
            mutated_tokens: list[tuple[str, str, str]] = []
            for m_idx, nid in enumerate(mut_ids):
                old_marker = f"Routine operational note {int(nid.split('_')[1])}"
                for v in (vault_sync, vault_reb):
                    p = v.notes_dir / f"{nid}.md"
                    st_before = p.stat()
                    raw = p.read_bytes()
                    old_tok = f"zqmut{trial:02d}_{m_idx:03d}"
                    # Ensure exact same byte length replacement in body
                    # Pad/slice replacement token into existing body bytes
                    parsed = _parse_note_markdown(raw, expected_id=nid)
                    old_body = parsed["body"]
                    tag = f"zqsamesize_{trial:02d}_{m_idx:03d}"
                    tag_sp = tag + " "
                    assert len(old_body) >= len(tag_sp), f"body too short: {len(old_body)}"
                    new_body = tag_sp + old_body[len(tag_sp) :]
                    parsed["body"] = new_body
                    if m_idx < 5:
                        parsed["file_rev"] = int(parsed.get("file_rev", 1)) + 1
                    new_raw = _serialize_note_markdown(parsed)
                    if m_idx >= 5:
                        assert len(new_raw) == len(raw), f"len mismatch {len(new_raw)} != {len(raw)}"
                    p.write_bytes(new_raw)
                    if 5 <= m_idx < 10:
                        # Preserve mtime_ns to prove file_sha256 catches same-size + same-mtime drift!
                        os.utime(p, ns=(st_before.st_atime_ns, st_before.st_mtime_ns))
                mutated_tokens.append((nid, old_marker, tag))

            # Delete 0.25% .md files from disk
            deleted_markers: list[str] = []
            for nid in del_ids:
                for v in (vault_sync, vault_reb):
                    p = v.notes_dir / f"{nid}.md"
                    if v is vault_sync:
                        parsed = _parse_note_markdown(p.read_bytes(), expected_id=nid)
                        deleted_markers.append(parsed["body"])
                    p.unlink()

            # Add 0.25% new .md files on disk
            for v in (vault_sync, vault_reb):
                v.write_notes_bulk(add_notes, write_receipts=False)

            t_s = time.perf_counter_ns()
            sync_res = vault_sync.sync_incremental()
            sync_latencies_ms.append((time.perf_counter_ns() - t_s) / 1e6)

            t_r = time.perf_counter_ns()
            _ = vault_reb.rebuild_from_vault()
            rebuild_latencies_ms.append((time.perf_counter_ns() - t_r) / 1e6)

            if trial == 0:
                sample_sync_counts = sync_res

            if (
                sync_res["modified"] != n_mutate
                or sync_res["added"] != n_add
                or sync_res["deleted"] != n_delete
            ):
                drift_detected_exact = False

            # On final trial, verify same-size+same-mtime mutated note, file_rev bump, added & deleted queries
            if trial == n_trials - 1:
                probe_mut_id, _, probe_mut_tok = mutated_tokens[7]
                hits_mut_s = vault_sync.query(probe_mut_tok, context={"all"}, limit=5)
                hits_mut_r = vault_reb.query(probe_mut_tok, context={"all"}, limit=5)
                same_size_same_mtime_detected = (
                    any(r["id"] == probe_mut_id for r in hits_mut_s)
                    and [r["id"] for r in hits_mut_s] == [r["id"] for r in hits_mut_r]
                )

                rev_id, _, rev_tok = mutated_tokens[0]
                hits_rev_s = vault_sync.query(rev_tok, context={"all"}, limit=5)
                file_rev_drift_detected = any(
                    r["id"] == rev_id and r["file_rev"] >= 2 for r in hits_rev_s
                )

                # Check deleted IDs yield zero hits when queried by their unique note number
                del_id_set = set(del_ids)
                for did in del_ids:
                    num_tok = str(int(did.split("_")[1]))
                    for r in vault_sync.query(num_tok, context={"all"}, limit=10):
                        if r["id"] == did:
                            stale_hits_sync += 1
                    for r in vault_reb.query(num_tok, context={"all"}, limit=10):
                        if r["id"] == did:
                            stale_hits_rebuild += 1

                for q_text, valid_ids, _ in needles:
                    ts0 = time.perf_counter_ns()
                    rs = vault_sync.query(q_text, context={"all"}, limit=5)
                    sync_query_lats_ms.append((time.perf_counter_ns() - ts0) / 1e6)

                    tr0 = time.perf_counter_ns()
                    rr = vault_reb.query(q_text, context={"all"}, limit=5)
                    rebuild_query_lats_ms.append((time.perf_counter_ns() - tr0) / 1e6)

                    ids_s = [r["id"] for r in rs]
                    ids_r = [r["id"] for r in rr]
                    if any(x in del_id_set for x in ids_s):
                        stale_hits_sync += 1
                    if any(x in del_id_set for x in ids_r):
                        stale_hits_rebuild += 1
                    if ids_s == ids_r and set(valid_ids).issubset(set(ids_s)):
                        exact_query_parity += 1

                # Explicitly verify added note's unique token is indexed, then tombstone it via sync_incremental
                added_check = vault_sync.query(f"zqaddeddrift_{trial}_0", context={"all"}, limit=5)
                if not any(r["id"] == add_notes[0]["id"] for r in added_check):
                    drift_detected_exact = False
                vault_sync.tombstone_note(add_notes[0]["id"])
                tomb_sync = vault_sync.sync_incremental()
                if tomb_sync["tombstones_added"] != 1:
                    drift_detected_exact = False
                if vault_sync.query(f"zqaddeddrift_{trial}_0", context={"all"}, limit=5):
                    stale_hits_sync += 1

        vault_sync.close()
        vault_reb.close()

    return {
        "n_notes_initial": n_notes,
        "drift_per_trial": {"mutated": n_mutate, "added": n_add, "deleted": n_delete, "pct": 1.0},
        "n_trials": n_trials,
        "sample_sync_counts": sample_sync_counts,
        "drift_detected_exact": drift_detected_exact,
        "same_size_same_mtime_detected": same_size_same_mtime_detected,
        "file_rev_drift_detected": file_rev_drift_detected,
        "sync_incremental_faster_than_rebuild": (
            sum(sync_latencies_ms) / len(sync_latencies_ms)
            < sum(rebuild_latencies_ms) / len(rebuild_latencies_ms)
        ),
        "sync_incremental_ms": mean_std_ci(sync_latencies_ms),
        "rebuild_from_vault_ms": mean_std_ci(rebuild_latencies_ms),
        "paired_diff_sync_minus_rebuild_ms": paired_bootstrap_diff(sync_latencies_ms, rebuild_latencies_ms),
        "query_after_sync_ms": mean_std_ci(sync_query_lats_ms),
        "query_after_rebuild_ms": mean_std_ci(rebuild_query_lats_ms),
        "paired_diff_query_sync_minus_rebuild_ms": paired_bootstrap_diff(sync_query_lats_ms, rebuild_query_lats_ms),
        "exact_query_parity": f"{exact_query_parity}/{len(needles)}",
        "stale_hits_sync": stale_hits_sync,
        "stale_hits_rebuild": stale_hits_rebuild,
    }


# ----------------------------------------------------------------------
# Experiment 4: 3-Mode Corruption Injection & Fail-Closed Recovery Suite
# ----------------------------------------------------------------------

def run_corruption_recovery_suite() -> dict[str, Any]:
    """Inject 3 corruption modes, assert fail-closed rejection, rebuild, and assert 100% recovery."""
    t3v2 = json.loads(TIER3_PATH.read_text(encoding="utf-8"))
    notes = [dict(n, body=n.get("summary", "")) for n in t3v2["nodes"]]

    modes = {}
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        for mode_name in ("corrupt_header_bytes", "drop_notes_fts_table", "corrupt_fts5_shadow_data"):
            v = UnifiedSQLiteVaultEngine(root / f"vault_{mode_name}")
            v.write_notes_bulk(notes, write_receipts=True)
            v.rebuild_from_vault()

            baseline_q = [r["id"] for r in v.query("TLS 1.1 fallback webhook", context={"all"}, limit=5)]
            baseline_lin = v.resolve_all_lineage({"legacy_importer_v1"})

            if mode_name == "corrupt_header_bytes":
                v.close()
                raw = bytearray(v.db_path.read_bytes())
                raw[:64] = b"CORRUPT_SQLITE_HEADER_BYTES_" * 2 + b"00000000"
                v.db_path.write_bytes(bytes(raw))
            elif mode_name == "drop_notes_fts_table":
                conn = sqlite3.connect(str(v.db_path), timeout=5.0)
                conn.execute("DROP TABLE notes_fts")
                conn.commit()
                conn.close()
            elif mode_name == "corrupt_fts5_shadow_data":
                conn = sqlite3.connect(str(v.db_path), timeout=5.0)
                conn.execute(
                    "UPDATE notes_fts_data SET block = X'deadbeef' WHERE id = (SELECT max(id) FROM notes_fts_data)"
                )
                conn.commit()
                conn.close()

            # Verify fail-closed on verify_integrity() AND query()
            verify_rejected = False
            verify_exc = ""
            try:
                v.verify_integrity(full=True)
            except sqlite3.DatabaseError as exc:
                verify_rejected = True
                verify_exc = f"{type(exc).__name__}: {exc}"

            query_rejected = False
            query_exc = ""
            try:
                v.query("TLS 1.1 fallback webhook", context={"all"}, limit=5)
            except sqlite3.DatabaseError as exc:
                query_rejected = True
                query_exc = f"{type(exc).__name__}: {exc}"

            # Atomic rebuild_from_vault() recovery
            rebuilt_count = v.rebuild_from_vault()
            v.verify_integrity(full=True)
            recovered_q = [r["id"] for r in v.query("TLS 1.1 fallback webhook", context={"all"}, limit=5)]
            recovered_lin = v.resolve_all_lineage({"legacy_importer_v1"})
            v.close()

            recovered_ok = (
                rebuilt_count == len(notes)
                and recovered_q == baseline_q
                and recovered_lin == baseline_lin
            )
            modes[mode_name] = {
                "fail_closed_verify": verify_rejected,
                "verify_error": verify_exc,
                "fail_closed_query": query_rejected,
                "query_error": query_exc,
                "rebuilt_notes": rebuilt_count,
                "recovered_100pct": recovered_ok,
                "passed": verify_rejected and query_rejected and recovered_ok,
            }

    passed = sum(1 for m in modes.values() if m["passed"])
    return {
        "passed": f"{passed}/{len(modes)}",
        "all_passed": passed == len(modes),
        "modes": modes,
    }


# ----------------------------------------------------------------------
# Experiment 5: 100k Notes + 100k Edges Latency & Subprocess Peak RSS
# ----------------------------------------------------------------------

def _build_100k_hybrid_corpus(n: int = 100_000, seed: int = 777) -> tuple[
    list[dict[str, Any]], dict[str, str], list[tuple[str, list[str], set[str]]]
]:
    """Generate 100k notes + 100k typed edges + 100 planted tombstone-decoy needle queries."""
    notes, _ = _gen_evolution_graph(n, seed=seed)
    rng = random.Random(seed + 13)
    words = [
        "cache", "proxy", "worker", "queue", "token", "refresh", "retry", "timeout",
        "schema", "table", "index", "query", "backup", "archive", "batch", "export",
    ]
    for i, note in enumerate(notes):
        note["summary"] = f"Operational node {i} {words[i % len(words)]}"
        note["body"] = " ".join(rng.choices(words, k=10))

    n_queries = 100
    top_k = 5
    n_decoys_per_q = 6
    stride = max(1, (n - 32) // n_queries)
    tombstones: dict[str, str] = {}
    needles: list[tuple[str, list[str], set[str]]] = []

    for q_idx in range(n_queries):
        tag = f"zqw4needle{q_idx:03d}"
        base_pos = (q_idx * stride) % (n - 32)
        valid_ids: list[str] = []
        decoy_ids: set[str] = set()
        for j in range(top_k):
            idx = base_pos + j
            notes[idx]["status"] = "VERIFIED"
            notes[idx]["rolled_back"] = 0
            notes[idx]["summary"] = f"Verified patch {tag} slot_{j}"
            notes[idx]["body"] = f"{tag} importer patch {j} cache worker"
            valid_ids.append(notes[idx]["id"])
        for j in range(n_decoys_per_q):
            idx = base_pos + top_k + j
            notes[idx]["summary"] = f"Stale {tag} {tag} {tag} importer importer patch patch decoy_{j}"
            notes[idx]["body"] = f"{tag} {tag} {tag} importer importer patch patch decoy"
            did = notes[idx]["id"]
            decoy_ids.add(did)
            tombstones[did] = "2026-12-22T10:00:00Z"
        needles.append((f"{tag} importer patch", valid_ids, decoy_ids))

    return notes, tombstones, needles


def _rss_100k_child(n: int = 100_000) -> dict[str, Any]:
    notes, tombstones, needles = _build_100k_hybrid_corpus(n, seed=777)
    with tempfile.TemporaryDirectory() as d:
        eng = UnifiedSQLiteVaultEngine(Path(d) / "vault_100k")
        t0 = time.perf_counter_ns()
        loaded = eng.bulk_load_records(notes, tombstones=tombstones, optimize=True)
        build_ms = (time.perf_counter_ns() - t0) / 1e6
        edge_count = eng._get_conn().execute("SELECT COUNT(*) FROM edges").fetchone()[0]
        db_mb = round(eng.db_path.stat().st_size / (1024 * 1024), 3)
        eng.close()

        # Cold-start: fresh engine instance + first scoped query
        t_cold = time.perf_counter_ns()
        eng_q = UnifiedSQLiteVaultEngine(Path(d) / "vault_100k")
        cold_hits = eng_q.query(needles[0][0], context={"all"}, limit=5)
        cold_query_ms = (time.perf_counter_ns() - t_cold) / 1e6

        # Warm 100 queries (subgraph-scoped FTS5 + tombstone + recursive CTE)
        warm_lats: list[float] = []
        leaks = 0
        truncs = 0
        hits_ok = 0
        for q_text, valid_ids, decoy_ids in needles:
            ts = time.perf_counter_ns()
            res = eng_q.query(q_text, context={"all"}, limit=5)
            warm_lats.append((time.perf_counter_ns() - ts) / 1e6)
            got_ids = [r["id"] for r in res]
            if any(gid in decoy_ids for gid in got_ids):
                leaks += 1
            if len(got_ids) < 5:
                truncs += 1
            if set(valid_ids).issubset(set(got_ids)):
                hits_ok += 1
        eng_q.close()

    return {
        "n_notes": loaded,
        "n_edges": edge_count,
        "n_tombstones": len(tombstones),
        "n_queries": len(needles),
        "build_plus_optimize_ms": round(build_ms, 3),
        "db_mb": db_mb,
        "cold_start_query_ms": round(cold_query_ms, 3),
        "cold_hits": len(cold_hits),
        "warm_p50_ms": _pct(warm_lats, 0.50),
        "warm_p95_ms": _pct(warm_lats, 0.95),
        "warm_stats": mean_std_ci(warm_lats),
        "tombstone_leaks": leaks,
        "topk_truncations": truncs,
        "needle_recall": f"{hits_ok}/{len(needles)}",
        "os_peak_rss_mb": _ru_maxrss_mb(),
    }


def run_100k_scale_subprocess() -> dict[str, Any]:
    """Run 100k-note/100k-edge benchmark in an isolated --child subprocess for clean OS peak RSS."""
    raw = subprocess.check_output(
        [sys.executable, "-m", "experiments.antigravity.exp_g4_sqlite_unified_engine", "--child", "100k"],
        cwd=str(REPO_ROOT),
        text=True,
    )
    return json.loads(raw)


# ----------------------------------------------------------------------
# Orchestrator
# ----------------------------------------------------------------------

def run_all() -> dict[str, Any]:
    t0 = time.perf_counter()
    exp1_comp = run_exp_h_competency_parity()
    exp2_lin = run_lineage_equivalence()
    exp3_drift = run_incremental_drift_benchmark(n_notes=10_000, n_trials=7, seed=42)
    exp4_corr = run_corruption_recovery_suite()
    exp5_100k = run_100k_scale_subprocess()
    elapsed_s = round(time.perf_counter() - t0, 3)

    return {
        "sqlite_version": sqlite3.sqlite_version,
        "elapsed_s": elapsed_s,
        "exp_h_competency_parity": exp1_comp,
        "lineage_equivalence": exp2_lin,
        "incremental_drift_10k": exp3_drift,
        "corruption_recovery_3mode": exp4_corr,
        "scale_100k_subprocess": exp5_100k,
    }


def main() -> int:
    if len(sys.argv) == 3 and sys.argv[1] == "--child" and sys.argv[2] == "100k":
        print(json.dumps(_rss_100k_child(100_000)))
        return 0

    metrics = run_all()
    config = {
        "sqlite_version": sqlite3.sqlite_version,
        "schema_version": SCHEMA_VERSION,
        "drift_n_notes": 10_000,
        "drift_pct": 1.0,
        "drift_trials": 7,
        "corruption_modes": 3,
        "scale_n_notes": 100_000,
        "scale_n_edges": 100_000,
        "scale_n_queries": 100,
        "seed": 42,
    }
    dataset_hashes = {
        "tier3_evolution_v2": sha256_file(TIER3_PATH),
        "script_config": sha256_obj(config),
    }

    c_pass = metrics["exp_h_competency_parity"]["passed"]
    l_pass = f"{metrics['lineage_equivalence']['passed']}/{metrics['lineage_equivalence']['total_checks']}"
    d_sync = metrics["incremental_drift_10k"]["sync_incremental_ms"]["mean"]
    d_reb = metrics["incremental_drift_10k"]["rebuild_from_vault_ms"]["mean"]
    corr_pass = metrics["corruption_recovery_3mode"]["passed"]
    s100 = metrics["scale_100k_subprocess"]

    summary = (
        f"UnifiedSQLiteVaultEngine (SQLite {sqlite3.sqlite_version}) verified in {metrics['elapsed_s']}s: "
        f"exp_h={c_pass}, lineage_eq={l_pass}, "
        f"10k 1%-drift sync={d_sync:.2f}ms vs rebuild={d_reb:.2f}ms "
        f"(parity={metrics['incremental_drift_10k']['exact_query_parity']}, "
        f"stale={metrics['incremental_drift_10k']['stale_hits_sync']}), "
        f"corruption={corr_pass}, "
        f"100k+100k warm P50={s100['warm_p50_ms']}ms, "
        f"leaks={s100['tombstone_leaks']}, truncs={s100['topk_truncations']}, "
        f"RSS={s100['os_peak_rss_mb']}MB."
    )

    record = record_experiment(
        exp_id="N03-G4-UNIFIED-SQLITE",
        track="G",
        script="experiments/antigravity/exp_g4_sqlite_unified_engine.py",
        config=config,
        dataset_hashes=dataset_hashes,
        metrics=metrics,
        summary=summary,
        repro_cmd="python3 -m experiments.antigravity.exp_g4_sqlite_unified_engine",
        out_path=OUT_PATH,
        ledger_path=None,
    )
    print(json.dumps(record, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
