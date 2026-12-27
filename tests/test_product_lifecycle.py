"""Product-level tests for delete, export/backup, verify and restore.

These exercise the CLI as an external process against disposable workspaces
and synthetic data, including corrupt bundles and restore safety checks.
"""
from __future__ import annotations

import hashlib
import json
import os
import stat
import zipfile
from contextlib import contextmanager

from memengine.v2.service import Service
from tests.product_helpers import ProductCliCase, clean_env, run_cli_raw


class LifecycleTests(ProductCliCase):
    def _init_note(self, content="Invoice identifiers are immutable."):
        initialized = self.init()
        remembered = self.js("remember", "--source", "note", content)
        return initialized, remembered

    @contextmanager
    def _engine_read(self):
        config = json.loads((self.workspace / "workspace.json").read_text(encoding="utf-8"))
        with Service(self.workspace / "private") as service:
            token = service.delegate("owner", "product-test", config["space"],
                                     config["task"], config["policy"], ["read"])
            try:
                yield service, token
            finally:
                service.revoke(token)

    def test_help_and_capabilities_list_lifecycle_commands(self):
        proc = self.cli("--help")
        for command in ("delete", "export", "backup", "verify", "restore"):
            self.assertIn(command, proc.stdout)
        delete_help = self.cli("delete", "--help")
        for option in ("--source", "--yes", "--retain"):
            self.assertIn(option, delete_help.stdout)
        self.assertIn("must not already exist", self.cli("export", "--help").stdout)
        self._init_note()
        status = self.js("status")
        for command in ("delete", "export", "backup", "verify", "restore"):
            self.assertIn(command, status["capabilities"])
        self.assertEqual(self.cli("--version").stdout.strip(), "python -m memengine.cli 0.1")

    def test_delete_requires_confirmation_permissions_and_tombstones(self):
        _, remembered = self._init_note()

        err = self.error_of("delete", "--source", "note", expect=2)
        self.assertEqual(err["code"], "invalid_input")
        self.assertIn("--yes", err["message"])
        self.assertIn("immutable", self.js("show", "--source", "note")["content"])

        self.js("grant", "reader", "--permissions", "read")
        err = self.error_of("delete", "--source", "note", "--yes", "--as", "reader", expect=4)
        self.assertEqual(err["code"], "denied")
        self.assertIn("immutable", self.js("show", "--source", "note")["content"])
        err = self.error_of("delete", "--source", "note", "--yes", "--as", "ghost", expect=4)
        self.assertEqual(err["code"], "denied")
        err = self.error_of("delete", "--source", "Bad Name", "--yes", expect=2)
        self.assertEqual(err["code"], "invalid_input")

        self.js("grant", "deleter", "--permissions", "read,delete")
        result = self.js("delete", "--source", "note", "--yes", "--as", "deleter")
        self.assertEqual(result["command"], "delete")
        self.assertIs(result["deleted"], True)
        self.assertIs(result["retained_dependencies"], False)
        self.assertEqual(result["source"], "note")
        self.assertEqual(result["previous_revision"], remembered["revision"])
        self.assertEqual(result["previous_version"], 1)
        self.assertEqual(result["version"], 2)
        self.assertIn("tombstone", result["note"])

        err = self.error_of("show", "--source", "note", expect=5)
        self.assertEqual(err["code"], "unavailable")
        err = self.error_of("show", "--source", "note", "--as", "reader", expect=5)
        self.assertEqual(err["code"], "unavailable")
        results = self.js("search", "immutable")["items"]
        self.assertNotIn("note", {item.get("source") for item in results})
        self.assertEqual(self.js("status")["visible"]["sources"], 0)

        # The source name is a tombstone: deletion is not repeatable and the
        # name cannot be reused without restoring a backup.
        err = self.error_of("delete", "--source", "note", "--yes", expect=5)
        self.assertEqual(err["code"], "unavailable")
        err = self.error_of("remember", "--source", "note", "Replacement content.", expect=6)
        self.assertEqual(err["code"], "conflict")

        # Human-readable delete confirmation.
        self.js("remember", "--source", "human-note", "Human output check.")
        human = self.cli("delete", "--source", "human-note", "--yes")
        self.assertEqual(human.stderr, "")
        self.assertIn("deleted source 'human-note'", human.stdout)
        self.assertIn("retained_dependencies=false", human.stdout)
        self.assertIn("tombstone", human.stdout)

    def test_delete_retain_controls_dependency_exception_rows(self):
        self.init()
        self.js("remember", "--source", "work", "Importer uses the legacy format.")
        handoff = self.js("handoff", "--handoff-source", "spec", "--title", "Legacy policy",
                          "--objective", "Keep the legacy format.")
        self.assertGreaterEqual(len(handoff["claims"]), 1)
        with self._engine_read() as (service, token):
            service.retain_for(token, "spec", handoff["claims"][0]["receipt"], "work")
            # While the origin revision is current the engine reports no stale lead.
            self.assertEqual(service.call(token, "dependencies", source="work"), [])

        retained = self.js("delete", "--source", "spec", "--yes", "--retain")
        self.assertIs(retained["retained_dependencies"], True)
        with self._engine_read() as (service, token):
            dependencies = service.call(token, "dependencies", source="work")
            self.assertEqual(len(dependencies), 1)
            self.assertEqual(dependencies[0]["needed_by"], "work")
            self.assertEqual(dependencies[0]["status"], "unverified")

        # Without --retain the dependency exception row is removed with the source.
        self.js("remember", "--source", "work2", "Consumer of the second specification.")
        handoff2 = self.js("handoff", "--handoff-source", "spec2", "--title", "Second policy",
                           "--objective", "Keep the second legacy format.")
        self.assertGreaterEqual(len(handoff2["claims"]), 1)
        with self._engine_read() as (service, token):
            service.retain_for(token, "spec2", handoff2["claims"][0]["receipt"], "work2")
        removed = self.js("delete", "--source", "spec2", "--yes")
        self.assertIs(removed["retained_dependencies"], False)
        with self._engine_read() as (service, token):
            self.assertEqual(service.call(token, "dependencies", source="work2"), [])

    def test_export_verify_restore_roundtrip_and_target_safety(self):
        initialized, _ = self._init_note()
        identity = initialized["workspace"]
        backup_path = self.base / "snapshot.sqbackup"

        exported = self.js("export", str(backup_path))
        self.assertEqual(exported["command"], "export")
        self.assertIs(exported["exported"], True)
        self.assertEqual(exported["format"], "squirrel.backup.v1")
        self.assertEqual(exported["workspace"], identity)
        self.assertEqual(exported["path"], str(backup_path.absolute()))
        self.assertRegex(exported["sha256"], r"^[0-9a-f]{64}$")
        self.assertEqual(exported["size"], backup_path.stat().st_size)
        self.assertEqual(exported["sha256"], hashlib.sha256(backup_path.read_bytes()).hexdigest())
        self.assertEqual(exported["sqlite"], {"integrity_check": "ok", "schema_ok": True})
        self.assertEqual(set(exported["files"]), {"workspace.json", "service.sqlite"})
        self.assertEqual(stat.S_IMODE(backup_path.stat().st_mode), 0o600)
        self.assertIn("unencrypted", exported["note"])
        for meta in exported["files"].values():
            self.assertRegex(meta["sha256"], r"^[0-9a-f]{64}$")
            self.assertGreater(meta["size"], 0)

        with zipfile.ZipFile(backup_path) as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual(set(archive.namelist()), {"manifest.json", "workspace.json", "service.sqlite"})
            manifest = json.loads(archive.read("manifest.json"))
            self.assertEqual(manifest["format"], exported["format"])
            self.assertEqual(manifest["created_at"], exported["created_at"])
            self.assertEqual(manifest["workspace"], identity)
            self.assertEqual(manifest["files"], exported["files"])
            self.assertEqual(manifest["sqlite"], {"integrity_check": "ok", "schema_ok": True})
            for member in ("workspace.json", "service.sqlite"):
                data = archive.read(member)
                self.assertEqual(len(data), manifest["files"][member]["size"])
                self.assertEqual(hashlib.sha256(data).hexdigest(),
                                 manifest["files"][member]["sha256"])
            self.assertEqual(archive.read("workspace.json"),
                             (self.workspace / "workspace.json").read_bytes())

        # `backup` is an alias; human output names the unencrypted caveat.
        alias_path = self.base / "alias.sqbackup"
        alias = self.js("backup", str(alias_path))
        self.assertEqual(alias["command"], "backup")
        self.assertIs(alias["exported"], True)
        human_alias = self.cli("backup", str(self.base / "alias-human.sqbackup"))
        self.assertIn("exported workspace backup", human_alias.stdout)
        self.assertIn("unencrypted", human_alias.stdout)
        self.assertEqual(human_alias.stderr, "")

        # Existing paths are never overwritten.
        original_bytes = backup_path.read_bytes()
        err = self.error_of("export", str(backup_path), expect=6)
        self.assertEqual(err["code"], "conflict")
        self.assertEqual(backup_path.read_bytes(), original_bytes)
        inside = self.workspace / "snapshot.sqbackup"
        err = self.error_of("export", str(inside), expect=2)
        self.assertEqual(err["code"], "invalid_input")
        self.assertFalse(inside.exists())
        err = self.error_of("export", str(self.base / "no-such-dir" / "b.zip"), expect=2)
        self.assertEqual(err["code"], "invalid_input")
        err = self.error_of("export", str(self.base), expect=6)
        self.assertEqual(err["code"], "conflict")

        # Verify works standalone (no workspace selected) and does not restore.
        proc = run_cli_raw("verify", str(backup_path), "--json", env=clean_env())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        verified = json.loads(proc.stdout)
        self.assertEqual(verified["command"], "verify")
        self.assertIs(verified["valid"], True)
        self.assertEqual(verified["format"], exported["format"])
        self.assertEqual(verified["created_at"], exported["created_at"])
        self.assertEqual(verified["workspace"], identity)
        self.assertEqual(verified["bundle"], {"path": str(backup_path.absolute()),
                                              "sha256": exported["sha256"],
                                              "size": exported["size"]})
        self.assertEqual(verified["files"], exported["files"])
        self.assertEqual(verified["sqlite"], {"integrity_check": "ok", "schema_ok": True})
        human_verify = self.cli("verify", str(backup_path))
        self.assertEqual(human_verify.stderr, "")
        self.assertIn("backup valid:", human_verify.stdout)
        self.assertIn("sqlite: ok; files: service.sqlite, workspace.json", human_verify.stdout)

        # Mutate the live workspace after backup, then restore into a fresh target.
        self.js("remember", "--source", "after", "Post-backup note.")
        self.js("delete", "--source", "note", "--yes")
        self.assertEqual(self.js("status")["visible"]["sources"], 1)

        restored = self.base / "restored"
        result = self.js("restore", str(backup_path), workspace=restored)
        self.assertEqual(result["command"], "restore")
        self.assertIs(result["restored"], True)
        self.assertEqual(result["target"], str(restored.absolute()))
        self.assertEqual(result["workspace"], identity)
        self.assertEqual(result["bundle"], verified["bundle"])
        self.assertEqual(result["files"], exported["files"])
        self.assertEqual(result["sqlite"], {"integrity_check": "ok", "schema_ok": True})
        self.assertEqual(stat.S_IMODE(restored.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE((restored / "private").stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE((restored / "workspace.json").stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE((restored / "private" / "service.sqlite").stat().st_mode), 0o600)

        shown = self.js("show", "--source", "note", workspace=restored)
        self.assertIn("immutable", shown["content"])
        err = self.error_of("show", "--source", "after", workspace=restored, expect=5)
        self.assertEqual(err["code"], "unavailable")
        restored_status = self.js("status", workspace=restored)
        self.assertEqual(restored_status["workspace"]["workspace_id"], identity["workspace_id"])
        self.assertEqual(restored_status["visible"]["sources"], 1)
        doctor = self.js("doctor", workspace=restored)
        self.assertIs(doctor["healthy"], True)
        self.js("remember", "--source", "new", "Restored workspace accepts new writes.", workspace=restored)
        self.assertEqual(self.js("status", workspace=restored)["visible"]["sources"], 2)

        # The source workspace still has its post-backup state.
        self.assertEqual(self.js("status")["visible"]["sources"], 1)
        self.assertIn("Post-backup", self.js("show", "--source", "after")["content"])
        err = self.error_of("show", "--source", "note", expect=5)
        self.assertEqual(err["code"], "unavailable")

        # Existing empty target is accepted; non-empty/file/symlink targets are refused.
        empty = self.base / "empty-target"
        empty.mkdir()
        os.chmod(empty, 0o755)
        self.assertIs(self.js("restore", str(backup_path), workspace=empty)["restored"], True)
        self.assertEqual(stat.S_IMODE(empty.stat().st_mode), 0o700)

        nonempty = self.base / "nonempty-target"
        nonempty.mkdir()
        (nonempty / "keep.txt").write_text("user data", encoding="utf-8")
        err = self.error_of("restore", str(backup_path), workspace=nonempty, expect=3)
        self.assertEqual(err["code"], "workspace_conflict")
        self.assertEqual([path.name for path in nonempty.iterdir()], ["keep.txt"])
        self.assertEqual((nonempty / "keep.txt").read_text(encoding="utf-8"), "user data")

        afile = self.base / "a-file"
        afile.write_text("not a directory", encoding="utf-8")
        err = self.error_of("restore", str(backup_path), workspace=afile, expect=3)
        self.assertEqual(err["code"], "workspace_conflict")
        self.assertEqual(afile.read_text(encoding="utf-8"), "not a directory")

        link = self.base / "symlink-target"
        link.symlink_to(self.base / "does-not-exist")
        err = self.error_of("restore", str(backup_path), workspace=link, expect=3)
        self.assertEqual(err["code"], "workspace_conflict")
        self.assertTrue(link.is_symlink())
        self.assertFalse((self.base / "does-not-exist").exists())

        nested = self.base / "made" / "deep" / "ws"
        self.assertIs(self.js("restore", str(backup_path), workspace=nested)["restored"], True)
        self.assertTrue((nested / "workspace.json").is_file())

    def test_restore_rejects_git_targets_without_leaving_files(self):
        self._init_note()
        backup_path = self.base / "snapshot.sqbackup"
        self.js("export", str(backup_path))

        repo = self.base / "repo"
        (repo / ".git").mkdir(parents=True)
        inside = repo / "workspace"
        err = self.error_of("restore", str(backup_path), workspace=inside, expect=3)
        self.assertEqual(err["code"], "workspace_unusable")
        self.assertIn("Git", err["message"])
        self.assertFalse(inside.exists())
        self.assertEqual(sorted(path.name for path in repo.iterdir()), [".git"])

        existing = repo / "empty"
        existing.mkdir()
        err = self.error_of("restore", str(backup_path), workspace=existing, expect=3)
        self.assertEqual(err["code"], "workspace_unusable")
        self.assertTrue(existing.is_dir())
        self.assertEqual(list(existing.iterdir()), [])

    def test_invalid_bundles_are_rejected_by_verify_and_restore(self):
        self._init_note()
        valid = self.base / "valid.sqbackup"
        self.js("export", str(valid))

        target = self.base / "never-created"
        err = self.error_of("verify", str(self.base / "missing.zip"), expect=5)
        self.assertEqual(err["code"], "unavailable")
        err = self.error_of("restore", str(self.base / "missing.zip"), workspace=target, expect=5)
        self.assertEqual(err["code"], "unavailable")
        self.assertFalse(target.exists())

        link = self.base / "link.zip"
        link.symlink_to(valid)
        err = self.error_of("verify", str(link), expect=2)
        self.assertEqual(err["code"], "invalid_backup")
        as_dir = self.base / "dir.zip"
        as_dir.mkdir()
        err = self.error_of("verify", str(as_dir), expect=2)
        self.assertEqual(err["code"], "invalid_backup")

        garbage = self.base / "garbage.zip"
        garbage.write_bytes(b"this is not a zip archive")
        err = self.error_of("verify", str(garbage), expect=2)
        self.assertEqual(err["code"], "invalid_backup")
        human = self.cli("verify", str(garbage), expect=2)
        self.assertEqual(human.stdout, "")
        self.assertIn("error:", human.stderr)
        self.assertNotIn("Traceback", human.stderr)

        other_workspace = self.base / "other-ws"
        self.init(project="other_project", workspace=other_workspace)
        other_config = (other_workspace / "workspace.json").read_bytes()

        def rewritten(name, transform):
            path = self.base / name
            with zipfile.ZipFile(valid) as archive:
                members = {member: archive.read(member) for member in archive.namelist()}
            transform(members)
            with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                for member, data in members.items():
                    archive.writestr(member, data)
            return path

        def edit_manifest(members, mutate):
            manifest = json.loads(members["manifest.json"])
            mutate(manifest)
            members["manifest.json"] = json.dumps(manifest).encode("utf-8")

        def missing_member(members):
            del members["workspace.json"]

        def extra_member(members):
            members["extra.txt"] = b"unexpected"

        def bad_json(members):
            members["manifest.json"] = b"{not json"

        def bad_format(members):
            edit_manifest(members, lambda manifest: manifest.update(format="squirrel.backup.v99"))

        def checksum_mismatch(members):
            data = bytearray(members["service.sqlite"])
            data[0] ^= 0xFF
            members["service.sqlite"] = bytes(data)

        def workspace_mismatch(members):
            members["workspace.json"] = other_config
            edit_manifest(members, lambda manifest: manifest["files"].update({
                "workspace.json": {"sha256": hashlib.sha256(other_config).hexdigest(),
                                   "size": len(other_config)},
            }))

        def corrupt_sqlite(members):
            data = b"not a sqlite database"
            members["service.sqlite"] = data
            edit_manifest(members, lambda manifest: manifest["files"].update({
                "service.sqlite": {"sha256": hashlib.sha256(data).hexdigest(), "size": len(data)},
            }))

        cases = [
            ("missing-member.sqbackup", missing_member, "members"),
            ("extra-member.sqbackup", extra_member, "members"),
            ("bad-json.sqbackup", bad_json, "not valid json"),
            ("bad-format.sqbackup", bad_format, "unsupported backup format"),
            ("checksum.sqbackup", checksum_mismatch, "checksum mismatch"),
            ("workspace-mismatch.sqbackup", workspace_mismatch, "manifest workspace"),
            ("corrupt-sqlite.sqbackup", corrupt_sqlite, "sqlite"),
        ]
        for name, transform, expected in cases:
            path = rewritten(name, transform)
            err = self.error_of("verify", str(path), expect=2)
            self.assertEqual(err["code"], "invalid_backup", (name, err))
            self.assertIn(expected.lower(), err["message"].lower(), (name, err))

        bad_restore_bundle = self.base / "checksum.sqbackup"
        refused_target = self.base / "refused-target"
        err = self.error_of("restore", str(bad_restore_bundle), workspace=refused_target, expect=2)
        self.assertEqual(err["code"], "invalid_backup")
        self.assertFalse(refused_target.exists())

        # The untouched valid bundle still verifies.
        self.assertIs(self.js("verify", str(valid))["valid"], True)
