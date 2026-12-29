"""Typed, selected-scope Agent 0 and project controls for the native panel.

Catalog reads are inert. Explicit CLI inspection/preview uses the verified
release; apply holds its canonical lock through CAS and a fixed CLI operation.
No supplied command, executable, source path, or remote connector is accepted.
"""
from __future__ import annotations

import copy
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
import time
import uuid

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import control
from runtime import TrustedRuntime, VERSION

MAX_OUTPUT = 256 * 1024
MAX_INPUT = 64 * 1024
PREVIEW_SECONDS = 300
KINDS = ("milestone", "wave", "phase", "group", "task", "subtask", "action")
STATES = ("pending", "running", "blocked", "completed", "cancelled", "unknown", "unavailable")
PROVIDERS = ("codex-cli", "codex-ide", "codex-sdk", "openai-dot", "grok-build", "grok-bot",
             "muse-code", "meta-muse", "kiro-cli", "kiro-ide", "kiro-web", "aws-cli",
             "claude-code", "opencode-cli", "blackbox-cli", "gemini-cli", "cursor-agent",
             "aider", "copilot-cli", "configured-cli")
SURFACES = ("cli", "vscode", "vscode-terminal", "vscode-extension", "codex", "codex-ide",
            "ide", "sdk", "cloud", "harness")
CONSUMERS = ("local-cli", "vscode-extension", "codespaces", "github-agents", "actions",
             "dependabot", "server-application", "none")
REVISION_PATHS = ("ROOT/PLAN.json", "ROOT/MIRRORS.json", "ROOT/SX-RULES.md", "ROOT/SX-MILESTONE.md",
                  "Projects/REGISTRY.json", "SYNC/STATUS.json", "project.json", "SOURCES.json",
                  "AGENTS.md", "CURRENT.md")


def field(key, label, kind="text", *, required=False, options=None, default=None, maximum=2000):
    value = {"key": key, "label": label, "type": kind, "required": required, "maxLength": maximum}
    if options is not None:
        value["options"] = list(options)
    if default is not None:
        value["default"] = default
    if kind == "integer":
        value.update(minimum=0 if key.endswith("Offset") or key == "maxAgeSeconds" else 1,
                     maximum=50 if "Limit" in key or key == "limit" else 100000)
    return value


KEY = field("key", "Stable retry key", required=True, maximum=128)
TASKS = field("tasks", "Canonical TASK IDs, one per line", "lines")
LIMIT = field("limit", "Maximum rows", "integer", default=10)
PACKET_LIMIT = {**LIMIT, "maximum": 10}
ONBOARD_FIELDS = (
    field("provider", "Provider product", "select", options=PROVIDERS),
    field("surface", "IDE / harness surface", "select", options=SURFACES),
    field("accountContext", "Account context", "select", options=("personal", "enterprise")),
    field("credentialConsumer", "Credential consumer", "select", options=CONSUMERS),
    field("credentialClass", "Credential class", "select", options=("new", "existing-test", "none")),
)

MUTATIONS = {
    "coord.request": ("coordination", "Record originating or delegated request", (
        KEY, field("kind", "Request kind", "select", required=True, options=("rtask", "stask")),
        field("title", "Request title", required=True, maximum=512),
        field("sourceRef", "Original request reference", required=True),
        field("parent", "Parent RT / ST ID (delegated request)", maximum=64))),
    "coord.node": ("coordination", "Record a planning node", (
        KEY, field("kind", "Planning level", "select", required=True, options=KINDS),
        field("title", "Node title", required=True, maximum=512),
        field("request", "Originating RT / ST ID", required=True, maximum=64),
        field("parent", "Parent NODE ID", maximum=64), field("milestone", "Existing M-ID", maximum=64), TASKS)),
    "coord.bind": ("coordination", "Link harness or BOT item to canonical tasks", (
        KEY, field("layer", "Observed layer", "select", required=True, options=("harness", "bot")),
        field("channel", "Channel alias", required=True, maximum=128),
        field("item", "External item identity", required=True, maximum=512),
        field("tasks", "Canonical TASK IDs, one per line", "lines", required=True),
        field("supersedes", "Superseded BIND ID", maximum=64))),
    "coord.observe": ("coordination", "Retain an original harness / BOT observation", (
        KEY, field("binding", "Active BIND ID", required=True, maximum=64),
        field("rawState", "Original source state", required=True, maximum=128),
        field("state", "Mapped observation state", "select", required=True, options=STATES),
        field("revision", "Observed source revision", required=True),
        field("expectedRevision", "Expected source revision (optional)"),
        field("evidence", "Original evidence references, one per line", "lines", required=True),
        field("at", "Original observation time with timezone", maximum=80))),
    "coord.card": ("coordination", "Record a reference-only tool contract", (
        KEY, field("request", "RT / ST ID", maximum=64),
        field("tasks", "Canonical TASK IDs, one per line", "lines", required=True),
        field("provider", "Provider alias", required=True), field("tool", "Tool name", required=True),
        field("purpose", "Purpose", "textarea", required=True),
        field("inputRevision", "Input revision", required=True),
        field("permissionBoundary", "Permission boundary", "textarea", required=True),
        field("stopCondition", "Stop condition", "textarea", required=True),
        field("expectedEvidence", "Expected evidence references, one per line", "lines", required=True))),
    "projects.refresh": ("projects", "Refresh selected project status snapshot", ()),
    "onboard.bridge": ("onboarding", "Create the fixed project AGENTS.md pointer", ()),
}

READS = {
    "coord.packet": ("coordination", "Read selected Agent 0 work packet", (TASKS, PACKET_LIMIT)),
    "coord.records": ("coordination", "Read ROOT request, hierarchy and mirror records", ()),
    "coord.delta": ("coordination", "Compare retained harness / BOT observations", (
        TASKS, LIMIT, field("maxAgeSeconds", "Maximum observation age in seconds", "integer"),
        field("layers", "Layers, one per line", "lines", options=("harness", "bot")))),
    "coord.roster": ("coordination", "Read complete Agent 0 roster and access pages", (
        field("actor", "Exact actor ID"), field("rowOffset", "First roster row", "integer", default=0),
        field("rowLimit", "Roster page size", "integer", default=25),
        field("decisionOffset", "First access decision", "integer", default=0),
        field("decisionLimit", "Access page size", "integer", default=25))),
    "projects.validate": ("projects", "Validate only the selected project scope", ()),
    "projects.status": ("projects", "Read selected project status", ()),
    "projects.context": ("projects", "Read an explicitly selected agent resume packet", (
        field("agent", "Registered agent ID", default="agent.0", maximum=80),)),
    "onboard.plan": ("onboarding", "Review provider / IDE onboarding questions", ONBOARD_FIELDS),
    "onboard.bridge-status": ("onboarding", "Preview project instruction pointer state", ()),
}
OPERATIONS = tuple(MUTATIONS)


def _fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def validate(action, payload):
    if not isinstance(action, str):
        raise ValueError("Coordination action must be a catalog ID")
    spec = (MUTATIONS.get(action) or READS.get(action))
    if spec is None or not isinstance(payload, dict):
        raise ValueError("Unknown typed coordination action")
    fields = spec[2]
    if set(payload) - {row["key"] for row in fields}:
        raise ValueError("Unknown coordination payload fields")
    result = {}
    for row in fields:
        key = row["key"]
        value = payload.get(key, row.get("default"))
        if value is None or value == "" or value == []:
            if row["required"]:
                raise ValueError(row["label"] + " is required")
            continue
        if row["type"] == "integer":
            if type(value) is not int or not row["minimum"] <= value <= row["maximum"]:
                raise ValueError(row["label"] + " is outside its integer bounds")
        elif row["type"] == "lines":
            value = control._strings(value, row["label"], maximum=100, item_maximum=row["maxLength"], required=row["required"])
            if len(value) != len(set(value)):
                raise ValueError("Duplicate coordination references")
            if "options" in row and any(item not in row["options"] for item in value):
                raise ValueError("Choose the advertised coordination references")
            if any(item.startswith("-") or any(ord(ch) < 32 for ch in item) for item in value):
                raise ValueError("References cannot be command flags or control characters")
        else:
            control._text(value, row["label"], row["maxLength"])
            if len(value.encode("utf-8")) > row["maxLength"] or value.startswith("-") or any(ord(ch) < 32 and ch not in "\n\t" for ch in value):
                raise ValueError("Coordination text exceeds its bound or contains a flag/control character")
            if row["type"] == "select" and value not in row["options"]:
                raise ValueError("Choose an advertised coordination option")
        result[key] = value
    if action == "coord.packet" and result.get("limit", 10) > 10:
        raise ValueError("A work packet contains at most ten tasks")
    if "tasks" in result and any(not re.fullmatch(r"TASK-[0-9]{3,12}", task) for task in result["tasks"]):
        raise ValueError("Use canonical TASK- IDs")
    if action == "projects.context" and not re.fullmatch(r"agent\.(?:0|[1-9][0-9]{0,8}|[xyzab])", result["agent"]):
        raise ValueError("Choose one registered agent ID")
    return result


class CoordinationService:
    def __init__(self, controller, state_dir, *, allow_writes=None):
        if allow_writes is not None and type(allow_writes) is not bool:
            raise ValueError("allow_writes must be boolean")
        self.controller = controller
        self.runtime = TrustedRuntime(state_dir)
        self.allow_writes = bool(controller and controller.allow_writes and allow_writes is not False)
        self._lock = threading.RLock()
        self._previews = {}

    def _controller(self):
        if self.controller is None:
            raise ValueError("Select a SYSTEMX project before its coordination controls")
        self.controller._identity()
        return self.controller

    def _scope(self):
        c = self.controller
        return None if c is None else {"projectRoot": str(c.target), "recordsPath": str(c.records),
                                      "kind": "project" if c.project else "root", "name": c.project or ".SYSTEMX"}

    def catalog(self):
        actions = [{"id": key, "family": row[0], "label": row[1], "fields": copy.deepcopy(list(row[2])),
                    "mode": "read" if key in READS else "preview",
                    "notice": "Selected local reference records only; no provider, synchronization, or task acceptance is activated."}
                   for key, row in (*READS.items(), *MUTATIONS.items())]
        return {"actions": actions, "scope": self._scope(), "writable": self.allow_writes,
                "runtime": self.runtime.status()}

    def _revision(self, action):
        c = self._controller()
        values = {}
        for relative in REVISION_PATHS:
            raw = control._bytes(c.records, relative, optional=True)
            values[relative] = None if raw is None else hashlib.sha256(raw).hexdigest()
        if action == "onboard.bridge":
            if c.project is not None:
                raise ValueError("Select the outer root for the project instruction pointer")
            # Existing instructions are deliberately not read. The core bridge
            # also creates exclusively and never overwrites an existing file.
            try:
                info = (c.target / "AGENTS.md").lstat()
                values["outerPointer"] = [info.st_dev, info.st_ino, info.st_mode, info.st_size, info.st_mtime_ns]
            except FileNotFoundError:
                values["outerPointer"] = None
        return _fingerprint({"canonical": c._canonical()[3], "files": values, "action": action})

    def _args(self, action, values):
        c = self._controller()
        if action in ("onboard.bridge", "onboard.bridge-status") and c.project is not None:
            raise ValueError("Select the outer root for the project instruction pointer")
        mapping = {
            "coord.packet": ["root", "packet"], "coord.delta": ["root", "delta"], "coord.roster": ["root", "roster"],
            "projects.context": ["context"], "onboard.plan": ["onboard", "plan", "--format", "json"],
            "onboard.bridge-status": ["onboard", "bridge", "--format", "json"],
            "onboard.bridge": ["onboard", "bridge", "--format", "json"],
        }
        if action.startswith("coord.") and action in MUTATIONS:
            args = ["root", action.split(".")[1]]
        elif action in ("projects.validate", "projects.status", "projects.refresh"):
            args = ["projects", {"projects.refresh": "refresh-status"}.get(action, action.split(".")[1])]
            args += ["--project", c.project] if c.project is not None else ["--root"]
        else:
            args = list(mapping[action])
        flags = {"sourceRef": "source-ref", "rawState": "raw-state", "expectedRevision": "expected-revision",
                 "inputRevision": "input-revision", "permissionBoundary": "permission-boundary", "stopCondition": "stop-condition",
                 "maxAgeSeconds": "max-age-seconds", "rowOffset": "offset", "rowLimit": "limit",
                 "decisionOffset": "decision-offset", "decisionLimit": "decision-limit",
                 "accountContext": "account-context", "credentialConsumer": "credential-consumer", "credentialClass": "credential-class"}
        repeated = {"tasks": "task", "evidence": "evidence", "expectedEvidence": "expected-evidence", "layers": "layer"}
        for key, value in values.items():
            if key in repeated:
                for item in value:
                    args += ["--" + repeated[key], item]
            else:
                args += ["--" + flags.get(key, key), str(value)]
        if c.project is not None and action not in ("projects.validate", "projects.status", "projects.refresh"):
            args = ["projects", *args, "--project", c.project]
        return ["--root", str(c.outer), *args]

    def _run(self, args):
        raw = self.runtime.run(args, project_commands=True)
        if len(raw.encode("utf-8")) > MAX_OUTPUT:
            raise ValueError("Coordination result exceeds 256 KiB; narrow the selected packet or page")
        try:
            return control._json(raw.encode("utf-8"))
        except ValueError:
            return {"text": raw}

    def inspect(self, action, payload=None):
        with self._lock:
            if not isinstance(action, str) or action not in READS:
                raise ValueError("Unknown coordination inspection")
            values = validate(action, {} if payload is None else payload)
            before = self._revision(action)
            if action == "coord.records":
                result = {relative: control._data(self.controller.records, relative, optional=True)
                          for relative in ("ROOT/PLAN.json", "ROOT/MIRRORS.json")}
                if len(json.dumps(result, ensure_ascii=False).encode()) > MAX_OUTPUT:
                    raise ValueError("ROOT records exceed the panel limit; use a selected work packet")
            else:
                result = self._run(self._args(action, values))
            if before != self._revision(action):
                raise control.ConflictError("Selected coordination records changed during inspection")
            return {"action": action, "scope": self._scope(), "result": result,
                    "observedAt": datetime.now(timezone.utc).isoformat(), "runtimeVersion": VERSION,
                    "executedProvider": False, "accessGranted": False}

    def preview(self, operation, payload):
        with self._lock:
            if not isinstance(operation, str) or operation not in MUTATIONS:
                raise ValueError("Unknown coordination operation")
            values = validate(operation, payload)
            revision = self._revision(operation)
            result = self._run(self._args(operation, values))
            if self._revision(operation) != revision:
                raise control.ConflictError("Selected coordination records changed during preview")
            now = time.monotonic()
            self._previews = {key: item for key, item in self._previews.items() if item["deadline"] > now}
            if len(self._previews) >= 32:
                raise ValueError("Too many pending coordination previews")
            identifier = uuid.uuid4().hex
            self._previews[identifier] = {"operation": operation, "payload": values, "revision": revision,
                                          "deadline": now + PREVIEW_SECONDS, "after": result}
            can_apply = self.allow_writes
            if operation == "onboard.bridge" and result.get("state") != "absent":
                can_apply = False
            return {"previewId": identifier, "expectedRevision": revision, "revision": revision,
                    "operation": operation, "scope": self._scope(), "after": result, "before": None,
                    "canApply": can_apply, "expiresAt": datetime.fromtimestamp(time.time() + PREVIEW_SECONDS, timezone.utc).isoformat(),
                    "summary": "Review selected local references. No provider is called and task acceptance is unchanged."}

    def apply(self, preview_id, expected_revision):
        with self._lock:
            if not self.allow_writes:
                raise control.ReadOnlyError("Enable reviewed writes for this selected scope")
            item = self._previews.pop(preview_id, None)
            if item is None or item["deadline"] <= time.monotonic() or item["revision"] != expected_revision:
                raise control.ConflictError("Coordination preview expired, was used, or its revision differs")
            if item["operation"] == "onboard.bridge" and item["after"].get("state") != "absent":
                raise ValueError("Existing root instructions are preserved; review them in the host editor")
            if self._revision(item["operation"]) != expected_revision:
                raise control.ConflictError("Selected coordination records changed after preview")
            try:
                response = self._run_guarded(item)
            except control.ConflictError:
                raise
            except (OSError, ValueError) as exc:
                response = {"applied": None, "complete": False, "partial": True,
                            "warnings": ["Coordination apply did not return a confirmed result; inspect the selected records before retrying: " + str(exc)]}
            result = {"operation": item["operation"], "scope": self._scope(), "executedProvider": False,
                      "accessGranted": False, **response}
            try:
                result["snapshot"] = self.controller.snapshot()
            except (OSError, ValueError) as exc:
                result.update(complete=False, partial=True)
                result.setdefault("warnings", []).append("Record readback unavailable after apply: " + str(exc))
            return result

    def _run_guarded(self, item):
        c = self._controller()
        request = {"operation": item["operation"], "payload": item["payload"], "expectedRevision": item["revision"],
                   "target": str(c.target), "project": c.project, "stateDir": str(self.runtime.state_dir),
                   "pointerSha256": item["after"].get("contentSha256") if item["operation"] == "onboard.bridge" else None}
        raw = json.dumps(request, allow_nan=False).encode()
        if len(raw) > MAX_INPUT:
            raise ValueError("Coordination apply input exceeds 64 KiB")
        with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
            try:
                process = subprocess.run([sys.executable, "-I", "-B", str(Path(__file__).resolve()), "--guarded-apply"],
                                         input=raw, stdout=output, stderr=errors, cwd=Path(__file__).resolve().parent,
                                         shell=False, timeout=45, check=False)
            except subprocess.TimeoutExpired as exc:
                raise ValueError("Guarded coordination apply exceeded 45 seconds") from exc
            output.seek(0); errors.seek(0)
            response, error = output.read(MAX_OUTPUT + 1), errors.read(MAX_OUTPUT + 1)
        if len(response) > MAX_OUTPUT or len(error) > MAX_OUTPUT:
            raise ValueError("Guarded coordination response exceeds its bound")
        if process.returncode == 3:
            raise control.ConflictError("Selected coordination records changed before the canonical lock")
        if process.returncode:
            raise ValueError("Guarded coordination apply refused: " + (error or response).decode("utf-8", errors="replace")[:1600])
        result = control._json(response)
        if not isinstance(result, dict) or result.get("applied") is not True:
            raise ValueError("Guarded coordination apply returned an invalid receipt")
        return result


def _guarded_worker(raw):
    if len(raw) > MAX_INPUT:
        raise ValueError("Coordination worker request exceeds its bound")
    value = control._json(raw)
    keys = {"operation", "payload", "expectedRevision", "target", "project", "stateDir", "pointerSha256"}
    if not isinstance(value, dict) or set(value) != keys or value["operation"] not in MUTATIONS:
        raise ValueError("Invalid fixed coordination worker request")
    if not isinstance(value["expectedRevision"], str) or not re.fullmatch(r"[0-9a-f]{64}", value["expectedRevision"]):
        raise ValueError("Invalid coordination worker revision")
    for name in ("target", "stateDir"):
        control._text(value[name], name, 4096)
        if not Path(value[name]).is_absolute():
            raise ValueError("Worker paths must be absolute")
    c = control.Controller(value["target"], project=value["project"], allow_writes=True)
    service = CoordinationService(c, value["stateDir"])
    if not service.allow_writes:
        raise control.ReadOnlyError("Guarded coordination writes are unavailable on this platform")
    operation, payload = value["operation"], validate(value["operation"], value["payload"])
    core = service.runtime.prepare()
    path = core / "scripts/systemx.py"
    spec = importlib.util.spec_from_file_location("_systemx_reviewed_coordination_core", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["systemx"] = module
    exec(compile(path.read_bytes(), str(path), "exec"), module.__dict__)
    original_lock = module.project_memory.coordination_lock

    @contextmanager
    def selected_lock(root, *args, **kwargs):
        if Path(root).resolve() != c.records.resolve():
            raise ValueError("Reviewed coordination command attempted another scope")
        yield

    with original_lock(c.records):
        if service._revision(operation) != value["expectedRevision"]:
            raise control.ConflictError("Coordination records changed before the canonical lock")
        arguments = service._args(operation, payload)
        if operation == "onboard.bridge":
            digest = value["pointerSha256"]
            if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
                raise ValueError("Root pointer lacks the exact reviewed content hash")
            arguments += ["--expected-sha256", digest]
        module.project_memory.coordination_lock = selected_lock
        try:
            # Capture the CLI's normal result so our receipt is one JSON object.
            import contextlib
            import io
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                code = module.main([*arguments, "--apply"])
            if code:
                raise ValueError("Reviewed coordination command refused apply")
            text = output.getvalue()
            if len(text.encode()) > MAX_OUTPUT:
                raise ValueError("Reviewed coordination result exceeds its bound")
            result = control._json(text.encode())
            return {"applied": True, "complete": True, "partial": False, "warnings": [], "result": result}
        finally:
            module.project_memory.coordination_lock = original_lock


if __name__ == "__main__":
    if sys.argv[1:] != ["--guarded-apply"]:
        sys.exit("This module has no arbitrary command interface")
    try:
        print(json.dumps(_guarded_worker(sys.stdin.buffer.read(MAX_INPUT + 1)), allow_nan=False))
    except control.ConflictError as exc:
        print("SYSTEMX coordination conflict: " + str(exc), file=sys.stderr)
        sys.exit(3)
    except (OSError, ValueError, TypeError) as exc:
        print("SYSTEMX coordination apply: " + str(exc), file=sys.stderr)
        sys.exit(2)
