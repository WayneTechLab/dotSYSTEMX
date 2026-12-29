"""Typed command controls exercised only in disposable scopes."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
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


control, runtime, recipes = load("control"), load("runtime"), load("recipes")
commands = load("commands")


class CommandTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="systemx-native-commands-")
        self.base = Path(self.temporary.name).resolve()
        self.target = self.base / "project"
        self.records = self.target / ".SYSTEMX"
        self.records.mkdir(parents=True)
        for relative in {*control.CORE_FILES, *control.HELPER_HASHES, "VERSION", "AGENTS/agent.0/MEMORY.md",
                         "Projects/REGISTRY.json", "templates/AGENT-MEMORY.md", "CURRENT.md",
                         *("WORK/" + name for name in ("TODO.md", "WORKING-ON.md", "BLOCKED.md", "REVIEW.md", "DONE.md", "CANCELLED.md"))}:
            path = self.records / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(SOURCE / relative, path)
        self.controller = control.Controller(self.target, allow_writes=True)
        self.service = commands.CommandService(self.controller, self.base / "private-state")

    def tearDown(self):
        self.temporary.cleanup()

    def tree(self):
        return {p.relative_to(self.records).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in self.records.rglob("*") if p.is_file()}

    def apply(self, operation, payload):
        preview = self.service.preview(operation, payload)
        return self.service.apply(preview["previewId"], preview["expectedRevision"])

    def test_catalog_is_complete_typed_and_side_effect_free(self):
        before = self.tree()
        with mock.patch.object(runtime, "urlopen", side_effect=AssertionError("catalog fetched source")), \
             mock.patch.object(runtime.subprocess, "run", side_effect=AssertionError("catalog executed source")):
            catalog = self.service.catalog()
        self.assertEqual({row["id"] for row in catalog["families"]}, {row[0] for row in commands.FAMILIES})
        self.assertTrue({"identity", "event-log"}.issubset({row["id"] for row in catalog["families"]}))
        available = [r for r in catalog["actions"] if r["mode"] in ("read", "preview")]
        self.assertEqual({r["id"] for r in available}, set(commands.READ_OPERATIONS) | set(commands.OPERATIONS))
        self.assertEqual(len({r["id"] for r in catalog["actions"]}), len(catalog["actions"]))
        self.assertEqual(before, self.tree())
        self.assertFalse((self.base / "private-state").exists())
        self.assertTrue(all(r["mode"] in ("read", "preview", "disabled") for r in catalog["actions"]))
        self.assertEqual(next(r for r in catalog["families"] if r["id"] == "secrets")["mode"], "disabled")

    def test_agent_registration_review_apply_and_no_process(self):
        before = self.tree()
        with mock.patch.object(self.service.runtime, "run", side_effect=AssertionError("agent record executed CLI")):
            p = self.service.preview("agent.register", {"agentId": "agent.23", "role": "Native subagent: CSS review"})
            self.assertEqual(before, self.tree())
            self.assertIn("agent.23", p["memoryPreview"])
            result = self.service.apply(p["previewId"], p["expectedRevision"])
        self.assertTrue(result["applied"])
        self.assertFalse(result["executedProvider"])
        self.assertIn("agent.23", [r["id"] for r in result["snapshot"]["agents"]])
        self.assertTrue((self.records / "AGENTS/agent.23/MEMORY.md").is_file())
        with self.assertRaises(control.ConflictError):
            self.service.apply(p["previewId"], p["expectedRevision"])
        with self.assertRaisesRegex(ValueError, "already exists"):
            self.service.preview("agent.register", {"agentId": "agent.23", "role": "another"})

    def test_role_change_preserves_memory_and_history(self):
        self.apply("agent.register", {"agentId": "agent.2", "role": "Initial worker"})
        memory = (self.records / "AGENTS/agent.2/MEMORY.md").read_bytes()
        ledger = (self.records / "WORK/TASKS.json").read_bytes()
        result = self.apply("agent.role", {"agentId": "agent.2", "role": "Frontend subagent reviewer"})
        self.assertEqual(result["agent"]["role"], "Frontend subagent reviewer")
        self.assertEqual((self.records / "AGENTS/agent.2/MEMORY.md").read_bytes(), memory)
        self.assertEqual((self.records / "WORK/TASKS.json").read_bytes(), ledger)
        for identifier in ("agent.0", "agent.x", "agent.a", "../outside", "agent.01", "agent.-2"):
            with self.subTest(identifier=identifier), self.assertRaises(ValueError):
                self.service.preview("agent.role", {"agentId": identifier, "role": "Change"})

    def test_stale_memory_registry_and_template_are_refused(self):
        p = self.service.preview("agent.register", {"agentId": "agent.2", "role": "Worker"})
        path = self.records / "AGENTS/agent.2/MEMORY.md"
        path.parent.mkdir()
        path.write_text("Independent custom memory\n")
        with self.assertRaises(control.ConflictError):
            self.service.apply(p["previewId"], p["expectedRevision"])
        p = self.service.preview("agent.register", {"agentId": "agent.3", "role": "Worker"})
        (self.records / "templates/AGENT-MEMORY.md").write_text("Changed source template\n")
        with self.assertRaises(control.ConflictError):
            self.service.apply(p["previewId"], p["expectedRevision"])

    def test_readonly_and_unbound_fail_closed(self):
        service = commands.CommandService(control.Controller(self.target), self.base / "readonly")
        p = service.preview("agent.register", {"agentId": "agent.2", "role": "Worker"})
        self.assertFalse(p["canApply"])
        with self.assertRaises(control.ReadOnlyError):
            service.apply(p["previewId"], p["expectedRevision"])
        unbound = commands.CommandService(None, self.base / "unbound")
        self.assertIsNone(unbound.catalog()["scope"])
        with self.assertRaisesRegex(ValueError, "Select an existing"):
            unbound.inspect("root.status")
        with self.assertRaises(ValueError):
            commands.CommandService(self.controller, self.base / "state", allow_writes="yes")

    def test_fixed_reads_no_shell_or_secret_fields_and_bounded_output(self):
        with mock.patch.object(self.service.runtime, "run", return_value='{"rows":[]}') as run:
            result = self.service.inspect("root.roster", {"actor": "agent.0", "offset": 0, "limit": 5})
        self.assertEqual(result["result"], {"rows": []})
        argv = run.call_args.args[0]
        self.assertEqual(argv[:4], ["--root", str(self.records), "root", "roster"])
        self.assertIn("--limit", argv)
        for action, payload in (("shell", {}), ("root.status", {"argv": ["rm", "-rf"]}),
                                ("security.check", {"profile": "--apply"}),
                                ("root.roster", {"limit": True}), ("root.roster", {"limit": 51}),
                                ("root.roster", {"actor": "--root"}),
                                ("security.setup", {"secretValue": "never-accept"})):
            with self.subTest(action=action), self.assertRaises(ValueError):
                self.service.inspect(action, payload)
        with mock.patch.object(self.service.runtime, "run", return_value="x" * (commands.MAX_OUTPUT + 1)):
            with self.assertRaisesRegex(ValueError, "128 KiB"):
                self.service.inspect("root.status")

    def test_refresh_repairs_only_views_and_preserves_canonical_records(self):
        ledger = (self.records / "WORK/TASKS.json").read_bytes()
        (self.records / "CURRENT.md").write_text("Outdated view\n")
        result = self.apply("work.refresh", {})
        self.assertTrue(result["complete"])
        self.assertEqual((self.records / "WORK/TASKS.json").read_bytes(), ledger)
        self.controller.memory.validate_work(self.records)

    def security_payload(self):
        return {"accountContext": "personal", "repository": "Example/Project", "reviewScope": "root",
                "actorRole": "owner", "secretTarget": "none", "localSecretStore": "macos-keychain",
                "envHistoryReviewed": "yes", "rotationDecision": "not-applicable"}

    def test_security_setup_uses_all_answers_and_guarded_replacement(self):
        config = self.records / "local/AGENT1-CONFIG.json"
        config.parent.mkdir()
        config.write_text('{"schemaVersion":1}')
        before = config.read_bytes()
        with mock.patch.object(self.service.runtime, "run", return_value='{"changed":false}') as run:
            p = self.service.preview("security.setup", self.security_payload())
        argv = run.call_args.args[0]
        self.assertIn("--replace-existing", argv)
        self.assertEqual(argv[argv.index("--expect-sha256") + 1], hashlib.sha256(before).hexdigest())
        config.write_text('{"schemaVersion":1,"changed":true}')
        with self.assertRaises(control.ConflictError):
            self.service.apply(p["previewId"], p["expectedRevision"])
        for payload in ({}, {**self.security_payload(), "reviewScope": "project"},
                        {**self.security_payload(), "repository": "https://user:password@github.com/repo"}):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                self.service.preview("security.setup", payload)

    def test_preview_expiry_and_cross_service_refusal(self):
        p = self.service.preview("agent.register", {"agentId": "agent.2", "role": "Worker"})
        other = commands.CommandService(self.controller, self.base / "other")
        with self.assertRaises(control.ConflictError):
            other.apply(p["previewId"], p["expectedRevision"])
        self.service._previews[p["previewId"]]["deadline"] = -1
        with self.assertRaises(control.ConflictError):
            self.service.apply(p["previewId"], p["expectedRevision"])

    def test_links_never_become_agent_memory_or_revision_sources(self):
        directory = self.records / "AGENTS/agent.2"
        directory.symlink_to(self.records / "AGENTS/agent.0", target_is_directory=True)
        with self.assertRaises(ValueError):
            self.service.preview("agent.register", {"agentId": "agent.2", "role": "Worker"})
        (self.records / "ROOT").symlink_to(self.records / "AGENTS", target_is_directory=True)
        with self.assertRaises(ValueError):
            self.service.preview("root.init", {})

    def test_post_write_readback_failure_reports_saved_agent(self):
        p = self.service.preview("agent.register", {"agentId": "agent.2", "role": "Worker"})
        with mock.patch.object(self.controller, "snapshot", side_effect=ValueError("catalog unavailable")):
            result = self.service.apply(p["previewId"], p["expectedRevision"])
        self.assertTrue(result["applied"])
        self.assertFalse(result["complete"])
        self.assertTrue(result["partial"])
        self.assertIn("readback", result["warnings"][0])
        self.assertIn("agent.2", [r["id"] for r in self.controller.snapshot()["agents"]])

    def test_registry_failure_reports_orphan_memory_without_repeating_creation(self):
        p = self.service.preview("agent.register", {"agentId": "agent.2", "role": "Worker"})
        original = self.controller.memory.atomic_write
        def fail_registry(root, relative, content):
            if relative == "AGENTS/REGISTRY.json":
                raise OSError("Simulated full disk")
            return original(root, relative, content)
        with mock.patch.object(self.controller.memory, "atomic_write", side_effect=fail_registry):
            result = self.service.apply(p["previewId"], p["expectedRevision"])
        self.assertFalse(result["applied"])
        self.assertTrue(result["partial"])
        self.assertTrue((self.records / "AGENTS/agent.2/MEMORY.md").is_file())
        self.assertNotIn("agent.2", [r["id"] for r in result["snapshot"]["agents"]])

    def test_cli_apply_failure_reports_possible_partial_write(self):
        with mock.patch.object(self.service, "_run", return_value={"applied": False}):
            p = self.service.preview("root.init", {})
        with mock.patch.object(self.service, "_run_guarded", side_effect=ValueError("CLI response interrupted")):
            result = self.service.apply(p["previewId"], p["expectedRevision"])
        self.assertFalse(result["complete"])
        self.assertTrue(result["partial"])
        self.assertIn("partial writes", result["warnings"][0])

    def test_internal_worker_rejects_arbitrary_argv_and_unknown_fields(self):
        with self.assertRaisesRegex(ValueError, "Invalid guarded command fields"):
            commands._guarded_worker(json.dumps({"argv": ["sh", "-c", "forbidden"]}).encode())


@unittest.skipUnless(os.environ.get("SYSTEMX_TEST_REVIEWED_STATE"), "External reviewed runtime fixture not selected")
class ReviewedCommandIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.state = Path(os.environ["SYSTEMX_TEST_REVIEWED_STATE"])
        cls.core = runtime.TrustedRuntime(cls.state).prepare()

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="systemx-reviewed-commands-")
        self.target = Path(self.temporary.name).resolve() / "project"
        shutil.copytree(self.core, self.target / ".SYSTEMX")
        self.controller = control.Controller(self.target, allow_writes=True)
        self.service = commands.CommandService(self.controller, self.state)

    def tearDown(self):
        self.temporary.cleanup()

    def test_real_pinned_read_diagnostics_and_default_security_questionnaire(self):
        for action in ("root.status", "root.roster", "root.delta", "beta.status", "beta.validate",
                       "alpha.list", "alpha.status", "review.policy", "agenda.status", "agenda.catalog",
                       "agenda.table", "security.status", "security.check", "security.questions",
                       "session.settings", "service.status", "projects.list", "data.status", "onboard.status",
                       "workers.providers"):
            with self.subTest(action=action):
                result = self.service.inspect(action)
                self.assertEqual(result["runtimeVersion"], runtime.VERSION)
                self.assertFalse(result["executedProvider"])
                self.assertIsInstance(result["result"], (dict, list))

    def test_real_pinned_security_setup_and_root_initialization(self):
        for operation, payload in (("root.init", {}), ("security.setup", {
                "accountContext": "personal", "repository": "Example/Project", "reviewScope": "root",
                "actorRole": "owner", "secretTarget": "none", "localSecretStore": "none",
                "envHistoryReviewed": "yes", "rotationDecision": "not-applicable"})):
            with self.subTest(operation=operation):
                preview = self.service.preview(operation, payload)
                result = self.service.apply(preview["previewId"], preview["expectedRevision"])
                self.assertTrue(result["applied"])
                self.assertFalse(result["executedProvider"])
        status = self.service.inspect("security.status")["result"]
        self.assertTrue(status["configured"])
        self.assertTrue(status["registration"]["registered"])

    def test_real_guarded_worker_refuses_change_between_parent_check_and_core_lock(self):
        preview = self.service.preview("root.init", {})
        source = self.target / ".SYSTEMX/ROOT/SX-RULES.md"
        original = self.service._run_guarded
        def intervening_writer(item):
            source.write_text(source.read_text() + "\nConcurrent reviewed custom rule.\n")
            return original(item)
        with mock.patch.object(self.service, "_run_guarded", side_effect=intervening_writer):
            with self.assertRaises(control.ConflictError):
                self.service.apply(preview["previewId"], preview["expectedRevision"])
        self.assertIn("Concurrent reviewed custom rule", source.read_text())
        self.assertFalse((self.target / ".SYSTEMX/logs/root").exists())

    def test_recipe_child_creation_is_guarded_and_bound_to_outer_scope(self):
        preview = self.service.preview("projects.add", {"name": "Workbench", "kind": "software", "description": "Local test"})
        result = self.service.apply(preview["previewId"], preview["expectedRevision"])
        self.assertTrue(result["complete"])
        child = self.target / ".SYSTEMX/Projects/Workbench/.SYSTEMXP"
        self.assertTrue((child / "WORK/TASKS.json").is_file())
        self.assertEqual(json.loads((child / "WORK/TASKS.json").read_text())["tasks"], [])
        child_controller = control.Controller(self.target, project="Workbench", allow_writes=True)
        child_service = commands.CommandService(child_controller, self.state)
        with self.assertRaisesRegex(ValueError, "outer root"):
            child_service.preview("projects.add", {"name": "Nested", "kind": "software"})
        p = child_service.preview("agent.register", {"agentId": "agent.9", "role": "Child reviewer"})
        child_service.apply(p["previewId"], p["expectedRevision"])
        self.assertNotIn("agent.9", [r["id"] for r in self.controller.snapshot()["agents"]])
        self.assertIn("agent.9", [r["id"] for r in child_controller.snapshot()["agents"]])

    def test_recipe_child_destination_occupied_after_preview_preserves_files(self):
        preview = self.service.preview("projects.add", {"name": "Workbench", "kind": "software"})
        directory = self.target / ".SYSTEMX/Projects/Workbench"
        directory.mkdir()
        custom = directory / "custom.md"
        custom.write_text("Preserve this existing directory\n")
        with self.assertRaises(control.ConflictError):
            self.service.apply(preview["previewId"], preview["expectedRevision"])
        self.assertEqual(custom.read_text(), "Preserve this existing directory\n")


if __name__ == "__main__":
    unittest.main()
