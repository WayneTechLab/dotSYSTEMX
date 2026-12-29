"""Typed local CLI controls. Project files are data, never command sources.

Catalog inspection does not fetch or execute anything. An explicit diagnostic
or CLI-backed preview may prepare the SHA-pinned release in private local state.
Worker registration describes records; it never launches a provider or subagent.
"""
from __future__ import annotations

import copy
from contextlib import contextmanager, redirect_stdout
from datetime import datetime, timezone
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
import time
import uuid

if __name__ == "__main__":
    # Only the installed adapter is an import root in the isolated apply worker.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import control
import recipes
import project_records
from agent_records import RecordActions, OPERATIONS as RECORD_OPERATIONS, READS as RECORD_READS
from workers import WorkerService, OPERATIONS as WORKER_OPERATIONS, READS as WORKER_READS
from references import ReferenceService, OPERATIONS as REFERENCE_OPERATIONS, READS as REFERENCE_READS
from coordination import CoordinationService, OPERATIONS as COORDINATION_OPERATIONS, READS as COORDINATION_READS
from project_records import ProjectRecordService, OPERATIONS as PROJECT_RECORD_OPERATIONS, READS as PROJECT_RECORD_READS
from runtime import TrustedRuntime

PREVIEW_SECONDS = 300
MAX_OUTPUT = 128 * 1024
OPERATIONS = ("agent.register", "agent.role", "work.refresh", "root.init", "security.setup", *recipes.RECIPES,
              *RECORD_OPERATIONS, *WORKER_OPERATIONS, *REFERENCE_OPERATIONS, *COORDINATION_OPERATIONS,
              *PROJECT_RECORD_OPERATIONS)
PROFILES = ("all-in-one", "app", "webapp", "code", "cloud", "device")


def field(key, label, kind="text", *, options=None, required=False, default=None, minimum=None, maximum=None):
    result = {"key": key, "label": label, "type": kind, "required": required}
    for name, value in (("options", options), ("default", default), ("minimum", minimum), ("maximum", maximum)):
        if value is not None:
            result[name] = list(value) if name == "options" else value
    return result


PROFILE = field("profile", "Review profile", "select", options=PROFILES, default="all-in-one")
LIMIT = field("limit", "Maximum rows", "integer", default=25, minimum=1, maximum=100)
AGENT_FIELDS = (field("agentId", "Numeric worker ID, for example agent.2", required=True),
                field("role", "Recorded role or subagent responsibility", required=True))
SECURITY_FIELDS = (
    field("accountContext", "Account context", "select", options=("personal", "enterprise"), required=True),
    field("repository", "GitHub OWNER/REPO (non-secret)", required=True),
    field("reviewScope", "Review scope", "select", options=("root", "project"), required=True),
    field("actorRole", "Actor role", "select", options=("owner", "operator", "guest"), required=True),
    field("secretTarget", "Actions secret destination", "select", options=("repository", "environment", "none"), required=True),
    field("localSecretStore", "Local secret store selection", "select", options=("macos-keychain", "windows-credential-manager", "linux-secret-service", "none"), required=True),
    field("envHistoryReviewed", "Dotenv tracked history reviewed", "select", options=("yes", "no"), required=True),
    field("rotationDecision", "Credential rotation decision", "select", options=("rotated", "needed", "not-applicable"), required=True),
)

# Fixed argv only. No shell, configurable provider command, target executable,
# arbitrary file name, dotenv values, network scan, or recursive file reader.
READS = {
    "root.status": ("coordination", "Coordination status", ("root", "status"), ()),
    "root.roster": ("coordination", "Agent 0 complete roster", ("root", "roster"), (
        field("actor", "Exact actor ID (optional)"),
        field("offset", "First row", "integer", default=0, minimum=0, maximum=10000),
        field("limit", "Maximum rows", "integer", default=25, minimum=1, maximum=50))),
    "root.delta": ("coordination", "Recorded harness and BOT delta", ("root", "delta"), ()),
    "alpha.list": ("autobots", "AUTOBOT reference identities", ("autobot", "list"), ()),
    "alpha.status": ("autobots", "AUTOBOT request status", ("autobot", "status"), ()),
    "beta.status": ("bots", "BOT / DOT workspace status", ("agent-beta", "status"), ()),
    "beta.validate": ("bots", "Validate BOT / DOT records", ("agent-beta", "validate"), ()),
    "events.list": ("events", "Recorded event history", ("agent-x", "list"), (LIMIT,)),
    "events.due": ("events", "Due items", ("agent-x", "due"), (LIMIT,)),
    "events.validate": ("events", "Validate event records", ("agent-x", "validate"), ()),
    "workers.list": ("workers", "Recorded CLI handoffs", ("agent-y", "list"), ()),
    "workers.providers": ("providers", "Installed CLI names", ("agent-y", "providers"), ()),
    "workers.validate": ("workers", "Validate CLI handoff records", ("agent-y", "validate"), ()),
    "review.policy": ("review", "Fixed Agent Z review policy", ("agent-z", "policy"), ()),
    "agenda.status": ("agenda", "Agenda / Access status", ("agenda", "status"), ()),
    "agenda.catalog": ("agenda", "Agenda and decision catalogs", ("agenda", "catalog"), ()),
    "agenda.table": ("access", "Access Matrix JSON table", ("agenda", "table", "--format", "json"), ()),
    "security.status": ("security", "Agent1 local setup status", ("agent-1", "status"), ()),
    "security.check": ("security", "Warning-only local filename / posture check", ("agent-1", "check"), (PROFILE,)),
    "security.questions": ("security", "Evidence questionnaire", ("agent-1", "questions"), (PROFILE, field("category", "Category ID (optional)"))),
    "session.settings": ("session", "Selected session settings and rule hashes", ("session-settings", "--compact"), ()),
    "service.status": ("service", "Local stdio service capabilities", ("service", "status"), ()),
    "projects.list": ("projects", "Registered child projects", ("projects", "list"), ()),
    "data.status": ("data", "DATA scaffold / Git-ignore audit", ("data", "status"), ()),
    "onboard.status": ("onboarding", "First-run onboarding status", ("onboard", "status", "--format", "json"), ()),
}

READ_OPERATIONS = tuple(dict.fromkeys((*READS, *RECORD_READS, *WORKER_READS, *REFERENCE_READS, *COORDINATION_READS,
                                    *PROJECT_RECORD_READS)))

MUTATIONS = {
    "agent.register": ("agents", "Register numeric agent / subagent record", AGENT_FIELDS, "agent-add AGENT_ID --role ROLE"),
    "agent.role": ("agents", "Change numeric agent responsibility", AGENT_FIELDS, "Native reviewed registry update; preserves memory and task history"),
    "work.refresh": ("tasks", "Refresh generated task views", (), "refresh-work"),
    "root.init": ("coordination", "Add missing ROOT scaffolds", (), "root init"),
    "security.setup": ("security", "Configure warning-only Agent1", SECURITY_FIELDS, "agent-1 setup"),
}
MUTATIONS.update(recipes.RECIPES)

FAMILIES = (
    ("onboarding", "First-time setup", "native", "Start New Project and adoption preserve existing context.", "first-run"),
    ("projects", "Root and child projects", "native", "Bind one explicit scope before changes.", "projects list"),
    ("identity", "Project and workspace identity", "native", "Portable IDs identify projects; private workspace IDs distinguish checkouts. Neither grants access.", "identity status / init / fork / validate"),
    ("event-log", "Human sessions and daily notes", "native", "Immutable, self-reported clock and note records; competing closures require review.", "event-log clock-in / clock-out / daily-note / list / status / validate"),
    ("updates", "Template updates", "native", "Use the separate reviewed update preview; custom records are preserved.", "update"),
    ("tasks", "Tasks and focus", "native", "Canonical task controls and generated-view repair.", "status / task-add / task-set / focus / refresh-work"),
    ("agents", "Agents and subagent records", "native", "Numeric roles describe responsibility; they do not spawn harness workers.", "agent-add AGENT_ID --role ROLE"),
    ("coordination", "Agent 0 coordination", "native", "ROOT roster, snapshots and recorded deltas.", "root status / roster / delta / init"),
    ("autobots", "Agent Alpha / AUTOBOTS", "native", "Fixed reference identities; selected setup and Markdown editing.", "autobot list / status / init"),
    ("bots", "Agent Beta / BOT / DOT", "native", "Local workspaces and validation; no online assistant is started.", "agent-beta setup / bot-add / status / validate"),
    ("events", "Agent X events and due items", "native", "Create, inspect and close local event and schedule records.", "agent-x event / schedule / close / list / due / validate"),
    ("workers", "Agent Y worker jobs", "native", "Prepare, start, inspect and stop explicitly reviewed local CLI jobs.", "agent-y prepare / run / abandon / recover / show / validate"),
    ("review", "Agent Z review", "native", "Prepare a review, edit answers and score or compare retained evidence.", "agent-z policy / prepare / score / compare / validate"),
    ("security", "Agent1 security", "native", "Warning-only setup and bounded filename/posture observations.", "agent-1 status / setup / check / questions"),
    ("agenda", "Agenda reference settings", "native", "Advisory include/exclude decisions use existing native settings controls.", "agenda status / catalog / set"),
    ("access", "Access Matrix", "native", "Advisory intent and JSON export do not grant OS/provider rights.", "agenda table / decision-add"),
    ("providers", "Provider and harness tools", "native", "Inspect installed providers. Provider accounts remain with their existing applications.", "agent-y providers"),
    ("session", "Session and MD controls", "native", "Read rule hashes and edit only the fixed native Markdown catalog.", "session-settings --compact"),
    ("service", "Local service transport", "native", "Codex manages this local stdio process; no separate daemon or HTTP listener is needed.", "service status"),
    ("data", "DATA / archives", "native", "Inspect ignored payload locations and retain worker receipts through the local job archive.", "data status / workers.archive"),
    ("secrets", "Remote secret migration", "disabled", "Local mode never uploads secret values. Dotenv inventory and sanitization are available under Agent1.", "agent-1 env-migrate"),
    ("execution", "Remote publication and deployment", "disabled", "Remote PR publication, deployment and account administration are outside local agent management.", "deploy / agent-y pr-ready / pr-close"),
)


def _hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


class CommandService:
    def __init__(self, controller, state_dir, *, allow_writes=None):
        if allow_writes is not None and type(allow_writes) is not bool:
            raise ValueError("allow_writes must be boolean")
        self.controller = controller
        self.runtime = TrustedRuntime(state_dir)
        self.allow_writes = bool(controller and controller.allow_writes and allow_writes is not False)
        self._lock = threading.RLock()
        self._previews = {}
        self._extensions = {
            "records": RecordActions(controller, state_dir, allow_writes=self.allow_writes),
            "workers": WorkerService(controller, state_dir, allow_writes=self.allow_writes),
            "references": ReferenceService(controller, state_dir, allow_writes=self.allow_writes),
            "coordination": CoordinationService(controller, state_dir, allow_writes=self.allow_writes),
            "project-records": ProjectRecordService(controller, state_dir, allow_writes=self.allow_writes),
        }
        self._extension_actions = {}
        for namespace, service in self._extensions.items():
            for action in service.catalog().get("actions", []):
                identifier = action["id"]
                if identifier in self._extension_actions:
                    raise ValueError("Duplicate extension action: " + identifier)
                self._extension_actions[identifier] = (namespace, service, action["mode"])

    def _scope(self):
        c = self.controller
        return None if c is None else {"projectRoot": str(c.target), "recordsPath": str(c.records),
                                      "kind": "project" if c.project else "root", "name": c.project or ".SYSTEMX"}

    def catalog(self):
        actions = [{"id": key, "family": row[0], "label": row[1], "mode": "read",
                    "fields": list(row[3]), "cli": " ".join(row[2]),
                    "notice": "Runs only the reviewed release CLI after this explicit request; results are local observations."}
                   for key, row in READS.items()]
        actions += [{"id": key, "family": row[0], "label": row[1], "mode": "preview",
                     "fields": list(row[2]), "cli": row[3],
                     "notice": "Preview and reviewed apply only; no provider, service or permissions are activated."}
                    for key, row in MUTATIONS.items()]
        merged = {action["id"]: action for action in actions}
        for service in self._extensions.values():
            for action in service.catalog().get("actions", []):
                merged[action["id"]] = action
        actions = list(merged.values())
        return {"schemaVersion": 1, "scope": self._scope(), "writable": self.allow_writes,
                "maxPayloadBytes": 192 * 1024,
                "runtime": self.runtime.status(), "actions": copy.deepcopy(actions),
                "families": [{"id": key, "label": label, "mode": mode, "reason": reason, "cli": cli}
                             for key, label, mode, reason, cli in FAMILIES],
                "notice": "Catalog reads never download or execute. Explicit CLI diagnostics may prepare the pinned public release once. No arbitrary shell or secret entry."}

    def _payload(self, fields, payload):
        if not isinstance(payload, dict) or set(payload) - {f["key"] for f in fields}:
            raise ValueError("Unknown typed command fields")
        values = {}
        for spec in fields:
            key = spec["key"]
            value = payload.get(key, spec.get("default"))
            if value is None or value == "":
                if spec["required"]:
                    raise ValueError(spec["label"] + " is required")
                continue
            if spec["type"] == "integer":
                if type(value) is not int or not spec["minimum"] <= value <= spec["maximum"]:
                    raise ValueError(spec["label"] + " must be an integer within the advertised bounds")
            else:
                control._text(value, spec["label"], 300)
                if value.startswith("-") or any(ord(char) < 32 for char in value):
                    raise ValueError("Command fields must not contain flags or control characters")
                if spec["type"] == "select" and value not in spec["options"]:
                    raise ValueError("Choose an advertised " + spec["label"])
            values[key] = value
        return values

    def _controller(self):
        if self.controller is None:
            raise ValueError("Select an existing SYSTEMX project before using CLI controls")
        self.controller._identity()
        return self.controller

    def _args(self, command, *, outer=False):
        c = self._controller()
        prefix = ["--root", str(c.outer)]
        if c.project is not None and not outer:
            return prefix + ["projects", *command, "--project", c.project]
        return prefix + list(command)

    def _run(self, args):
        raw = self.runtime.run(args, project_commands=True)
        if len(raw.encode("utf-8")) > MAX_OUTPUT:
            raise ValueError("Diagnostic exceeded the 128 KiB panel limit; narrow its category or row limit in terminal")
        return control._json(raw.encode("utf-8"))

    def _run_guarded(self, item):
        """Hold the canonical core lock through CAS and the complete CLI apply.

        The helper accepts typed operation data, never argv. This closes the
        gap between a parent-side revision check and the CLI's later lock.
        """
        c = self._controller()
        message = {"operation": item["operation"], "payload": item["payload"],
                   "expectedRevision": item["revision"], "target": str(c.target), "project": c.project,
                   "stateDir": str(self.runtime.state_dir),
                   "sourceRevision": item["after"].get("revisionBefore") if isinstance(item["after"], dict) else None}
        if "identityPlan" in item:
            message["identityPlan"] = copy.deepcopy(item["identityPlan"])
        raw = json.dumps(message, allow_nan=False).encode("utf-8")
        if len(raw) > 64 * 1024:
            raise ValueError("Guarded command request exceeds its 64 KiB bound")
        with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
            try:
                process = subprocess.run([sys.executable, "-I", "-B", str(Path(__file__).resolve()), "--guarded-apply"],
                                         input=raw, stdout=output, stderr=errors, shell=False,
                                         cwd=Path(__file__).resolve().parent, timeout=45, check=False)
            except subprocess.TimeoutExpired as exc:
                raise ValueError("Guarded SYSTEMX apply exceeded 45 seconds") from exc
            output.seek(0); errors.seek(0)
            response, error = output.read(MAX_OUTPUT + 1), errors.read(MAX_OUTPUT + 1)
        if len(response) > MAX_OUTPUT or len(error) > MAX_OUTPUT:
            raise ValueError("Guarded command response exceeds its 128 KiB bound")
        if process.returncode == 3:
            raise control.ConflictError("Guarded SYSTEMX apply found changed records; refresh and preview again")
        if process.returncode:
            raise ValueError("Guarded SYSTEMX apply refused: " + (error or response).decode("utf-8", errors="replace").strip()[:2000])
        return control._json(response)

    def inspect(self, action, payload=None):
        with self._lock:
            extension = self._extension_actions.get(action)
            if extension is not None:
                if extension[2] != "read":
                    raise ValueError("This action is not an available local inspection")
                observed = extension[1].inspect(action, {} if payload is None else payload)
                if not isinstance(observed, dict):
                    raise ValueError("Local inspection did not return a bounded object")
                if "result" not in observed:
                    observed = {"result": copy.deepcopy(observed), **observed}
                return {"action": action, "scope": self._scope(),
                        "observedAt": datetime.now(timezone.utc).isoformat(),
                        "runtimeVersion": self.runtime.status()["pinnedVersion"],
                        "executedProvider": False, **observed}
            if action not in READS:
                raise ValueError("Unknown read-only command")
            family, label, command, fields = READS[action]
            values = self._payload(fields, {} if payload is None else payload)
            argv = list(command)
            for key, value in values.items():
                argv += ["--" + key, str(value)]
            c = self._controller()
            revision = c._canonical()[3]
            result = self._run(self._args(argv, outer=action == "projects.list"))
            if c._canonical()[3] != revision:
                raise control.ConflictError("Selected project changed during the diagnostic; refresh its scope")
            return {"action": action, "scope": self._scope(), "observedAt": datetime.now(timezone.utc).isoformat(),
                    "runtimeVersion": self.runtime.status()["pinnedVersion"], "result": result,
                    "executedProvider": False, "notice": "Observed local records only; not a live running-worker assertion."}

    def _child_records(self, payload):
        """Resolve only the validated new child below the selected outer root."""
        c = self._controller()
        recipes.build("projects.add", payload, c)
        if recipes.guard("projects.add", payload, c)["exists"]:
            raise control.ConflictError("Child destination already exists; preserve it and choose a new name")
        return c.outer / "Projects" / payload["name"] / ".SYSTEMXP"

    def _revision(self, operation, payload, identity_plan=None):
        c = self._controller()
        paths = ["local/AGENT1-CONFIG.json", "ROOT/SX-RULES.md", "ROOT/SX-MILESTONE.md", "ROOT/PLAN.json", "ROOT/MIRRORS.json"]
        if operation in ("agent.register", "agent.role"):
            paths.append("AGENTS/" + payload["agentId"] + "/MEMORY.md")
        if operation == "work.refresh":
            paths += ["CURRENT.md", *("WORK/" + name for name in c.memory.VIEWS.values())]
        guard = {}
        if operation in recipes.RECIPES:
            paths += recipes.build(operation, payload, c)["paths"]
            guard = recipes.guard(operation, payload, c)
        state = {}
        for relative in paths:
            raw = control._bytes(c.records, relative, optional=True)
            state[relative] = None if raw is None else hashlib.sha256(raw).hexdigest()
        candidate = {"canonical": c._canonical()[3], "files": state, "guard": guard}
        if operation == "projects.add":
            records = self._child_records(payload)
            project_records.validate_identity_plan(records, identity_plan)
            if identity_plan["existing"] or identity_plan["expectedSha256"] != "absent":
                raise ValueError("A new child requires a new reviewed project identity")
            if project_records.identity_summary(c.outer)["projectId"] == identity_plan["record"]["projectId"]:
                raise ValueError("A child project must have its own identity rather than its outer root's ID")
            candidate["identityPlan"] = identity_plan
        return _hash(candidate)

    def _agent(self, operation, payload):
        c = self._controller()
        identifier, role = payload["agentId"], payload["role"]
        if not re.fullmatch(r"agent\.[1-9][0-9]{0,8}", identifier):
            raise ValueError("Choose a positive numeric worker ID; standard roles use their dedicated setup controls")
        ledger, registry, _, _ = c._canonical()
        existing = next((r for r in registry["agents"] if r["id"] == identifier), None)
        relative = "AGENTS/" + identifier + "/MEMORY.md"
        raw = control._bytes(c.records, relative, optional=True)
        if operation == "agent.register":
            if existing or raw is not None:
                raise ValueError("Agent or memory already exists; existing memory was preserved")
            if len(registry["agents"]) >= 500:
                raise ValueError("The native registry limit of 500 agents has been reached")
            template = control._bytes(c.defaults, "templates/AGENT-MEMORY.md").decode("utf-8")
            memory = template.replace("__AGENT_ID__", identifier).replace("__AGENT_ROLE__", c.memory.escaped(role))
            if c.project is not None:
                memory = memory.replace(".SYSTEMX/WORK/TASKS.json", ".SYSTEMXP/WORK/TASKS.json")
            after = {"id": identifier, "role": role, "memory": relative}
            return None, after, memory
        if existing is None:
            raise ValueError("Select an existing numeric worker record")
        if identifier == "agent.1" and existing["role"] == "security-access":
            raise ValueError("Agent1 security role is managed through its dedicated setup")
        if existing["role"] == role:
            raise ValueError("The agent already has this role")
        return copy.deepcopy(existing), {**existing, "role": role}, None

    def _command(self, operation, payload):
        if operation in recipes.RECIPES:
            recipe = recipes.build(operation, payload, self._controller())
            return self._args(recipe["args"], outer=recipe["outer"])
        if operation == "root.init":
            return self._args(["root", "init"])
        if operation == "security.setup":
            if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", payload["repository"]):
                raise ValueError("Use exact GitHub OWNER/REPO without credentials")
            expected_scope = "project" if self._controller().project is not None else "root"
            if payload["reviewScope"] != expected_scope:
                raise ValueError("Review scope must match the selected root or registered child")
            flags = {"accountContext": "account-context", "repository": "repo", "reviewScope": "review-scope",
                     "actorRole": "actor-role", "secretTarget": "secret-target", "localSecretStore": "local-secret-store",
                     "envHistoryReviewed": "env-history-reviewed", "rotationDecision": "rotation-decision"}
            command = ["agent-1", "setup"]
            for key, flag in flags.items():
                command += ["--" + flag, payload[key]]
            raw = control._bytes(self.controller.records, "local/AGENT1-CONFIG.json", optional=True)
            if raw is not None:
                command += ["--replace-existing", "--expect-sha256", hashlib.sha256(raw).hexdigest()]
            return self._args(command)
        return []

    def preview(self, operation, payload):
        with self._lock:
            extension = self._extension_actions.get(operation)
            if extension is not None:
                if extension[2] != "preview":
                    raise ValueError("This action is not an available reviewed local change")
                proposal = extension[1].preview(operation, payload)
                return {**proposal, "operation": operation, "previewId": extension[0] + ":" + proposal["previewId"]}
            if operation not in MUTATIONS:
                raise ValueError("Unknown reviewed command operation")
            values = recipes.validate(operation, payload) if operation in recipes.RECIPES else self._payload(MUTATIONS[operation][2], payload)
            # Validate numeric identity before interpolating it into any path.
            if operation in ("agent.register", "agent.role"):
                before, after, memory = self._agent(operation, values)
            else:
                before = after = memory = None
            identity_plan = (project_records.prepare_identity(self._child_records(values))
                             if operation == "projects.add" else None)
            revision = self._revision(operation, values, identity_plan)
            command = self._command(operation, values)
            if command:
                after = self._run(command)
                if operation == "projects.add":
                    if not isinstance(after, dict):
                        raise ValueError("Child preview did not return its CLI receipt")
                    after = {**after, "identity": copy.deepcopy(identity_plan)}
            elif operation == "work.refresh":
                c = self._controller()
                ledger, _, focus, _ = c._canonical()
                views = c.memory.render_views(ledger, c.records)
                views["CURRENT.md"] = c.memory.render_current(ledger, focus)
                after = {"paths": sorted(views), "canonicalTasksPreserved": True}
            apply_args = recipes.apply_args(operation, values, after) if operation in recipes.RECIPES else []
            if self._revision(operation, values, identity_plan) != revision:
                raise control.ConflictError("Selected records changed during preview")
            now = time.monotonic()
            self._previews = {key: value for key, value in self._previews.items() if value["deadline"] > now}
            if len(self._previews) >= 32:
                raise ValueError("Too many pending command previews")
            identifier = uuid.uuid4().hex
            self._previews[identifier] = {"operation": operation, "payload": values, "revision": revision,
                                          "deadline": now + PREVIEW_SECONDS, "command": command,
                                          "applyArgs": apply_args,
                                          "before": before, "after": copy.deepcopy(after), "memory": memory}
            if identity_plan is not None:
                self._previews[identifier]["identityPlan"] = copy.deepcopy(identity_plan)
            return {"previewId": identifier, "operation": operation, "revision": revision,
                    "expectedRevision": revision, "scope": self._scope(), "before": before, "after": after,
                    "memoryPreview": memory, "canApply": self.allow_writes,
                    "expiresAt": datetime.fromtimestamp(time.time() + PREVIEW_SECONDS, timezone.utc).isoformat(),
                    "summary": "Review this exact selected-scope change. No provider is launched and no permissions are granted."}

    def apply(self, preview_id, expected_revision):
        with self._lock:
            if not self.allow_writes:
                raise control.ReadOnlyError("Enable reviewed writes for this selected scope first")
            if isinstance(preview_id, str) and ":" in preview_id:
                namespace, identifier = preview_id.split(":", 1)
                service = self._extensions.get(namespace)
                if service is None:
                    raise control.ConflictError("Unknown local control preview namespace")
                return service.apply(identifier, expected_revision)
            if not isinstance(preview_id, str) or not re.fullmatch(r"[0-9a-f]{32}", preview_id):
                raise control.ConflictError("Invalid command preview ID")
            item = self._previews.pop(preview_id, None)
            if item is None or item["deadline"] <= time.monotonic() or expected_revision != item["revision"]:
                raise control.ConflictError("Command preview expired, was used, or revision differs")
            operation, payload = item["operation"], item["payload"]
            c = self._controller()
            if self._revision(operation, payload, item.get("identityPlan")) != expected_revision:
                raise control.ConflictError("Selected records changed after preview")
            result = {"applied": True, "complete": True, "partial": False, "operation": operation,
                      "executedProvider": False, "accessGranted": False, "warnings": []}
            if item["command"]:
                # The reviewed CLI owns its coordination locks and guarded file writes.
                try:
                    result["result"] = self._run_guarded(item)
                    if operation == "projects.add" and result["result"].get("partial") is True:
                        result.update({"applied": result["result"].get("applied"), "complete": False, "partial": True})
                        result["identityPlan"] = copy.deepcopy(item["identityPlan"])
                        result["warnings"].extend(result["result"].get("warnings", []))
                except control.ConflictError:
                    raise
                except (OSError, ValueError) as exc:
                    # A changed revision could belong to another writer. Never
                    # attribute that change to this failed CLI invocation.
                    result.update({"applied": None, "complete": False, "partial": True})
                    result["warnings"].append("CLI apply did not complete its response: " + str(exc) +
                                              ". Refresh and inspect before retrying; partial writes may exist.")
            else:
                with c._lock, c.memory.coordination_lock(c.records):
                    if self._revision(operation, payload) != expected_revision:
                        raise control.ConflictError("Selected records changed before guarded apply")
                    if operation == "work.refresh":
                        ledger, _, _, _ = c._canonical()
                        try:
                            c.memory.refresh(c.records, ledger)
                        except (OSError, ValueError) as exc:
                            result.update({"applied": None, "complete": False, "partial": True})
                            result["warnings"].append("Generated views may have been refreshed only in part; canonical tasks were preserved. Inspect the views before retrying: " + str(exc))
                        result["result"] = item["after"]
                    else:
                        _, registry, _, _ = c._canonical()
                        before, after, memory = self._agent(operation, payload)
                        if before != item["before"] or after != item["after"] or memory != item["memory"]:
                            raise control.ConflictError("Agent candidate changed after preview")
                        if operation == "agent.register":
                            control._guard(c.records, after["memory"], missing=True)
                            c.memory.atomic_write(c.records, after["memory"], memory)
                            registry["agents"].append(after)
                        else:
                            registry["agents"] = [after if row["id"] == after["id"] else row for row in registry["agents"]]
                        ledger = c._canonical()[0]
                        c.memory.validate_records(c.records, ledger, registry)
                        try:
                            c.memory.atomic_write(c.records, "AGENTS/REGISTRY.json", json.dumps(registry, indent=2) + "\n")
                        except (OSError, ValueError):
                            committed = control._data(c.records, "AGENTS/REGISTRY.json") == registry
                            if not committed and operation == "agent.role":
                                raise
                            result.update({"applied": committed, "complete": False, "partial": True,
                                           "warnings": ["Agent memory may have been created before registry save failed. Refresh and inspect it; do not repeat registration automatically."]})
                        result["agent"] = after
            result["scope"] = self._scope()
            try:
                result["snapshot"] = c.snapshot()
            except (OSError, ValueError) as exc:
                result.update({"complete": False, "partial": True})
                result["warnings"].append("Apply finished but project readback is unavailable. Reconnect and inspect before repeating a mutation: " + str(exc))
            return result


def _guarded_worker(raw):
    """Internal fixed-operation entry; no server or arbitrary execution mode."""
    if len(raw) > 64 * 1024:
        raise ValueError("Guarded command request exceeds its bound")
    value = control._json(raw)
    required = {"operation", "payload", "expectedRevision", "target", "project", "stateDir", "sourceRevision"}
    if not isinstance(value, dict) or not required <= set(value) or set(value) - required - {"identityPlan"}:
        raise ValueError("Invalid guarded command fields")
    operation = value["operation"]
    if not isinstance(operation, str) or operation not in ("root.init", "security.setup", *recipes.RECIPES):
        raise ValueError("Only fixed reviewed CLI-backed operations can enter this worker")
    if (operation == "projects.add") != ("identityPlan" in value):
        raise ValueError("Only child creation requires its exact reviewed identity plan")
    revision = value["expectedRevision"]
    if not isinstance(revision, str) or not re.fullmatch(r"[0-9a-f]{64}", revision):
        raise ValueError("Invalid guarded source revision")
    for field_name in ("target", "stateDir"):
        control._text(value[field_name], field_name, 4096)
    if value["project"] is not None:
        control._text(value["project"], "project", 80)
    selected = control.Controller(value["target"], project=value["project"], allow_writes=True)
    service = CommandService(selected, value["stateDir"])
    if not service.allow_writes:
        raise control.ReadOnlyError("Guarded writes are unavailable on this platform")
    payload = recipes.validate(operation, value["payload"]) if operation in recipes.RECIPES else service._payload(MUTATIONS[operation][2], value["payload"])
    core = service.runtime.prepare()  # ZIP pin and every extracted byte checked again.
    path = core / "scripts/systemx.py"
    spec = importlib.util.spec_from_file_location("_systemx_reviewed_guarded_core", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["systemx"] = module
    exec(compile(path.read_bytes(), str(path), "exec"), module.__dict__)
    memory = module.project_memory
    original_lock = memory.coordination_lock

    @contextmanager
    def selected_lock(root, *args, **kwargs):
        if Path(root).resolve() != selected.records.resolve():
            raise ValueError("Reviewed CLI attempted to lock another project scope")
        # The encompassing canonical lock is already held by this process.
        yield

    with original_lock(selected.records):
        identity_plan = value.get("identityPlan")
        if service._revision(operation, payload, identity_plan) != revision:
            raise control.ConflictError("Selected records changed before the guarded CLI lock; preview again")
        command = service._command(operation, payload)
        extras = recipes.apply_args(operation, payload, {"revisionBefore": value["sourceRevision"]}) if operation in recipes.RECIPES else []
        memory.coordination_lock = selected_lock
        try:
            if operation == "projects.add":
                captured = io.StringIO()
                with redirect_stdout(captured):
                    result = module.main([*command, *extras, "--apply"])
            else:
                result = module.main([*command, *extras, "--apply"])
            if result:
                raise ValueError("Reviewed CLI refused the guarded apply")
        finally:
            memory.coordination_lock = original_lock
        if operation == "projects.add":
            receipt = control._json(captured.getvalue().encode("utf-8"))
            if not isinstance(receipt, dict) or receipt.get("applied") is not True:
                raise ValueError("Reviewed child creation did not return its applied receipt")
            try:
                child = control.Controller(value["target"], project=payload["name"], allow_writes=True)
                identity = project_records.apply_identity_plan(child, identity_plan)
            except (OSError, ValueError, TypeError) as exc:
                receipt.update(complete=False, partial=True, identityPlan=copy.deepcopy(identity_plan),
                    warnings=[*receipt.get("warnings", []), "Child project was created, but its reviewed identity needs recovery or readback. Preserve the child and inspect before retrying: " + str(exc)])
            else:
                receipt.update(complete=True, partial=False, identity=identity)
            print(json.dumps(receipt, allow_nan=False))


if __name__ == "__main__":
    if sys.argv[1:] != ["--guarded-apply"]:
        sys.exit("This module exposes no arbitrary CLI execution interface")
    try:
        _guarded_worker(sys.stdin.buffer.read(64 * 1024 + 1))
    except control.ConflictError as exc:
        print("SYSTEMX guarded conflict: " + str(exc), file=sys.stderr)
        sys.exit(3)
    except (OSError, ValueError, TypeError) as exc:
        print("SYSTEMX guarded apply: " + str(exc), file=sys.stderr)
        sys.exit(2)
