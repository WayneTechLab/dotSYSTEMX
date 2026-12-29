"""Control-plane behavior tests, confined to disposable project copies."""
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import tempfile
import threading
import time
import unittest
from unittest import mock

PLUGIN = Path(__file__).resolve().parents[1]
SOURCE = PLUGIN.parents[1]
spec = importlib.util.spec_from_file_location("_systemx_codex_test_control", PLUGIN / "control.py")
control = importlib.util.module_from_spec(spec)
spec.loader.exec_module(control)


class ControlTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="systemx-codex-control-")
        self.project = Path(self.temporary.name) / "project"
        self.records = self.project / ".SYSTEMX"
        self.records.mkdir(parents=True)
        self.files = [
            *control.CORE_FILES, "VERSION", "AGENTS/agent.0/MEMORY.md", "CURRENT.md",
            *("WORK/" + name for name in ("TODO.md", "WORKING-ON.md", "BLOCKED.md", "REVIEW.md", "DONE.md", "CANCELLED.md")),
            "Projects/REGISTRY.json", *control.HELPER_HASHES,
            "AUTOBOT/CATALOG.json", "AUTOBOT/AGENDA.json", "AUTOBOT/AGENDA-SETTINGS.json",
            "GLOBAL/ACCESS-MATRIX.json", "scripts/onboarding.py",
        ]
        self.copy_records(self.records)

    def tearDown(self):
        self.temporary.cleanup()

    def copy_records(self, destination, minimal=False):
        selected = ([*control.CORE_FILES, "AGENTS/agent.0/MEMORY.md", "CURRENT.md",
                     *("WORK/" + name for name in ("TODO.md", "WORKING-ON.md", "BLOCKED.md", "REVIEW.md", "DONE.md", "CANCELLED.md"))]
                    if minimal else self.files)
        for relative in selected:
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(SOURCE / relative, target)

    def controller(self, project=None, writes=True):
        return control.Controller(self.project, project=project, allow_writes=writes)

    def apply(self, controller, operation, payload):
        preview = controller.preview(operation, payload)
        return controller.apply(preview["previewId"], preview["revision"])

    def create(self, controller, title="A bounded task", **kwargs):
        return self.apply(controller, "task.create", {
            "title": title, "acceptance": ["The original evidence supports the result"],
            "nextAction": "Inspect the selected source", **kwargs})

    def update(self, controller, task_id, **kwargs):
        return self.apply(controller, "task.update", {"taskId": task_id, **kwargs})

    def write_json(self, relative, value, records=None):
        (records or self.records).joinpath(relative).write_text(json.dumps(value, indent=2) + "\n")

    def tree(self):
        return {p.relative_to(self.records).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in self.records.rglob("*") if p.is_file()}

    def test_readonly_snapshot_and_preview_do_not_write(self):
        before = self.tree()
        c = self.controller(writes=False)
        snapshot = c.snapshot()
        self.assertEqual(snapshot["tasks"], [])
        self.assertFalse(snapshot["scope"]["writable"])
        self.assertEqual(len(snapshot["autobots"]), 10)
        self.assertEqual(len(snapshot["roleDefaults"]), 20)
        self.assertEqual(len(snapshot["providers"]), 20)
        self.assertEqual(snapshot["botWorkspaces"], [])
        p = c.preview("task.create", {"title": "Preview", "acceptance": ["Reviewed"]})
        self.assertIsNone(p["before"])
        self.assertEqual(p["after"]["status"], "todo")
        self.assertEqual(before, self.tree())
        with self.assertRaises(control.ReadOnlyError):
            c.apply(p["previewId"], p["revision"])
        self.assertEqual(before, self.tree())

    def test_named_bot_metadata_is_bounded_and_separate_from_autobots(self):
        (self.records / "AGENTB").mkdir()
        self.write_json("AGENTB/BOTS.json", {"schemaVersion": 1, "bots": [
            {"name": "TEST_BOT", "kind": "dot", "path": "AGENTB/.SYSTEMXB-TEST_BOT",
             "unusedPrivateField": "not-a-public-workspace-field"}]})
        before = self.tree()
        snapshot = self.controller(writes=False).snapshot()
        self.assertEqual(snapshot["botWorkspaces"], [
            {"name": "TEST_BOT", "kind": "dot", "path": "AGENTB/.SYSTEMXB-TEST_BOT"}])
        self.assertEqual(len(snapshot["autobots"]), 10)
        self.assertNotIn("unusedPrivateField", json.dumps(snapshot))
        self.assertEqual(before, self.tree())
        self.write_json("AGENTB/BOTS.json", {"schemaVersion": 1, "bots": [
            {"name": "TEST_BOT", "kind": "dot", "path": "../other-project"}]})
        with self.assertRaisesRegex(ValueError, "workspace metadata"):
            self.controller(writes=False).snapshot()

    def test_create_generates_canonical_views(self):
        c = self.controller()
        result = self.create(c)
        self.assertTrue(result["applied"])
        task = result["snapshot"]["tasks"][0]
        self.assertEqual(task["id"], "TASK-001")
        self.assertEqual(task["owner"], "agent.0")
        self.assertEqual(task["status"], "todo")
        self.assertEqual(len(task["history"]), 1)
        self.assertIn("TASK-001", (self.records / "WORK/TODO.md").read_text())
        c.memory.validate_work(self.records)

    def test_normal_review_and_acceptance(self):
        c = self.controller()
        task = self.create(c)["after"]["id"]
        with self.assertRaises(ValueError):
            self.update(c, task, status="done", reviewer="user", evidence=["proof"])
        self.update(c, task, status="in_progress", nextAction="Perform the bounded check")
        self.update(c, task, status="needs_review", evidence=["check-log"])
        with self.assertRaises(ValueError):
            self.update(c, task, status="done")
        final = self.update(c, task, status="done", reviewer="user")
        self.assertEqual(final["after"]["reviewedBy"], "user")
        self.assertEqual(final["after"]["evidence"], ["check-log"])
        self.assertEqual(final["after"]["nextAction"], "")
        c.memory.validate_work(self.records)

    def test_blocker_and_cancellation_reason(self):
        c = self.controller()
        task = self.create(c)["after"]["id"]
        with self.assertRaises(ValueError):
            self.update(c, task, status="blocked")
        self.update(c, task, status="blocked", blocker="Need an owner decision")
        with self.assertRaises(ValueError):
            self.update(c, task, status="cancelled")
        final = self.update(c, task, status="cancelled", note="Owner cancelled this task")
        self.assertEqual(final["after"]["blocker"], "")
        self.assertEqual(final["after"]["nextAction"], "")
        reopened = self.update(c, task, status="todo")
        self.assertEqual(reopened["after"]["status"], "todo")
        self.assertEqual(len(reopened["after"]["history"]), 4)

    def test_dependency_readiness_and_registered_owner(self):
        c = self.controller()
        dependency = self.create(c)["after"]["id"]
        task = self.create(c, dependsOn=[dependency])["after"]["id"]
        with self.assertRaises(ValueError):
            self.update(c, task, status="in_progress", nextAction="Work")
        with self.assertRaises(ValueError):
            self.create(c, owner="agent.999")
        self.assertEqual(len(c.snapshot()["tasks"]), 2)

    def test_focus_and_clear(self):
        c = self.controller()
        task = self.create(c)["after"]["id"]
        result = self.apply(c, "focus.set", {"objective": "Review one outcome", "taskIds": [task], "checkpoint": "", "clear": False})
        self.assertEqual(result["snapshot"]["focus"]["taskIds"], [task])
        self.assertIn("Review one outcome", (self.records / "CURRENT.md").read_text())
        with self.assertRaises(ValueError):
            c.preview("focus.set", {"objective": "x", "taskIds": ["TASK-999"]})
        self.apply(c, "focus.set", {"clear": True})
        self.assertEqual(c.snapshot()["focus"]["objective"], "")
        self.assertEqual(len(c.snapshot()["tasks"]), 1)

    def test_focus_checkpoint_is_contained_and_existing(self):
        c = self.controller()
        for checkpoint in ("../private.md", "/tmp/private.md", "README.md", "MEMORY/sessions/README.md", "MEMORY/sessions/missing.md"):
            with self.assertRaises(ValueError):
                c.preview("focus.set", {"objective": "x", "checkpoint": checkpoint})
        p = self.records / "MEMORY/sessions/checkpoint.md"
        p.parent.mkdir(parents=True)
        p.write_text("Observed facts and next action\n")
        result = self.apply(c, "focus.set", {"objective": "Continue", "checkpoint": "MEMORY/sessions/checkpoint.md"})
        self.assertEqual(result["snapshot"]["focus"]["checkpoint"], "MEMORY/sessions/checkpoint.md")

    def test_revision_conflict_does_not_create_duplicate(self):
        c = self.controller()
        p = c.preview("task.create", {"title": "Preview", "acceptance": ["Reviewed"]})
        self.write_json("WORK/FOCUS.json", {"schemaVersion": 1, "objective": "Changed by another writer",
                                         "taskIds": [], "checkpoint": "", "updatedAt": c.memory.now()})
        with self.assertRaises(control.ConflictError):
            c.apply(p["previewId"], p["revision"])
        self.assertEqual(c.snapshot()["tasks"], [])
        with self.assertRaises(control.ConflictError):
            c.apply(p["previewId"], p["revision"])

    def test_preview_revision_includes_plan(self):
        c = self.controller()
        p = c.preview("task.create", {"title": "Preview", "acceptance": ["Reviewed"]})
        path = self.records / "PLAN/MASTER-PLAN.md"
        path.write_text(path.read_text() + "\nAn observed plan revision.\n")
        with self.assertRaises(control.ConflictError):
            c.apply(p["previewId"], p["revision"])

    def test_preview_one_use_expiry_and_wrong_revision(self):
        c = self.controller()
        p = c.preview("task.create", {"title": "Preview", "acceptance": ["Reviewed"]})
        with self.assertRaises(control.ConflictError):
            c.apply(p["previewId"], "0" * 64)
        with self.assertRaises(control.ConflictError):
            c.apply(p["previewId"], p["revision"])
        p = c.preview("task.create", {"title": "Preview", "acceptance": ["Reviewed"]})
        c._previews[p["previewId"]]["deadline"] = time.monotonic() - 1
        with self.assertRaises(control.ConflictError):
            c.apply(p["previewId"], p["revision"])
        self.assertEqual(c.snapshot()["tasks"], [])

    def test_concurrent_same_preview_only_applies_once(self):
        c = self.controller()
        p = c.preview("task.create", {"title": "Preview", "acceptance": ["Reviewed"]})
        outcomes = []
        def apply():
            try:
                c.apply(p["previewId"], p["revision"])
                outcomes.append("applied")
            except control.ConflictError:
                outcomes.append("refused")
        threads = [threading.Thread(target=apply) for _ in range(2)]
        for t in threads:t.start()
        for t in threads:t.join()
        self.assertCountEqual(outcomes, ["applied", "refused"])
        self.assertEqual(len(c.snapshot()["tasks"]), 1)

    def test_view_failure_reports_committed_canonical_data(self):
        c = self.controller()
        p = c.preview("task.create", {"title": "One task", "acceptance": ["Reviewed"]})
        with mock.patch.object(c.memory, "refresh", side_effect=OSError("Fixture generated view unavailable")):
            result = c.apply(p["previewId"], p["revision"])
        self.assertTrue(result["applied"])
        self.assertIn("do not repeat task creation", result["warning"])
        self.assertEqual(len(result["snapshot"]["tasks"]), 1)
        with self.assertRaises(control.ConflictError):
            c.apply(p["previewId"], p["revision"])

    def test_unknown_operations_fields_and_bounds_refused(self):
        c = self.controller()
        for operation, payload in [
            ("shell.run", {"command": "echo unsafe"}),
            ("task.create", {"title": "x", "acceptance": ["ok"], "command": "unsafe"}),
            ("task.update", {"taskId": "TASK-001", "title": "Unsupported edit"}),
            ("task.create", {"title": "x" * 301, "acceptance": ["ok"]}),
            ("task.create", {"title": "x", "acceptance": []}),
            ("task.create", {"title": "x", "acceptance": ["\x00"]}),
            ("focus.set", {"objective": "x", "clear": "false"}),
            ("focus.set", {"objective": "x" * 601}),
        ]:
            with self.assertRaises(ValueError, msg=str((operation, payload))):
                c.preview(operation, payload)
        self.assertEqual(c.snapshot()["tasks"], [])

    def test_empty_optional_update_fields_are_unselected(self):
        c = self.controller()
        task = self.create(c)["after"]["id"]
        result = self.update(c, task, status="", owner="", reviewer="", note="Observed a useful fact")
        self.assertEqual(result["after"]["owner"], "agent.0")
        self.assertEqual(result["after"]["reviewedBy"], "")

    def test_helper_tamper_never_executes_target_code(self):
        flag = self.project / "MUST_NOT_EXIST"
        helper = self.records / "scripts/project_memory.py"
        helper.write_text(helper.read_text() + "\nopen(" + repr(str(flag)) + ", 'w').write('unsafe')\n")
        with self.assertRaises(ValueError):
            self.controller()
        self.assertFalse(flag.exists())

    def test_provider_catalog_is_data_only(self):
        flag = self.project / "MUST_NOT_EXIST"
        catalog = self.records / "scripts/onboarding.py"
        catalog.write_text(catalog.read_text() + "\nopen(" + repr(str(flag)) + ", 'w').write('unsafe')\n")
        snapshot = self.controller().snapshot()
        self.assertEqual(len(snapshot["providers"]), 20)
        self.assertFalse(flag.exists())

    def test_never_reads_dotenv_values(self):
        sentinel = "private-value-7d520fc7-89bc-4b7a-bc32-5a2bc4d12a6f"
        (self.project / ".env").write_text("EXAMPLE_KEY=" + sentinel)
        snapshot = self.controller().snapshot()
        self.assertNotIn(sentinel, json.dumps(snapshot))

    def test_link_and_hardlink_records_refused(self):
        path = self.records / "WORK/TASKS.json"
        outside = self.project / "outside.json"
        shutil.copyfile(path, outside)
        path.unlink()
        path.symlink_to(outside)
        with self.assertRaises(ValueError):
            self.controller()
        path.unlink()
        os.link(outside, path)
        with self.assertRaises(ValueError):
            self.controller()

    def test_oversized_record_refused(self):
        (self.records / "WORK/TASKS.json").write_bytes(b" " * (control.MAX_FILE_BYTES + 1))
        with self.assertRaises(ValueError):
            self.controller()

    def test_child_isolation_and_no_inherited_decisions(self):
        child = self.records / "Projects/Example/.SYSTEMXP"
        self.copy_records(child, minimal=True)
        self.write_json("Projects/REGISTRY.json", {"schemaVersion": 1, "projects": [
            {"name": "Example", "path": "Projects/Example", "records": "Projects/Example/.SYSTEMXP", "kind": "software"}]})
        root_access = json.loads((self.records / "GLOBAL/ACCESS-MATRIX.json").read_text())
        root_access["decisions"] = [{"id": "ACC-001", "privateRootData": "do-not-inherit"}]
        self.write_json("GLOBAL/ACCESS-MATRIX.json", root_access)
        root = self.controller()
        selected = self.controller(project="Example")
        result = self.create(selected)
        self.assertEqual(result["snapshot"]["scope"]["kind"], "project")
        self.assertEqual(result["snapshot"]["accessDecisions"], [])
        self.assertNotIn("do-not-inherit", json.dumps(result["snapshot"]))
        self.assertEqual(len(selected.snapshot()["tasks"]), 1)
        self.assertEqual(root.snapshot()["tasks"], [])
        with self.assertRaises(ValueError):
            self.controller(project="../Example")
        with self.assertRaises(ValueError):
            self.controller(project="Other")

    def test_managed_defaults_are_pinned_and_state_changes_conflict(self):
        version = (self.records / "VERSION").read_text().strip()
        defaults = self.records / ".systemx/releases" / version
        for relative in [*control.HELPER_HASHES, "VERSION", "scripts/onboarding.py"]:
            p = defaults / relative
            p.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(self.records / relative, p)
        self.write_json("INSTALLATION.json", {"schemaVersion": 2, "activeVersion": version})
        c = self.controller()
        self.assertEqual(c.snapshot()["scope"]["defaultsPath"], str(defaults.resolve()))
        self.write_json("INSTALLATION.json", {"schemaVersion": 2, "activeVersion": version, "autoUpdate": "manual"})
        with self.assertRaises(control.ConflictError):
            c.snapshot()

    def test_native_windows_write_gate(self):
        c = self.controller()
        c.platform_writes = False
        c.allow_writes = False
        p = c.preview("task.create", {"title": "Preview", "acceptance": ["Reviewed"]})
        with self.assertRaises(control.ReadOnlyError):
            c.apply(p["previewId"], p["revision"])


if __name__ == "__main__":
    unittest.main()
