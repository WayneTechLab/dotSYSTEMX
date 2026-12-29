"""Agent X/Z GUI management against disposable selected scopes only."""
import copy
from datetime import datetime, timezone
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
records = load("agent_records")


class RecordSchemaTests(unittest.TestCase):
    def test_catalog_is_local_complete_and_pure(self):
        with tempfile.TemporaryDirectory() as temporary:
            state = Path(temporary) / "state"
            with mock.patch.object(runtime, "urlopen", side_effect=AssertionError("catalog fetched")), \
                 mock.patch.object(records.subprocess, "run", side_effect=AssertionError("catalog ran code")):
                result = records.RecordActions(None, state).catalog()
            self.assertEqual({r["id"] for r in result["actions"]}, set(records.OPERATIONS) | set(records.READS))
            self.assertFalse(result["writable"])
            self.assertFalse(state.exists())
            self.assertTrue(any(row["id"] == "review.answers" and any(f["type"] == "json" for f in row["fields"]) for row in result["actions"]))

    def test_typed_payload_rejects_paths_flags_unknown_fields_and_wrong_ids(self):
        cases = [("events.close", {"id": "../../escape", "state": "complete", "note": "Done"}),
                 ("review.request", {"requestId": "R-" + "a" * 20, "argv": ["run"]}),
                 ("review.answer", {"requestId": "R-" + "a" * 20, "questionId": "Z00.01", "result": "pass"}),
                 ("review.list", {"limit": True}), ("events.list", {"offset": -1}),
                 ("review.answers", {"requestId": "R-" + "a" * 20, "answers": []})]
        for action, payload in cases:
            with self.subTest(action=action, payload=payload), self.assertRaises(ValueError):
                records._validate(action, payload)
        with self.assertRaises(ValueError):
            records._worker(json.dumps({"argv": ["sh", "-c", "forbidden"]}).encode())

    def test_readonly_unbound_and_expired_previews_refuse(self):
        service = records.RecordActions(None, Path(tempfile.gettempdir()) / "not-created")
        with self.assertRaises(ValueError):
            service.inspect("review.list", {})
        with self.assertRaises(control.ReadOnlyError):
            service.apply("0" * 32, "0" * 64)
        fake = mock.Mock(allow_writes=True)
        service = records.RecordActions(fake, Path(tempfile.gettempdir()) / "not-created")
        with self.assertRaises(control.ConflictError):
            service.apply("0" * 32, "0" * 64)
        with self.assertRaises(control.ConflictError):
            service.apply({}, "0" * 64)

    def test_malformed_apply_output_retains_unknown_partial_receipt(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary).resolve()
            controller = mock.Mock(target=base, project=None, allow_writes=True)
            service = records.RecordActions(controller, base / "state")
            def malformed(*args, **kwargs):
                kwargs["stdout"].write(b"[]\n")
                return type("Result", (), {"returncode": 0})()
            with mock.patch.object(records.subprocess, "run", side_effect=malformed):
                result = service._call("apply", "events.close", {})
            self.assertIsNone(result["applied"])
            self.assertTrue(result["partial"])
            self.assertFalse(result["complete"])
            self.assertTrue(result["warnings"])


@unittest.skipUnless(os.environ.get("SYSTEMX_TEST_REVIEWED_STATE"), "External reviewed runtime fixture not selected")
class RecordIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.state = Path(os.environ["SYSTEMX_TEST_REVIEWED_STATE"])
        cls.trusted = runtime.TrustedRuntime(cls.state)
        cls.core = cls.trusted.prepare()

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="systemx-agent-records-")
        self.base = Path(self.temporary.name).resolve()
        self.target = self.base / "code"
        self.root = self.target / ".SYSTEMX"
        shutil.copytree(self.core, self.root)
        self.trusted.run(["--root", str(self.root), "roles-init", "--apply"], project_commands=True)
        self.controller = control.Controller(self.target, allow_writes=True)
        self.subject = records.RecordActions(self.controller, self.state)

    def tearDown(self):
        self.temporary.cleanup()

    def change(self, operation, payload):
        preview = self.subject.preview(operation, payload)
        result = self.subject.apply(preview["previewId"], preview["expectedRevision"])
        self.assertTrue(result["complete"], result)
        self.assertFalse(result["executedProvider"])
        return preview, result

    def review(self, revision="source-A"):
        before = {str(p.relative_to(self.root)): hashlib.sha256(p.read_bytes()).hexdigest()
                  for p in self.root.rglob("*") if p.is_file()}
        preview = self.subject.preview("review.prepare", {"kind": "project", "subject": "Disposable review",
            "revision": revision, "evidenceRevision": "local-proof-A", "stage": "checked"})
        self.assertEqual(before, {str(p.relative_to(self.root)): hashlib.sha256(p.read_bytes()).hexdigest()
                                 for p in self.root.rglob("*") if p.is_file()})
        result = self.subject.apply(preview["previewId"], preview["expectedRevision"])
        self.assertTrue(result["complete"], result)
        return result["result"]["request"]["id"]

    def test_event_preview_has_zero_writes_and_apply_uses_exact_proposed_stamp(self):
        before = {str(p.relative_to(self.root)): hashlib.sha256(p.read_bytes()).hexdigest()
                  for p in self.root.rglob("*") if p.is_file()}
        payload = {"key": "attempt-A", "at": "2026-01-01T00:00:00Z", "actorKind": "human", "actorId": "owner",
                   "kind": "check", "stage": "checked", "summary": "Original local evidence", "revision": "rev-A", "evidence": ["fixture:proof"]}
        preview = self.subject.preview("events.add", payload)
        self.assertEqual(before, {str(p.relative_to(self.root)): hashlib.sha256(p.read_bytes()).hexdigest()
                                 for p in self.root.rglob("*") if p.is_file()})
        candidate = preview["after"]["result"]["event"]
        result = self.subject.apply(preview["previewId"], preview["expectedRevision"])
        self.assertEqual(result["result"]["event"], candidate)
        history = self.subject.inspect("events.list", {"since": "2025-12-31T00:00:00Z", "limit": 1})["result"]
        self.assertEqual(history["events"], [candidate])
        self.assertTrue(self.subject.inspect("events.validate")["result"]["valid"])
        with self.assertRaises(control.ConflictError):
            self.subject.apply(preview["previewId"], preview["expectedRevision"])

    def test_schedule_create_close_due_history_and_immutable_closure(self):
        _, created = self.change("events.schedule", {"key": "due-A", "title": "Review the evidence",
            "due": "2026-01-02T00:00:00Z", "owner": "owner"})
        identifier = created["result"]["item"]["id"]
        due = self.subject.inspect("events.due", {"asOf": "2026-12-31T00:00:00Z"})["result"]
        self.assertEqual(due["items"][0]["id"], identifier)
        self.assertFalse(due["executed"])
        _, result = self.change("events.close", {"id": identifier, "state": "complete", "note": "Evidence reviewed", "evidence": ["fixture:proof"]})
        self.assertEqual(result["result"]["item"]["state"], "complete")
        self.assertEqual(self.subject.inspect("events.schedules", {"state": "complete"})["result"]["total"], 1)
        self.assertEqual(self.subject.inspect("events.due")["result"]["total"], 0)
        with self.assertRaises(ValueError):
            self.subject.preview("events.close", {"id": identifier, "state": "cancelled", "note": "Replace closure"})

    def test_review_prepare_answer_bulk_score_read_compare_and_immutable_report(self):
        request_id = self.review()
        request = self.subject.inspect("review.request", {"requestId": request_id})["result"]["request"]
        self.assertEqual(len(request["answers"]), 100)
        self.change("review.answer", {"requestId": request_id, "questionId": "Z01.01", "result": "pass", "note": "Observed original evidence", "evidence": ["fixture:evidence-A"]})
        request = self.subject.inspect("review.request", {"requestId": request_id})["result"]["request"]
        self.assertEqual(request["answers"][0]["result"], "pass")
        request["answers"][1] = {"id": "Z01.02", "result": "partial", "note": "Bounded gap", "evidence": ["fixture:evidence-A"]}
        self.change("review.answers", {"requestId": request_id, "answers": request["answers"]})
        _, scored = self.change("review.score", {"requestId": request_id})
        report = scored["result"]["report"]
        original = (self.root / scored["result"]["reportPath"]).read_bytes()
        self.assertEqual(report["score"]["points"], 1.5)
        self.assertEqual(self.subject.inspect("review.report", {"reportId": report["id"]})["result"]["report"], report)
        self.assertTrue(self.subject.inspect("review.validate", {"id": request_id})["result"]["valid"])
        self.assertTrue(self.subject.inspect("review.validate", {"id": report["id"]})["result"]["valid"])
        request_id_2 = self.review("source-B")
        self.change("review.answer", {"requestId": request_id_2, "questionId": "Z01.01", "result": "pass", "note": "New evidence", "evidence": ["fixture:evidence-B"]})
        _, scored_2 = self.change("review.score", {"requestId": request_id_2})
        compared = self.subject.inspect("review.compare", {"beforeId": report["id"], "afterId": scored_2["result"]["report"]["id"]})["result"]
        self.assertEqual(compared["pointDelta"], -0.5)
        self.change("review.answer", {"requestId": request_id, "questionId": "Z01.01", "result": "unknown"})
        self.assertEqual((self.root / scored["result"]["reportPath"]).read_bytes(), original)
        listing = self.subject.inspect("review.list", {"limit": 2})["result"]
        self.assertEqual(listing["total"], 4)
        self.assertTrue(listing["truncated"])

    def test_stale_source_and_malformed_answers_are_refused(self):
        request_id = self.review()
        loaded = self.subject.inspect("review.request", {"requestId": request_id})["result"]
        p = self.subject.preview("review.answer", {"requestId": request_id, "questionId": "Z01.01", "result": "unknown"})
        path = self.root / ("REVIEWS/requests/" + request_id + ".json")
        request = json.loads(path.read_text())
        request["answers"][0]["note"] = "Concurrent owner note"
        path.write_text(json.dumps(request))
        with self.assertRaises(control.ConflictError):
            self.subject.apply(p["previewId"], p["expectedRevision"])
        self.assertEqual(json.loads(path.read_text())["answers"][0]["note"], "Concurrent owner note")
        with self.assertRaises(control.ConflictError):
            self.subject.preview("review.answers", {"requestId": request_id,
                "expectedSha256": loaded["sourceSha256"], "answers": loaded["request"]["answers"]})
        answers = request["answers"]
        answers[0], answers[1] = answers[1], answers[0]
        with self.assertRaises(ValueError):
            self.subject.preview("review.answers", {"requestId": request_id, "answers": answers})
        with self.assertRaises(ValueError):
            self.subject.preview("review.answer", {"requestId": request_id, "questionId": "Z01.01", "result": "pass"})

    def test_preview_race_to_lock_refuses_without_overwriting_another_writer(self):
        request_id = self.review()
        p = self.subject.preview("review.answer", {"requestId": request_id, "questionId": "Z01.01", "result": "unknown"})
        original = self.subject._call
        path = self.root / ("REVIEWS/requests/" + request_id + ".json")
        def competing_writer(mode, *args, **kwargs):
            value = json.loads(path.read_text())
            value["answers"][0]["note"] = "Writer before the worker lock"
            path.write_text(json.dumps(value))
            return original(mode, *args, **kwargs)
        with mock.patch.object(self.subject, "_call", side_effect=competing_writer):
            with self.assertRaises(control.ConflictError):
                self.subject.apply(p["previewId"], p["expectedRevision"])
        self.assertEqual(json.loads(path.read_text())["answers"][0]["note"], "Writer before the worker lock")

    def test_selected_child_is_isolated_and_linked_records_never_followed(self):
        self.trusted.run(["--root", str(self.root), "projects", "add", "Child", "--kind", "software", "--apply"], project_commands=True)
        self.trusted.run(["--root", str(self.root), "projects", "roles-init", "--project", "Child", "--apply"], project_commands=True)
        child = control.Controller(self.target, project="Child", allow_writes=True)
        service = records.RecordActions(child, self.state)
        p = service.preview("events.schedule", {"key": "child-only", "title": "Child due item", "due": "2026-12-31T00:00:00Z", "owner": "owner"})
        service.apply(p["previewId"], p["expectedRevision"])
        self.assertEqual(self.subject.inspect("events.schedules")["result"]["total"], 0)
        self.assertEqual(service.inspect("events.schedules")["result"]["total"], 1)
        path = child.records / "EVENTS/SCHEDULE.json"
        real = self.base / "outside.json"
        shutil.move(path, real)
        path.symlink_to(real)
        with self.assertRaises(ValueError):
            service.inspect("events.schedules")

    def test_readonly_expiry_and_candidate_integrity(self):
        readonly = records.RecordActions(control.Controller(self.target), self.state)
        p = readonly.preview("events.schedule", {"key": "read-only", "title": "No write", "due": "2026-12-31T00:00:00Z", "owner": "owner"})
        self.assertFalse(p["canApply"])
        with self.assertRaises(control.ReadOnlyError):
            readonly.apply(p["previewId"], p["expectedRevision"])
        p = self.subject.preview("events.schedule", {"key": "expiry", "title": "Expires", "due": "2026-12-31T00:00:00Z", "owner": "owner"})
        self.subject._previews[p["previewId"]]["candidate"] = "0" * 64
        with self.assertRaises(control.ConflictError):
            self.subject.apply(p["previewId"], p["expectedRevision"])
        self.assertEqual(self.subject.inspect("events.schedules")["result"]["total"], 0)


if __name__ == "__main__":
    unittest.main()
