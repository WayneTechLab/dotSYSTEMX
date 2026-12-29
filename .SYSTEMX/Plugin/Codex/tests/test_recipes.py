"""Fixed recipe validation and real pinned-runtime workflows in disposable roots."""
import hashlib
import importlib.util
import copy
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
from types import SimpleNamespace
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


control = load("control")
recipes = load("recipes")
runtime = load("runtime")
commands = load("commands")
project_records = load("project_records")


class RecipeTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="systemx-recipes-")
        self.target = Path(self.temporary.name).resolve()
        self.records = self.target / ".SYSTEMX"
        self.records.mkdir()
        self.controller = SimpleNamespace(project=None, records=self.records, outer=self.records)

    def tearDown(self):
        self.temporary.cleanup()

    def test_catalog_exposes_only_genuine_preview_mutations(self):
        expected = {"beta.assign", "beta.access-link", "projects.add", "alpha.request",
                    "alpha.complete", "agenda.roles-upgrade"}
        self.assertEqual(set(recipes.RECIPES), expected)
        catalog = recipes.catalog()
        self.assertEqual({item["id"] for item in catalog}, expected)
        self.assertTrue(all(item["supportsApply"] and not item["readOnly"] for item in catalog))
        self.assertTrue(all(not item["runtimeStarted"] and not item["accessGranted"] for item in catalog))
        catalog[0]["fields"].clear()
        self.assertTrue(recipes.catalog()[0]["fields"])

    def test_beta_assign_fixed_argv_and_dynamic_record_dependency(self):
        payload = {"name": "RESEARCH", "task": "TASK-001"}
        result = recipes.build("beta.assign", payload, self.controller)
        self.assertEqual(result["args"], ["agent-beta", "assign", "RESEARCH", "--task", "TASK-001"])
        self.assertIn("AGENTB/.SYSTEMXB-RESEARCH/BOT.json", result["paths"])
        self.assertIn("AGENTB/BOTS.json", result["paths"])
        self.assertIn("WORK/TASKS.json", result["paths"])
        self.assertNotIn("--apply", result["args"])
        self.assertNotIn("--root", result["args"])

    def test_beta_link_carries_exact_preview_revision_only(self):
        payload = {"name": "RESEARCH", "accessDecisionId": "ACC-001"}
        plan = recipes.build("beta.access-link", payload, self.controller)
        self.assertNotIn("--expected-revision", plan["args"])
        digest = "a" * 64
        self.assertEqual(recipes.apply_args("beta.access-link", payload, {"revisionBefore": digest}),
                         ["--expected-revision", digest])
        for value in (None, {}, {"revisionBefore": "--apply"}, {"revisionBefore": "a" * 63}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                recipes.apply_args("beta.access-link", payload, value)

    def test_unknown_fields_flags_paths_and_invalid_identifiers_refused(self):
        cases = [
            ("beta.assign", {"name": "RESEARCH", "task": "TASK-001", "target": "/tmp/other"}),
            ("beta.assign", {"name": "../escape", "task": "TASK-001"}),
            ("beta.assign", {"name": "lower", "task": "TASK-001"}),
            ("beta.assign", {"name": "RESEARCH", "task": "--apply"}),
            ("beta.assign", {"name": "RESEARCH", "task": "TASK-000"}),
            ("beta.access-link", {"name": "RESEARCH", "accessDecisionId": "ACC-001/../../x"}),
            ("projects.add", {"name": "root", "kind": "general"}),
            ("projects.add", {"name": "CON", "kind": "general"}),
            ("projects.add", {"name": "Example", "kind": "other"}),
            ("projects.add", {"name": "Example", "kind": "general", "description": "--apply"}),
            ("arbitrary.shell", {"args": ["echo", "secret"]}),
        ]
        for action, payload in cases:
            with self.subTest(action=action, payload=payload), self.assertRaises(ValueError):
                recipes.build(action, payload, self.controller)

    def test_child_creation_requires_root_and_tracks_destination_presence(self):
        payload = {"name": "Example Project", "kind": "software", "description": "Retain reviewed context"}
        plan = recipes.build("projects.add", payload, self.controller)
        self.assertTrue(plan["outer"])
        self.assertEqual(plan["args"], ["projects", "add", "Example Project", "--kind", "software",
                                        "--description", "Retain reviewed context"])
        before = recipes.guard("projects.add", payload, self.controller)
        self.assertFalse(before["exists"])
        destination = self.records / "Projects/Example Project"
        destination.mkdir(parents=True)
        (destination / "private.txt").write_text("Do not read or replace")
        after = recipes.guard("projects.add", payload, self.controller)
        self.assertTrue(after["exists"])
        self.assertNotEqual(before, after)
        self.assertNotIn("private.txt", json.dumps(after))
        self.controller.project = "Already selected child"
        with self.assertRaisesRegex(ValueError, "outer root"):
            recipes.build("projects.add", payload, self.controller)

    def test_child_destination_symlink_is_refused(self):
        (self.records / "Projects").mkdir()
        (self.records / "Projects/Example").symlink_to(self.target, target_is_directory=True)
        with self.assertRaises(ValueError):
            recipes.guard("projects.add", {"name": "Example", "kind": "general"}, self.controller)

    def test_alpha_request_is_bounded_selected_context_with_source_hash_dependencies(self):
        payload = {"caller": "agent.0", "purpose": "Review the declared plan\nUse original evidence.",
                   "inputRevision": "reviewed-sha", "bots": ["autobot.rules", "autobot.design"], "task": "TASK-001"}
        plan = recipes.build("alpha.request", payload, self.controller)
        self.assertIn("AUTOBOT/Rules.MD", plan["paths"])
        self.assertIn("AUTOBOT/Design.MD", plan["paths"])
        self.assertNotIn("AUTOBOT/Data.MD", plan["paths"])
        self.assertEqual(plan["args"][-4:], ["--bot", "autobot.design", "--bot", "autobot.rules"])
        self.assertEqual(plan["args"][plan["args"].index("--purpose") + 1], payload["purpose"])
        for bots in ([], ["autobot.rules", "autobot.rules"], ["../file"], "autobot.rules", ["--apply"]):
            with self.subTest(bots=bots), self.assertRaises(ValueError):
                recipes.validate("alpha.request", {**payload, "bots": bots})

    def test_alpha_completion_tracks_fixed_references_and_requires_evidence(self):
        payload = {"requestId": "ABR-" + "a" * 20, "summary": "Bounded supplied response",
                   "responseRevision": "sha256:reviewed-result", "evidence": ["review-note.md"]}
        plan = recipes.build("alpha.complete", payload, self.controller)
        self.assertEqual(len([x for x in plan["paths"] if x.endswith(".MD")]), 11)
        self.assertEqual(plan["args"][-2:], ["--evidence", "review-note.md"])
        for evidence in ([], "note.md", ["--apply"], ["x"] * 17):
            with self.subTest(evidence=evidence), self.assertRaises(ValueError):
                recipes.validate("alpha.complete", {**payload, "evidence": evidence})

    def test_unicode_access_revision_matches_canonical_fingerprint(self):
        (self.records / "GLOBAL").mkdir()
        access = {"schemaVersion": 1, "decisions": [{"owner": "Réviseur"}]}
        (self.records / "GLOBAL/ACCESS-MATRIX.json").write_text(json.dumps(access))
        plan = recipes.build("agenda.roles-upgrade", {}, self.controller)
        expected = hashlib.sha256(json.dumps(access, sort_keys=True, ensure_ascii=False,
                                             separators=(",", ":"), allow_nan=False).encode()).hexdigest()
        self.assertEqual(plan["args"], ["agenda", "roles-upgrade", "--expected-revision", expected])

    def test_recipe_builds_do_not_execute_or_write(self):
        with mock.patch.object(runtime.TrustedRuntime, "run", side_effect=AssertionError("executed")), \
             mock.patch.object(runtime.TrustedRuntime, "prepare", side_effect=AssertionError("fetched")):
            recipes.catalog()
            recipes.build("beta.assign", {"name": "RESEARCH", "task": "TASK-001"}, self.controller)
        self.assertEqual(list(self.records.iterdir()), [])


class ChildIdentityPreviewTests(unittest.TestCase):
    def setUp(self):
        self.temporary=tempfile.TemporaryDirectory(prefix="systemx-child-identity-preview-")
        self.target=Path(self.temporary.name).resolve()/"project"
        self.records=self.target/".SYSTEMX"
        for relative in {*control.CORE_FILES,*control.HELPER_HASHES,"VERSION","AGENTS/agent.0/MEMORY.md",
                         "Projects/REGISTRY.json","templates/AGENT-MEMORY.md","CURRENT.md",
                         *("WORK/"+name for name in ("TODO.md","WORKING-ON.md","BLOCKED.md","REVIEW.md","DONE.md","CANCELLED.md"))}:
            destination=self.records/relative;destination.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(SOURCE/relative,destination)
        self.controller=control.Controller(self.target,allow_writes=True)
        self.service=commands.CommandService(self.controller,Path(self.temporary.name)/"private-state")

    def tearDown(self):
        self.temporary.cleanup()

    def preview(self):
        with mock.patch.object(self.service,"_run",return_value={"applied":False,"project":{"name":"Workbench"}}):
            return self.service.preview("projects.add",{"name":"Workbench","kind":"software"})

    def test_child_preview_contains_concrete_detached_identity_and_binds_it_into_revision(self):
        preview=self.preview()
        plan=copy.deepcopy(preview["after"]["identity"])
        self.assertEqual(plan["recordsPath"],str(self.records/"Projects/Workbench/.SYSTEMXP"))
        self.assertFalse(plan["existing"])
        self.assertEqual(plan["expectedSha256"],"absent")
        self.assertRegex(plan["record"]["projectId"],r"^[0-9a-f]{48}$")
        stored=self.service._previews[preview["previewId"]]
        self.assertEqual(stored["identityPlan"],plan)
        changed=copy.deepcopy(plan);changed["record"]["projectId"]="f"*48
        if changed==plan:changed["record"]["projectId"]="e"*48
        self.assertNotEqual(self.service._revision("projects.add",stored["payload"],changed),preview["expectedRevision"])
        preview["after"]["identity"]["record"]["projectId"]="0"*48
        self.assertEqual(stored["identityPlan"],plan)
        self.assertFalse((self.records/"Projects/Workbench").exists())
        self.assertFalse((Path(self.temporary.name)/"private-state").exists())

    def test_changed_internal_identity_candidate_is_rejected_before_apply(self):
        preview=self.preview();stored=self.service._previews[preview["previewId"]]
        stored["identityPlan"]["record"]["projectId"]="f"*48
        with mock.patch.object(self.service,"_run_guarded",side_effect=AssertionError("No worker may run")),self.assertRaises(control.ConflictError):
            self.service.apply(preview["previewId"],preview["expectedRevision"])
        self.assertFalse((self.records/"Projects/Workbench").exists())

    def test_child_identity_partial_receipt_is_propagated_at_top_level(self):
        preview=self.preview();plan=copy.deepcopy(preview["after"]["identity"])
        receipt={"applied":True,"complete":False,"partial":True,"identityPlan":plan,
                 "warnings":["Child project was created; identity needs recovery"],"project":{"name":"Workbench"}}
        with mock.patch.object(self.service,"_run_guarded",return_value=receipt):
            result=self.service.apply(preview["previewId"],preview["expectedRevision"])
        self.assertTrue(result["applied"])
        self.assertFalse(result["complete"])
        self.assertTrue(result["partial"])
        self.assertEqual(result["identityPlan"],plan)
        self.assertEqual(result["result"],receipt)
        self.assertIn("identity needs recovery",result["warnings"][0])


@unittest.skipUnless(os.environ.get("SYSTEMX_TEST_REVIEWED_STATE"), "external verified pinned-runtime cache not selected")
class ChildIdentityIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.state=Path(os.environ["SYSTEMX_TEST_REVIEWED_STATE"])
        with mock.patch.object(runtime,"urlopen",side_effect=AssertionError("Integration must use the verified offline cache")):
            cls.core=runtime.TrustedRuntime(cls.state).prepare()

    def setUp(self):
        self.temporary=tempfile.TemporaryDirectory(prefix="systemx-child-identity-integration-")
        self.target=Path(self.temporary.name).resolve()/"project"
        self.records=self.target/".SYSTEMX"
        shutil.copytree(self.core,self.records)
        self.controller=control.Controller(self.target,allow_writes=True)
        self.outer_identity=project_records.apply_identity_plan(self.controller,project_records.prepare_identity(self.records))
        self.service=commands.CommandService(self.controller,self.state)

    def tearDown(self):
        self.temporary.cleanup()

    def preview(self):
        return self.service.preview("projects.add",{"name":"Workbench","kind":"software","description":"Disposable reviewed child"})

    def test_real_gui_child_creation_commits_exact_preview_identity_and_repeated_setup_preserves_it(self):
        preview=self.preview();plan=copy.deepcopy(preview["after"]["identity"])
        self.assertFalse((self.records/"Projects/Workbench").exists())
        result=self.service.apply(preview["previewId"],preview["expectedRevision"])
        self.assertTrue(result["applied"])
        self.assertTrue(result["complete"])
        self.assertFalse(result["partial"])
        receipt=result["result"]
        self.assertTrue(receipt["applied"])
        self.assertTrue(receipt["identity"]["created"])
        self.assertEqual(receipt["identity"]["record"],plan["record"])
        self.assertNotEqual(receipt["identity"]["projectId"],self.outer_identity["projectId"])
        child=control.Controller(self.target,project="Workbench",allow_writes=True)
        path=child.records/"SYS_ID/PROJECT.systemx-id";before=path.read_bytes()
        self.assertEqual(json.loads(before),plan["record"])
        child_service=commands.CommandService(child,self.state)
        repeated=child_service.preview("identity.init",{})
        repeated_result=child_service.apply(repeated["previewId"],repeated["expectedRevision"])
        self.assertTrue(repeated_result["complete"])
        self.assertEqual(path.read_bytes(),before)
        with self.assertRaises((ValueError,control.ConflictError)):
            self.preview()
        self.assertEqual(path.read_bytes(),before)

    def test_guarded_worker_rejects_changed_reviewed_identity_before_creating_child(self):
        preview=self.preview();original=self.service._run_guarded
        def changed_plan(item):
            changed=copy.deepcopy(item)
            changed["identityPlan"]["record"]["projectId"]="e"*48
            if changed["identityPlan"]==item["identityPlan"]:
                changed["identityPlan"]["record"]["projectId"]="f"*48
            return original(changed)
        with mock.patch.object(self.service,"_run_guarded",side_effect=changed_plan),self.assertRaises(control.ConflictError):
            self.service.apply(preview["previewId"],preview["expectedRevision"])
        self.assertFalse((self.records/"Projects/Workbench").exists())
        self.assertEqual(json.loads((self.records/"Projects/REGISTRY.json").read_text())["projects"],[])

    def test_identity_failure_after_real_child_creation_returns_truthful_partial_and_exact_recovery_plan(self):
        preview=self.preview();plan=copy.deepcopy(preview["after"]["identity"])
        def worker_in_process(item):
            request={"operation":item["operation"],"payload":item["payload"],"expectedRevision":item["revision"],
                "target":str(self.controller.target),"project":self.controller.project,"stateDir":str(self.state),
                "sourceRevision":item["after"].get("revisionBefore"),"identityPlan":item["identityPlan"]}
            output=io.StringIO()
            with redirect_stdout(output):commands._guarded_worker(json.dumps(request).encode("utf-8"))
            # Capturing the CLI must leave exactly one complete final receipt.
            return json.loads(output.getvalue())
        with mock.patch.object(self.service,"_run_guarded",side_effect=worker_in_process), \
                mock.patch.object(project_records,"apply_identity_plan",side_effect=OSError("Simulated identity disk failure")):
            result=self.service.apply(preview["previewId"],preview["expectedRevision"])
        self.assertTrue(result["applied"])
        self.assertFalse(result["complete"])
        self.assertTrue(result["partial"])
        self.assertTrue(result["result"]["applied"])
        self.assertEqual(result["identityPlan"],plan)
        self.assertEqual(result["result"]["identityPlan"],plan)
        self.assertIn("identity needs recovery",result["warnings"][0])
        child=control.Controller(self.target,project="Workbench",allow_writes=True)
        self.assertTrue((child.records/"WORK/TASKS.json").is_file())
        self.assertFalse(project_records.identity_summary(child.records)["initialized"])
        recovered=project_records.apply_identity_plan(child,result["identityPlan"])
        self.assertEqual(recovered["record"],plan["record"])


@unittest.skipUnless(os.environ.get("SYSTEMX_TEST_REVIEWED_STATE"), "external verified pinned-runtime cache not selected")
class PinnedRecipeIntegrationTests(unittest.TestCase):
    def test_real_beta_alpha_and_child_preview_apply_with_preserved_custom_files(self):
        trusted = runtime.TrustedRuntime(os.environ["SYSTEMX_TEST_REVIEWED_STATE"])
        with mock.patch.object(runtime, "urlopen", side_effect=AssertionError("integration must be offline")):
            core = trusted.prepare()
            with tempfile.TemporaryDirectory(prefix="systemx-recipes-integration-") as temporary:
                target = Path(temporary).resolve() / "project"
                records = target / ".SYSTEMX"
                shutil.copytree(core, records)
                custom = records / "CUSTOM/user-settings.json"
                custom.parent.mkdir()
                custom.write_bytes(b'{"custom":"preserve"}\n')
                controller = control.Controller(target, allow_writes=True)
                def run(args, apply=False):
                    return json.loads(trusted.run(["--root", str(records), *args, *(["--apply"] if apply else [])],
                                                 project_commands=True))
                run(["autobot", "init"], apply=True)
                run(["agenda", "init"], apply=True)
                run(["agent-beta", "setup"], apply=True)
                run(["agent-beta", "bot-add", "RESEARCH"], apply=True)
                p = controller.preview("task.create", {"title": "Bounded recipe exercise", "owner": "agent.0",
                                                       "acceptance": ["Source evidence retained"]})
                controller.apply(p["previewId"], p["expectedRevision"])
                task = controller.snapshot()["tasks"][0]["id"]
                payload = {"name": "RESEARCH", "task": task}
                plan = recipes.build("beta.assign", payload, controller)
                original = (records / "AGENTB/.SYSTEMXB-RESEARCH/BOT.json").read_bytes()
                preview = run(plan["args"])
                self.assertEqual((records / "AGENTB/.SYSTEMXB-RESEARCH/BOT.json").read_bytes(), original)
                self.assertFalse(preview["applied"])
                applied = run(plan["args"], apply=True)
                self.assertTrue(applied["applied"])
                access_revision = run(["agenda", "status"])["accessRevision"]
                run(["agenda", "decision-add", "--id", "ACC-001", "--actor", "agentb:RESEARCH",
                     "--resource", "declared local files", "--action", "read", "--environment", "local",
                     "--decision", "reviewed-intent", "--owner", "Réviseur", "--policy-ref", "review-note.md",
                     "--evidence", "review-note.md", "--reviewed-at", "2026-01-01T00:00:00Z",
                     "--expected-revision", access_revision], apply=True)
                access_path = records / "GLOBAL/ACCESS-MATRIX.json"
                access = json.loads(access_path.read_text())
                # Disposable legacy fixture: existing Unicode decision retained.
                del access["roleDefaults"]
                access_path.write_text(json.dumps(access, ensure_ascii=False) + "\n")
                plan = recipes.build("agenda.roles-upgrade", {}, controller)
                before = access_path.read_bytes()
                self.assertFalse(run(plan["args"])["applied"])
                self.assertEqual(access_path.read_bytes(), before)
                self.assertTrue(run(plan["args"], apply=True)["applied"])
                upgraded = json.loads(access_path.read_text())
                self.assertEqual(upgraded["decisions"], access["decisions"])
                self.assertEqual(len(upgraded["roleDefaults"]), 20)
                link_payload = {"name": "RESEARCH", "accessDecisionId": "ACC-001"}
                plan = recipes.build("beta.access-link", link_payload, controller)
                before = (records / "AGENTB/.SYSTEMXB-RESEARCH/BOT.json").read_bytes()
                preview = run(plan["args"])
                self.assertFalse(preview["applied"])
                self.assertEqual((records / "AGENTB/.SYSTEMXB-RESEARCH/BOT.json").read_bytes(), before)
                extra = recipes.apply_args("beta.access-link", link_payload, preview)
                self.assertTrue(run([*plan["args"], *extra], apply=True)["applied"])
                self.assertEqual(json.loads((records / "AGENTB/.SYSTEMXB-RESEARCH/BOT.json").read_text())["accessDecisionId"], "ACC-001")
                request_payload = {"caller": "agent.0", "purpose": "Review bounded original evidence",
                                   "inputRevision": "source-revision", "bots": ["autobot.rules"], "task": task}
                plan = recipes.build("alpha.request", request_payload, controller)
                original = (records / "AUTOBOT/REQUESTS.json").read_bytes()
                preview = run(plan["args"])
                self.assertEqual((records / "AUTOBOT/REQUESTS.json").read_bytes(), original)
                requested = run(plan["args"], apply=True)
                complete_payload = {"requestId": requested["request"]["id"], "summary": "Original evidence reviewed",
                                    "responseRevision": "reviewed-result", "evidence": ["review-note.md"]}
                plan = recipes.build("alpha.complete", complete_payload, controller)
                preview = run(plan["args"])
                self.assertFalse(preview["applied"])
                self.assertEqual(run(plan["args"], apply=True)["request"]["state"], "complete")
                plan = recipes.build("projects.add", {"name": "Example", "kind": "software"}, controller)
                preview = run(plan["args"])
                self.assertFalse((records / "Projects/Example").exists())
                self.assertFalse(preview["applied"])
                self.assertTrue(run(plan["args"], apply=True)["applied"])
                self.assertTrue((records / "Projects/Example/.SYSTEMXP/WORK/TASKS.json").is_file())
                self.assertEqual(custom.read_bytes(), b'{"custom":"preserve"}\n')


if __name__ == "__main__":
    unittest.main()
