"""Reviewed onboarding, fixed document editing and advisory settings controls.

All project input is data. Executable CLI code comes exclusively from the
SHA-pinned public runtime, and writes require a one-use, current preview.
"""
from __future__ import annotations

import copy
from contextlib import contextmanager, redirect_stdout
from datetime import datetime, timezone
import hashlib
import json
import importlib.util
import io
import math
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
import commands as cli_commands
from creation import CreationService
from project_records import prepare_identity
from lifecycle import LifecycleService, _version as release_order
from runtime import TrustedRuntime, VERSION as REVIEWED_VERSION

DOCUMENTS = ("GLOBAL/CONTEXT.md", "PLAN/MASTER-PLAN.md", "MEMORY/PROJECT.md", *(
    "AUTOBOT/" + name + ".MD" for name in
    ("Design", "Soul", "Memory", "Rules", "Research", "Brand", "Media", "Tokens", "Data", "Archive")))
OPERATIONS = ("project.create", "document.edit", "roles.init", "alpha.init", "beta.setup",
              "bot.add", "agenda.option", "access.decision", "project.update", *cli_commands.OPERATIONS)
CATALOGS = {"agenda": "AUTOBOT/AGENDA-SETTINGS.json", "access": "GLOBAL/ACCESS-MATRIX.json",
            "decisionRules": "GLOBAL/ACCESS-DECISION-RULES.json", "autobots": "AUTOBOT/CATALOG.json"}
REVISION_FILES = (*DOCUMENTS, *CATALOGS.values(), "AUTOBOT/AGENDA.json", "AUTOBOT/REQUESTS.json",
                  "AGENTB/BOTS.json", "AGENTB/AGENTB.MD", "AGENTB/MEMORY.md", "project.json")
MAX_DOCUMENT = 128 * 1024
MAX_DOCUMENTS = 512 * 1024
PREVIEW_SECONDS = 300
CLI_OPERATIONS = ("roles.init", "alpha.init", "beta.setup", "bot.add", "agenda.option", "access.decision")


def _hash(raw):
    return hashlib.sha256(raw).hexdigest()


def _fingerprint(value):
    return _hash(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode())


def _fields(payload, required=(), optional=()):
    if not isinstance(payload, dict) or set(payload) - set(required) - set(optional) or set(required) - set(payload):
        raise ValueError("Payload fields do not match this reviewed operation")
    return payload


def _text(value, name, maximum=2000, empty=False):
    return control._text(value, name, maximum, empty=empty)


def _target(value):
    _text(value, "Project directory", 4096)
    path = Path(value).expanduser()
    if not path.is_absolute() or not path.is_dir() or path == Path(path.anchor):
        raise ValueError("Choose an existing absolute containing project directory")
    for ancestor in (path, *path.parents):
        if control._link(ancestor):
            raise ValueError("Project directory must not traverse links or reparse points")
        if ancestor.name.casefold() in (".systemx", ".systemxp"):
            raise ValueError("Choose the containing project, not a SYSTEMX records directory")
        if ancestor != path and (ancestor / ".SYSTEMX").exists():
            raise ValueError("Use registered child-project scope instead of a nested installation")
    names = [p.name for p in path.iterdir() if p.name.casefold() == ".systemx"]
    if names and names != [".SYSTEMX"]:
        alias = path / ".systemx"
        legitimate = (set(names) == {".SYSTEMX", ".systemx"} and len(names) == 2
                      and alias.is_symlink() and os.readlink(alias) == ".SYSTEMX"
                      and alias.samefile(path / ".SYSTEMX"))
        if not legitimate:
            raise ValueError("Resolve conflicting SYSTEMX case paths before using project setup")
    if names:
        control._guard(path, ".SYSTEMX")
    return path.resolve(strict=True)


class SettingsService:
    def __init__(self, controller, state_dir, *, allow_writes=None):
        if allow_writes is not None and type(allow_writes) is not bool:
            raise ValueError("allow_writes must be boolean")
        self.controller = controller
        self.runtime = TrustedRuntime(state_dir)
        requested = controller.allow_writes if allow_writes is None and controller else bool(allow_writes)
        platform = os.name == "posix" and hasattr(os, "O_NOFOLLOW") and os.open in os.supports_dir_fd
        self.allow_writes = bool(requested and platform and (controller is None or controller.allow_writes))
        self.commands = cli_commands.CommandService(controller, state_dir, allow_writes=self.allow_writes)
        self.lifecycle = LifecycleService(controller, state_dir, allow_writes=self.allow_writes)
        self.creation = CreationService(state_dir)
        self._lock = threading.RLock()
        self._previews = {}

    def read(self):
        with self._lock:
            c = self.controller
            result = {"schemaVersion": 1, "operations": list(OPERATIONS), "writable": self.allow_writes,
                      "maxPayloadBytes": 192 * 1024,
                      "documents": [], "catalogs": {}, "agendaOptions": [],
                      "runtime": self.runtime.status(), "scope": None,
                      "commandCatalog": self.commands.catalog(), "lifecycle": self.lifecycle.status(),
                      "notice": "Access and Agenda record advisory intent; actual permissions remain external."}
            if c is None:
                return result
            snapshot = c.snapshot()
            result["scope"] = snapshot["scope"]
            total = 0
            for relative in DOCUMENTS:
                raw = control._bytes(c.records, relative, optional=True)
                if raw is None:
                    continue
                total += len(raw)
                if len(raw) > MAX_DOCUMENT or total > MAX_DOCUMENTS:
                    raise ValueError("Selected Markdown exceeds the advanced editor's read limit")
                result["documents"].append({"path": relative, "sha256": _hash(raw),
                                            "content": raw.decode("utf-8"), "editable": self.allow_writes})
            for key, relative in CATALOGS.items():
                result["catalogs"][key] = c._catalog(relative, {})
            # Distribution definitions may fall back; another scope's decisions never do.
            result["catalogs"]["access"] = {**result["catalogs"]["access"],
                                             "decisions": snapshot["accessDecisions"]}
            result["agendaOptions"] = snapshot["agenda"]["options"]
            result["revision"] = self._revision()
            return result

    def _revision(self):
        c = self.controller
        if c is None:
            return _fingerprint({"scope": None})
        _, _, _, canonical = c._canonical()
        files = {}
        for relative in REVISION_FILES:
            raw = control._bytes(c.records, relative, optional=True)
            files[relative] = None if raw is None else _hash(raw)
        return _fingerprint({"canonical": canonical, "files": files})

    def _project_revision(self, target, *, missing_scaffold=False):
        info = target.stat()
        root = target / ".SYSTEMX"
        files = dict.fromkeys((*control.CORE_FILES, *REVISION_FILES, "INSTALLATION.json", "VERSION"))
        if root.exists():
            control._guard(target, ".SYSTEMX")
            # Bound adoption CAS to canonical records and installation identity.
            for relative in (*control.CORE_FILES, *REVISION_FILES, "INSTALLATION.json", "VERSION"):
                raw = control._bytes(root, relative, optional=True)
                files[relative] = None if raw is None else _hash(raw)
        exists = root.exists()
        if exists and missing_scaffold and not any(value is not None for value in files.values()):
            # The native manager creates its private lock scaffold before a new
            # installation's final CAS. Normalize only that exact owned shape;
            # any user-created entry or version remains a different revision.
            if [p.name for p in root.iterdir()] == [".systemx"]:
                private = control._guard(root, ".systemx")
                if sorted(p.name for p in private.iterdir()) == ["update.lock"]:
                    control._bytes(root, ".systemx/update.lock")
                    exists = False
        return _fingerprint({"target": str(target), "identity": [info.st_dev, info.st_ino],
                             "exists": exists, "files": files})

    def _scope_args(self, command):
        c = self.controller
        if c is None:
            raise ValueError("Connect a project or complete Start New Project first")
        c._identity()
        args = ["--root", str(c.outer)]
        if c.project is not None:
            args += ["projects", *command, "--project", c.project]
        else:
            args += command
        return args

    def _run(self, args, *, apply=False, project_commands=True):
        raw = self.runtime.run([*args, *(["--apply"] if apply else [])], project_commands=project_commands)
        value = control._json(raw.encode())
        if not isinstance(value, dict):
            raise ValueError("Reviewed command did not return an object")
        return value

    def _run_guarded(self, item):
        c = self.controller
        request = {"target": str(c.target), "project": c.project,
                   "stateDir": str(self.runtime.state_dir), "operation": item["operation"],
                   "payload": item["payload"], "expectedRevision": item["revision"],
                   "remainingSeconds": item["deadline"] - time.monotonic(), "sentAt": time.time()}
        raw = json.dumps(request, allow_nan=False).encode("utf-8")
        if len(raw) > 2 * MAX_DOCUMENT:
            raise ValueError("Guarded settings request exceeds its bound")
        unknown = {"applied": None, "complete": False, "partial": True, "results": [],
                   "warnings": ["Settings apply did not return a confirmed receipt. Inspect the current records before retrying; partial writes may exist."]}
        with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
            try:
                process = subprocess.run([sys.executable, "-I", "-B", str(Path(__file__).resolve()), "--guarded-apply"],
                    input=raw, stdout=output, stderr=errors, cwd=Path(__file__).resolve().parent,
                    shell=False, timeout=45, check=False)
            except (OSError, subprocess.TimeoutExpired):
                return unknown
            output.seek(0); errors.seek(0)
            response, error = output.read(2 * 1024 * 1024 + 1), errors.read(8193)
        if process.returncode == 3:
            raise control.ConflictError("Selected settings changed before their guarded lock; review again")
        if process.returncode or len(response) > 2 * 1024 * 1024:
            return unknown
        try:
            receipt = control._json(response)
        except ValueError:
            return unknown
        if (not isinstance(receipt, dict) or receipt.get("operation") != item["operation"]
                or type(receipt.get("complete")) is not bool or type(receipt.get("partial")) is not bool
                or receipt.get("applied") is not None and type(receipt.get("applied")) is not bool):
            return unknown
        return receipt

    def _commands(self, operation, payload):
        if operation in ("roles.init", "alpha.init", "beta.setup"):
            _fields(payload)
            commands = {"roles.init": [["roles-init"]],
                        "alpha.init": [["autobot", "init"], ["agenda", "init"]],
                        "beta.setup": [["agent-beta", "setup"]]}[operation]
            return [self._scope_args(command) for command in commands]
        if operation == "bot.add":
            _fields(payload, ("name", "kind"), ("provider",))
            name = _text(payload["name"], "BOT name", 32)
            if not re.fullmatch(r"[A-Z][A-Z0-9_]{0,31}", name) or payload["kind"] not in ("bot", "dot"):
                raise ValueError("Use uppercase BOT_NAME and bot or dot kind")
            provider = _text(payload.get("provider", ""), "Provider reference", 160, empty=True)
            if provider:
                raise ValueError("Local BOT/DOT workspaces have no provider identity; leave provider empty")
            return [self._scope_args(["agent-beta", "bot-add", name, "--kind", payload["kind"],
                                      "--source", "local", "--provider", provider])]
        common = ("id", "evidence", "reviewedAt")
        if operation == "agenda.option":
            _fields(payload, (*common, "botId", "state", "rules", "reason"), ("accessDecisionId",))
            if payload["state"] not in ("include", "exclude"):
                raise ValueError("Agenda state must be include or exclude")
            if payload["rules"] not in DOCUMENTS or not payload["rules"].startswith("AUTOBOT/"):
                raise ValueError("Select the fixed AUTOBOT rules path from the Agenda catalog")
            prefix, verb = "AGA", "set"
            arguments = ["--bot", _text(payload["botId"], "AUTOBOT ID", 64),
                         "--value", payload["state"], "--provider-rules", _text(payload["rules"], "Rules path", 512),
                         "--reason", _text(payload["reason"], "Reason"),
                         "--access-decision-id", _text(payload.get("accessDecisionId", ""), "Access ID", 64, empty=True)]
            revision_key = "agendaRevision"
        elif operation == "access.decision":
            _fields(payload, (*common, "actor", "resource", "action", "environment", "decision", "owner"),
                    ("policyRef", "recheck"))
            if payload["decision"] not in ("reviewed-intent", "denied", "gap"):
                raise ValueError("Access decision must be reviewed-intent, denied or gap")
            prefix, verb = "ACC", "decision-add"
            arguments = []
            for field in ("actor", "resource", "action", "environment", "decision", "owner"):
                arguments += ["--" + field, _text(payload[field], field)]
            for field, flag in (("policyRef", "policy-ref"), ("recheck", "recheck")):
                arguments += ["--" + flag, _text(payload.get(field, ""), field, empty=True)]
            revision_key = "accessRevision"
        else:
            raise ValueError("Unsupported settings operation")
        identifier = _text(payload["id"], "Record ID", 64)
        if not re.fullmatch(prefix + r"-[0-9]{3,12}", identifier) or int(identifier.split("-")[1]) == 0:
            raise ValueError("Use a positive " + prefix + "-001 style record ID")
        evidence = control._strings(payload["evidence"], "Evidence", maximum=16, required=True)
        reviewed = _text(payload["reviewedAt"], "Review timestamp", 80)
        self.controller.memory.timestamp(reviewed)
        status = self._run(self._scope_args(["agenda", "status"]))
        if not status.get(revision_key):
            raise ValueError("Initialize Agent Alpha and Agenda before recording decisions or options")
        arguments += ["--id", identifier, "--reviewed-at", reviewed,
                      "--expected-revision", status[revision_key]]
        for ref in evidence:
            arguments += ["--evidence", ref]
        return [self._scope_args(["agenda", verb, *arguments])]

    def preview(self, operation, payload):
        with self._lock:
            if operation not in OPERATIONS:
                raise ValueError("Unsupported settings operation")
            try:
                size = len(json.dumps(payload, ensure_ascii=False, allow_nan=False).encode())
            except (TypeError, ValueError, UnicodeError, RecursionError) as exc:
                raise ValueError("Invalid settings payload") from exc
            if size > 192 * 1024:
                raise ValueError("Settings payload exceeds its 192 KiB transport budget")
            if operation == "project.update":
                proposal = self.lifecycle.preview(payload)
                return {**proposal, "previewId": "lifecycle:" + proposal["previewId"], "operation": operation}
            if operation in cli_commands.OPERATIONS:
                proposal = self.commands.preview(operation, payload)
                return {**proposal, "previewId": "command:" + proposal["previewId"], "operation": operation}
            payload = copy.deepcopy(payload)
            before = None
            commands = []
            extra = {}
            if operation == "project.create":
                _fields(payload, ("target", "name", "purpose", "outcome"), ("audience", "constraints"))
                target = _target(payload["target"])
                revision = self._project_revision(target)
                for field in ("name", "purpose", "outcome", "audience", "constraints"):
                    payload[field] = _text(payload.get(field, ""), field, 4000, empty=field in ("audience", "constraints"))
                managed = (target / ".SYSTEMX/INSTALLATION.json").is_file()
                if (target / ".SYSTEMX").exists() and not managed:
                    existing = control._bytes(target / ".SYSTEMX", "VERSION", optional=True)
                    if existing is not None:
                        try:
                            current = existing.decode("utf-8").strip()
                            ordering = release_order(current)
                        except (ValueError, UnicodeError) as exc:
                            raise ValueError("Existing unmanaged VERSION needs manual review; its files were preserved") from exc
                        if ordering > release_order(REVIEWED_VERSION):
                            raise ValueError("Existing unmanaged SYSTEMX is newer than the reviewed release; update the add-on before adopting older defaults")
                core = self.runtime.prepare()
                command = ["first-run", "--target", str(target), "--profile", "project"]
                if not managed:
                    command += ["--source", str(core)]
                after = self._run(command, project_commands=False)
                identity_plan = prepare_identity(target / ".SYSTEMX")
                extra = {"target": str(target), "new": not (target / ".SYSTEMX").exists(), "command": command,
                         "identityPlan": identity_plan}
                summary = "Install/adopt reviewed SYSTEMX; write supplied intake only for a new installation"
                after = {"installation": after, "intake": {k: v for k, v in payload.items() if k != "target"},
                         "preserveExistingContext": not extra["new"], "identity": identity_plan}
            elif operation == "document.edit":
                _fields(payload, ("path", "content", "expectedSha256"))
                if self.controller is None or payload["path"] not in DOCUMENTS:
                    raise ValueError("Choose a fixed editable document in the selected scope")
                content = _text(payload["content"], "Markdown content", MAX_DOCUMENT, empty=True)
                if len(content.encode()) > MAX_DOCUMENT:
                    raise ValueError("Markdown exceeds 128 KiB")
                raw, signature = control._bytes(self.controller.records, payload["path"], with_document_signature=True)
                if payload["expectedSha256"] != _hash(raw):
                    raise control.ConflictError("Document changed; refresh and review it again")
                extra["documentSignature"] = signature
                before = {"path": payload["path"], "sha256": _hash(raw), "content": raw.decode()}
                after = {"path": payload["path"], "sha256": _hash(content.encode()), "content": content,
                         "agendaReviewRequired": payload["path"].startswith("AUTOBOT/")}
                revision = self._revision()
                summary = "Replace the selected Markdown after reviewing its complete before/after"
            else:
                if self.controller is None:
                    raise ValueError("Connect a project first")
                revision = self._revision()
                commands = self._commands(operation, payload)
                after = [self._run(command) for command in commands]
                summary = "Record selected-scope " + operation + "; no provider or permission is started"
            # Detect races while expensive runtime previews execute.
            actual = self._project_revision(_target(extra["target"])) if operation == "project.create" else self._revision()
            if actual != revision:
                raise control.ConflictError("Settings changed during preview; inspect and retry")
            now = time.monotonic()
            self._previews = {key: value for key, value in self._previews.items() if value["deadline"] > now}
            if len(self._previews) >= 32:
                self._previews.pop(next(iter(self._previews)))
            identifier = uuid.uuid4().hex
            expires = datetime.fromtimestamp(time.time() + PREVIEW_SECONDS, timezone.utc).isoformat().replace("+00:00", "Z")
            self._previews[identifier] = {"operation": operation, "payload": payload, "revision": revision,
                                          "commands": commands, "deadline": now + PREVIEW_SECONDS, **extra}
            return {"previewId": identifier, "expectedRevision": revision, "revision": revision,
                    "operation": operation, "summary": summary, "before": before, "after": after,
                    "target": extra.get("target") or (str(self.controller.target) if self.controller else None),
                    "expiresAt": expires, "canApply": self.allow_writes}

    def apply(self, preview_id, expected_revision):
        with self._lock:
            if not self.allow_writes:
                raise control.ReadOnlyError("Enable reviewed writes for this plugin session first")
            if isinstance(preview_id, str) and preview_id.startswith("lifecycle:"):
                return self.lifecycle.apply(preview_id[len("lifecycle:"):], expected_revision)
            if isinstance(preview_id, str) and preview_id.startswith("command:"):
                return self.commands.apply(preview_id[len("command:"):], expected_revision)
            item = self._previews.pop(preview_id, None)
            if item is None or item["deadline"] <= time.monotonic() or expected_revision != item["revision"]:
                raise control.ConflictError("Preview expired, was used, or does not match its revision")
            operation, payload = item["operation"], item["payload"]
            actual = self._project_revision(_target(item["target"])) if operation == "project.create" else self._revision()
            if actual != expected_revision:
                raise control.ConflictError("Selected records changed after preview; refresh and review")
            result = {"applied": True, "operation": operation, "executedProvider": False, "accessGranted": False}
            if operation == "project.create":
                target = Path(item["target"])
                setup = self.creation.apply(target, {}, expected_revision, item["new"],
                                            identity_plan=item["identityPlan"])
                installed = setup.get("installation")
                if not isinstance(installed, dict):
                    installed = {}
                if setup.get("applied") is not True or setup.get("complete") is not True:
                    return {**result, **setup, "operation": operation, "target": str(target),
                            "project": {"target": str(target)}, "installation": installed,
                            "contextPreserved": None, "intakeApplied": False, "intakeChangedPaths": []}
                intake_applied = False
                intake_attempted = False
                intake_changed_paths = []
                warnings = []
                result.update({"target": str(target), "project": {"target": str(target)},
                               "installation": installed, "remaining": installed.get("nextSteps", []),
                               "identity": setup.get("identity")})
                try:
                    adopted = control.Controller(target, allow_writes=True)
                    if item["new"]:
                        core = self.runtime.prepare()
                        context = "\n## Reviewed project intake\n\n" + "\n\n".join(
                            "**" + label + ":** " + payload[field] for field, label in
                            (("name", "Name"), ("purpose", "Purpose"), ("audience", "Audience"), ("constraints", "Constraints"))
                            if payload[field]) + "\n"
                        plan = "\n## Reviewed outcome\n\n" + payload["outcome"] + "\n\nAcceptance and implementation tasks remain to be defined by Agent 0 and the user.\n"
                        with adopted._lock, adopted.memory.coordination_lock(adopted.records):
                            adopted._identity()
                            proposed = []
                            for relative, addition in (("GLOBAL/CONTEXT.md", context), ("PLAN/MASTER-PLAN.md", plan)):
                                raw = control._bytes(adopted.records, relative)
                                seed = control._bytes(core, relative)
                                if raw != seed:
                                    raise control.ConflictError("A new context document changed; existing content was preserved")
                                proposed.append((relative, raw.decode() + addition))
                            for relative, content in proposed:
                                intake_attempted = True
                                adopted.memory.atomic_write(adopted.records, relative, content)
                                intake_changed_paths.append(relative)
                            intake_applied = True
                    result["snapshot"] = adopted.snapshot()
                except (OSError, ValueError) as exc:
                    warnings.append("Installation completed; intake or readback needs review: " + str(exc))
                preserved = False if intake_changed_paths else None if intake_attempted else True
                result.update({"contextPreserved": preserved, "intakeApplied": intake_applied,
                               "intakeChangedPaths": intake_changed_paths,
                               "complete": not warnings, "partial": bool(warnings), "warnings": warnings})
                return result
            c = self.controller
            if operation == "document.edit":
                with c._lock, c.memory.coordination_lock(c.records):
                    if self._revision() != expected_revision:
                        raise control.ConflictError("Selected records changed before document apply")
                    raw, signature = control._bytes(c.records, payload["path"], with_document_signature=True)
                    if signature != item["documentSignature"] or _hash(raw) != payload["expectedSha256"]:
                        raise control.ConflictError("Document or its permissions changed before apply")
                    content = payload["content"].encode()
                    if content != raw:
                        control._replace_document(c.records, payload["path"], content, signature)
                    else:
                        result["applied"] = False
                    result["document"] = {"path": payload["path"], "sha256": _hash(content)}
                    result["agendaReviewRequired"] = payload["path"].startswith("AUTOBOT/")
            else:
                result.update(self._run_guarded(item))
            try:
                result["settings"] = self.read()
                result["snapshot"] = c.snapshot()
            except (OSError, ValueError) as exc:
                result.update({"complete": False, "partial": True,
                               "warnings": [*result.get("warnings", []),
                                            "Reviewed write completed; readback needs review: " + str(exc)]})
            return result


def _guarded_settings_worker(raw):
    if len(raw) > 2 * MAX_DOCUMENT:
        raise ValueError("Guarded settings request exceeds its bound")
    request = control._json(raw)
    fields = {"target", "project", "stateDir", "operation", "payload", "expectedRevision", "remainingSeconds", "sentAt"}
    if not isinstance(request, dict) or set(request) != fields or request["operation"] not in CLI_OPERATIONS:
        raise ValueError("Invalid fixed settings request")
    if not isinstance(request["expectedRevision"], str) or not re.fullmatch(r"[0-9a-f]{64}", request["expectedRevision"]):
        raise ValueError("Invalid settings revision")
    remaining, sent = request["remainingSeconds"], request["sentAt"]
    if (type(remaining) not in (int, float) or type(sent) not in (int, float)
            or not math.isfinite(remaining) or not math.isfinite(sent) or not 0 < remaining <= PREVIEW_SECONDS):
        raise control.ConflictError("Settings preview expired")
    elapsed = time.time() - sent
    if not 0 <= elapsed < remaining:
        raise control.ConflictError("Settings request expired or clock moved backwards")
    deadline = time.monotonic() + remaining - elapsed
    c = control.Controller(request["target"], project=request["project"], allow_writes=True)
    service = SettingsService(c, request["stateDir"])
    if not service.allow_writes:
        raise control.ReadOnlyError("Guarded settings writes are unavailable on this platform")
    core = service.runtime.prepare()
    path = core / "scripts/systemx.py"
    spec = importlib.util.spec_from_file_location("_systemx_reviewed_settings", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["systemx"] = module
    exec(compile(path.read_bytes(), str(path), "exec"), module.__dict__)
    memory = module.project_memory
    original_lock = memory.coordination_lock
    @contextmanager
    def same_scope(root, *args, **kwargs):
        if Path(root).resolve() != c.records.resolve():
            raise ValueError("Settings attempted another scope")
        yield
    completed = []
    with original_lock(c.records):
        if time.monotonic() >= deadline or service._revision() != request["expectedRevision"]:
            raise control.ConflictError("Settings changed before the canonical lock")
        commands = service._commands(request["operation"], request["payload"])
        memory.coordination_lock = same_scope
        try:
            for command in commands:
                output = io.StringIO()
                try:
                    with redirect_stdout(output):
                        result = module.main([*command, "--apply"])
                    text = output.getvalue().encode("utf-8")
                    if result or len(text) > 2 * 1024 * 1024:
                        raise ValueError("Reviewed settings step did not return a bounded result")
                    completed.append(control._json(text))
                except Exception as exc:
                    return {"operation": request["operation"], "applied": True if completed else None,
                            "complete": False, "partial": True, "results": completed,
                            "warnings": ["Reviewed settings steps need inspection before retrying: " + str(exc)[:1500]]}
        finally:
            memory.coordination_lock = original_lock
    return {"operation": request["operation"], "applied": True, "complete": True,
            "partial": False, "results": completed, "warnings": []}


if __name__ == "__main__":
    if sys.argv[1:] != ["--guarded-apply"]:
        sys.exit("No arbitrary settings execution interface is exposed")
    try:
        print(json.dumps(_guarded_settings_worker(sys.stdin.buffer.read(2 * MAX_DOCUMENT + 1)), allow_nan=False))
    except control.ConflictError as exc:
        print("Settings conflict: " + str(exc), file=sys.stderr)
        sys.exit(3)
    except (OSError, ValueError, TypeError) as exc:
        print("Guarded settings refused: " + str(exc), file=sys.stderr)
        sys.exit(2)
