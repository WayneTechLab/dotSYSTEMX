"""Portable identity/activity contracts and native controls in disposable roots."""
from contextlib import contextmanager
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

PLUGIN = Path(__file__).resolve().parents[1]
SOURCE = PLUGIN.parents[1]
sys.path.insert(0, str(PLUGIN))
import control
import runtime
import project_records as records


def load_file(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec); spec.loader.exec_module(value)
    return value


class ProjectRecordContractTests(unittest.TestCase):
    def test_catalog_and_snapshot_helpers_are_inert_and_strict(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary); state = base / "private"; missing = base / "code/.SYSTEMX"
            service = records.ProjectRecordService(None, state)
            with mock.patch.object(subprocess, "run", side_effect=AssertionError("catalog launched")):
                result = service.catalog()
                self.assertFalse(records.identity_summary(missing)["initialized"])
                plan = records.prepare_identity(missing)
            self.assertFalse(state.exists()); self.assertFalse(missing.exists())
            self.assertEqual(len(result["actions"]), 10)
            self.assertEqual({row["id"] for row in result["actions"]}, set(records.READS) | set(records.OPERATIONS))
            self.assertRegex(plan["record"]["projectId"], r"^[0-9a-f]{48}$")
            records.validate_identity_plan(missing, plan)
            for action, payload in (("identity.init", {"path": "elsewhere"}), ("event-log.list", {"date": "2026-02-30"}),
                    ("event-log.list", {"date": "2026-11-06", "limit": 100}),
                    ("event-log.note", {"actorLabel": "Owner", "note": "Note", "sessionId": "a" * 48})):
                with self.subTest(action=action), self.assertRaises(ValueError): records._payload(action, payload)

    def test_private_workspace_ids_share_across_processes_and_never_enter_code(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary).resolve(); target = base / "code"; root = target / ".SYSTEMX"; root.mkdir(parents=True)
            state = base / "private"; project_id = "a" * 48
            first = records.workspace_identity(project_id, root, state)
            self.assertTrue(first["persistent"])
            self.assertEqual(first, records.workspace_identity(project_id, root, state))
            script = "import json,sys;sys.path.insert(0,sys.argv[1]);import project_records as r;print(json.dumps(r.workspace_identity(sys.argv[2],sys.argv[3],sys.argv[4])))"
            run = subprocess.run([sys.executable, "-I", "-B", "-c", script, str(PLUGIN), project_id, str(root), str(state)], capture_output=True, text=True, timeout=10)
            self.assertEqual(run.returncode, 0, run.stderr); self.assertEqual(json.loads(run.stdout), first)
            child = root / "Projects/Child/.SYSTEMXP"; child.mkdir(parents=True)
            self.assertNotEqual(records.workspace_identity(project_id, child, state)["workspaceId"], first["workspaceId"])
            for scope in (root, child):
                result = records.workspace_identity(project_id, scope, target / "runtime")
                self.assertFalse(result["persistent"]); self.assertFalse((target / "runtime").exists())
            link = base / "indirect"; link.symlink_to(target, target_is_directory=True)
            self.assertFalse(records.workspace_identity(project_id, root, link / "private")["persistent"])
            self.assertFalse((target / "private").exists())
            for path in (state / "workspace-identities").glob("*.json"):
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

    def test_identity_decoder_rejects_links_duplicate_fields_and_wrong_formats(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve() / ".SYSTEMX"; (root / "SYS_ID").mkdir(parents=True)
            file = root / records.IDENTITY_PATH
            good = records.prepare_identity(root)["record"]
            cases = [json.dumps({**good, "projectId": "A" * 48}).encode(), b'{"schemaVersion":1,"schemaVersion":1}',
                records._pretty({**good, "parentSha256": "a" * 64}), b" " * 4097]
            for raw in cases:
                file.write_bytes(raw)
                with self.assertRaises(ValueError): records.identity_summary(root)
            file.unlink(); other = root / "other"; other.write_bytes(records._pretty(good)); file.symlink_to(other)
            with self.assertRaises(ValueError): records.identity_summary(root)
            file.unlink(); os.link(other, file)
            with self.assertRaises(ValueError): records.identity_summary(root)

    def test_unavailable_workspace_persistence_is_process_shared_and_explicit(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary).resolve(); scope = base / "code/.SYSTEMX"; state = base / "private"
            with mock.patch.object(records, "_workspace_persistence_supported", return_value=False):
                first = records.workspace_identity("b" * 48, scope, state)
                second = records.workspace_identity("b" * 48, scope, state)
            self.assertEqual(first, second); self.assertFalse(first["persistent"])
            self.assertEqual(first["kind"], "memory"); self.assertFalse(state.exists())

    def test_unreadable_apply_receipt_is_unknown_partial_not_success(self):
        with tempfile.TemporaryDirectory() as temporary:
            fake = types.SimpleNamespace(target=Path(temporary), project=None, allow_writes=True, _identity=lambda: None)
            service = records.ProjectRecordService(fake, Path(temporary) / "private")
            def malformed(*args, **kwargs):
                kwargs["stdout"].write(b"[]\n")
                return types.SimpleNamespace(returncode=0)
            with mock.patch.object(records.subprocess, "run", side_effect=malformed):
                result = service._call("apply", "identity.init", {})
            self.assertIsNone(result["applied"]); self.assertFalse(result["complete"])
            self.assertTrue(result["partial"]); self.assertTrue(result["warnings"])

    def test_success_publication_never_unlinks_a_replaced_temporary_file(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve(); original = records.os.link; names = []
            def replace_after_link(source, destination, **kwargs):
                original(source, destination, **kwargs)
                folder = kwargs["src_dir_fd"]; names.append(source)
                os.rename(source, "retained-owned.tmp", src_dir_fd=folder, dst_dir_fd=folder)
                descriptor = os.open(source, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=folder)
                with os.fdopen(descriptor, "wb") as stream: stream.write(b"Foreign replacement must survive\n")
            with records._anchored_directory(root, []) as folder, mock.patch.object(records.os, "link", side_effect=replace_after_link):
                with self.assertRaises(ValueError): records._commit_fd(folder, "approved.json", b'{"approved":true}\n')
            self.assertEqual((root / names[0]).read_bytes(), b"Foreign replacement must survive\n")
            self.assertEqual((root / "approved.json").read_bytes(), b'{"approved":true}\n')

    def test_foreign_temporary_bytes_are_never_published_or_deleted(self):
        for replace in (False, True):
            with self.subTest(replace=replace), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary).resolve(); original = records.os.fsync; names = []
                destination = root / "approved.json"
                if replace: destination.write_bytes(b"Existing approved data\n")
                def replace_before_publication(descriptor):
                    original(descriptor)
                    if not names:
                        source = next(name for name in os.listdir(root) if name.startswith(".project-record-") and name.endswith(".tmp"))
                        names.append(source); (root / source).rename(root / "retained-owned.tmp")
                        (root / source).write_bytes(b"Foreign temporary bytes\n")
                with records._anchored_directory(root, []) as folder, mock.patch.object(records.os, "fsync", side_effect=replace_before_publication):
                    with self.assertRaises(ValueError): records._commit_fd(folder, "approved.json", b"New approved bytes\n", replace=replace)
                self.assertEqual((root / names[0]).read_bytes(), b"Foreign temporary bytes\n")
                if replace: self.assertEqual(destination.read_bytes(), b"Existing approved data\n")
                else: self.assertFalse(destination.exists())

    def test_created_descriptor_stays_open_through_failure_cleanup(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve(); original_fsync, original_stat = records.os.fsync, records.os.stat
            created = []; checked_open = []
            def remember_created(descriptor):
                if not created: created.append(descriptor)
                return original_fsync(descriptor)
            def ownership_check(path, *args, **kwargs):
                if isinstance(path, str) and path.startswith(".project-record-"):
                    os.fstat(created[0]); checked_open.append(True)
                return original_stat(path, *args, **kwargs)
            with records._anchored_directory(root, []) as folder, mock.patch.object(records.os, "fsync", side_effect=remember_created), \
                    mock.patch.object(records.os, "stat", side_effect=ownership_check), \
                    mock.patch.object(records.os, "link", side_effect=OSError("Synthetic publication failure")):
                with self.assertRaises(OSError): records._commit_fd(folder, "approved.json", b"Approved bytes\n")
            self.assertGreaterEqual(len(checked_open), 2, "Both pre-publication and cleanup checks must keep the created descriptor reserved")
            with self.assertRaises(OSError): os.fstat(created[0])


@unittest.skipUnless(os.environ.get("SYSTEMX_TEST_REVIEWED_STATE"), "Select a reviewed runtime cache for real native integration")
class ProjectRecordIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reviewed = Path(os.environ["SYSTEMX_TEST_REVIEWED_STATE"])
        cls.core = runtime.TrustedRuntime(cls.reviewed).prepare()
        cls.identity_core = load_file("_native_identity_compat", SOURCE / "identity.py")

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="systemx-native-project-records-")
        self.base = Path(self.temporary.name).resolve(); self.target = self.base / "code"; self.root = self.target / ".SYSTEMX"
        shutil.copytree(self.core, self.root)
        self.controller = control.Controller(self.target, allow_writes=True)
        self.service = records.ProjectRecordService(self.controller, self.base / "private")
        with mock.patch.dict(sys.modules, {"project_memory": self.controller.memory}):
            self.events_core = load_file("_native_human_events_compat", SOURCE / "scripts/human_events.py")

    def tearDown(self): self.temporary.cleanup()

    @contextmanager
    def core_api(self):
        identity = types.SimpleNamespace(identity=self.identity_core, read=self.identity_core.read, lineage=self.identity_core.lineage)
        with mock.patch.dict(sys.modules, {"project_identity": identity}): yield self.events_core

    def tree(self):
        return {str(p.relative_to(self.root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in self.root.rglob("*") if p.is_file()}

    def apply(self, action, payload):
        before = self.tree(); proposal = self.service.preview(action, payload)
        self.assertEqual(self.tree(), before, "Preview changed selected files")
        result = self.service.apply(proposal["previewId"], proposal["expectedRevision"])
        self.assertTrue(result["complete"], result); self.assertFalse(result["partial"])
        return proposal, result["result"]

    def initialize(self):
        proposal, result = self.apply("identity.init", {})
        self.assertEqual(result["record"], proposal["after"]["result"]["identityPlan"]["record"])
        return result

    def open_session(self):
        _, result = self.apply("event-log.clock-in", {"actorLabel": "Synthetic owner", "occurredAt": "2026-11-06T23:59:59Z"})
        return result["record"]

    def test_identity_setup_copy_fork_and_exact_raw_history_interoperate(self):
        result = self.initialize(); self.assertEqual(self.identity_core.read(self.root)["projectId"], result["projectId"])
        file = self.root / records.IDENTITY_PATH
        raw = json.dumps(result["record"], ensure_ascii=False, separators=(",", ":")).encode() + b"\n\n"
        file.write_bytes(raw)
        current = records.identity_summary(self.root)
        plan = records.prepare_identity(self.root)
        self.assertTrue(records.apply_identity_plan(self.controller, plan)["preserved"]); self.assertEqual(file.read_bytes(), raw)
        copied = self.base / "copy/.SYSTEMX"; shutil.copytree(self.root, copied)
        self.assertEqual(self.identity_core.read(copied)["projectId"], current["projectId"])
        _, fork = self.apply("identity.fork", {})
        self.assertNotEqual(fork["projectId"], current["projectId"])
        self.assertEqual((self.root / fork["retainedHistory"]).read_bytes(), raw)
        self.assertEqual(self.identity_core.lineage(self.root, 64), records.identity_lineage(self.root, 64))
        self.assertEqual(stat.S_IMODE((self.root / "state/identity.lock").stat().st_mode), 0o600)
        self.assertFalse((self.root / "SYS_ID/.identity.lock").exists())

    def test_native_and_core_events_exchange_records_hashes_paths_and_revisions(self):
        self.initialize(); opening = self.open_session()
        with self.core_api() as core:
            self.assertEqual(core.validate_record(opening), opening)
            self.assertEqual(core.event_hash(opening), records.event_hash(opening))
            self.assertEqual(core.record_path(opening), records.event_path(opening))
            self.assertEqual(core.source_revision(self.root, "2026-11-06"), records.event_revision(self.root, "2026-11-06"))
            proposal = core.prepare(self.root, "daily-note", {"actorLabel": "Synthetic owner", "note": "Cross-core note 🧪", "occurredAt": "2026-11-07T00:00:00.500000Z", "sessionId": opening["sessionId"], "sessionDate": "2026-11-06"})
            committed = core.apply(self.root, proposal["record"], proposal["expectedRevision"])
        self.assertTrue(committed["created"])
        rows = self.service.inspect("event-log.list", {"date": "2026-11-06"})["result"]["events"]
        self.assertEqual([row["record"]["kind"] for row in rows], ["clock-in", "daily-note"])
        _, closed = self.apply("event-log.clock-out", {"actorLabel": "Synthetic owner", "sessionId": opening["sessionId"], "sessionDate": "2026-11-06", "occurredAt": "2026-11-07T00:00:01Z"})
        self.assertIn("2026/11/06/", closed["path"])
        with self.core_api() as core:
            expected = core.session_status(self.root, "2026-11-06", opening["sessionId"])
            self.assertTrue(core.validate(self.root, "2026-11-06")["valid"])
        actual = self.service.inspect("event-log.session", {"date": "2026-11-06", "sessionId": opening["sessionId"]})["result"]
        for key in ("state", "historical", "canClockOut", "needsReview", "projectId", "currentProjectId"): self.assertEqual(actual[key], expected[key])
        with self.assertRaises(ValueError): self.service.preview("event-log.clock-out", {"actorLabel": "Owner", "sessionId": opening["sessionId"], "sessionDate": "2026-11-06"})

    def test_stale_readonly_conflicting_closures_and_history_after_fork(self):
        self.initialize(); opening = self.open_session()
        pending = self.service.preview("event-log.note", {"actorLabel": "Owner", "note": "Stale", "occurredAt": "2026-11-06T23:59:59Z"})
        self.apply("event-log.note", {"actorLabel": "Owner", "note": "Intervening", "occurredAt": "2026-11-06T23:59:59Z"})
        with self.assertRaises(control.ConflictError): self.service.apply(pending["previewId"], pending["expectedRevision"])
        readonly = records.ProjectRecordService(control.Controller(self.target), self.base / "private")
        with self.assertRaises(control.ReadOnlyError): readonly.apply("0" * 32, "0" * 64)
        with self.core_api() as core:
            first = core.prepare(self.root, "clock-out", {"actorLabel": "Device A", "sessionId": opening["sessionId"], "sessionDate": "2026-11-06", "occurredAt": "2026-11-07T00:00:01Z"})
            second = core.prepare(self.root, "clock-out", {"actorLabel": "Device B", "sessionId": opening["sessionId"], "sessionDate": "2026-11-06", "occurredAt": "2026-11-07T00:00:02Z"})
            core.apply(self.root, first["record"], first["expectedRevision"])
            # Model two independently valid immutable records meeting after a Git merge.
            records._publish(self.root, core.record_path(second["record"]), core.encoded(second["record"]))
        status = self.service.inspect("event-log.session", {"date": "2026-11-06", "sessionId": opening["sessionId"]})["result"]
        self.assertEqual(status["state"], "conflict"); self.assertFalse(status["canClockOut"])
        self.assertFalse(self.service.inspect("event-log.validate", {"date": "2026-11-06"})["result"]["valid"])
        with self.controller.memory.coordination_lock(self.root):
            reused = records._apply_event(self.controller, first["record"], first["expectedRevision"])
        self.assertTrue(reused["reused"]); self.assertTrue(reused["needsReview"])
        self.assertTrue(reused["issues"]); self.assertTrue(reused["warnings"])
        followup = self.service.preview("event-log.note", {"actorLabel": "Owner", "note": "Retain competing claims for review", "occurredAt": "2026-11-06T23:59:59Z"})
        saved = self.service.apply(followup["previewId"], followup["expectedRevision"])
        self.assertTrue(saved["complete"]); self.assertTrue(saved["result"]["needsReview"]); self.assertTrue(saved["warnings"])
        self.apply("identity.fork", {})
        history = self.service.inspect("event-log.list", {"date": "2026-11-06"})["result"]
        self.assertEqual({row["classification"] for row in history["events"]}, {"historical"})
        self.assertEqual(history["unknownProjectIds"], [])
        with self.assertRaises(ValueError): self.service.preview("event-log.note", {"actorLabel": "Owner", "note": "Cannot attach inherited session", "sessionId": opening["sessionId"], "sessionDate": "2026-11-06"})
        self.apply("event-log.clock-in", {"actorLabel": "New project owner", "occurredAt": "2026-11-06T23:59:59Z"})

    def test_immutable_retry_tamper_and_nested_identity_swap_preserve_foreign_bytes(self):
        self.initialize(); opening = self.open_session(); path = self.root / records.event_path(opening); raw = path.read_bytes()
        with self.controller.memory.coordination_lock(self.root):
            reused = records._apply_event(self.controller, opening, "0" * 64)
        self.assertTrue(reused["reused"]); self.assertEqual(path.read_bytes(), raw)
        damaged = copy.deepcopy(opening); damaged["note"] = "Changed without recomputing its hash"; path.write_bytes(records._pretty(damaged))
        with self.assertRaises(ValueError): self.service.inspect("event-log.list", {"date": "2026-11-06"})
        path.write_bytes(raw)
        proposal, _ = records._proposal(self.controller, "identity.fork", {})
        original = records._read_fd; replaced = []; foreign = records.prepare_identity(self.base / "new/.SYSTEMX")["record"]
        foreign_raw = records._pretty(foreign, sorted_keys=True)
        def swap(folder, name, maximum):
            value = original(folder, name, maximum)
            if name == "PROJECT.systemx-id" and not replaced:
                replaced.append(True); (self.root / "SYS_ID").rename(self.root / "SYS_ID-retained")
                (self.root / "SYS_ID").mkdir(); (self.root / records.IDENTITY_PATH).write_bytes(foreign_raw)
            return value
        with self.controller.memory.coordination_lock(self.root), mock.patch.object(records, "_read_fd", side_effect=swap):
            with self.assertRaises(control.ConflictError): records._fork(self.controller, proposal)
        self.assertEqual((self.root / records.IDENTITY_PATH).read_bytes(), foreign_raw)
        self.assertFalse((self.root / "SYS_ID/history").exists())

    def test_large_unicode_pages_and_session_status_stay_bounded(self):
        self.initialize(); opening = self.open_session()
        with self.controller.memory.coordination_lock(self.root):
            for index in range(27):
                proposal = records.prepare_event(self.root, "daily-note", {"actorLabel": "Owner", "note": "🧪" * 8000,
                    "sessionId": opening["sessionId"], "sessionDate": "2026-11-06", "occurredAt": "2026-11-07T00:00:01Z"})
                records._apply_event(self.controller, proposal["record"], proposal["expectedRevision"])
        listed = self.service.inspect("event-log.list", {"date": "2026-11-06"})["result"]
        self.assertEqual(listed["total"], 28); self.assertEqual(len(listed["events"]), 25); self.assertEqual(listed["nextOffset"], 25)
        status = self.service.inspect("event-log.session", {"date": "2026-11-06", "sessionId": opening["sessionId"]})["result"]
        self.assertEqual(status["state"], "open"); self.assertEqual(status["eventCount"], 28)
        self.assertLess(len(json.dumps(status).encode()), 100000)

    def test_unknown_projects_require_review_and_verified_ancestry_is_bounded(self):
        self.initialize(); opening = self.open_session()
        unknown = copy.deepcopy(opening); unknown.update(projectId="d" * 48, eventId="e" * 48, sessionId="f" * 48)
        unknown["sha256"] = records.event_hash(unknown)
        records._publish(self.root, records.event_path(unknown), records._pretty(unknown))
        listed = self.service.inspect("event-log.list", {"date": "2026-11-06"})["result"]
        self.assertTrue(listed["needsReview"]); self.assertEqual(listed["unknownProjectIds"], ["d" * 48])
        status = self.service.inspect("event-log.session", {"date": "2026-11-06", "sessionId": unknown["sessionId"]})["result"]
        self.assertEqual(status["state"], "conflict"); self.assertFalse(status["canClockOut"])
        proposal = self.service.preview("event-log.clock-in", {"actorLabel": "Owner", "occurredAt": "2026-11-06T23:59:59Z"})
        self.assertTrue(proposal["after"]["result"]["needsReview"])
        with self.core_api() as core:
            self.assertFalse(core.validate(self.root, "2026-11-06")["valid"])
            self.assertEqual(core.list_events(self.root, "2026-11-06")["unknownProjectIds"], listed["unknownProjectIds"])
        # A synthetic 65-record chain is valid at the identity engine's public
        # 128 bound, but activity provenance intentionally has a 64-record cap.
        previous = None; previous_raw = None
        for index in range(65):
            record = {"schemaVersion": 1, "kind": records.IDENTITY_KIND, "projectId": format(index + 1, "048x"),
                "createdAt": "2026-11-06T00:00:00Z", "parentProjectId": previous["projectId"] if previous else None,
                "parentSha256": hashlib.sha256(previous_raw).hexdigest() if previous_raw else None}
            if previous_raw:
                path = self.root / ("SYS_ID/history/" + record["parentSha256"] + ".systemx-id")
                path.parent.mkdir(exist_ok=True); path.write_bytes(previous_raw)
            previous, previous_raw = record, records._pretty(record, sorted_keys=True)
        (self.root / records.IDENTITY_PATH).write_bytes(previous_raw)
        self.assertEqual(len(self.identity_core.lineage(self.root)["records"]), 65)
        with self.assertRaises(ValueError): self.service.inspect("identity.validate", {})
        with self.assertRaises(ValueError): records.identity_lineage(self.root, 64)
        with self.core_api() as core, self.assertRaises(ValueError): core.source_revision(self.root, "2026-11-06")
        with self.assertRaises(ValueError): self.service.inspect("event-log.list", {"date": "2026-11-06"})

    def test_concrete_preview_digest_and_caller_alias_cannot_change_the_committed_id(self):
        first = self.service.preview("identity.init", {}); second = self.service.preview("identity.init", {})
        original_id = first["after"]["result"]["identityPlan"]["record"]["projectId"]
        self.assertNotEqual(first["expectedRevision"], second["expectedRevision"])
        tampered = copy.deepcopy(self.service._previews[first["previewId"]]["proposal"])
        tampered["identityPlan"]["record"]["projectId"] = "a" * 48
        request = {"mode": "apply", "action": "identity.init", "payload": {}, "proposal": tampered,
            "revision": first["expectedRevision"], "target": str(self.target), "project": None,
            "remainingSeconds": 60, "sentAt": time.time()}
        with self.assertRaises(control.ConflictError): records._worker(json.dumps(request).encode())
        self.assertFalse((self.root / records.IDENTITY_PATH).exists())
        first["after"]["result"]["identityPlan"]["record"]["projectId"] = "b" * 48
        saved = self.service.apply(first["previewId"], first["expectedRevision"])
        self.assertEqual(saved["result"]["projectId"], original_id)

    def test_explicit_identity_validation_detects_a_tampered_grandparent(self):
        first = self.initialize(); self.apply("identity.fork", {}); self.apply("identity.fork", {})
        ancestor = self.root / ("SYS_ID/history/" + first["sha256"] + ".systemx-id")
        ancestor.write_bytes(b"Unresolved retained history\n")
        self.assertTrue(records.identity_summary(self.root)["initialized"], "Fast summary reads only immediate provenance")
        with self.assertRaises(ValueError): self.service.inspect("identity.validate", {})
        with self.assertRaises(ValueError): self.service.preview("identity.fork", {})
        with self.assertRaises(ValueError): self.service.preview("event-log.clock-in", {"actorLabel": "Owner"})

    def test_published_identity_with_lost_readback_returns_unknown_partial(self):
        preview = self.service.preview("identity.init", {})
        item = self.service._previews[preview["previewId"]]
        request = {"mode": "apply", "action": "identity.init", "payload": {}, "proposal": item["proposal"],
            "revision": item["revision"], "target": str(self.target), "project": None,
            "remainingSeconds": 60, "sentAt": time.time()}
        original_commit, original_summary = records._commit_fd, records.identity_summary
        committed = []
        def commit(*args, **kwargs):
            result = original_commit(*args, **kwargs)
            if args[1] == "PROJECT.systemx-id": committed.append(True)
            return result
        def readback(root):
            if committed: raise control.ConflictError("Synthetic post-publication readback loss")
            return original_summary(root)
        with mock.patch.object(records, "_commit_fd", side_effect=commit), mock.patch.object(records, "identity_summary", side_effect=readback):
            result = records._worker(json.dumps(request).encode())
        self.assertIsNone(result["applied"]); self.assertFalse(result["complete"])
        self.assertTrue(result["partial"]); self.assertTrue(result["warnings"])
        self.assertEqual(original_summary(self.root)["record"], item["proposal"]["identityPlan"]["record"])

    def _replace_during_event_publication(self, replace_root):
        self.initialize(); opening = self.open_session()
        proposal = records.prepare_event(self.root, "clock-out", {"actorLabel": "Owner", "sessionId": opening["sessionId"], "sessionDate": "2026-11-06", "occurredAt": "2026-11-07T00:00:00Z"})
        original = records._anchored_directory; changed = []; marker = None
        @contextmanager
        def race(root, parts, **kwargs):
            nonlocal marker
            if parts and parts[0] == "EVENT_LOG" and not changed:
                changed.append(True)
                selected = self.root if replace_root else self.root / "EVENT_LOG/2026/11/06"
                retained = self.base / ("retained-root" if replace_root else "retained-day")
                selected.rename(retained); shutil.copytree(retained, selected)
                marker = selected / "unrelated-user-file.txt"; marker.write_text("Retain replacement bytes\n")
            with original(root, parts, **kwargs) as descriptor: yield descriptor
        with mock.patch.object(records, "_anchored_directory", side_effect=race):
            with self.assertRaises(control.ConflictError): records._apply_event(self.controller, proposal["record"], proposal["expectedRevision"])
        self.assertEqual(marker.read_text(), "Retain replacement bytes\n")
        self.assertFalse((self.root / records.event_path(proposal["record"])).exists())
        self.assertEqual((self.root / records.event_path(opening)).read_bytes(), records._pretty(opening))

    def test_replaced_day_directory_is_not_written_after_source_cas(self):
        self._replace_during_event_publication(False)

    def test_replaced_scope_root_is_not_written_after_source_cas(self):
        self._replace_during_event_publication(True)


if __name__ == "__main__": unittest.main()
