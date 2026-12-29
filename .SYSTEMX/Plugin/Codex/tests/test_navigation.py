"""Explicit directory navigation and private preferences; disposable paths only."""
from datetime import datetime, timedelta, timezone
import importlib.util
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

PLUGIN = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("_systemx_codex_navigation_tests", PLUGIN / "navigation.py")
navigation = importlib.util.module_from_spec(spec)
spec.loader.exec_module(navigation)


class NavigationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="systemx-navigation-")
        self.base = Path(self.temporary.name)
        self.directory = self.base / "directory"
        self.directory.mkdir()
        self.state = self.base / "state"
        self.store = navigation.NavigationStore(self.state)

    def tearDown(self):
        self.temporary.cleanup()

    def catalog(self, **changes):
        args = {"projects": [{"projectId": "project-one", "label": "Project One", "path": str(self.directory),
                              "pinned": True, "active": False}], "source_label": "Documented local Codex queries",
                "observed_at": datetime.now(timezone.utc).isoformat(), "coverage": {"recentThreadLimit": 50}}
        args.update(changes)
        return navigation.catalog(**args)

    def test_default_read_never_creates_state_or_scans_any_directory(self):
        with mock.patch.object(navigation.os, "scandir", side_effect=AssertionError("No scan on read")):
            result = self.store.read()
            self.assertEqual(result["saved"], [None, None, None])
            self.assertIsNone(result["catalog"])
            self.assertEqual(result["recent"], [])
            self.assertEqual(result["navigationStorage"], self.store.storage())
        self.assertFalse(self.state.exists())

    @unittest.skipUnless(os.name == "posix", "Guarded POSIX preference writes")
    def test_v1_preferences_upgrade_in_memory_without_rewriting_until_explicit_change(self):
        self.store.save({"slot": 2, "path": str(self.directory), "label": "Keep slot"})
        self.store.publish(self.catalog(), lambda: None)
        preferences = self.state / "navigation/preferences.json"
        legacy = json.loads(preferences.read_bytes())
        legacy.pop("recent")
        legacy["schemaVersion"] = 1
        raw = json.dumps(legacy, indent=2).encode()
        preferences.write_bytes(raw)
        self.assertEqual(self.store.read()["recent"], [])
        self.assertEqual(preferences.read_bytes(), raw)
        result = self.store.remember(str(self.directory.resolve()))
        persisted = json.loads(preferences.read_bytes())
        self.assertEqual(persisted["schemaVersion"], 2)
        self.assertEqual(result["saved"], legacy["saved"])
        self.assertEqual(result["catalog"], legacy["catalog"])
        self.assertEqual(result["recent"][0]["path"], str(self.directory.resolve()))

    def test_recent_selections_are_bounded_deduplicated_by_root_and_child_and_detached(self):
        path = str(self.directory.resolve())
        for number in range(12):
            self.store.remember(path, project="Child" + str(number))
        result = self.store.remember(path)
        self.assertEqual(len(result["recent"]), 10)
        self.assertIsNone(result["recent"][0]["project"])
        self.assertEqual(result["recent"][1]["project"], "Child11")
        result = self.store.remember(path, project="Child10", source="conversation-handoff")
        self.assertEqual(len(result["recent"]), 10)
        self.assertEqual(result["recent"][0]["project"], "Child10")
        self.assertEqual(result["recent"][0]["source"], "conversation-handoff")
        self.assertEqual(sum(row["project"] == "Child10" for row in result["recent"]), 1)
        result["recent"][0]["label"] = "Caller mutation"
        self.directory.rmdir()
        with mock.patch.object(navigation, "directory", side_effect=AssertionError("No saved path probes")), \
             mock.patch.object(navigation.os, "scandir", side_effect=AssertionError("No directory listing")):
            self.assertEqual(self.store.read()["recent"][0]["label"], "directory")

    def test_recent_selection_invalid_fields_do_not_create_preferences(self):
        for path, project, source in (("relative", None, "manual-selection"),
                (str(self.directory), "../Child", "manual-selection"),
                (str(self.directory), "root", "manual-selection"),
                (str(self.directory), None, "observed-active-thread"),
                (str(self.directory), "\ud800", "manual-selection")):
            with self.subTest(path=repr(path), project=repr(project), source=source), self.assertRaises(ValueError):
                self.store.remember(path, project=project, source=source)
        self.assertFalse(self.state.exists())
        valid = {"path": str(self.directory), "label": "Project", "project": None,
                 "selectedAt": datetime.now(timezone.utc).isoformat(), "source": "manual-selection"}
        for update in ({"selectedAt": "2026-11-08T12:00:00"}, {"unknown": True}, {"path": "relative"}):
            with self.subTest(update=update), self.assertRaises(ValueError):
                navigation.NavigationStore._validate({**self.store.empty(), "recent": [{**valid, **update}]})

    def test_recent_memory_mode_shares_suggestions_without_file_io_or_binding(self):
        with mock.patch.object(navigation, "guarded_persistence_available", return_value=False):
            store = navigation.NavigationStore(self.state)
            other = navigation.NavigationStore(self.state)
        with mock.patch.object(navigation.os, "open", side_effect=AssertionError("No file IO")), \
             mock.patch.object(navigation.os, "scandir", side_effect=AssertionError("No folder IO")):
            store.remember(str(self.directory), project="Child", source="project-setup")
            result = other.read()
        self.assertEqual(result["recent"][0]["project"], "Child")
        self.assertEqual(result["recent"][0]["source"], "project-setup")
        self.assertEqual(result["saved"], [None, None, None])
        self.assertIsNone(result["catalog"])
        self.assertFalse(self.state.exists())

    @unittest.skipUnless(os.name == "posix", "Guarded POSIX preference writes")
    def test_three_slots_private_atomic_persistence_and_remove_disconnected_path(self):
        for slot in (1, 2, 3):
            saved = self.store.save({"slot": slot, "path": str(self.directory), "label": "Slot " + str(slot)})
            self.assertEqual(saved["saved"][slot - 1]["slot"], slot)
        private = self.state / "navigation"
        self.assertEqual(stat.S_IMODE(private.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE((private / "preferences.json").stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE((private / "preferences.lock").stat().st_mode), 0o600)
        self.assertEqual(sorted(path.name for path in private.iterdir()), ["preferences.json", "preferences.lock"])
        self.directory.rmdir()
        with mock.patch.object(navigation, "directory", side_effect=AssertionError("Read/remove do not probe saved paths")):
            self.assertEqual(navigation.NavigationStore(self.state).read()["saved"][0]["label"], "Slot 1")
            self.assertIsNone(self.store.remove({"slot": 1})["saved"][0])

    def test_save_rejects_invalid_slots_paths_fields_and_labels_without_creating_store(self):
        for payload in ({"slot": True, "path": str(self.directory)}, {"slot": 0, "path": str(self.directory)},
                        {"slot": 4, "path": str(self.directory)}, {"slot": 1, "path": "."},
                        {"slot": 1, "path": "~/directory"}, {"slot": 1, "path": str(self.directory), "label": " "},
                        {"slot": 1, "path": str(self.directory), "label": "x" * 81},
                        {"slot": 1, "path": str(self.directory), "label": "\ud800"},
                        {"slot": 1, "path": str(self.directory), "unknown": True}):
            with self.subTest(payload=repr(payload)), self.assertRaises((ValueError, OSError)):
                self.store.save(payload)
        self.assertFalse(self.state.exists())

    @unittest.skipUnless(os.name == "posix", "Guarded POSIX preference writes")
    def test_preferences_symlink_hardlink_and_permissions_refuse_without_target_changes(self):
        self.store.save({"slot": 1, "path": str(self.directory)})
        preferences = self.state / "navigation/preferences.json"
        original = preferences.read_bytes()
        external = self.base / "external.json"
        external.write_bytes(original)
        external.chmod(0o600)
        preferences.unlink()
        preferences.symlink_to(external)
        with self.assertRaises(OSError):
            self.store.save({"slot": 2, "path": str(self.directory)})
        self.assertEqual(external.read_bytes(), original)
        preferences.unlink()
        os.link(external, preferences)
        with self.assertRaises(ValueError):
            self.store.read()
        preferences.unlink()
        preferences.write_bytes(original)
        preferences.chmod(0o644)
        with self.assertRaises(ValueError):
            self.store.read()

    @unittest.skipUnless(os.name == "posix", "Guarded POSIX preference writes")
    def test_state_and_navigation_symlinks_refuse(self):
        other = self.base / "other"
        other.mkdir(mode=0o700)
        self.state.symlink_to(other, target_is_directory=True)
        with self.assertRaises(OSError):
            self.store.save({"slot": 1, "path": str(self.directory)})
        self.assertEqual(list(other.iterdir()), [])
        self.state.unlink()
        self.state.mkdir()
        (self.state / "navigation").symlink_to(other, target_is_directory=True)
        with self.assertRaises(OSError):
            self.store.save({"slot": 1, "path": str(self.directory)})
        self.assertEqual(list(other.iterdir()), [])

    @unittest.skipUnless(os.name == "posix", "Guarded POSIX preference writes")
    def test_nonregular_preferences_and_busy_lock_refuse_without_hanging(self):
        self.store.save({"slot": 1, "path": str(self.directory)})
        preferences = self.state / "navigation/preferences.json"
        original = preferences.read_bytes()
        preferences.unlink()
        os.mkfifo(preferences, 0o600)
        with self.assertRaisesRegex(ValueError, "regular files"):
            self.store.read()
        preferences.unlink()
        preferences.write_bytes(original)
        preferences.chmod(0o600)
        import fcntl
        with mock.patch.object(fcntl, "flock", side_effect=BlockingIOError), \
                mock.patch.object(navigation.time, "monotonic", side_effect=[0, 3]), \
                self.assertRaisesRegex(ValueError, "busy"):
            self.store.read()

    def test_browse_names_only_sorted_paged_excludes_files_and_symlink_directories(self):
        for name in ("Zed", "alpha", "Beta"):
            (self.directory / name).mkdir()
        (self.directory / "private.env").write_text("do not read", encoding="utf-8")
        (self.directory / "linked").symlink_to(self.base, target_is_directory=True)
        with mock.patch.object(Path, "read_bytes", side_effect=AssertionError("No contents")), \
                mock.patch.object(Path, "read_text", side_effect=AssertionError("No contents")):
            first = navigation.browse({"path": str(self.directory), "limit": 2})["browser"]
            second = navigation.browse({"path": str(self.directory), "limit": 2, "offset": 2})["browser"]
        self.assertEqual([entry["name"] for entry in first["entries"]], ["alpha", "Beta"])
        self.assertEqual(first["nextOffset"], 2)
        self.assertEqual([entry["name"] for entry in second["entries"]], ["Zed"])
        self.assertIsNone(second["nextOffset"])
        self.assertEqual(first["parent"], str(self.base.resolve()))
        self.assertEqual(first["scanLimit"], 2048)

    def test_browse_bounds_scan_itself_even_when_all_entries_are_files(self):
        attempts = []
        def endless_files():
            for number in range(1000000):
                attempts.append(number)
                yield mock.Mock(is_dir=mock.Mock(return_value=False))
        scanner = mock.MagicMock()
        scanner.__enter__.return_value = endless_files()
        with mock.patch.object(navigation.os, "scandir", return_value=scanner):
            with self.assertRaisesRegex(ValueError, "2048-entry"):
                navigation.browse({"path": str(self.directory)})
        self.assertEqual(len(attempts), 2049)

    def test_browse_limits_and_explicit_home_default(self):
        for payload in ({"path": "."}, {"offset": True}, {"offset": 451}, {"limit": 0}, {"limit": 51}, {"unknown": 1}):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                navigation.browse(payload)
        with mock.patch.object(Path, "home", return_value=self.directory):
            self.assertEqual(navigation.browse({})["browser"]["path"], str(self.directory.resolve()))

    def test_inspect_detects_only_a_canonical_directory_by_metadata(self):
        folder = self.directory.resolve()
        submitted = str(folder) + os.sep
        marker = folder / ".SYSTEMX"
        payload = {"path": submitted}
        with mock.patch.object(navigation.os, "scandir", side_effect=AssertionError("No listing")), \
             mock.patch.object(Path, "read_bytes", side_effect=AssertionError("No file contents")), \
             mock.patch.object(Path, "read_text", side_effect=AssertionError("No file contents")):
            self.assertEqual(navigation.inspect_folder(payload)["folderStatus"],
                             {"path": submitted, "state": "absent"})
            marker.mkdir()
            self.assertEqual(navigation.inspect_folder(payload)["folderStatus"],
                             {"path": submitted, "state": "present"})
            marker.rmdir()
            marker.touch()
            self.assertEqual(navigation.inspect_folder(payload)["folderStatus"]["state"], "blocked")
        self.assertFalse(self.state.exists())

    def test_inspect_blocks_mixed_case_nested_and_inaccessible_roots(self):
        folder = self.directory.resolve()
        payload = {"path": str(folder)}
        variant = folder / ".sYstEmX"
        variant.mkdir()
        blocked = navigation.inspect_folder(payload)["folderStatus"]
        self.assertEqual(blocked["state"], "blocked")
        self.assertTrue(blocked["reason"])
        variant.rmdir()
        (folder / ".SYSTEMX").mkdir()
        nested = folder / "nested"
        nested.mkdir()
        for candidate in (nested, folder / ".SYSTEMX", folder / "missing", Path(folder.anchor)):
            with self.subTest(candidate=candidate):
                self.assertEqual(navigation.inspect_folder({"path": str(candidate)})["folderStatus"]["state"],
                                 "blocked")
        with mock.patch.object(navigation.os, "access", return_value=False):
            self.assertEqual(navigation.inspect_folder(payload)["folderStatus"]["state"], "blocked")
        with self.assertRaises(ValueError):
            navigation.inspect_folder({**payload, "offset": 0})

    @unittest.skipUnless(os.name == "posix", "POSIX symlink and marker semantics")
    def test_inspect_refuses_linked_root_and_marker_and_accepts_standard_alias(self):
        folder = self.directory.resolve()
        payload = {"path": str(folder)}
        linked = self.base.resolve() / "linked-root"
        linked.symlink_to(folder, target_is_directory=True)
        self.assertEqual(navigation.inspect_folder({"path": str(linked)})["folderStatus"]["state"], "blocked")
        marker = folder / ".SYSTEMX"
        marker.symlink_to(self.base.resolve(), target_is_directory=True)
        self.assertEqual(navigation.inspect_folder(payload)["folderStatus"]["state"], "blocked")
        marker.unlink()
        marker.mkdir()
        alias = folder / ".systemx"
        if not alias.exists():  # A separate spelling is possible only on a case-sensitive volume.
            alias.symlink_to(".SYSTEMX", target_is_directory=True)
            self.assertEqual(navigation.inspect_folder(payload)["folderStatus"]["state"], "present")
            alias.unlink()
            alias.mkdir()
            self.assertEqual(navigation.inspect_folder(payload)["folderStatus"]["state"], "blocked")

    def test_catalog_bounds_accessible_local_paths_facts_and_freshness(self):
        entry = self.catalog()["projects"][0]
        self.assertEqual(entry["pinned"], True)
        for projects in ([{**entry, "active": "active"}], [{**entry, "path": "."}], [entry, entry],
                         [{**entry, "projectId": " "}], [{**entry, "unknown": True}], [entry] * 101):
            with self.subTest(projects=repr(projects)[:100]), self.assertRaises(ValueError):
                self.catalog(projects=projects)
        for observed in ("not-time", datetime.now().isoformat(),
                         (datetime.now(timezone.utc) - timedelta(seconds=301)).isoformat(),
                         (datetime.now(timezone.utc) + timedelta(seconds=61)).isoformat()):
            with self.subTest(observed=observed), self.assertRaises(ValueError):
                self.catalog(observed_at=observed)
        with self.assertRaises(ValueError):
            self.catalog(coverage={"recentThreadLimit": True})

    @unittest.skipUnless(os.name == "posix", "Guarded POSIX preference writes")
    def test_publish_keeps_slots_and_refuses_stale_overwrite_or_failed_final_guard(self):
        self.store.save({"slot": 2, "path": str(self.directory), "label": "Local"})
        candidate = self.catalog()
        self.store.publish(candidate, lambda: None)
        original = (self.state / "navigation/preferences.json").read_bytes()
        old = {**candidate, "observedAt": (datetime.now(timezone.utc) - timedelta(seconds=30)).isoformat()}
        with self.assertRaisesRegex(ValueError, "newer catalog"):
            self.store.publish(old, lambda: None)
        def cancelled():
            raise ValueError("Request cancelled")
        with self.assertRaisesRegex(ValueError, "cancelled"):
            self.store.publish(self.catalog(), cancelled)
        self.assertEqual((self.state / "navigation/preferences.json").read_bytes(), original)
        result = navigation.NavigationStore(self.state).read()
        self.assertEqual(result["saved"][1]["label"], "Local")
        self.assertEqual(result["catalog"]["projects"][0]["projectId"], "project-one")
        self.assertFalse(any(path.name.startswith(".preferences-") for path in (self.state / "navigation").iterdir()))

    def test_unsupported_platform_keeps_three_slots_and_catalog_in_shared_process_memory_without_disk_io(self):
        with mock.patch.object(navigation, "guarded_persistence_available", return_value=False):
            first = navigation.NavigationStore(self.state)
            second = navigation.NavigationStore(self.state / "child" / "..")
        with mock.patch.object(navigation.os, "open", side_effect=AssertionError("No unguarded file opens")), \
             mock.patch.object(navigation.os, "mkdir", side_effect=AssertionError("No state directories")), \
             mock.patch.object(navigation.os, "replace", side_effect=AssertionError("No file replacements")):
            initial = first.read()
            self.assertEqual(initial["navigationStorage"]["kind"], "memory")
            self.assertFalse(initial["navigationStorage"]["persistent"])
            for slot in (1, 2, 3):
                first.save({"slot": slot, "path": str(self.directory), "label": "Memory " + str(slot)})
            first.publish(self.catalog(), lambda: None)
            observed = second.read()
            self.assertEqual([row["label"] for row in observed["saved"]], ["Memory 1", "Memory 2", "Memory 3"])
            self.assertEqual(observed["catalog"]["projects"][0]["projectId"], "project-one")
            second.remove({"slot": 2})
            self.assertIsNone(first.read()["saved"][1])
        self.assertFalse(self.state.exists())

    def test_memory_catalog_preserves_nonce_guard_stale_refusal_and_data_copy_isolation(self):
        with mock.patch.object(navigation, "guarded_persistence_available", return_value=False):
            store = navigation.NavigationStore(self.state)
        saved = store.save({"slot": 1, "path": str(self.directory), "label": "Keep original"})
        saved["saved"][0]["label"] = "Caller mutation"
        self.assertEqual(store.read()["saved"][0]["label"], "Keep original")
        candidate = self.catalog()
        store.publish(candidate, lambda: None)
        candidate["projects"][0]["label"] = "Caller changed catalog"
        observed = store.read()
        self.assertEqual(observed["catalog"]["projects"][0]["label"], "Project One")
        observed["catalog"]["projects"].clear()
        self.assertEqual(len(store.read()["catalog"]["projects"]), 1)
        old = self.catalog(observed_at=(datetime.now(timezone.utc) - timedelta(seconds=30)).isoformat())
        with self.assertRaisesRegex(ValueError, "newer catalog"):
            store.publish(old, lambda: None)
        before = store.read()
        def cancelled(): raise ValueError("Request cancelled")
        with self.assertRaisesRegex(ValueError, "cancelled"):
            store.publish(self.catalog(), cancelled)
        self.assertEqual(before, store.read())
        candidate = self.catalog()
        def mutate_callers_candidate():
            candidate["projects"][0]["path"] = "relative-path-must-not-be-committed"
        published = store.publish(candidate, mutate_callers_candidate)
        self.assertEqual(published["catalog"]["projects"][0]["path"], str(self.directory.resolve()))
        self.assertEqual(store.read()["catalog"], published["catalog"])
        self.assertFalse(self.state.exists())

    def test_memory_commit_guard_cannot_lose_a_reentrant_navigation_change(self):
        with mock.patch.object(navigation, "guarded_persistence_available", return_value=False):
            store = navigation.NavigationStore(self.state)
        def nested_save():
            store.save({"slot": 3, "path": str(self.directory), "label": "Nested save survives"})
        with self.assertRaisesRegex(ValueError, "changed during its commit guard"):
            store.publish(self.catalog(), nested_save)
        observed = store.read()
        self.assertIsNone(observed["catalog"])
        self.assertEqual(observed["saved"][2]["label"], "Nested save survives")

    def test_memory_transactions_serialize_shared_panels_and_keep_state_directories_separate(self):
        with mock.patch.object(navigation, "guarded_persistence_available", return_value=False):
            first = navigation.NavigationStore(self.state)
            second = navigation.NavigationStore(self.state)
            other = navigation.NavigationStore(self.base / "other-state")
        entered = threading.Event(); release = threading.Event(); completed = threading.Event(); errors = []
        def guarded_publish():
            try:
                first.publish(self.catalog(), lambda: (entered.set(), release.wait(3)))
            except BaseException as exc: errors.append(exc)
        def save():
            try:
                second.save({"slot": 1, "path": str(self.directory), "label": "Serialized save"})
                completed.set()
            except BaseException as exc: errors.append(exc)
        publisher = threading.Thread(target=guarded_publish)
        saver = threading.Thread(target=save)
        publisher.start()
        self.assertTrue(entered.wait(3))
        saver.start()
        try:
            self.assertFalse(completed.wait(0.05))
        finally:
            release.set(); publisher.join(3); saver.join(3)
        self.assertFalse(publisher.is_alive())
        self.assertFalse(saver.is_alive())
        self.assertEqual(errors, [])
        self.assertTrue(completed.is_set())
        self.assertIsNotNone(first.read()["catalog"])
        self.assertEqual(first.read()["saved"][0]["label"], "Serialized save")
        self.assertEqual(other.read()["saved"], [None, None, None])
        self.assertFalse(self.state.exists())

    def test_memory_navigation_does_not_read_existing_unguarded_files_or_survive_process_restart(self):
        private = self.state / "navigation"
        private.mkdir(parents=True)
        preferences = private / "preferences.json"
        preferences.write_text("untrusted disk preferences are ignored")
        original = preferences.read_bytes()
        with mock.patch.object(navigation, "guarded_persistence_available", return_value=False):
            store = navigation.NavigationStore(self.state)
        with mock.patch.object(navigation.os, "open", side_effect=AssertionError("Memory mode must not open existing state")):
            self.assertIsNone(store.read()["catalog"])
            store.save({"slot": 1, "path": str(self.directory)})
        code = ("import importlib.util,json,sys\n"
                "spec=importlib.util.spec_from_file_location('fresh_navigation',sys.argv[1])\n"
                "module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)\n"
                "module.guarded_persistence_available=lambda:False\n"
                "print(json.dumps(module.NavigationStore(sys.argv[2]).read()))\n")
        child = subprocess.run([sys.executable, "-I", "-B", "-c", code, str(PLUGIN / "navigation.py"), str(self.state)],
                               capture_output=True, text=True, timeout=5, check=True)
        fresh = json.loads(child.stdout)
        self.assertEqual(fresh["saved"], [None, None, None])
        self.assertIsNone(fresh["catalog"])
        self.assertTrue(fresh["navigationStorage"]["resetOnProcessExit"])
        self.assertIsNotNone(store.read()["saved"][0])
        self.assertEqual(preferences.read_bytes(), original)

    @unittest.skipUnless(os.name == "posix", "Guarded POSIX preference writes")
    def test_posix_security_or_corruption_errors_never_select_memory_recovery(self):
        self.store.save({"slot": 1, "path": str(self.directory)})
        preferences = self.state / "navigation/preferences.json"
        preferences.chmod(0o644)
        with self.assertRaises(ValueError): self.store.read()
        self.assertEqual(self.store.storage()["kind"], "private-file")
        preferences.chmod(0o600)
        preferences.write_text("invalid-json")
        with self.assertRaises(ValueError): self.store.read()
        self.assertNotIn(self.store._memory_key, navigation._MEMORY_STORES)


if __name__ == "__main__":
    unittest.main()
