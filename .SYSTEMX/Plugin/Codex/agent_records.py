"""Reviewed local Agent X/Z records, including legacy immediate-write commands.

All executable rules come from the checksum-verified release. Preview captures
the core's proposed writes without writing project files. Apply reproduces that
exact candidate under the selected scope's canonical lock before committing.
No provider, scheduler, network listener or arbitrary command is started.
"""
from __future__ import annotations

import copy
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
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
from runtime import TrustedRuntime, VERSION

MAX_INPUT = 512 * 1024
MAX_PAYLOAD = 256 * 1024
MAX_OUTPUT = 2 * 1024 * 1024
PREVIEW_SECONDS = 300
RESULTS = ("pass", "partial", "fail", "unknown", "not_applicable")
EVENT_STAGES = ("planned", "implemented", "checked", "deployed", "live_verified", "failed", "cancelled", "observed")
STAGES = ("planned", "implemented", "checked", "deployed", "live_verified")
ACTORS = ("human", "agent", "bot", "automation", "system")
KINDS = ("work", "check", "deploy", "runtime", "communication", "schedule", "review", "decision", "incident")


def field(key, label, kind="text", *, required=False, options=None, default=None, maximum=2000, minimum=None):
    value = {"key": key, "label": label, "type": kind, "required": required, "maxLength": maximum}
    if options is not None:
        value["options"] = list(options)
    if default is not None:
        value["default"] = default
    if kind == "integer":
        value.update(minimum=0 if minimum is None else minimum, maximum=maximum)
    elif kind == "lines":
        value.update(itemMaxLength=maximum, maxItems=32, maxLength=32 * (maximum + 1))
    return value


TASKS = field("tasks", "Canonical task IDs, one per line", "lines", maximum=64)
EVIDENCE = field("evidence", "Original evidence references, one per line", "lines")
PAGING = (field("limit", "Maximum rows", "integer", default=25, maximum=100, minimum=1),
          field("offset", "First row", "integer", default=0, maximum=10000))
REQUEST = field("requestId", "Review request R- ID", required=True, maximum=64)
REPORT = field("reportId", "Immutable report Z- ID", required=True, maximum=64)
EXPECTED = field("expectedSha256", "Loaded request SHA-256 (filled by the answer editor)", maximum=64)

MUTATIONS = {
    "events.add": ("events", "Record an observed or planned event", (
        field("key", "Stable event retry key", required=True, maximum=200),
        field("at", "Event time with timezone, e.g. 2026-11-06T12:00:00Z", required=True, maximum=80),
        field("actorKind", "Actor kind", "select", required=True, options=ACTORS),
        field("actorId", "Actor identity", required=True, maximum=200),
        field("kind", "Event kind", "select", required=True, options=KINDS),
        field("stage", "Evidence stage", "select", required=True, options=EVENT_STAGES),
        field("summary", "Event summary", "textarea", required=True, maximum=4000),
        field("revision", "Observed source revision", required=True, maximum=1000), TASKS, EVIDENCE)),
    "events.schedule": ("events", "Track a due item", (
        field("key", "Stable schedule retry key", required=True, maximum=200),
        field("title", "Due item title", required=True, maximum=1000),
        field("due", "Due time with timezone", required=True, maximum=80),
        field("owner", "Recorded owner", required=True, maximum=200), TASKS,
        field("externalRef", "Optional external reference", maximum=1000))),
    "events.close": ("events", "Complete or cancel a due item", (
        field("id", "Schedule SCH- ID", required=True, maximum=64),
        field("state", "Closure state", "select", required=True, options=("complete", "cancelled")),
        field("note", "Closure note", "textarea", required=True, maximum=4000), EVIDENCE)),
    "review.prepare": ("review", "Prepare an Agent Z review", (
        field("kind", "Subject kind", "select", required=True, options=("prompt", "task", "change", "project")),
        field("subject", "Stable subject identity", required=True, maximum=1000),
        field("revision", "Subject revision", required=True, maximum=1000),
        field("evidenceRevision", "Evidence revision", required=True, maximum=1000),
        field("stage", "Evidence stage", "select", required=True, options=STAGES),
        field("task", "Optional canonical TASK ID", maximum=64))),
    "review.answer": ("review", "Edit one review answer", (REQUEST, EXPECTED,
        field("questionId", "Question ID, e.g. Z01.01", required=True, maximum=16),
        field("result", "Recorded judgment", "select", required=True, options=RESULTS),
        field("note", "Evidence judgment note", "textarea", maximum=4000), EVIDENCE)),
    "review.answers": ("review", "Save the complete 100-answer review", (REQUEST, EXPECTED,
        field("answers", "Ordered 100 answers: id, result, note, evidence", "json", required=True, maximum=MAX_PAYLOAD))),
    "review.score": ("review", "Publish an immutable advisory scorecard", (REQUEST,)),
}
OPERATIONS = tuple(MUTATIONS)
READS = {
    "events.list": ("events", "Event history", (
        field("since", "Since timestamp (optional)", maximum=80),
        field("until", "Until timestamp (optional)", maximum=80),
        field("task", "Filter canonical TASK ID (optional)", maximum=64), *PAGING)),
    "events.schedules": ("events", "All due items and closure history", (
        field("state", "State", "select", options=("all", "open", "complete", "cancelled"), default="all"), *PAGING)),
    "events.due": ("events", "Due items at a selected time", (
        field("asOf", "As-of time with timezone (optional)", maximum=80), *PAGING)),
    "events.validate": ("events", "Validate event and schedule records", ()),
    "review.policy": ("review", "Fixed Agent Z policy", ()),
    "review.list": ("review", "Review requests and immutable reports", PAGING),
    "review.request": ("review", "Load a review and its 100 answers", (REQUEST,)),
    "review.report": ("review", "Load an immutable scorecard", (REPORT,)),
    "review.compare": ("review", "Compare two immutable scorecards", (
        field("beforeId", "Before report Z- ID", required=True, maximum=64),
        field("afterId", "After report Z- ID", required=True, maximum=64))),
    "review.validate": ("review", "Validate a request or scorecard", (
        field("id", "Review R- or scorecard Z- ID", required=True, maximum=64),)),
}


def _hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()


def _record_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")


def _candidate_hash(writes):
    return _hash({relative: hashlib.sha256(_record_bytes(value)).hexdigest()
                  for relative, value in writes.items()})


def _identifier(value, prefix):
    if not isinstance(value, str) or not re.fullmatch(prefix + r"-[a-f0-9]{20}", value):
        raise ValueError("Choose an exact " + prefix + " ID from the selected scope")
    return value


def _validate(action, payload):
    spec = MUTATIONS.get(action) or READS.get(action)
    if spec is None or not isinstance(payload, dict):
        raise ValueError("Unknown typed event/review action")
    fields = spec[2]
    if set(payload) - {f["key"] for f in fields}:
        raise ValueError("Unknown event/review fields")
    if len(json.dumps(payload, allow_nan=False).encode("utf-8")) > MAX_PAYLOAD:
        raise ValueError("Event/review payload exceeds 256 KiB")
    result = {}
    for f in fields:
        key = f["key"]
        value = payload.get(key, f.get("default"))
        if value is None or value == "":
            if f["required"]:
                raise ValueError(f["label"] + " is required")
            continue
        if f["type"] == "integer":
            if type(value) is not int or not f["minimum"] <= value <= f["maximum"]:
                raise ValueError(f["label"] + " exceeds its integer bounds")
        elif f["type"] == "lines":
            value = control._strings(value, f["label"], maximum=f["maxItems"], item_maximum=f["itemMaxLength"])
            if len(value) != len(set(value)):
                raise ValueError(f["label"] + " must not contain duplicate entries")
        elif f["type"] == "json":
            if not isinstance(value, list) or len(value) != 100:
                raise ValueError("The review must retain exactly 100 ordered answers")
            value = copy.deepcopy(value)
            for answer in value:
                _validate_answer(answer)
        else:
            control._text(value, f["label"], f["maxLength"])
            if f["type"] == "select" and value not in f["options"]:
                raise ValueError("Choose an advertised " + f["label"])
        result[key] = value
    for key in ("requestId",):
        if key in result:
            _identifier(result[key], "R")
    for key in ("reportId", "beforeId", "afterId"):
        if key in result:
            _identifier(result[key], "Z")
    if action == "events.close":
        _identifier(result["id"], "SCH")
    if action == "review.validate":
        _identifier(result["id"], "R" if result["id"].startswith("R-") else "Z")
    if action == "review.answer" and not re.fullmatch(r"Z(?:0[1-9]|10)\.(?:0[1-9]|10)", result["questionId"]):
        raise ValueError("Choose a question ID from Z01.01 through Z10.10")
    if "expectedSha256" in result and not re.fullmatch(r"[a-f0-9]{64}", result["expectedSha256"]):
        raise ValueError("Use the exact source SHA-256 from the loaded review")
    for key in ("task",):
        if key in result and not re.fullmatch(r"TASK-[0-9]{3,12}", result[key]):
            raise ValueError("Use a canonical TASK ID")
    if "tasks" in result and any(not re.fullmatch(r"TASK-[0-9]{3,12}", value) for value in result["tasks"]):
        raise ValueError("Use canonical TASK IDs")
    return result


def _validate_answer(answer):
    if not isinstance(answer, dict) or set(answer) != {"id", "result", "note", "evidence"}:
        raise ValueError("Every answer has exactly id, result, note and evidence")
    if not isinstance(answer["id"], str) or not re.fullmatch(r"Z(?:0[1-9]|10)\.(?:0[1-9]|10)", answer["id"]):
        raise ValueError("Invalid review question ID")
    if answer["result"] not in RESULTS:
        raise ValueError("Invalid recorded review judgment")
    control._text(answer["note"], "Answer note", 4000, empty=answer["result"] == "unknown")
    control._strings(answer["evidence"], "Answer evidence", maximum=32, item_maximum=2000,
                     required=answer["result"] in ("pass", "partial", "not_applicable"))


def _policy_path(policy):
    if not isinstance(policy, dict) or not all(key in policy for key in ("policyId", "version")):
        raise ValueError("Review policy identity is missing")
    return "REVIEWS/policies/POL-" + _hash({k: policy[k] for k in ("policyId", "version")})[:20] + ".json"


def _request_path(identifier):
    return "REVIEWS/requests/" + _identifier(identifier, "R") + ".json"


def _report_path(identifier):
    return "REVIEWS/reports/" + _identifier(identifier, "Z") + ".json"


def _dependencies(c, action, payload):
    paths = {"EVENTS/EVENTS.json", "EVENTS/SCHEDULE.json", "REVIEWS/POLICY.json"}
    if action == "review.prepare":
        policy = control._data(c.records, "REVIEWS/POLICY.json")
        subject = {"kind": payload["kind"], "id": payload["subject"], "revision": payload["revision"],
                   "evidenceRevision": payload["evidenceRevision"], "stage": payload["stage"],
                   "task": payload.get("task", "")}
        request_id = "R-" + _hash({"subject": subject, "policyHash": _hash(policy)})[:20]
        paths.update((_request_path(request_id), _policy_path(policy)))
    if "requestId" in payload:
        path = _request_path(payload["requestId"])
        paths.add(path)
        request = control._data(c.records, path)
        if not isinstance(request, dict):
            raise ValueError("The selected review request is malformed")
        paths.add(_policy_path(request.get("policy")))
        if action == "review.score":
            if not all(k in request for k in ("subject", "policy", "answers")):
                raise ValueError("The selected review request is incomplete")
            report_id = "Z-" + _hash({k: request[k] for k in ("subject", "policy", "answers")})[:20]
            paths.add(_report_path(report_id))
    for key in ("reportId", "beforeId", "afterId"):
        if key in payload:
            paths.add(_report_path(payload[key]))
    if action == "review.validate":
        paths.add(_request_path(payload["id"]) if payload["id"].startswith("R-") else _report_path(payload["id"]))
        if payload["id"].startswith("R-"):
            request = control._data(c.records, _request_path(payload["id"]))
            paths.add(_policy_path(request.get("policy") if isinstance(request, dict) else None))
    return paths


def _revision(c, action, payload):
    values = {}
    for path in sorted(_dependencies(c, action, payload)):
        raw = control._bytes(c.records, path, optional=True)
        values[path] = None if raw is None else hashlib.sha256(raw).hexdigest()
    return _hash({"canonical": c._canonical()[3], "operation": action, "payload": payload, "files": values})


def _reviewed_core(core):
    path = core / "scripts/systemx.py"
    spec = importlib.util.spec_from_file_location("_systemx_reviewed_agent_records", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["systemx"] = module
    exec(compile(path.read_bytes(), str(path), "exec"), module.__dict__)
    module.agent_x, module.agent_z = sys.modules["agent_x"], sys.modules["agent_z"]
    return module


def _evaluate(c, module, action, payload, stamp):
    """Use verified validation/transformations while capturing every write."""
    memory, records = module.project_memory, module.agent_standards
    x, z = module.agent_x, module.agent_z
    writes = {}
    before = None
    originals = (memory.coordination_lock, memory.now, memory.read_json, records.read, records.write)

    def scoped(root):
        if Path(root).resolve() != c.records:
            raise ValueError("Reviewed records attempted another project scope")

    @contextmanager
    def no_nested_lock(root, *args, **kwargs):
        scoped(root)
        yield

    def read(root, relative):
        scoped(root)
        if relative in writes:
            return copy.deepcopy(writes[relative])
        return control._data(c.records, str(relative))

    def write(root, relative, value):
        scoped(root)
        control._relative(relative)
        # Only event/schedule ledgers and schema-derived review paths can be
        # generated; the verified handlers cannot introduce arbitrary files.
        allowed = _dependencies(c, action, payload)
        if relative not in allowed:
            raise ValueError("Reviewed transformation attempted an unexpected output path")
        control._guard(c.records, relative, missing=True)
        raw = _record_bytes(value)
        if len(raw) > control.MAX_FILE_BYTES:
            raise ValueError("An event/review record would exceed the 2 MiB local panel bound")
        writes[relative] = copy.deepcopy(value)

    memory.coordination_lock, memory.now, memory.read_json = no_nested_lock, lambda: stamp, read
    records.read, records.write = read, write
    try:
        if action != "review.policy":
            records.enabled(c.records, "agent.x" if action.startswith("events.") else "agent.z")
        if action == "events.add":
            result = x.add_event(c.records, SimpleNamespace(key=payload["key"], at=payload["at"],
                actor_kind=payload["actorKind"], actor_id=payload["actorId"], kind=payload["kind"],
                stage=payload["stage"], summary=payload["summary"], revision=payload["revision"],
                task=payload.get("tasks", []), evidence=payload.get("evidence", [])))
        elif action == "events.schedule":
            result = x.add_schedule(c.records, SimpleNamespace(key=payload["key"], title=payload["title"],
                due=payload["due"], owner=payload["owner"], task=payload.get("tasks", []), external_ref=payload.get("externalRef", "")))
        elif action == "events.close":
            schedule = x.load_schedule(c.records)
            before = next((copy.deepcopy(row) for row in schedule["items"] if row["id"] == payload["id"]), None)
            result = x.close_schedule(c.records, SimpleNamespace(id=payload["id"], state=payload["state"],
                note=payload["note"], evidence=payload.get("evidence", [])))
        elif action == "review.prepare":
            result = z.prepare(c.records, SimpleNamespace(kind=payload["kind"], subject=payload["subject"],
                revision=payload["revision"], evidence_revision=payload["evidenceRevision"], stage=payload["stage"],
                task=payload.get("task"), apply=True))
        elif action in ("review.answer", "review.answers"):
            if "expectedSha256" in payload:
                raw = control._bytes(c.records, _request_path(payload["requestId"]))
                if hashlib.sha256(raw).hexdigest() != payload["expectedSha256"]:
                    raise control.ConflictError("The loaded review changed before editing; reload its current answers")
            request = z.load_request(c.records, payload["requestId"])
            if action == "review.answer":
                index = next(i for i, row in enumerate(request["answers"]) if row["id"] == payload["questionId"])
                before = copy.deepcopy(request["answers"][index])
                answer = {"id": payload["questionId"], "result": payload["result"],
                          "note": payload.get("note", ""), "evidence": payload.get("evidence", [])}
                _validate_answer(answer)
                request["answers"][index] = answer
                result = {"requestId": request["id"], "questionId": answer["id"], "answer": answer}
            else:
                before = copy.deepcopy(request["answers"])
                request["answers"] = copy.deepcopy(payload["answers"])
                result = {"requestId": request["id"], "answers": request["answers"]}
            z.validate_answers(request["answers"], request["policy"])
            write(c.records, z.request_path(request["id"]), request)
        elif action == "review.score":
            result = z.score(c.records, payload["requestId"], apply=True)
        elif action == "events.list":
            since = memory.timestamp(payload["since"]) if "since" in payload else datetime.min.replace(tzinfo=timezone.utc)
            until = memory.timestamp(payload["until"]) if "until" in payload else datetime.max.replace(tzinfo=timezone.utc)
            if since > until:
                raise ValueError("Since timestamp must not follow Until")
            rows = [row for row in x.load_events(c.records)["events"] if since <= memory.timestamp(row["at"]) <= until
                    and (not payload.get("task") or payload["task"] in row["tasks"])]
            rows.sort(key=lambda row: (memory.timestamp(row["at"]), row["id"]), reverse=True)
            result = _page(rows, payload, "events")
        elif action in ("events.schedules", "events.due"):
            rows = x.load_schedule(c.records)["items"]
            if action == "events.due":
                as_of = memory.timestamp(payload.get("asOf", stamp))
                rows = [row for row in rows if row["state"] == "open" and memory.timestamp(row["dueAt"]) <= as_of]
            elif payload.get("state", "all") != "all":
                rows = [row for row in rows if row["state"] == payload["state"]]
            rows.sort(key=lambda row: (memory.timestamp(row["dueAt"]), row["id"]))
            result = {**_page(rows, payload, "items"), "executed": False}
            if action == "events.due":
                result.update(totalDue=len(rows), asOf=as_of.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"))
        elif action == "events.validate":
            result = {"valid": True, "events": len(x.load_events(c.records)["events"]),
                      "scheduleItems": len(x.load_schedule(c.records)["items"]), "runtimeVerified": False}
        elif action == "review.policy":
            policy = control._data(c.records, "REVIEWS/POLICY.json", optional=True)
            if policy is None:
                policy = control._data(module.DEFAULTS, "config/agent-z-policy.json")
            policy = z.validate_policy(policy)
            result = {"policyHash": records.fingerprint(policy), "policy": policy}
        elif action == "review.list":
            result = _list_reviews(c, payload)
        elif action == "review.request":
            result = {"request": z.load_request(c.records, payload["requestId"]),
                      "sourceSha256": hashlib.sha256(control._bytes(c.records, _request_path(payload["requestId"]))).hexdigest()}
        elif action == "review.report":
            result = {"report": z.load_report(c.records, payload["reportId"])}
        elif action == "review.compare":
            result = z.compare(c.records, payload["beforeId"], payload["afterId"])
        elif action == "review.validate":
            record = z.load_request(c.records, payload["id"]) if payload["id"].startswith("R-") else z.load_report(c.records, payload["id"])
            result = {"valid": True, "id": record["id"], "notice": "Record integrity only; evidence authenticity requires review"}
        else:
            raise ValueError("Unknown fixed event/review operation")
    finally:
        memory.coordination_lock, memory.now, memory.read_json, records.read, records.write = originals
    return {"result": result, "before": before, "writes": writes}


def _page(rows, payload, key):
    offset, limit = payload.get("offset", 0), payload.get("limit", 25)
    return {key: rows[offset:offset + limit], "total": len(rows), "offset": offset,
            "limit": limit, "truncated": len(rows) > offset + limit,
            "nextOffset": offset + limit if len(rows) > offset + limit else None}


def _list_reviews(c, payload):
    rows = []
    for directory, prefix, kind in (("REVIEWS/requests", "R", "request"), ("REVIEWS/reports", "Z", "report")):
        folder = control._guard(c.records, directory, missing=True)
        if not folder.exists():
            continue
        if not folder.is_dir():
            raise ValueError("Review listing requires a real record directory")
        count = 0
        for path in folder.iterdir():
            count += 1
            if count > 1000:
                raise ValueError("Review listing exceeds 1000 entries; select an exact review ID")
            if re.fullmatch(prefix + r"-[a-f0-9]{20}\.json", path.name):
                relative = directory + "/" + path.name
                control._guard(c.records, relative)
                if not path.is_file():
                    raise ValueError("Review entry is not a regular file")
                rows.append({"id": path.stem, "kind": kind, "path": relative})
    rows.sort(key=lambda row: (row["kind"], row["id"]))
    page = _page(rows, payload, "reviews")
    return {**page, "requests": [row for row in page["reviews"] if row["kind"] == "request"],
            "reports": [row for row in page["reviews"] if row["kind"] == "report"]}


class RecordActions:
    def __init__(self, controller, state_dir, *, allow_writes=None):
        if allow_writes is not None and type(allow_writes) is not bool:
            raise ValueError("allow_writes must be boolean")
        self.controller = controller
        self.runtime = TrustedRuntime(state_dir)
        self.allow_writes = bool(controller and controller.allow_writes and allow_writes is not False)
        self._previews = {}
        self._lock = threading.RLock()

    def _scope(self):
        c = self.controller
        return None if c is None else {"projectRoot": str(c.target), "recordsPath": str(c.records),
                                      "kind": "project" if c.project else "root", "name": c.project or ".SYSTEMX"}

    def catalog(self):
        actions = [{"id": key, "family": row[0], "label": row[1], "fields": copy.deepcopy(list(row[2])),
                    "mode": mode, "cli": "Agent X local records" if row[0] == "events" else "Agent Z local evidence review",
                    "notice": "Local records only. Due items do not schedule jobs; scores do not accept tasks or authenticate evidence."}
                   for source, mode in ((READS, "read"), (MUTATIONS, "preview")) for key, row in source.items()]
        return {"schemaVersion": 1, "scope": self._scope(), "writable": self.allow_writes, "actions": actions,
                "families": [{"id": "events", "label": "Agent X events and due items", "mode": "native"},
                             {"id": "review", "label": "Agent Z evidence review", "mode": "native"}]}

    def _call(self, mode, action, payload, *, stamp=None, revision=None, candidate=None, remaining=None):
        c = self.controller
        if c is None:
            raise ValueError("Select an explicit project before managing events or reviews")
        c._identity()
        request = {"mode": mode, "action": action, "payload": payload,
                   "target": str(c.target), "project": c.project, "stateDir": str(self.runtime.state_dir),
                   "stamp": stamp or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                   "revision": revision, "candidateHash": candidate, "remainingSeconds": remaining,
                   "sentAt": time.time()}
        raw = json.dumps(request, allow_nan=False).encode("utf-8")
        if len(raw) > MAX_INPUT:
            raise ValueError("Event/review request exceeds its bound")
        with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as error:
            try:
                run = subprocess.run([sys.executable, "-I", "-B", str(Path(__file__).resolve()), "--worker"],
                    input=raw, stdout=output, stderr=error, shell=False, cwd=Path(__file__).resolve().parent,
                    timeout=45, check=False)
            except (OSError, subprocess.TimeoutExpired) as exc:
                if mode == "apply":
                    return {"applied": None, "complete": False, "partial": True,
                            "warnings": ["Local record apply response is uncertain; inspect records before retrying: " + str(exc)]}
                raise ValueError("Local event/review operation did not finish") from exc
            output.seek(0); error.seek(0)
            reply, failure = output.read(MAX_OUTPUT + 1), error.read(MAX_OUTPUT + 1)
        if len(reply) > MAX_OUTPUT or len(failure) > MAX_OUTPUT:
            if mode == "apply":
                return {"applied": None, "complete": False, "partial": True,
                        "warnings": ["Apply response exceeded its bound; inspect records before retrying"]}
            raise ValueError("Event/review result exceeds its 2 MiB limit")
        if run.returncode == 3:
            raise control.ConflictError("Event/review sources changed or preview expired; refresh and review again")
        if run.returncode:
            message = (failure or reply).decode("utf-8", errors="replace")[:2000]
            if mode == "apply":
                return {"applied": None, "complete": False, "partial": True,
                        "warnings": ["Local apply did not return a confirmed result; inspect before retrying: " + message]}
            raise ValueError("Local event/review operation refused: " + message)
        try:
            value = control._json(reply)
        except ValueError as exc:
            if mode == "apply":
                return {"applied": None, "complete": False, "partial": True,
                        "warnings": ["Local apply returned an unreadable response; inspect before retrying"]}
            raise ValueError("Local record response was unreadable") from exc
        if mode == "apply" and (not isinstance(value, dict)
                or type(value.get("complete")) is not bool or type(value.get("partial")) is not bool
                or (value.get("applied") is not None and type(value.get("applied")) is not bool)):
            return {"applied": None, "complete": False, "partial": True,
                    "warnings": ["Local apply returned an invalid receipt; inspect records before retrying"]}
        if not isinstance(value, dict):
            raise ValueError("Local record response must be an object")
        return value

    def inspect(self, action, payload=None):
        if action not in READS:
            raise ValueError("Unknown event/review inspection")
        values = _validate(action, {} if payload is None else payload)
        result = self._call("inspect", action, values)
        return {"action": action, "scope": self._scope(), "observedAt": datetime.now(timezone.utc).isoformat(),
                "runtimeVersion": VERSION, "result": result["result"], "executedProvider": False}

    def preview(self, operation, payload):
        with self._lock:
            if operation not in MUTATIONS:
                raise ValueError("Unknown event/review mutation")
            values = _validate(operation, payload)
            stamp = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            result = self._call("preview", operation, values, stamp=stamp)
            now = time.monotonic()
            self._previews = {key: value for key, value in self._previews.items() if value["deadline"] > now}
            if len(self._previews) >= 32:
                raise ValueError("Too many pending event/review previews")
            identifier = uuid.uuid4().hex
            self._previews[identifier] = {"operation": operation, "payload": copy.deepcopy(values), "stamp": stamp,
                "revision": result["revision"], "candidate": result["candidateHash"], "deadline": now + PREVIEW_SECONDS}
            return {"operation": operation, "previewId": identifier, "expectedRevision": result["revision"],
                    "revision": result["revision"], "scope": self._scope(), "before": result["before"],
                    "after": {"result": result["result"], "changedPaths": result["changedPaths"]},
                    "canApply": self.allow_writes and bool(result["changedPaths"]),
                    "expiresAt": datetime.fromtimestamp(time.time() + PREVIEW_SECONDS, timezone.utc).isoformat(),
                    "summary": "Apply only these reviewed local records. No job, provider or permission is activated."}

    def apply(self, preview_id, expected_revision):
        with self._lock:
            if not self.allow_writes:
                raise control.ReadOnlyError("Enable reviewed changes for this selected project first")
            if not isinstance(preview_id, str) or not re.fullmatch(r"[a-f0-9]{32}", preview_id):
                raise control.ConflictError("Invalid local event/review preview ID")
            item = self._previews.pop(preview_id, None)
            if item is None or item["deadline"] <= time.monotonic() or item["revision"] != expected_revision:
                raise control.ConflictError("Event/review preview expired, was used or has another revision")
            result = self._call("apply", item["operation"], item["payload"], stamp=item["stamp"],
                revision=item["revision"], candidate=item["candidate"], remaining=item["deadline"] - time.monotonic())
            result.update(operation=item["operation"], scope=self._scope(), executedProvider=False, accessGranted=False)
            try:
                result["snapshot"] = self.controller.snapshot()
            except (OSError, ValueError) as exc:
                result.update(complete=False, partial=True)
                result.setdefault("warnings", []).append("Record readback unavailable: " + str(exc))
            return result


def _worker(raw):
    if len(raw) > MAX_INPUT:
        raise ValueError("Request exceeds the local record worker bound")
    value = control._json(raw)
    keys = {"mode", "action", "payload", "target", "project", "stateDir", "stamp", "revision", "candidateHash", "remainingSeconds", "sentAt"}
    if not isinstance(value, dict) or set(value) != keys or value["mode"] not in ("preview", "apply", "inspect"):
        raise ValueError("Invalid fixed record worker request")
    mode, action = value["mode"], value["action"]
    if not isinstance(action, str) or action not in (READS if mode == "inspect" else MUTATIONS):
        raise ValueError("Unsupported local record action")
    payload = _validate(action, value["payload"])
    for name in ("target", "stateDir"):
        control._text(value[name], name, 4096)
        if not Path(value[name]).is_absolute():
            raise ValueError("Record worker paths must be absolute")
    if value["project"] is not None:
        control._text(value["project"], "project", 80)
    stamp = control._text(value["stamp"], "Preview timestamp", 80)
    c = control.Controller(value["target"], project=value["project"], allow_writes=mode == "apply")
    c.memory.timestamp(stamp)
    core = TrustedRuntime(value["stateDir"]).prepare()
    module = _reviewed_core(core)
    if mode == "apply":
        for key in ("revision", "candidateHash"):
            if not isinstance(value[key], str) or not re.fullmatch(r"[a-f0-9]{64}", value[key]):
                raise ValueError("Invalid reviewed record digest")
        sent, remaining = value["sentAt"], value["remainingSeconds"]
        if type(sent) not in (int, float) or type(remaining) not in (int, float):
            raise ValueError("Invalid preview lifetime")
        elapsed = time.time() - sent
        if not 0 <= elapsed < remaining <= PREVIEW_SECONDS:
            raise control.ConflictError("Record preview expired before apply")
        if not c.allow_writes:
            raise control.ReadOnlyError("Guarded record writes are unsupported on this platform")
        with c.memory.coordination_lock(c.records):
            revision = _revision(c, action, payload)
            if revision != value["revision"] or not 0 <= time.time() - sent < remaining:
                raise control.ConflictError("Record sources changed before the canonical lock")
            result = _evaluate(c, module, action, payload, stamp)
            if _candidate_hash(result["writes"]) != value["candidateHash"]:
                raise control.ConflictError("The proposed record changed after preview")
            changed = []
            try:
                for relative, record in result["writes"].items():
                    control._guard(c.records, relative, missing=True)
                    c.memory.atomic_write(c.records, relative, _record_bytes(record).decode("utf-8"))
                    changed.append(relative)
            except (OSError, ValueError) as exc:
                return {"applied": None, "complete": False, "partial": True, "changedPaths": changed,
                        "warnings": ["Local record write may be partial; inspect before retrying: " + str(exc)]}
            if action in ("review.answer", "review.answers"):
                path = _request_path(payload["requestId"])
                result["result"]["sourceSha256"] = hashlib.sha256(_record_bytes(result["writes"][path])).hexdigest()
            return {"applied": bool(changed), "complete": True, "partial": False, "warnings": [],
                    "changedPaths": changed, "result": result["result"], "appliedAt": datetime.now(timezone.utc).isoformat()}
    revision = _revision(c, action, payload)
    result = _evaluate(c, module, action, payload, stamp)
    if _revision(c, action, payload) != revision:
        raise control.ConflictError("Record sources changed during local observation")
    return {"revision": revision, "before": result["before"], "result": result["result"],
            "changedPaths": sorted(result["writes"]), "candidateHash": _candidate_hash(result["writes"])}


if __name__ == "__main__":
    if sys.argv[1:] != ["--worker"]:
        sys.exit("No arbitrary command interface is exposed")
    try:
        print(json.dumps(_worker(sys.stdin.buffer.read(MAX_INPUT + 1)), ensure_ascii=False, allow_nan=False))
    except control.ConflictError as exc:
        print("Local record conflict: " + str(exc), file=sys.stderr)
        sys.exit(3)
    except (OSError, ValueError, TypeError, KeyError, StopIteration) as exc:
        print("Local record action refused: " + str(exc), file=sys.stderr)
        sys.exit(2)
