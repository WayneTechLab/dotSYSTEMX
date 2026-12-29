"""Explicit human/agent activity records; no presence monitor or job runner.

One immutable JSON event is stored per .systemx-event file. Session-linked
events share the opening UTC date bucket, allowing bounded closure checks
without a mutable journal index or a whole-project scan. SHA-256 is an
integrity fingerprint, not a signature or a tamper-proof audit guarantee.
"""
from datetime import date, datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat

import project_memory as memory

COMMANDS = {"event-log"}
REQUIRED = ("scripts/human_events.py", "tests/test_human_events.py", "EVENT_LOG/README.md", "EVENT_LOG/schema.json")
KINDS = ("clock-in", "clock-out", "daily-note")
ACTORS = ("human", "agent", "bot", "dot", "subagent", "automation", "system")
FIELDS = {"schemaVersion", "projectId", "eventId", "kind", "sessionId", "sessionDate", "occurredAt", "recordedAt",
          "actorKind", "actorLabel", "note", "statedTimezone", "statedDate", "parent", "sha256"}
PAYLOAD = {"actorKind", "actorLabel", "note", "eventId", "sessionId", "sessionDate", "occurredAt", "recordedAt",
           "statedTimezone", "statedDate", "parent"}
MAX_FILE = 64 * 1024
MAX_BUCKET_BYTES = 16 * 1024 * 1024
MAX_EVENTS = 1024
LIMIT = ("Explicit self-reported activity only. Actor labels do not authenticate a person, agent or bot. "
         "No presence, attendance, payroll, scheduler, signature, cloud sync or Git publication is established.")


class ConflictError(ValueError):
    """A reviewed source or immutable event identity no longer matches."""


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")


def fingerprint(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def event_hash(value):
    return fingerprint({key: item for key, item in value.items() if key != "sha256"})


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")


def _text(value, label, maximum, empty=False):
    if not isinstance(value, str) or "\x00" in value or len(value) > maximum or (not empty and not value.strip()):
        raise ValueError(label + " must be bounded non-secret text")
    value.encode("utf-8")
    return value


def _id(value, label):
    if not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{48}", value):
        raise ValueError(label + " must be exactly 48 lowercase hexadecimal characters")
    return value


def _sha(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{64}", value):
        raise ValueError("Use an exact SHA-256 fingerprint")
    return value


def _date(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("Select one explicit UTC date in YYYY-MM-DD form")
    date.fromisoformat(value)
    return value


def _utc(value):
    return memory.timestamp(value).astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _root(value):
    root = Path(value).absolute()
    if root.name not in (".SYSTEMX", ".SYSTEMXP"):
        raise ValueError("Choose the selected exact-case .SYSTEMX or .SYSTEMXP record directory")
    info = root.lstat()
    if (not stat.S_ISDIR(info.st_mode) or root.is_symlink() or getattr(info, "st_reparse_tag", 0)):
        raise ValueError("Event records require a real selected scope directory")
    return root


def _identity(root):
    import project_identity
    value = project_identity.read(root)
    if not isinstance(value, dict):
        raise ValueError("Project identity reader returned malformed metadata")
    if value.get("projectId") is not None:
        _id(value["projectId"], "Project ID")
    lineage = project_identity.lineage(root, max_records=64)
    if (lineage["projectId"] != value.get("projectId") or
            (lineage["records"] and lineage["records"][0]["sha256"] != value.get("sha256"))):
        raise ConflictError("Project identity changed while its retained provenance was inspected")
    return {**value, "projectIds": lineage["projectIds"], "lineageRecords": lineage["records"]}


def _identity_guard(root):
    # The standalone identity engine is part of this same reviewed core
    # distribution. Share its flock so even a direct identity.fork caller
    # cannot replace the current identity between this CAS and publication.
    import project_identity
    return project_identity.identity._guard(root)


def _relative(value):
    if not isinstance(value, str) or "\\" in value or ":" in value or "\x00" in value:
        raise ValueError("Event path must remain in its selected log bucket")
    parts = value.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise ValueError("Event path must remain in its selected log bucket")
    return parts


def _case(directory, name):
    matches = [entry for entry in os.listdir(directory) if entry.casefold() == name.casefold()]
    if matches and matches != [name]:
        raise ValueError("Exact-case event path conflict")


def _signature(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_nlink


def _read(root, relative, optional=False):
    """Bounded anchored read rejects links, hard links and special files."""
    root = _root(root)
    parts = _relative(relative)
    if os.name != "posix" or not hasattr(os, "O_NOFOLLOW") or os.open not in os.supports_dir_fd:
        # Portable inspection remains possible with identity checks before and
        # after a bounded read. Guarded creation is separately POSIX-only.
        path = root
        for part in parts:
            if not path.exists():
                if optional:
                    return None
                raise ValueError("Required event path is absent")
            names = [p.name for p in path.iterdir() if p.name.casefold() == part.casefold()]
            if names and names != [part]:
                raise ValueError("Exact-case event path conflict")
            path = path / part
            if path.is_symlink() or (path.exists() and getattr(path.lstat(), "st_reparse_tag", 0)):
                raise ValueError("Linked event files are unsupported")
        if not path.exists() and optional:
            return None
        before = path.lstat()
        if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size > MAX_FILE:
            raise ValueError("Event must be one regular file of at most 64 KiB")
        with path.open("rb") as stream:
            raw = stream.read(MAX_FILE + 1)
        if len(raw) > MAX_FILE or _signature(before) != _signature(path.lstat()):
            raise ConflictError("Event changed during its bounded read")
        return raw
    handles = []
    try:
        directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        handles.append(directory)
        if _signature(os.fstat(directory))[:2] != _signature(root.lstat())[:2]:
            raise ConflictError("Selected event scope changed")
        for part in parts[:-1]:
            _case(directory, part)
            try:
                directory = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
            except FileNotFoundError:
                if optional:
                    return None
                raise ValueError("Required event path is absent")
            handles.append(directory)
        _case(directory, parts[-1])
        try:
            leaf = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0), dir_fd=directory)
        except FileNotFoundError:
            if optional:
                return None
            raise ValueError("Required event file is absent")
        handles.append(leaf)
        before = os.fstat(leaf)
        if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size > MAX_FILE:
            raise ValueError("Event must be one regular unlinked file of at most 64 KiB")
        with os.fdopen(leaf, "rb", closefd=False) as stream:
            raw = stream.read(MAX_FILE + 1)
        after = os.fstat(leaf)
        current = os.stat(parts[-1], dir_fd=directory, follow_symlinks=False)
        if len(raw) > MAX_FILE or _signature(before) != _signature(after) or _signature(after) != _signature(current):
            raise ConflictError("Event changed during its bounded read")
        return raw
    finally:
        for handle in reversed(handles):
            os.close(handle)


def _json(raw):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate event JSON field")
            result[key] = value
        return result
    def invalid(_):
        raise ValueError("Non-finite event JSON value")
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=invalid)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("Event is malformed or has an unresolved merge conflict; preserve it for review") from exc


def validate_record(record):
    if not isinstance(record, dict) or set(record) != FIELDS or type(record["schemaVersion"]) is not int or record["schemaVersion"] != 1:
        raise ValueError("Event schema has missing or unknown fields")
    for key in ("projectId", "eventId"):
        _id(record[key], key)
    if record["kind"] not in KINDS or record["actorKind"] not in ACTORS:
        raise ValueError("Unknown event or actor kind")
    _text(record["actorLabel"], "Actor label", 200)
    _text(record["note"], "Human note", 8000, empty=record["kind"] != "daily-note")
    _text(record["statedTimezone"], "Stated timezone", 100, empty=True)
    if record["statedDate"] != "":
        _date(record["statedDate"])
    for key in ("occurredAt", "recordedAt"):
        if _utc(record[key]) != record[key] or not record[key].endswith("Z"):
            raise ValueError("Stored event times must use normalized UTC with Z")
    parent = record["parent"]
    if parent is not None:
        if not isinstance(parent, dict) or set(parent) != {"eventId", "sha256", "sessionDate"}:
            raise ValueError("Event parent must retain an exact opening event reference")
        _id(parent["eventId"], "Parent event ID"); _sha(parent["sha256"]); _date(parent["sessionDate"])
    if record["kind"] == "clock-in":
        _id(record["sessionId"], "Session ID")
        if parent is not None or record["sessionDate"] != record["occurredAt"][:10]:
            raise ValueError("Clock-in must open its own UTC date bucket without a parent")
    elif parent is None:
        if record["kind"] != "daily-note" or record["sessionId"] is not None or record["sessionDate"] is not None:
            raise ValueError("Only a detached daily note can omit a session and parent")
    else:
        _id(record["sessionId"], "Session ID")
        if record["sessionDate"] != parent["sessionDate"]:
            raise ValueError("Session-linked events must retain the opening UTC date bucket")
    _sha(record["sha256"])
    if event_hash(record) != record["sha256"]:
        raise ValueError("Event content differs from its SHA-256 fingerprint; preserve it for review")
    if len(encoded(record)) > MAX_FILE:
        raise ValueError("Event exceeds the 64 KiB record bound")
    return record


def record_path(record):
    validate_record(record)
    bucket = record["sessionDate"] or record["occurredAt"][:10]
    return "EVENT_LOG/" + _date(bucket).replace("-", "/") + "/" + record["eventId"] + ".systemx-event"


def _bucket(root, selected_date):
    root = _root(root)
    selected_date = _date(selected_date)
    relative = "EVENT_LOG/" + selected_date.replace("-", "/")
    folder = root
    for part in relative.split("/"):
        if not folder.exists():
            return []
        names = [p.name for p in folder.iterdir() if p.name.casefold() == part.casefold()]
        if names and names != [part]:
            raise ValueError("Exact-case event bucket conflict")
        folder = folder / part
        if folder.is_symlink() or (folder.exists() and getattr(folder.lstat(), "st_reparse_tag", 0)):
            raise ValueError("Event buckets cannot traverse links")
    if not folder.exists():
        return []
    if not folder.is_dir():
        raise ValueError("Event bucket is not a directory")
    rows, total, count = [], 0, 0
    for path in folder.iterdir():
        count += 1
        if count > MAX_EVENTS + 32:
            raise ValueError("Event date bucket exceeds the bounded listing limit")
        if path.name.startswith(".") and path.name.endswith(".tmp"):
            continue  # An interrupted exclusive write is retained for manual recovery.
        if not re.fullmatch(r"[a-f0-9]{48}\.systemx-event", path.name):
            raise ValueError("Unexpected event bucket entry; retain it for manual review")
        raw = _read(root, relative + "/" + path.name)
        total += len(raw)
        if len(rows) >= MAX_EVENTS or total > MAX_BUCKET_BYTES:
            raise ValueError("Selected event bucket exceeds 1024 records or 16 MiB")
        record = validate_record(_json(raw))
        if record_path(record) != relative + "/" + path.name:
            raise ValueError("Event is stored outside its declared immutable date/ID path")
        rows.append({"path": relative + "/" + path.name, "record": record,
                     "fileSha256": hashlib.sha256(raw).hexdigest()})
    rows.sort(key=lambda row: (memory.timestamp(row["record"]["occurredAt"]), row["record"]["eventId"]))
    return rows


def _bucket_identity(root, selected_date):
    root = _root(root)
    folder = root
    for part in ("EVENT_LOG/" + _date(selected_date).replace("-", "/")).split("/"):
        if not folder.exists():
            return None
        names = [p.name for p in folder.iterdir() if p.name.casefold() == part.casefold()]
        if names and names != [part]:
            raise ValueError("Exact-case event bucket conflict")
        folder /= part
        if folder.is_symlink() or (folder.exists() and getattr(folder.lstat(), "st_reparse_tag", 0)):
            raise ValueError("Event buckets cannot traverse links")
    try:
        info = folder.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISDIR(info.st_mode):
        raise ValueError("Event bucket is not a real directory")
    return [info.st_dev, info.st_ino]


def _session(rows, session_id):
    _id(session_id, "Session ID")
    selected = [row for row in rows if row["record"]["sessionId"] == session_id]
    starts = [row for row in selected if row["record"]["kind"] == "clock-in"]
    ends = [row for row in selected if row["record"]["kind"] == "clock-out"]
    issues = []
    if len(starts) != 1:
        issues.append("Session must have exactly one opening event")
    if len(ends) > 1:
        issues.append("Multiple immutable closures exist; reconcile the competing device claims manually")
    if len(starts) == 1:
        opening = starts[0]["record"]
        parent = {"eventId": opening["eventId"], "sha256": opening["sha256"], "sessionDate": opening["sessionDate"]}
        for row in selected:
            record = row["record"]
            if record["kind"] != "clock-in":
                if record["parent"] != parent or record["projectId"] != opening["projectId"]:
                    issues.append("A session event references a different opening or project")
                if memory.timestamp(record["occurredAt"]) < memory.timestamp(opening["occurredAt"]):
                    issues.append("A session event precedes its opening time")
    return {"state": "conflict" if issues else "closed" if ends else "open", "issues": list(dict.fromkeys(issues)),
            "opening": starts[0] if len(starts) == 1 else None, "closures": ends, "events": selected}


def source_revision(root, selected_date):
    root = _root(root)
    identity = _identity(root)
    rows = _bucket(root, selected_date)
    info = root.lstat()
    return fingerprint({"scope": [info.st_dev, info.st_ino], "projectId": identity.get("projectId"),
                        "identitySha256": identity.get("sha256"), "date": selected_date,
                        "bucketIdentity": _bucket_identity(root, selected_date),
                        "lineage": identity.get("lineageRecords", []),
                        "files": {row["path"]: row["fileSha256"] for row in rows}})


def prepare(root, kind, payload):
    root = _root(root)
    if kind not in KINDS or not isinstance(payload, dict) or set(payload) - PAYLOAD:
        raise ValueError("Use a typed clock-in, clock-out or daily-note payload")
    identity = _identity(root)
    project_id = identity.get("projectId")
    if not identity.get("initialized") or project_id is None:
        raise ValueError("Initialize this selected project's identity before recording activity")
    _id(project_id, "Project ID")
    now = memory.now()
    occurred = _utc(payload.get("occurredAt") or now)
    recorded = _utc(payload.get("recordedAt") or now)
    event_id = _id(payload["eventId"], "Event ID") if payload.get("eventId") else secrets.token_hex(24)
    session_id, session_date, parent = payload.get("sessionId"), payload.get("sessionDate"), payload.get("parent")
    if kind == "clock-in":
        session_id = _id(session_id, "Session ID") if session_id else secrets.token_hex(24)
        if session_date is not None and session_date != occurred[:10]:
            raise ValueError("Clock-in sessionDate must match its occurredAt UTC date")
        session_date = occurred[:10]
        if parent is not None:
            raise ValueError("Clock-in cannot have an opening parent")
    elif kind == "clock-out" or session_id is not None or session_date is not None or parent is not None:
        _id(session_id, "Session ID"); _date(session_date)
    else:
        session_id = session_date = parent = None
    bucket_date = session_date or occurred[:10]
    revision = source_revision(root, bucket_date)
    rows = _bucket(root, bucket_date)
    existing = next((row["record"] for row in rows if row["record"]["eventId"] == event_id), None)
    if existing is not None:
        if "recordedAt" not in payload:
            recorded = existing["recordedAt"]
        if "occurredAt" not in payload:
            occurred = existing["occurredAt"]
        if kind == "clock-in" and "sessionId" not in payload:
            session_id = existing["sessionId"]
    if kind == "clock-out" or (kind == "daily-note" and session_id is not None):
        status = _session(rows, session_id)
        if status["opening"] is None or status["state"] == "conflict":
            raise ValueError("Opening session is missing or conflicting; preserve the records for manual review")
        opening = status["opening"]["record"]
        if opening["projectId"] != project_id:
            raise ValueError("An inherited or other-project session cannot be changed under this project's identity")
        expected_parent = {"eventId": opening["eventId"], "sha256": opening["sha256"], "sessionDate": opening["sessionDate"]}
        if parent is not None and parent != expected_parent:
            raise ConflictError("Opening event reference changed")
        parent = expected_parent
        if memory.timestamp(occurred) < memory.timestamp(opening["occurredAt"]):
            raise ValueError("Session activity cannot precede its clock-in")
        if kind == "clock-out" and status["closures"] and existing is None:
            raise ValueError("This session already has a closure; retain it and add a daily follow-up note")
    if kind == "clock-in":
        other = [row for row in rows if row["record"]["sessionId"] == session_id and row["record"]["eventId"] != event_id]
        if other:
            raise ValueError("Session ID already has activity; use its existing opening or a new session ID")
    record = {"schemaVersion": 1, "projectId": project_id, "eventId": event_id, "kind": kind,
              "sessionId": session_id, "sessionDate": session_date, "occurredAt": occurred, "recordedAt": recorded,
              "actorKind": payload.get("actorKind", "human"), "actorLabel": payload.get("actorLabel"),
              "note": payload.get("note", ""), "statedTimezone": payload.get("statedTimezone", ""),
              "statedDate": payload.get("statedDate", ""), "parent": parent}
    record["sha256"] = event_hash(record)
    validate_record(record)
    if existing is not None and existing != record:
        raise ConflictError("Event ID already retains different facts; no file was overwritten")
    if source_revision(root, bucket_date) != revision:
        raise ConflictError("Identity or event bucket changed while preparing the activity")
    unknown = sorted({row["record"]["projectId"] for row in rows
                      if row["record"]["projectId"] not in identity.get("projectIds", [project_id])})
    return {"action": kind, "record": record, "path": record_path(record), "expectedRevision": revision,
            "normalizedPayload": {key: record[key] for key in PAYLOAD}, "created": False,
            "alreadyRecorded": existing is not None, "applied": False,
            "needsReview": bool(unknown), "unknownProjectIds": unknown,
            "warnings": ["Unrelated project identities occur in this date bucket; retain them for manual review"] if unknown else [],
            "limit": LIMIT}


def _create(root, relative, raw, *, expected_root, expected_bucket):
    if (os.name != "posix" or not hasattr(os, "O_NOFOLLOW") or os.open not in os.supports_dir_fd
            or os.mkdir not in os.supports_dir_fd or os.link not in os.supports_dir_fd):
        raise ValueError("Event creation needs POSIX anchored no-follow operations; read-only views remain available")
    root = _root(root)
    parts, handles = _relative(relative), []
    temporary = None
    temporary_identity = None
    temporary_fd = None
    try:
        directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        handles.append(directory)
        info = os.fstat(directory)
        if [info.st_dev, info.st_ino] != expected_root:
            raise ConflictError("Selected event root was replaced after preview")
        for index, part in enumerate(parts[:-1]):
            _case(directory, part)
            created = False
            try:
                os.mkdir(part, 0o755, dir_fd=directory)
                created = True
            except FileExistsError:
                pass
            directory = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
            handles.append(directory)
            if index == len(parts) - 2:
                info = os.fstat(directory)
                if ((expected_bucket is None and not created) or
                        (expected_bucket is not None and [info.st_dev, info.st_ino] != expected_bucket)):
                    raise ConflictError("Selected event date bucket was replaced or created by another writer")
        _case(directory, parts[-1])
        temporary = "." + secrets.token_hex(24) + ".tmp"
        temporary_fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=directory)
        info = os.fstat(temporary_fd)
        temporary_identity = (info.st_dev, info.st_ino)
        # Keep this descriptor alive through publication and cleanup, so the
        # captured inode cannot be reused for a foreign replacement meanwhile.
        with os.fdopen(temporary_fd, "wb", closefd=False) as stream:
            stream.write(raw); stream.flush(); os.fsync(stream.fileno())
        # link() publishes complete bytes exclusively and cannot replace a
        # competing event. Verify ownership on both sides of publication;
        # a replaced temporary name is someone else's data, never cleanup.
        current = os.stat(temporary, dir_fd=directory, follow_symlinks=False)
        if (not stat.S_ISREG(current.st_mode) or current.st_nlink != 1 or
                (current.st_dev, current.st_ino) != temporary_identity):
            raise ConflictError("Event temporary ownership changed before publication; preserve it for review")
        os.link(temporary, parts[-1], src_dir_fd=directory, dst_dir_fd=directory, follow_symlinks=False)
        published = os.stat(parts[-1], dir_fd=directory, follow_symlinks=False)
        if not stat.S_ISREG(published.st_mode) or (published.st_dev, published.st_ino) != temporary_identity:
            raise ConflictError("Event publication ownership is uncertain; preserve the source and destination for review")
        current = os.stat(temporary, dir_fd=directory, follow_symlinks=False)
        if not stat.S_ISREG(current.st_mode) or (current.st_dev, current.st_ino) != temporary_identity:
            raise ConflictError("Event temporary ownership changed after publication; preserve it for review")
        os.unlink(temporary, dir_fd=directory); temporary = None
        os.fsync(directory)
    finally:
        try:
            if temporary is not None and handles:
                try:
                    current = os.stat(temporary, dir_fd=handles[-1], follow_symlinks=False)
                    if stat.S_ISREG(current.st_mode) and (current.st_dev, current.st_ino) == temporary_identity:
                        os.unlink(temporary, dir_fd=handles[-1])
                except FileNotFoundError:
                    pass
        finally:
            if temporary_fd is not None:
                os.close(temporary_fd)
            for handle in reversed(handles):
                os.close(handle)


def apply(root, record, expected_revision):
    root = _root(root)
    validate_record(record); _sha(expected_revision)
    path = record_path(record)
    selected_date = record["sessionDate"] or record["occurredAt"][:10]
    with memory.coordination_lock(root), _identity_guard(root):
        info = root.lstat()
        root_identity = [info.st_dev, info.st_ino]
        bucket_identity = _bucket_identity(root, selected_date)
        identity = _identity(root)
        if identity.get("projectId") != record["projectId"] or not identity.get("initialized"):
            raise ConflictError("Selected project identity changed before activity apply")
        existing = _read(root, path, optional=True)
        if existing is not None:
            if validate_record(_json(existing)) != record:
                raise ConflictError("Existing event ID has different facts; its bytes were preserved")
            review = validate(root, selected_date)
            return {"applied": False, "created": False, "reused": True, "path": path, "record": record,
                    "needsReview": review["needsReview"], "issues": review["issues"],
                    "warnings": ["Event is retained unchanged, but its date bucket requires conflict review"] if review["needsReview"] else [],
                    "limit": LIMIT}
        if source_revision(root, selected_date) != expected_revision:
            raise ConflictError("Identity or selected event bucket changed after preview")
        # Re-run all session/parent/closure checks under the real canonical lock.
        candidate = prepare(root, record["kind"], {key: record[key] for key in PAYLOAD})
        if candidate["record"] != record or candidate["expectedRevision"] != expected_revision:
            raise ConflictError("Reviewed activity candidate changed before apply")
        try:
            _create(root, path, encoded(record), expected_root=root_identity, expected_bucket=bucket_identity)
        except FileExistsError as exc:
            raise ConflictError("A concurrent event creator won; preserve and inspect its record") from exc
        if validate_record(_json(_read(root, path))) != record:
            raise ConflictError("Created event failed its readback; retain it for recovery")
        review = validate(root, selected_date)
    return {"applied": True, "created": True, "reused": False, "path": path, "record": record,
            "needsReview": review["needsReview"], "issues": review["issues"],
            "warnings": ["Stored event is confirmed, but its date bucket requires conflict review"] if review["needsReview"] else [],
            "limit": LIMIT}


def list_events(root, selected_date, limit=25, offset=0):
    if type(limit) is not int or not 1 <= limit <= 100 or type(offset) is not int or not 0 <= offset <= MAX_EVENTS:
        raise ValueError("Use limit 1..100 and offset 0..1024")
    identity = _identity(root)
    rows = _bucket(root, selected_date)
    project_id = identity.get("projectId")
    other = sorted({row["record"]["projectId"] for row in rows if row["record"]["projectId"] != project_id})
    known = set(identity.get("projectIds", [project_id] if project_id else []))
    unknown = [value for value in other if value not in known]
    historical = [value for value in other if value in known]
    events = [{"path": row["path"], "record": row["record"], "identityMatch": row["record"]["projectId"] == project_id,
               "classification": "current" if row["record"]["projectId"] == project_id else
                                 "historical" if row["record"]["projectId"] in known else "unknown"}
              for row in rows[offset:offset + limit]]
    return {"date": selected_date, "projectId": project_id, "currentProjectId": project_id, "events": events,
            "total": len(rows), "limit": limit, "offset": offset,
            "nextOffset": offset + limit if len(rows) > offset + limit else None,
            "otherProjectIds": other, "historicalProjectIds": historical, "unknownProjectIds": unknown,
            "needsReview": bool(unknown),
            "warnings": ["Unrelated project identities occur in this date bucket; retain them for manual review"] if unknown else [],
            "limitNotice": LIMIT}


def session_status(root, selected_date, session_id):
    identity = _identity(root)
    value = _session(_bucket(root, selected_date), session_id)
    opening = value["opening"]["record"] if value["opening"] else None
    project_id = opening["projectId"] if opening else None
    known = set(identity.get("projectIds", [identity.get("projectId")]))
    historical = project_id is not None and project_id != identity.get("projectId") and project_id in known
    unknown = project_id is not None and project_id not in known
    if unknown:
        value["state"] = "conflict"
        value["issues"].append("Session belongs to an unrelated project identity; retain it for manual review")
    return {"date": selected_date, "sessionId": session_id, **value, "projectId": project_id,
            "currentProjectId": identity.get("projectId"), "historical": historical, "unknownProject": unknown,
            "canClockOut": value["state"] == "open" and project_id == identity.get("projectId") and bool(identity.get("initialized")),
            "needsReview": value["state"] == "conflict", "limit": LIMIT}


def validate(root, selected_date):
    rows = _bucket(root, selected_date)
    identity = _identity(root)
    sessions = sorted({row["record"]["sessionId"] for row in rows if row["record"]["sessionId"] is not None})
    issues = [{"sessionId": session, "issues": _session(rows, session)["issues"]}
              for session in sessions if _session(rows, session)["issues"]]
    other = sorted({row["record"]["projectId"] for row in rows if row["record"]["projectId"] != identity.get("projectId")})
    known = set(identity.get("projectIds", [identity.get("projectId")]))
    unknown = [value for value in other if value not in known]
    if unknown:
        issues.append({"projectIds": unknown, "issues": ["Events with unrelated project identities require manual review"]})
    return {"valid": not issues, "date": selected_date, "events": len(rows), "sessions": len(sessions),
            "issues": issues, "needsReview": bool(issues), "currentProjectId": identity.get("projectId"),
            "otherProjectIds": other, "historicalProjectIds": [value for value in other if value in known],
            "unknownProjectIds": unknown,
            "warnings": ["Unrelated project identities occur in this date bucket; retain them for manual review"] if unknown else [],
            "hashMeaning": "Canonical SHA-256 integrity fingerprints only; no signature or tamper-proof guarantee", "limit": LIMIT}


def add_cli(subparsers, scope=None):
    scope = scope or (lambda parser: parser)
    parent = subparsers.add_parser("event-log", help="explicit human/agent clock events and daily notes; no presence daemon")
    sub = parent.add_subparsers(dest="event_log_action", required=True)
    for action in KINDS:
        command = scope(sub.add_parser(action, help="preview immutable activity; apply only its exact reviewed candidate"))
        command.add_argument("--actor-label", required=True)
        command.add_argument("--actor-kind", choices=ACTORS, default="human")
        for name in ("note", "event-id", "session-id", "session-date", "occurred-at", "recorded-at", "stated-timezone", "stated-date"):
            command.add_argument("--" + name)
        command.add_argument("--expected-revision")
        command.add_argument("--apply", action="store_true")
    for action in ("list", "status", "validate"):
        command = scope(sub.add_parser(action, help="bounded read of one explicit UTC date bucket"))
        command.add_argument("--date", required=True)
        if action == "list":
            command.add_argument("--limit", type=int, default=25)
            command.add_argument("--offset", type=int, default=0)
        if action == "status":
            command.add_argument("--session-id", required=True)


def dispatch(root, defaults, args):
    action = args.event_log_action
    if action == "list":
        return list_events(root, args.date, args.limit, args.offset)
    if action == "status":
        return session_status(root, args.date, args.session_id)
    if action == "validate":
        return validate(root, args.date)
    flags = {"actor_label": "actorLabel", "actor_kind": "actorKind", "note": "note", "event_id": "eventId",
             "session_id": "sessionId", "session_date": "sessionDate", "occurred_at": "occurredAt", "recorded_at": "recordedAt",
             "stated_timezone": "statedTimezone", "stated_date": "statedDate"}
    payload = {key: getattr(args, flag) for flag, key in flags.items() if getattr(args, flag) is not None}
    proposal = prepare(root, action, payload)
    if not args.apply:
        return proposal
    if not args.expected_revision or not args.event_id or not args.recorded_at or not args.occurred_at:
        raise ValueError("Apply requires the preview's event ID, UTC times and expected revision; retain its normalizedPayload")
    if action == "clock-in" and not args.session_id:
        raise ValueError("Clock-in apply requires the preview's session ID")
    return apply(root, proposal["record"], args.expected_revision)
