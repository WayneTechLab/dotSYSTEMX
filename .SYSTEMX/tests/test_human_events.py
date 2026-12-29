"""Explicit activity journals in disposable project scopes, with no network."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

SOURCE = Path(__file__).resolve().parents[1]

def load(name, relative):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, SOURCE / relative)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module

load("systemx_paths", "systemx_paths.py")
memory = load("project_memory", "scripts/project_memory.py")
identity = load("systemx_identity", "identity.py")
project_identity = load("project_identity", "scripts/project_identity.py")
events = load("human_events", "scripts/human_events.py")


class SchemaTests(unittest.TestCase):
    def test_schema_matches_exact_fields_and_hash_is_canonical_not_a_signature(self):
        schema = json.loads((SOURCE / "EVENT_LOG/schema.json").read_text())
        self.assertEqual(set(schema["required"]), events.FIELDS)
        value = {"message": "Original Unicode café", "order": [1, 2]}
        self.assertEqual(events.fingerprint(value), hashlib.sha256(json.dumps(value, sort_keys=True,
            ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()).hexdigest())


@unittest.skipUnless(os.name == "posix" and hasattr(os, "O_NOFOLLOW"), "Guarded POSIX write qualification")
class HumanEventTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="systemx-human-log-")
        self.base = Path(self.temporary.name).resolve()
        self.root = self.base / "project/.SYSTEMX"
        self.root.mkdir(parents=True)
        identity.ensure(self.root, apply=True)

    def tearDown(self):
        self.temporary.cleanup()

    def prepare(self, kind, **values):
        return events.prepare(self.root, kind, {"actorLabel": "Explicit owner", "occurredAt": "2026-11-06T12:00:00Z", **values})

    def create(self, kind, **values):
        preview = self.prepare(kind, **values)
        result = events.apply(self.root, preview["record"], preview["expectedRevision"])
        self.assertTrue(result["created"])
        return result["record"], result

    def test_empty_read_and_missing_identity_do_not_create_activity_or_identity(self):
        fresh = self.base / "fresh/.SYSTEMX"
        fresh.mkdir(parents=True)
        self.assertEqual(events.list_events(fresh, "2026-11-06")["events"], [])
        self.assertTrue(events.validate(fresh, "2026-11-06")["valid"])
        self.assertEqual(list(fresh.iterdir()), [])
        with self.assertRaisesRegex(ValueError, "identity"):
            events.prepare(fresh, "clock-in", {"actorLabel": "Owner"})
        self.assertEqual(list(fresh.iterdir()), [])

    def test_preview_no_writes_random_ids_utc_and_exact_idempotent_apply(self):
        before = {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        preview = self.prepare("clock-in", occurredAt="2026-11-06T04:00:00-08:00", statedTimezone="America/Los_Angeles", statedDate="2026-11-06")
        self.assertEqual(before, {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob("*") if p.is_file()})
        record = preview["record"]
        self.assertRegex(record["eventId"], r"^[a-f0-9]{48}$")
        self.assertRegex(record["sessionId"], r"^[a-f0-9]{48}$")
        self.assertEqual(record["occurredAt"], "2026-11-06T12:00:00Z")
        self.assertEqual(record["projectId"], identity.read(self.root)["projectId"])
        result = events.apply(self.root, record, preview["expectedRevision"])
        raw = (self.root / result["path"]).read_bytes()
        retry = events.apply(self.root, record, preview["expectedRevision"])
        self.assertFalse(retry["created"])
        self.assertTrue(retry["reused"])
        self.assertEqual((self.root / result["path"]).read_bytes(), raw)
        changed = {**record, "note": "Different facts"}
        changed["sha256"] = events.event_hash(changed)
        with self.assertRaises(events.ConflictError):
            events.apply(self.root, changed, preview["expectedRevision"])
        self.assertEqual((self.root / result["path"]).read_bytes(), raw)

    def test_clock_out_next_day_and_attached_admin_note_keep_opening_bucket(self):
        opening, _ = self.create("clock-in")
        self.assertEqual(events.session_status(self.root, opening["sessionDate"], opening["sessionId"])["state"], "open")
        closed, result = self.create("clock-out", sessionId=opening["sessionId"], sessionDate=opening["sessionDate"],
            occurredAt="2026-11-07T01:00:00Z", note="Finished the explicit session")
        self.assertIn("/2026/11/06/", result["path"])
        self.assertEqual(closed["parent"], {"eventId": opening["eventId"], "sha256": opening["sha256"], "sessionDate": "2026-11-06"})
        status = events.session_status(self.root, "2026-11-06", opening["sessionId"])
        self.assertEqual(status["state"], "closed")
        self.assertFalse(status["canClockOut"])
        with self.assertRaisesRegex(ValueError, "closure"):
            self.prepare("clock-out", sessionId=opening["sessionId"], sessionDate="2026-11-06", occurredAt="2026-11-08T00:00:00Z")
        self.create("daily-note", sessionId=opening["sessionId"], sessionDate="2026-11-06",
            occurredAt="2026-11-08T00:00:00Z", note="Administrator follow-up; no attendance proof")
        self.assertTrue(events.validate(self.root, "2026-11-06")["valid"])
        self.assertEqual(events.list_events(self.root, "2026-11-07")["total"], 0)

    def test_daily_notes_human_input_pagination_and_fractional_chronology(self):
        late, _ = self.create("daily-note", occurredAt="2026-11-06T12:00:00.500000Z", note="Later fractional event")
        early, _ = self.create("daily-note", occurredAt="2026-11-06T12:00:00Z", note="Earlier whole-second event")
        page = events.list_events(self.root, "2026-11-06", limit=1)
        self.assertEqual(page["events"][0]["record"]["eventId"], early["eventId"])
        self.assertEqual(page["nextOffset"], 1)
        self.assertEqual(events.list_events(self.root, "2026-11-06", limit=1, offset=1)["events"][0]["record"]["eventId"], late["eventId"])
        with self.assertRaises(ValueError):
            self.prepare("daily-note", note="")
        with self.assertRaises(ValueError):
            self.prepare("daily-note", note="Text", statedDate="2026-02-31")

    def test_fork_preserves_recognized_history_and_unknown_project_is_conflict(self):
        opening, result = self.create("clock-in")
        original = (self.root / result["path"]).read_bytes()
        old = identity.read(self.root)
        identity.fork(self.root, apply=True, expected_sha256=old["sha256"])
        self.assertNotEqual(identity.read(self.root)["projectId"], opening["projectId"])
        listing = events.list_events(self.root, "2026-11-06")
        self.assertEqual(listing["events"][0]["classification"], "historical")
        self.assertEqual(listing["unknownProjectIds"], [])
        self.assertTrue(events.validate(self.root, "2026-11-06")["valid"])
        status = events.session_status(self.root, "2026-11-06", opening["sessionId"])
        self.assertTrue(status["historical"])
        self.assertFalse(status["canClockOut"])
        for kind in ("clock-out", "daily-note"):
            with self.subTest(kind=kind), self.assertRaisesRegex(ValueError, "identity"):
                self.prepare(kind, sessionId=opening["sessionId"], sessionDate="2026-11-06", note="Retain the old session")
        self.create("clock-in", note="Separate current-identity session")
        self.assertTrue(events.validate(self.root, "2026-11-06")["valid"])
        self.assertEqual((self.root / result["path"]).read_bytes(), original)
        foreign = copy.deepcopy(opening)
        foreign.update(projectId="f" * 48, eventId=secrets.token_hex(24), sessionId=secrets.token_hex(24))
        foreign["sha256"] = events.event_hash(foreign)
        (self.root / events.record_path(foreign)).write_bytes(events.encoded(foreign))
        validation = events.validate(self.root, "2026-11-06")
        self.assertFalse(validation["valid"])
        self.assertEqual(validation["unknownProjectIds"], ["f" * 48])
        self.assertEqual(events.session_status(self.root, "2026-11-06", foreign["sessionId"])["state"], "conflict")

    def test_competing_device_closures_remain_immutable_and_need_review(self):
        opening, _ = self.create("clock-in")
        closed, result = self.create("clock-out", sessionId=opening["sessionId"], sessionDate="2026-11-06", occurredAt="2026-11-06T13:00:00Z")
        original = (self.root / result["path"]).read_bytes()
        competing = copy.deepcopy(closed)
        competing.update(eventId=secrets.token_hex(24), actorLabel="Another device claim", occurredAt="2026-11-06T14:00:00Z")
        competing["sha256"] = events.event_hash(competing)
        other = self.root / events.record_path(competing)
        other.write_bytes(events.encoded(competing))
        status = events.session_status(self.root, "2026-11-06", opening["sessionId"])
        self.assertEqual(status["state"], "conflict")
        self.assertTrue(status["needsReview"])
        self.assertEqual(len(status["closures"]), 2)
        self.assertFalse(events.validate(self.root, "2026-11-06")["valid"])
        self.assertEqual((self.root / result["path"]).read_bytes(), original)
        self.assertTrue(other.is_file())
        retry = events.apply(self.root, closed, "0" * 64)
        self.assertTrue(retry["reused"])
        self.assertTrue(retry["needsReview"])
        self.assertFalse(retry["created"])

    def test_competing_openings_are_conflict_and_not_silently_chosen(self):
        opening, result = self.create("clock-in")
        original = (self.root / result["path"]).read_bytes()
        competing = copy.deepcopy(opening)
        competing.update(eventId=secrets.token_hex(24), actorLabel="Other device opening")
        competing["sha256"] = events.event_hash(competing)
        other = self.root / events.record_path(competing)
        other.write_bytes(events.encoded(competing))
        status = events.session_status(self.root, "2026-11-06", opening["sessionId"])
        self.assertEqual(status["state"], "conflict")
        self.assertIsNone(status["opening"])
        self.assertFalse(status["canClockOut"])
        self.assertFalse(events.validate(self.root, "2026-11-06")["valid"])
        self.assertEqual((self.root / result["path"]).read_bytes(), original)
        self.assertTrue(other.exists())

    def test_identity_fork_waits_for_event_publication_and_preserves_history(self):
        preview = self.prepare("daily-note", note="Commit before the requested fork")
        original_create = events._create
        started = threading.Event()
        futures = []
        before = identity.read(self.root)
        with ThreadPoolExecutor(max_workers=1) as executor:
            def fork():
                started.set()
                return identity.fork(self.root, apply=True, expected_sha256=before["sha256"])
            def during_create(*args, **kwargs):
                future = executor.submit(fork)
                futures.append(future)
                self.assertTrue(started.wait(1))
                self.assertFalse(future.done())
                return original_create(*args, **kwargs)
            with mock.patch.object(events, "_create", side_effect=during_create):
                result = events.apply(self.root, preview["record"], preview["expectedRevision"])
            forked = futures[0].result(timeout=5)
        self.assertTrue(result["created"])
        self.assertNotEqual(forked["projectId"], before["projectId"])
        self.assertEqual(events.list_events(self.root, "2026-11-06")["events"][0]["classification"], "historical")

    def test_stale_bucket_or_identity_rejects_before_new_record(self):
        preview = self.prepare("daily-note", note="Reviewed draft")
        self.create("daily-note", note="Concurrent owner entry")
        with self.assertRaises(events.ConflictError):
            events.apply(self.root, preview["record"], preview["expectedRevision"])
        self.assertFalse((self.root / preview["path"]).exists())
        preview = self.prepare("daily-note", note="Identity-sensitive draft")
        identity.fork(self.root, apply=True, expected_sha256=identity.read(self.root)["sha256"])
        with self.assertRaises(events.ConflictError):
            events.apply(self.root, preview["record"], preview["expectedRevision"])
        self.assertFalse((self.root / preview["path"]).exists())

    def test_parent_references_links_hardlinks_and_tamper_are_refused(self):
        opening, result = self.create("clock-in")
        with self.assertRaises(events.ConflictError):
            self.prepare("clock-out", sessionId=opening["sessionId"], sessionDate="2026-11-06",
                parent={"eventId": opening["eventId"], "sha256": "0" * 64, "sessionDate": "2026-11-06"})
        path = self.root / result["path"]
        source = self.base / "outside.systemx-event"
        shutil.move(path, source)
        path.symlink_to(source)
        with self.assertRaises((ValueError, OSError)):
            events.list_events(self.root, "2026-11-06")
        path.unlink(); os.link(source, path)
        with self.assertRaises(ValueError):
            events.validate(self.root, "2026-11-06")
        path.unlink(); shutil.copyfile(source, path)
        data = json.loads(path.read_text()); data["note"] = "Tampered without hash update"
        path.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "fingerprint"):
            events.validate(self.root, "2026-11-06")

    def test_root_and_bucket_swaps_after_final_cas_cannot_receive_old_event(self):
        for swap_root in (True, False):
            with self.subTest(root=swap_root):
                # Ensure an existing date bucket so its inode participates in CAS.
                self.create("daily-note", note="Retained source bucket")
                preview = self.prepare("daily-note", note="Must not enter replacement")
                original_create = events._create
                replacement = self.base / ("replacement-root" if swap_root else "replacement-bucket")
                retained = self.base / ("retained-root" if swap_root else "retained-bucket")
                selected = self.root if swap_root else self.root / "EVENT_LOG/2026/11/06"
                def swapped(*args, **kwargs):
                    selected.rename(retained)
                    selected.mkdir()
                    try:
                        if swap_root:
                            identity.ensure(selected, apply=True)
                        return original_create(*args, **kwargs)
                    finally:
                        selected.rename(replacement)
                        retained.rename(selected)
                with mock.patch.object(events, "_create", side_effect=swapped):
                    with self.assertRaises(events.ConflictError):
                        events.apply(self.root, preview["record"], preview["expectedRevision"])
                self.assertFalse(any(replacement.rglob("*.systemx-event")))
                self.assertFalse((self.root / preview["path"]).exists())

    def test_foreign_temporary_replacement_after_link_is_retained_without_success(self):
        preview = self.prepare("daily-note", note="Owned event publication")
        original_link = os.link
        original_open = os.open
        original_close = os.close
        state = {}
        foreign = b"Foreign replacement after publication; preserve these bytes"
        def remember_open(path, flags, *args, **kwargs):
            fd = original_open(path, flags, *args, **kwargs)
            if isinstance(path, str) and path.startswith(".") and path.endswith(".tmp") and flags & os.O_WRONLY:
                state["fd"] = fd
            return fd
        def replace_after_link(source, destination, **kwargs):
            result = original_link(source, destination, **kwargs)
            self.assertTrue(os.fstat(state["fd"]))
            directory = kwargs["src_dir_fd"]
            retained = ".retained-" + secrets.token_hex(24) + ".tmp"
            os.rename(source, retained, src_dir_fd=directory, dst_dir_fd=directory)
            fd = original_open(source, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=directory)
            try:
                os.write(fd, foreign)
            finally:
                original_close(fd)
            state["foreign"] = (self.root / preview["path"]).parent / source
            return result
        supported = set(os.supports_dir_fd)
        with mock.patch.object(os, "open", side_effect=remember_open) as opened, \
             mock.patch.object(os, "link", side_effect=replace_after_link) as linked:
            with mock.patch.object(os, "supports_dir_fd", supported | {opened, linked}):
                with self.assertRaisesRegex(events.ConflictError, "ownership changed after publication"):
                    events.apply(self.root, preview["record"], preview["expectedRevision"])
        self.assertEqual(state["foreign"].read_bytes(), foreign)
        self.assertTrue((self.root / preview["path"]).is_file())

    def test_foreign_temporary_replacement_before_link_is_not_published_or_deleted(self):
        preview = self.prepare("daily-note", note="Do not publish a replacement")
        original_open, original_close, original_link, original_fsync = os.open, os.close, os.link, os.fsync
        state = {"replaced": False, "linked": False}
        foreign = b"Foreign replacement before publication; preserve these bytes"
        def remember_open(path, flags, *args, **kwargs):
            fd = original_open(path, flags, *args, **kwargs)
            if isinstance(path, str) and path.startswith(".") and path.endswith(".tmp") and flags & os.O_WRONLY:
                state.update(fd=fd, name=path, directory=kwargs["dir_fd"])
            return fd
        def replace_after_write(fd):
            result = original_fsync(fd)
            if fd == state.get("fd") and not state["replaced"]:
                self.assertTrue(os.fstat(fd))
                state["replaced"] = True
                directory, name = state["directory"], state["name"]
                retained = ".retained-" + secrets.token_hex(24) + ".tmp"
                os.rename(name, retained, src_dir_fd=directory, dst_dir_fd=directory)
                replacement = original_open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=directory)
                try:
                    os.write(replacement, foreign)
                finally:
                    original_close(replacement)
                state["foreign"] = (self.root / preview["path"]).parent / name
            return result
        def observe_link(*args, **kwargs):
            state["linked"] = True
            return original_link(*args, **kwargs)
        supported = set(os.supports_dir_fd)
        with mock.patch.object(os, "open", side_effect=remember_open) as opened, \
             mock.patch.object(os, "fsync", side_effect=replace_after_write), \
             mock.patch.object(os, "link", side_effect=observe_link) as linked:
            with mock.patch.object(os, "supports_dir_fd", supported | {opened, linked}):
                with self.assertRaisesRegex(events.ConflictError, "ownership changed before publication"):
                    events.apply(self.root, preview["record"], preview["expectedRevision"])
        self.assertTrue(state["replaced"])
        self.assertFalse(state["linked"])
        self.assertEqual(state["foreign"].read_bytes(), foreign)
        self.assertFalse((self.root / preview["path"]).exists())

    def test_cli_preview_apply_uses_exact_ids_times_and_revision(self):
        parser = argparse.ArgumentParser()
        events.add_cli(parser.add_subparsers(dest="action", required=True))
        args = parser.parse_args(["event-log", "clock-in", "--actor-label", "CLI operator", "--occurred-at", "2026-11-06T12:00:00Z"])
        preview = events.dispatch(self.root, self.root, args)
        body = preview["record"]
        args = parser.parse_args(["event-log", "clock-in", "--actor-label", "CLI operator",
            "--event-id", body["eventId"], "--session-id", body["sessionId"], "--occurred-at", body["occurredAt"],
            "--recorded-at", body["recordedAt"], "--expected-revision", preview["expectedRevision"], "--apply"])
        result = events.dispatch(self.root, self.root, args)
        self.assertTrue(result["created"])
        self.assertEqual(result["record"], body)
        self.assertEqual(events.dispatch(self.root, self.root, parser.parse_args(["event-log", "list", "--date", "2026-11-06"]))["total"], 1)

    def test_real_outer_launcher_and_registered_child_keep_human_logs_isolated(self):
        registry = self.root / "Projects/REGISTRY.json"
        registry.parent.mkdir()
        registry.write_text('{"schemaVersion":1,"projects":[]}\n')
        script = SOURCE / "scripts/systemx.py"
        def cli(*args):
            result = subprocess.run([sys.executable, "-I", "-B", str(script), "--root", str(self.root), *args],
                capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)
        cli("projects", "add", "Child", "--kind", "software", "--apply")
        child = self.root / "Projects/Child/.SYSTEMXP"
        child_id = identity.read(child)["projectId"]
        self.assertNotEqual(child_id, identity.read(self.root)["projectId"])
        preview = cli("projects", "event-log", "daily-note", "--project", "Child", "--actor-label", "Child operator",
            "--note", "Explicit selected-child daily note", "--occurred-at", "2026-11-06T12:00:00Z")
        record = preview["record"]
        cli("projects", "event-log", "daily-note", "--project", "Child", "--actor-label", "Child operator",
            "--note", record["note"], "--occurred-at", record["occurredAt"], "--recorded-at", record["recordedAt"],
            "--event-id", record["eventId"], "--expected-revision", preview["expectedRevision"], "--apply")
        root_list = cli("event-log", "list", "--date", "2026-11-06")
        child_list = cli("projects", "event-log", "list", "--project", "Child", "--date", "2026-11-06")
        self.assertEqual(root_list["total"], 0)
        self.assertEqual(child_list["total"], 1)
        self.assertEqual(child_list["events"][0]["record"]["projectId"], child_id)
        self.assertTrue(cli("projects", "event-log", "validate", "--project", "Child", "--date", "2026-11-06")["valid"])


if __name__ == "__main__":
    unittest.main()
