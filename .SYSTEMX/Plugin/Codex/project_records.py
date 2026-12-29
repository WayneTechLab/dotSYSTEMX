"""Portable project identity and explicitly reviewed human event records.

Selected files are bounded data, never executable helpers. Portable IDs are
public labels, not credentials; local workspace IDs stay in private host state.
Clock records are self-reports, not authenticated presence or trusted time.
"""
from __future__ import annotations

import copy
from contextlib import contextmanager
from datetime import date, datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
import sys
import tempfile
import threading
import time
import uuid

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import control
from runtime import VERSION

IDENTITY_PATH = "SYS_ID/PROJECT.systemx-id"
IDENTITY_KIND = "systemx.project-identity"
MAX_IDENTITY_BYTES = 4096
HEX_ID = re.compile(r"[0-9a-f]{48}")
SHA = re.compile(r"[0-9a-f]{64}")
MAX_INPUT = 128 * 1024
MAX_OUTPUT = 2 * 1024 * 1024
PREVIEW_SECONDS = 300
_MEMORY_WORKSPACES = {}
_WORKSPACE_LOCK = threading.RLock()


def _now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False, allow_nan=False).encode("utf-8")).hexdigest()


def _pretty(value, *, sorted_keys=False):
    return (json.dumps(value, ensure_ascii=False, sort_keys=sorted_keys,
        indent=2, allow_nan=False) + "\n").encode("utf-8")


def _stamp(value):
    control._text(value, "Timestamp", 64)
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("Use an ISO-8601 timestamp with timezone") from exc
    if result.tzinfo is None:
        raise ValueError("Timestamp must include its timezone")
    return result


def _id(value, label="Identity"):
    if not isinstance(value, str) or not HEX_ID.fullmatch(value):
        raise ValueError(label + " must be exactly 48 lowercase hex characters")
    return value


def _identity_record(value):
    fields = {"schemaVersion", "kind", "projectId", "createdAt", "parentProjectId", "parentSha256"}
    if not isinstance(value, dict) or set(value) != fields:
        raise ValueError("Identity has missing or unknown fields")
    if type(value["schemaVersion"]) is not int or value["schemaVersion"] != 1 or value["kind"] != IDENTITY_KIND:
        raise ValueError("Unsupported project identity format")
    _id(value["projectId"], "Project ID"); _stamp(value["createdAt"])
    parent, digest = value["parentProjectId"], value["parentSha256"]
    if (parent is None) != (digest is None):
        raise ValueError("Fork provenance requires both parent ID and hash")
    if parent is not None:
        _id(parent, "Parent project ID")
        if parent == value["projectId"] or not isinstance(digest, str) or not SHA.fullmatch(digest):
            raise ValueError("Invalid fork provenance")
    return value


def _identity_bytes(records, relative=IDENTITY_PATH):
    raw = control._bytes(records, relative, optional=True)
    if raw is not None:
        if len(raw) > MAX_IDENTITY_BYTES:
            raise ValueError("Project identity exceeds its 4096-byte bound")
        _identity_record(control._json(raw))
    return raw


def identity_summary(records):
    """Nonmutating snapshot helper; never creates an ID or private state."""
    records = Path(records)
    if not records.is_absolute():
        raise ValueError("Select an absolute project records path")
    if not records.exists():
        if control._link(records):
            raise ValueError("Linked project records are unsupported")
        return {"initialized": False, "record": None, "sha256": None,
            "projectId": None, "path": IDENTITY_PATH, "identityIsAuthentication": False}
    control._guard(records)
    raw = _identity_bytes(records)
    if raw is None:
        return {"initialized": False, "record": None, "sha256": None,
            "projectId": None, "path": IDENTITY_PATH, "identityIsAuthentication": False}
    record = _identity_record(control._json(raw))
    if record["parentSha256"] is not None:
        old = _identity_bytes(records, "SYS_ID/history/" + record["parentSha256"] + ".systemx-id")
        if old is None or hashlib.sha256(old).hexdigest() != record["parentSha256"] or control._json(old)["projectId"] != record["parentProjectId"]:
            raise ValueError("Fork provenance is absent or changed; preserve it for reconciliation")
    return {"initialized": True, "record": record, "projectId": record["projectId"],
        "sha256": hashlib.sha256(raw).hexdigest(), "path": IDENTITY_PATH,
        "identityIsAuthentication": False}


def prepare_identity(records):
    """Prepare concrete first-run bytes even before the records directory exists."""
    records = Path(records)
    current = identity_summary(records)
    record = None if current["initialized"] else {"schemaVersion": 1, "kind": IDENTITY_KIND,
        "projectId": secrets.token_hex(24), "createdAt": _now(), "parentProjectId": None, "parentSha256": None}
    return {"recordsPath": str(records), "expectedSha256": current["sha256"] or "absent",
        "existing": current["initialized"], "record": record,
        "summary": "Preserve this project's existing public identity" if current["initialized"]
            else "Create the reviewed public project identity; it grants no access"}


@contextmanager
def _anchored_directory(records, parts, *, expected_root=None, expected_leaf=None, leaf_absent=False):
    if os.name != "posix" or os.open not in os.supports_dir_fd or not hasattr(os, "O_NOFOLLOW"):
        raise control.ReadOnlyError("Guarded POSIX operations are required for project record writes")
    control._guard(records, "/".join(parts), missing=True) if parts else control._guard(records)
    handles = []
    try:
        fd = os.open(records, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW); handles.append(fd)
        root_info = os.fstat(fd)
        if expected_root is not None and [root_info.st_dev, root_info.st_ino] != expected_root:
            raise control.ConflictError("Selected record root was replaced")
        for index, part in enumerate(parts):
            created = False
            try: os.mkdir(part, mode=0o755, dir_fd=fd); created = True
            except FileExistsError: pass
            fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd); handles.append(fd)
            if index == len(parts) - 1:
                info = os.fstat(fd)
                if (leaf_absent and not created) or (expected_leaf is not None and [info.st_dev, info.st_ino] != expected_leaf):
                    raise control.ConflictError("Selected record bucket was replaced or created by another writer")
        original = os.fstat(handles[0]); current = Path(records).lstat()
        if (original.st_dev, original.st_ino) != (current.st_dev, current.st_ino):
            raise control.ConflictError("Selected project records directory changed")
        yield fd
    finally:
        for fd in reversed(handles): os.close(fd)


def _commit_fd(folder, leaf, raw, *, replace=False, mode=0o644):
    name = ".project-record-" + secrets.token_hex(12) + ".tmp"
    fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode, dir_fd=folder)
    temporary_info = os.fstat(fd)
    try:
        with os.fdopen(fd, "wb", closefd=False) as stream:
            stream.write(raw); stream.flush(); os.fsync(fd)
        current = os.stat(name, dir_fd=folder, follow_symlinks=False)
        if (current.st_dev, current.st_ino) != (temporary_info.st_dev, temporary_info.st_ino):
            raise ValueError("Record temporary identity changed before publication; retain it for review")
        if replace:
            os.replace(name, leaf, src_dir_fd=folder, dst_dir_fd=folder)
        else:
            os.link(name, leaf, src_dir_fd=folder, dst_dir_fd=folder, follow_symlinks=False)
            current = os.stat(name, dir_fd=folder, follow_symlinks=False)
            if (current.st_dev, current.st_ino) != (temporary_info.st_dev, temporary_info.st_ino):
                raise ValueError("Published record temporary identity changed; retain it for review")
            os.unlink(name, dir_fd=folder)
        os.fsync(folder)
    finally:
        try:
            try:
                current = os.stat(name, dir_fd=folder, follow_symlinks=False)
                if (current.st_dev, current.st_ino) == (temporary_info.st_dev, temporary_info.st_ino): os.unlink(name, dir_fd=folder)
            except FileNotFoundError: pass
        finally:
            os.close(fd)


def _live_directory(records, relative, folder):
    current = control._guard(records, relative).stat()
    opened = os.fstat(folder)
    if (current.st_dev, current.st_ino) != (opened.st_dev, opened.st_ino):
        raise control.ConflictError("Selected record directory changed during apply")


def _read_fd(folder, name, maximum):
    try: fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
    except FileNotFoundError: return None
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > maximum:
            raise ValueError("Record must be one bounded regular file")
        chunks = []; size = 0
        while True:
            chunk = os.read(fd, min(65536, maximum + 1 - size))
            if not chunk: break
            chunks.append(chunk); size += len(chunk)
            if size > maximum: raise ValueError("Record exceeded its byte bound")
        after = os.fstat(fd)
        named = os.stat(name, dir_fd=folder, follow_symlinks=False)
        if (named.st_dev, named.st_ino) != (after.st_dev, after.st_ino) or (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns) != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns):
            raise control.ConflictError("Record changed during read")
        return b"".join(chunks)
    finally: os.close(fd)


def _publish(records, relative, raw, *, replace=False):
    parts = control._relative(relative)
    control._guard(records, relative, missing=True)
    with _anchored_directory(records, parts[:-1]) as folder:
        _live_directory(records, "/".join(parts[:-1]), folder) if parts[:-1] else None
        _commit_fd(folder, parts[-1], raw, replace=replace)


@contextmanager
def _identity_guard(records):
    import fcntl
    with _anchored_directory(records, ["state"]) as locks:
        lock = os.open("identity.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600, dir_fd=locks)
        try:
            info = os.fstat(lock)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o600:
                raise ValueError("Identity lock must be private and owned")
            deadline = time.monotonic() + 2
            while True:
                try: fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB); break
                except BlockingIOError:
                    if time.monotonic() >= deadline: raise ValueError("Identity writer is busy")
                    time.sleep(.01)
            _live_directory(records, "state", locks)
            with _anchored_directory(records, ["SYS_ID"]) as folder:
                _live_directory(records, "SYS_ID", folder)
                yield folder
        finally: os.close(lock)


def validate_identity_plan(records, plan):
    """Check the exact reviewed setup plan without creating or changing files."""
    fields = {"recordsPath", "expectedSha256", "existing", "record", "summary"}
    if not isinstance(plan, dict) or set(plan) != fields or plan["recordsPath"] != str(Path(records)) or type(plan["existing"]) is not bool:
        raise ValueError("Invalid reviewed identity plan")
    control._text(plan["summary"], "Identity summary", 1000)
    if plan["expectedSha256"] != "absent" and (not isinstance(plan["expectedSha256"], str) or not SHA.fullmatch(plan["expectedSha256"])):
        raise ValueError("Invalid expected identity hash")
    current = identity_summary(records)
    if (current["sha256"] or "absent") != plan["expectedSha256"]:
        raise control.ConflictError("Project identity changed after preview")
    if plan["existing"]:
        if not current["initialized"] or plan["record"] is not None:
            raise ValueError("Existing identity plan is inconsistent")
    else:
        value = _identity_record(plan["record"])
        if current["initialized"] or value["parentProjectId"] is not None:
            raise ValueError("Initial identity must be new and have no parent")
    return current


def _apply_identity(c, plan, folder):
    fields = {"recordsPath", "expectedSha256", "existing", "record", "summary"}
    if not isinstance(plan, dict) or set(plan) != fields or plan["recordsPath"] != str(c.records) or type(plan["existing"]) is not bool:
        raise ValueError("Invalid reviewed identity plan")
    c._identity()
    current = validate_identity_plan(c.records, plan)
    if plan["existing"]:
        if not current["initialized"] or plan["record"] is not None:
            raise ValueError("Existing identity plan is inconsistent")
        return {"created": False, "preserved": True, **current}
    record = _identity_record(plan["record"])
    if current["initialized"] or record["parentProjectId"] is not None:
        raise ValueError("Initial identity must be new and have no parent")
    _live_directory(c.records, "SYS_ID", folder)
    if _read_fd(folder, "PROJECT.systemx-id", MAX_IDENTITY_BYTES) is not None:
        raise control.ConflictError("An identity appeared before exclusive publication")
    _commit_fd(folder, "PROJECT.systemx-id", _pretty(record, sorted_keys=True))
    try:
        committed = identity_summary(c.records)
        if committed["record"] != record: raise ValueError("Published identity differs during readback")
    except (OSError, ValueError) as exc:
        raise ValueError("Identity was published but readback is uncertain; inspect before retrying") from exc
    return {"created": True, "preserved": False, **committed}


def apply_identity_plan(controller, plan, *, already_locked=False):
    """Apply the exact setup/update plan; an existing valid identity is untouched."""
    if type(already_locked) is not bool or not controller.allow_writes:
        raise control.ReadOnlyError("Enable guarded writes for this selected project")
    controller._identity()
    if already_locked:
        with _identity_guard(controller.records) as folder:
            return _apply_identity(controller, plan, folder)
    with controller._lock, controller.memory.coordination_lock(controller.records):
        controller._identity()
        with _identity_guard(controller.records) as folder:
            return _apply_identity(controller, plan, folder)


def _workspace_persistence_supported():
    return os.name == "posix"


def workspace_identity(project_id, normalized_scope_path, state_dir):
    """Explicit local metadata access; never call from an inert launcher/catalog."""
    _id(project_id, "Project ID")
    path = Path(normalized_scope_path)
    if not path.is_absolute(): raise ValueError("Workspace scope must be absolute")
    normalized = os.path.normcase(os.path.normpath(str(path)))
    key = _digest({"projectId": project_id, "recordsPath": normalized})
    def memory(reason):
        with _WORKSPACE_LOCK:
            identifier = _MEMORY_WORKSPACES.setdefault(key, secrets.token_hex(24))
        return {"workspaceId": identifier, "persistent": False, "kind": "memory",
            "notice": reason + "; shared only by windows/panels in this process"}
    if not _workspace_persistence_supported(): return memory("Private persistent workspace storage is unavailable on this platform")
    state_dir = Path(state_dir).expanduser().absolute()
    containing = next((ancestor.parent for ancestor in (path, *path.parents) if ancestor.name == ".SYSTEMX"), path.parent)
    storage_real, containing_real = state_dir.resolve(), containing.resolve()
    if storage_real == containing_real or containing_real in storage_real.parents:
        return memory("Workspace identity storage must remain outside the containing project")
    try:
        import fcntl
        state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        control._guard(state_dir)
        folder = state_dir / "workspace-identities"
        folder.mkdir(mode=0o700, exist_ok=True)
        info = folder.lstat()
        if control._link(folder) or not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
            raise ValueError("Private workspace storage must be owned and mode 0700")
        with _WORKSPACE_LOCK, _anchored_directory(folder, []) as directory:
            lock = os.open(".workspace.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600, dir_fd=directory)
            try:
                lock_info = os.fstat(lock)
                if not stat.S_ISREG(lock_info.st_mode) or lock_info.st_nlink != 1 or lock_info.st_uid != os.getuid() or stat.S_IMODE(lock_info.st_mode) != 0o600:
                    raise ValueError("Workspace lock is not private")
                deadline = time.monotonic() + 2
                while True:
                    try: fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB); break
                    except BlockingIOError:
                        if time.monotonic() >= deadline: raise ValueError("Private workspace storage is busy")
                        time.sleep(.01)
                relative = key + ".json"; raw = control._bytes(folder, relative, optional=True)
                if raw is None:
                    record = {"schemaVersion": 1, "projectId": project_id, "recordsPath": normalized,
                        "workspaceId": secrets.token_hex(24)}
                    _publish(folder, relative, _pretty(record, sorted_keys=True))
                    os.chmod(relative, 0o600, dir_fd=directory, follow_symlinks=False)
                else:
                    if len(raw) > 8192: raise ValueError("Workspace identity exceeds its bound")
                    record = control._json(raw)
                    file_info = os.stat(relative, dir_fd=directory, follow_symlinks=False)
                    if file_info.st_uid != os.getuid() or stat.S_IMODE(file_info.st_mode) != 0o600:
                        raise ValueError("Workspace identity is not private")
                    if not isinstance(record, dict) or set(record) != {"schemaVersion", "projectId", "recordsPath", "workspaceId"} or type(record["schemaVersion"]) is not int or record["schemaVersion"] != 1 or record["projectId"] != project_id or record["recordsPath"] != normalized:
                        raise ValueError("Workspace identity belongs to another scope")
                    _id(record["workspaceId"], "Workspace ID")
                return {"workspaceId": record["workspaceId"], "persistent": True, "kind": "private-local"}
            finally: os.close(lock)
    except (OSError, ValueError, ImportError):
        return memory("Private persistent workspace storage is unavailable")


EVENT_KINDS = ("clock-in", "clock-out", "daily-note")
ACTORS = ("human", "agent", "bot", "dot", "subagent", "automation", "system")
EVENT_FIELDS = {"schemaVersion", "projectId", "eventId", "kind", "sessionId", "sessionDate", "occurredAt", "recordedAt",
    "actorKind", "actorLabel", "note", "statedTimezone", "statedDate", "parent", "sha256"}
EVENT_PAYLOAD = EVENT_FIELDS - {"schemaVersion", "projectId", "kind", "sha256"}
MAX_EVENT_BYTES = 64 * 1024
MAX_BUCKET_BYTES = 16 * 1024 * 1024
MAX_EVENTS = 1024
NOTICE = "Explicit self-reported activity only. Actor labels and public IDs do not authenticate anyone. No presence, payroll, trusted time, cloud sync or Git publication is established."


def _date(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("Select one UTC date in YYYY-MM-DD form")
    date.fromisoformat(value)
    return value


def _utc(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?(?:Z|[+-][0-9]{2}:[0-9]{2})", value):
        raise ValueError("Use a bounded ISO-8601 timestamp with an explicit timezone")
    return _stamp(value).astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def event_hash(record):
    return _digest({key: value for key, value in record.items() if key != "sha256"})


def validate_event(record):
    if not isinstance(record, dict) or set(record) != EVENT_FIELDS or type(record["schemaVersion"]) is not int or record["schemaVersion"] != 1:
        raise ValueError("Event has missing or unknown fields")
    _id(record["projectId"], "Project ID"); _id(record["eventId"], "Event ID")
    if record["kind"] not in EVENT_KINDS or record["actorKind"] not in ACTORS:
        raise ValueError("Unknown event or actor kind")
    control._text(record["actorLabel"], "Actor label", 200)
    control._text(record["note"], "Daily note", 8000, empty=record["kind"] != "daily-note")
    control._text(record["statedTimezone"], "Stated timezone", 100, empty=True)
    if record["statedDate"] != "": _date(record["statedDate"])
    for key in ("occurredAt", "recordedAt"):
        if _utc(record[key]) != record[key] or not record[key].endswith("Z"):
            raise ValueError("Stored event times must use normalized UTC with Z")
    parent = record["parent"]
    if parent is not None:
        if not isinstance(parent, dict) or set(parent) != {"eventId", "sha256", "sessionDate"}:
            raise ValueError("Session events require an exact opening reference")
        _id(parent["eventId"], "Parent event ID"); _date(parent["sessionDate"])
        if not isinstance(parent["sha256"], str) or not SHA.fullmatch(parent["sha256"]):
            raise ValueError("Opening reference requires an exact SHA-256")
    if record["kind"] == "clock-in":
        _id(record["sessionId"], "Session ID")
        if parent is not None or record["sessionDate"] != record["occurredAt"][:10]:
            raise ValueError("Clock-in must open its own UTC date bucket")
    elif parent is None:
        if record["kind"] != "daily-note" or record["sessionId"] is not None or record["sessionDate"] is not None:
            raise ValueError("Only detached daily notes can omit a session and parent")
    else:
        _id(record["sessionId"], "Session ID")
        if record["sessionDate"] != parent["sessionDate"]:
            raise ValueError("Session events must keep the opening date bucket")
    if not isinstance(record["sha256"], str) or not SHA.fullmatch(record["sha256"]) or event_hash(record) != record["sha256"]:
        raise ValueError("Event content differs from its SHA-256 fingerprint; preserve it for review")
    if len(_pretty(record)) > MAX_EVENT_BYTES: raise ValueError("Event exceeds its 64 KiB bound")
    return record


def event_path(record):
    validate_event(record)
    return "EVENT_LOG/" + _date(record["sessionDate"] or record["occurredAt"][:10]).replace("-", "/") + "/" + record["eventId"] + ".systemx-event"


def _bucket(records, selected_date):
    relative = "EVENT_LOG/" + _date(selected_date).replace("-", "/")
    folder = control._guard(records, relative, missing=True)
    if not folder.exists(): return []
    if not folder.is_dir(): raise ValueError("Event bucket must be a directory")
    rows = []; total = 0
    for count, entry in enumerate(folder.iterdir(), 1):
        if count > MAX_EVENTS + 32: raise ValueError("Event bucket exceeds its bounded listing limit")
        if entry.name.startswith(".") and entry.name.endswith(".tmp"): continue
        if not re.fullmatch(r"[0-9a-f]{48}\.systemx-event", entry.name):
            raise ValueError("Unexpected event bucket entry; retain it for manual review")
        path = relative + "/" + entry.name; raw = control._bytes(records, path)
        total += len(raw)
        if len(raw) > MAX_EVENT_BYTES or len(rows) >= MAX_EVENTS or total > MAX_BUCKET_BYTES:
            raise ValueError("Event bucket exceeds 1024 records or 16 MiB")
        record = validate_event(control._json(raw))
        if event_path(record) != path: raise ValueError("Event is outside its declared immutable date/ID path")
        rows.append({"path": path, "record": record, "fileSha256": hashlib.sha256(raw).hexdigest()})
    rows.sort(key=lambda row: (_stamp(row["record"]["occurredAt"]), row["record"]["eventId"]))
    return rows


def _session(rows, session_id):
    _id(session_id, "Session ID")
    selected = [row for row in rows if row["record"]["sessionId"] == session_id]
    starts = [row for row in selected if row["record"]["kind"] == "clock-in"]
    ends = [row for row in selected if row["record"]["kind"] == "clock-out"]
    issues = []
    if len(starts) != 1: issues.append("Session must have exactly one opening event")
    if len(ends) > 1: issues.append("Multiple immutable closures exist; reconcile the competing device claims manually")
    if len(starts) == 1:
        opening = starts[0]["record"]
        parent = {"eventId": opening["eventId"], "sha256": opening["sha256"], "sessionDate": opening["sessionDate"]}
        for row in selected:
            record = row["record"]
            if record["kind"] != "clock-in":
                if record["parent"] != parent or record["projectId"] != opening["projectId"]:
                    issues.append("A session event references a different opening or project")
                if _stamp(record["occurredAt"]) < _stamp(opening["occurredAt"]):
                    issues.append("A session event precedes its opening time")
    return {"state": "conflict" if issues else "closed" if ends else "open", "issues": list(dict.fromkeys(issues)),
        "opening": starts[0] if len(starts) == 1 else None, "closures": ends, "events": selected}


def _bucket_identity(records, selected_date):
    folder = control._guard(records, "EVENT_LOG/" + _date(selected_date).replace("-", "/"), missing=True)
    if not folder.exists(): return None
    if not folder.is_dir(): raise ValueError("Event bucket must be a real directory")
    info = folder.lstat()
    return [info.st_dev, info.st_ino]


def event_revision(records, selected_date):
    identity = identity_summary(records); rows = _bucket(records, selected_date); info = Path(records).lstat()
    lineage = identity_lineage(records, 64)
    if lineage["projectId"] != identity["projectId"] or lineage["records"] and lineage["records"][0]["sha256"] != identity["sha256"]:
        raise control.ConflictError("Identity changed while retained ancestry was inspected")
    return _digest({"scope": [info.st_dev, info.st_ino], "projectId": identity["projectId"],
        "identitySha256": identity["sha256"], "date": selected_date,
        "bucketIdentity": _bucket_identity(records, selected_date), "lineage": lineage["records"],
        "files": {row["path"]: row["fileSha256"] for row in rows}})


def prepare_event(records, kind, payload):
    if kind not in EVENT_KINDS or not isinstance(payload, dict) or set(payload) - EVENT_PAYLOAD:
        raise ValueError("Use a typed clock event or daily-note payload")
    identity = identity_summary(records)
    if not identity["initialized"]: raise ValueError("Initialize the selected project's identity before recording activity")
    now = _now(); occurred = _utc(payload.get("occurredAt") or now); recorded = _utc(payload.get("recordedAt") or now)
    event_id = _id(payload["eventId"], "Event ID") if payload.get("eventId") else secrets.token_hex(24)
    session_id, session_date, parent = payload.get("sessionId"), payload.get("sessionDate"), payload.get("parent")
    if kind == "clock-in":
        session_id = _id(session_id, "Session ID") if session_id else secrets.token_hex(24)
        if session_date is not None and session_date != occurred[:10]: raise ValueError("Opening date must match its UTC event date")
        session_date = occurred[:10]
        if parent is not None: raise ValueError("Clock-in cannot have an opening parent")
    elif kind == "clock-out" or session_id is not None or session_date is not None or parent is not None:
        _id(session_id, "Session ID"); _date(session_date)
    else: session_id = session_date = parent = None
    selected_date = session_date or occurred[:10]; revision = event_revision(records, selected_date); rows = _bucket(records, selected_date)
    existing = next((row["record"] for row in rows if row["record"]["eventId"] == event_id), None)
    if existing is not None:
        if "recordedAt" not in payload: recorded = existing["recordedAt"]
        if "occurredAt" not in payload: occurred = existing["occurredAt"]
        if kind == "clock-in" and "sessionId" not in payload: session_id = existing["sessionId"]
    if kind == "clock-out" or (kind == "daily-note" and session_id is not None):
        status = _session(rows, session_id)
        if status["opening"] is None or status["state"] == "conflict": raise ValueError("Opening session is missing or conflicting")
        opening = status["opening"]["record"]
        if opening["projectId"] != identity["projectId"]: raise ValueError("Inherited or other-project sessions cannot be changed under this project identity")
        expected = {"eventId": opening["eventId"], "sha256": opening["sha256"], "sessionDate": opening["sessionDate"]}
        if parent is not None and parent != expected: raise control.ConflictError("Opening event reference changed")
        parent = expected
        if _stamp(occurred) < _stamp(opening["occurredAt"]): raise ValueError("Session activity cannot precede its opening")
        if kind == "clock-out" and status["closures"] and existing is None: raise ValueError("This session already has an immutable closure")
    if kind == "clock-in" and any(row["record"]["sessionId"] == session_id and row["record"]["eventId"] != event_id for row in rows):
        raise ValueError("Session ID already has activity")
    record = {"schemaVersion": 1, "projectId": identity["projectId"], "eventId": event_id, "kind": kind,
        "sessionId": session_id, "sessionDate": session_date, "occurredAt": occurred, "recordedAt": recorded,
        "actorKind": payload.get("actorKind", "human"), "actorLabel": payload.get("actorLabel"), "note": payload.get("note", ""),
        "statedTimezone": payload.get("statedTimezone", ""), "statedDate": payload.get("statedDate", ""), "parent": parent}
    record["sha256"] = event_hash(record); validate_event(record)
    if existing is not None and existing != record: raise control.ConflictError("Event ID already retains different facts")
    if event_revision(records, selected_date) != revision: raise control.ConflictError("Identity or event bucket changed during preview")
    known = set(identity_lineage(records, 64)["projectIds"])
    unknown = sorted({row["record"]["projectId"] for row in rows if row["record"]["projectId"] not in known})
    return {"record": record, "path": event_path(record), "expectedRevision": revision,
        "normalizedPayload": {key: record[key] for key in EVENT_PAYLOAD}, "alreadyRecorded": existing is not None,
        "needsReview": bool(unknown), "unknownProjectIds": unknown,
        "warnings": ["Unrelated project identities occur in this date bucket; retain them for manual review"] if unknown else []}


def identity_lineage(records, max_records=64):
    if type(max_records) is not int or not 1 <= max_records <= 128: raise ValueError("Invalid identity history bound")
    current = identity_summary(records)
    result = {"projectId": current["projectId"], "projectIds": [], "records": [], "complete": True}
    if not current["initialized"]: return result
    value = current["record"]; digest = current["sha256"]; seen_ids = set(); seen_hashes = set()
    while True:
        if len(result["records"]) >= max_records or value["projectId"] in seen_ids or digest in seen_hashes:
            raise ValueError("Identity ancestry exceeds its bound or has a cycle; preserve it for review")
        seen_ids.add(value["projectId"]); seen_hashes.add(digest)
        result["projectIds"].append(value["projectId"]); result["records"].append({"projectId": value["projectId"], "sha256": digest})
        if value["parentSha256"] is None: return result
        parent_digest = value["parentSha256"]; raw = _identity_bytes(records, "SYS_ID/history/" + parent_digest + ".systemx-id")
        if raw is None or hashlib.sha256(raw).hexdigest() != parent_digest:
            raise ValueError("Identity ancestry is absent or changed; retain it for reconciliation")
        parent = _identity_record(control._json(raw))
        if parent["projectId"] != value["parentProjectId"]: raise ValueError("Identity ancestor ID differs from its retained reference")
        value, digest = parent, parent_digest


def _history_classifications(records, rows):
    lineage = identity_lineage(records, 64); current = lineage["projectId"]; allowed = set(lineage["projectIds"])
    historical = sorted({row["record"]["projectId"] for row in rows if row["record"]["projectId"] in allowed and row["record"]["projectId"] != current})
    unknown = sorted({row["record"]["projectId"] for row in rows if row["record"]["projectId"] not in allowed})
    warnings = []
    if historical: warnings.append("Retained ancestor records are historical and read-only; lineage is not authentication")
    if unknown: warnings.append("Unknown project IDs require manual review; no records were imported or deleted")
    return current, allowed, historical, unknown, warnings


def _event_read(records, action, payload):
    selected_date = payload["date"]; rows = _bucket(records, selected_date)
    current, allowed, historical, unknown, warnings = _history_classifications(records, rows)
    if action == "event-log.list":
        offset, limit = payload.get("offset", 0), payload.get("limit", 25)
        items = [{"path": row["path"], "record": row["record"], "identityMatch": row["record"]["projectId"] == current,
            "classification": "current" if row["record"]["projectId"] == current else "historical" if row["record"]["projectId"] in allowed else "unknown"}
            for row in rows[offset:offset + limit]]
        return {"date": selected_date, "projectId": current, "currentProjectId": current, "events": items, "total": len(rows),
            "limit": limit, "offset": offset, "nextOffset": offset + limit if len(rows) > offset + limit else None,
            "otherProjectIds": sorted(set(historical) | set(unknown)), "historicalProjectIds": historical, "unknownProjectIds": unknown, "needsReview": bool(unknown), "warnings": warnings, "limitNotice": NOTICE}
    if action == "event-log.session":
        value = _session(rows, payload["sessionId"]); opening = value["opening"]["record"] if value["opening"] else None
        project_id = opening["projectId"] if opening else None; ancestral = project_id in allowed and project_id != current
        if project_id is not None and project_id not in allowed:
            value["state"] = "conflict"; value["issues"].append("Opening project ID has no verified retained ancestry")
        reference = lambda row: {"path": row["path"], **{key: row["record"][key] for key in ("eventId", "kind", "sha256", "occurredAt", "projectId")}}
        count = len(value["events"])
        value["events"] = [reference(row) for row in value["events"]]
        value["closures"] = [reference(row) for row in value["closures"]]
        return {"date": selected_date, "sessionId": payload["sessionId"], **value, "projectId": project_id,
            "currentProjectId": current, "historical": ancestral, "unknownProject": project_id is not None and project_id not in allowed,
            "canClockOut": value["state"] == "open" and project_id == current and current is not None,
            "eventCount": count, "detailMode": "bounded-references", "needsReview": value["state"] == "conflict", "limit": NOTICE}
    sessions = sorted({row["record"]["sessionId"] for row in rows if row["record"]["sessionId"] is not None})
    issues = [{"sessionId": session, "issues": _session(rows, session)["issues"]} for session in sessions if _session(rows, session)["issues"]]
    for project_id in unknown: issues.append({"projectId": project_id, "issues": ["Project ID has no verified retained ancestry"]})
    return {"valid": not issues, "date": selected_date, "events": len(rows), "sessions": len(sessions), "issues": issues,
        "needsReview": bool(issues), "currentProjectId": current, "historicalProjectIds": historical, "unknownProjectIds": unknown,
        "warnings": warnings, "hashMeaning": "Canonical SHA-256 integrity fingerprints only; no signature or tamper-proof guarantee", "limit": NOTICE}


def _field(key, label, kind="text", *, required=False, maximum=2000, default=None, options=None):
    result = {"key": key, "label": label, "type": kind, "required": required, "maxLength": maximum}
    if default is not None: result["default"] = default
    if options is not None: result["options"] = list(options)
    return result


COMMON_FIELDS = (_field("actorLabel", "Self-reported actor label", required=True, maximum=200),
    _field("actorKind", "Self-reported actor kind", "select", default="human", options=ACTORS),
    _field("note", "Note — keep secrets out", "textarea", maximum=8000),
    _field("occurredAt", "Stated event time with timezone (optional)", maximum=64),
    _field("statedTimezone", "Stated timezone label (optional)", maximum=100),
    _field("statedDate", "Stated local date YYYY-MM-DD (optional)", maximum=10),
    _field("eventId", "Exact existing event ID for a retry (optional)", maximum=48),
    _field("recordedAt", "Original recorded UTC time for an exact retry (optional)", maximum=64))
SESSION_FIELDS = (_field("sessionId", "Opening session ID", required=True, maximum=48),
    _field("sessionDate", "Opening UTC date YYYY-MM-DD", required=True, maximum=10))
MUTATIONS = {
    "identity.init": ("identity", "Initialize public project identity", ()),
    "identity.fork": ("identity", "Fork a copied project identity", ()),
    "event-log.clock-in": ("event-log", "Record an explicit clock-in", COMMON_FIELDS),
    "event-log.clock-out": ("event-log", "Record an explicit clock-out", (*SESSION_FIELDS, *COMMON_FIELDS)),
    "event-log.note": ("event-log", "Record a daily note", (
        *tuple({**field, "required": False} for field in SESSION_FIELDS),
        *tuple({**field, "required": True} if field["key"] == "note" else field for field in COMMON_FIELDS))),
}
OPERATIONS = tuple(MUTATIONS)
READS = {
    "identity.status": ("identity", "Public project and private workspace identity", ()),
    "identity.validate": ("identity", "Validate public project identity", ()),
    "event-log.list": ("event-log", "Activity for one UTC opening-date bucket", (
        _field("date", "UTC date YYYY-MM-DD", required=True, maximum=10),
        {"key": "limit", "label": "Maximum records", "type": "integer", "required": False, "default": 25, "minimum": 1, "maximum": 25},
        {"key": "offset", "label": "First record", "type": "integer", "required": False, "default": 0, "minimum": 0, "maximum": 1024})),
    "event-log.session": ("event-log", "Inspect one self-reported session", (
        _field("date", "Opening UTC date YYYY-MM-DD", required=True, maximum=10), SESSION_FIELDS[0])),
    "event-log.validate": ("event-log", "Validate activity hashes and session references", (
        _field("date", "UTC date YYYY-MM-DD", required=True, maximum=10),)),
}


def _payload(action, payload):
    spec = MUTATIONS.get(action) or READS.get(action)
    if spec is None or not isinstance(payload, dict) or set(payload) - {field["key"] for field in spec[2]}:
        raise ValueError("Unknown typed project-record action or fields")
    result = {}
    for field in spec[2]:
        key = field["key"]; value = payload.get(key, field.get("default"))
        if value is None or value == "":
            if field["required"]: raise ValueError(field["label"] + " is required")
            continue
        if field["type"] == "integer":
            if type(value) is not int or not field["minimum"] <= value <= field["maximum"]: raise ValueError("Invalid bounded record page")
        else:
            control._text(value, field["label"], field["maxLength"])
            if field["type"] == "select" and value not in field["options"]: raise ValueError("Choose an advertised actor kind")
            if key in ("date", "sessionDate", "statedDate"): _date(value)
            if key in ("sessionId", "eventId"): _id(value, key)
            if key in ("occurredAt", "recordedAt"): value = _utc(value)
        result[key] = value
    if action == "event-log.note" and (("sessionId" in result) != ("sessionDate" in result)):
        raise ValueError("An attached note requires both opening session ID and date")
    return result


def _revision(c, action, proposal):
    info = c.records.lstat()
    if action.startswith("identity."):
        current = identity_summary(c.records); data = {"identity": current["sha256"]}
        if action == "identity.fork" and current["initialized"]:
            raw = _identity_bytes(c.records, "SYS_ID/history/" + current["sha256"] + ".systemx-id")
            data["historyDestination"] = None if raw is None else hashlib.sha256(raw).hexdigest()
    else:
        record = proposal["record"]; data = {"eventSource": event_revision(c.records, record["sessionDate"] or record["occurredAt"][:10]),
            "lineage": identity_lineage(c.records, 64)}
    return _digest({"canonical": c._canonical()[3], "scope": [info.st_dev, info.st_ino], "operation": action, "sources": data, "proposalHash": _digest(proposal)})


def _proposal(c, action, payload):
    if action == "identity.init":
        plan = prepare_identity(c.records)
        return {"identityPlan": plan}, [] if plan["existing"] else [IDENTITY_PATH]
    if action == "identity.fork":
        ancestors = identity_lineage(c.records, 64)
        if len(ancestors["records"]) >= 64: raise ValueError("Fork would exceed the 64-record native ancestry bound; review retained history")
        current = identity_summary(c.records)
        if not current["initialized"]: raise ValueError("Initialize the public identity before explicitly forking a copy")
        record = {"schemaVersion": 1, "kind": IDENTITY_KIND, "projectId": secrets.token_hex(24), "createdAt": _now(),
            "parentProjectId": current["projectId"], "parentSha256": current["sha256"]}
        _identity_record(record)
        if record["projectId"] in ancestors["projectIds"]: raise ValueError("Random project ID collision; retry")
        return {"record": record, "expectedSha256": current["sha256"]}, ["SYS_ID/history/" + current["sha256"] + ".systemx-id", IDENTITY_PATH]
    value = prepare_event(c.records, "daily-note" if action == "event-log.note" else action.split(".")[-1], payload)
    return {"record": value["record"], "expectedEventRevision": value["expectedRevision"], "needsReview": value["needsReview"], "unknownProjectIds": value["unknownProjectIds"], "warnings": value["warnings"]}, [] if value["alreadyRecorded"] else [value["path"]]


def _fork(c, proposal):
    if not isinstance(proposal, dict) or set(proposal) != {"record", "expectedSha256"}: raise ValueError("Invalid identity fork plan")
    with _identity_guard(c.records) as folder:
        current = identity_summary(c.records); record = _identity_record(proposal["record"])
        ancestors = identity_lineage(c.records, 64)
        if len(ancestors["records"]) >= 64 or record["projectId"] in ancestors["projectIds"]: raise ValueError("Fork identity conflicts with retained ancestry or exceeds its bound")
        raw = _read_fd(folder, "PROJECT.systemx-id", MAX_IDENTITY_BYTES)
        if raw is None or hashlib.sha256(raw).hexdigest() != proposal["expectedSha256"] or current["sha256"] != proposal["expectedSha256"]:
            raise control.ConflictError("Public identity changed before the fork")
        if record["parentProjectId"] != current["projectId"] or record["parentSha256"] != current["sha256"]:
            raise ValueError("Fork provenance differs from the reviewed identity")
        relative = "SYS_ID/history/" + current["sha256"] + ".systemx-id"
        control._guard(c.records, "SYS_ID/history", missing=True)
        _live_directory(c.records, "SYS_ID", folder)
        try: os.mkdir("history", mode=0o755, dir_fd=folder)
        except FileExistsError: pass
        history = os.open("history", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=folder)
        try:
            _live_directory(c.records, "SYS_ID", folder)
            _live_directory(c.records, "SYS_ID/history", history)
            prior = _read_fd(history, current["sha256"] + ".systemx-id", MAX_IDENTITY_BYTES)
            if prior is None: _commit_fd(history, current["sha256"] + ".systemx-id", raw)
            elif prior != raw: raise control.ConflictError("Identity history conflicts; preserve it for review")
        finally: os.close(history)
        _live_directory(c.records, "SYS_ID", folder)
        latest = _read_fd(folder, "PROJECT.systemx-id", MAX_IDENTITY_BYTES)
        if latest != raw: raise control.ConflictError("Identity changed before fork publication")
        _commit_fd(folder, "PROJECT.systemx-id", _pretty(record, sorted_keys=True), replace=True)
        try:
            result = identity_summary(c.records)
            if result["record"] != record: raise ValueError("Published fork differs during readback")
        except (OSError, ValueError) as exc:
            raise ValueError("Fork was published but readback is uncertain; inspect retained history") from exc
        return {**result, "previousProjectId": current["projectId"], "retainedHistory": relative}


def _apply_event(c, record, expected_event_revision, *, identity_folder=None):
    if identity_folder is None:
        with _identity_guard(c.records) as anchored_identity:
            return _apply_event(c, record, expected_event_revision, identity_folder=anchored_identity)
    validate_event(record)
    identity = identity_summary(c.records); lineage = identity_lineage(c.records, 64)
    if identity["projectId"] != record["projectId"]: raise control.ConflictError("Project identity changed before activity apply")
    relative = event_path(record); parts = control._relative(relative); selected_date = record["sessionDate"] or record["occurredAt"][:10]
    existing = control._bytes(c.records, relative, optional=True)
    if existing is not None:
        if validate_event(control._json(existing)) != record: raise control.ConflictError("Existing event ID retains different facts")
        review = _event_read(c.records, "event-log.validate", {"date": selected_date})
        return {"created": False, "reused": True, "path": relative, "record": record, "needsReview": review["needsReview"], "issues": review["issues"], "unknownProjectIds": review["unknownProjectIds"],
            "warnings": ["Event is retained unchanged, but its date bucket requires conflict review"] if review["needsReview"] else []}
    if event_revision(c.records, selected_date) != expected_event_revision: raise control.ConflictError("Selected event bucket changed after preview")
    value = prepare_event(c.records, record["kind"], {key: record[key] for key in EVENT_PAYLOAD})
    if value["record"] != record or value["expectedRevision"] != expected_event_revision: raise control.ConflictError("Activity candidate changed before apply")
    before = {row["path"]: row["fileSha256"] for row in _bucket(c.records, selected_date)}
    info = c.records.lstat(); bucket = _bucket_identity(c.records, selected_date)
    with _anchored_directory(c.records, parts[:-1], expected_root=[info.st_dev, info.st_ino], expected_leaf=bucket, leaf_absent=bucket is None) as folder:
        _live_directory(c.records, "/".join(parts[:-1]), folder)
        if before != {row["path"]: row["fileSha256"] for row in _bucket(c.records, selected_date)} or identity_summary(c.records)["sha256"] != identity["sha256"] or identity_lineage(c.records, 64) != lineage:
            raise control.ConflictError("Event source or identity changed before publication")
        _live_directory(c.records, "/".join(parts[:-1]), folder)
        _live_directory(c.records, "SYS_ID", identity_folder)
        _commit_fd(folder, parts[-1], _pretty(record), mode=0o600)
        try:
            if control._bytes(c.records, relative) != _pretty(record): raise ValueError("Published activity differs during readback")
            review = _event_read(c.records, "event-log.validate", {"date": selected_date})
        except (OSError, ValueError) as exc:
            raise ValueError("Activity was published but readback is uncertain; inspect before retrying") from exc
        return {"created": True, "reused": False, "path": relative, "record": record, "needsReview": review["needsReview"],
            "issues": review["issues"], "unknownProjectIds": review["unknownProjectIds"],
            "warnings": ["Activity was retained, but the selected date bucket needs conflict review"] if review["needsReview"] else []}


class ProjectRecordService:
    def __init__(self, controller, state_dir, *, allow_writes=None):
        if allow_writes is not None and type(allow_writes) is not bool: raise ValueError("allow_writes must be boolean")
        self.controller = controller; self.state_dir = Path(state_dir).expanduser().absolute()
        self.allow_writes = bool(controller and controller.allow_writes and allow_writes is not False)
        self._previews = {}; self._lock = threading.RLock()

    def _scope(self):
        c = self.controller
        return None if c is None else {"projectRoot": str(c.target), "recordsPath": str(c.records), "kind": "project" if c.project else "root", "name": c.project or ".SYSTEMX"}

    def catalog(self):
        return {"scope": self._scope(), "writable": self.allow_writes,
            "actions": [{"id": key, "family": row[0], "label": row[1], "fields": copy.deepcopy(list(row[2])), "mode": mode,
                "cli": "Portable project record control", "notice": NOTICE} for entries, mode in ((READS, "read"), (MUTATIONS, "preview")) for key, row in entries.items()],
            "families": [{"id": "identity", "label": "Public project identity", "mode": "native"}, {"id": "event-log", "label": "Explicit clock and daily notes", "mode": "native"}]}

    def _call(self, mode, action, payload, *, proposal=None, revision=None, remaining=None):
        c = self.controller
        if c is None: raise ValueError("Select one explicit project before reading or changing project records")
        c._identity()
        request = {"mode": mode, "action": action, "payload": payload, "proposal": proposal, "revision": revision,
            "target": str(c.target), "project": c.project, "remainingSeconds": remaining, "sentAt": time.time()}
        raw = json.dumps(request, ensure_ascii=False, allow_nan=False).encode("utf-8")
        if len(raw) > MAX_INPUT: raise ValueError("Project-record request exceeds its bound")
        with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
            try:
                run = subprocess.run([sys.executable, "-I", "-B", str(Path(__file__).resolve()), "--worker"], input=raw,
                    stdout=output, stderr=errors, shell=False, timeout=35, cwd=Path(__file__).resolve().parent)
            except (OSError, subprocess.TimeoutExpired) as exc:
                if mode == "apply": return {"applied": None, "complete": False, "partial": True, "warnings": ["Apply response is uncertain; inspect fixed project records before retrying: " + type(exc).__name__]}
                raise ValueError("Project-record observation did not finish") from exc
            output.seek(0); errors.seek(0); reply = output.read(MAX_OUTPUT + 1); failure = errors.read(MAX_OUTPUT + 1)
        if run.returncode == 3: raise control.ConflictError("Project records changed or preview expired; refresh and review")
        if run.returncode or len(reply) > MAX_OUTPUT or len(failure) > MAX_OUTPUT:
            if mode == "apply": return {"applied": None, "complete": False, "partial": True, "warnings": ["Apply did not return a confirmed receipt; inspect records before retrying"]}
            raise ValueError("Project-record action refused: " + failure.decode("utf-8", errors="replace")[:1500])
        try:
            result = control._json(reply)
            if not isinstance(result, dict): raise ValueError("Invalid project-record receipt")
            if mode == "apply" and (type(result.get("complete")) is not bool or type(result.get("partial")) is not bool or result.get("applied") is not None and type(result["applied"]) is not bool):
                raise ValueError("Invalid apply receipt")
        except ValueError:
            if mode == "apply": return {"applied": None, "complete": False, "partial": True, "warnings": ["Apply response is unreadable; inspect records before retrying"]}
            raise
        return result

    def inspect(self, action, payload=None):
        if action not in READS: raise ValueError("Unknown project-record inspection")
        value = self._call("inspect", action, _payload(action, {} if payload is None else payload))["result"]
        if action == "identity.status" and value["initialized"]:
            value["workspaceIdentity"] = workspace_identity(value["projectId"], self.controller.records, self.state_dir)
        return {"action": action, "scope": self._scope(), "observedAt": _now(), "runtimeVersion": VERSION,
            "result": value, "executedProvider": False, "formatSource": "packaged-portable-v1"}

    def preview(self, operation, payload):
        with self._lock:
            if operation not in MUTATIONS: raise ValueError("Unknown project-record mutation")
            values = _payload(operation, payload); response = self._call("preview", operation, values)
            now = time.monotonic(); self._previews = {key: row for key, row in self._previews.items() if row["deadline"] > now}
            if len(self._previews) >= 32: raise ValueError("Too many pending project-record previews")
            token = uuid.uuid4().hex
            self._previews[token] = {"operation": operation, "payload": copy.deepcopy(values), "proposal": copy.deepcopy(response["proposal"]), "revision": response["revision"], "deadline": now + PREVIEW_SECONDS}
            return {"operation": operation, "previewId": token, "expectedRevision": response["revision"], "scope": self._scope(),
                "after": {"result": copy.deepcopy(response["proposal"]), "changedPaths": list(response["changedPaths"])},
                "canApply": self.allow_writes and bool(response["changedPaths"]), "summary": NOTICE}

    def apply(self, preview_id, expected_revision):
        with self._lock:
            if not self.allow_writes: raise control.ReadOnlyError("Enable reviewed writes for this selected project")
            if not isinstance(preview_id, str) or not re.fullmatch(r"[0-9a-f]{32}", preview_id): raise control.ConflictError("Invalid project-record preview")
            item = self._previews.pop(preview_id, None)
            if item is None or item["deadline"] <= time.monotonic() or item["revision"] != expected_revision: raise control.ConflictError("Project-record preview expired, was used or differs")
            result = self._call("apply", item["operation"], item["payload"], proposal=item["proposal"], revision=item["revision"], remaining=item["deadline"] - time.monotonic())
            return {**result, "operation": item["operation"], "scope": self._scope(), "executedProvider": False, "accessGranted": False}


def _worker(raw):
    if len(raw) > MAX_INPUT: raise ValueError("Project-record worker input exceeds its bound")
    request = control._json(raw)
    if not isinstance(request, dict) or set(request) != {"mode", "action", "payload", "proposal", "revision", "target", "project", "remainingSeconds", "sentAt"}:
        raise ValueError("Invalid fixed project-record worker request")
    mode, action = request["mode"], request["action"]
    if mode not in ("inspect", "preview", "apply") or not isinstance(action, str) or action not in (READS if mode == "inspect" else MUTATIONS): raise ValueError("Unknown fixed project-record worker mode")
    payload = _payload(action, request["payload"])
    if not isinstance(request["target"], str) or not Path(request["target"]).is_absolute(): raise ValueError("Project-record target must be absolute")
    c = control.Controller(request["target"], project=request["project"], allow_writes=mode == "apply")
    if mode == "inspect":
        if action.startswith("identity."):
            value = identity_summary(c.records)
            if action == "identity.validate": value = {"valid": True, **value, "ancestry": identity_lineage(c.records, 64)}
        else: value = _event_read(c.records, action, payload)
        return {"result": value}
    if mode == "preview":
        proposal, paths = _proposal(c, action, payload); revision = _revision(c, action, proposal)
        return {"proposal": proposal, "revision": revision, "changedPaths": paths}
    if not c.allow_writes: raise control.ReadOnlyError("Guarded project-record writes are unsupported on this platform")
    sent, remaining = request["sentAt"], request["remainingSeconds"]
    if type(sent) not in (int, float) or type(remaining) not in (int, float) or not math.isfinite(sent) or not math.isfinite(remaining) or not 0 <= time.time() - sent < remaining <= PREVIEW_SECONDS:
        raise control.ConflictError("Project-record preview expired before apply")
    if not isinstance(request["revision"], str) or not SHA.fullmatch(request["revision"]): raise ValueError("Invalid reviewed project-record revision")
    proposal = request["proposal"]
    with c.memory.coordination_lock(c.records):
        c._identity()
        if _revision(c, action, proposal) != request["revision"] or not 0 <= time.time() - sent < remaining:
            raise control.ConflictError("Selected project records changed before their canonical lock")
        try:
            if action == "identity.init":
                if not isinstance(proposal, dict) or set(proposal) != {"identityPlan"}: raise ValueError("Invalid identity proposal")
                result = apply_identity_plan(c, proposal["identityPlan"], already_locked=True); changed = result["created"]
            elif action == "identity.fork": result = _fork(c, proposal); changed = True
            else:
                if not isinstance(proposal, dict) or set(proposal) != {"record", "expectedEventRevision", "needsReview", "unknownProjectIds", "warnings"}: raise ValueError("Invalid activity proposal")
                record = validate_event(proposal["record"])
                for key, value in payload.items():
                    if record[key] != value: raise ValueError("Activity differs from its reviewed payload")
                result = _apply_event(c, record, proposal["expectedEventRevision"]); changed = result["created"]
        except control.ConflictError: raise
        except (OSError, ValueError) as exc:
            return {"applied": None, "complete": False, "partial": True, "warnings": ["Project-record write needs readback before retrying: " + type(exc).__name__]}
    return {"applied": bool(changed), "complete": True, "partial": False, "warnings": list(result.get("warnings", [])), "result": result, "limit": NOTICE}


if __name__ == "__main__":
    if sys.argv[1:] != ["--worker"]: sys.exit("No arbitrary command interface is exposed")
    try: print(json.dumps(_worker(sys.stdin.buffer.read(MAX_INPUT + 1)), ensure_ascii=False, allow_nan=False))
    except control.ConflictError as exc:
        print("Project-record conflict: " + str(exc), file=sys.stderr); sys.exit(3)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print("Project-record action refused: " + str(exc), file=sys.stderr); sys.exit(2)
