"""Guarded first-run setup, in disposable folders and an optional pinned cache."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

PLUGIN = Path(__file__).resolve().parents[1]
# Only this reviewed plugin's source is an import root; never a target project.
sys.path.insert(0, str(PLUGIN))
import control
import creation
import project_records
import runtime
import settings


class CreationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="systemx-guarded-creation-")
        self.base = Path(self.temporary.name).resolve()
        self.target = self.base / "project"
        self.target.mkdir()
        self.service = creation.CreationService(self.base / "private")

    def tearDown(self):
        self.temporary.cleanup()

    def test_only_empty_typed_payload_and_fixed_request(self):
        with mock.patch.object(self.service, "_run_guarded", return_value={"test": True}) as run:
            self.assertEqual(self.service.apply(self.target, {}, "a" * 64, True), {"test": True})
        request = run.call_args.args[0]
        self.assertEqual(request["sourceVersion"], runtime.VERSION)
        self.assertEqual(request["archiveSha256"], runtime.ARCHIVE_SHA256)
        self.assertNotIn("argv", request)
        self.assertEqual(len(request["identityPlan"]["record"]["projectId"]), 48)
        for payload, revision, new in (({"source": "/arbitrary"}, "a" * 64, True),
                                      ({}, "invalid", True), ({}, "a" * 64, 1)):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                self.service.apply(self.target, payload, revision, new)

    def test_worker_rejects_raw_argv_and_wrong_source_before_fetch(self):
        with mock.patch.object(runtime.TrustedRuntime, "prepare", side_effect=AssertionError("invalid worker fetched source")):
            with self.assertRaises(ValueError):
                creation._guarded_worker(json.dumps({"argv": ["sh", "-c", "forbidden"]}).encode())
            value = {"target": str(self.target), "stateDir": str(self.base / "private"),
                     "expectedRevision": "a" * 64, "expectedNew": True, "sourceVersion": "main",
                     "archiveSha256": runtime.ARCHIVE_SHA256, "sentAt": 0,
                     "identityPlan": project_records.prepare_identity(self.target / ".SYSTEMX")}
            with self.assertRaises(ValueError):
                creation._guarded_worker(json.dumps(value).encode())

    def test_timeout_and_malformed_response_never_claim_no_writes(self):
        request = {"target": str(self.target)}
        with mock.patch.object(creation.subprocess, "run", side_effect=subprocess.TimeoutExpired("worker", 45)):
            result = self.service._run_guarded(request)
        self.assertIsNone(result["applied"])
        self.assertTrue(result["partial"])
        self.assertFalse(result["complete"])
        def malformed(*args, **kwargs):
            kwargs["stdout"].write(b'{"applied":true}')
            return subprocess.CompletedProcess(args[0], 0)
        with mock.patch.object(creation.subprocess, "run", side_effect=malformed):
            result = self.service._run_guarded(request)
        self.assertIsNone(result["applied"])

    def test_worker_conflict_propagates_without_partial_success(self):
        def conflict(*args, **kwargs):
            kwargs["stderr"].write(b"Selected records changed under the native lock")
            return subprocess.CompletedProcess(args[0], 3)
        with mock.patch.object(creation.subprocess, "run", side_effect=conflict):
            with self.assertRaises(control.ConflictError):
                self.service._run_guarded({"target": str(self.target)})

    def test_new_setup_revision_normalizes_only_exact_native_lock_scaffold(self):
        checker = settings.SettingsService(None, self.base / "private")
        expected = checker._project_revision(self.target)
        private = self.target / ".SYSTEMX/.systemx"
        private.mkdir(parents=True)
        (private / "update.lock").write_text('{"pid":1}')
        self.assertEqual(checker._project_revision(self.target, missing_scaffold=True), expected)
        self.assertNotEqual(checker._project_revision(self.target), expected)
        (private / "custom.json").write_text('{"keep":true}')
        self.assertNotEqual(checker._project_revision(self.target, missing_scaffold=True), expected)

    def test_creation_carries_exact_reviewed_identity_and_refuses_malformed_plan_before_worker(self):
        records = self.target / ".SYSTEMX"
        plan = project_records.prepare_identity(records)
        with mock.patch.object(self.service, "_run_guarded", side_effect=lambda request: request):
            request = self.service.apply(self.target, {}, "a" * 64, True, identity_plan=plan)
        self.assertEqual(request["identityPlan"], plan)
        plan["record"]["projectId"] = "f" * 48
        self.assertNotEqual(request["identityPlan"]["record"]["projectId"], plan["record"]["projectId"])
        invalid = project_records.prepare_identity(records)
        invalid["record"]["schemaVersion"] = True
        with mock.patch.object(self.service, "_run_guarded", side_effect=AssertionError("malformed identity reached worker")):
            with self.assertRaises(ValueError):
                self.service.apply(self.target, {}, "a" * 64, True, identity_plan=invalid)
        self.assertFalse(records.exists())


@unittest.skipUnless(os.environ.get("SYSTEMX_TEST_REVIEWED_STATE"), "External reviewed runtime fixture not selected")
class ReviewedCreationIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.state = Path(os.environ["SYSTEMX_TEST_REVIEWED_STATE"])
        cls.core = runtime.TrustedRuntime(cls.state).prepare()

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="systemx-reviewed-creation-")
        self.base = Path(self.temporary.name).resolve()
        self.target = self.base / "project"
        self.target.mkdir()
        self.service = creation.CreationService(self.state)
        self.checker = settings.SettingsService(None, self.state)

    def tearDown(self):
        self.temporary.cleanup()

    def apply(self, new):
        return self.service.apply(self.target, {}, self.checker._project_revision(self.target), new)

    def test_real_new_setup_works_under_one_lock_and_stays_local(self):
        plan = project_records.prepare_identity(self.target / ".SYSTEMX")
        result = self.service.apply(self.target, {}, self.checker._project_revision(self.target), True, identity_plan=plan)
        self.assertTrue(result["complete"], result)
        self.assertTrue(result["applied"])
        self.assertEqual(result["installation"]["action"], "first-run")
        self.assertFalse(result["executedProvider"])
        records = self.target / ".SYSTEMX"
        self.assertTrue((records / "INSTALLATION.json").is_file())
        self.assertFalse((records / ".systemx/update.lock").exists())
        self.assertEqual(json.loads((records / "WORK/TASKS.json").read_text())["tasks"], [])
        self.assertNotIn("Reviewed project intake", (records / "GLOBAL/CONTEXT.md").read_text())
        self.assertTrue(result["identity"]["created"])
        identity = json.loads((records / project_records.IDENTITY_PATH).read_text())
        self.assertEqual(identity, plan["record"])
        self.assertEqual(result["identity"]["projectId"], plan["record"]["projectId"])
        self.assertFalse((records / "HUMAN").exists())

    def test_real_unmanaged_adoption_and_managed_reopen_preserve_custom_files(self):
        records = self.target / ".SYSTEMX"
        shutil.copytree(self.core, records)
        custom = records / "MY-CUSTOM/private.txt"
        custom.parent.mkdir()
        custom.write_text("Keep custom directory and data\n")
        context = records / "GLOBAL/CONTEXT.md"
        context.write_text("Reviewed existing project facts\n")
        result = self.apply(False)
        self.assertTrue(result["complete"], result)
        identity_path = records / project_records.IDENTITY_PATH
        # An existing valid record, including its original formatting, is not
        # rewritten during later setup/adoption.
        identity_path.write_text(json.dumps(json.loads(identity_path.read_text()), ensure_ascii=False) + "\n\n")
        identity_before = identity_path.read_bytes()
        (records / "project.json").write_text('{"custom":"settings"}\n')
        second = self.apply(False)
        self.assertTrue(second["complete"], second)
        self.assertEqual(custom.read_text(), "Keep custom directory and data\n")
        self.assertEqual(context.read_text(), "Reviewed existing project facts\n")
        self.assertEqual((records / "project.json").read_text(), '{"custom":"settings"}\n')
        self.assertEqual(identity_path.read_bytes(), identity_before)
        self.assertTrue(second["identity"]["preserved"])

    def test_real_under_lock_revision_refuses_concurrent_existing_context(self):
        records = self.target / ".SYSTEMX"
        shutil.copytree(self.core, records)
        expected = self.checker._project_revision(self.target)
        original = self.service._run_guarded
        def concurrent(request):
            (records / "GLOBAL/CONTEXT.md").write_text("Changed after parent check\n")
            return original(request)
        with mock.patch.object(self.service, "_run_guarded", side_effect=concurrent):
            with self.assertRaises(control.ConflictError):
                self.service.apply(self.target, {}, expected, False)
        self.assertFalse((records / "INSTALLATION.json").exists())
        self.assertFalse((records / ".systemx/operations").exists())
        self.assertEqual((records / "GLOBAL/CONTEXT.md").read_text(), "Changed after parent check\n")

    def test_real_under_lock_new_scope_rejects_new_custom_content(self):
        expected = self.checker._project_revision(self.target)
        original = self.service._run_guarded
        def concurrent(request):
            custom = self.target / ".SYSTEMX/CUSTOM"
            custom.mkdir(parents=True)
            (custom / "keep.txt").write_text("Created concurrently\n")
            return original(request)
        with mock.patch.object(self.service, "_run_guarded", side_effect=concurrent):
            with self.assertRaises(control.ConflictError):
                self.service.apply(self.target, {}, expected, True)
        self.assertFalse((self.target / ".SYSTEMX/INSTALLATION.json").exists())
        self.assertEqual((self.target / ".SYSTEMX/CUSTOM/keep.txt").read_text(), "Created concurrently\n")

    def test_real_unmanaged_newer_or_invalid_version_fails_without_adoption(self):
        records = self.target / ".SYSTEMX"
        records.mkdir()
        for version in ("99.0.0", "invalid-version"):
            with self.subTest(version=version):
                (records / "VERSION").write_text(version + "\n")
                result = self.apply(False)
                self.assertFalse(result["complete"])
                self.assertIsNone(result["applied"])
                self.assertFalse((records / "INSTALLATION.json").exists())
                self.assertFalse((records / ".systemx/operations").exists())
                self.assertEqual((records / "VERSION").read_text(), version + "\n")

    def test_real_identity_changed_under_lock_is_refused_before_installation(self):
        records = self.target / ".SYSTEMX"
        shutil.copytree(self.core, records)
        plan = project_records.prepare_identity(records)
        competing = project_records.prepare_identity(records)["record"]
        expected = self.checker._project_revision(self.target)
        original = self.service._run_guarded
        def race(request):
            path = records / project_records.IDENTITY_PATH
            path.parent.mkdir()
            path.write_text(json.dumps(competing) + "\n")
            return original(request)
        with mock.patch.object(self.service, "_run_guarded", side_effect=race):
            with self.assertRaises(control.ConflictError):
                self.service.apply(self.target, {}, expected, False, identity_plan=plan)
        self.assertEqual(json.loads((records / project_records.IDENTITY_PATH).read_text()), competing)
        self.assertFalse((records / "INSTALLATION.json").exists())
        self.assertFalse((records / ".systemx/operations").exists())

    def test_real_identity_phase_failure_retains_completed_install_receipt(self):
        plan = project_records.prepare_identity(self.target / ".SYSTEMX")
        expected = self.checker._project_revision(self.target)
        with mock.patch.object(self.service, "_run_guarded", side_effect=lambda request: request):
            request = self.service.apply(self.target, {}, expected, True, identity_plan=plan)
        with mock.patch.object(project_records, "apply_identity_plan", side_effect=OSError("Simulated identity write failure")):
            result = creation._guarded_worker(json.dumps(request).encode())
        self.assertTrue(result["applied"])
        self.assertTrue(result["partial"])
        self.assertFalse(result["complete"])
        self.assertEqual(result["installation"]["action"], "first-run")
        self.assertEqual(result["identityPlan"], plan)
        self.assertTrue((self.target / ".SYSTEMX/INSTALLATION.json").is_file())
        self.assertFalse((self.target / ".SYSTEMX" / project_records.IDENTITY_PATH).exists())


if __name__ == "__main__":
    unittest.main()
