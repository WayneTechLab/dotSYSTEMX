"""Preservation, revision and recovery tests in disposable project scopes."""
import hashlib
from contextlib import contextmanager
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import types
import time
import unittest
from unittest import mock

PLUGIN = Path(__file__).resolve().parents[1]
SOURCE = PLUGIN.parents[1]


def load(name):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, PLUGIN / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


control, runtime = load("control"), load("runtime")
project_records = load("project_records")
lifecycle = load("lifecycle")


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="systemx-lifecycle-")
        self.base = Path(self.temporary.name).resolve()
        self.target = self.base / "project"
        self.outer = self.target / ".SYSTEMX"
        self.outer.mkdir(parents=True)
        self.old = "1.10.0-beta.1"
        self.defaults = self.outer / ".systemx/releases" / self.old
        self.defaults.mkdir(parents=True)
        for name in {*control.CORE_FILES, *control.HELPER_HASHES, "AGENTS/agent.0/MEMORY.md"}:
            for root in (self.outer, self.defaults):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(SOURCE / name, path)
        for root in (self.outer, self.defaults):
            (root / "VERSION").write_text(self.old + "\n")
        self.state = {"schemaVersion": 2, "profile": "project", "repository": lifecycle.REPOSITORY,
                      "activeVersion": self.old, "pinnedVersion": self.old, "autoUpdate": "on-start",
                      "installedAt": "2026-01-01T00:00:00Z", "updatedAt": "2026-01-01T00:00:00Z",
                      "releases": {self.old: "a" * 64}, "archiveDigests": {self.old: None}}
        self.write_state(self.state)
        self.core = self.base / "reviewed" / ".SYSTEMX"
        self.core.mkdir(parents=True)
        self.files = {name: (SOURCE / name).read_bytes() for name in control.HELPER_HASHES}
        self.files.update({"VERSION": (runtime.VERSION + "\n").encode(),
                           "README.md": b"Reviewed new stock readme\n", "new-stock.txt": b"New stock file\n"})
        for name in lifecycle.BOOTSTRAP:
            self.files.setdefault(name, b"Reviewed stock bootstrap\n")
        self.files[lifecycle.MANIFEST] = (json.dumps({"schemaVersion": 2, "version": runtime.VERSION,
            "files": {name: hashlib.sha256(data).hexdigest() for name, data in self.files.items()}}) + "\n").encode()
        for name, data in self.files.items():
            path = self.core / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        (self.outer / "manager.py").write_bytes(b"Old stock manager\n")
        (self.outer / "README.md").write_text("User custom readme\n")
        (self.outer / "project.json").write_text('{"user":"settings"}\n')
        (self.outer / "CUSTOM" / "private").mkdir(parents=True)
        (self.outer / "CUSTOM/private/data.txt").write_text("Retain this custom file\n")
        self.controller = control.Controller(self.target, allow_writes=True)
        self.service = lifecycle.LifecycleService(self.controller, self.base / "private")
        self.prepare = mock.patch.object(self.service.runtime, "prepare", return_value=self.core).start()
        self.runtime_run = mock.patch.object(self.service.runtime, "run", side_effect=self.command).start()
        self.guarded_run = mock.patch.object(self.service, "_run_guarded", side_effect=self.guarded).start()
        self.addCleanup(mock.patch.stopall)
        self.commands = []
        self.bootstrap_conflicts = []
        self.fail_update = False

    def guarded(self, item):
        # Unit fixture emulates the native manager API, including an exclusive
        # outer update lock. Real integrations below execute the isolated worker.
        holder = types.SimpleNamespace()

        @contextmanager
        def update_lock(target):
            path = target / ".SYSTEMX/.systemx/update.lock"
            path.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.close(fd)
            try:
                yield {"path": path}
            finally:
                path.unlink()

        def refresh(target, *, source, apply=False):
            if not apply:
                return json.loads(self.command(["bootstrap-refresh", "--target", str(target), "--source", source]))
            with holder.update_lock(target):
                return json.loads(self.command(["bootstrap-refresh", "--target", str(target), "--source", source, "--apply"]))

        def policy(target, *, pin, auto_update=None):
            with holder.update_lock(target):
                command = ["policy", "--target", str(target), "--pin", pin]
                if auto_update is not None:
                    command += ["--auto", auto_update]
                return json.loads(self.command(command))

        def update(target, *, source):
            with holder.update_lock(target):
                return json.loads(self.command(["update", "--target", str(target), "--source", source]))

        holder.update_lock = update_lock
        holder.bootstrap_refresh = refresh
        holder.set_policy = policy
        holder.update = update
        return self.service._transaction(item["previewId"], item["revision"], item["deadline"], holder, item["identityPlan"])

    def tearDown(self):
        self.temporary.cleanup()

    def write_state(self, state):
        (self.outer / "INSTALLATION.json").write_text(json.dumps(state) + "\n")

    def command(self, argv, *, project_commands=False):
        self.assertFalse(project_commands)
        self.commands.append(list(argv))
        if argv[0] == "bootstrap-refresh":
            result = {"action": "bootstrap-refresh", "add": [], "replace": ["manager.py"],
                      "conflicts": self.bootstrap_conflicts, "applied": "--apply" in argv}
            if "--apply" in argv:
                (self.outer / "manager.py").write_bytes(self.files["manager.py"])
        elif argv[0] == "policy":
            state = json.loads((self.outer / "INSTALLATION.json").read_text())
            pin = argv[argv.index("--pin") + 1]
            state["pinnedVersion"] = state["activeVersion"] if pin == "current" else None
            if pin == "current":
                state["autoUpdate"] = "manual"
            if "--auto" in argv:
                state["autoUpdate"] = argv[argv.index("--auto") + 1]
            self.write_state(state)
            result = state
        elif argv[0] == "update":
            if self.fail_update:
                raise ValueError("Simulated interrupted update")
            defaults = self.outer / ".systemx/releases" / runtime.VERSION
            for relative, data in self.files.items():
                for path in (defaults / relative, self.outer / relative):
                    path.parent.mkdir(parents=True, exist_ok=True)
                    if not path.exists():
                        path.write_bytes(data)
            state = json.loads((self.outer / "INSTALLATION.json").read_text())
            state["activeVersion"] = runtime.VERSION
            state["releases"][runtime.VERSION] = "b" * 64
            state["archiveDigests"][runtime.VERSION] = None
            self.write_state(state)
            result = {"applied": True, "version": runtime.VERSION}
        else:
            self.fail("Unexpected command: " + str(argv))
        return json.dumps(result)

    def test_unbound_and_status_never_download_or_create_state(self):
        unbound = lifecycle.LifecycleService(None, self.base / "not-created", allow_writes=True)
        with mock.patch.object(unbound.runtime, "prepare", side_effect=AssertionError("unexpected download")):
            status = unbound.status()
        self.assertFalse(status["canUpdate"])
        self.assertIsNone(status["scope"])
        self.assertFalse((self.base / "not-created").exists())
        status = self.service.status()
        self.assertTrue(status["canUpdate"])
        self.assertTrue(status["updateAvailable"])
        self.assertFalse(status["downloadOnRead"])
        self.prepare.assert_not_called()
        self.runtime_run.assert_not_called()

    def test_preview_exact_source_and_no_project_writes(self):
        before = (self.outer / "INSTALLATION.json").read_bytes()
        p = self.service.preview({})
        self.assertTrue(p["canApply"])
        self.assertEqual(p["after"]["source"]["archiveSha256"], runtime.ARCHIVE_SHA256)
        self.assertIn("README.md", p["after"]["preserve"])
        self.assertIn("new-stock.txt", p["after"]["add"])
        self.assertEqual(p["after"]["replace"], ["manager.py"])
        self.assertEqual(p["after"]["delete"], [])
        self.assertFalse(Path(p["after"]["externalBackup"]).exists())
        self.assertEqual(before, (self.outer / "INSTALLATION.json").read_bytes())
        self.assertFalse((self.outer / "new-stock.txt").exists())
        self.assertNotIn("--apply", self.commands[0])
        self.assertEqual(p["after"]["identity"]["expectedSha256"], "absent")
        self.assertEqual(len(p["after"]["identity"]["record"]["projectId"]), 48)
        self.assertFalse((self.outer / project_records.IDENTITY_PATH).exists())

    def test_apply_preserves_custom_data_and_policy_and_verifies_backup(self):
        keep = {relative: (self.outer / relative).read_bytes() for relative in
                ("README.md", "project.json", "CUSTOM/private/data.txt", *control.CORE_FILES)}
        state_before = (self.outer / "INSTALLATION.json").read_bytes()
        bootstrap_before = (self.outer / "manager.py").read_bytes()
        p = self.service.preview({})
        result = self.service.apply(p["previewId"], p["expectedRevision"])
        self.assertTrue(result["complete"])
        self.assertEqual(result["deletedPaths"], [])
        self.assertTrue(result["preservedCustomizations"])
        for relative, raw in keep.items():
            self.assertEqual((self.outer / relative).read_bytes(), raw)
        self.assertEqual((self.outer / "new-stock.txt").read_bytes(), b"New stock file\n")
        self.assertEqual((self.outer / "manager.py").read_bytes(), self.files["manager.py"])
        backup = Path(result["externalBackup"])
        self.assertEqual((backup / "INSTALLATION.json").read_bytes(), state_before)
        self.assertEqual((backup / "manager.py").read_bytes(), bootstrap_before)
        self.assertEqual((backup.stat().st_mode & 0o777), 0o700)
        receipt = json.loads((backup / "backup-receipt.json").read_text())
        self.assertEqual(receipt["files"], result["backupInventory"])
        current = json.loads((self.outer / "INSTALLATION.json").read_text())
        self.assertEqual(current["activeVersion"], runtime.VERSION)
        self.assertEqual(current["pinnedVersion"], runtime.VERSION)
        self.assertEqual(current["autoUpdate"], "on-start")
        self.assertEqual(self.commands[-1][-4:], ["--pin", "current", "--auto", "on-start"])
        self.assertEqual(result["identity"]["projectId"], p["after"]["identity"]["record"]["projectId"])
        with self.assertRaises(control.ConflictError):
            self.service.apply(p["previewId"], p["expectedRevision"])

    def test_concurrent_record_or_managed_path_change_rejects_before_writes(self):
        p = self.service.preview({})
        (self.outer / "README.md").write_text("Concurrent custom facts\n")
        with self.assertRaises(control.ConflictError):
            self.service.apply(p["previewId"], p["expectedRevision"])
        self.assertFalse(Path(p["after"]["externalBackup"]).exists())
        self.assertFalse(any("--apply" in command for command in self.commands))

    def test_conflicting_custom_bootstrap_cannot_apply(self):
        self.bootstrap_conflicts = ["Customized or unrecognized bootstrap file; preserve and review: manager.py"]
        before = (self.outer / "manager.py").read_bytes()
        p = self.service.preview({})
        self.assertFalse(p["canApply"])
        with self.assertRaises(ValueError):
            self.service.apply(p["previewId"], p["expectedRevision"])
        self.assertEqual((self.outer / "manager.py").read_bytes(), before)

    def test_readonly_expiry_and_unknown_fields_fail_closed(self):
        p = self.service.preview({})
        self.service.allow_writes = False
        with self.assertRaises(control.ReadOnlyError):
            self.service.apply(p["previewId"], p["expectedRevision"])
        self.service.allow_writes = True
        self.service._previews[p["previewId"]]["deadline"] = 0
        with self.assertRaises(control.ConflictError):
            self.service.apply(p["previewId"], p["expectedRevision"])
        for payload in ({"version": "main"}, {"source": "/tmp/anything"}, []):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                self.service.preview(payload)

    def test_newer_development_installation_is_never_downgraded(self):
        self.state["activeVersion"] = "1.12.0-beta.1"
        self.state["pinnedVersion"] = "1.12.0-beta.1"
        self.write_state(self.state)
        # A changed installation invalidates an existing bound controller, so
        # use a minimal identity witness for this status-only version test.
        with mock.patch.object(self.controller, "_identity"):
            status = self.service.status()
            self.assertFalse(status["canUpdate"])
            self.assertIn("newer", status["reason"])
            with self.assertRaisesRegex(ValueError, "newer"):
                self.service.preview({})
        self.prepare.assert_not_called()

    def test_fork_settings_read_remains_available_without_selecting_canonical_defaults(self):
        self.state["repository"] = "Example/approved-fork"
        self.write_state(self.state)
        with mock.patch.object(self.controller, "_identity"):
            status = self.service.status()
            self.assertEqual(status["installationRepository"], "Example/approved-fork")
            self.assertFalse(status["canUpdate"])
            self.assertFalse(status["updateAvailable"])
            self.assertIn("another repository", status["reason"])
            with self.assertRaisesRegex(ValueError, "another repository"):
                self.service.preview({})
        self.prepare.assert_not_called()

    def test_symlink_affected_paths_and_backup_parent_are_refused(self):
        path = self.outer / "new-stock.txt"
        outside = self.base / "outside.txt"
        outside.write_text("Do not write here\n")
        path.symlink_to(outside)
        with self.assertRaises(ValueError):
            self.service.preview({})
        path.unlink()
        self.service.state_dir.symlink_to(self.base / "reviewed", target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "backup"):
            self.service.preview({})
        self.assertEqual(outside.read_text(), "Do not write here\n")

    def test_partial_update_reports_durable_recovery_and_completed_steps(self):
        p = self.service.preview({})
        self.fail_update = True
        result = self.service.apply(p["previewId"], p["expectedRevision"])
        self.assertFalse(result["complete"])
        self.assertTrue(result["partial"])
        self.assertTrue(result["applied"])
        self.assertEqual(len(result["results"]), 2)
        self.assertTrue((Path(result["externalBackup"]) / "INSTALLATION.json").is_file())
        self.assertIn("Simulated interrupted update", result["warnings"][0])

    def test_first_stage_failure_and_worker_response_loss_report_unknown_writes(self):
        p = self.service.preview({})
        original = self.command
        def first_stage_failure(argv, **kwargs):
            if argv[0] == "bootstrap-refresh" and "--apply" in argv:
                (self.outer / "manager.py").write_bytes(b"Simulated partial bootstrap bytes\n")
                raise ValueError("First stage failed after writing")
            return original(argv, **kwargs)
        self.command = first_stage_failure
        result = self.service.apply(p["previewId"], p["expectedRevision"])
        self.assertIsNone(result["applied"])
        self.assertTrue(result["partial"])
        self.assertTrue(Path(result["externalBackup"]).is_dir())
        # Exercise the actual parent transport, bypassing the unit fixture worker.
        item = {"previewId": "f" * 32, "revision": "a" * 64,
                "deadline": time.monotonic() + 60, "backup": self.base / "expected-backup",
                "identityPlan": project_records.prepare_identity(self.outer)}
        for failure in (subprocess.TimeoutExpired("worker", 45), None):
            with self.subTest(failure=failure), mock.patch.object(lifecycle.subprocess, "run",
                    side_effect=failure, return_value=types.SimpleNamespace(returncode=2)):
                response = lifecycle.LifecycleService._run_guarded(self.service, item)
            self.assertIsNone(response["applied"])
            self.assertTrue(response["partial"])
            self.assertIn("verify its owner", response["warnings"][0])

    def test_worker_rejects_argv_changed_pin_and_expired_ttl_before_runtime(self):
        message = {"target": str(self.target), "stateDir": str(self.base / "private"),
                   "previewId": "f" * 32, "expectedRevision": "a" * 64,
                   "remainingSeconds": 30, "sentAt": time.time(),
                   "sourceVersion": runtime.VERSION, "archiveSha256": runtime.ARCHIVE_SHA256,
                   "identityPlan": project_records.prepare_identity(self.outer)}
        invalid = [{**message, "argv": ["uninstall"]}, {**message, "sourceVersion": "main"},
                   {**message, "remainingSeconds": -1}, {**message, "sentAt": time.time() + 3600}]
        for value in invalid:
            with self.subTest(value=value), mock.patch.object(runtime.TrustedRuntime, "prepare",
                    side_effect=AssertionError("Invalid worker input reached runtime")), self.assertRaises(ValueError):
                lifecycle._guarded_worker(json.dumps(value).encode())

    def test_completed_worker_result_survives_parent_rebind_failure(self):
        preview = self.service.preview({})
        committed = {"operation": "project.update", "target": str(self.target), "applied": True,
                     "complete": True, "partial": False, "warnings": [],
                     "externalBackup": preview["after"]["externalBackup"], "results": [{"applied": True}]}
        self.guarded_run.side_effect = None
        self.guarded_run.return_value = committed
        with mock.patch.object(lifecycle.control, "Controller", side_effect=ValueError("Concurrent reconnect needed")):
            result = self.service.apply(preview["previewId"], preview["expectedRevision"])
        self.assertTrue(result["applied"])
        self.assertTrue(result["partial"])
        self.assertFalse(result["complete"])
        self.assertEqual(result["results"], [{"applied": True}])
        self.assertEqual(result["externalBackup"], preview["after"]["externalBackup"])
        self.assertIn("parent readback", result["warnings"][0])

    def test_identity_is_reviewed_exactly_then_existing_bytes_are_preserved(self):
        preview = self.service.preview({})
        planned = preview["after"]["identity"]["record"]
        result = self.service.apply(preview["previewId"], preview["expectedRevision"])
        self.assertTrue(result["identity"]["created"])
        path = self.outer / project_records.IDENTITY_PATH
        self.assertEqual(json.loads(path.read_text()), planned)
        path.write_text(json.dumps(planned) + "\n\n")
        original = path.read_bytes()
        pending = self.service.preview({})
        self.assertTrue(pending["after"]["identity"]["existing"])
        self.assertIsNone(pending["after"]["identity"]["record"])
        retained = self.service.apply(pending["previewId"], pending["expectedRevision"])
        self.assertTrue(retained["identity"]["preserved"])
        self.assertEqual(path.read_bytes(), original)
        self.assertFalse((self.outer / "HUMAN").exists())

    def test_stale_or_tampered_identity_plan_refuses_before_any_update_stage(self):
        preview = self.service.preview({})
        competing = project_records.prepare_identity(self.outer)["record"]
        path = self.outer / project_records.IDENTITY_PATH
        path.parent.mkdir()
        path.write_text(json.dumps(competing) + "\n")
        with self.assertRaises(control.ConflictError):
            self.service.apply(preview["previewId"], preview["expectedRevision"])
        self.assertFalse(Path(preview["after"]["externalBackup"]).exists())
        self.assertFalse(any("--apply" in command for command in self.commands))
        path.unlink()
        pending = self.service.preview({})
        self.service._previews[pending["previewId"]]["identityPlan"]["record"]["projectId"] = "e" * 48
        with self.assertRaises(control.ConflictError):
            self.service.apply(pending["previewId"], pending["expectedRevision"])
        self.assertFalse(Path(pending["after"]["externalBackup"]).exists())

    def test_malformed_existing_identity_refuses_without_fetch_or_project_writes(self):
        path = self.outer / project_records.IDENTITY_PATH
        path.parent.mkdir()
        path.write_text("malformed identity\n")
        before = (self.outer / "INSTALLATION.json").read_bytes()
        with self.assertRaises(ValueError): self.service.preview({})
        self.prepare.assert_not_called()
        self.runtime_run.assert_not_called()
        self.assertEqual((self.outer / "INSTALLATION.json").read_bytes(), before)
        self.assertEqual(path.read_text(), "malformed identity\n")

    def test_identity_phase_failure_retains_completed_update_and_recovery_receipt(self):
        preview = self.service.preview({})
        with mock.patch.object(project_records, "apply_identity_plan", side_effect=OSError("Identity write interrupted")):
            result = self.service.apply(preview["previewId"], preview["expectedRevision"])
        self.assertTrue(result["applied"])
        self.assertTrue(result["partial"])
        self.assertFalse(result["complete"])
        self.assertEqual(result["identityPlan"], preview["after"]["identity"])
        self.assertTrue((Path(result["externalBackup"]) / "INSTALLATION.json").is_file())
        self.assertEqual(json.loads((self.outer / "INSTALLATION.json").read_text())["activeVersion"], runtime.VERSION)
        self.assertFalse((self.outer / project_records.IDENTITY_PATH).exists())


@unittest.skipUnless(os.environ.get("SYSTEMX_TEST_REVIEWED_STATE"), "External reviewed runtime fixture not selected")
class ReviewedLifecycleIntegrationTests(unittest.TestCase):
    def test_native_locks_block_competing_policy_writer_and_check_cas_after_lock(self):
        state = Path(os.environ["SYSTEMX_TEST_REVIEWED_STATE"])
        trusted = runtime.TrustedRuntime(state)
        core = trusted.prepare()
        with tempfile.TemporaryDirectory(prefix="systemx-lifecycle-locks-") as temporary:
            target = Path(temporary).resolve() / "project"
            target.mkdir()
            trusted.run(["first-run", "--target", str(target), "--source", str(core), "--apply"], project_commands=False)
            selected = control.Controller(target, allow_writes=True)
            service = lifecycle.LifecycleService(selected, state)
            preview = service.preview({})
            manager = lifecycle._reviewed_manager(core)
            original_update = manager.update
            observations = []

            def checked_update(root, *, source):
                self.assertTrue((root / ".SYSTEMX/.systemx/update.lock").is_file())
                self.assertTrue((root / ".SYSTEMX/state/coordination.lock/owner.json").is_file())
                with self.assertRaisesRegex(ValueError, "Another install/update holds"):
                    trusted.run(["policy", "--target", str(root), "--auto", "on-start"], project_commands=False)
                observations.append("competing writer refused while both native locks held")
                return original_update(root, source=source)

            manager.update = checked_update
            result = service._transaction(preview["previewId"], preview["expectedRevision"], time.monotonic() + 60, manager)
            self.assertTrue(result["complete"], result.get("warnings"))
            self.assertEqual(len(observations), 1)
            self.assertFalse((target / ".SYSTEMX/.systemx/update.lock").exists())
            self.assertFalse((target / ".SYSTEMX/state/coordination.lock").exists())

            # Simulate a competing policy writer winning immediately before
            # this transaction obtains the manager lock. The guarded CAS must
            # reject it without undoing or overriding that writer's policy.
            fresh = lifecycle.LifecycleService(control.Controller(target, allow_writes=True), state)
            pending = fresh.preview({})
            manager = lifecycle._reviewed_manager(core)
            original_lock = manager.update_lock

            @contextmanager
            def racing_lock(root):
                trusted.run(["policy", "--target", str(root), "--auto", "on-start"], project_commands=False)
                with original_lock(root) as handle:
                    yield handle

            manager.update_lock = racing_lock
            with self.assertRaises(control.ConflictError):
                fresh._transaction(pending["previewId"], pending["expectedRevision"], time.monotonic() + 60, manager)
            final = json.loads((target / ".SYSTEMX/INSTALLATION.json").read_text())
            self.assertEqual(final["autoUpdate"], "on-start")
            self.assertFalse(Path(pending["after"]["externalBackup"]).exists())

    def test_real_manager_upgrade_preserves_on_start_pin_and_customizations(self):
        """Exercise a real transition with a synthetic older valid distribution.

        Executable code is always the independently verified current runtime.
        The older fixture is project data, not a claim of historic compatibility.
        """
        state = Path(os.environ["SYSTEMX_TEST_REVIEWED_STATE"])
        trusted = runtime.TrustedRuntime(state)
        core = trusted.prepare()
        with tempfile.TemporaryDirectory(prefix="systemx-lifecycle-upgrade-") as temporary:
            base = Path(temporary).resolve()
            older = base / "older" / ".SYSTEMX"
            shutil.copytree(core, older)
            previous = "1.11.0-beta.3"
            (older / "VERSION").write_text(previous + "\n")
            manager = older / "manager.py"
            manager.write_bytes(manager.read_bytes() + b"\n# Older-distribution transition fixture; never executed.\n")
            manifest_path = older / lifecycle.MANIFEST
            manifest = json.loads(manifest_path.read_text())
            manifest["version"] = previous
            for name in ("VERSION", "manager.py"):
                manifest["files"][name] = hashlib.sha256((older / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
            manifest_path.write_text(json.dumps(manifest) + "\n")
            target = base / "project"
            target.mkdir()
            # The approved runtime reads and stores older fixture bytes; it
            # never executes that fixture's manager or imports target modules.
            trusted.run(["first-run", "--target", str(target), "--source", str(older), "--apply"], project_commands=False)
            outer = target / ".SYSTEMX"
            installation = outer / "INSTALLATION.json"
            initial = json.loads(installation.read_text())
            initial["autoUpdate"] = "on-start"
            installation.write_text(json.dumps(initial) + "\n")
            custom = outer / "CUSTOM/notes.txt"
            custom.parent.mkdir()
            custom.write_text("Retain approved notes\n")
            context = outer / "GLOBAL/CONTEXT.md"
            context.write_text(context.read_text() + "\nApproved custom project context\n")
            before = context.read_bytes()
            service = lifecycle.LifecycleService(control.Controller(target, allow_writes=True), state)
            preview = service.preview({})
            self.assertEqual(preview["after"]["fromVersion"], previous)
            self.assertEqual(preview["after"]["replace"], ["manager.py"])
            result = service.apply(preview["previewId"], preview["expectedRevision"])
            self.assertTrue(result["complete"], result.get("warnings"))
            self.assertEqual(context.read_bytes(), before)
            self.assertEqual(custom.read_text(), "Retain approved notes\n")
            final = json.loads(installation.read_text())
            self.assertEqual(final["activeVersion"], runtime.VERSION)
            self.assertEqual(final["pinnedVersion"], runtime.VERSION)
            self.assertEqual(final["autoUpdate"], "on-start")
            self.assertTrue((outer / ".systemx/releases" / previous).is_dir())
            self.assertEqual((Path(result["externalBackup"]) / "manager.py").read_bytes(), manager.read_bytes())

    def test_real_manager_preserves_custom_records_and_retained_defaults(self):
        state = Path(os.environ["SYSTEMX_TEST_REVIEWED_STATE"])
        trusted = runtime.TrustedRuntime(state)
        core = trusted.prepare()
        with tempfile.TemporaryDirectory(prefix="systemx-lifecycle-integration-") as temporary:
            target = Path(temporary).resolve() / "project"
            target.mkdir()
            trusted.run(["first-run", "--target", str(target), "--source", str(core), "--apply"], project_commands=False)
            outer = target / ".SYSTEMX"
            custom = outer / "CUSTOM/dataset.txt"
            custom.parent.mkdir()
            custom.write_text("Local custom data remains here\n")
            context = outer / "GLOBAL/CONTEXT.md"
            context.write_text(context.read_text() + "\nApproved user context\n")
            before = context.read_bytes()
            service = lifecycle.LifecycleService(control.Controller(target, allow_writes=True), state)
            preview = service.preview({})
            result = service.apply(preview["previewId"], preview["expectedRevision"])
            self.assertTrue(result["complete"], result.get("warnings"))
            self.assertEqual(context.read_bytes(), before)
            self.assertEqual(custom.read_text(), "Local custom data remains here\n")
            self.assertEqual(result["snapshot"]["tasks"], [])
            self.assertTrue((outer / ".systemx/releases" / runtime.VERSION).is_dir())
            identity_path = outer / project_records.IDENTITY_PATH
            self.assertEqual(json.loads(identity_path.read_text()), preview["after"]["identity"]["record"])
            self.assertEqual(result["identity"]["projectId"], preview["after"]["identity"]["record"]["projectId"])
            identity_path.write_text(json.dumps(json.loads(identity_path.read_text())) + "\n\n")
            identity_before = identity_path.read_bytes()
            pending = service.preview({})
            preserved = service.apply(pending["previewId"], pending["expectedRevision"])
            self.assertTrue(preserved["complete"], preserved.get("warnings"))
            self.assertTrue(preserved["identity"]["preserved"])
            self.assertEqual(identity_path.read_bytes(), identity_before)


if __name__ == "__main__":
    unittest.main()
