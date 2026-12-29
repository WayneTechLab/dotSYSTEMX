"""Fixed, guarded first-run installation for the local Codex add-on.

An isolated worker verifies the reviewed source and holds the native install
lock through revision comparison and additive installation. Intake editing is
deliberately a separate, seed-checked canonical transaction in SettingsService.
"""
from __future__ import annotations

from contextlib import contextmanager, ExitStack
import copy
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import time

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import control
import project_records
from runtime import ARCHIVE_SHA256, TrustedRuntime, VERSION

MAX_INPUT = 64 * 1024
MAX_OUTPUT = 2 * 1024 * 1024


def _unknown(target, message, identity_plan=None):
    result = {"target": str(target), "installation": None, "applied": None,
            "complete": False, "partial": True,
            "warnings": [message + ". Inspect INSTALLATION.json and native manager operation logs before retrying; partial writes may exist. Verify any remaining lock's owner before manual recovery."],
            "executedProvider": False, "accessGranted": False}
    if identity_plan is not None:
        result["identityPlan"] = copy.deepcopy(identity_plan)
    return result


class CreationService:
    def __init__(self, state_dir):
        self.state_dir = Path(state_dir).expanduser().absolute()
        self.runtime = TrustedRuntime(self.state_dir)

    def apply(self, target, payload, expectedRevision, expectedNew, *, identity_plan=None):
        if not isinstance(payload, dict) or payload:
            raise ValueError("Guarded project creation accepts only an empty payload")
        if not isinstance(expectedRevision, str) or not re.fullmatch(r"[0-9a-f]{64}", expectedRevision):
            raise control.ConflictError("Invalid project setup revision")
        if type(expectedNew) is not bool:
            raise ValueError("Expected new-project state must be boolean")
        target = Path(target).expanduser()
        if not target.is_absolute():
            raise ValueError("Choose an absolute containing project directory")
        if identity_plan is None:
            identity_plan = project_records.prepare_identity(target / ".SYSTEMX")
        identity_plan = copy.deepcopy(identity_plan)
        project_records.validate_identity_plan(target / ".SYSTEMX", identity_plan)
        request = {"target": str(target), "stateDir": str(self.state_dir),
                   "expectedRevision": expectedRevision, "expectedNew": expectedNew,
                   "sourceVersion": VERSION, "archiveSha256": ARCHIVE_SHA256,
                   "sentAt": time.time(), "identityPlan": identity_plan}
        return self._run_guarded(request)

    def _run_guarded(self, request):
        target = request["target"]
        def uncertain(message):
            return _unknown(target, message, request.get("identityPlan"))
        raw = json.dumps(request, allow_nan=False).encode("utf-8")
        if len(raw) > MAX_INPUT:
            raise ValueError("Guarded project setup request exceeds its bound")
        with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
            try:
                process = subprocess.run([sys.executable, "-I", "-B", str(Path(__file__).resolve()), "--guarded-apply"],
                                         input=raw, stdout=output, stderr=errors, shell=False,
                                         cwd=Path(__file__).resolve().parent, timeout=45, check=False)
            except (OSError, subprocess.TimeoutExpired):
                return uncertain("Guarded first-run worker did not return a confirmed result")
            output.seek(0); errors.seek(0)
            response, error = output.read(MAX_OUTPUT + 1), errors.read(MAX_OUTPUT + 1)
        if len(response) > MAX_OUTPUT or len(error) > MAX_OUTPUT:
            return uncertain("Guarded first-run response exceeded its bound")
        if process.returncode == 3:
            raise control.ConflictError("Project changed before the guarded first-run lock; refresh and preview again")
        if process.returncode:
            return uncertain("Guarded first-run worker refused or interrupted the operation: " +
                            (error or response).decode("utf-8", errors="replace").strip()[:1600])
        try:
            result = control._json(response)
        except ValueError:
            return uncertain("Guarded first-run returned an unreadable response")
        if (not isinstance(result, dict) or result.get("target") != target
                or type(result.get("complete")) is not bool or type(result.get("partial")) is not bool
                or (result.get("applied") is not None and type(result.get("applied")) is not bool)
                or (result.get("complete") and not isinstance(result.get("installation"), dict))):
            return uncertain("Guarded first-run returned an invalid receipt")
        return result


def _reviewed_manager(core):
    path = core / "manager.py"
    spec = importlib.util.spec_from_file_location("_systemx_reviewed_creation_manager", path)
    if spec is None:
        raise ValueError("Cannot load the reviewed first-run manager")
    module = importlib.util.module_from_spec(spec)
    exec(compile(path.read_bytes(), str(path), "exec"), module.__dict__)
    return module


def _guarded_worker(raw):
    if len(raw) > MAX_INPUT:
        raise ValueError("Guarded project setup request exceeds its bound")
    value = control._json(raw)
    fields = {"target", "stateDir", "expectedRevision", "expectedNew", "sourceVersion", "archiveSha256", "sentAt", "identityPlan"}
    if not isinstance(value, dict) or set(value) != fields:
        raise ValueError("Invalid guarded first-run fields")
    if value["sourceVersion"] != VERSION or value["archiveSha256"] != ARCHIVE_SHA256:
        raise ValueError("First-run source differs from its reviewed preview")
    if type(value["expectedNew"]) is not bool:
        raise ValueError("Expected new-project state must be boolean")
    revision = value["expectedRevision"]
    if not isinstance(revision, str) or not re.fullmatch(r"[0-9a-f]{64}", revision):
        raise ValueError("Invalid first-run source revision")
    for name in ("target", "stateDir"):
        control._text(value[name], name, 4096)
        if not Path(value[name]).is_absolute():
            raise ValueError("Guarded first-run paths must be absolute")
    sent = value["sentAt"]
    if type(sent) not in (float, int) or not 0 <= time.time() - sent < 45:
        raise control.ConflictError("Guarded first-run request expired or clock moved backwards")
    # Delayed import avoids a module cycle in the parent SettingsService.
    import settings
    target = settings._target(value["target"])
    service = CreationService(value["stateDir"])
    core = service.runtime.prepare()  # Verify archive pin and all executable bytes.
    manager = _reviewed_manager(core)
    if not (os.name == "posix" and hasattr(os, "O_NOFOLLOW") and os.open in os.supports_dir_fd):
        raise control.ReadOnlyError("Guarded first-run writes are unavailable on this platform")
    checker = settings.SettingsService(None, value["stateDir"])
    progress = {"started": False}
    try:
        with manager.update_lock(target) as owned, ExitStack() as stack:
            outer = target / ".SYSTEMX"
            lock_path = control._guard(outer, ".systemx/update.lock")
            info = lock_path.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError("Native first-run lock is not one regular file")
            lock_identity = (info.st_dev, info.st_ino)
            # Existing record writers use the canonical coordination lock. Hold it
            # before CAS. A new scope claims that lock immediately after its
            # empty-scaffold comparison, before any canonical files are seeded.
            if not value["expectedNew"]:
                _paths, memory = control._canonical_modules(core)
                stack.enter_context(memory.coordination_lock(outer))
            if checker._project_revision(target, missing_scaffold=value["expectedNew"]) != revision:
                raise control.ConflictError("Project changed before the native first-run lock")
            if value["expectedNew"]:
                _paths, memory = control._canonical_modules(core)
                stack.enter_context(memory.coordination_lock(outer))
            if not 0 <= time.time() - sent < 45:
                raise control.ConflictError("First-run request expired before native locks")
            identity_plan = value["identityPlan"]
            project_records.validate_identity_plan(outer, identity_plan)
            managed = control._bytes(outer, "INSTALLATION.json", optional=True) is not None
            if not managed:
                raw_version = control._bytes(outer, "VERSION", optional=True)
                if raw_version is not None:
                    try:
                        current_version = raw_version.decode("utf-8").strip()
                        if manager.version_key(current_version) > manager.version_key(VERSION):
                            raise ValueError("Existing unmanaged project is newer than the reviewed add-on; update the add-on before adoption")
                    except (UnicodeError, ValueError) as exc:
                        raise ValueError("Unmanaged project VERSION is invalid or newer than this reviewed release; preserve it for manual review") from exc

            @contextmanager
            def selected_lock(root):
                if Path(root).absolute() != target or Path(root).resolve() != target:
                    raise ValueError("Reviewed first-run attempted to lock another project")
                current = control._guard(outer, ".systemx/update.lock").lstat()
                if (current.st_dev, current.st_ino) != lock_identity:
                    raise control.ConflictError("Native first-run lock ownership changed")
                yield owned

            original_lock = manager.update_lock
            manager.update_lock = selected_lock
            try:
                installed = None
                try:
                    progress["started"] = True
                    installed = manager.first_run(target, source=None if managed else str(core), profile="project", apply=True)
                    adopted = control.Controller(target, allow_writes=True)
                    identity = project_records.apply_identity_plan(adopted, identity_plan, already_locked=True)
                except Exception as exc:
                    if installed is not None:
                        return {"target": str(target), "installation": installed, "identityPlan": copy.deepcopy(identity_plan),
                                "applied": True, "complete": False, "partial": True,
                                "warnings": ["Installation completed; the reviewed identity phase needs recovery or readback: " + str(exc)],
                                "executedProvider": False, "accessGranted": False}
                    return _unknown(target, "Reviewed first-run needs recovery or readback: " + str(exc), identity_plan)
                return {"target": str(target), "installation": installed, "applied": True,
                        "identity": identity,
                        "complete": True, "partial": False, "warnings": [],
                        "executedProvider": False, "accessGranted": False}
            finally:
                manager.update_lock = original_lock
    except Exception as exc:
        if progress["started"]:
            return _unknown(target, "First-run completed or began writing before lock release/readback failed: " + str(exc), value["identityPlan"])
        raise



if __name__ == "__main__":
    if sys.argv[1:] != ["--guarded-apply"]:
        sys.exit("This module exposes no arbitrary CLI execution interface")
    try:
        result = _guarded_worker(sys.stdin.buffer.read(MAX_INPUT + 1))
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
    except control.ConflictError as exc:
        print("SYSTEMX guarded first-run conflict: " + str(exc), file=sys.stderr)
        sys.exit(3)
    except (OSError, ValueError, TypeError) as exc:
        print("SYSTEMX guarded first-run: " + str(exc), file=sys.stderr)
        sys.exit(2)
