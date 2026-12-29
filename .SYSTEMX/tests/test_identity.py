"""Stable identity, preservation, fork provenance and guarded write tests."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("systemx_identity_test", SOURCE / "identity.py")
identity = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(identity)


class IdentityTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="systemx-identity-")
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.root = self.folder / ".SYSTEMX"
        self.root.mkdir()

    def files(self):
        return {p.relative_to(self.root).as_posix(): p.read_bytes()
                for p in self.root.rglob("*") if p.is_file()}

    def seed(self):
        return identity.ensure(self.root, apply=True, expected_sha256="absent")

    def test_read_and_preview_are_inert_then_create_once(self):
        self.assertFalse(identity.read(self.root)["initialized"])
        preview = identity.ensure(self.root)
        self.assertEqual(preview["expectedSha256"], "absent")
        self.assertTrue(preview["generateOnApply"])
        self.assertEqual(self.files(), {})
        made = self.seed()
        self.assertRegex(made["projectId"], r"^[0-9a-f]{48}$")
        self.assertTrue(made["created"])
        before = self.files()
        repeated = identity.ensure(self.root, apply=True)
        self.assertFalse(repeated["created"])
        self.assertEqual(made["projectId"], repeated["projectId"])
        self.assertEqual(before, self.files())

    def test_existing_id_preserves_exact_bytes_across_copy(self):
        self.seed()
        path = self.root / identity.RELATIVE
        value = json.loads(path.read_bytes())
        path.write_text(json.dumps(value, separators=(",", ":")))
        before = path.read_bytes()
        copied = self.folder / "other-checkout"
        shutil.copytree(self.root, copied)
        for root in (self.root, copied):
            self.assertFalse(identity.ensure(root, apply=True)["created"])
            self.assertEqual((root / identity.RELATIVE).read_bytes(), before)

    def test_stale_initialization_and_fork_are_refused(self):
        made = self.seed()
        before = self.files()
        with self.assertRaisesRegex(ValueError, "changed after preview"):
            identity.ensure(self.root, apply=True, expected_sha256="absent")
        with self.assertRaisesRegex(ValueError, "exact identity"):
            identity.fork(self.root)
        with self.assertRaisesRegex(ValueError, "changed after preview"):
            identity.fork(self.root, apply=True, expected_sha256="0" * 64)
        self.assertEqual(before, self.files())
        self.assertEqual(identity.read(self.root)["sha256"], made["sha256"])

    def test_fork_retains_exact_old_bytes_and_parent_digest(self):
        first = self.seed()
        original = (self.root / identity.RELATIVE).read_bytes()
        before = self.files()
        preview = identity.fork(self.root, expected_sha256=first["sha256"])
        self.assertFalse(preview["applied"])
        self.assertEqual(before, self.files())
        fork = identity.fork(self.root, apply=True, expected_sha256=first["sha256"])
        self.assertNotEqual(fork["projectId"], first["projectId"])
        self.assertEqual(fork["record"]["parentProjectId"], first["projectId"])
        self.assertEqual(fork["record"]["parentSha256"], first["sha256"])
        archive = self.root / "SYS_ID/history" / (first["sha256"] + ".systemx-id")
        self.assertEqual(archive.read_bytes(), original)
        second = identity.fork(self.root, apply=True, expected_sha256=fork["sha256"])
        self.assertEqual(second["record"]["parentProjectId"], fork["projectId"])
        self.assertEqual(archive.read_bytes(), original)
        self.assertTrue(identity.validate_optional(self.root)["valid"])

    def test_changed_or_missing_fork_provenance_is_not_repaired(self):
        first = self.seed()
        identity.fork(self.root, apply=True, expected_sha256=first["sha256"])
        archive = self.root / "SYS_ID/history" / (first["sha256"] + ".systemx-id")
        raw = archive.read_bytes()
        archive.unlink()
        with self.assertRaisesRegex(ValueError, "provenance"):
            identity.read(self.root)
        archive.write_bytes(raw + b"\n")
        with self.assertRaisesRegex(ValueError, "provenance"):
            identity.ensure(self.root, apply=True)

    def test_bounded_lineage_validates_all_raw_hashed_ancestors(self):
        self.assertEqual(identity.lineage(self.root)["projectIds"], [])
        first = self.seed()
        second = identity.fork(self.root, apply=True, expected_sha256=first["sha256"])
        third = identity.fork(self.root, apply=True, expected_sha256=second["sha256"])
        self.assertEqual(identity.lineage(self.root)["projectIds"],
                         [third["projectId"], second["projectId"], first["projectId"]])
        with self.assertRaisesRegex(ValueError, "bounded record limit"):
            identity.lineage(self.root, max_records=2)
        earliest = self.root / "SYS_ID/history" / (first["sha256"] + ".systemx-id")
        earliest.write_bytes(earliest.read_bytes() + b"\n")
        # Current read checks the immediate parent; full ancestry catches a
        # change farther back without silently blessing imported event IDs.
        self.assertTrue(identity.read(self.root)["initialized"])
        with self.assertRaisesRegex(ValueError, "ancestry is missing or changed"):
            identity.lineage(self.root)

    def test_fork_never_reuses_a_retained_ancestor_id(self):
        first = self.seed()
        second = identity.fork(self.root, apply=True, expected_sha256=first["sha256"])
        before = self.files()
        original = identity._new
        def collision(previous=None):
            value = original(previous)
            value["projectId"] = first["projectId"]
            return value
        with patch.object(identity, "_new", side_effect=collision):
            with self.assertRaisesRegex(ValueError, "collision with retained ancestry"):
                identity.fork(self.root, apply=True, expected_sha256=second["sha256"])
        self.assertEqual(self.files(), before)

    def test_malformed_duplicate_oversized_and_unknown_records_are_refused(self):
        self.seed()
        path = self.root / identity.RELATIVE
        original = path.read_bytes()
        value = json.loads(original)
        variants = [b'{"schemaVersion":1,"schemaVersion":1}', b"x" * 4097,
                    json.dumps({**value, "extra": 1}).encode(),
                    json.dumps({**value, "projectId": "A" * 48}).encode(),
                    json.dumps({**value, "schemaVersion": True}).encode(),
                    json.dumps({**value, "createdAt": "2026-01-01"}).encode(),
                    json.dumps({**value, "parentProjectId": "0" * 48}).encode()]
        for raw in variants:
            with self.subTest(raw=raw[:35]):
                path.write_bytes(raw)
                with self.assertRaises((ValueError, OSError)):
                    identity.ensure(self.root, apply=True)
                self.assertEqual(path.read_bytes(), raw)

    def test_linked_directory_leaf_and_hardlink_are_refused(self):
        external = self.folder / "external"
        external.mkdir()
        (self.root / "SYS_ID").symlink_to(external, target_is_directory=True)
        with self.assertRaises((ValueError, OSError)):
            identity.ensure(self.root, apply=True)
        self.assertEqual(list(external.iterdir()), [])
        (self.root / "SYS_ID").unlink()
        self.seed()
        path = self.root / identity.RELATIVE
        outside = external / "record"
        path.rename(outside)
        path.symlink_to(outside)
        with self.assertRaises((ValueError, OSError)):
            identity.read(self.root)
        path.unlink()
        os.link(outside, path)
        with self.assertRaisesRegex(ValueError, "regular files"):
            identity.read(self.root)

    def test_case_variant_refused_without_creating_second_directory(self):
        alternate = self.root / "sys_id"
        alternate.mkdir()
        if (self.root / "SYS_ID").exists():
            self.skipTest("Filesystem treats both identity spellings as one directory")
        with self.assertRaisesRegex(ValueError, "Case-conflicting"):
            identity.ensure(self.root, apply=True)
        self.assertFalse((self.root / "SYS_ID").exists())

    def test_concurrent_initialization_returns_one_stable_id(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            values = list(pool.map(lambda _: identity.ensure(self.root, apply=True), range(16)))
        self.assertEqual(len({value["projectId"] for value in values}), 1)
        self.assertEqual(sum(value["created"] for value in values), 1)

    def test_fork_refuses_replaced_directory_without_overwriting_intervening_id(self):
        first = self.seed()
        replacement = self.folder / "replacement"
        replacement.mkdir()
        other = identity.ensure(replacement, apply=True)
        incoming = (replacement / "SYS_ID/PROJECT.systemx-id").read_bytes()
        original_commit = identity._commit
        def swap_after_archive(folder, name, raw, **kwargs):
            original_commit(folder, name, raw, **kwargs)
            if name.endswith(".systemx-id") and name != "PROJECT.systemx-id":
                (self.root / "SYS_ID").rename(self.root / "retained-old-identity")
                (replacement / "SYS_ID").rename(self.root / "SYS_ID")
        with patch.object(identity, "_commit", side_effect=swap_after_archive):
            with self.assertRaisesRegex(ValueError, "directory changed"):
                identity.fork(self.root, apply=True, expected_sha256=first["sha256"])
        self.assertEqual((self.root / identity.RELATIVE).read_bytes(), incoming)
        self.assertEqual(identity.read(self.root)["projectId"], other["projectId"])

    def test_foreign_temporary_after_link_is_preserved_with_uncertain_outcome(self):
        folder = self.root / "SYS_ID"
        folder.mkdir()
        descriptor = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, descriptor)
        raw = identity._raw(identity._new())
        foreign = b"Another writer's replacement must survive"
        real_link = os.link
        temporary = []
        def link_then_replace(source, destination, **kwargs):
            real_link(source, destination, **kwargs)
            temporary.append(source)
            os.rename(source, "retained-original", src_dir_fd=descriptor, dst_dir_fd=descriptor)
            fd = os.open(source, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=descriptor)
            with os.fdopen(fd, "wb") as stream:
                stream.write(foreign)
        with patch.object(identity.os, "link", side_effect=link_then_replace):
            with self.assertRaisesRegex(ValueError, "ownership changed; publication may have completed"):
                identity._commit(descriptor, "PROJECT.systemx-id", raw)
        self.assertEqual((folder / temporary[0]).read_bytes(), foreign)
        self.assertEqual((folder / "PROJECT.systemx-id").read_bytes(), raw)
        self.assertEqual((folder / "retained-original").read_bytes(), raw)

    def test_foreign_temporary_after_replace_is_preserved_with_uncertain_outcome(self):
        folder = self.root / "SYS_ID"
        folder.mkdir()
        descriptor = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, descriptor)
        (folder / "PROJECT.systemx-id").write_bytes(b"Prior identity bytes")
        raw = identity._raw(identity._new())
        foreign = b"Another writer's new file after successful replace"
        real_replace = os.replace
        temporary = []
        def replace_then_create(source, destination, **kwargs):
            real_replace(source, destination, **kwargs)
            temporary.append(source)
            fd = os.open(source, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=descriptor)
            with os.fdopen(fd, "wb") as stream:
                stream.write(foreign)
        with patch.object(identity.os, "replace", side_effect=replace_then_create):
            with self.assertRaisesRegex(ValueError, "ownership changed; publication may have completed"):
                identity._commit(descriptor, "PROJECT.systemx-id", raw, replace=True)
        self.assertEqual((folder / temporary[0]).read_bytes(), foreign)
        self.assertEqual((folder / "PROJECT.systemx-id").read_bytes(), raw)

    def test_foreign_temporary_before_publication_never_replaces_current_identity(self):
        folder = self.root / "SYS_ID"
        folder.mkdir()
        descriptor = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, descriptor)
        prior = b"Preserve the current destination unchanged"
        (folder / "PROJECT.systemx-id").write_bytes(prior)
        foreign = b"Another writer's replacement before publication"
        real_fsync = os.fsync
        changed = []
        def fsync_then_swap(fd):
            real_fsync(fd)
            if not changed:
                source = next(folder.glob(".identity-*")).name
                changed.append(source)
                os.rename(source, "retained-original", src_dir_fd=descriptor, dst_dir_fd=descriptor)
                other = os.open(source, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=descriptor)
                with os.fdopen(other, "wb") as stream:
                    stream.write(foreign)
        with patch.object(identity.os, "fsync", side_effect=fsync_then_swap):
            with self.assertRaisesRegex(ValueError, "ownership changed"):
                identity._commit(descriptor, "PROJECT.systemx-id", identity._raw(identity._new()), replace=True)
        self.assertEqual((folder / changed[0]).read_bytes(), foreign)
        self.assertEqual((folder / "PROJECT.systemx-id").read_bytes(), prior)

    def test_template_must_remain_uninitialized(self):
        identity.validate_template(self.root)
        self.seed()
        with self.assertRaisesRegex(ValueError, "reusable template"):
            identity.validate_template(self.root)

    def test_unsupported_write_platform_is_explicit_and_inert(self):
        with patch.object(identity.os, "name", "nt"):
            # Capture the real root before the global os.name patch affects Path.
            with patch.object(identity, "_root", return_value=self.root):
                with self.assertRaisesRegex(ValueError, "guarded POSIX"):
                    identity.ensure(self.root, apply=True)
        self.assertEqual(self.files(), {})

    def test_library_import_order_loads_adjacent_identity_without_searching_decoys(self):
        decoys = self.folder / "untrusted-search-directory"
        decoys.mkdir()
        marker = self.folder / "UNTRUSTED-IDENTITY-EXECUTED"
        malicious = "from pathlib import Path\nPath(" + repr(str(marker)) + ").touch()\nraise RuntimeError('searched untrusted identity module')\n"
        (decoys / "systemx_identity.py").write_text(malicious)
        (decoys / "identity.py").write_text(malicious)
        script = "\n".join([
            "import json, pathlib, subprocess, sys",
            "source = pathlib.Path(" + repr(str(SOURCE)) + ")",
            "sys.path.insert(0, str(source))",
            "sys.path.insert(0, str(source / 'scripts'))",
            "import agent_beta",
            "import agenda_access",
            "assert 'systemx_identity' not in sys.modules",
            "sys.path.insert(0, " + repr(str(decoys)) + ")",
            "import project_workspaces",
            "import project_identity",
            "assert pathlib.Path(project_identity.identity.__file__).resolve() == (source / 'identity.py').resolve()",
            "assert not project_identity.read(pathlib.Path(" + repr(str(self.root)) + "))['initialized']",
            "result = subprocess.run([sys.executable, '-I', '-B', str(source / 'scripts/systemx.py'), '--root', " + repr(str(self.root)) + ", 'identity', 'status'], capture_output=True, text=True, check=True)",
            "assert json.loads(result.stdout)['initialized'] is False",
            "assert not pathlib.Path(" + repr(str(marker)) + ").exists()",
            "print('adjacent-library-import-and-cli-status-passed')",
        ])
        result = subprocess.run([sys.executable, "-I", "-B", "-c", script],
                                capture_output=True, text=True, cwd=decoys, timeout=20)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("adjacent-library-import-and-cli-status-passed", result.stdout)
        self.assertFalse(marker.exists())
        self.assertEqual(self.files(), {})


class ManagerIdentityTests(unittest.TestCase):
    def setUp(self):
        import test_manager
        self.fixture = test_manager.ManagerTests()
        self.fixture.addCleanup = self.addCleanup
        self.fixture.setUp()
        self.fixture.write_manifest()
        self.manager = test_manager.manager
        self.root = self.fixture.root

    def test_install_and_same_version_update_preserve_identity_and_custom_data(self):
        preview = self.fixture.install(dry_run=True)
        self.assertFalse(self.root.exists())
        self.assertTrue(preview["identities"]["supported"])
        result = self.fixture.install()
        records = self.root / ".SYSTEMX"
        made = identity.read(records)
        self.assertTrue(made["initialized"])
        self.assertTrue(result["identities"]["scopes"][0]["created"])
        custom = records / "custom.txt"
        custom.write_text("Retain this project-owned file")
        before = (records / identity.RELATIVE).read_bytes()
        self.manager.update(self.root, source=self.fixture.source)
        self.assertEqual((records / identity.RELATIVE).read_bytes(), before)
        self.assertEqual(custom.read_text(), "Retain this project-owned file")

    def test_update_migrates_missing_root_and_registered_child_identities(self):
        self.fixture.install()
        records = self.root / ".SYSTEMX"
        (records / identity.RELATIVE).unlink()
        child = records / "Projects/Child/.SYSTEMXP"
        child.mkdir(parents=True)
        (child / "custom.md").write_text("Child-owned notes")
        (records / "Projects/REGISTRY.json").write_text(json.dumps({"schemaVersion": 1, "projects": [
            {"name": "Child", "path": "Projects/Child", "records": "Projects/Child/.SYSTEMXP", "kind": "general"}]}))
        preview = self.manager.update(self.root, source=self.fixture.source, dry_run=True)
        self.assertEqual(len(preview["identities"]["scopes"]), 2)
        self.assertFalse((child / identity.RELATIVE).exists())
        self.manager.update(self.root, source=self.fixture.source)
        self.assertNotEqual(identity.read(records)["projectId"], identity.read(child)["projectId"])
        self.assertEqual((child / "custom.md").read_text(), "Child-owned notes")

    def test_malformed_identity_stops_update_without_replacing_it(self):
        self.fixture.install()
        path = self.root / ".SYSTEMX" / identity.RELATIVE
        path.write_bytes(b"malformed")
        with self.assertRaises(ValueError):
            self.manager.update(self.root, source=self.fixture.source)
        self.assertEqual(path.read_bytes(), b"malformed")

    def test_manager_never_imports_adopted_identity_code(self):
        self.fixture.install()
        records = self.root / ".SYSTEMX"
        (records / identity.RELATIVE).unlink()
        marker = records / "UNTRUSTED-CODE-RAN"
        (records / "identity.py").write_text("from pathlib import Path\nPath(" + repr(str(marker)) + ").touch()\nraise RuntimeError('target helper executed')\n")
        self.manager.update(self.root, source=self.fixture.source)
        self.assertFalse(marker.exists())
        self.assertTrue(identity.read(records)["initialized"])
        self.assertIn("target helper executed", (records / "identity.py").read_text())

    def test_duplicate_registered_scope_ids_stop_migration_without_rotation(self):
        self.fixture.install()
        records = self.root / ".SYSTEMX"
        child = records / "Projects/Child/.SYSTEMXP"
        (child / "SYS_ID").mkdir(parents=True)
        original = (records / identity.RELATIVE).read_bytes()
        (child / identity.RELATIVE).write_bytes(original)
        (records / "Projects/REGISTRY.json").write_text(json.dumps({"schemaVersion": 1, "projects": [
            {"name": "Child", "path": "Projects/Child", "records": "Projects/Child/.SYSTEMXP", "kind": "general"}]}))
        with self.assertRaisesRegex(self.manager.InstallError, "share an identity"):
            self.manager.update(self.root, source=self.fixture.source)
        self.assertEqual((records / identity.RELATIVE).read_bytes(), original)
        self.assertEqual((child / identity.RELATIVE).read_bytes(), original)

    def test_automatic_migration_reports_pending_without_unsafe_platform_writes(self):
        module = (self.fixture.source / "identity.py").read_bytes()
        # Use a reviewed fixture whose capability predicate is unavailable,
        # without changing pathlib's interpretation of this test host.
        module = module.replace(b'return os.name == "posix" and hasattr(os, "O_NOFOLLOW") and os.open in os.supports_dir_fd',
                                b'return False')
        bundle = {"files": {"identity.py": module}}
        records = self.root / ".SYSTEMX"
        records.mkdir(parents=True)
        before = list(records.iterdir())
        result = self.manager.identity_migration(self.root, bundle, apply=True)
        self.assertTrue(result["pending"])
        self.assertFalse(result["supported"])
        self.assertFalse(result["applied"])
        self.assertEqual(list(records.iterdir()), before)

