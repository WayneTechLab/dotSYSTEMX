"""Agent 0 local controls: temporary scopes and verified-release integration."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time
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


control, runtime, coordination = load("control"), load("runtime"), load("coordination")


class CoordinationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="systemx-coordination-")
        self.base = Path(self.temporary.name).resolve()
        self.target = self.base / "project"
        self.records = self.target / ".SYSTEMX"
        for relative in {*control.CORE_FILES, *control.HELPER_HASHES, "VERSION", "Projects/REGISTRY.json",
                         "AGENTS.md", "AGENTS/agent.0/MEMORY.md", "ROOT/PLAN.json", "ROOT/MIRRORS.json"}:
            path = self.records / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(SOURCE / relative, path)
        self.controller = control.Controller(self.target, allow_writes=True)
        self.service = coordination.CoordinationService(self.controller, self.base / "private-state")

    def tearDown(self):
        self.temporary.cleanup()

    def tree(self):
        return {p.relative_to(self.target).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in self.target.rglob("*") if p.is_file()}

    def preview(self, action="coord.request", payload=None):
        payload = {"key": "request-one", "kind": "rtask", "title": "Observed request", "sourceRef": "Current user request"} if payload is None else payload
        with mock.patch.object(self.service, "_run", return_value={"applied": False, "record": {"id": "RT-" + "a" * 20}}):
            return self.service.preview(action, payload)

    def test_catalog_is_inert_bounded_and_covers_fixed_control_ids(self):
        before = self.tree()
        with mock.patch.object(runtime, "urlopen", side_effect=AssertionError("catalog fetched")), \
             mock.patch.object(runtime.subprocess, "run", side_effect=AssertionError("catalog executed")):
            catalog = self.service.catalog()
            unbound = coordination.CoordinationService(None, self.base / "absent").catalog()
        self.assertEqual({r["id"] for r in catalog["actions"]}, set(coordination.READS) | set(coordination.OPERATIONS))
        self.assertEqual(len(catalog["actions"]), 16)
        self.assertIsNone(unbound["scope"])
        self.assertFalse((self.base / "private-state").exists())
        self.assertEqual(before, self.tree())

    def test_strict_payloads_reject_shell_flags_unknown_fields_and_invalid_lists(self):
        bad = (("coord.request", {"argv": ["sh"]}),
               ("coord.packet", {"limit": True}), ("coord.packet", {"limit": 11}),
               ("coord.packet", {"tasks": ["../outside"]}),
               ("coord.delta", {"layers": ["harness", "harness"]}),
               ("onboard.plan", {"provider": "unreviewed-product"}),
               ("projects.context", {"agent": "../../other"}))
        for action, payload in bad:
            with self.subTest(action=action, payload=payload), self.assertRaises(ValueError):
                coordination.validate(action, payload)
        payload = {"key": "--apply", "kind": "rtask", "title": "Valid", "sourceRef": "Local"}
        with self.assertRaises(ValueError):
            coordination.validate("coord.request", payload)
        with self.assertRaises(ValueError):
            coordination._guarded_worker(json.dumps({"argv": ["sh"]}).encode())

    def test_read_fixed_root_records_never_fetches_or_mutates(self):
        before = self.tree()
        with mock.patch.object(self.service.runtime, "run", side_effect=AssertionError("fixed records called CLI")):
            result = self.service.inspect("coord.records")
        self.assertEqual(result["result"]["ROOT/PLAN.json"]["requests"], [])
        self.assertFalse(result["executedProvider"])
        self.assertEqual(before, self.tree())
        with self.assertRaises(ValueError):
            self.service.inspect("coord.request")

    def test_stale_revision_and_one_use_preview_are_refused(self):
        p = self.preview()
        path = self.records / "ROOT/PLAN.json"
        path.write_bytes(path.read_bytes() + b"\n")
        with mock.patch.object(self.service, "_run_guarded", side_effect=AssertionError("stale command executed")):
            with self.assertRaises(control.ConflictError):
                self.service.apply(p["previewId"], p["expectedRevision"])
        with self.assertRaises(control.ConflictError):
            self.service.apply(p["previewId"], p["expectedRevision"])

    def test_readonly_expiry_cross_service_and_unbound_fail_closed(self):
        readonly = coordination.CoordinationService(control.Controller(self.target), self.base / "state")
        with mock.patch.object(readonly, "_run", return_value={}):
            p = readonly.preview("projects.refresh", {})
        self.assertFalse(p["canApply"])
        with self.assertRaises(control.ReadOnlyError):
            readonly.apply(p["previewId"], p["revision"])
        p = self.preview()
        other = coordination.CoordinationService(self.controller, self.base / "state")
        with self.assertRaises(control.ConflictError):
            other.apply(p["previewId"], p["revision"])
        self.service._previews[p["previewId"]]["deadline"] = time.monotonic() - 1
        with self.assertRaises(control.ConflictError):
            self.service.apply(p["previewId"], p["revision"])
        with self.assertRaises(ValueError):
            coordination.CoordinationService(None, self.base / "state").inspect("coord.records")

    def test_linked_root_records_never_become_inputs(self):
        path = self.records / "ROOT/PLAN.json"
        path.unlink()
        path.symlink_to(self.records / "ROOT/MIRRORS.json")
        with self.assertRaises(ValueError):
            self.service.inspect("coord.records")

    def test_existing_root_instructions_are_not_read_or_replaced(self):
        path = self.target / "AGENTS.md"
        path.write_bytes(b"\xffprivate-existing-instructions\x00")
        with mock.patch.object(self.service, "_run", return_value={"state": "existing", "preserved": True}):
            p = self.service.preview("onboard.bridge", {})
        self.assertFalse(p["canApply"])
        with self.assertRaises(ValueError):
            self.service.apply(p["previewId"], p["revision"])
        self.assertEqual(path.read_bytes(), b"\xffprivate-existing-instructions\x00")

    def test_unknown_partial_receipt_does_not_claim_success(self):
        p = self.preview()
        with mock.patch.object(self.service, "_run_guarded", side_effect=ValueError("Interrupted reply")):
            result = self.service.apply(p["previewId"], p["revision"])
        self.assertIsNone(result["applied"])
        self.assertFalse(result["complete"])
        self.assertTrue(result["partial"])
        self.assertIn("before retrying", result["warnings"][0])


@unittest.skipUnless(os.environ.get("SYSTEMX_TEST_REVIEWED_STATE"), "External reviewed runtime fixture not selected")
class ReviewedCoordinationIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.state = Path(os.environ["SYSTEMX_TEST_REVIEWED_STATE"])
        cls.core = runtime.TrustedRuntime(cls.state).prepare()

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="systemx-reviewed-coordination-")
        self.target = Path(self.temporary.name).resolve() / "project"
        shutil.copytree(self.core, self.target / ".SYSTEMX")
        self.records = self.target / ".SYSTEMX"
        self.controller = control.Controller(self.target, allow_writes=True)
        self.service = coordination.CoordinationService(self.controller, self.state)

    def tearDown(self):
        self.temporary.cleanup()

    def apply(self, operation, payload):
        before = {p.relative_to(self.records).as_posix(): p.read_bytes() for p in self.records.rglob("*") if p.is_file()}
        p = self.service.preview(operation, payload)
        self.assertEqual(before, {p.relative_to(self.records).as_posix(): p.read_bytes() for p in self.records.rglob("*") if p.is_file()})
        result = self.service.apply(p["previewId"], p["expectedRevision"])
        self.assertTrue(result["applied"], result)
        self.assertTrue(result["complete"], result)
        self.assertFalse(result["executedProvider"])
        return result["result"]

    def task(self, controller=None, title="Bounded work"):
        c = controller or self.controller
        p = c.preview("task.create", {"title": title, "owner": "agent.0", "acceptance": ["Original evidence retained"]})
        return c.apply(p["previewId"], p["revision"])["after"]["id"]

    def test_actual_root_request_node_binding_observation_card_and_packets(self):
        task = self.task()
        request = self.apply("coord.request", {"key": "origin-one", "kind": "rtask", "title": "User outcome", "sourceRef": "Current user request"})["record"]["id"]
        self.apply("coord.node", {"key": "node-one", "kind": "task", "title": "Bounded plan", "request": request, "tasks": [task]})
        binding = self.apply("coord.bind", {"key": "binding-one", "layer": "harness", "channel": "codex", "item": "local-item", "tasks": [task]})["record"]["id"]
        self.apply("coord.observe", {"key": "observation-one", "binding": binding, "rawState": "complete", "state": "completed", "revision": "source-001", "evidence": ["Original retained result"]})
        self.apply("coord.card", {"key": "card-one", "request": request, "tasks": [task], "provider": "codex", "tool": "local-reader", "purpose": "Inspect selected evidence", "inputRevision": "source-001", "permissionBoundary": "Selected local references only", "stopCondition": "Stop when retained result is available", "expectedEvidence": ["Reviewed original source"]})
        packet = self.service.inspect("coord.packet", {"tasks": [task], "limit": 1})["result"]
        self.assertEqual(packet["tasks"][0]["id"], task)
        self.assertEqual(packet["tasks"][0]["status"], "todo")
        self.assertFalse(packet["taskAccepted"])
        self.assertEqual(len(self.service.inspect("coord.records")["result"]["ROOT/MIRRORS.json"]["observations"]), 1)
        self.assertTrue(self.service.inspect("coord.delta", {"tasks": [task], "layers": ["harness"]})["result"])
        self.assertTrue(self.service.inspect("coord.roster", {"rowLimit": 1, "decisionLimit": 1})["result"]["rows"])

    def test_actual_project_status_refresh_validation_and_child_context_isolation(self):
        self.task(title="Outer work stays outer")
        self.assertTrue(self.service.inspect("projects.validate")["result"]["valid"])
        refreshed = self.apply("projects.refresh", {})
        self.assertEqual(refreshed["status"]["scope"], "root")
        self.assertTrue((self.records / "SYNC/STATUS.json").is_file())
        self.service.runtime.run(["--root", str(self.records), "projects", "add", "Child", "--apply"], project_commands=True)
        child = control.Controller(self.target, project="Child", allow_writes=True)
        self.task(child, "Only the selected child")
        selected = coordination.CoordinationService(child, self.state)
        context = selected.inspect("projects.context")["result"]["text"]
        self.assertIn("Only the selected child", context)
        self.assertNotIn("Outer work stays outer", context)
        p = selected.preview("projects.refresh", {})
        result = selected.apply(p["previewId"], p["revision"])
        self.assertEqual(result["result"]["status"]["scope"], "Child")
        self.assertTrue(selected.inspect("projects.validate")["result"]["valid"])
        with self.assertRaises(ValueError):
            selected.preview("onboard.bridge", {})

    def test_actual_onboarding_plan_and_exclusive_instruction_bridge(self):
        plan = self.service.inspect("onboard.plan", {"provider": "codex-cli", "surface": "codex", "accountContext": "personal", "credentialConsumer": "local-cli", "credentialClass": "none"})["result"]
        self.assertFalse(plan["runtimeStarted"])
        status = self.service.inspect("onboard.bridge-status")["result"]
        self.assertEqual(status["state"], "absent")
        result = self.apply("onboard.bridge", {})
        self.assertTrue(result["applied"])
        original = (self.target / "AGENTS.md").read_bytes()
        self.assertIn(b".SYSTEMX/AGENTS.md", original)
        preview = self.service.preview("onboard.bridge", {})
        self.assertFalse(preview["canApply"])
        with self.assertRaises(ValueError):
            self.service.apply(preview["previewId"], preview["revision"])
        self.assertEqual(original, (self.target / "AGENTS.md").read_bytes())

    def test_actual_worker_rechecks_revision_after_parent_check(self):
        payload = {"key": "guarded-race", "kind": "rtask", "title": "Should not be retained", "sourceRef": "Local test"}
        p = self.service.preview("coord.request", payload)
        original = self.service._run_guarded
        def racing_writer(item):
            path = self.records / "ROOT/PLAN.json"
            path.write_bytes(path.read_bytes() + b"\n")
            return original(item)
        with mock.patch.object(self.service, "_run_guarded", side_effect=racing_writer):
            with self.assertRaises(control.ConflictError):
                self.service.apply(p["previewId"], p["revision"])
        self.assertEqual(json.loads((self.records / "ROOT/PLAN.json").read_text())["requests"], [])


if __name__ == "__main__":
    unittest.main()
