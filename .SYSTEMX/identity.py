"""Bounded public project identity records; no account, discovery or sync transport.

This module is intentionally standalone. A verified manager bundle may load
these exact bytes without importing executable code from an adopted project.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat
import threading
import time

RELATIVE = "SYS_ID/PROJECT.systemx-id"
KIND = "systemx.project-identity"
MAX_BYTES = 4096
ID = re.compile(r"[0-9a-f]{48}")
SHA = re.compile(r"[0-9a-f]{64}")
_LOCK = threading.RLock()


def writes_supported():
    return os.name == "posix" and hasattr(os, "O_NOFOLLOW") and os.open in os.supports_dir_fd


def _now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _timestamp(value):
    if not isinstance(value, str) or len(value) > 64:
        raise ValueError("Identity timestamp must be bounded ISO-8601 text")
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError("Identity timestamp must use ISO-8601") from error
    if result.tzinfo is None:
        raise ValueError("Identity timestamp must include its timezone")


def validate_record(value):
    fields = {"schemaVersion", "kind", "projectId", "createdAt", "parentProjectId", "parentSha256"}
    if not isinstance(value, dict) or set(value) != fields:
        raise ValueError("Identity has missing or unknown fields")
    if type(value["schemaVersion"]) is not int or value["schemaVersion"] != 1 or value["kind"] != KIND:
        raise ValueError("Unsupported .systemx-id format")
    if not isinstance(value["projectId"], str) or not ID.fullmatch(value["projectId"]):
        raise ValueError("Project ID must be exactly 48 lowercase hexadecimal characters")
    _timestamp(value["createdAt"])
    parent, fingerprint = value["parentProjectId"], value["parentSha256"]
    if (parent is None) != (fingerprint is None):
        raise ValueError("Fork provenance requires both parent ID and parent SHA-256")
    if parent is not None and (not isinstance(parent, str) or not ID.fullmatch(parent)
            or parent == value["projectId"] or not isinstance(fingerprint, str) or not SHA.fullmatch(fingerprint)):
        raise ValueError("Invalid fork provenance")
    return value


def _decode(raw):
    if len(raw) > MAX_BYTES:
        raise ValueError("Identity exceeds its 4096-byte bound")
    def unique(pairs):
        value = {}
        for key, item in pairs:
            if key in value:
                raise ValueError("Duplicate identity field: " + key)
            value[key] = item
        return value
    def bad(_):
        raise ValueError("Non-finite identity values are unsupported")
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=bad)
    except (UnicodeError, RecursionError) as error:
        raise ValueError("Identity must be bounded UTF-8 JSON") from error
    return validate_record(value)


def _regular(info):
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("Identity records require regular files without links")


def _case_matches(folder, name):
    matches = []
    with os.scandir(folder) as entries:
        for index, entry in enumerate(entries):
            if index >= 2048:
                raise ValueError("Identity directory inspection exceeds its bounded entry limit")
            if entry.name.casefold() == name.casefold():
                matches.append(entry.name)
    return matches


def _root(root):
    root = Path(root)
    if not root.is_absolute():
        raise ValueError("Select an absolute project record directory")
    info = root.lstat()
    if not stat.S_ISDIR(info.st_mode) or (hasattr(os.path, "isjunction") and os.path.isjunction(root)):
        raise ValueError("Identity root must be a real directory")
    return root


def _read(root, relative):
    if hasattr(os, "O_NOFOLLOW") and os.open in os.supports_dir_fd:
        return _read_anchored(root, relative)
    path = root / relative
    # Reads remain available on platforms without anchored write operations.
    # Inspect every fixed component and compare the opened file identity.
    for parent in reversed(path.parents):
        if parent == root or root in parent.parents:
            try:
                info = parent.lstat()
            except FileNotFoundError:
                return None
            if not stat.S_ISDIR(info.st_mode) or (hasattr(os.path, "isjunction") and os.path.isjunction(parent)):
                raise ValueError("Identity directories must not use links or junctions")
    try:
        before = path.lstat()
    except FileNotFoundError:
        return None
    _regular(before)
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    try:
        opened = os.fstat(fd)
        _regular(opened)
        if (before.st_dev, before.st_ino) != (opened.st_dev, opened.st_ino):
            raise ValueError("Identity changed during read; retry")
        with os.fdopen(fd, "rb", closefd=False) as stream:
            raw = stream.read(MAX_BYTES + 1)
        after = os.fstat(fd)
        current = path.lstat()
        if ((opened.st_dev, opened.st_ino, opened.st_size, opened.st_mtime_ns)
                != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns)
                or (current.st_dev, current.st_ino) != (opened.st_dev, opened.st_ino)):
            raise ValueError("Identity changed during read; retry")
        _decode(raw)
        return raw
    finally:
        os.close(fd)


def _read_anchored(root, relative):
    descriptors = []
    try:
        folder = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        descriptors.append(folder)
        parts = relative.split("/")
        for part in parts[:-1]:
            matches = _case_matches(folder, part)
            if matches and matches != [part]:
                raise ValueError("Case-conflicting identity directories or records")
            try:
                folder = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=folder)
            except FileNotFoundError:
                return None
            descriptors.append(folder)
        name = parts[-1]
        matches = _case_matches(folder, name)
        if matches and matches != [name]:
            raise ValueError("Case-conflicting identity directories or records")
        try:
            fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
        except FileNotFoundError:
            return None
        descriptors.append(fd)
        before = os.fstat(fd)
        _regular(before)
        with os.fdopen(fd, "rb", closefd=False) as stream:
            raw = stream.read(MAX_BYTES + 1)
        after = os.fstat(fd)
        current = os.stat(name, dir_fd=folder, follow_symlinks=False)
        if ((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
                != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns)
                or (current.st_dev, current.st_ino) != (before.st_dev, before.st_ino)):
            raise ValueError("Identity changed during read; retry")
        _regular(current)
        _decode(raw)
        return raw
    finally:
        for descriptor in reversed(descriptors):
            os.close(descriptor)


def read(root):
    """Read the exact fixed file. Missing identity is a legacy/uninitialized scope."""
    root = _root(root)
    raw = _read(root, RELATIVE)
    if raw is None:
        return {"initialized": False, "record": None, "sha256": None,
                "projectId": None, "path": RELATIVE}
    value = _decode(raw)
    parent = value["parentSha256"]
    if parent is not None:
        prior = _read(root, "SYS_ID/history/" + parent + ".systemx-id")
        if prior is None or hashlib.sha256(prior).hexdigest() != parent or _decode(prior)["projectId"] != value["parentProjectId"]:
            raise ValueError("Fork provenance is missing or changed; preserve records and reconcile it")
    return {"initialized": True, "record": value, "sha256": hashlib.sha256(raw).hexdigest(),
            "projectId": value["projectId"], "path": RELATIVE}


def validate_optional(root):
    result = read(root)
    return {"valid": True, **result, "ancestry": lineage(root), "identityIsAuthentication": False}


def lineage(root, max_records=128):
    """Validate bounded retained fork ancestry using exact raw-byte hashes.

    Membership is provenance only. It authenticates neither records nor actors.
    A missing, changed, cyclic or over-bound chain remains a review conflict.
    """
    if type(max_records) is not int or not 1 <= max_records <= 128:
        raise ValueError("Identity ancestry bound must be between 1 and 128 records")
    root = _root(root)
    current = read(root)
    if not current["initialized"]:
        return {"projectId": None, "projectIds": [], "records": [], "complete": True}
    records = []
    seen_ids, seen_hashes = set(), set()
    value, fingerprint = current["record"], current["sha256"]
    while True:
        if len(records) >= max_records:
            raise ValueError("Identity ancestry exceeds its bounded record limit; review retained history")
        if value["projectId"] in seen_ids or fingerprint in seen_hashes:
            raise ValueError("Identity ancestry contains repeated identities or a cycle")
        seen_ids.add(value["projectId"])
        seen_hashes.add(fingerprint)
        records.append({"projectId": value["projectId"], "sha256": fingerprint})
        parent = value["parentSha256"]
        if parent is None:
            break
        raw = _read(root, "SYS_ID/history/" + parent + ".systemx-id")
        if raw is None or hashlib.sha256(raw).hexdigest() != parent:
            raise ValueError("Retained identity ancestry is missing or changed")
        ancestor = _decode(raw)
        if ancestor["projectId"] != value["parentProjectId"]:
            raise ValueError("Retained identity ancestry names the wrong project")
        value, fingerprint = ancestor, parent
    return {"projectId": current["projectId"], "projectIds": [row["projectId"] for row in records],
            "records": records, "complete": True}


def validate_template(root):
    result = read(root)
    if result["initialized"]:
        raise ValueError("A reusable template must not contain a real project identity")
    history = Path(root) / "SYS_ID/history"
    if history.exists() or history.is_symlink():
        raise ValueError("A reusable template must not contain project identity history")
    return result


@contextmanager
def _guard(root):
    if not writes_supported():
        raise ValueError("Identity writes require guarded POSIX directory operations; inspection remains available")
    import fcntl
    descriptors = []
    with _LOCK:
        try:
            base = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            descriptors.append(base)
            try:
                os.mkdir("state", mode=0o700, dir_fd=base)
            except FileExistsError:
                pass
            operational = os.open("state", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=base)
            descriptors.append(operational)
            lock = os.open("identity.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK,
                           0o600, dir_fd=operational)
            descriptors.append(lock)
            info = os.fstat(lock)
            _regular(info)
            if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o600:
                raise ValueError("Identity lock must be private and owned by this user")
            deadline = time.monotonic() + 2
            while True:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        raise ValueError("Identity writer is busy; retry")
                    time.sleep(0.01)
            try:
                os.mkdir("SYS_ID", mode=0o755, dir_fd=base)
            except FileExistsError:
                pass
            folder = os.open("SYS_ID", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=base)
            descriptors.append(folder)
            # Keep the selected root and fixed directory anchored until commit.
            root_info = os.fstat(base)
            current = root.lstat()
            if (root_info.st_dev, root_info.st_ino) != (current.st_dev, current.st_ino):
                raise ValueError("Selected identity root changed")
            yield folder
        finally:
            for descriptor in reversed(descriptors):
                os.close(descriptor)


def _current_at(root, folder, expected):
    """Verify live fixed directory and current bytes through the held anchor."""
    anchored = os.fstat(folder)
    live = (root / "SYS_ID").lstat()
    if not stat.S_ISDIR(live.st_mode) or (live.st_dev, live.st_ino) != (anchored.st_dev, anchored.st_ino):
        raise ValueError("Identity directory changed after preview; retry")
    try:
        fd = os.open("PROJECT.systemx-id", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
    except FileNotFoundError:
        raw = None
    else:
        try:
            before = os.fstat(fd)
            _regular(before)
            with os.fdopen(fd, "rb", closefd=False) as stream:
                raw = stream.read(MAX_BYTES + 1)
            _decode(raw)
            after = os.fstat(fd)
            current = os.stat("PROJECT.systemx-id", dir_fd=folder, follow_symlinks=False)
            _regular(after)
            _regular(current)
            if ((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
                    != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns)
                    or (current.st_dev, current.st_ino) != (before.st_dev, before.st_ino)):
                raise ValueError("Project identity changed after preview; retry")
        finally:
            os.close(fd)
    _cas({"sha256": hashlib.sha256(raw).hexdigest() if raw is not None else None}, expected)
    live = (root / "SYS_ID").lstat()
    if not stat.S_ISDIR(live.st_mode) or (live.st_dev, live.st_ino) != (anchored.st_dev, anchored.st_ino):
        raise ValueError("Identity directory changed after preview; retry")
    return raw


def _commit(folder, name, raw, *, replace=False):
    temporary = ".identity-" + secrets.token_hex(12)
    output = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                     0o644, dir_fd=folder)
    owned = os.fstat(output)
    owned_identity = owned.st_dev, owned.st_ino

    def temporary_owned(*, required=False):
        try:
            current = os.stat(temporary, dir_fd=folder, follow_symlinks=False)
        except FileNotFoundError:
            if required:
                raise ValueError("Identity temporary changed before publication; preserve records and review the outcome")
            return False
        if (current.st_dev, current.st_ino) != owned_identity or not stat.S_ISREG(current.st_mode):
            raise ValueError("Identity temporary ownership changed; publication may have completed; preserve records and review the outcome")
        return True

    def remove_owned_temporary():
        # Never remove a replacement that merely reuses our random name.
        if temporary_owned():
            os.unlink(temporary, dir_fd=folder)

    try:
        with os.fdopen(output, "wb", closefd=False) as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(output)
        temporary_owned(required=True)
        if replace:
            os.replace(temporary, name, src_dir_fd=folder, dst_dir_fd=folder)
        else:
            # link+unlink gives exclusive publication of fully fsynced bytes.
            os.link(temporary, name, src_dir_fd=folder, dst_dir_fd=folder, follow_symlinks=False)
            remove_owned_temporary()
        os.fsync(folder)
    finally:
        try:
            # Retain the open descriptor through cleanup so its inode cannot
            # be recycled into a different file before the ownership check.
            remove_owned_temporary()
        finally:
            os.close(output)


def _new(previous=None):
    identifier = secrets.token_hex(24)
    if previous and identifier == previous["projectId"]:
        raise ValueError("Random identity collision; retry")
    return {"schemaVersion": 1, "kind": KIND, "projectId": identifier,
            "createdAt": _now(), "parentProjectId": previous["projectId"] if previous else None,
            "parentSha256": previous["sha256"] if previous else None}


def _raw(value):
    validate_record(value)
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")


def _cas(current, expected):
    if expected is not None:
        if expected != "absent" and (not isinstance(expected, str) or not SHA.fullmatch(expected)):
            raise ValueError("Expected identity SHA-256 must be 64 lowercase hex characters or absent")
        if (current["sha256"] or "absent") != expected:
            raise ValueError("Project identity changed after preview; review it again")


def ensure(root, *, apply=False, expected_sha256=None):
    root = _root(root)
    current = read(root)
    _cas(current, expected_sha256)
    result = {"operation": "identity.init", "applied": False, "created": False,
              "expectedSha256": current["sha256"] or "absent", **current}
    if not apply or current["initialized"]:
        result["applied"] = bool(apply)
        result["generateOnApply"] = not current["initialized"]
        return result
    with _guard(root) as folder:
        current = read(root)
        _cas(current, expected_sha256)
        if current["initialized"]:
            return {**result, **current, "applied": True, "created": False}
        value = _new()
        raw = _raw(value)
        _current_at(root, folder, "absent")
        _commit(folder, "PROJECT.systemx-id", raw)
        committed = read(root)
        if committed["record"] != value:
            raise ValueError("Project identity commit could not be verified")
        return {**result, **committed, "applied": True, "created": True}


def fork(root, *, apply=False, expected_sha256=None):
    root = _root(root)
    current = read(root)
    if not current["initialized"]:
        raise ValueError("Initialize this project's identity before explicitly forking it")
    if expected_sha256 is None:
        raise ValueError("Fork requires the exact identity SHA-256 from its preview/status")
    _cas(current, expected_sha256)
    lineage(root)
    result = {"operation": "identity.fork", "applied": False,
              "expectedSha256": current["sha256"], "previousProjectId": current["projectId"],
              "generateOnApply": True, "retainsHistory": True, "path": RELATIVE}
    if not apply:
        return result
    with _guard(root) as folder:
        current = read(root)
        _cas(current, expected_sha256)
        ancestors = lineage(root)["projectIds"]
        if len(ancestors) >= 128:
            raise ValueError("Fork would exceed the supported 128-record ancestry bound; review project lineage")
        value = _new(current)
        if value["projectId"] in ancestors:
            raise ValueError("Random identity collision with retained ancestry; retry")
        previous_raw = _current_at(root, folder, expected_sha256)
        if previous_raw is None or hashlib.sha256(previous_raw).hexdigest() != current["sha256"]:
            raise ValueError("Project identity changed before fork")
        try:
            os.mkdir("history", mode=0o755, dir_fd=folder)
        except FileExistsError:
            pass
        history = os.open("history", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=folder)
        try:
            name = current["sha256"] + ".systemx-id"
            existing = _read(root, "SYS_ID/history/" + name)
            if existing is None:
                _commit(history, name, previous_raw)
            elif existing != previous_raw:
                raise ValueError("Identity history conflicts; preserve it for reconciliation")
        finally:
            os.close(history)
        _current_at(root, folder, expected_sha256)
        _commit(folder, "PROJECT.systemx-id", _raw(value), replace=True)
        committed = read(root)
        if committed["record"] != value:
            raise ValueError("Forked identity commit could not be verified")
        return {**result, **committed, "applied": True, "generateOnApply": False}
