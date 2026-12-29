"""Reviewed, additive installation updates using the pinned public CLI only.

This module never imports project executables, deletes a project path, or
discovers executable code from a moving Git ref. A preview names the reviewed
release and every affected stock path. Customized bootstrap code stops an
update; ordinary project records and custom folders are preserved.
"""
from __future__ import annotations

import copy
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import threading
import time
import uuid

if __name__ == "__main__":
    # Only the installed adapter is an import root in this isolated worker.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import control
import project_records
from runtime import ARCHIVE_SHA256, TrustedRuntime, VERSION

REPOSITORY = "WayneTechLab/dotSYSTEMX"
BOOTSTRAP = ("manager.py", "lifecycle.py", "versions.py", "systemx_paths.py",
             "SYSTEMX.sh", "SYSTEMX.ps1", "INSTALL.sh", "INSTALL.ps1")
MANIFEST = "config/distribution.json"
PREVIEW_SECONDS = 300
MAX_WORKER_INPUT = 64 * 1024
MAX_WORKER_OUTPUT = 2 * 1024 * 1024


def _hash(raw):
    return hashlib.sha256(raw).hexdigest()


def _fingerprint(value):
    return _hash(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode())


def _version(value):
    if not isinstance(value, str):
        raise ValueError("Installation version is invalid")
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)(?:-(alpha|beta|rc)\.([1-9]\d*))?", value)
    if not match:
        raise ValueError("Installation version is invalid")
    a, b, c, stage, sequence = match.groups()
    return (int(a), int(b), int(c), {"alpha": 0, "beta": 1, "rc": 2, None: 3}[stage], int(sequence or 0))


class LifecycleService:
    def __init__(self, controller, state_dir, *, allow_writes=None):
        if allow_writes is not None and type(allow_writes) is not bool:
            raise ValueError("allow_writes must be boolean")
        self.controller = controller
        self.state_dir = Path(state_dir).expanduser().absolute()
        self.runtime = TrustedRuntime(self.state_dir)
        requested = controller.allow_writes if allow_writes is None and controller else bool(allow_writes)
        self.allow_writes = bool(requested and controller and controller.allow_writes)
        self._lock = threading.RLock()
        self._previews = {}

    def _state(self):
        c = self.controller
        if c is None:
            return None
        c._identity()
        raw = control._bytes(c.outer, "INSTALLATION.json", optional=True)
        if raw is None:
            return None
        state = control._json(raw)
        if (not isinstance(state, dict) or type(state.get("schemaVersion")) is not int
                or state.get("schemaVersion") not in (1, 2)
                or not isinstance(state.get("repository"), str)
                or not re.fullmatch(r"[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+", state["repository"])
                or state.get("autoUpdate") not in ("manual", "on-start")):
            raise ValueError("Unsupported installation metadata; preserve it for manual review")
        _version(state.get("activeVersion"))
        if state.get("pinnedVersion") not in (None, state["activeVersion"]):
            raise ValueError("Installation pin differs from its selected release")
        return state

    def status(self):
        """Bounded metadata read; no runtime download, shell, or release discovery."""
        with self._lock:
            c, state = self.controller, self._state()
            reason = "Select an outer project before updating its installation"
            allowed = False
            if c is not None and c.project is not None:
                reason = "Updates select the outer installation; return to the outer root first"
            elif c is not None and state is None:
                reason = "Adopt this existing project with Start New Project before a managed update"
            elif state is not None and state["repository"] != REPOSITORY:
                reason = "This installation tracks another repository; preserve its defaults and review its own update source separately"
            elif state is not None:
                allowed = _version(state["activeVersion"]) <= _version(VERSION)
                reason = ("Review the pinned release update; existing custom records and folders are preserved"
                          if allowed else "This installation is newer than the reviewed add-on release; update the add-on before selecting newer code")
            return {"managed": state is not None, "activeVersion": state["activeVersion"] if state else None,
                    "pinnedVersion": state.get("pinnedVersion") if state else None,
                    "autoUpdate": state.get("autoUpdate") if state else None,
                    "reviewedVersion": VERSION, "archiveSha256": ARCHIVE_SHA256, "repository": REPOSITORY,
                    "installationRepository": state.get("repository") if state else None,
                    "downloadOnRead": False, "latestDiscovery": False,
                    "updateAvailable": bool(state and state["repository"] == REPOSITORY
                                            and _version(state["activeVersion"]) < _version(VERSION)),
                    "canUpdate": allowed, "writable": self.allow_writes, "reason": reason,
                    "target": str(c.target) if c else None, "scope": "outer" if c and c.project is None else "child" if c else None,
                    "notice": "Updates use the independently pinned release bundled with this add-on, not mutable main or automatic latest execution."}

    def _run(self, arguments):
        result = control._json(self.runtime.run(arguments, project_commands=False).encode())
        if not isinstance(result, dict):
            raise ValueError("Reviewed lifecycle command did not return an object")
        return result

    def _source(self):
        core = self.runtime.prepare()
        manifest = control._data(core, MANIFEST)
        if (not isinstance(manifest, dict) or manifest.get("version") != VERSION
                or not isinstance(manifest.get("files"), dict) or len(manifest["files"]) > 500):
            raise ValueError("Reviewed source distribution inventory is invalid")
        files = {relative: control._bytes(core, relative) for relative in sorted({MANIFEST, *manifest["files"]})}
        return core, files

    def _plan(self, files, bootstrap, identity_plan=None):
        c = self.controller
        if identity_plan is None:
            identity_plan = project_records.prepare_identity(c.records)
        project_records.validate_identity_plan(c.records, identity_plan)
        state = self._state()
        _, _, _, canonical = c._canonical()
        snapshot = ".systemx/releases/" + VERSION + "/"
        root_hashes, release_hashes = {}, {}
        additions, preserved = [], []
        conflicts = list(bootstrap.get("conflicts", []))
        for relative, data in files.items():
            # Fixed distribution paths are verified by the trusted runtime. A
            # present link, hard link, case conflict or non-file is never absent.
            raw = control._bytes(c.outer, relative, optional=True)
            root_hashes[relative] = None if raw is None else _hash(raw)
            (additions if raw is None else preserved).append(relative)
            retained = control._bytes(c.outer, snapshot + relative, optional=True)
            release_hashes[relative] = None if retained is None else _hash(retained)
            if retained is not None and retained != data:
                conflicts.append("Existing reviewed release differs: " + relative)
        identity = [(p.stat().st_dev, p.stat().st_ino) for p in (c.target, c.outer)]
        revision = _fingerprint({"state": state, "canonical": canonical, "identity": identity,
                                 "projectIdentityPlan": identity_plan,
                                 "root": root_hashes, "release": release_hashes})
        replaced = bootstrap.get("replace", [])
        if (not isinstance(replaced, list) or set(replaced) - set(BOOTSTRAP)
                or not isinstance(bootstrap.get("add", []), list)
                or set(bootstrap.get("add", [])) - set(BOOTSTRAP)):
            raise ValueError("Reviewed bootstrap returned an invalid fixed-path plan")
        return revision, {"fromVersion": state["activeVersion"], "toVersion": VERSION,
                          "source": {"version": VERSION, "archiveSha256": ARCHIVE_SHA256,
                                     "repository": REPOSITORY, "verifiedBy": "explicit-pin"},
                          "target": str(c.target), "add": sorted(additions), "replace": sorted(replaced),
                          "identity": copy.deepcopy(identity_plan),
                          "preserve": sorted(set(preserved) - set(replaced)), "delete": [],
                          "conflicts": conflicts,
                          "policy": {"before": {"pinnedVersion": state.get("pinnedVersion"), "autoUpdate": state["autoUpdate"]},
                                     "after": {"pinnedVersion": VERSION if state.get("pinnedVersion") else None,
                                               "autoUpdate": state["autoUpdate"]}},
                          "customDirectories": "All existing custom directories are retained without traversal or removal",
                          "records": "Existing settings, context, agents, tasks and custom documents are retained byte for byte"}

    def preview(self, payload=None):
        with self._lock:
            if payload is None:
                payload = {}
            if not isinstance(payload, dict) or payload:
                raise ValueError("project.update accepts only an empty payload; release code is pinned by the add-on")
            status = self.status()
            if not status["canUpdate"]:
                raise ValueError(status["reason"])
            identity_plan = project_records.prepare_identity(self.controller.records)
            core, files = self._source()
            command = ["bootstrap-refresh", "--target", str(self.controller.target), "--source", str(core)]
            bootstrap = self._run(command)
            revision, after = self._plan(files, bootstrap, identity_plan)
            identifier = uuid.uuid4().hex
            backup = self.state_dir / "update-backups" / identifier
            # Validate the prospective backup now; no directory is created by a preview.
            self._backup_path(backup, create=False)
            after["externalBackup"] = str(backup)
            now = time.monotonic()
            self._previews = {key: item for key, item in self._previews.items() if item["deadline"] > now}
            if len(self._previews) >= 32:
                self._previews.pop(next(iter(self._previews)))
            self._previews[identifier] = {"revision": revision, "deadline": now + PREVIEW_SECONDS,
                                          "after": copy.deepcopy(after), "files": files, "core": str(core),
                                          "bootstrapCommand": command, "backup": backup}
            self._previews[identifier]["identityPlan"] = copy.deepcopy(identity_plan)
            return {"operation": "project.update", "previewId": identifier, "expectedRevision": revision,
                    "revision": revision, "summary": "Select verified defaults, add missing stock files and refresh recognized stock bootstrap with backups; delete nothing",
                    "before": {"activeVersion": after["fromVersion"]}, "after": after,
                    "expiresAt": datetime.fromtimestamp(time.time() + PREVIEW_SECONDS, timezone.utc).isoformat().replace("+00:00", "Z"),
                    "canApply": self.allow_writes and not after["conflicts"]}

    def _backup_path(self, backup, *, create):
        target = self.controller.target
        if backup.is_relative_to(target) or target.is_relative_to(backup):
            raise ValueError("Update backups must be outside the project and not its ancestor")
        for path in reversed((backup, *backup.parents)):
            if control._link(path) or (path.exists() and not path.is_dir()):
                raise ValueError("Update backup must not traverse links or non-directories")
        if backup.exists():
            raise ValueError("Update backup already exists; review a new preview")
        if create:
            backup.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            info = backup.parent.stat()
            if hasattr(os, "getuid") and (info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o077):
                raise ValueError("Update backup parent must be private to the current user")
            backup.mkdir(mode=0o700)

    def _backup(self, item):
        backup, c = item["backup"], self.controller
        self._backup_path(backup, create=True)
        originals = {relative: control._bytes(c.outer, relative)
                     for relative in ("INSTALLATION.json", *item["after"]["replace"])}
        inventory = {}
        # Fixed single-component names only. Exclusive, no-follow writes protect
        # the private backup even if another process races its creation.
        directory = os.open(backup, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            for relative, raw in originals.items():
                fd = os.open(relative, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600, dir_fd=directory)
                try:
                    with os.fdopen(fd, "wb", closefd=False) as stream:
                        stream.write(raw); stream.flush(); os.fsync(fd)
                finally:
                    os.close(fd)
                if control._bytes(backup, relative) != raw:
                    raise control.ConflictError("External update backup failed byte verification")
                inventory[relative] = {"sha256": _hash(raw), "bytes": len(raw)}
            receipt = (json.dumps({"schemaVersion": 1, "target": str(c.target), "source": item["after"]["source"],
                                   "files": inventory}, indent=2) + "\n").encode()
            fd = os.open("backup-receipt.json", os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600, dir_fd=directory)
            with os.fdopen(fd, "wb") as stream:
                stream.write(receipt); stream.flush(); os.fsync(stream.fileno())
            os.fsync(directory)
        finally:
            os.close(directory)
        return inventory

    def apply(self, preview_id, expected_revision):
        with self._lock:
            if not self.allow_writes:
                raise control.ReadOnlyError("Enable reviewed writes for this selected project first")
            item = self._previews.pop(preview_id, None)
            if (item is None or item["deadline"] <= time.monotonic()
                    or expected_revision != item["revision"]):
                raise control.ConflictError("Update preview expired, was used or does not match its revision")
            if item["after"]["conflicts"]:
                raise ValueError("Resolve customized or conflicting stock paths before updating")
            item["previewId"] = preview_id
            result = self._run_guarded(item)
            if result.get("complete"):
                try:
                    self.controller = control.Controller(self.controller.target, allow_writes=self.allow_writes)
                except (OSError, ValueError) as exc:
                    result.update({"complete": False, "partial": True})
                    result.setdefault("warnings", []).append(
                        "Reviewed update completed, but parent readback needs reconnection; retain the backup and inspect before repeating: " + str(exc))
            return result

    def _run_guarded(self, item):
        """Run one typed update transaction; no arbitrary command argument input."""
        message = {"target": str(self.controller.target), "stateDir": str(self.state_dir),
                   "previewId": item["previewId"], "expectedRevision": item["revision"],
                   "remainingSeconds": item["deadline"] - time.monotonic(), "sentAt": time.time(),
                   "sourceVersion": VERSION, "archiveSha256": ARCHIVE_SHA256}
        message["identityPlan"] = copy.deepcopy(item["identityPlan"])
        raw = json.dumps(message, allow_nan=False).encode("utf-8")
        if len(raw) > MAX_WORKER_INPUT:
            raise ValueError("Guarded update request exceeded its bound")
        with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
            try:
                process = subprocess.run([sys.executable, "-I", "-B", str(Path(__file__).resolve()), "--guarded-apply"],
                                         input=raw, stdout=output, stderr=errors, shell=False,
                                         cwd=Path(__file__).resolve().parent, timeout=45, check=False)
            except subprocess.TimeoutExpired as exc:
                return self._unknown_result(item, "Guarded update response timed out")
            output.seek(0); errors.seek(0)
            response, error = output.read(MAX_WORKER_OUTPUT + 1), errors.read(MAX_WORKER_OUTPUT + 1)
        if len(response) > MAX_WORKER_OUTPUT or len(error) > MAX_WORKER_OUTPUT:
            return self._unknown_result(item, "Guarded update response exceeded its bound")
        if process.returncode == 3:
            raise control.ConflictError("Installation or project identity changed before the guarded update; refresh and preview again")
        if process.returncode:
            return self._unknown_result(item, "Guarded SYSTEMX update did not complete: " +
                                        (error or response).decode("utf-8", errors="replace").strip()[:2000])
        try:
            result = control._json(response)
        except ValueError:
            return self._unknown_result(item, "Guarded update returned an invalid response")
        if (not isinstance(result, dict) or result.get("operation") != "project.update"
                or result.get("target") != str(self.controller.target)
                or type(result.get("complete")) is not bool or type(result.get("partial")) is not bool
                or (result.get("applied") is not None and type(result.get("applied")) is not bool)):
            return self._unknown_result(item, "Guarded update returned an invalid response")
        return result

    def _unknown_result(self, item, message):
        return {"operation": "project.update", "applied": None, "complete": False, "partial": True,
                "target": str(self.controller.target), "project": {"target": str(self.controller.target)},
                "externalBackup": str(item["backup"]), "deletedPaths": [], "results": [],
                "identityPlan": copy.deepcopy(item.get("identityPlan")),
                "warnings": [message + ". Inspect the external backup, installation state and manager history before retrying; partial writes may exist. If a lock remains, verify its owner and recover manually; do not delete an active lock."],
                "executedProvider": False, "accessGranted": False}

    def _transaction(self, identifier, expected_revision, deadline, manager, identity_plan=None):
        """Hold both native locks across CAS and every installation stage.

        The manager module is loaded exclusively from the verified runtime by
        the isolated worker. Nested manager locks are bypassed only for this
        exact target while the original enclosing update-lock inode is held.
        """
        c = self.controller
        original_lock = manager.update_lock
        with original_lock(c.target) as owned_lock, c.memory.coordination_lock(c.records):
            lock_path = Path(owned_lock["path"])
            lock_info = lock_path.lstat()
            lock_identity = (lock_info.st_dev, lock_info.st_ino)

            @contextmanager
            def selected_lock(root):
                if Path(root).absolute() != c.target or Path(root).resolve() != c.target:
                    raise ValueError("Reviewed update attempted to lock another project")
                info = control._guard(c.outer, ".systemx/update.lock").stat()
                if (info.st_dev, info.st_ino) != lock_identity:
                    raise control.ConflictError("Native update lock ownership changed")
                yield owned_lock

            if time.monotonic() >= deadline:
                raise control.ConflictError("Update preview expired before acquiring native locks")
            status = self.status()
            if not status["canUpdate"]:
                raise ValueError(status["reason"])
            if identity_plan is None:
                identity_plan = self._previews.get(identifier, {}).get("identityPlan")
            if identity_plan is None:
                identity_plan = project_records.prepare_identity(c.records)
            identity_plan = copy.deepcopy(identity_plan)
            project_records.validate_identity_plan(c.records, identity_plan)
            core, files = self._source()
            bootstrap = manager.bootstrap_refresh(c.target, source=str(core), apply=False)
            revision, plan = self._plan(files, bootstrap, identity_plan)
            if revision != expected_revision or plan["conflicts"]:
                raise control.ConflictError("Installation or affected files changed before the native update lock; review again")
            item = {"backup": self.state_dir / "update-backups" / identifier, "after": plan}
            inventory = self._backup(item)
            if self._plan(files, bootstrap, identity_plan)[0] != expected_revision:
                raise control.ConflictError("Installation changed while preparing its external backup")
            c = self.controller
            target = str(c.target)
            state = self._state()
            stages = [lambda: manager.bootstrap_refresh(c.target, source=str(core), apply=True)]
            if state.get("pinnedVersion") and state["pinnedVersion"] != VERSION:
                stages.append(lambda: manager.set_policy(c.target, pin="none"))
            stages.append(lambda: manager.update(c.target, source=str(core)))
            if state.get("pinnedVersion") and state["pinnedVersion"] != VERSION:
                # Native policy --pin current defaults availability checks to
                # manual. Preserve the user's explicit existing check policy.
                stages.append(lambda: manager.set_policy(c.target, pin="current", auto_update=state["autoUpdate"]))
            completed = []
            manager.update_lock = selected_lock
            try:
                for stage in stages:
                    completed.append(stage())
                # Establish a new installation identity; the previous controller
                # is intentionally stale after selecting new immutable defaults.
                self.controller = control.Controller(c.target, allow_writes=c.allow_writes)
                identity = project_records.apply_identity_plan(self.controller, identity_plan, already_locked=True)
                current = self.controller.snapshot()
                return {"operation": "project.update", "applied": True, "complete": True, "partial": False,
                        "warnings": [], "target": target, "project": {"target": target},
                        "fromVersion": plan["fromVersion"], "toVersion": VERSION,
                        "source": plan["source"], "externalBackup": str(item["backup"]),
                        "backupInventory": inventory, "results": completed, "snapshot": current,
                        "identity": identity,
                        "preservedCustomizations": True, "deletedPaths": [],
                        "executedProvider": False, "accessGranted": False}
            except Exception as exc:
                # A multi-step CLI update must not hide completed steps or claim
                # rollback. Durable backup and native manager history are retained.
                return {"operation": "project.update", "applied": True if completed else None, "complete": False, "partial": True,
                        "warnings": ["Reviewed update needs recovery or readback: " + str(exc)],
                        "target": target, "project": {"target": target}, "externalBackup": str(item["backup"]),
                        "backupInventory": inventory, "results": completed, "deletedPaths": [],
                        "identityPlan": copy.deepcopy(identity_plan),
                        "executedProvider": False, "accessGranted": False}
            finally:
                manager.update_lock = original_lock


def _reviewed_manager(core):
    path = core / "manager.py"
    spec = importlib.util.spec_from_file_location("_systemx_reviewed_update_manager", path)
    if spec is None:
        raise ValueError("Cannot load the reviewed installation manager")
    module = importlib.util.module_from_spec(spec)
    exec(compile(path.read_bytes(), str(path), "exec"), module.__dict__)
    return module


def _guarded_worker(raw):
    if len(raw) > MAX_WORKER_INPUT:
        raise ValueError("Guarded update request exceeded its bound")
    value = control._json(raw)
    fields = {"target", "stateDir", "previewId", "expectedRevision", "remainingSeconds", "sentAt", "sourceVersion", "archiveSha256", "identityPlan"}
    if not isinstance(value, dict) or set(value) != fields:
        raise ValueError("Invalid guarded update fields")
    if value["sourceVersion"] != VERSION or value["archiveSha256"] != ARCHIVE_SHA256:
        raise ValueError("Guarded update source differs from its reviewed preview")
    for name in ("target", "stateDir"):
        control._text(value[name], name, 4096)
        if not Path(value[name]).is_absolute():
            raise ValueError("Guarded update paths must be absolute")
    for name, length in (("previewId", 32), ("expectedRevision", 64)):
        if not isinstance(value[name], str) or not re.fullmatch(r"[0-9a-f]{" + str(length) + "}", value[name]):
            raise ValueError("Invalid guarded update revision or preview ID")
    remaining, sent_at = value["remainingSeconds"], value["sentAt"]
    if (type(remaining) not in (float, int) or not math.isfinite(remaining) or not 0 < remaining <= PREVIEW_SECONDS
            or type(sent_at) not in (float, int) or not math.isfinite(sent_at)):
        raise control.ConflictError("Guarded update preview is expired or invalid")
    elapsed = time.time() - sent_at
    if elapsed < 0 or elapsed >= remaining:
        raise control.ConflictError("Guarded update preview expired or the wall clock moved backwards")
    # Python 3.9 macOS does not promise a cross-process monotonic epoch.
    # Transfer bounded remaining TTL, subtract transit time, then establish
    # this process's own monotonic deadline. Clock reversal fails closed.
    deadline = time.monotonic() + remaining - elapsed
    selected = control.Controller(value["target"], allow_writes=True)
    service = LifecycleService(selected, value["stateDir"])
    if not service.allow_writes:
        raise control.ReadOnlyError("Guarded update writes are unavailable on this platform")
    core = service.runtime.prepare()  # Verify ZIP pin and all executable bytes.
    manager = _reviewed_manager(core)
    return service._transaction(value["previewId"], value["expectedRevision"], deadline, manager, value["identityPlan"])


if __name__ == "__main__":
    if sys.argv[1:] != ["--guarded-apply"]:
        sys.exit("This module exposes no arbitrary CLI execution interface")
    try:
        result = _guarded_worker(sys.stdin.buffer.read(MAX_WORKER_INPUT + 1))
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
    except control.ConflictError as exc:
        print("SYSTEMX guarded update conflict: " + str(exc), file=sys.stderr)
        sys.exit(3)
    except (OSError, ValueError, TypeError) as exc:
        print("SYSTEMX guarded update: " + str(exc), file=sys.stderr)
        sys.exit(2)
