"""Local, typed Agent Y lifecycle and nonce-bound worker cancellation.

No HTTP listener, arbitrary executable, credential collection or provider
stdout is exposed. Provider execution is explicitly reviewed and can use that
provider's own network/authentication; SYSTEMX itself stays a local adapter.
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
import secrets
import select
import shutil
import signal
import socket
import stat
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

OPERATIONS = ("workers.prepare", "workers.run", "workers.stop", "workers.abandon", "workers.recover", "workers.archive")
READS = ("workers.jobs", "workers.job", "workers.archived", "workers.show", "workers.providers", "workers.validate")
MAX_INPUT = 96 * 1024
MAX_OUTPUT = 256 * 1024
MAX_JOBS = 128
_PROCESSES = {}
_PROCESS_LOCK = threading.RLock()
_RUN_FOLDER = None
_SUPERVISOR = None


def _bundled_codex():
    if sys.platform == "darwin":
        path = Path("/Applications/Codex.app/Contents/Resources/codex-cli/bin/codex")
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)
    return None


def _provider_path(name):
    return shutil.which(name) or (_bundled_codex() if name == "codex" else None)


def _stamp():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def _field(key, label, kind="text", *, required=True, options=None, maximum=2000):
    result = {"key": key, "label": label, "type": kind, "required": required, "maxLength": maximum}
    if options:
        result["options"] = list(options)
    return result


FIELDS = {
    "workers.prepare": [_field("task", "Canonical task in progress", maximum=64),
        _field("provider", "Installed provider CLI", "select", options=("codex", "copilot", "muse")),
        _field("base", "Observed origin base branch", maximum=80),
        _field("prompt", "Task prompt (no credentials)", "textarea", maximum=65536),
        _field("allowPaths", "Allowed repository paths, one per line", "lines", maximum=1024),
        _field("branch", "Owned branch (optional)", required=False, maximum=120),
        _field("model", "Provider model (optional)", required=False, maximum=80)],
    "workers.run": [_field("jobId", "Prepared Agent Y channel ID", maximum=64)],
    "workers.stop": [_field("runId", "Local run ID", maximum=32), _field("reason", "Stop reason", "textarea")],
    "workers.abandon": [_field("jobId", "Unrun channel ID", maximum=64), _field("reason", "Abandonment reason", "textarea")],
    "workers.recover": [_field("jobId", "Stranded channel ID", maximum=64)],
    "workers.archive": [_field("runId", "Completed local run ID", maximum=32)],
    "workers.jobs": [], "workers.job": [_field("runId", "Local run ID", maximum=32)],
    "workers.archived": [{"key": "offset", "label": "First archived receipt", "type": "integer", "required": False, "default": 0, "minimum": 0, "maximum": 1000000},
                         {"key": "limit", "label": "Maximum receipts", "type": "integer", "required": False, "default": 25, "minimum": 1, "maximum": 50}],
    "workers.show": [_field("jobId", "Agent Y channel ID", maximum=64)],
    "workers.providers": [], "workers.validate": [],
}
LABELS = {"workers.prepare": "Prepare a local CLI worker", "workers.run": "Launch prepared worker",
    "workers.stop": "Request worker stop", "workers.abandon": "Abandon unrun worker",
    "workers.archive": "Archive completed local run receipt", "workers.archived": "Archived local run receipts",
    "workers.recover": "Recover ended worker", "workers.jobs": "Local worker jobs",
    "workers.job": "Inspect local worker job", "workers.show": "Inspect Agent Y channel",
    "workers.providers": "Installed provider availability", "workers.validate": "Validate worker records"}
_SECRET = re.compile(r"(?:sk-[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY-----|Bearer\s+[A-Za-z0-9._-]{24,})")


def _payload(action, payload):
    if action not in FIELDS or not isinstance(payload, dict):
        raise ValueError("Unsupported typed worker action")
    fields = {item["key"]: item for item in FIELDS[action]}
    if set(payload) - set(fields):
        raise ValueError("Unknown worker fields; arbitrary commands are not accepted")
    values = {}
    for key, spec in fields.items():
        value = payload.get(key, spec.get("default"))
        if value is None or value == "":
            if spec["required"]:
                raise ValueError(spec["label"] + " is required")
            continue
        if spec["type"] == "integer":
            if type(value) is not int or not spec["minimum"] <= value <= spec["maximum"]:
                raise ValueError("Choose an integer within the advertised bounds")
            values[key] = value
        elif spec["type"] == "lines":
            values[key] = control._strings(value, spec["label"], maximum=32, item_maximum=1024, required=True)
        else:
            values[key] = control._text(value, spec["label"], spec["maxLength"])
            if len(value.encode("utf-8")) > spec["maxLength"]:
                raise ValueError("Worker field exceeds its UTF-8 bound")
            if spec["type"] == "select" and value not in spec["options"]:
                raise ValueError("Choose an advertised provider")
            if key in ("prompt", "reason") and _SECRET.search(value):
                raise ValueError("Credential-shaped material is not accepted in worker prompts or reasons")
    for key in ("task",):
        if key in values and not re.fullmatch(r"TASK-[0-9]{3,12}", values[key]):
            raise ValueError("Choose a canonical TASK ID")
    if "jobId" in values and not re.fullmatch(r"Y-[0-9a-f]{20}", values["jobId"]):
        raise ValueError("Choose an existing Agent Y channel ID")
    if "runId" in values and not re.fullmatch(r"[0-9a-f]{32}", values["runId"]):
        raise ValueError("Choose an existing local run ID")
    return values


def _private_directory(path, *, create=False):
    path = Path(path).expanduser().absolute()
    for entry in reversed((path, *path.parents)):
        if control._link(entry) or (entry.exists() and not entry.is_dir()):
            raise ValueError("Worker state cannot traverse links or non-directories")
    if create:
        path.mkdir(parents=True, exist_ok=True, mode=0o700)
    if path.exists():
        info = path.stat()
        if hasattr(os, "getuid") and (info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o077):
            raise ValueError("Worker state directory must be private to its owner")
    return path


def _atomic(directory, name, value, *, exclusive=False):
    directory = _private_directory(directory, create=True)
    raw = (json.dumps(value, ensure_ascii=False, allow_nan=False) + "\n").encode()
    if len(raw) > MAX_OUTPUT:
        raise ValueError("Worker receipt exceeds its bound")
    if exclusive:
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(directory / name, flags, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(raw); stream.flush(); os.fsync(stream.fileno())
        return
    control._guard(directory, name, missing=True)
    fd, temporary = tempfile.mkstemp(prefix="receipt-", dir=directory)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(raw); stream.flush(); os.fsync(stream.fileno())
        os.replace(temporary, directory / name)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _private_data(directory, name, *, optional=False):
    path = Path(directory) / name
    if optional and not path.exists() and not control._link(path):
        return None
    path = control._guard(directory, name)
    info = path.stat()
    if hasattr(os, "getuid") and (info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o077):
        raise ValueError("Worker identity and receipt files must remain private to their owner")
    return control._data(directory, name)


def _core(runtime):
    core = runtime.prepare()
    path = core / "scripts/systemx.py"
    spec = importlib.util.spec_from_file_location("_systemx_worker_reviewed_core", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["systemx"] = module
    exec(compile(path.read_bytes(), str(path), "exec"), module.__dict__)
    return module


def _harden_git(y, repo):
    """Disable repository-configured programs and network orchestration.

    Origin tracking refs are explicitly local observations, not remote claims.
    The selected provider remains independently responsible for its network.
    """
    def git(directory, *args, timeout=y.GIT_TIMEOUT):
        env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
        env["GIT_TERMINAL_PROMPT"] = "0"
        configs = ["core.hooksPath=" + os.devnull, "core.fsmonitor=false", "commit.gpgsign=false",
                   "diff.external=", "core.pager=cat", "protocol.allow=never"]
        # A local filter command can otherwise execute during status/checkout.
        probe = subprocess.run(["git", "-c", "core.fsmonitor=false", "config", "--name-only", "--get-regexp",
                                r"^filter\..*\.(process|smudge|clean|required)$"],
                               cwd=str(directory), env=env, capture_output=True, text=True, timeout=10)
        if probe.returncode not in (0, 1) or len(probe.stdout.encode()) > 65536:
            raise ValueError("Git filter configuration cannot be inspected within its bound")
        for key in probe.stdout.splitlines():
            if not re.fullmatch(r"filter\.[A-Za-z0-9_.-]+\.(?:process|smudge|clean|required)", key):
                raise ValueError("Unsupported Git filter configuration needs review")
            configs.append(key + ("=false" if key.endswith(".required") else "="))
        argv = ["git", *[piece for config in configs for piece in ("-c", config)], *args]
        return y._command(argv, cwd=directory, timeout=timeout, env=env)
    y._git = git
    def local_head(directory, branch):
        if Path(directory).resolve() != repo:
            raise ValueError("Local run attempted another repository")
        return git(directory, "rev-parse", "--verify", "refs/remotes/origin/" + branch + "^{commit}")
    y._remote_head = local_head


class WorkerService:
    def __init__(self, controller, state_dir, *, allow_writes=None):
        if allow_writes is not None and type(allow_writes) is not bool:
            raise ValueError("allow_writes must be boolean")
        self.controller = controller
        self.state_dir = Path(state_dir).expanduser().absolute()
        self.runtime = TrustedRuntime(self.state_dir)
        self.allow_writes = bool(controller and controller.allow_writes and allow_writes is not False)
        self._lock = threading.RLock()
        self._previews = {}

    def _controller(self):
        if self.controller is None:
            raise ValueError("Select an existing project before managing workers")
        self.controller._identity()
        return self.controller

    def _scope(self):
        c = self.controller
        return None if c is None else {"projectRoot": str(c.target), "recordsPath": str(c.records),
            "kind": "project" if c.project else "root", "name": c.project or ".SYSTEMX"}

    def catalog(self):
        references = {"workers.jobs": "Native local worker receipt list", "workers.job": "Native local worker receipt inspection",
            "workers.archived": "Native local receipt archive inspection", "workers.stop": "Native recorded worker cancellation",
            "workers.archive": "Native completed receipt archive"}
        actions = [{"id": key, "family": "workers" if key != "workers.providers" else "providers",
                    "label": LABELS[key], "mode": "preview" if key in OPERATIONS else "read",
                    "fields": copy.deepcopy(FIELDS[key]), "cli": references.get(key, "agent-y " + key.split(".")[-1]),
                    "notice": "Local control only. Launching a provider may use its network/account; no push or PR is enabled."}
                   for key in (*READS, *OPERATIONS)]
        return {"actions": actions, "scope": self._scope(), "writable": self.allow_writes,
                "disabledActions": [{"id": "workers." + key, "label": label, "reason": "Remote GitHub mutation is disabled in local mode"}
                    for key, label in (("pr-ready", "Publish PR readiness"), ("pr-close", "Close remote PR"), ("pr-cleanup", "Delete merged remote branch"))],
                "notice": "No provider starts while browsing or preparing a preview. Provider authentication remains with its installed app."}

    def _base(self):
        c = self._controller()
        return self.state_dir / "worker-jobs" / _digest(str(c.records))[:24]

    def _revision(self, action, payload):
        c = self._controller()
        files = {}
        for name in ("AGENTS/agent.y/JOBS.json", *(('state/agent-y/' + payload['jobId'] + '.json',) if payload.get('jobId') else ())):
            raw = control._bytes(c.records, name, optional=True)
            files[name] = None if raw is None else hashlib.sha256(raw).hexdigest()
        if payload.get("runId"):
            path, request = self._request(payload["runId"])
            raw = control._bytes(path, "stop.json", optional=True)
            files["runtimeRequest"] = _digest(request)
            files["stopRequest"] = None if raw is None else hashlib.sha256(raw).hexdigest()
            files["result"] = control._data(path, "result.json", optional=True)
        if action == "workers.recover":
            for path, request in self._matching_runs(payload["jobId"]):
                files["recovery:" + path.name] = {name: _private_data(path, name, optional=True)
                    for name in ("runner.json", "provider-result.json", "result.json")}
        return _digest({"canonical": c._canonical()[3], "files": files})

    def _matching_runs(self, channel):
        base = _private_directory(self._base())
        result = []
        if base.exists():
            for index, path in enumerate(base.iterdir()):
                if index > MAX_JOBS + 1:
                    raise ValueError("Active worker receipt count exceeds its bound")
                if re.fullmatch(r"[0-9a-f]{32}", path.name):
                    path, request = self._request(path.name)
                    with _PROCESS_LOCK:
                        owned = _PROCESSES.get(str(path))
                        if owned is not None:
                            owned.poll()  # Reap our ended child before core's dead-owner probe.
                    if request["payload"]["jobId"] == channel:
                        result.append((path, request))
        return result

    def _recovery_guard(self, channel, owner_pid=None):
        matching = []
        for path, request in self._matching_runs(channel):
            if _private_data(path, "result.json", optional=True) is not None:
                continue
            runner = _private_data(path, "runner.json", optional=True)
            if (isinstance(runner, dict) and (owner_pid is None or runner.get("pid") == owner_pid)
                    and runner.get("nonce") == request["nonce"] and runner.get("host") == socket.gethostname()):
                pid = runner.get("pid")
                if type(pid) is not int or pid <= 0:
                    raise ValueError("Recorded runner ownership is invalid")
                try:
                    os.kill(pid, 0)
                except ProcessLookupError:
                    matching.append((path, request))
                else:
                    if owner_pid is not None:
                        raise ValueError("Recorded runner is still alive; request stop instead")
        for path, request in matching:
            cleanup = _private_data(path, "provider-result.json", optional=True)
            if (not isinstance(cleanup, dict) or cleanup.get("nonce") != request["nonce"]
                    or cleanup.get("providerProcessEnded") is not True or cleanup.get("providerGroupEnded") is not True):
                raise ValueError("The ended controller's provider cleanup is not confirmed yet; refresh worker status before recovery")
        return matching

    def _reconcile_recovery(self, channel, runs, canonical_state="failed"):
        count = 0
        for path, request in runs:
            if _private_data(path, "result.json", optional=True) is None:
                cleanup = _private_data(path, "provider-result.json")
                if cleanup.get("nonce") != request["nonce"] or cleanup.get("providerProcessEnded") is not True or cleanup.get("providerGroupEnded") is not True:
                    raise ValueError("Provider cleanup identity changed before recovery receipt")
                _atomic(path, "result.json", {"state": "recovered", "finishedAt": _stamp(),
                    "providerOutputStored": False, "providerCleanupConfirmed": True,
                    "channelId": channel, "canonicalState": canonical_state,
                    "notice": "The ended controller was recovered after its owned provider cleanup. The preserved task and worktree have not been accepted."}, exclusive=True)
                count += 1
        return count

    def _request(self, identifier):
        if not re.fullmatch(r"[0-9a-f]{32}", identifier):
            raise ValueError("Invalid local worker ID")
        path = self._base() / identifier
        if not path.exists() and not control._link(path):
            path = self._base() / "archive" / identifier
        path = _private_directory(path)
        value = _private_data(path, "request.json")
        c = self._controller()
        fields = {"target", "project", "stateDir", "operation", "payload", "apply", "expectedRevision", "candidate", "runId", "nonce", "createdAt"}
        if (not isinstance(value, dict) or set(value) != fields or value.get("runId") != identifier or value.get("target") != str(c.target)
                or value.get("project") != c.project or value.get("operation") != "workers.run" or value.get("apply") is not True
                or value.get("stateDir") != str(self.state_dir)
                or not re.fullmatch(r"[0-9a-f]{64}", str(value.get("expectedRevision", "")))
                or not re.fullmatch(r"[0-9a-f]{64}", str(value.get("nonce", "")))):
            raise ValueError("Worker belongs to another project or has invalid private identity")
        _payload("workers.run", value["payload"])
        return path, value

    def _inspect_channels(self, controller):
        # A running worker may atomically replace JOBS.json during a status
        # read. Revalidate the project and take one fresh, fully guarded read.
        # Preview and Apply must continue to reject the original conflict.
        try:
            return control._data(controller.records, "AGENTS/agent.y/JOBS.json", optional=True) or {"jobs": []}
        except control.ConflictError:
            controller._identity()
            return control._data(controller.records, "AGENTS/agent.y/JOBS.json", optional=True) or {"jobs": []}

    def _summary(self, identifier, *, details=False, observed=None):
        path, request = self._request(identifier)
        result = _private_data(path, "result.json", optional=True)
        stopped = _private_data(path, "stop.json", optional=True)
        provider_ready = _private_data(path, "provider-ready.json", optional=True)
        provider_result = _private_data(path, "provider-result.json", optional=True)
        provider_ended = provider_ready is None or (isinstance(provider_result, dict)
            and provider_result.get("nonce") == request["nonce"] and provider_result.get("providerProcessEnded") is True
            and provider_result.get("providerGroupEnded") is True)
        with _PROCESS_LOCK:
            process = _PROCESSES.get(str(path))
            alive = process is not None and process.poll() is None
        state = result.get("state") if isinstance(result, dict) else "stopping" if stopped else "running" if alive else "unobserved"
        public_result = result
        if isinstance(result, dict) and not details:
            public_result = {key: result.get(key) for key in ("state", "finishedAt", "providerOutputStored", "errorType", "notice")}
            inner = result.get("result")
            if isinstance(inner, dict):
                job = inner.get("job", {})
                public_result["channel"] = {key: job.get(key) for key in ("id", "state", "headOid", "exitCode")}
        canonical = observed
        if canonical is None:
            canonical = control._data(self._controller().records, "AGENTS/agent.y/JOBS.json", optional=True) or {"jobs": []}
        channel = next((row for row in canonical.get("jobs", []) if row.get("id") == request["payload"]["jobId"]), {})
        can_recover = result is None and self._can_recover(channel)
        return {"runId": identifier, "channelId": request["payload"]["jobId"], "operation": "workers.run",
                "state": state, "createdAt": request["createdAt"], "updatedAt": result.get("finishedAt") if isinstance(result, dict) else None,
                "canStop": result is None and stopped is None and not can_recover,
                "canRecover": can_recover,
                "canArchive": result is not None and not alive and provider_ended and path.parent.name != "archive",
                "archived": path.parent.name == "archive",
                "result": public_result, "notice": "A reconnected runner remains unobserved until its receipt arrives. Stop requests preserve its worktree."}

    def _can_recover(self, row):
        identifier = row.get("id", "")
        if not isinstance(identifier, str) or not re.fullmatch(r"Y-[0-9a-f]{20}", identifier):
            return False
        if row.get("state") != "running":
            try:
                runs = self._recovery_guard(identifier)
                return any(_private_data(path, "result.json", optional=True) is None for path, _request in runs)
            except (OSError, ValueError, TypeError):
                return False
        try:
            c = self._controller()
            sidecar = _private_data(control._guard(c.records, "state/agent-y"), identifier + ".json")
            owner = sidecar.get("runOwner", {})
            if (owner.get("host") != socket.gethostname() or type(owner.get("pid")) is not int or owner["pid"] <= 0
                    or not row.get("runId") or owner.get("token") != row["runId"]):
                return False
            os.kill(owner["pid"], 0)
        except ProcessLookupError:
            try:
                self._recovery_guard(identifier, owner["pid"])
                return True
            except (OSError, ValueError):
                return False
        except (OSError, ValueError, TypeError):
            return False
        return False

    def inspect(self, action, payload=None):
        values = _payload(action, {} if payload is None else payload)
        if action not in READS:
            raise ValueError("Not a worker inspection")
        c = self._controller()
        if action == "workers.job":
            return {"job": self._summary(values["runId"], details=True, observed=self._inspect_channels(c)),
                    "scope": self._scope()}
        if action in ("workers.jobs", "workers.archived"):
            base = _private_directory(self._base() / "archive" if action == "workers.archived" else self._base())
            entries = []
            offset, limit = (values["offset"], values["limit"]) if action == "workers.archived" else (0, MAX_JOBS)
            scanned = 0
            if base.exists():
                for p in base.iterdir():
                    if not re.fullmatch(r"[0-9a-f]{32}", p.name):
                        continue
                    if scanned >= offset:
                        entries.append(p)
                        if len(entries) >= limit + 1:
                            break
                    scanned += 1
            data = self._inspect_channels(c)
            jobs = [self._summary(p.name, observed=data) for p in entries[:limit]]
            channels = [{**{key: row.get(key) for key in ("id", "task", "provider", "state", "headOid", "exitCode", "updatedAt")},
                         "availableOperations": ["workers.run", "workers.abandon"] if row.get("state") == "prepared"
                            else ["workers.recover"] if self._can_recover(row) else []}
                        for row in data.get("jobs", []) if isinstance(row, dict)]
            return {"jobs": jobs, "channels": channels, "scope": self._scope(), "observedAt": _stamp(),
                    "offset": offset, "hasMore": len(entries) > limit}
        if action == "workers.providers":
            providers = {}
            for key in ("codex", "copilot", "muse", "gemini"):
                discovery = "Unavailable"
                if shutil.which(key):
                    discovery = "PATH"
                elif key == "codex" and _bundled_codex():
                    discovery = "Codex app bundle"
                providers[key] = {"installed": discovery != "Unavailable", "discovery": discovery,
                                  "authentication": "Provider-owned; not probed"}
            return {"providers": providers, "scope": self._scope()}
        return {"result": self._once(action, values), "scope": self._scope()}

    def preview(self, operation, payload):
        with self._lock:
            if operation not in OPERATIONS:
                raise ValueError("Unsupported worker operation")
            values = _payload(operation, payload)
            revision = self._revision(operation, values)
            if operation in ("workers.stop", "workers.archive"):
                after = self._summary(values["runId"])
                if not after["canStop" if operation == "workers.stop" else "canArchive"]:
                    raise ValueError("The selected runner does not permit this action")
                after = {"runId": values["runId"], "channelId": after["channelId"], "action":
                    "Request this recorded runner to stop itself and its provider; preserve worktree" if operation == "workers.stop"
                    else "Move the completed private receipt to the local archive; preserve canonical channel and worktree"}
            else:
                after = self._once(operation, values)
            if self._revision(operation, values) != revision:
                raise control.ConflictError("Worker records changed during preview")
            identifier = uuid.uuid4().hex
            self._previews = {key: item for key, item in self._previews.items() if item["deadline"] > time.monotonic()}
            if len(self._previews) >= 32:
                raise ValueError("Too many worker previews")
            self._previews[identifier] = {"operation": operation, "payload": values, "revision": revision,
                                          "after": after, "deadline": time.monotonic() + 300}
            return {"previewId": identifier, "expectedRevision": revision, "operation": operation,
                    "scope": self._scope(), "after": after, "canApply": self.allow_writes,
                    "summary": "Review the exact worker action. Provider runs use an isolated worktree, validate the local origin tracking ref and commit only allowed local changes. The provider may use its own network/account. SYSTEMX performs no fetch, push or PR."}

    def apply(self, preview_id, expected_revision):
        with self._lock:
            if not self.allow_writes:
                raise control.ReadOnlyError("Enable reviewed writes for this selected project")
            item = self._previews.pop(preview_id, None)
            if item is None or item["deadline"] <= time.monotonic() or item["revision"] != expected_revision:
                raise control.ConflictError("Worker preview expired, was used or differs")
            if self._revision(item["operation"], item["payload"]) != expected_revision:
                raise control.ConflictError("Worker records changed after preview")
            operation, values = item["operation"], item["payload"]
            if operation == "workers.run":
                return self._launch(item)
            if operation in ("workers.stop", "workers.archive"):
                c = self._controller()
                with c._lock, c.memory.coordination_lock(c.records):
                    if self._revision(operation, values) != expected_revision:
                        raise control.ConflictError("Worker state changed before stop request")
                    path, request = self._request(values["runId"])
                    if operation == "workers.archive":
                        summary = self._summary(values["runId"])
                        if not summary["canArchive"]:
                            raise control.ConflictError("Runner completion changed before archive")
                        inventory = {p.name: hashlib.sha256(control._bytes(path, p.name)).hexdigest() for p in path.iterdir()}
                        if set(inventory) - {"request.json", "result.json", "stop.json", "runner.json",
                                              "provider-ready.json", "provider-request.json", "provider-result.json"}:
                            raise ValueError("Unexpected worker files need review before archiving")
                        archive = _private_directory(self._base() / "archive", create=True) / values["runId"]
                        if archive.exists() or control._link(archive):
                            raise ValueError("Worker archive already exists")
                        os.rename(path, archive)
                        with _PROCESS_LOCK:
                            _PROCESSES.pop(str(path), None)
                        try:
                            if inventory != {p.name: hashlib.sha256(control._bytes(archive, p.name)).hexdigest() for p in archive.iterdir()}:
                                raise control.ConflictError("Archived worker receipt needs verification")
                        except (OSError, ValueError):
                            return {"applied": True, "complete": False, "partial": True, "operation": operation,
                                    "runId": values["runId"], "archived": True, "preservedWorktree": True,
                                    "warnings": ["The private receipt was moved to its archive but readback needs review. Do not repeat the move."]}
                        return {"applied": True, "complete": True, "operation": operation, "runId": values["runId"], "archived": True, "preservedWorktree": True}
                    _atomic(path, "stop.json", {"nonce": request["nonce"], "requestedAt": _stamp(),
                        "reasonSha256": hashlib.sha256(values["reason"].encode()).hexdigest()}, exclusive=True)
                return {"applied": True, "complete": True, "operation": operation, "job": self._summary(values["runId"]),
                        "notice": "Stop requested; inspect the runner receipt to confirm provider cleanup. No foreign PID was signalled."}
            try:
                result = self._once(operation, values, apply=True, revision=expected_revision, candidate=item["after"])
            except control.ConflictError:
                raise
            except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
                return {"applied": None, "complete": False, "partial": True, "operation": operation,
                        "warnings": ["Worker operation did not return a confirmed receipt; inspect its private prompt/channel before retrying. " + type(exc).__name__], "scope": self._scope()}
            return {"applied": True, "complete": True, "operation": operation, "result": result, "scope": self._scope()}

    def _message(self, action, values, apply=False, revision=None, candidate=None):
        c = self._controller()
        return {"target": str(c.target), "project": c.project, "stateDir": str(self.state_dir),
                "operation": action, "payload": values, "apply": apply, "expectedRevision": revision, "candidate": candidate}

    def _once(self, action, values, *, apply=False, revision=None, candidate=None):
        raw = json.dumps(self._message(action, values, apply, revision, candidate), allow_nan=False).encode()
        if len(raw) > MAX_INPUT:
            raise ValueError("Worker request exceeds its bound")
        with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
            result = subprocess.run([sys.executable, "-I", "-B", str(Path(__file__).resolve()), "--once"],
                input=raw, stdout=output, stderr=errors, shell=False, timeout=45, cwd=Path(__file__).resolve().parent)
            output.seek(0); errors.seek(0)
            response, error = output.read(MAX_OUTPUT + 1), errors.read(MAX_OUTPUT + 1)
        if len(response) > MAX_OUTPUT or len(error) > MAX_OUTPUT:
            raise ValueError("Worker result exceeds its bound")
        if result.returncode == 3:
            raise control.ConflictError("Worker changed before its canonical lock; preview again")
        if result.returncode:
            raise ValueError("Worker action refused: " + error.decode(errors="replace")[-1800:])
        return control._json(response)

    def _launch(self, item):
        base = _private_directory(self._base(), create=True)
        if len([p for p in base.iterdir() if p.name != "archive"]) >= MAX_JOBS:
            raise ValueError("Local worker receipt limit reached")
        identifier = uuid.uuid4().hex
        folder = base / identifier
        _private_directory(folder, create=True)
        request = {**self._message(item["operation"], item["payload"], True, item["revision"], item["after"]),
                   "runId": identifier, "nonce": secrets.token_hex(32), "createdAt": _stamp()}
        _atomic(folder, "request.json", request, exclusive=True)
        with _PROCESS_LOCK:
            try:
                process = subprocess.Popen([sys.executable, "-I", "-B", str(Path(__file__).resolve()), "--job", str(folder)],
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    cwd=Path(__file__).resolve().parent, start_new_session=True)
            except OSError:
                _atomic(folder, "result.json", {"state": "failed", "finishedAt": _stamp(), "providerOutputStored": False,
                    "notice": "The local runner could not start. No provider was launched; the prepared channel was preserved."})
                return {"applied": False, "complete": False, "partial": True, "queued": False,
                        "operation": "workers.run", "runId": identifier, "job": self._summary(identifier),
                        "warnings": ["The local runner could not start. Its failure receipt is available for review and archive."]}
            _PROCESSES[str(folder)] = process
        return {"applied": True, "complete": True, "queued": True, "operation": "workers.run",
                "runId": identifier, "job": self._summary(identifier), "scope": self._scope()}


def _semantic(candidate):
    if not isinstance(candidate, dict):
        return candidate
    value = copy.deepcopy(candidate)
    if isinstance(value.get("job"), dict):
        for key in ("createdAt", "updatedAt"):
            value["job"].pop(key, None)
    return value


def _prompt_path(c, prompt):
    return c.records / "local/agent-y-gui-prompts" / (hashlib.sha256(prompt.encode()).hexdigest() + ".md")


def _stage_prompt(c, prompt):
    folder = _prompt_path(c, prompt).parent
    control._guard(c.records, "local/agent-y-gui-prompts", missing=True)
    _private_directory(folder, create=True)
    path = _prompt_path(c, prompt)
    if path.exists() or control._link(path):
        if control._bytes(folder, path.name) != prompt.encode():
            raise control.ConflictError("Private prompt destination differs from reviewed bytes")
    else:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(prompt.encode()); stream.flush(); os.fsync(stream.fileno())
    return path


def _prompt_git_guard(y, c, path):
    try:
        relative = path.relative_to(c.target).as_posix()
    except ValueError as exc:
        raise ValueError("GUI prompt must stay in this selected repository") from exc
    if y._git(c.target, "ls-files", "-z", "--", relative):
        raise ValueError("Private GUI prompt path is already tracked; preserve it for review")
    try:
        ignored = y._git(c.target, "check-ignore", "--no-index", "--", relative)
    except ValueError as exc:
        raise ValueError("Private GUI prompt must be Git-ignored before it can be written") from exc
    if ignored != relative:
        raise ValueError("Private GUI prompt must match the selected repository's ignore policy")


def _invoke(raw):
    if len(raw) > MAX_INPUT:
        raise ValueError("Worker request exceeds its bound")
    value = control._json(raw)
    required = {"target", "project", "stateDir", "operation", "payload", "apply", "expectedRevision", "candidate"}
    if not isinstance(value, dict) or set(value) != required or type(value["apply"]) is not bool:
        raise ValueError("Invalid fixed worker request")
    operation = value["operation"]
    values = _payload(operation, value["payload"])
    if operation not in (*READS, *OPERATIONS) or operation in ("workers.jobs", "workers.job", "workers.archived", "workers.stop", "workers.archive"):
        raise ValueError("Invalid internal worker operation")
    c = control.Controller(value["target"], project=value["project"], allow_writes=value["apply"])
    service = WorkerService(c, value["stateDir"])
    module = _core(service.runtime)
    y = sys.modules["agent_y"]
    _harden_git(y, c.target)
    original_which = shutil.which
    def provider_which(name, *args, **kwargs):
        return original_which(name, *args, **kwargs) or (_bundled_codex() if name == "codex" else None)
    # This is a one-action isolated process. Keep the provider's normal
    # executable identity/hash checks after resolving its installed app binary.
    y.shutil.which = provider_which
    memory = module.project_memory
    original_lock = memory.coordination_lock
    expected = value["expectedRevision"]
    if value["apply"] and (not service.allow_writes or not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{64}", expected)):
        raise control.ReadOnlyError("A guarded worker apply requires a supported writable scope and reviewed revision")
    if operation == "workers.show":
        return {"job": y._get(y.load_jobs(c.records), values["jobId"])}
    if operation == "workers.validate":
        data = y.load_jobs(c.records)
        return {"valid": True, "jobs": len(data["jobs"])}
    if operation == "workers.providers":
        return y.providers()

    @contextmanager
    def nested(root, *args, **kwargs):
        if Path(root).resolve() != c.records:
            raise ValueError("Worker attempted another scope")
        yield

    def call(apply):
        if operation == "workers.prepare":
            prompt = values["prompt"]
            path = _prompt_path(c, prompt)
            _prompt_git_guard(y, c, path)
            original_prompt = y._prompt
            identities = []
            original_identity = y._executable_identity
            def identity(*args, **kwargs):
                result = original_identity(*args, **kwargs)
                expected_identity = (value["candidate"] or {}).get("executable")
                if apply and expected_identity is not None and result != expected_identity:
                    raise control.ConflictError("Provider executable changed after review")
                identities.append(result)
                return result
            y._executable_identity = identity
            if not apply:
                y._prompt = lambda candidate, repo: (path, hashlib.sha256(prompt.encode()).hexdigest(), prompt.encode())
            else:
                _stage_prompt(c, prompt)
            try:
                result = y.prepare(c.records, SimpleNamespace(task=values["task"], provider=values["provider"],
                    repo=str(c.target), base=values["base"], prompt_file=str(path), allow_path=values["allowPaths"],
                    branch=values.get("branch"), model=values.get("model"), command="", arg=[], open_draft_pr=False, apply=apply))
                result["executable"] = identities[0]
                return result
            finally:
                y._prompt = original_prompt; y._executable_identity = original_identity
        args = SimpleNamespace(id=values["jobId"], apply=apply, command="", arg=[], reason=values.get("reason", ""))
        if operation == "workers.run":
            job = y._get(y.load_jobs(c.records), values["jobId"])
            if job["openDraftPr"]:
                raise ValueError("Remote push/PR-enabled channels cannot run in this local panel")
            if apply:
                if _RUN_FOLDER is None or _SUPERVISOR is None:
                    raise ValueError("Provider launch requires its owned local supervisor")
                y._run_provider = lambda argv, worktree, packet, **kwargs: _supervised_provider(
                    _RUN_FOLDER, _SUPERVISOR, argv, worktree, packet, kwargs["send_stdin"])
            return y.run(c.records, args)
        if operation == "workers.abandon":
            return y.abandon(c.records, args)
        if operation == "workers.recover":
            current = y._get(y.load_jobs(c.records), values["jobId"])
            runs = service._recovery_guard(values["jobId"])
            if current["state"] == "running":
                # The core first proves that the recorded controller ended.
                try:
                    result = y.recover(c.records, SimpleNamespace(id=values["jobId"], apply=False))
                except ValueError:
                    if not runs:
                        raise
                    result = {"applied": apply, "job": current, "action": "Repair older ended-controller receipts; preserve the current active channel"}
                else:
                    owner = y._sidecar(c.records, values["jobId"])["runOwner"]
                    runs = service._recovery_guard(values["jobId"], owner["pid"])
                    if apply:
                        result = y.recover(c.records, args)
            else:
                if not runs:
                    raise ValueError("No stranded local receipt remains for this channel")
                result = {"applied": apply, "job": current, "action": "Repair the missing local recovery receipt; preserve the channel and worktree"}
            result["providerCleanupConfirmed"] = bool(runs)
            if apply:
                result["localReceiptsRecovered"] = service._reconcile_recovery(values["jobId"], runs, result["job"]["state"])
            if not runs:
                result["notice"] = "Legacy controller bookkeeping recovered; no local supervisor receipt exists, so provider cleanup is not claimed."
            return result
        raise ValueError("Unsupported worker operation")

    if not value["apply"]:
        return call(False)
    if operation == "workers.run":
        # Agent Y takes its first lock for the one-time run claim. Check the GUI
        # revision there, then release it for the provider's long-running work.
        pending = [True]
        @contextmanager
        def guarded_claim(root, *args, **kwargs):
            if Path(root).resolve() != c.records:
                raise ValueError("Worker attempted another scope")
            with original_lock(root, *args, **kwargs):
                if pending[0]:
                    if service._revision(operation, values) != expected:
                        raise control.ConflictError("Worker changed before run claim")
                    pending[0] = False
                yield
        memory.coordination_lock = guarded_claim
        try:
            return call(True)
        finally:
            memory.coordination_lock = original_lock
    with original_lock(c.records):
        if service._revision(operation, values) != expected:
            raise control.ConflictError("Worker records changed before apply")
        memory.coordination_lock = nested
        try:
            if operation == "workers.prepare":
                candidate = call(False)
                if _semantic(candidate) != _semantic(value["candidate"]):
                    raise control.ConflictError("Prepared worker plan changed after review")
            return call(True)
        finally:
            memory.coordination_lock = original_lock


class _Stopped(BaseException):
    pass


def _request_stop(folder, request):
    existing = _private_data(folder, "stop.json", optional=True)
    if existing is None:
        try:
            _atomic(folder, "stop.json", {"nonce": request["nonce"], "requestedAt": _stamp(),
                "reasonSha256": hashlib.sha256(b"owned controller cleanup").hexdigest()}, exclusive=True)
        except FileExistsError:
            existing = _private_data(folder, "stop.json")
    if existing is not None and existing.get("nonce") != request["nonce"]:
        raise ValueError("Local stop request does not match this worker")


def _supervised_provider(folder, supervisor, argv, worktree, packet, send_stdin):
    request = _private_data(folder, "request.json")
    _atomic(folder, "provider-request.json", {"nonce": request["nonce"], "channelId": request["payload"]["jobId"],
        "argvSha256": _digest(argv), "packetSha256": hashlib.sha256(packet.encode()).hexdigest(),
        "worktree": str(worktree), "sendStdin": bool(send_stdin)}, exclusive=True)
    try:
        deadline = time.monotonic() + 1810
        while time.monotonic() < deadline:
            result = _private_data(folder, "provider-result.json", optional=True)
            if result is not None:
                if result.get("nonce") != request["nonce"]:
                    raise ValueError("Provider cleanup receipt has an invalid identity")
                if result.get("providerProcessEnded") is not True or result.get("providerGroupEnded") is not True:
                    raise ValueError("Owned provider cleanup is not confirmed; inspect the local receipt")
                if result.get("state") == "exited" and type(result.get("exitCode")) is int:
                    return result["exitCode"]
                stop = _private_data(folder, "stop.json", optional=True)
                if (result.get("state") in ("stopped", "not-started") and isinstance(stop, dict)
                        and stop.get("nonce") == request["nonce"]):
                    raise _Stopped()
                raise ValueError("The owned provider supervisor stopped or refused this run")
            if supervisor.poll() is not None:
                # The final atomic receipt can appear between the first read
                # and observing supervisor exit. Inspect it before declaring
                # an otherwise successful owned run unconfirmed.
                if _private_data(folder, "provider-result.json", optional=True) is not None:
                    continue
                raise ValueError("Owned provider supervisor ended without its cleanup receipt")
            time.sleep(0.05)
        raise ValueError("Owned provider supervisor exceeded its bounded runtime")
    except BaseException:
        _request_stop(folder, request)
        try:
            supervisor.wait(timeout=10)
        except subprocess.TimeoutExpired:
            # Do not kill the supervisor and abandon its provider. Its own
            # stop channel remains armed; recovery requires its cleanup receipt.
            pass
        raise


def _owned_group_is_zombie_only(process):
    """Prove the reserved, unreaped child group contains no live members.

    Darwin can return EPERM when signaling a zombie-only group. The sole
    waiter still owns this unreaped child, so its PID cannot be reused during
    this observation. Missing, malformed or live-member evidence fails closed.
    Only numeric PID/PGID and process states are read; no commands or env data.
    """
    if process.returncode is not None or type(process.pid) is not int or process.pid <= 0:
        return False
    executable = "/bin/ps" if Path("/bin/ps").is_file() else "/usr/bin/ps"
    try:
        with tempfile.TemporaryFile() as output:
            result = subprocess.run([executable, "-axo", "pid=,pgid=,stat="],
                stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.DEVNULL,
                shell=False, timeout=2, check=False)
            output.seek(0)
            raw = output.read(2 * 1024 * 1024 + 1)
        if result.returncode or len(raw) > 2 * 1024 * 1024:
            return False
        leader = False
        for line in raw.decode("ascii", errors="strict").splitlines():
            if not line.strip():
                continue
            fields = line.split()
            if len(fields) != 3 or not fields[0].isdigit() or not fields[1].isdigit():
                return False
            pid, group, state = int(fields[0]), int(fields[1]), fields[2]
            if group != process.pid:
                continue
            if not state.startswith("Z"):
                return False
            if pid == process.pid:
                leader = True
        return leader
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return False


def _provider_supervisor(folder):
    """Own the provider across controller death; never signal a foreign PID."""
    folder = _private_directory(folder)
    request = _private_data(folder, "request.json")
    runner = _private_data(folder, "runner.json")
    parent = runner.get("pid")
    if (type(parent) is not int or parent <= 0 or os.getppid() != parent or
            runner.get("nonce") != request.get("nonce") or request.get("runId") != folder.name):
        raise ValueError("Provider supervisor has no matching live parent")
    process = None
    sender = None
    queue = None
    group_ended = False
    cleanup_error = None
    receipt = None
    def interrupt(_signum, _frame):
        raise _Stopped()
    signal.signal(signal.SIGTERM, interrupt)
    def stopping():
        stop = _private_data(folder, "stop.json", optional=True)
        return os.getppid() != parent or (isinstance(stop, dict) and stop.get("nonce") == request["nonce"])
    def end_owned_provider():
        nonlocal group_ended, cleanup_error
        if process is not None:
            # This supervisor is the sole waiter/reaper for its provider. The
            # provider cannot have its PID reused while it remains our child.
            # Do not poll/reap first: an exited leader may have live descendants.
            if process.returncode is None:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                except PermissionError:
                    if not _owned_group_is_zombie_only(process):
                        cleanup_error = "PermissionError"
                except OSError as exc:
                    cleanup_error = type(exc).__name__
                group_ended = cleanup_error is None
            try:
                process.wait(timeout=5)
            except (OSError, subprocess.TimeoutExpired) as exc:
                cleanup_error = type(exc).__name__
            if sender is not None:
                sender.join(timeout=2)
    _atomic(folder, "provider-ready.json", {"nonce": request["nonce"], "pid": os.getpid(), "at": _stamp()}, exclusive=True)
    try:
        deadline = time.monotonic() + 1800
        while True:
            if stopping():
                raise _Stopped()
            selected = _private_data(folder, "provider-request.json", optional=True)
            if selected is not None:
                break
            if time.monotonic() >= deadline:
                raise ValueError("Controller did not supply a provider request within its bound")
            time.sleep(0.05)
        expected_fields = {"nonce", "channelId", "argvSha256", "packetSha256", "worktree", "sendStdin"}
        if (not isinstance(selected, dict) or set(selected) != expected_fields or selected["nonce"] != request["nonce"]
                or selected["channelId"] != request["payload"]["jobId"] or type(selected["sendStdin"]) is not bool):
            raise ValueError("Invalid fixed provider launch request")
        c = control.Controller(request["target"], project=request["project"])
        service = WorkerService(c, request["stateDir"])
        module = _core(service.runtime)
        y = sys.modules["agent_y"]
        _harden_git(y, c.target)
        job = y._get(y.load_jobs(c.records), selected["channelId"])
        sidecar = y._sidecar(c.records, job["id"])
        owner = sidecar["runOwner"]
        if (job["state"] != "running" or owner["pid"] != parent or owner["token"] != job["runId"]
                or owner["host"] != socket.gethostname()):
            raise ValueError("Provider run authority changed before supervisor launch")
        repo = y._bound_repo(sidecar, job)
        worktree = y._local_worktree(repo, job["id"])
        if selected["worktree"] != str(worktree) or sidecar["worktree"] != str(worktree):
            raise ValueError("Provider worktree does not match its owned channel")
        _prompt, digest, content = y._prompt(sidecar["promptFile"], repo)
        if digest != job["promptSha256"]:
            raise ValueError("Provider prompt changed before launch")
        packet = y._packet(c.records, job, content)
        packet_file = worktree / ".agent-y-packet.md"
        argv, send_stdin = y._provider_argv(job, worktree, packet_file, sidecar)
        if (_digest(argv) != selected["argvSha256"] or hashlib.sha256(packet.encode()).hexdigest() != selected["packetSha256"]
                or bool(send_stdin) != selected["sendStdin"]):
            raise ValueError("Provider launch differs from its recorded fixed request")
        if stopping():
            raise _Stopped()
        waitid_available = all(hasattr(os, name) for name in ("waitid", "P_PID", "WEXITED", "WNOHANG", "WNOWAIT"))
        if not waitid_available and not hasattr(select, "kqueue"):
            raise ValueError("This interpreter lacks safe local process-exit observation")
        process = subprocess.Popen(argv, cwd=worktree, env=y._provider_env(),
            stdin=subprocess.PIPE if send_stdin else subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        if send_stdin:
            def send_packet():
                try:
                    process.stdin.write(packet.encode()); process.stdin.flush()
                except (OSError, ValueError):
                    pass
                finally:
                    try:
                        process.stdin.close()
                    except OSError:
                        pass
            sender = threading.Thread(target=send_packet, daemon=True)
            sender.start()
        if not waitid_available:
            # macOS Python before 3.13 lacks waitid, but kqueue observes exit
            # without reaping the direct child or releasing its reserved PID.
            queue = select.kqueue()
            event = select.kevent(process.pid, filter=select.KQ_FILTER_PROC,
                flags=select.KQ_EV_ADD | select.KQ_EV_ONESHOT, fflags=select.KQ_NOTE_EXIT)
            queue.control([event], 0, 0)
        while True:
            if stopping():
                raise _Stopped()
            if time.monotonic() >= deadline:
                raise ValueError("Selected provider exceeded its 30-minute run limit")
            observed = (os.waitid(os.P_PID, process.pid, os.WEXITED | os.WNOWAIT | os.WNOHANG)
                if waitid_available else queue.control([], 1, 0.05))
            if observed:
                # The leader is still our unreaped child. End any remaining
                # owned same-group descendants before wait() releases its PID.
                end_owned_provider()
                break
            time.sleep(0.05)
        receipt = {"state": "exited", "exitCode": process.returncode}
    except _Stopped:
        end_owned_provider()
        receipt = {"state": "stopped" if process is not None else "not-started", "exitCode": None}
    except BaseException as exc:
        end_owned_provider()
        receipt = {"state": "failed", "exitCode": None, "errorType": type(exc).__name__}
    finally:
        if queue is not None:
            queue.close()
        if receipt is not None:
            if cleanup_error is not None:
                receipt = {"state": "cleanup-unconfirmed", "exitCode": None, "errorType": cleanup_error}
            _atomic(folder, "provider-result.json", {**receipt, "nonce": request["nonce"],
                "providerProcessEnded": process is None or process.returncode is not None,
                "providerGroupEnded": group_ended or process is None,
                "finishedAt": _stamp(), "providerOutputStored": False})


def _job(folder):
    global _RUN_FOLDER, _SUPERVISOR
    folder = _private_directory(folder)
    request = _private_data(folder, "request.json")
    if not isinstance(request, dict) or request.get("operation") != "workers.run" or request.get("runId") != folder.name:
        raise ValueError("Invalid local worker job")
    control._text(request.get("nonce"), "Private worker nonce", 64)
    stopped = threading.Event()
    def stop_handler(_signum, _frame):
        raise _Stopped()
    signal.signal(signal.SIGTERM, stop_handler)
    def watch():
        while not stopped.wait(0.25):
            try:
                value = _private_data(folder, "stop.json", optional=True)
                if isinstance(value, dict) and secrets.compare_digest(str(value.get("nonce", "")), request["nonce"]):
                    os.kill(os.getpid(), signal.SIGTERM)
                    return
            except (OSError, ValueError):
                continue
    watcher = threading.Thread(target=watch, daemon=True)
    watcher.start()
    value = {key: request[key] for key in ("target", "project", "stateDir", "operation", "payload", "apply", "expectedRevision", "candidate")}
    try:
        _RUN_FOLDER = folder
        _atomic(folder, "runner.json", {"pid": os.getpid(), "host": socket.gethostname(), "nonce": request["nonce"], "at": _stamp()}, exclusive=True)
        _SUPERVISOR = subprocess.Popen([sys.executable, "-I", "-B", str(Path(__file__).resolve()), "--provider-supervisor", str(folder)],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            cwd=Path(__file__).resolve().parent, start_new_session=True)
        deadline = time.monotonic() + 10
        while _private_data(folder, "provider-ready.json", optional=True) is None:
            if _SUPERVISOR.poll() is not None or time.monotonic() >= deadline:
                raise ValueError("Owned provider supervisor did not acknowledge readiness")
            time.sleep(0.05)
        result = _invoke(json.dumps(value, allow_nan=False).encode())
        receipt = {"state": "succeeded", "result": result, "finishedAt": _stamp(), "providerOutputStored": False}
    except _Stopped:
        receipt = {"state": "stopped", "finishedAt": _stamp(), "providerOutputStored": False,
                   "notice": "Stop reached the owned runner; inspect the canonical channel for cleanup/recovery status."}
    except control.ConflictError:
        receipt = {"state": "conflict", "finishedAt": _stamp(), "providerOutputStored": False,
                   "notice": "Selected records changed before the provider run claim; review a fresh plan."}
    except BaseException as exc:
        receipt = {"state": "failed", "finishedAt": _stamp(), "providerOutputStored": False,
                   "errorType": type(exc).__name__, "notice": "Worker did not finish; inspect the preserved worktree and canonical channel before recovery."}
    finally:
        stopped.set();watcher.join(timeout=1)
        if _SUPERVISOR is not None and _SUPERVISOR.poll() is None:
            _request_stop(folder, request)
            try:
                _SUPERVISOR.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pass
        provider = _private_data(folder, "provider-result.json", optional=True)
        receipt["providerCleanupConfirmed"] = isinstance(provider, dict) and provider.get("nonce") == request["nonce"] and provider.get("providerProcessEnded") is True and provider.get("providerGroupEnded") is True
    _atomic(folder, "result.json", receipt)


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["--once"]:
            print(json.dumps(_invoke(sys.stdin.buffer.read(MAX_INPUT + 1)), ensure_ascii=False, allow_nan=False))
        elif len(sys.argv) == 3 and sys.argv[1] == "--job":
            _job(Path(sys.argv[2]))
        elif len(sys.argv) == 3 and sys.argv[1] == "--provider-supervisor":
            _provider_supervisor(Path(sys.argv[2]))
        else:
            raise ValueError("This adapter exposes no arbitrary execution interface")
    except control.ConflictError as exc:
        print("Worker conflict: " + str(exc), file=sys.stderr);sys.exit(3)
    except Exception as exc:
        if len(sys.argv) == 3 and sys.argv[1] == "--provider-supervisor":
            try:
                private_folder = _private_directory(Path(sys.argv[2]))
                private_request = _private_data(private_folder, "request.json")
                if _private_data(private_folder, "provider-result.json", optional=True) is None:
                    _atomic(private_folder, "provider-result.json", {"nonce": private_request["nonce"],
                        "state": "failed", "providerProcessEnded": False, "providerGroupEnded": False,
                        "errorType": type(exc).__name__, "adapterError": str(exc)[:1000],
                        "finishedAt": _stamp(), "providerOutputStored": False})
            except Exception:
                pass
        print("Worker action refused: " + str(exc), file=sys.stderr);sys.exit(2)
