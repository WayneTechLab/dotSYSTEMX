"""Advanced controls in disposable scopes; optional real SHA-pinned CLI exercise.

Set SYSTEMX_TEST_REVIEWED_STATE to an already prepared, external runtime cache
to run release-level integration tests without network. All source bytes are
verified against the pinned ZIP again before any subprocess is executed.
"""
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
import unittest
from unittest import mock

PLUGIN = Path(__file__).resolve().parents[1]
SOURCE = PLUGIN.parents[1]
sys.path.insert(0, str(PLUGIN))


def load(name):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, PLUGIN / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


control, runtime = load("control"), load("runtime")
settings = load("settings")


class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="systemx-codex-settings-")
        self.base = Path(self.temporary.name).resolve()
        self.target = self.base / "project"
        self.records = self.target / ".SYSTEMX"
        self.records.mkdir(parents=True)
        files = {*control.CORE_FILES, *control.HELPER_HASHES, *settings.DOCUMENTS,
                 *settings.CATALOGS.values(), "AUTOBOT/AGENDA.json", "Projects/REGISTRY.json", "VERSION",
                 "AGENTS/agent.0/MEMORY.md"}
        for relative in files:
            path = self.records / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(SOURCE / relative, path)
        self.controller = control.Controller(self.target, allow_writes=True)
        self.service = settings.SettingsService(self.controller, self.base / "state")

    def tearDown(self):
        self.temporary.cleanup()

    def apply(self, operation, payload):
        p = self.service.preview(operation, payload)
        return self.service.apply(p["previewId"], p["expectedRevision"])

    def test_read_is_fixed_bounded_and_never_downloads(self):
        with mock.patch.object(runtime, "urlopen", side_effect=AssertionError("read fetched source")), \
             mock.patch.object(runtime.subprocess, "run", side_effect=AssertionError("read executed source")):
            result = self.service.read()
        self.assertEqual(set(result["operations"]), set(settings.OPERATIONS))
        self.assertEqual(len(result["documents"]), 13)
        self.assertEqual(len(result["catalogs"]["access"]["roleDefaults"]), 20)
        self.assertEqual(len(result["catalogs"]["agenda"]["settings"]), 10)
        self.assertFalse((self.base / "state").exists())
        self.assertFalse(result["runtime"]["downloadOnRead"])

    def test_partial_identity_setup_receipt_stops_intake_and_stays_partial(self):
        # The installer may complete before a later identity write fails. The
        # parent must retain that honest receipt, not continue intake and turn
        # it into an apparent full success.
        (self.records / "VERSION").write_text("1.11.0-beta.4\n")
        before = (self.records / "GLOBAL/CONTEXT.md").read_bytes()
        with mock.patch.object(self.service.runtime, "prepare", return_value=self.records), \
             mock.patch.object(self.service, "_run", return_value={"preview": True}):
            preview = self.service.preview("project.create", {"target": str(self.target),
                "name": "Preserved", "purpose": "Keep the installation", "outcome": "Review identity recovery"})
        receipt = {"target": str(self.target), "applied": True, "complete": False,
            "partial": True, "installation": {"installed": True},
            "warnings": ["Identity phase needs recovery"], "identityPlan": {"retained": True}}
        with mock.patch.object(self.service.creation, "apply", return_value=receipt), \
             mock.patch.object(control, "Controller", side_effect=AssertionError("partial setup continued intake")):
            result = self.service.apply(preview["previewId"], preview["expectedRevision"])
        self.assertTrue(result["applied"])
        self.assertFalse(result["complete"])
        self.assertTrue(result["partial"])
        self.assertFalse(result["intakeApplied"])
        self.assertEqual(result["warnings"], receipt["warnings"])
        self.assertEqual(result["identityPlan"], {"retained": True})
        self.assertEqual((self.records / "GLOBAL/CONTEXT.md").read_bytes(), before)

    def test_newer_or_unrecognized_unmanaged_defaults_are_not_silently_downgraded(self):
        version = self.records / "VERSION"
        for value in ("1.12.0-beta.1\n", "custom-unversioned\n", "\ufffd\n"):
            with self.subTest(value=value):
                version.write_text(value)
                original = {p.relative_to(self.records).as_posix(): p.read_bytes()
                            for p in self.records.rglob("*") if p.is_file()}
                with mock.patch.object(self.service.runtime, "prepare", side_effect=AssertionError("adoption fetched before version review")):
                    with self.assertRaisesRegex(ValueError, "newer|manual review"):
                        self.service.preview("project.create", {"target": str(self.target), "name": "Existing",
                            "purpose": "Preserve existing work", "outcome": "Adopt a reviewed version"})
                self.assertEqual(original, {p.relative_to(self.records).as_posix(): p.read_bytes()
                                          for p in self.records.rglob("*") if p.is_file()})
                self.assertFalse((self.records / "INSTALLATION.json").exists())

    def test_unmanaged_version_changed_during_source_preparation_invalidates_adoption(self):
        version = self.records / "VERSION"
        version.write_text("1.11.0-beta.4\n")
        def concurrent_writer():
            version.write_text("1.12.0-beta.1\n")
            return self.records
        with mock.patch.object(self.service.runtime, "prepare", side_effect=concurrent_writer), \
             mock.patch.object(self.service, "_run", return_value={"preview": True}):
            with self.assertRaises(control.ConflictError):
                self.service.preview("project.create", {"target": str(self.target), "name": "Existing",
                    "purpose": "Keep newer work", "outcome": "Preserve the concurrent writer"})
        self.assertEqual(version.read_text(), "1.12.0-beta.1\n")
        self.assertFalse((self.records / "INSTALLATION.json").exists())

    def test_document_review_apply_and_one_use_revision(self):
        relative = "AUTOBOT/Rules.MD"
        path = self.records / relative
        before = path.read_bytes()
        payload = {"path": relative, "content": before.decode() + "\nReviewed local rule.\n",
                   "expectedSha256": hashlib.sha256(before).hexdigest()}
        preview = self.service.preview("document.edit", payload)
        self.assertEqual(path.read_bytes(), before)
        self.assertTrue(preview["canApply"])
        result = self.service.apply(preview["previewId"], preview["revision"])
        self.assertTrue(result["applied"])
        self.assertTrue(result["agendaReviewRequired"])
        self.assertEqual(path.read_text(), payload["content"])
        with self.assertRaises(control.ConflictError):
            self.service.apply(preview["previewId"], preview["revision"])
        self.assertFalse((self.records / "state/coordination.lock").exists())

    def test_document_optimistic_conflict_and_escape_refusal(self):
        doc = self.service.read()["documents"][0]
        payload = {"path": doc["path"], "content": "Reviewed facts", "expectedSha256": doc["sha256"]}
        preview = self.service.preview("document.edit", payload)
        (self.records / doc["path"]).write_text("Concurrent approved facts\n")
        with self.assertRaises(control.ConflictError):
            self.service.apply(preview["previewId"], preview["revision"])
        for path in ("../outside.md", ".env", "AGENTS.md", "scripts/systemx.py"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.service.preview("document.edit", {**payload, "path": path})

    def test_document_save_preserves_modes_under_private_umask_and_skips_noop(self):
        relative = "PLAN/MASTER-PLAN.md"
        path = self.records / relative
        previous_umask = os.umask(0o077)
        try:
            for mode in (0o644, 0o640, 0o600):
                with self.subTest(mode=oct(mode)):
                    path.chmod(mode)
                    original = path.stat()
                    raw = path.read_bytes()
                    content = raw.decode() + "\nReviewed mode test.\n"
                    edit = {"path": relative, "content": content,
                            "expectedSha256": hashlib.sha256(raw).hexdigest()}
                    self.assertTrue(self.apply("document.edit", edit)["applied"])
                    current = path.stat()
                    self.assertEqual((stat.S_IMODE(current.st_mode), current.st_uid, current.st_gid),
                                     (mode, original.st_uid, original.st_gid))
                    self.assertEqual(path.read_text(), content)
                    edit["expectedSha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
                    self.assertFalse(self.apply("document.edit", edit)["applied"])
                    self.assertEqual(path.stat().st_ino, current.st_ino)
                    self.assertEqual(stat.S_IMODE(path.stat().st_mode), mode)
        finally:
            os.umask(previous_umask)

    def test_document_mode_only_drift_refuses_the_preview(self):
        relative = "PLAN/MASTER-PLAN.md"
        path = self.records / relative
        original = path.read_bytes()
        path.chmod(0o644)
        preview = self.service.preview("document.edit", {"path": relative, "content": "Changed",
                                   "expectedSha256": hashlib.sha256(original).hexdigest()})
        path.chmod(0o640)
        with self.assertRaisesRegex(control.ConflictError, "permissions changed"):
            self.service.apply(preview["previewId"], preview["revision"])
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o640)

    def test_document_save_metadata_failure_preserves_original_and_cleans_temp(self):
        relative = "PLAN/MASTER-PLAN.md"
        path = self.records / relative
        original = path.read_bytes()
        path.chmod(0o640)
        inode = path.stat().st_ino
        preview = self.service.preview("document.edit", {"path": relative, "content": "Changed",
                                   "expectedSha256": hashlib.sha256(original).hexdigest()})
        with mock.patch.object(control.os, "fchmod", side_effect=PermissionError("injected refusal")):
            with self.assertRaises(PermissionError):
                self.service.apply(preview["previewId"], preview["revision"])
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o640)
        self.assertEqual(path.stat().st_ino, inode)
        self.assertEqual(list(path.parent.glob(".systemx-document-*.tmp")), [])

    @unittest.skipUnless(sys.platform == "darwin", "macOS access ACL specific")
    def test_document_save_preserves_macos_access_acl(self):
        import pwd
        relative = "PLAN/MASTER-PLAN.md"
        path = self.records / relative
        path.chmod(0o640)
        user = pwd.getpwuid(os.getuid()).pw_name
        subprocess.run(["/bin/chmod", "+a", f"{user} allow read", str(path)], check=True)

        def acl_entries():
            output = subprocess.run(["/bin/ls", "-le", str(path)], text=True, capture_output=True, check=True)
            return output.stdout.splitlines()[1:]

        acl = acl_entries()
        self.assertTrue(acl)
        raw = path.read_bytes()
        result = self.apply("document.edit", {"path": relative, "content": raw.decode() + "\nNew review.\n",
                            "expectedSha256": hashlib.sha256(raw).hexdigest()})
        self.assertTrue(result["applied"])
        self.assertEqual(acl_entries(), acl)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o640)

    def test_document_link_and_size_refusal(self):
        relative = "GLOBAL/CONTEXT.md"
        path = self.records / relative
        path.unlink()
        path.symlink_to(self.records / "MEMORY/PROJECT.md")
        with self.assertRaises(ValueError):
            self.service.read()
        path.unlink()
        path.write_text("x" * (settings.MAX_DOCUMENT + 1))
        with self.assertRaisesRegex(ValueError, "read limit"):
            self.service.read()

    def test_readonly_unbound_and_bound_cannot_apply(self):
        unbound = settings.SettingsService(None, self.base / "unbound")
        self.assertFalse(unbound.read()["writable"])
        self.assertIsNone(unbound.read()["scope"])
        readonly = settings.SettingsService(control.Controller(self.target), self.base / "state")
        doc = readonly.read()["documents"][0]
        p = readonly.preview("document.edit", {"path": doc["path"], "content": "proposed", "expectedSha256": doc["sha256"]})
        self.assertFalse(p["canApply"])
        with self.assertRaises(control.ReadOnlyError):
            readonly.apply(p["previewId"], p["revision"])

    def test_typed_commands_reject_unknown_fields_and_local_provider(self):
        for operation, payload in (("shell", {}), ("roles.init", {"argv": ["run"]}),
                                   ("bot.add", {"name": "lowercase", "kind": "bot"}),
                                   ("bot.add", {"name": "TEST", "kind": "bot", "provider": "openai"})):
            with self.subTest(operation=operation, payload=payload), self.assertRaises(ValueError):
                self.service.preview(operation, payload)

    def test_native_access_command_carries_exact_observed_revision(self):
        payload = {"id": "ACC-001", "actor": "autobot.rules", "resource": "AUTOBOT/Rules.MD",
                   "action": "read", "environment": "local", "decision": "reviewed-intent", "owner": "reviewer",
                   "policyRef": "Reviewed policy", "evidence": ["Policy review"], "reviewedAt": "2026-11-06T12:00:00Z"}
        replies = [{"accessRevision": "native-revision"}, {"applied": False}]
        with mock.patch.object(self.service, "_run", side_effect=replies):
            p = self.service.preview("access.decision", payload)
        command = self.service._previews[p["previewId"]]["commands"][0]
        index = command.index("--expected-revision")
        self.assertEqual(command[index + 1], "native-revision")
        self.assertIn("decision-add", command)
        self.assertFalse(p["after"][0]["applied"])

    def test_alpha_partial_result_reports_completed_step(self):
        with mock.patch.object(self.service, "_run", return_value={"applied": False}):
            p = self.service.preview("alpha.init", {})
        receipt = {"applied": True, "complete": False, "partial": True,
                   "results": [{"applied": True}], "warnings": ["Agenda refused"]}
        with mock.patch.object(self.service, "_run_guarded", return_value=receipt):
            result = self.service.apply(p["previewId"], p["revision"])
        self.assertTrue(result["applied"])
        self.assertTrue(result["partial"])
        self.assertFalse(result["complete"])
        self.assertEqual(result["results"], [{"applied": True}])
        self.assertIn("Agenda refused", result["warnings"][0])

    def test_nested_or_relative_project_targets_refused(self):
        nested = self.target / "nested"
        nested.mkdir()
        for target in (str(nested), "relative", str(self.records)):
            with self.subTest(target=target), self.assertRaises(ValueError):
                self.service.preview("project.create", {"target": target, "name": "Test", "purpose": "Purpose", "outcome": "Outcome"})

    @unittest.skipUnless(os.name == "posix", "Relative sibling alias on POSIX")
    def test_setup_accepts_only_the_standard_relative_sibling_alias(self):
        alias = self.target / ".systemx"
        try:
            alias.symlink_to(".SYSTEMX", target_is_directory=True)
        except FileExistsError:
            self.skipTest("Filesystem treats the two spellings as one path")
        self.assertEqual(settings._target(str(self.target)), self.target)
        alias.unlink()
        other = self.base / "other-records"
        other.mkdir()
        alias.symlink_to(other, target_is_directory=True)
        with self.assertRaises(ValueError):
            settings._target(str(self.target))


@unittest.skipUnless(os.environ.get("SYSTEMX_TEST_REVIEWED_STATE"), "External reviewed runtime fixture not selected")
class ReviewedRuntimeIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.state = Path(os.environ["SYSTEMX_TEST_REVIEWED_STATE"])
        cls.runtime = runtime.TrustedRuntime(cls.state)
        cls.core = cls.runtime.prepare()  # Full archive SHA and every extracted byte.

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="systemx-codex-release-test-")
        self.base = Path(self.temporary.name).resolve()
        self.target = self.base / "project"
        self.target.mkdir()
        self.service = settings.SettingsService(None, self.state, allow_writes=True)

    def tearDown(self):
        self.temporary.cleanup()

    def apply(self, operation, payload):
        preview = self.service.preview(operation, payload)
        return self.service.apply(preview["previewId"], preview["revision"])

    def create(self):
        result = self.apply("project.create", {"target": str(self.target), "name": "Disposable project",
                            "purpose": "Verify the reviewed wizard", "outcome": "Canonical installation works",
                            "audience": "Test reviewers", "constraints": "No external providers"})
        self.assertTrue(result["applied"])
        self.assertEqual(result["target"], str(self.target))
        self.assertTrue(result["intakeApplied"])
        controller = control.Controller(self.target, allow_writes=True)
        self.service = settings.SettingsService(controller, self.state)
        return result

    def test_complete_onboarding_settings_access_and_documents(self):
        result = self.create()
        self.assertIn("Disposable project", (self.target / ".SYSTEMX/GLOBAL/CONTEXT.md").read_text())
        self.assertEqual(result["snapshot"]["tasks"], [])
        self.apply("roles.init", {})
        self.apply("alpha.init", {})
        self.apply("beta.setup", {})
        bot = self.apply("bot.add", {"name": "DEMO", "kind": "dot"})
        self.assertFalse(bot["accessGranted"])
        self.assertTrue((self.target / ".SYSTEMX/AGENTB/.SYSTEMXB-DEMO").is_dir())
        decision = self.apply("access.decision", {"id": "ACC-001", "actor": "autobot.rules",
                             "resource": "AUTOBOT/Rules.MD", "action": "read", "environment": "local",
                             "decision": "reviewed-intent", "owner": "test-reviewer", "policyRef": "Local test policy",
                             "evidence": ["Disposable fixture review"], "reviewedAt": "2026-11-06T12:00:00Z"})
        self.assertEqual(decision["settings"]["catalogs"]["access"]["decisions"][0]["id"], "ACC-001")
        agenda = self.apply("agenda.option", {"id": "AGA-001", "botId": "autobot.rules", "state": "include",
                           "rules": "AUTOBOT/Rules.MD", "reason": "Explicit fixture review", "accessDecisionId": "ACC-001",
                           "evidence": ["Disposable fixture review"], "reviewedAt": "2026-11-06T12:00:00Z"})
        self.assertEqual(agenda["settings"]["agendaOptions"][0]["value"], "include")
        doc = next(row for row in self.service.read()["documents"] if row["path"] == "AUTOBOT/Rules.MD")
        self.apply("document.edit", {"path": doc["path"], "content": doc["content"] + "\nReviewed fixture rule\n", "expectedSha256": doc["sha256"]})
        status = self.service._run(self.service._scope_args(["agenda", "status"]))
        self.assertEqual(status["staleRules"], 1)
        before = (self.target / ".SYSTEMX/GLOBAL/CONTEXT.md").read_bytes()
        adopted = self.apply("project.create", {"target": str(self.target), "name": "Do not overwrite",
                             "purpose": "Adopt existing", "outcome": "Preserve approved facts"})
        self.assertTrue(adopted["contextPreserved"])
        self.assertEqual(before, (self.target / ".SYSTEMX/GLOBAL/CONTEXT.md").read_bytes())

    def test_settings_race_before_worker_lock_is_refused_without_role_changes(self):
        self.create()
        proposal = self.service.preview("roles.init", {})
        original = self.service._run_guarded
        context = self.target / ".SYSTEMX/GLOBAL/CONTEXT.md"
        def competing_writer(item):
            context.write_text("Concurrent reviewed project context\n")
            return original(item)
        with mock.patch.object(self.service, "_run_guarded", side_effect=competing_writer):
            with self.assertRaises(control.ConflictError):
                self.service.apply(proposal["previewId"], proposal["expectedRevision"])
        agents = json.loads((self.target / ".SYSTEMX/AGENTS/REGISTRY.json").read_text())["agents"]
        self.assertEqual([row["id"] for row in agents], ["agent.0"])
        self.assertEqual(context.read_text(), "Concurrent reviewed project context\n")

    def test_completed_install_with_intake_conflict_returns_binding(self):
        preview = self.service.preview("project.create", {"target": str(self.target), "name": "Test",
                                       "purpose": "Review", "outcome": "Preserve concurrent facts"})
        original = self.service.creation.apply
        def run(*args, **kwargs):
            result = original(*args, **kwargs)
            if result.get("applied") is True:
                (self.target / ".SYSTEMX/GLOBAL/CONTEXT.md").write_text("Concurrent approved facts\n")
            return result
        with mock.patch.object(self.service.creation, "apply", side_effect=run):
            result = self.service.apply(preview["previewId"], preview["revision"])
        self.assertTrue(result["applied"])
        self.assertEqual(result["project"]["target"], str(self.target))
        self.assertTrue(result["contextPreserved"])
        self.assertFalse(result["intakeApplied"])
        self.assertFalse(result["complete"])
        self.assertTrue(result["partial"])
        self.assertTrue(result["warnings"])
        self.assertEqual((self.target / ".SYSTEMX/GLOBAL/CONTEXT.md").read_text(), "Concurrent approved facts\n")

    def test_completed_install_with_unavailable_readback_keeps_receipt(self):
        preview = self.service.preview("project.create", {"target": str(self.target), "name": "Test",
                                       "purpose": "Review", "outcome": "Preserve committed receipt"})
        with mock.patch.object(control, "Controller", side_effect=ValueError("Readback temporarily unavailable")):
            result = self.service.apply(preview["previewId"], preview["revision"])
        self.assertTrue(result["applied"])
        self.assertTrue(result["partial"])
        self.assertEqual(result["target"], str(self.target))
        self.assertTrue((self.target / ".SYSTEMX/INSTALLATION.json").is_file())
        self.assertIn("Readback temporarily unavailable", result["warnings"][0])

    def test_interrupted_intake_reports_written_context_and_preserves_install_receipt(self):
        core = self.service.runtime.prepare()
        _, memory = control._canonical_modules(core)
        original = memory.atomic_write
        def fail_plan(root, relative, content):
            if relative == "PLAN/MASTER-PLAN.md":
                raise OSError("Simulated second intake write failure")
            return original(root, relative, content)
        preview = self.service.preview("project.create", {"target": str(self.target), "name": "Partial intake",
            "purpose": "Retain confirmed changes", "outcome": "Report interrupted setup accurately"})
        with mock.patch.object(memory, "atomic_write", side_effect=fail_plan):
            result = self.service.apply(preview["previewId"], preview["revision"])
        self.assertTrue(result["applied"])
        self.assertTrue(result["partial"])
        self.assertFalse(result["intakeApplied"])
        self.assertFalse(result["contextPreserved"])
        self.assertEqual(result["intakeChangedPaths"], ["GLOBAL/CONTEXT.md"])
        self.assertIn("Partial intake", (self.target / ".SYSTEMX/GLOBAL/CONTEXT.md").read_text())
        self.assertTrue((self.target / ".SYSTEMX/INSTALLATION.json").is_file())


if __name__ == "__main__":
    unittest.main()
