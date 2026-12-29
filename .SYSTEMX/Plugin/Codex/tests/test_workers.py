"""No-terminal worker lifecycle in owned disposable repositories only.

Real integrations select an existing SHA-pinned runtime cache. A private fake
executable named codex is bound through normal provider identity checks; no
model, provider authentication, GitHub account or network service is used.
"""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

PLUGIN = Path(__file__).resolve().parents[1]
SOURCE = PLUGIN.parents[1]
sys.path.insert(0, str(PLUGIN))
import control
import runtime
import workers


class WorkerContractTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="systemx-worker-contract-")
        self.base = Path(self.temporary.name).resolve()
        self.state = self.base / "state"

    def tearDown(self):
        self.temporary.cleanup()

    def test_job_inspection_retries_one_racing_read_after_rechecking_identity(self):
        controller = mock.Mock(target=self.base, records=self.base / ".SYSTEMX", project=None)
        service = workers.WorkerService(controller, self.state, allow_writes=False)
        run = "a" * 32
        snapshot = {"jobs": [{"id": "Y-" + "a" * 20, "state": "stopped"}]}
        with mock.patch.object(control, "_data", side_effect=[control.ConflictError(), snapshot]) as read, \
             mock.patch.object(service, "_summary", return_value={"state": "stopped"}) as summary:
            result = service.inspect("workers.job", {"runId": run})
        self.assertEqual(result["job"]["state"], "stopped")
        summary.assert_called_once_with(run, details=True, observed=snapshot)
        self.assertEqual(controller._identity.call_count, 2)
        self.assertEqual(read.call_count, 2)
        self.assertFalse(self.state.exists())

    def test_job_inspection_propagates_identity_change_or_repeated_conflict(self):
        controller = mock.Mock(target=self.base, records=self.base / ".SYSTEMX", project=None)
        service = workers.WorkerService(controller, self.state, allow_writes=False)
        with mock.patch.object(control, "_data", side_effect=control.ConflictError("busy")) as read:
            with self.assertRaisesRegex(control.ConflictError, "busy"):
                service.inspect("workers.jobs")
            self.assertEqual(read.call_count, 2)
            controller._identity.side_effect = [None, control.ConflictError("project changed")]
            with self.assertRaisesRegex(control.ConflictError, "project changed"):
                service.inspect("workers.job", {"runId": "a" * 32})
            self.assertEqual(read.call_count, 3)
        self.assertFalse(self.state.exists())

    def test_catalog_does_not_fetch_write_or_start_processes(self):
        service = workers.WorkerService(None, self.state)
        with mock.patch.object(runtime, "urlopen", side_effect=AssertionError("catalog downloaded")), \
             mock.patch.object(subprocess, "Popen", side_effect=AssertionError("catalog launched")):
            data = service.catalog()
        self.assertFalse(self.state.exists())
        self.assertIsNone(data["scope"])
        self.assertEqual({row["id"] for row in data["actions"]}, set(workers.READS) | set(workers.OPERATIONS))
        self.assertFalse(any(field["key"] in {"command", "argv", "apiKey"} for row in data["actions"] for field in row["fields"]))

    def test_typed_inputs_reject_shell_credentials_unknown_ids_and_fields(self):
        cases = [("workers.run", {"jobId": "--root"}), ("workers.stop", {"runId": "../x", "reason": "stop"}),
                 ("workers.prepare", {"command": "anything"}),
                 ("workers.prepare", {"task": "TASK-001", "provider": "configured", "base": "main", "prompt": "task", "allowPaths": ["app.txt"]}),
                 ("workers.prepare", {"task": "TASK-001", "provider": "codex", "base": "main", "prompt": "sk-" + "a" * 30, "allowPaths": ["app.txt"]})]
        for action, payload in cases:
            with self.subTest(action=action), self.assertRaises(ValueError):
                workers._payload(action, payload)

    def test_unbound_and_readonly_never_apply(self):
        service = workers.WorkerService(None, self.state)
        with self.assertRaises(ValueError):
            service.inspect("workers.jobs", {})
        with self.assertRaises(control.ReadOnlyError):
            service.apply("unused", "unused")
        with self.assertRaises(ValueError):
            workers.WorkerService(None, self.state, allow_writes="yes")

    def test_codex_app_fallback_needs_no_terminal_or_executable_probe(self):
        with mock.patch.object(workers.shutil, "which", return_value=None), \
             mock.patch.object(workers, "_bundled_codex", return_value="/Applications/Codex.app/Contents/Resources/codex-cli/bin/codex"), \
             mock.patch.object(workers.subprocess, "run", side_effect=AssertionError("discovery executed a provider")):
            self.assertEqual(workers._provider_path("codex"), "/Applications/Codex.app/Contents/Resources/codex-cli/bin/codex")
            self.assertIsNone(workers._provider_path("copilot"))

    def test_provider_inventory_checks_gemini_without_launch_or_account_probe(self):
        target = self.base / "project"
        controller = mock.Mock(target=target, records=target / ".SYSTEMX", project=None, allow_writes=False)
        service = workers.WorkerService(controller, self.state)
        executable_paths = {"copilot": "/usr/local/bin/copilot", "gemini": "/usr/local/bin/gemini"}
        with mock.patch.object(workers.shutil, "which", side_effect=executable_paths.get), \
             mock.patch.object(workers, "_bundled_codex", return_value="/Applications/Codex.app/Contents/Resources/codex"), \
             mock.patch.object(workers.subprocess, "Popen", side_effect=AssertionError("inventory launched a provider")):
            result = service.inspect("workers.providers")
        self.assertEqual(result["scope"]["recordsPath"], str(controller.records))
        self.assertEqual(result["providers"]["gemini"], {"installed": True, "discovery": "PATH", "authentication": "Provider-owned; not probed"})
        self.assertEqual(result["providers"]["codex"]["discovery"], "Codex app bundle")
        self.assertEqual(result["providers"]["copilot"]["discovery"], "PATH")
        self.assertFalse(result["providers"]["muse"]["installed"])
        self.assertFalse(self.state.exists())

    def test_private_identity_files_reject_links_and_public_modes(self):
        directory = self.base / "private"
        directory.mkdir(mode=0o700)
        file = directory / "request.json"
        file.write_text("{}")
        file.chmod(0o644)
        with self.assertRaises(ValueError):
            workers._private_data(directory, "request.json")
        file.unlink(); file.symlink_to(self.base / "missing")
        with self.assertRaises(ValueError):
            workers._private_data(directory, "request.json")

    def test_group_proof_rejects_live_missing_malformed_failed_and_oversized_observations(self):
        process = mock.Mock(pid=42, returncode=None)
        def observation(raw, status=0):
            def run(_argv, **kwargs):
                kwargs["stdout"].write(raw)
                kwargs["stdout"].flush()
                return mock.Mock(returncode=status)
            return run
        for raw, status, expected in (
            (b"42 42 Z\n55 42 Z+\n", 0, True),
            (b"42 42 Z\n55 42 S\n", 0, False),
            (b"42 42 S\n", 0, False),
            (b"55 42 Z\n", 0, False),
            (b"42 42 Z\nnot process metadata\n", 0, False),
            (b"42 42 Z\n", 1, False),
            (b"42 42 Z\n" + b" " * (2 * 1024 * 1024), 0, False),
        ):
            with self.subTest(status=status, expected=expected, length=len(raw)), \
                 mock.patch.object(workers.subprocess, "run", side_effect=observation(raw, status)):
                self.assertEqual(workers._owned_group_is_zombie_only(process), expected)

    @unittest.skipUnless(all(hasattr(os, name) for name in ("waitid", "P_PID", "WEXITED", "WNOHANG", "WNOWAIT")), "Non-reaping child observation")
    def test_actual_exited_owned_child_has_a_zombie_only_group_before_reaping(self):
        process = subprocess.Popen([sys.executable, "-I", "-B", "-c", "pass"], start_new_session=True)
        try:
            deadline = time.monotonic() + 5
            while not os.waitid(os.P_PID, process.pid, os.WEXITED | os.WNOWAIT | os.WNOHANG):
                if time.monotonic() >= deadline:
                    self.fail("Owned child did not exit")
                time.sleep(0.01)
            self.assertIsNone(process.returncode)
            self.assertTrue(workers._owned_group_is_zombie_only(process))
        finally:
            process.wait(timeout=5)

    def test_supervisor_exit_rereads_its_final_atomic_receipt(self):
        folder = self.base / "private-job"
        request = {"nonce": "owned", "payload": {"jobId": "local-job"}}
        receipt = {"nonce": "owned", "state": "exited", "exitCode": 0,
                   "providerProcessEnded": True, "providerGroupEnded": True}
        supervisor = mock.Mock()
        supervisor.poll.return_value = 0
        with mock.patch.object(workers, "_private_data", side_effect=[request, None, receipt, receipt]), \
             mock.patch.object(workers, "_atomic"):
            result = workers._supervised_provider(folder, supervisor, ["codex"], self.base, "packet", False)
        self.assertEqual(result, 0)


@unittest.skipUnless(os.environ.get("SYSTEMX_TEST_REVIEWED_STATE"), "Select an external reviewed runtime cache")
class ReviewedWorkerIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reviewed = Path(os.environ["SYSTEMX_TEST_REVIEWED_STATE"])
        cls.core = runtime.TrustedRuntime(cls.reviewed).prepare()

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="systemx-worker-integration-")
        self.base = Path(self.temporary.name).resolve()
        self.target = self.base / "project"
        self.records = self.target / ".SYSTEMX"
        shutil.copytree(self.core, self.records)
        self.state = self.base / "state"
        shutil.copytree(self.reviewed / "reviewed-core", self.state / "reviewed-core")
        self.tools = self.base / "tools"; self.tools.mkdir()
        self.executable = self.tools / "codex"
        self.executable.write_text("#!" + sys.executable + "\nimport pathlib,sys\nsys.stdin.read()\npathlib.Path('app.txt').write_text('Approved local fake change\\n')\n")
        self.executable.chmod(0o700)
        self.environment = mock.patch.dict(os.environ, {"PATH": str(self.tools) + os.pathsep + os.environ.get("PATH", ""), "TMPDIR": str(self.base)})
        self.environment.start()
        self.addCleanup(self.environment.stop)
        rt = runtime.TrustedRuntime(self.state)
        rt.run(["--root", str(self.records), "roles-init", "--apply"], project_commands=True)
        self.controller = control.Controller(self.target, allow_writes=True)
        self.canonical("task.create", {"title": "Approved local fake worker task", "owner": "agent.y", "acceptance": ["app.txt has approved local change"], "scope": ["app.txt"]})
        self.canonical("task.update", {"taskId": "TASK-001", "status": "in_progress", "nextAction": "Run the fake local worker"})
        (self.target / "app.txt").write_text("Original app\n")
        self.git("init", "--initial-branch=main")
        self.git("config", "user.name", "Local worker fixture")
        self.git("config", "user.email", "worker@example.invalid")
        self.git("add", ".")
        self.git("commit", "-m", "Owned fixture base")
        self.origin = self.base / "origin.git"
        self.git("init", "--bare", str(self.origin))
        self.git("remote", "add", "origin", str(self.origin))
        self.git("push", "--set-upstream", "origin", "main")
        self.git("fetch", "origin", "main")
        self.service = workers.WorkerService(self.controller, self.state)
        self.payload = {"task": "TASK-001", "provider": "codex", "base": "main", "prompt": "Update app.txt. PRIVATE_WORKER_PROMPT_MARKER",
                        "allowPaths": ["app.txt"], "branch": "codex/agent-y/TASK-001-fixture"}

    def tearDown(self):
        # Only this fixture's nonce-bound jobs can be requested to stop.
        try:
            for job in self.service.inspect("workers.jobs", {})["jobs"]:
                if job["canStop"]:
                    self.apply("workers.stop", {"runId": job["runId"], "reason": "Fixture cleanup"})
                    self.wait(job["runId"])
        finally:
            with workers._PROCESS_LOCK:
                for name, process in list(workers._PROCESSES.items()):
                    if str(self.base) in name:
                        if process.poll() is None:
                            process.terminate()
                        process.wait(timeout=5)
                        workers._PROCESSES.pop(name, None)
            self.temporary.cleanup()

    def git(self, *args):
        result = subprocess.run(["git", *args], cwd=self.target, capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def canonical(self, operation, payload):
        p = self.controller.preview(operation, payload)
        return self.controller.apply(p["previewId"], p["expectedRevision"])

    def apply(self, operation, payload):
        p = self.service.preview(operation, payload)
        return self.service.apply(p["previewId"], p["expectedRevision"])

    def prepare(self):
        return self.apply("workers.prepare", self.payload)["result"]["job"]["id"]

    def wait(self, identifier, timeout=15):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            result = self.service.inspect("workers.job", {"runId": identifier})["job"]
            if result["result"] is not None:
                return result
            time.sleep(0.05)
        self.fail("Owned fake worker did not write a bounded completion receipt")

    def tree(self):
        return {p.relative_to(self.target).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in self.target.rglob("*") if p.is_file() and ".git" not in p.relative_to(self.target).parts}

    def test_prepare_preview_preserves_project_and_apply_creates_only_private_prompt_and_channel(self):
        before = self.tree()
        preview = self.service.preview("workers.prepare", self.payload)
        self.assertEqual(before, self.tree())
        self.assertNotIn("PRIVATE_WORKER_PROMPT_MARKER", json.dumps(preview))
        self.assertNotIn("promptFile", json.dumps(preview))
        result = self.service.apply(preview["previewId"], preview["expectedRevision"])
        self.assertTrue(result["applied"])
        self.assertFalse(result["result"]["job"]["openDraftPr"])
        prompt = workers._prompt_path(self.controller, self.payload["prompt"])
        self.assertEqual(prompt.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.git("ls-files", "--", prompt.relative_to(self.target).as_posix()), "")
        with self.assertRaises(control.ConflictError):
            self.service.apply(preview["previewId"], preview["expectedRevision"])
        self.assertEqual(self.service.inspect("workers.show", {"jobId": result["result"]["job"]["id"]})["result"]["job"]["state"], "prepared")

    def test_real_background_fake_provider_completes_locally_and_receipt_archives_without_data_loss(self):
        channel = self.prepare()
        preview = self.service.preview("workers.run", {"jobId": channel})
        self.assertFalse((self.state / "worker-jobs").exists())
        run = self.service.apply(preview["previewId"], preview["expectedRevision"])
        self.assertTrue(run["queued"])
        complete = self.wait(run["runId"])
        self.assertEqual(complete["state"], "succeeded", complete)
        self.assertEqual((self.target / "app.txt").read_text(), "Original app\n")
        canonical = self.service.inspect("workers.show", {"jobId": channel})["result"]["job"]
        self.assertEqual(canonical["state"], "review_pending")
        self.assertTrue(canonical["headOid"])
        metadata = self.service.inspect("workers.jobs", {})
        self.assertNotIn("PRIVATE_WORKER_PROMPT_MARKER", json.dumps(metadata))
        _, private = self.service._request(run["runId"])
        self.assertNotIn(private["nonce"], json.dumps(metadata))
        archived = self.apply("workers.archive", {"runId": run["runId"]})
        self.assertTrue(archived["archived"])
        self.assertEqual(self.service.inspect("workers.jobs", {})["jobs"], [])
        self.assertEqual(self.service.inspect("workers.archived", {})["jobs"][0]["runId"], run["runId"])

    def test_stale_and_readonly_workflows_never_launch(self):
        channel = self.prepare()
        preview = self.service.preview("workers.run", {"jobId": channel})
        self.canonical("task.update", {"taskId": "TASK-001", "status": "blocked", "blocker": "Independent owner hold"})
        with self.assertRaises(control.ConflictError):
            self.service.apply(preview["previewId"], preview["expectedRevision"])
        self.assertFalse(self.service._base().exists())
        readonly = workers.WorkerService(control.Controller(self.target), self.state)
        with self.assertRaises(control.ReadOnlyError):
            readonly.apply("unused", "unused")

    def test_runner_launch_failure_keeps_a_reviewable_receipt_without_starting_provider(self):
        channel = self.prepare()
        preview = self.service.preview("workers.run", {"jobId": channel})
        with mock.patch.object(workers.subprocess, "Popen", side_effect=OSError("Fixture failed exec")):
            result = self.service.apply(preview["previewId"], preview["expectedRevision"])
        self.assertFalse(result["applied"])
        self.assertFalse(result["queued"])
        self.assertTrue(result["partial"])
        self.assertEqual(result["job"]["state"], "failed")
        self.assertEqual(self.service.inspect("workers.show", {"jobId": channel})["result"]["job"]["state"], "prepared")
        self.assertTrue(self.apply("workers.archive", {"runId": result["runId"]})["archived"])

    def test_committed_prepare_with_lost_response_reports_unknown_partial_and_can_be_inspected(self):
        preview = self.service.preview("workers.prepare", self.payload)
        original = self.service._once
        def committed_then_lost(*args, **kwargs):
            original(*args, **kwargs)
            raise ValueError("Fixture lost worker response")
        with mock.patch.object(self.service, "_once", side_effect=committed_then_lost):
            result = self.service.apply(preview["previewId"], preview["expectedRevision"])
        self.assertIsNone(result["applied"])
        self.assertTrue(result["partial"])
        channels = self.service.inspect("workers.jobs", {})["channels"]
        self.assertEqual(len(channels), 1)
        self.assertEqual(channels[0]["state"], "prepared")
        self.assertNotIn("PRIVATE_WORKER_PROMPT_MARKER", json.dumps(result))

    def test_abandon_preserves_code_and_channel_history(self):
        channel = self.prepare()
        result = self.apply("workers.abandon", {"jobId": channel, "reason": "Use a revised task"})
        self.assertTrue(result["applied"])
        job = self.service.inspect("workers.show", {"jobId": channel})["result"]["job"]
        self.assertEqual(job["state"], "failed")
        self.assertEqual((self.target / "app.txt").read_text(), "Original app\n")

    def test_preview_and_local_run_disable_git_program_hooks_filters_and_remote_helpers(self):
        marker = self.base / "unrequested-git-program"
        executable = self.base / "unrequested-program"
        executable.write_text("#!" + sys.executable + "\nfrom pathlib import Path\nPath(" + repr(str(marker)) + ").write_text('unexpected')\n")
        executable.chmod(0o700)
        (self.target / ".gitattributes").write_text("app.txt filter=fixture\n")
        self.git("add", ".gitattributes"); self.git("commit", "-m", "Fixture attribute")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.git("config", "core.fsmonitor", str(executable))
        self.git("config", "filter.fixture.clean", str(executable))
        self.git("config", "filter.fixture.smudge", str(executable))
        self.git("config", "filter.fixture.required", "true")
        self.git("remote", "set-url", "origin", "ext::" + str(executable))
        channel = self.prepare()
        self.assertFalse(marker.exists())
        run = self.apply("workers.run", {"jobId": channel})
        result = self.wait(run["runId"])
        self.assertEqual(result["state"], "succeeded", result)
        self.assertFalse(marker.exists())

    def test_prompt_tracking_and_ignore_policy_refused_before_writing(self):
        path = workers._prompt_path(self.controller, self.payload["prompt"])
        ignore = self.records / ".gitignore"
        ignore.write_text(ignore.read_text().replace("/local/\n", ""))
        self.git("add", ".SYSTEMX/.gitignore"); self.git("commit", "-m", "Fixture custom ignore")
        with self.assertRaisesRegex(ValueError, "Git-ignored"):
            self.service.preview("workers.prepare", self.payload)
        self.assertFalse(path.exists())
        path.parent.mkdir(parents=True); path.write_text("Existing tracked user material")
        self.git("add", "-f", str(path.relative_to(self.target))); self.git("commit", "-m", "Fixture tracked collision")
        with self.assertRaisesRegex(ValueError, "already tracked"):
            self.service.preview("workers.prepare", self.payload)
        self.assertEqual(path.read_text(), "Existing tracked user material")

    def test_reconnected_service_stop_cleans_owned_provider_and_child_without_foreign_pid_kill(self):
        pidfile = self.base / "fake-owned-pids.json"
        self.executable.write_text("#!" + sys.executable + "\nimport json,os,subprocess,sys,time\n"
            "child=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)'])\n"
            "open(" + repr(str(pidfile)) + ",'w').write(json.dumps([os.getpid(),child.pid]))\n"
            "sys.stdin.read()\ntime.sleep(60)\n")
        channel = self.prepare()
        run = self.apply("workers.run", {"jobId": channel})
        deadline = time.monotonic() + 10
        while not pidfile.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertTrue(pidfile.exists())
        owned = json.loads(pidfile.read_text())
        old = self.service
        self.service = workers.WorkerService(self.controller, self.state)
        with workers._PROCESS_LOCK:
            handles = dict(workers._PROCESSES); workers._PROCESSES.clear()
        try:
            self.assertEqual(self.service.inspect("workers.job", {"runId": run["runId"]})["job"]["state"], "unobserved")
            self.apply("workers.stop", {"runId": run["runId"], "reason": "Owner stop from a reconnected panel"})
            result = self.wait(run["runId"])
            self.assertEqual(result["state"], "stopped", result)
            for process_id in owned:
                state = subprocess.run(["ps", "-o", "stat=", "-p", str(process_id)], capture_output=True, text=True).stdout.strip()
                self.assertTrue(not state or state.startswith("Z"), "Owned provider child remained alive")
            canonical = self.service.inspect("workers.show", {"jobId": channel})["result"]["job"]
            self.assertEqual(canonical["state"], "failed")
        finally:
            with workers._PROCESS_LOCK:
                workers._PROCESSES.update(handles)

    def test_sigkill_controller_guardian_cleans_provider_and_recovery_finalizes_orphan_receipt(self):
        pidfile = self.base / "crash-owned-provider-pids.json"
        self.executable.write_text("#!" + sys.executable + "\nimport json,os,subprocess,sys,time\n"
            "child=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)'])\n"
            "open(" + repr(str(pidfile)) + ",'w').write(json.dumps([os.getpid(),child.pid]))\n"
            "sys.stdin.read()\ntime.sleep(60)\n")
        channel = self.prepare()
        run = self.apply("workers.run", {"jobId": channel})
        deadline = time.monotonic() + 10
        while not pidfile.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertTrue(pidfile.exists())
        provider_pids = json.loads(pidfile.read_text())
        folder, request = self.service._request(run["runId"])
        with workers._PROCESS_LOCK:
            owned_runner = workers._PROCESSES[str(folder)]
        # This test only kills its proven direct-child controller. The durable
        # guardian, not the test or new panel, terminates provider descendants.
        owned_runner.kill(); owned_runner.wait(timeout=5)
        deadline = time.monotonic() + 10
        while not (folder / "provider-result.json").exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        cleanup = workers._private_data(folder, "provider-result.json")
        self.assertTrue(cleanup["providerProcessEnded"])
        self.assertTrue(cleanup["providerGroupEnded"])
        self.assertEqual(cleanup["state"], "stopped")
        for process_id in provider_pids:
            state = subprocess.run(["ps", "-o", "stat=", "-p", str(process_id)], capture_output=True, text=True).stdout.strip()
            self.assertTrue(not state or state.startswith("Z"), "Guardian did not end an owned provider child")
        self.service = workers.WorkerService(self.controller, self.state)
        workers._atomic(folder, "provider-result.json", {**cleanup, "providerGroupEnded": False})
        with self.assertRaisesRegex(ValueError, "cleanup"):
            self.service.preview("workers.recover", {"jobId": channel})
        workers._atomic(folder, "provider-result.json", cleanup)
        before = self.service.inspect("workers.jobs", {})
        self.assertTrue(before["jobs"][0]["canRecover"])
        self.assertEqual(before["channels"][0]["state"], "running")
        result = self.apply("workers.recover", {"jobId": channel})
        self.assertTrue(result["applied"])
        self.assertTrue(result["result"]["providerCleanupConfirmed"])
        self.assertEqual(result["result"]["localReceiptsRecovered"], 1)
        repaired = self.service.inspect("workers.job", {"runId": run["runId"]})["job"]
        self.assertEqual(repaired["state"], "recovered")
        self.assertFalse(repaired["canStop"])
        self.assertTrue(repaired["canArchive"])
        self.assertEqual(repaired["result"]["canonicalState"], "failed")
        self.assertTrue((self.records / "state/agent-y" / (channel + ".json")).exists())
        self.assertTrue(self.apply("workers.archive", {"runId": run["runId"]})["archived"])

    def test_normal_provider_exit_cleans_same_group_child_before_leader_is_reaped(self):
        pidfile = self.base / "normal-exit-child.json"
        self.executable.write_text("#!" + sys.executable + "\nimport json,pathlib,subprocess,sys\n"
            "child=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)'])\n"
            "open(" + repr(str(pidfile)) + ",'w').write(json.dumps(child.pid))\n"
            "sys.stdin.read()\npathlib.Path('app.txt').write_text('Approved child cleanup change\\n')\n")
        channel = self.prepare()
        run = self.apply("workers.run", {"jobId": channel})
        result = self.wait(run["runId"])
        self.assertEqual(result["state"], "succeeded", result)
        folder, _request = self.service._request(run["runId"])
        provider = workers._private_data(folder, "provider-result.json")
        self.assertTrue(provider["providerGroupEnded"])
        child = json.loads(pidfile.read_text())
        state = subprocess.run(["ps", "-o", "stat=", "-p", str(child)], capture_output=True, text=True).stdout.strip()
        self.assertTrue(not state or state.startswith("Z"), "An owned same-group child survived normal CLI exit")


if __name__ == "__main__":
    unittest.main()
