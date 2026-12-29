"""Reference/security GUI workflows in disposable scopes, without provider calls."""
import hashlib
import csv
import importlib.util
import json
import os
from pathlib import Path
import shutil
import stat
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

PLUGIN = Path(__file__).resolve().parents[1]
SOURCE = PLUGIN.parents[1]
sys.path.insert(0, str(PLUGIN))
import control
import runtime
import references


class ReferenceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="systemx-reference-controls-")
        self.base = Path(self.temporary.name).resolve()
        self.target = self.base / "project"
        shutil.copytree(SOURCE, self.target / ".SYSTEMX", ignore=shutil.ignore_patterns("Plugin", "__pycache__"))
        self.controller = control.Controller(self.target, allow_writes=True)
        self.service = references.ReferenceService(self.controller, self.base / "state")

    def tearDown(self):
        self.temporary.cleanup()

    def test_catalog_is_typed_and_has_no_reads_downloads_or_writes(self):
        with mock.patch.object(runtime, "urlopen", side_effect=AssertionError("catalog fetched source")), \
             mock.patch.object(references.subprocess, "run", side_effect=AssertionError("catalog executed source")):
            result = self.service.catalog()
        self.assertEqual(len(result["actions"]), 14)
        self.assertEqual({row["id"] for row in result["actions"]}, set(references.READS) | set(references.OPERATIONS))
        self.assertFalse((self.base / "state").exists())
        self.assertNotIn("env-migrate", json.dumps(result))

    def test_payload_refuses_arbitrary_files_credential_aliases_and_unknown_fields(self):
        for path in ("../.env", "/tmp/.env", "passwords.txt", ".env.example", "folder\\.env", "folder//.env"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                references._validate("security.env-inventory", {"envFile": path})
        for identity in ("sk-private", "ghp_private", "github_pat_private", "AKIA_PRIVATE", "bearer-token"):
            with self.subTest(identity=identity), self.assertRaises(ValueError):
                references._validate("beta.reference-add", {"name": "DEMO", "kind": "bot", "provider": "xai", "providerIdentity": identity})
        with self.assertRaises(ValueError):
            references._validate("agenda.workbook-export", {"output": "/tmp/stolen.xlsx"})
        with self.assertRaises(ValueError):
            references._validate("beta.document-edit", {"name": "DEMO", "document": "../../AGENTS.md", "content": "test", "expectedSha256": "a" * 64})
        with self.assertRaises(ValueError):
            references._validate("alpha.context", {"bots": ["autobot.rules", "autobot.rules"]})

    def test_dotenv_and_example_cas_never_return_source_values(self):
        source = self.target / ".env"
        source.write_text("TOKEN=sentinel_never_return\n")
        with mock.patch.object(self.service, "_run", return_value={"names": ["TOKEN"], "valuesReturned": False}):
            preview = self.service.preview("security.env-sanitize", {"envFile": ".env"})
        self.assertNotIn("sentinel_never_return", json.dumps(preview))
        source.write_text("TOKEN=changed_by_other_writer\n")
        with self.assertRaises(control.ConflictError):
            self.service.apply(preview["previewId"], preview["expectedRevision"])
        with mock.patch.object(self.service, "_run", return_value={"names": ["TOKEN"]}):
            preview = self.service.preview("security.env-sanitize", {"envFile": ".env"})
        (self.target / ".env.example").write_text("USER_CUSTOM=\n")
        with self.assertRaises(control.ConflictError):
            self.service.apply(preview["previewId"], preview["expectedRevision"])

    def test_reviewed_apply_one_use_cross_session_readonly_and_expiry(self):
        payload = {"name": "DEMO", "kind": "dot", "provider": "xai", "providerIdentity": "public-bot-alias"}
        with mock.patch.object(self.service, "_run", return_value={"online": False}):
            preview = self.service.preview("beta.reference-add", payload)
        other = references.ReferenceService(self.controller, self.base / "state")
        with self.assertRaises(control.ConflictError): other.apply(preview["previewId"], preview["expectedRevision"])
        readonly = references.ReferenceService(control.Controller(self.target), self.base / "state")
        with self.assertRaises(control.ReadOnlyError): readonly.apply(preview["previewId"], preview["expectedRevision"])
        self.service._previews[preview["previewId"]]["deadline"] = 0
        with self.assertRaises(control.ConflictError): self.service.apply(preview["previewId"], preview["expectedRevision"])
        with self.assertRaises(control.ConflictError): self.service.apply(preview["previewId"], preview["expectedRevision"])

    def test_worker_failure_preserves_unknown_partial_and_no_false_success(self):
        with mock.patch.object(self.service, "_run", return_value={"sourceRevision": "a" * 64}):
            preview = self.service.preview("agenda.workbook-export", {})
        with mock.patch.object(self.service, "_run", side_effect=ValueError("Interrupted response")):
            result = self.service.apply(preview["previewId"], preview["expectedRevision"])
        self.assertIsNone(result["applied"])
        self.assertTrue(result["partial"])
        self.assertFalse(result["complete"])

    def test_worker_rejects_arbitrary_execution_and_linked_dotenv_paths(self):
        with self.assertRaises(ValueError): references._worker(b'{"argv":["sh","-c","forbidden"]}')
        (self.target / ".env").symlink_to(self.base / "outside.env")
        (self.base / "outside.env").write_text("TOKEN=private\n")
        with self.assertRaises(ValueError): self.service.inspect("security.env-inventory", {"envFile": ".env"})


@unittest.skipUnless(os.environ.get("SYSTEMX_TEST_REVIEWED_STATE"), "External reviewed runtime fixture not selected")
class ReferenceRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.state = Path(os.environ["SYSTEMX_TEST_REVIEWED_STATE"])
        cls.runtime = runtime.TrustedRuntime(cls.state)
        cls.core = cls.runtime.prepare()

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="systemx-reviewed-reference-")
        self.base = Path(self.temporary.name).resolve()
        self.target = self.base / "project"
        self.records = self.target / ".SYSTEMX"
        shutil.copytree(self.core, self.records)
        self.controller = control.Controller(self.target, allow_writes=True)
        self.service = references.ReferenceService(self.controller, self.state)

    def tearDown(self):
        self.temporary.cleanup()

    def cli(self, args):
        raw = self.runtime.run(["--root", str(self.records), *args], project_commands=True)
        try: return json.loads(raw)
        except json.JSONDecodeError: return raw

    def apply(self, action, payload):
        preview = self.service.preview(action, payload)
        result = self.service.apply(preview["previewId"], preview["expectedRevision"])
        self.assertTrue(result["complete"], result)
        return result

    def optional_setup(self):
        self.cli(["roles-init", "--apply"])
        self.cli(["autobot", "init", "--apply"])
        self.cli(["agenda", "init", "--apply"])
        self.cli(["agent-beta", "setup", "--apply"])

    def test_real_selected_context_reference_bot_and_fixed_document_edit(self):
        self.optional_setup()
        context = self.service.inspect("alpha.context", {"bots": ["autobot.rules"]})["result"]
        self.assertEqual(context["selected"], ["autobot.rules"])
        self.assertEqual(len(context["sources"]), 2)
        payload = {"name": "GROK_DEMO", "kind": "dot", "provider": "xai", "providerIdentity": "public-bot-alias"}
        preview = self.service.preview("beta.reference-add", payload)
        self.assertFalse((self.records / "AGENTB/.SYSTEMXB-GROK_DEMO").exists())
        result = self.service.apply(preview["previewId"], preview["expectedRevision"])
        self.assertTrue(result["complete"], result)
        observed = self.service.inspect("beta.inspect", {"name": "GROK_DEMO"})["result"]
        self.assertEqual(observed["metadata"]["source"], "online-reference")
        self.assertFalse(observed["metadata"]["online"])
        rules = next(row for row in observed["documents"] if row["document"] == "Rules.MD")
        path = self.records / rules["path"]
        path.chmod(0o640)
        payload = {"name": "GROK_DEMO", "document": "Rules.MD", "expectedSha256": rules["sha256"],
                   "content": "# Reviewed local BOT rules\nKeep work scoped.\n"}
        edited = self.apply("beta.document-edit", payload)
        self.assertEqual(path, self.records / edited["result"]["path"])
        self.assertIn("Keep work scoped", path.read_text())
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o640)
        raw = path.read_bytes()
        payload.update(content="Updated BOT rules\n", expectedSha256=hashlib.sha256(raw).hexdigest())
        preview = self.service.preview("beta.document-edit", payload)
        path.chmod(0o600)
        with self.assertRaises(control.ConflictError):
            self.service.apply(preview["previewId"], preview["expectedRevision"])
        self.assertEqual(path.read_bytes(), raw)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        with self.assertRaises(control.ConflictError): self.service.preview("beta.document-edit", {"name": "GROK_DEMO", "document": "Rules.MD", "expectedSha256": rules["sha256"], "content": "stale"})

    def test_real_names_only_inventory_sanitize_and_guarded_example_replacement(self):
        source = self.target / ".env"
        sentinel = "NEVER_RETURN_THE_DOTENV_VALUE_1979"
        source.write_text("TOKEN=" + sentinel + "\nSECOND=another_private_value\n")
        observed = self.service.inspect("security.env-inventory", {"envFile": ".env"})
        self.assertEqual(observed["result"]["names"], ["TOKEN", "SECOND"])
        preview = self.service.preview("security.env-sanitize", {"envFile": ".env"})
        result = self.service.apply(preview["previewId"], preview["expectedRevision"])
        self.assertTrue(result["complete"], result)
        self.assertNotIn(sentinel, json.dumps([observed, preview, result]))
        self.assertEqual(source.read_text(), "TOKEN=" + sentinel + "\nSECOND=another_private_value\n")
        self.assertIn("TOKEN=\n", (self.target / ".env.example").read_text())
        (self.target / ".env.example").write_text("OLD=\n")
        replaced = self.apply("security.env-sanitize", {"envFile": ".env", "replaceExisting": "yes"})
        self.assertTrue(replaced["result"]["changed"])
        self.assertNotIn("OLD=", (self.target / ".env.example").read_text())

    def test_real_full_questionnaire_save_read_and_core_validation(self):
        template = self.service.inspect("security.review-template", {"profile": "all-in-one"})["result"]
        self.assertEqual(template["questionCount"], 400)
        answers = template["answers"]
        review = self.service.inspect("security.review", {"profile": "all-in-one", "answers": answers})["result"]
        self.assertEqual(review["counts"]["unknown"], 400)
        self.apply("security.review-save", {"profile": "all-in-one", "answers": answers})
        saved = self.service.inspect("security.review-read", {})["result"]
        self.assertEqual(saved["record"]["answers"], answers)
        direct = self.cli(["agent-1", "review", "--answers", str(self.records / references.ANSWERS), "--profile", "all-in-one"])
        self.assertEqual(direct["counts"], review["counts"])
        bad = json.loads(json.dumps(answers))
        bad[0]["result"] = "pass"
        with self.assertRaises(ValueError): self.service.inspect("security.review", {"profile": "all-in-one", "answers": bad})

    def test_real_formula_free_workbook_and_stale_source_refusal(self):
        self.optional_setup()
        current = self.service.inspect("agenda.workbook-check", {})["result"]
        self.assertFalse(current["exists"])
        result = self.apply("agenda.workbook-export", {})
        path = self.records / references.WORKBOOK
        self.assertTrue(path.is_file())
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), result["result"]["expectedSha256"])
        self.assertTrue(self.service.inspect("agenda.workbook-check", {})["result"]["current"])
        with zipfile.ZipFile(path) as archive:
            for name in archive.namelist():
                if name.startswith("xl/worksheets/"):
                    self.assertNotIn(b"<f>", archive.read(name))
        preview = self.service.preview("agenda.workbook-export", {})
        self.cli(["agent-add", "agent.2", "--role", "New local actor"])
        with self.assertRaises(control.ConflictError): self.service.apply(preview["previewId"], preview["expectedRevision"])

    def test_real_child_environment_is_isolated_from_outer_project(self):
        self.cli(["projects", "add", "Child", "--kind", "general", "--apply"])
        child = control.Controller(self.target, project="Child", allow_writes=True)
        service = references.ReferenceService(child, self.state)
        env = child.records.parent / ".env"
        env.write_text("CHILD_NAME=private_value\n")
        self.assertEqual(service.inspect("security.env-inventory", {"envFile": ".env"})["result"]["names"], ["CHILD_NAME"])
        preview = service.preview("security.env-sanitize", {"envFile": ".env"})
        result = service.apply(preview["previewId"], preview["expectedRevision"])
        self.assertTrue(result["complete"], result)
        self.assertTrue((child.records.parent / ".env.example").exists())
        self.assertFalse((self.target / ".env.example").exists())

    def test_real_csv_roundtrip_unicode_formula_safety_and_source_preservation(self):
        self.optional_setup()
        path = self.records / "GLOBAL/ACCESS-MATRIX.json"
        access = json.loads(path.read_text())
        access["decisions"].append({"id": "ACC-001", "actor": "agent.0", "resource": "=SUM(1,2)",
            "action": "read", "environment": " +LOCAL", "decision": "gap", "owner": "@Ålice 雪",
            "policyRef": "", "evidence": ["proof/élément.txt"], "reviewedAt": "2026-11-06T12:00:00Z", "recheck": ""})
        path.write_text(json.dumps(access, ensure_ascii=False, indent=2) + "\n")
        sources = {name: (self.records / name).read_bytes() for name in references.COMMON if (self.records / name).is_file()}
        preview = self.service.preview("agenda.csv-export", {})
        self.assertEqual(preview["after"]["output"], references.CSV_EXPORT)
        self.assertFalse((self.records / references.CSV_EXPORT).exists())
        result = self.service.apply(preview["previewId"], preview["expectedRevision"])
        self.assertTrue(result["complete"], result)
        exported = self.records / references.CSV_EXPORT
        with exported.open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        decision = next(row for row in rows if row["table"] == "accessDecisions" and row["id"] == "ACC-001")
        self.assertEqual(decision["resource"], "'=SUM(1,2)")
        self.assertEqual(decision["owner"], "'@Ålice 雪")
        self.assertEqual(decision["environment"], "' +LOCAL")
        self.assertEqual(json.loads(decision["evidence"]), ["proof/élément.txt"])
        self.assertTrue(any(row["table"] == "roster" and row["actorId"] == "agent.0" for row in rows))
        self.assertEqual(len(rows), result["result"]["rows"])
        self.assertEqual(hashlib.sha256(exported.read_bytes()).hexdigest(), result["result"]["sha256"])
        self.assertEqual(sources, {name: (self.records / name).read_bytes() for name in sources})

    def test_real_csv_source_and_destination_changes_reject_stale_preview(self):
        self.optional_setup()
        preview = self.service.preview("agenda.csv-export", {})
        destination = self.records / references.CSV_EXPORT
        destination.parent.mkdir(exist_ok=True)
        destination.write_text("User-owned content\n")
        with self.assertRaises(control.ConflictError):
            self.service.apply(preview["previewId"], preview["expectedRevision"])
        self.assertEqual(destination.read_text(), "User-owned content\n")
        preview = self.service.preview("agenda.csv-export", {})
        self.cli(["agent-add", "agent.2", "--role", "Concurrent actor"])
        with self.assertRaises(control.ConflictError):
            self.service.apply(preview["previewId"], preview["expectedRevision"])
        self.assertEqual(destination.read_text(), "User-owned content\n")

    def test_real_change_between_parent_check_and_worker_lock_is_refused(self):
        self.optional_setup()
        self.apply("beta.reference-add", {"name": "DEMO", "kind": "bot", "provider": "xai", "providerIdentity": "alias"})
        observed = self.service.inspect("beta.inspect", {"name": "DEMO"})["result"]
        doc = next(row for row in observed["documents"] if row["document"] == "Rules.MD")
        preview = self.service.preview("beta.document-edit", {"name": "DEMO", "document": "Rules.MD", "expectedSha256": doc["sha256"], "content": "Reviewed text"})
        original = self.service._run
        def racing(mode, *args, **kwargs):
            if mode == "apply": (self.records / doc["path"]).write_text("Other writer wins\n")
            return original(mode, *args, **kwargs)
        with mock.patch.object(self.service, "_run", side_effect=racing):
            with self.assertRaises(control.ConflictError): self.service.apply(preview["previewId"], preview["expectedRevision"])
        self.assertEqual((self.records / doc["path"]).read_text(), "Other writer wins\n")


if __name__ == "__main__": unittest.main()
