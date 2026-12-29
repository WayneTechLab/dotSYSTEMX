"""Bounded, selected-scope SYSTEMX control for the Codex plugin.

Only two SHA-256-pinned canonical helper modules are executable target input.
All remaining project input is fixed-path data. No shell, provider or secret
store is opened by this adapter. Public template records must stay blank;
exercise writes in an explicitly adopted or disposable project.
"""
from __future__ import annotations

import ast
import builtins
import copy
from datetime import datetime, timedelta, timezone
import errno
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import sys
import threading
import time
import types
import uuid

PLUGIN_VERSION = "0.1.0-rc.1"
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_TASKS = 500
MAX_PAYLOAD_BYTES = 64 * 1024
PREVIEW_SECONDS = 300
MAX_PREVIEWS = 64
HELPER_HASHES = {
    "systemx_paths.py": "ef1252a1e2a6ee8e3dc91ee40bf7e4487a60d0c61a27eea3446183c66def42e5",
    "scripts/project_memory.py": "7745381138a5948347c3318b506b5c08911a74d840a30f164f1e0ab33777505b",
}
CORE_FILES = ("WORK/TASKS.json", "WORK/FOCUS.json", "AGENTS/REGISTRY.json", "PLAN/MASTER-PLAN.md")
OPERATIONS = ("task.create", "task.update", "focus.set")
_LOAD_LOCK = threading.RLock()
_MODULES = None


class ConflictError(ValueError):
    """Observed records or one-use preview are no longer current."""


class ReadOnlyError(ValueError):
    """This controller has not enabled canonical record writes."""


def _text(value, label, maximum=2000, empty=False):
    if not isinstance(value, str) or "\x00" in value or len(value) > maximum:
        raise ValueError(label + " must be a bounded string")
    if not empty and not value.strip():
        raise ValueError(label + " must not be empty")
    try:
        value.encode("utf-8")
    except UnicodeError as exc:
        raise ValueError(label + " must be valid UTF-8") from exc
    return value


def _strings(value, label, maximum=50, item_maximum=2000, required=False):
    if not isinstance(value, list) or len(value) > maximum or (required and not value):
        raise ValueError(label + " must be a bounded list")
    return [_text(item, label + " entry", item_maximum) for item in value]


def _json(raw):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate JSON field")
            result[key] = value
        return result
    def invalid(_value):
        raise ValueError("Non-finite JSON value")
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=invalid)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("Invalid bounded JSON record") from exc


def _link(path):
    try:
        return path.is_symlink() or getattr(path.lstat(), "st_reparse_tag", 0) != 0
    except FileNotFoundError:
        return False


def _relative(relative):
    if not isinstance(relative, str) or not relative or "\\" in relative or ":" in relative or "\x00" in relative:
        raise ValueError("Record path is not a fixed portable path")
    parts = relative.split("/")
    if PurePosixPath(relative).is_absolute() or any(x in ("", ".", "..") for x in parts):
        raise ValueError("Record path must stay inside its selected scope")
    return parts


def _guard(base, relative="", *, missing=False):
    """Reject links, reparse points, hard links and stored-case conflicts."""
    base = Path(base)
    if _link(base) or not base.is_dir():
        raise ValueError("Selected record directory must be a real directory")
    current = base
    for part in _relative(relative) if relative else ():
        try:
            names = [p.name for p in current.iterdir() if p.name.casefold() == part.casefold()]
        except OSError as exc:
            raise ValueError("Record directory is unavailable") from exc
        if names and names != [part]:
            alias = current / ".systemx"
            legitimate_alias = (part == ".SYSTEMX" and set(names) == {".SYSTEMX", ".systemx"}
                                and alias.is_symlink() and os.readlink(alias) == ".SYSTEMX"
                                and alias.samefile(current / ".SYSTEMX"))
            if not legitimate_alias:
                raise ValueError("Record path has a case conflict")
        current = current / part
        if _link(current):
            raise ValueError("Linked record paths are not supported")
        try:
            info = current.stat()
        except FileNotFoundError:
            if missing:
                return current
            raise ValueError("Required record is missing")
        if stat.S_ISREG(info.st_mode) and info.st_nlink != 1:
            raise ValueError("Hard-linked records are not supported")
    return current


def _document_signature(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_uid, info.st_gid,
            info.st_nlink, info.st_size, info.st_mtime_ns, info.st_ctime_ns,
            getattr(info, "st_flags", 0))


def _bytes(base, relative, *, optional=False, with_document_signature=False):
    parts = _relative(relative)
    try:
        path = _guard(base, relative)
    except ValueError:
        # Absence is optional; a present link/conflict is never optional.
        candidate = Path(base).joinpath(*parts)
        if optional and not candidate.exists() and not _link(candidate):
            _guard(base, "/".join(parts[:-1]), missing=True) if len(parts) > 1 else None
            return None
        raise
    descriptors = []
    try:
        if os.name == "posix" and hasattr(os, "O_NOFOLLOW"):
            fd = os.open(base, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            descriptors.append(fd)
            for part in parts[:-1]:
                fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                descriptors.append(fd)
            flags = os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0)
            fd = os.open(parts[-1], flags, dir_fd=fd)
        else:
            fd = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0))
        descriptors.append(fd)
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size > MAX_FILE_BYTES:
            raise ValueError("Record must be one regular file of at most 2 MiB")
        chunks = []
        count = 0
        while True:
            chunk = os.read(fd, min(65536, MAX_FILE_BYTES + 1 - count))
            if not chunk:
                break
            chunks.append(chunk)
            count += len(chunk)
            if count > MAX_FILE_BYTES:
                raise ValueError("Record exceeded its read bound")
        after = os.fstat(fd)
        live = _guard(base, relative).stat()
        signature = _document_signature if with_document_signature else (
            lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_nlink))
        if signature(before) != signature(after) or signature(after) != signature(live) or count != after.st_size:
            raise ConflictError("Record changed during its bounded read")
        raw = b"".join(chunks)
        return (raw, signature(after)) if with_document_signature else raw
    except (OSError, UnicodeError) as exc:
        raise ValueError("Record could not be read safely") from exc
    finally:
        for fd in reversed(descriptors):
            os.close(fd)


def _copy_document_acl(source, output):
    """Retain access ACLs, including when the temporary inherited a different ACL."""
    if sys.platform == "darwin":
        import ctypes
        copy_acl = ctypes.CDLL(None, use_errno=True).fcopyfile
        copy_acl.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32]
        copy_acl.restype = ctypes.c_int
        if copy_acl(source, output, None, 1):  # COPYFILE_ACL from <copyfile.h>.
            raise OSError(ctypes.get_errno(), "Could not retain the Markdown access ACL")
    elif sys.platform.startswith("linux"):
        acl = "system.posix_acl_access"
        try:
            value = os.getxattr(source, acl)
        except OSError as exc:
            if exc.errno == errno.ENOTSUP:
                return
            if exc.errno != errno.ENODATA:
                raise
            try:
                os.removexattr(output, acl)
            except OSError as remove_error:
                if remove_error.errno not in (errno.ENODATA, errno.ENOTSUP):
                    raise
        else:
            os.setxattr(output, acl, value)
    else:
        raise ReadOnlyError("Markdown editing requires access ACL support on this platform")


def _clear_temporary_macos_acl(output):
    """Remove a copied ACL from our own unpublished temp file during cleanup."""
    import ctypes
    library = ctypes.CDLL(None, use_errno=True)
    create, set_acl, release = library.acl_init, library.acl_set_fd_np, library.acl_free
    create.argtypes, create.restype = [ctypes.c_int], ctypes.c_void_p
    set_acl.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_int]
    release.argtypes = [ctypes.c_void_p]
    acl = create(0)
    if not acl:
        raise OSError(ctypes.get_errno(), "Could not clear the unpublished Markdown temporary ACL")
    try:
        if set_acl(output, acl, 0x100):  # ACL_TYPE_EXTENDED from <sys/acl.h>.
            raise OSError(ctypes.get_errno(), "Could not clear the unpublished Markdown temporary ACL")
    finally:
        release(acl)


def _replace_document(base, relative, raw, expected):
    """Publish the reviewed contents and original permissions in one rename."""
    path = _guard(base, relative)
    parts = _relative(relative)
    directories = []
    source = output = None
    temporary = None
    try:
        folder = os.open(base, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        directories.append(folder)
        for part in parts[:-1]:
            folder = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=folder)
            directories.append(folder)
        leaf = parts[-1]
        source = os.open(leaf, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
        info = os.fstat(source)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("Markdown must be an existing regular file with one link")
        if _document_signature(info) != expected:
            raise ConflictError("Markdown or its permissions changed after review")
        mode = stat.S_IMODE(info.st_mode)
        if mode & 0o7000 or getattr(info, "st_flags", 0):
            raise ValueError("Markdown has special permission bits or file flags; preserve it for manual review")
        temporary = ".systemx-document-" + uuid.uuid4().hex + ".tmp"
        output = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=folder)
        initial = os.fstat(output)
        if (initial.st_uid, initial.st_gid) != (info.st_uid, info.st_gid):
            os.fchown(output, info.st_uid, info.st_gid)
        _copy_document_acl(source, output)
        with os.fdopen(output, "wb", closefd=False) as stream:
            stream.write(raw)
            stream.flush()
        os.fchmod(output, mode)
        os.fsync(output)
        ready = os.fstat(output)
        if (stat.S_IMODE(ready.st_mode), ready.st_uid, ready.st_gid) != (mode, info.st_uid, info.st_gid):
            raise ValueError("Could not retain the original Markdown permissions and ownership")
        if _document_signature(os.stat(temporary, dir_fd=folder, follow_symlinks=False)) != _document_signature(ready):
            raise ConflictError("Markdown temporary changed before publication")
        if (_document_signature(os.fstat(source)) != expected
                or _document_signature(os.stat(leaf, dir_fd=folder, follow_symlinks=False)) != expected
                or _document_signature(_guard(base, relative).stat()) != expected
                or not os.path.samestat(path.parent.stat(), os.fstat(folder))):
            raise ConflictError("Markdown or its permissions changed during apply")
        os.replace(temporary, leaf, src_dir_fd=folder, dst_dir_fd=folder)
        temporary = None
    finally:
        try:
            if output is not None and temporary is not None:
                try:
                    named = os.stat(temporary, dir_fd=folder, follow_symlinks=False)
                    if os.path.samestat(named, os.fstat(output)):
                        try:
                            os.unlink(temporary, dir_fd=folder)
                        except PermissionError:
                            if sys.platform != "darwin":
                                raise
                            _clear_temporary_macos_acl(output)
                            if os.path.samestat(os.stat(temporary, dir_fd=folder, follow_symlinks=False), os.fstat(output)):
                                os.unlink(temporary, dir_fd=folder)
                except FileNotFoundError:
                    pass
        finally:
            if output is not None:
                os.close(output)
            if source is not None:
                os.close(source)
            for fd in reversed(directories):
                os.close(fd)


def _data(base, relative, *, optional=False):
    raw = _bytes(base, relative, optional=optional)
    return None if raw is None else _json(raw)


def _canonical_modules(defaults):
    """Compile exactly the verified bytes; never search the target import path."""
    global _MODULES
    sources = {}
    for relative, digest in HELPER_HASHES.items():
        raw = _bytes(defaults, relative)
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError("Selected canonical helpers are unsupported; review the plugin compatibility pins")
        sources[relative] = raw
    with _LOAD_LOCK:
        if _MODULES is None:
            paths = types.ModuleType("_systemx_codex_paths")
            paths.__file__ = str(Path(defaults) / "systemx_paths.py")
            exec(compile(sources["systemx_paths.py"], paths.__file__, "exec"), paths.__dict__)
            memory = types.ModuleType("_systemx_codex_project_memory")
            memory.__file__ = str(Path(defaults) / "scripts/project_memory.py")
            def trusted_import(name, globals=None, locals=None, fromlist=(), level=0):
                if name == "systemx_paths" and level == 0:
                    return paths
                return builtins.__import__(name, globals, locals, fromlist, level)
            memory.__dict__["__builtins__"] = {**vars(builtins), "__import__": trusted_import}
            exec(compile(sources["scripts/project_memory.py"], memory.__file__, "exec"), memory.__dict__)
            # The canonical validator's only text read is the milestone table.
            # Preserve its parsing semantics while imposing the adapter's bound.
            memory.milestones = lambda root: set(re.findall(
                r"^\|\s*(M-\d{3,})\s*\|",
                _bytes(root, "PLAN/MASTER-PLAN.md").decode("utf-8"), flags=re.M))
            # Refresh and lock-owner readback also retain bounded, no-follow JSON.
            memory.read_json = lambda root, relative: _data(root, str(relative))
            _MODULES = paths, memory
        return _MODULES


class Controller:
    """One server-bound target and one explicitly selected record scope."""
    def __init__(self, target, project=None, allow_writes=False):
        if type(allow_writes) is not bool:
            raise ValueError("allow_writes must be boolean")
        raw = Path(os.path.abspath(Path(target).expanduser()))
        if _link(raw) or not raw.is_dir() or raw == Path(raw.anchor):
            raise ValueError("Select an existing containing project directory")
        self.target = raw.resolve()
        if any(p.casefold() in (".systemx", ".systemxp") for p in self.target.parts):
            raise ValueError("Select the containing project, not a SYSTEMX record directory")
        self.outer = _guard(self.target, ".SYSTEMX")
        if not self.outer.is_dir():
            raise ValueError("Missing canonical .SYSTEMX directory")
        self.project = project
        self.records = self._select()
        self.defaults, self._installation = self._defaults()
        self.paths, self.memory = _canonical_modules(self.defaults)
        self.paths.inspect_layout(self.target, required=True)
        self.platform_writes = os.name == "posix" and hasattr(os, "O_NOFOLLOW") and os.open in os.supports_dir_fd
        self.allow_writes = allow_writes and self.platform_writes
        self._write_requested = allow_writes
        self._previews = {}
        self._lock = threading.RLock()
        self._last_warning = None
        self._canonical()

    def _select(self):
        if self.project is None:
            return self.outer
        name = _text(self.project, "Project name", 80)
        if (not re.fullmatch(r"[A-Za-z](?:[A-Za-z0-9 _-]{0,78}[A-Za-z0-9])?", name)
                or name.casefold() in {"root", "con", "prn", "aux", "nul"}
                or re.fullmatch(r"(?:com|lpt)[1-9]", name, re.I)):
            raise ValueError("Use an exact registered project name")
        registry = _data(self.outer, "Projects/REGISTRY.json")
        if not isinstance(registry, dict) or set(registry) != {"schemaVersion", "projects"} or type(registry["schemaVersion"]) is not int or registry["schemaVersion"] != 1 or not isinstance(registry["projects"], list):
            raise ValueError("Invalid project registry")
        names = set()
        selected = None
        for row in registry["projects"]:
            if not isinstance(row, dict) or set(row) != {"name", "path", "records", "kind"}:
                raise ValueError("Invalid project registry row")
            entry = _text(row["name"], "Registered name", 80)
            if (not re.fullmatch(r"[A-Za-z](?:[A-Za-z0-9 _-]{0,78}[A-Za-z0-9])?", entry)
                    or row["kind"] not in {"general", "software", "research", "operations", "channel"}):
                raise ValueError("Invalid registered project identity")
            if entry.casefold() in names:
                raise ValueError("Duplicate project identity")
            names.add(entry.casefold())
            path = "Projects/" + entry
            if row["path"] != path or row["records"] != path + "/.SYSTEMXP":
                raise ValueError("Project path differs from its registered identity")
            if entry == name:
                selected = _guard(self.outer, row["records"])
        if selected is None or not selected.is_dir():
            raise ValueError("Project is not registered in this outer installation")
        for base in (selected, selected.parent):
            for child in base.iterdir():
                if child.name.casefold() == ".systemx" or (base == selected and child.name.casefold() == "projects"):
                    raise ValueError("Nested installations or project registries are unsupported")
        return selected

    def _defaults(self):
        raw = _bytes(self.outer, "INSTALLATION.json", optional=True)
        if raw is None:
            return self.outer, None
        state = _json(raw)
        version = state.get("activeVersion") if isinstance(state, dict) else None
        if not isinstance(state, dict) or type(state.get("schemaVersion")) is not int or state["schemaVersion"] not in (1, 2):
            raise ValueError("Unsupported managed installation metadata")
        if not isinstance(version, str) or not re.fullmatch(r"\d+\.\d+\.\d+(?:-(?:alpha|beta|rc)\.[1-9]\d*)?", version):
            raise ValueError("Invalid selected defaults version")
        selected = _guard(self.outer, ".systemx/releases/" + version)
        if not selected.is_dir():
            raise ValueError("Selected defaults directory is unavailable")
        if _bytes(selected, "VERSION").decode("utf-8").strip() != version:
            raise ValueError("Selected version differs from its defaults directory")
        return selected, hashlib.sha256(raw).hexdigest()

    def _identity(self):
        if self._select() != self.records:
            raise ConflictError("Selected project identity changed; reconnect the plugin")
        defaults, installation = self._defaults()
        if defaults != self.defaults or installation != self._installation:
            raise ConflictError("Selected installation changed; reconnect the plugin")
        _canonical_modules(self.defaults)
        self.paths.inspect_layout(self.target, required=True)

    def _canonical(self):
        self._identity() if hasattr(self, "memory") else None
        blobs = {name: _bytes(self.records, name) for name in CORE_FILES}
        selection = _bytes(self.outer, "Projects/REGISTRY.json", optional=self.project is None)
        revision_data = {name: hashlib.sha256(raw).hexdigest() for name, raw in blobs.items()}
        revision_data["scope"] = str(self.records)
        revision_data["projectRegistry"] = hashlib.sha256(selection).hexdigest() if selection is not None else None
        revision_data["installation"] = self._installation
        identity_raw = _bytes(self.records, "SYS_ID/PROJECT.systemx-id", optional=True)
        if identity_raw is not None and len(identity_raw) > 4096:
            raise ValueError("Project identity exceeds its 4 KiB limit")
        revision_data["projectIdentity"] = hashlib.sha256(identity_raw).hexdigest() if identity_raw is not None else None
        ledger, focus, registry = (_json(blobs[x]) for x in CORE_FILES[:3])
        if not isinstance(ledger, dict) or not isinstance(ledger.get("tasks"), list) or len(ledger["tasks"]) > MAX_TASKS:
            raise ValueError("Task ledger exceeds the 500-task GUI limit or is malformed")
        self.memory.validate_records(self.records, ledger, registry)
        self.memory.validate_focus_candidate(self.records, ledger, focus)
        for agent in registry["agents"]:
            _guard(self.records, agent["memory"])
        if focus["checkpoint"]:
            _guard(self.records, focus["checkpoint"])
        # A cooperating writer can replace records between individual reads.
        if any(_bytes(self.records, name) != raw for name, raw in blobs.items()):
            raise ConflictError("Canonical records changed during the snapshot; refresh")
        if _bytes(self.records, "SYS_ID/PROJECT.systemx-id", optional=True) != identity_raw:
            raise ConflictError("Project identity changed during the snapshot; refresh")
        revision = hashlib.sha256(json.dumps(revision_data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        return ledger, registry, focus, revision

    def _catalog(self, relative, default):
        data = _data(self.records, relative, optional=True)
        if data is not None:
            return data
        if self.records != self.defaults:
            data = _data(self.defaults, relative, optional=True)
        return default if data is None else data

    def snapshot(self):
        with self._lock:
            ledger, registry, focus, revision = self._canonical()
            access = self._catalog("GLOBAL/ACCESS-MATRIX.json", {"roleDefaults": [], "decisions": []})
            selected_agenda = _data(self.records, "AUTOBOT/AGENDA.json", optional=True) or {"options": []}
            settings = self._catalog("AUTOBOT/AGENDA-SETTINGS.json", {"settings": []})
            bots = self._catalog("AUTOBOT/CATALOG.json", {"bots": []})
            for value, key in ((access, "roleDefaults"), (access, "decisions"), (selected_agenda, "options"), (settings, "settings"), (bots, "bots")):
                if not isinstance(value, dict) or not isinstance(value.get(key), list) or len(value[key]) > 500:
                    raise ValueError("Public catalog is malformed or exceeds its row bound")
            # Fallback definitions may be shared; adopted decisions never are.
            selected_access = _data(self.records, "GLOBAL/ACCESS-MATRIX.json", optional=True)
            decisions = selected_access.get("decisions", []) if isinstance(selected_access, dict) else []
            # Named Beta workspaces are selected-scope metadata, distinct from
            # the shared ten AUTOBOT reference definitions and live processes.
            beta = _data(self.records, "AGENTB/BOTS.json", optional=True)
            if beta is not None and (not isinstance(beta, dict) or beta.get("schemaVersion") != 1
                                     or not isinstance(beta.get("bots"), list)):
                raise ValueError("Selected BOT workspace metadata is malformed")
            workspaces = beta.get("bots", []) if isinstance(beta, dict) else []
            if not isinstance(workspaces, list) or len(workspaces) > 500:
                raise ValueError("Selected BOT workspace roster exceeds its bound")
            bot_workspaces = []
            names = set()
            for row in workspaces:
                if (not isinstance(row, dict) or not isinstance(row.get("name"), str)
                        or not re.fullmatch(r"[A-Z][A-Z0-9_]{0,31}", row["name"])
                        or row["name"] in names or row.get("kind") not in ("bot", "dot")
                        or row.get("path") != "AGENTB/.SYSTEMXB-" + row["name"]):
                    raise ValueError("Selected BOT workspace metadata is malformed")
                names.add(row["name"])
                bot_workspaces.append({key: row[key] for key in ("name", "kind", "path")})
            providers = []
            raw = _bytes(self.defaults, "scripts/onboarding.py", optional=True)
            if raw is not None:
                try:
                    tree = ast.parse(raw.decode("utf-8"))
                    assignment = next(n for n in tree.body if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "PROVIDERS" for t in n.targets))
                    providers = ast.literal_eval(assignment.value)
                    if not isinstance(providers, (list, tuple)) or len(providers) > 100 or any(not isinstance(p, dict) for p in providers):
                        raise ValueError("Provider catalog exceeds bound")
                    providers = json.loads(json.dumps(providers, allow_nan=False))
                except (SyntaxError, StopIteration, ValueError, TypeError, RecursionError, UnicodeError):
                    providers = []
            warnings = ["Registry and catalog entries are records, not running agents or permission grants.",
                        "Provider catalog metadata is static; no provider, account or model was contacted."]
            if not self.allow_writes:
                warnings.append("Canonical writes are disabled for this controller.")
            if self._write_requested and not self.platform_writes:
                warnings.append("Native Windows writes fail closed until anchored no-follow writes are supported.")
            if self._last_warning:
                warnings.append(self._last_warning)
            version = _bytes(self.defaults, "VERSION").decode("utf-8").strip()
            from project_records import identity_summary
            project_identity = identity_summary(self.records)
            return {"schemaVersion": 1, "pluginVersion": PLUGIN_VERSION,
                    "scope": {"kind": "project" if self.project is not None else "root",
                              "name": self.project or ".SYSTEMX", "projectRoot": str(self.target),
                              "recordsPath": str(self.records), "defaultsPath": str(self.defaults),
                              "templateVersion": version, "writable": self.allow_writes},
                    "revision": revision, "projectIdentity": project_identity,
                    "tasks": ledger["tasks"], "focus": focus,
                    "agents": registry["agents"], "roleDefaults": access["roleDefaults"],
                    "accessDecisions": decisions,
                    "agenda": {"options": selected_agenda["options"], "settings": settings["settings"]},
                    "autobots": bots["bots"], "botWorkspaces": bot_workspaces, "providers": providers,
                    "capabilities": {"operations": list(OPERATIONS), "transitions": {k: sorted(v) for k, v in self.memory.TRANSITIONS.items()}},
                    "warnings": warnings}

    def _payload(self, operation, payload):
        if operation not in OPERATIONS or not isinstance(payload, dict):
            raise ValueError("Unsupported typed control operation")
        allowed = {
            "task.create": {"title", "owner", "acceptance", "scope", "dependsOn", "milestone", "nextAction"},
            "task.update": {"taskId", "status", "owner", "nextAction", "blocker", "evidence", "reviewer", "note"},
            "focus.set": {"objective", "taskIds", "checkpoint", "clear"},
        }[operation]
        if set(payload) - allowed:
            raise ValueError("Control payload contains unknown fields")
        try:
            if len(json.dumps(payload, allow_nan=False).encode()) > MAX_PAYLOAD_BYTES:
                raise ValueError("Control payload exceeds 64 KiB")
        except (TypeError, UnicodeError) as exc:
            raise ValueError("Control payload is not valid JSON data") from exc
        p = copy.deepcopy(payload)
        # UI controls use an empty optional selection to mean "not supplied".
        for key in ("status", "owner", "reviewer"):
            if operation == "task.update" and p.get(key) == "":
                p.pop(key)
        for key in ("title", "owner", "taskId", "status", "reviewer"):
            if key in p:
                _text(p[key], key, 300)
        for key in ("milestone", "nextAction", "blocker", "note", "objective", "checkpoint"):
            if key in p:
                _text(p[key], key, 600 if key == "objective" else 2000, empty=True)
        for key in ("acceptance", "scope", "dependsOn", "evidence", "taskIds"):
            if key in p:
                p[key] = _strings(p[key], key, maximum=10 if key == "taskIds" else 50, required=key == "acceptance")
        if "clear" in p and type(p["clear"]) is not bool:
            raise ValueError("clear must be boolean")
        return p

    def _candidate(self, operation, payload, ledger, registry, focus):
        ledger, focus = copy.deepcopy(ledger), copy.deepcopy(focus)
        p = payload
        stamp = self.memory.now()
        if operation == "task.create":
            if len(ledger["tasks"]) >= MAX_TASKS:
                raise ValueError("The GUI task limit has been reached")
            _text(p.get("title"), "title", 300)
            _strings(p.get("acceptance"), "acceptance", required=True)
            number = max((int(t["id"].split("-")[1]) for t in ledger["tasks"]), default=0) + 1
            task = {"id": "TASK-{:03d}".format(number), "title": p["title"], "owner": p.get("owner", "agent.0"),
                    "status": "todo", "milestone": p.get("milestone", ""), "scope": p.get("scope", []),
                    "acceptance": p["acceptance"], "dependsOn": p.get("dependsOn", []),
                    "nextAction": p.get("nextAction", ""), "blocker": "", "evidence": [], "reviewedBy": "",
                    "createdAt": stamp, "updatedAt": stamp, "history": []}
            task["history"].append(self.memory.event(task, "Task created"))
            ledger["tasks"].append(task)
            before, after = None, task
        elif operation == "task.update":
            task_id = _text(p.get("taskId"), "taskId", 64)
            task = next((t for t in ledger["tasks"] if t["id"] == task_id), None)
            if task is None:
                raise ValueError("Task is absent from the selected scope")
            before = copy.deepcopy(task)
            if not any((p.get("status"), p.get("owner"), "nextAction" in p, "blocker" in p,
                        p.get("evidence"), p.get("reviewer"), p.get("note"))):
                raise ValueError("Task update requires a change or note")
            old, new = task["status"], p.get("status", task["status"])
            if new != old and new not in self.memory.TRANSITIONS[old]:
                raise ValueError("Invalid task transition: " + old + " -> " + str(new))
            if old in ("done", "cancelled") and new != "todo":
                raise ValueError("Reopen a terminal task to todo before editing")
            if new == "cancelled" and not p.get("note", "").strip():
                raise ValueError("Cancellation requires a reason")
            if old in ("done", "cancelled") and new == "todo":
                task["evidence"], task["reviewedBy"] = [], ""
            task["status"] = new
            for key, target in (("owner", "owner"), ("nextAction", "nextAction"), ("blocker", "blocker")):
                if key in p:
                    task[target] = p[key]
            if new != "blocked":
                task["blocker"] = ""
            if new != "done":
                task["reviewedBy"] = ""
            if p.get("reviewer"):
                if new != "done":
                    raise ValueError("Reviewer is recorded only when accepting done")
                task["reviewedBy"] = p["reviewer"]
            if new in ("done", "cancelled"):
                task["nextAction"] = ""
            task["evidence"].extend(p.get("evidence", []))
            task["updatedAt"] = stamp
            task["history"].append(self.memory.event(task, p.get("note", "")))
            after = task
        else:
            before = copy.deepcopy(focus)
            if p.get("clear", False):
                if any(p.get(k) for k in ("objective", "taskIds", "checkpoint")):
                    raise ValueError("Clear focus cannot include selection fields")
                focus = {"schemaVersion": 1, "objective": "", "taskIds": [], "checkpoint": "", "updatedAt": ""}
            else:
                _text(p.get("objective"), "objective", 600)
                focus = {"schemaVersion": 1, "objective": p["objective"], "taskIds": p.get("taskIds", []),
                         "checkpoint": p.get("checkpoint", ""), "updatedAt": stamp}
            after = focus
        self.memory.validate_records(self.records, ledger, registry)
        self.memory.validate_focus_candidate(self.records, ledger, focus)
        if focus["checkpoint"]:
            _guard(self.records, focus["checkpoint"])
        for view in ("CURRENT.md", *("WORK/" + n for n in self.memory.VIEWS.values())):
            _guard(self.records, view, missing=True)
        return ledger, focus, before, after

    def preview(self, operation, payload):
        with self._lock:
            p = self._payload(operation, payload)
            ledger, registry, focus, revision = self._canonical()
            _, _, before, after = self._candidate(operation, p, ledger, registry, focus)
            now = time.monotonic()
            self._previews = {k: v for k, v in self._previews.items() if v["deadline"] > now}
            if len(self._previews) >= MAX_PREVIEWS:
                raise ValueError("Too many pending previews; apply or let an old preview expire")
            token = uuid.uuid4().hex
            expires = (datetime.now(timezone.utc) + timedelta(seconds=PREVIEW_SECONDS)).isoformat()
            self._previews[token] = {"operation": operation, "payload": p, "revision": revision, "deadline": now + PREVIEW_SECONDS}
            return {"previewId": token, "operation": operation, "revision": revision, "expectedRevision": revision,
                    "expiresAt": expires, "before": before, "after": after,
                    "candidate": after, "summary": "Preview only; canonical records have not changed."}

    def apply(self, preview_id, expected_revision):
        with self._lock:
            if not self.allow_writes:
                raise ReadOnlyError("Canonical writes are disabled for this controller")
            if not isinstance(preview_id, str) or not re.fullmatch(r"[0-9a-f]{32}", preview_id):
                raise ConflictError("Preview ID is invalid")
            pending = self._previews.pop(preview_id, None)
            if pending is None or pending["deadline"] <= time.monotonic():
                raise ConflictError("Preview is expired, used or unavailable; preview again")
            if expected_revision != pending["revision"]:
                raise ConflictError("Apply revision differs from the reviewed preview")
            operation = pending["operation"]
            self._identity()
            committed = False
            warning = None
            before_revision = None
            with self.memory.coordination_lock(self.records):
                ledger, registry, focus, before_revision = self._canonical()
                if before_revision != expected_revision:
                    raise ConflictError("Canonical records changed since preview; refresh and preview again")
                candidate_ledger, candidate_focus, before, after = self._candidate(
                    operation, pending["payload"], ledger, registry, focus)
                relative = "WORK/FOCUS.json" if operation == "focus.set" else "WORK/TASKS.json"
                candidate = candidate_focus if operation == "focus.set" else candidate_ledger
                try:
                    if operation == "focus.set":
                        self.memory.atomic_write(self.records, relative, json.dumps(candidate, indent=2) + "\n")
                        committed = True
                        self.memory.refresh(self.records, candidate_ledger)
                    else:
                        self.memory.save_ledger(self.records, candidate_ledger, registry)
                        committed = True
                except (OSError, ValueError) as exc:
                    # A generated-view failure may occur after the source commit.
                    current = _data(self.records, relative)
                    committed = current == candidate
                    if not committed:
                        raise ValueError("Canonical write failed; refresh before creating another preview") from exc
                    warning = "Canonical records were saved, but generated views could not all be refreshed. Re-read this result; do not repeat task creation. Use the reviewed refresh-work command to repair views."
            self._last_warning = warning
            snapshot = self.snapshot()
            return {"applied": committed, "operation": operation, "revision": snapshot["revision"],
                    "previousRevision": before_revision, "before": before, "after": after,
                    "warning": warning, "snapshot": snapshot}
