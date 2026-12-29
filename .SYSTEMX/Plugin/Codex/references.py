"""Typed local Alpha/Beta/Agent1/Agenda controls for the native panel.

Only the SHA-verified runtime is executable. Project files remain fixed-path
reference data. Dotenv values never leave the isolated worker; migrations to
remote secret stores are intentionally outside these local operations.
"""
from __future__ import annotations

import copy
import csv
from contextlib import contextmanager, redirect_stdout
from datetime import datetime, timezone
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import uuid

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import control
from runtime import TrustedRuntime

MAX_INPUT = 256 * 1024
MAX_OUTPUT = 1024 * 1024
MAX_DOCUMENT = 128 * 1024
PREVIEW_SECONDS = 300
WORKBOOK = "local/ACCESS-MATRIX-current.xlsx"
CSV_EXPORT = "local/ACCESS-MATRIX-current.csv"
ANSWERS = "local/AGENT1-ANSWERS.json"
PROFILES = ("all-in-one", "app", "webapp", "code", "cloud", "device")
AUTOBOTS = tuple("autobot." + n.lower() for n in ("Design", "Soul", "Memory", "Rules", "Research", "Brand", "Media", "Tokens", "Data", "Archive"))
BOT_DOCUMENTS = ("README.md", "MEMORY.md", "Rules.MD")
OPERATIONS = ("beta.reference-add", "beta.document-edit", "security.env-sanitize", "security.review-save", "agenda.workbook-export", "agenda.csv-export")
READS = ("alpha.context", "alpha.request-status", "beta.inspect", "security.env-inventory", "security.review", "security.review-read", "security.review-template", "agenda.workbook-check")


def _field(key, label, kind="text", required=True, options=None, default=None, maximum=2000):
    value = {"key": key, "label": label, "type": kind, "required": required, "maxLength": maximum}
    if options is not None: value["options"] = list(options)
    if default is not None: value["default"] = default
    return value


PROFILE = _field("profile", "Questionnaire profile", "select", options=PROFILES, default="all-in-one")
ENV = _field("envFile", "Contained dotenv source path (names only)", maximum=512)
NAME = _field("name", "BOT / DOT name", maximum=32)
ANSWER_FIELD = _field("answers", "Questionnaire answers (IDs, result and relative evidence references only)", "json", maximum=196608)
ACTIONS = (
    ("alpha.context", "autobots", "Load selected AUTOBOT context", "read", (_field("bots", "Selected AUTOBOT IDs", "lines", options=AUTOBOTS),)),
    ("alpha.request-status", "autobots", "Inspect an AUTOBOT request", "read", (_field("requestId", "ABR request ID (optional)", required=False, maximum=64),)),
    ("beta.inspect", "bots", "Inspect BOT identity, rules and memory", "read", (NAME,)),
    ("beta.reference-add", "bots", "Add a provider-reference BOT / DOT", "preview", (NAME, _field("kind", "Instance kind", "select", options=("bot", "dot")), _field("provider", "Provider name (no credentials)", maximum=32), _field("providerIdentity", "Non-secret account or BOT alias", maximum=128), _field("accessDecisionId", "Reviewed ACC access reference (optional)", required=False, maximum=64))),
    ("beta.document-edit", "bots", "Edit a BOT reference document", "preview", (NAME, _field("document", "Fixed BOT document", "select", options=BOT_DOCUMENTS), _field("content", "Document content", "textarea", maximum=MAX_DOCUMENT), _field("expectedSha256", "Current source SHA-256 from Inspect BOT", maximum=64))),
    ("security.env-inventory", "security", "Inspect dotenv key names", "read", (ENV,)),
    ("security.env-sanitize", "security", "Create a names-only dotenv example", "preview", (ENV, _field("replaceExisting", "Replace an existing example after review", "select", options=("no", "yes"), default="no"))),
    ("security.review-template", "security", "Create an unanswered questionnaire", "read", (PROFILE,)),
    ("security.review", "security", "Validate questionnaire answers", "read", (PROFILE, ANSWER_FIELD)),
    ("security.review-save", "security", "Save reviewed questionnaire answers locally", "preview", (PROFILE, ANSWER_FIELD)),
    ("security.review-read", "security", "Read saved local questionnaire answers", "read", ()),
    ("agenda.workbook-check", "access", "Check Access Matrix workbook freshness", "read", ()),
    ("agenda.workbook-export", "access", "Export the local Access Matrix workbook", "preview", ()),
    ("agenda.csv-export", "access", "Export the local Access Matrix CSV", "preview", ()),
)
INDEX = {row[0]: row for row in ACTIONS}
COMMON = ("AUTOBOT/CATALOG.json", "AUTOBOT/AGENTA.MD", "AUTOBOT/REQUESTS.json", "AUTOBOT/AGENDA.json", "GLOBAL/ACCESS-MATRIX.json", "GLOBAL/ACCESS-DECISION-RULES.json", "AUTOBOT/AGENDA-SETTINGS.json", "AGENTB/BOTS.json", "local/AGENT1-CONFIG.json", ANSWERS)


def _hash(raw):
    return hashlib.sha256(raw).hexdigest()


def _fingerprint(value):
    return _hash(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode())


def _text(value, label, maximum=2000, empty=False):
    value = control._text(value, label, maximum, empty=empty)
    if len(value.encode()) > maximum:
        raise ValueError(label + " exceeds its UTF-8 limit")
    return value


def _name(value):
    value = _text(value, "BOT name", 32)
    if not re.fullmatch(r"[A-Z][A-Z0-9_]{0,31}", value):
        raise ValueError("Choose an uppercase BOT_NAME")
    return value


def _dotenv(value):
    value = _text(value, "Dotenv source", 512)
    if "\\" in value or ":" in value or value.startswith("/") or any(p in ("", ".", "..") for p in value.split("/")):
        raise ValueError("Dotenv source must be a contained relative path")
    path = PurePosixPath(value)
    if not re.fullmatch(r"\.env(?:\.[A-Za-z0-9_.-]+)?", path.name) or path.name == ".env.example":
        raise ValueError("Choose a dotenv source, not an arbitrary file or its example")
    return value


def _validate(action, payload):
    if action not in INDEX or not isinstance(payload, dict):
        raise ValueError("Unknown local reference action")
    fields = INDEX[action][4]
    allowed = {f["key"] for f in fields}
    if set(payload) - allowed:
        raise ValueError("Unknown reference action fields")
    value = {}
    for field in fields:
        key = field["key"]
        item = payload.get(key, field.get("default", ""))
        if item == "" and not field["required"]:
            value[key] = ""; continue
        if field["type"] == "json":
            if not isinstance(item, list) or len(item) > 400:
                raise ValueError("Answers must be a bounded JSON array, not a file path")
            try:
                size = len(json.dumps(item, ensure_ascii=False, allow_nan=False).encode())
            except (TypeError, ValueError, UnicodeError, RecursionError) as exc:
                raise ValueError("Answers must contain valid bounded JSON data") from exc
            if size > 196608:
                raise ValueError("Answers exceed the local questionnaire bound")
            value[key] = copy.deepcopy(item)
        elif field["type"] == "lines":
            if not isinstance(item, list) or not 1 <= len(item) <= 10 or any(not isinstance(x, str) for x in item) or len(set(item)) != len(item) or any(x not in AUTOBOTS for x in item):
                raise ValueError("Choose distinct fixed AUTOBOT IDs")
            value[key] = list(item)
        else:
            value[key] = _text(item, field["label"], field["maxLength"], empty=key == "content")
            if field["type"] == "select" and item not in field["options"]:
                raise ValueError("Choose an advertised " + field["label"])
    if "name" in value: _name(value["name"])
    if "envFile" in value: _dotenv(value["envFile"])
    if action == "beta.reference-add":
        if not re.fullmatch(r"[a-z][a-z0-9-]{0,31}", value["provider"]):
            raise ValueError("Use a short lowercase provider name")
        identity = value["providerIdentity"]
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9._@:-]{0,127}", identity) or identity.lower().startswith(("sk-", "sk_", "ghp_", "github_pat_", "xoxb-", "xoxp-", "glpat-", "akia", "bearer")):
            raise ValueError("Provider identity must be a non-secret alias")
        if value["accessDecisionId"] and not re.fullmatch(r"ACC-[0-9]{3,12}", value["accessDecisionId"]):
            raise ValueError("Choose a reviewed ACC ID")
    if "expectedSha256" in value and not re.fullmatch(r"[0-9a-f]{64}", value["expectedSha256"]):
        raise ValueError("Use the inspected document SHA-256")
    if value.get("requestId") and not re.fullmatch(r"ABR-[0-9a-f]{20}", value["requestId"]):
        raise ValueError("Use a valid retained ABR request ID")
    return value


class ReferenceService:
    def __init__(self, controller, state_dir, *, allow_writes=None):
        if allow_writes is not None and type(allow_writes) is not bool:
            raise ValueError("allow_writes must be boolean")
        self.controller = controller
        self.runtime = TrustedRuntime(state_dir)
        self.allow_writes = bool(controller and controller.allow_writes and allow_writes is not False)
        self._lock = threading.RLock(); self._previews = {}

    def _controller(self):
        if self.controller is None: raise ValueError("Select an existing project first")
        self.controller._identity()
        return self.controller

    def _scope(self):
        c = self.controller
        return None if c is None else {"projectRoot": str(c.target), "recordsPath": str(c.records), "kind": "project" if c.project else "root", "name": c.project or ".SYSTEMX"}

    def catalog(self):
        return {"schemaVersion": 1, "scope": self._scope(), "writable": self.allow_writes,
                "actions": [{"id": row[0], "family": row[1], "label": row[2], "mode": row[3], "fields": copy.deepcopy(list(row[4])), "cli": row[0], "notice": "Local reference data only; no provider connection, secret upload or access grant."} for row in ACTIONS],
                "families": []}

    def _revision(self, action, payload):
        c = self._controller()
        paths = list(COMMON)
        if action.startswith("alpha.") or action in ("agenda.workbook-export", "agenda.csv-export"):
            paths += ["AUTOBOT/" + n + ".MD" for n in ("Design", "Soul", "Memory", "Rules", "Research", "Brand", "Media", "Tokens", "Data", "Archive")]
        if action.startswith("beta."):
            name = _name(payload["name"])
            paths += ["AGENTB/.SYSTEMXB-" + name + "/" + n for n in ("BOT.json", *BOT_DOCUMENTS)]
        if action == "agenda.workbook-export": paths.append(WORKBOOK)
        if action == "agenda.csv-export": paths.append(CSV_EXPORT)
        state = {}
        for path in paths:
            raw = control._bytes(c.records, path, optional=True)
            state[path] = None if raw is None else _hash(raw)
        if "envFile" in payload:
            project = c.records.parent if c.project else c.target
            for path in (payload["envFile"], str(PurePosixPath(payload["envFile"]).parent / ".env.example")):
                raw = control._bytes(project, path, optional=True)
                state["project:" + path] = None if raw is None else _hash(raw)
        return _fingerprint({"canonical": c._canonical()[3], "files": state})

    def _run(self, mode, action, payload, revision=None, source_revision=None):
        c = self._controller()
        message = {"mode": mode, "action": action, "payload": payload, "target": str(c.target), "project": c.project,
                   "stateDir": str(self.runtime.state_dir), "expectedRevision": revision, "sourceRevision": source_revision}
        raw = json.dumps(message, ensure_ascii=False, allow_nan=False).encode()
        if len(raw) > MAX_INPUT: raise ValueError("Reference request exceeds its bound")
        with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
            try:
                process = subprocess.run([sys.executable, "-I", "-B", str(Path(__file__).resolve()), "--local-reference"], input=raw,
                                         stdout=output, stderr=errors, shell=False, cwd=Path(__file__).resolve().parent, timeout=45, check=False)
            except subprocess.TimeoutExpired as exc:
                raise ValueError("Local reference operation exceeded 45 seconds; inspect current records before retrying") from exc
            output.seek(0); errors.seek(0)
            result, error = output.read(MAX_OUTPUT + 1), errors.read(4001)
        if len(result) > MAX_OUTPUT: raise ValueError("Reference response exceeds the local panel bound")
        if process.returncode == 3: raise control.ConflictError("Selected reference records changed; refresh and review again")
        if process.returncode: raise ValueError("Local reference operation refused: " + error.decode(errors="replace").strip()[:2000])
        value = control._json(result)
        if not isinstance(value, dict): raise ValueError("Local reference response must be a structured object")
        return value

    def inspect(self, action, payload=None):
        if action not in READS: raise ValueError("Unknown reference inspection")
        payload = _validate(action, {} if payload is None else payload)
        with self._lock:
            revision = self._revision(action, payload)
            result = self._run("inspect", action, payload)
            if self._revision(action, payload) != revision: raise control.ConflictError("References changed during inspection")
            return {"action": action, "scope": self._scope(), "observedAt": datetime.now(timezone.utc).isoformat(), "result": result, "executedProvider": False, "valuesReturned": False if action.startswith("security.env-") else None}

    def preview(self, operation, payload):
        if operation not in OPERATIONS: raise ValueError("Unknown reviewed reference operation")
        payload = _validate(operation, payload)
        with self._lock:
            revision = self._revision(operation, payload)
            after = self._run("preview", operation, payload)
            if self._revision(operation, payload) != revision: raise control.ConflictError("References changed during preview")
            now = time.monotonic()
            self._previews = {k: v for k, v in self._previews.items() if v["deadline"] > now}
            if len(self._previews) >= 32: raise ValueError("Too many pending reference previews")
            identifier = uuid.uuid4().hex
            self._previews[identifier] = {"operation": operation, "payload": payload, "revision": revision, "after": after, "deadline": now + PREVIEW_SECONDS}
            return {"previewId": identifier, "operation": operation, "expectedRevision": revision, "revision": revision, "scope": self._scope(), "before": None, "after": after,
                    "canApply": self.allow_writes, "expiresAt": datetime.fromtimestamp(time.time() + PREVIEW_SECONDS, timezone.utc).isoformat(),
                    "summary": "Review the exact selected-scope local change. Provider connections and real permissions stay unchanged."}

    def apply(self, preview_id, expected_revision):
        with self._lock:
            if not self.allow_writes: raise control.ReadOnlyError("Enable reviewed writes for this selected scope first")
            if not isinstance(preview_id, str) or not re.fullmatch(r"[0-9a-f]{32}", preview_id):
                raise control.ConflictError("Invalid reference preview ID")
            item = self._previews.pop(preview_id, None)
            if item is None or item["deadline"] <= time.monotonic() or item["revision"] != expected_revision:
                raise control.ConflictError("Reference preview expired, was consumed, or revision differs")
            if self._revision(item["operation"], item["payload"]) != expected_revision:
                raise control.ConflictError("Selected references changed after preview")
            result = {"operation": item["operation"], "applied": True, "complete": True, "partial": False, "warnings": [], "executedProvider": False, "accessGranted": False}
            try:
                result["result"] = self._run("apply", item["operation"], item["payload"], expected_revision, item["after"].get("sourceRevision"))
                if type(result["result"].get("applied")) is bool:
                    result["applied"] = result["result"]["applied"]
                elif result["result"].get("alreadyCurrent") is True:
                    result["applied"] = False
            except control.ConflictError: raise
            except (OSError, ValueError) as exc:
                result.update(applied=None, complete=False, partial=True, warnings=[str(exc) + ". Inspect current local files before retrying; partial writes may exist."])
            try: result["snapshot"] = self._controller().snapshot()
            except (OSError, ValueError) as exc:
                result.update(complete=False, partial=True); result["warnings"].append("Readback needs review: " + str(exc))
            return result


def _review(module, payload):
    questions = module.security_agent1.questions(module.DEFAULTS, payload["profile"])
    expected = {q["id"] for category in questions["categories"] for q in category["questions"]}
    answers = payload["answers"]
    if len(answers) != len(expected): raise ValueError("Provide exactly one answer per selected question")
    counts = {key: 0 for key in ("pass", "fail", "unknown", "na")}; seen = set(); flagged = []
    for row in answers:
        if not isinstance(row, dict) or set(row) != {"id", "result", "evidence"}: raise ValueError("Answer fields must be id, result and evidence")
        identifier, result, evidence = row["id"], row["result"], row["evidence"]
        if not isinstance(identifier, str) or identifier not in expected or identifier in seen or not isinstance(result, str) or result not in counts: raise ValueError("Invalid or duplicate question ID/result")
        if not isinstance(evidence, list) or len(evidence) > 10: raise ValueError("Evidence must be a bounded relative-reference list")
        for ref in evidence:
            _text(ref, "Evidence reference", 300)
            if PurePosixPath(ref).is_absolute() or ".." in PurePosixPath(ref).parts or "\\" in ref or ":" in ref or any(ord(ch) < 32 for ch in ref): raise ValueError("Use contained relative evidence references only")
            if ref.lower().startswith(("sk-", "sk_", "ghp_", "github_pat_", "xoxb-", "xoxp-", "glpat-", "akia", "bearer")):
                raise ValueError("Evidence must reference a document, never contain a credential")
        if result != "unknown" and not evidence: raise ValueError("Pass, fail and N/A answers require evidence")
        counts[result] += 1; seen.add(identifier)
        if result in ("fail", "unknown"): flagged.append(identifier)
    return {"agent": "agent.1", "mode": "warning-only", "profile": payload["profile"], "questionsSelected": len(expected), "questionsAnswered": len(answers), "counts": counts, "flaggedQuestionIDs": flagged[:25], "flaggedTotal": len(flagged), "overallVerdict": "requires_review" if flagged else "evidence_recorded", "evidenceAuthenticity": "not_verified", "automaticFixes": False}


def _csv_export(module, c, *, apply=False, source_revision=None):
    """Export one UTF-8 CSV containing the canonical tables and complete roster.

    Table/row columns identify the source table. A union of its fixed columns
    retains one row per source record; list-valued cells use JSON text. Every
    untrusted cell receives the core's spreadsheet-formula escaping. Sources
    remain unchanged and only this fixed ignored local path can be written.
    """
    table = module.agenda_access.table(c.records, format="json")
    roster = module.root_coordination.roster(c.records)
    groups = [("roleDefaults", table["roleColumns"], table["roleRows"]),
              ("accessDecisions", table["accessColumns"], table["accessRows"]),
              ("agenda", table["agendaColumns"], table["agendaRows"]),
              ("settings", table["settingColumns"], table["settingRows"]),
              ("decisionRules", table["decisionRuleColumns"], table["decisionRuleRows"]),
              ("roster", list(roster["rows"][0]) if roster["rows"] else [], roster["rows"])]
    revision = _fingerprint({"tables": table, "rosterRevision": roster["sourceRevision"]})
    if apply and source_revision != revision:
        raise control.ConflictError("CSV source tables changed after preview")
    columns = ["table", "row"]
    for _name, names, _rows in groups:
        columns.extend(name for name in names if name not in columns)
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=columns, lineterminator="\n")
    writer.writeheader()
    counts = {}
    for name, names, rows in groups:
        counts[name] = len(rows)
        for index, row in enumerate(rows, 1):
            record = {"table": name, "row": str(index)}
            for column in names:
                value = row[column]
                if isinstance(value, (list, dict)):
                    value = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
                record[column] = module.agenda_access._csv_cell(value)
            writer.writerow(record)
    raw = output.getvalue().encode("utf-8")
    if len(raw) > 512 * 1024:
        raise ValueError("CSV exceeds the native local export bound")
    before = control._bytes(c.records, CSV_EXPORT, optional=True)
    current = before == raw
    result = {"format": "csv", "output": CSV_EXPORT, "localPath": str(c.records / CSV_EXPORT),
              "rows": sum(counts.values()), "columns": columns, "tableCounts": counts,
              "sourceRevision": revision, "sha256": _hash(raw),
              "actualSha256": _hash(before) if before is not None else None,
              "exists": before is not None, "current": current, "wouldChange": not current,
              "applied": False, "formulaSafe": True, "sourceRecordsChanged": False}
    if apply and not current:
        control._guard(c.records, CSV_EXPORT, missing=True)
        c.memory.atomic_write(c.records, CSV_EXPORT, raw.decode("utf-8"))
        if control._bytes(c.records, CSV_EXPORT) != raw:
            raise control.ConflictError("CSV export readback differed; inspect the local file")
        result.update(applied=True, exists=True, current=True, actualSha256=_hash(raw))
    return result


def _dispatch(module, c, action, payload, *, apply=False, source_revision=None):
    root = c.records
    if action == "alpha.context": return module.autobots.context(root, payload["bots"])
    if action == "alpha.request-status":
        args = ["--root", str(c.outer)] + (["projects"] if c.project else []) + ["autobot", "status"]
        if payload["requestId"]: args.append(payload["requestId"])
        if c.project: args += ["--project", c.project]
        with redirect_stdout(io.StringIO()) as output: code = module.main(args)
        if code: raise ValueError("AUTOBOT status was refused")
        return control._json(output.getvalue().encode())
    if action.startswith("beta."):
        if action == "beta.reference-add":
            return module.agent_beta.add_bot(root, payload["name"], payload["kind"], apply=apply, source="online-reference", provider=payload["provider"], provider_identity=payload["providerIdentity"], access_decision_id=payload["accessDecisionId"])
        bots = module.agent_beta.load_bots(root)
        entry = next((r for r in bots["bots"] if r["name"] == payload["name"]), None)
        if entry is None: raise ValueError("Select an existing BOT / DOT")
        relative = "AGENTB/.SYSTEMXB-" + payload["name"]
        if action == "beta.inspect":
            documents = []
            for name in BOT_DOCUMENTS:
                raw = control._bytes(root, relative + "/" + name)
                if len(raw) > MAX_DOCUMENT: raise ValueError("BOT document exceeds the fixed editor bound")
                documents.append({"document": name, "path": relative + "/" + name, "sha256": _hash(raw), "content": raw.decode()})
            return {"entry": entry, "metadata": control._data(root, relative + "/BOT.json"), "documents": documents, "online": False}
        path = relative + "/" + payload["document"]
        raw, signature = control._bytes(root, path, with_document_signature=True)
        if _hash(raw) != payload["expectedSha256"]: raise control.ConflictError("BOT document changed; inspect it again")
        revision = _fingerprint(signature)
        if apply and source_revision != revision:
            raise control.ConflictError("BOT document or its permissions changed after review")
        content = payload["content"].encode()
        result = {"path": path, "before": {"sha256": _hash(raw), "content": raw.decode()},
                  "after": {"sha256": _hash(content), "content": payload["content"]},
                  "sourceRevision": revision, "applied": apply and content != raw}
        if result["applied"]:
            control._replace_document(root, path, content, signature)
        return result
    if action == "security.env-inventory": return module.security_agent1.env_inventory(root, payload["envFile"])
    if action == "security.env-sanitize":
        args = SimpleNamespace(env_file=payload["envFile"], apply=False, replace_existing=payload["replaceExisting"] == "yes", expect_sha256=None)
        preview = module.security_agent1.env_sanitize(root, args)
        if not apply: return preview
        args.apply = True; args.expect_sha256 = preview["existingSHA256"]
        return module.security_agent1.env_sanitize(root, args)
    if action == "security.review-template":
        questions = module.security_agent1.questions(module.DEFAULTS, payload["profile"])
        return {"profile": payload["profile"], "answers": [{"id": q["id"], "result": "unknown", "evidence": []} for cat in questions["categories"] for q in cat["questions"]], "questionCount": questions["questionCount"], "categories": questions["categories"], "mode": "warning-only"}
    if action == "security.review-read":
        record = control._data(root, ANSWERS, optional=True)
        review = None
        if record is not None:
            if not isinstance(record, dict) or set(record) != {"profile", "answers"}:
                raise ValueError("Saved answers have unsupported fields; preserve the file for manual review")
            normalized = _validate("security.review-save", record)
            review = _review(module, normalized)
        return {"path": ANSWERS, "record": record, "review": review, "saved": record is not None}
    if action in ("security.review", "security.review-save"):
        summary = _review(module, payload)
        if action == "security.review": return summary
        raw = (json.dumps({"profile": payload["profile"], "answers": payload["answers"]}, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode()
        result = {"path": ANSWERS, "sha256": _hash(raw), "review": summary, "answers": payload["answers"], "applied": apply}
        if apply:
            control._guard(root, ANSWERS, missing=True); c.memory.atomic_write(root, ANSWERS, raw.decode())
        return result
    if action == "agenda.workbook-check": return module.agenda_access.workbook_check(root, WORKBOOK)
    if action == "agenda.workbook-export":
        preview = module.agenda_access.workbook_check(root, WORKBOOK)
        if apply and preview["sourceRevision"] != source_revision: raise control.ConflictError("Workbook source changed after preview")
        args = SimpleNamespace(output=WORKBOOK, expected_revision=source_revision or preview["sourceRevision"], apply=apply)
        result = module.agenda_access.workbook_export(root, args)
        return {**result, "localPath": str(root / WORKBOOK)}
    if action == "agenda.csv-export": return _csv_export(module, c, apply=apply, source_revision=source_revision)
    raise ValueError("Unknown reference operation")


def _worker(raw):
    if len(raw) > MAX_INPUT: raise ValueError("Reference request exceeds bound")
    value = control._json(raw)
    fields = {"mode", "action", "payload", "target", "project", "stateDir", "expectedRevision", "sourceRevision"}
    if not isinstance(value, dict) or set(value) != fields: raise ValueError("Invalid local reference request")
    mode, action = value["mode"], value["action"]
    if mode not in ("inspect", "preview", "apply") or action not in INDEX or (mode == "inspect") != (action in READS): raise ValueError("Invalid reference mode/action")
    payload = _validate(action, value["payload"])
    c = control.Controller(value["target"], project=value["project"], allow_writes=mode == "apply")
    service = ReferenceService(c, value["stateDir"])
    core = service.runtime.prepare()
    path = core / "scripts/systemx.py"
    spec = importlib.util.spec_from_file_location("_systemx_reviewed_reference_core", path)
    module = importlib.util.module_from_spec(spec); sys.modules["systemx"] = module
    exec(compile(path.read_bytes(), str(path), "exec"), module.__dict__)
    if mode != "apply": return _dispatch(module, c, action, payload)
    revision = value["expectedRevision"]
    if not c.allow_writes or not isinstance(revision, str) or not re.fullmatch(r"[0-9a-f]{64}", revision): raise control.ReadOnlyError("Guarded reference writes unavailable")
    original = module.project_memory.coordination_lock
    @contextmanager
    def selected_lock(root, *args, **kwargs):
        if Path(root).resolve() != c.records.resolve(): raise ValueError("Reference operation attempted another scope lock")
        yield
    with original(c.records):
        if service._revision(action, payload) != revision: raise control.ConflictError("References changed before acquiring canonical lock")
        module.project_memory.coordination_lock = selected_lock
        try: return _dispatch(module, c, action, payload, apply=True, source_revision=value["sourceRevision"])
        finally: module.project_memory.coordination_lock = original


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"): stream.reconfigure(encoding="utf-8")
    if sys.argv[1:] != ["--local-reference"]: sys.exit("No arbitrary execution interface")
    try:
        print(json.dumps(_worker(sys.stdin.buffer.read(MAX_INPUT + 1)), ensure_ascii=False, allow_nan=False))
    except control.ConflictError as exc:
        print("Local reference conflict: " + str(exc), file=sys.stderr); sys.exit(3)
    except (OSError, ValueError, TypeError) as exc:
        print("Local reference refused: " + str(exc), file=sys.stderr); sys.exit(2)
