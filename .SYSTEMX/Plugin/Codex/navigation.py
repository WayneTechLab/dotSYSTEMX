"""Explicit local directory navigation; never reads project or Codex app records."""
from __future__ import annotations

from contextlib import contextmanager
import copy
from datetime import datetime, timezone
from itertools import product
import json
import os
from pathlib import Path
import re
import secrets
import stat
import sys
import threading
import time

MAX_SCAN = 2048
MAX_PROJECTS = 100
MAX_RECENT = 10
MAX_BYTES = 128 * 1024
SELECTION_SOURCES = frozenset(("manual-selection", "conversation-handoff", "project-setup"))
_STORE_LOCK = threading.RLock()
_MEMORY_STORES = {}
# These are the only single-codepoint spellings that fold to ".systemx".
# The long s folds to ASCII s. Each permitted lookup is fixed, so even large
# repositories need no name listing to establish an absent marker.
_SYSTEMX_SPELLINGS = tuple("." + "".join(letters) for letters in
                           product("Ssſ", "Yy", "Ssſ", "Tt", "Ee", "Mm", "Xx"))


def guarded_persistence_available():
    """Whether this interpreter has the anchored private-file primitives.

    This is a platform capability check, never a recovery path for a rejected
    POSIX file. Corrupt, busy, linked or insecure private files still fail.
    """
    supported = (os.name == "posix" and all(hasattr(os, flag) for flag in
                 ("O_DIRECTORY", "O_NOFOLLOW", "O_NONBLOCK")) and
                 all(operation in os.supports_dir_fd for operation in
                     (os.open, os.mkdir, os.unlink, os.rename)) and hasattr(os, "getuid"))
    if not supported:
        return False
    try:
        import fcntl
    except ImportError:
        return False
    return hasattr(fcntl, "flock")


def text(value, label, maximum):
    if not isinstance(value, str) or not value.strip() or len(value) > maximum or "\0" in value:
        raise ValueError(label + " must be bounded nonempty text")
    try:
        value.encode("utf-8")
    except UnicodeError as exc:
        raise ValueError(label + " must be valid UTF-8") from exc
    return value


def directory(value):
    """Resolve only an explicit absolute local directory; no implicit workspace."""
    value = text(value, "Directory", 4096)
    path = Path(value)
    if not path.is_absolute():
        raise ValueError("Choose an explicit absolute local directory")
    path = path.resolve(strict=True)
    if not path.is_dir() or not os.access(path, os.R_OK | os.X_OK):
        raise ValueError("Choose an accessible local directory")
    return text(str(path), "Resolved directory", 4096)


def exact(value, allowed, required=()):
    if not isinstance(value, dict) or set(value) - set(allowed) or set(required) - set(value):
        raise ValueError("Missing or unknown navigation fields")


def integer(value, label, minimum, maximum):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(label + " is outside the supported range")
    return value


def _link(info):
    return stat.S_ISLNK(info.st_mode) or getattr(info, "st_reparse_tag", 0) != 0


def _inspection_root(value):
    path = Path(value)
    if not path.is_absolute() or path == Path(path.anchor) or ".." in path.parts:
        raise ValueError("Choose an existing absolute containing project folder.")
    for part in (path, *path.parents):
        if part.name.casefold() in (".systemx", ".systemxp"):
            raise ValueError("Choose the containing project folder rather than its records folder.")
        if _link(part.lstat()):
            raise ValueError("Choose a project folder without links or reparse points in its path.")
        if part != path:
            try:
                (part / ".SYSTEMX").lstat()
            except FileNotFoundError:
                continue
            raise ValueError("Choose the containing project root or its registered child scope.")
    return Path(directory(value))


def _stored_marker_name(root, descriptor, expected):
    """Read the stored spelling when distinct spellings resolve to one inode."""
    if os.name == "nt":
        return (root / ".SYSTEMX").resolve(strict=True).name
    if descriptor is None:
        raise ValueError("The stored spelling of the .SYSTEMX folder could not be verified.")
    child = os.open(".SYSTEMX", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=descriptor)
    try:
        if not os.path.samestat(os.fstat(child), expected):
            raise ValueError("The .SYSTEMX folder changed during detection. Check it again.")
        if sys.platform == "darwin":
            import fcntl
            getpath = getattr(fcntl, "F_GETPATH", None)
            if getpath is not None:
                raw = fcntl.fcntl(child, getpath, b"\0" * 1024)
                return Path(os.fsdecode(raw.split(b"\0", 1)[0])).name
        if sys.platform.startswith("linux"):
            return Path(os.readlink(f"/proc/self/fd/{child}")).name
        raise ValueError("The stored spelling of the .SYSTEMX folder could not be verified.")
    finally:
        os.close(child)


def _inspect_marker(root, descriptor):
    def probe(name):
        try:
            return (os.stat(name, dir_fd=descriptor, follow_symlinks=False)
                    if descriptor is not None else (root / name).lstat())
        except FileNotFoundError:
            return None

    canonical = probe(".SYSTEMX")
    if canonical is not None and (_link(canonical) or not stat.S_ISDIR(canonical.st_mode)):
        raise ValueError("The .SYSTEMX path must be a real directory. Check the folder before setup.")
    equivalent_lookup = False
    for name in _SYSTEMX_SPELLINGS:
        if name == ".SYSTEMX":
            continue
        entry = probe(name)
        if entry is None:
            continue
        if canonical is not None and os.path.samestat(canonical, entry):
            equivalent_lookup = True
            continue
        if canonical is not None and name == ".systemx" and stat.S_ISLNK(entry.st_mode):
            link = (os.readlink(name, dir_fd=descriptor) if descriptor is not None and os.readlink in os.supports_dir_fd
                    else os.readlink(root / name))
            if link == ".SYSTEMX":
                continue
        raise ValueError("A case variant of .SYSTEMX exists. Resolve its spelling before setup.")
    if equivalent_lookup and _stored_marker_name(root, descriptor, canonical) != ".SYSTEMX":
        raise ValueError("The existing folder uses a different spelling. The canonical name is .SYSTEMX.")
    if canonical is not None and not os.access(root / ".SYSTEMX", os.R_OK | os.X_OK):
        raise ValueError("The .SYSTEMX directory is inaccessible.")
    current = probe(".SYSTEMX")
    if (canonical is None) != (current is None) or canonical is not None and not os.path.samestat(canonical, current):
        raise ValueError("The .SYSTEMX folder changed during detection. Check it again.")
    return "present" if canonical is not None else "absent"


def inspect_folder(payload):
    """Detect one fixed folder marker without binding or reading project data."""
    exact(payload, ("path",), ("path",))
    value = text(payload["path"], "Project folder", 4096)
    result = {"path": value}
    descriptor = None
    try:
        root = _inspection_root(value)
        if (os.name == "posix" and hasattr(os, "O_DIRECTORY") and hasattr(os, "O_NOFOLLOW")
                and os.stat in os.supports_dir_fd and os.open in os.supports_dir_fd):
            descriptor = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        result["state"] = _inspect_marker(root, descriptor)
        if descriptor is not None and not os.path.samestat(root.lstat(), os.fstat(descriptor)):
            raise ValueError("The selected folder changed during detection. Check it again.")
    except ValueError as exc:
        result.update(state="blocked", reason=str(exc))
    except (OSError, RuntimeError):
        result.update(state="blocked", reason="The selected folder could not be checked safely. Choose an accessible local folder.")
    finally:
        if descriptor is not None:
            os.close(descriptor)
    return {"folderStatus": result}


def catalog(projects, source_label, observed_at, coverage):
    """Bound provider observations; names/flags remain unverified display data."""
    if not isinstance(projects, list) or len(projects) > MAX_PROJECTS:
        raise ValueError("Publish at most 100 local projects")
    source_label = text(source_label, "Catalog source", 120)
    observed_at = text(observed_at, "Observation time", 64)
    try:
        observed = datetime.fromisoformat(observed_at.replace("Z", "+00:00"))
        if observed.tzinfo is None:
            raise ValueError("Observation time must include its timezone")
        age = (datetime.now(timezone.utc) - observed).total_seconds()
        if age < -60 or age > 300:
            raise ValueError("Publish a fresh catalog observed within five minutes")
    except (ValueError, OverflowError) as exc:
        raise ValueError("Publish a fresh ISO-8601 observation time with timezone") from exc
    exact(coverage, ("recentThreadLimit",), ("recentThreadLimit",))
    if coverage["recentThreadLimit"] != 50 or type(coverage["recentThreadLimit"]) is not int:
        raise ValueError("Catalog coverage must state the bounded 50 recent-thread query")
    result = []
    identifiers, paths = set(), set()
    for project in projects:
        exact(project, ("projectId", "label", "path", "pinned", "active"),
              ("projectId", "label", "path", "pinned", "active"))
        identifier = text(project["projectId"], "Project ID", 160)
        label = text(project["label"], "Project label", 160)
        path = directory(project["path"])
        if type(project["pinned"]) is not bool or type(project["active"]) is not bool:
            raise ValueError("Pinned and active observations must be booleans")
        path_key = os.path.normcase(path)
        if identifier in identifiers or path_key in paths:
            raise ValueError("Duplicate project IDs or directories are unsupported")
        identifiers.add(identifier)
        paths.add(path_key)
        result.append({"projectId": identifier, "label": label, "path": path,
                       "pinned": project["pinned"], "active": project["active"]})
    return {"projects": result, "sourceLabel": source_label, "observedAt": observed.isoformat(),
            "publishedAt": datetime.now(timezone.utc).isoformat(), "hostId": "local",
            "coverage": {"recentThreadLimit": 50, "activeDefinition": "active-local-thread-in-recent-50",
                         "pinnedDefinition": "pinned-project-section"}}


def browse(payload):
    exact(payload, ("path", "offset", "limit"))
    path = directory(payload.get("path", str(Path.home())))
    offset = integer(payload.get("offset", 0), "Page offset", 0, 450)
    limit = integer(payload.get("limit", 40), "Page size", 1, 50)
    entries = []
    # Bound iteration itself, including ordinary files and hidden entries. A
    # directory with millions of files must not become an unbounded scan just
    # because only a few entries happen to be directories.
    with os.scandir(path) as scanner:
        for index, entry in enumerate(scanner):
            if index >= MAX_SCAN:
                raise ValueError("Directory exceeds the 2048-entry scan limit; enter a narrower directory")
            if entry.is_dir(follow_symlinks=False):
                try:
                    name = text(entry.name, "Folder name", 255)
                except ValueError:
                    continue
                entries.append({"name": name, "path": str(Path(path) / name)})
    entries.sort(key=lambda item: (item["name"].casefold(), item["name"]))
    selected = entries[offset:offset + limit]
    next_offset = offset + limit
    next_offset = next_offset if next_offset < len(entries) and next_offset <= 450 else None
    anchor = Path(path).parent
    locations = [{"name": "Home", "path": str(Path.home())},
                 {"name": "Filesystem", "path": str(Path(path).anchor)}]
    if os.name == "posix" and Path("/Volumes").is_dir():
        locations.append({"name": "Volumes", "path": "/Volumes"})
    if hasattr(os, "listdrives"):
        locations.extend({"name": drive, "path": drive} for drive in os.listdrives()[:26])
    return {"browser": {"path": path, "parent": str(anchor) if str(anchor) != path else None,
                        "entries": selected, "offset": offset, "limit": limit, "total": len(entries),
                        "nextOffset": next_offset, "locations": locations, "scanLimit": MAX_SCAN,
                        "pageLimitReached": len(entries) > offset + limit and next_offset is None}}


class NavigationStore:
    """Three-slot navigation with guarded files or process-only memory.

    Unsupported platforms share memory between panels in this plugin process
    for the same lexical state directory. They never read or write an unguarded
    preference file; process exit discards their shortcuts and catalog.
    """
    def __init__(self, state_dir):
        self.state_dir = Path(state_dir)
        self._persistent = guarded_persistence_available()
        # Lexical normalization deliberately does not resolve links or probe
        # the state directory. Memory mode must not touch its disk contents.
        self._memory_key = os.path.normcase(os.path.abspath(os.path.expanduser(os.fspath(state_dir))))

    def storage(self):
        if self._persistent:
            return {"kind": "private-file", "persistent": True,
                    "sharedWithinProcess": True, "resetOnProcessExit": False}
        return {"kind": "memory", "persistent": False,
                "sharedWithinProcess": True, "resetOnProcessExit": True,
                "reason": "Guarded private-file storage is unavailable; navigation lasts only in this local plugin process."}

    def _result(self, value):
        return {"saved": copy.deepcopy(value["saved"]), "catalog": copy.deepcopy(value["catalog"]),
                "recent": copy.deepcopy(value.get("recent", [])),
                "navigationStorage": self.storage()}

    @staticmethod
    def empty():
        return {"schemaVersion": 2, "saved": [None, None, None], "catalog": None, "recent": []}

    @staticmethod
    def _upgrade(value):
        """Upgrade private v1 preferences in memory, with no write on a read."""
        NavigationStore._validate(value)
        if value["schemaVersion"] == 1:
            return {**copy.deepcopy(value), "schemaVersion": 2, "recent": []}
        return value

    @staticmethod
    def _secure_file(descriptor):
        info = os.fstat(descriptor)
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.getuid()
                or stat.S_IMODE(info.st_mode) != 0o600):
            raise ValueError("Navigation preferences require private owned regular files")

    @contextmanager
    def _guard(self, write=False):
        if not self._persistent:
            raise ValueError("Private navigation persistence is unavailable on this platform")
        import fcntl
        base = navigation = lock = None
        with _STORE_LOCK:
            try:
                if write:
                    self.state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
                try:
                    base = os.open(self.state_dir, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
                except FileNotFoundError:
                    if not write:
                        yield None
                        return
                    raise
                if write:
                    try:
                        os.mkdir("navigation", mode=0o700, dir_fd=base)
                    except FileExistsError:
                        pass
                try:
                    navigation = os.open("navigation", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=base)
                except FileNotFoundError:
                    if not write:
                        yield None
                        return
                    raise
                info = os.fstat(navigation)
                if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
                    raise ValueError("Navigation directory must be private and owned by this user")
                lock = os.open("preferences.lock", os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK | (os.O_CREAT if write else 0),
                               0o600, dir_fd=navigation)
                self._secure_file(lock)
                deadline = time.monotonic() + 2
                while True:
                    try:
                        fcntl.flock(lock, (fcntl.LOCK_EX if write else fcntl.LOCK_SH) | fcntl.LOCK_NB)
                        break
                    except BlockingIOError:
                        if time.monotonic() >= deadline:
                            raise ValueError("Private directory preferences are busy; retry the explicit action")
                        time.sleep(0.01)
                yield navigation
            finally:
                for descriptor in (lock, navigation, base):
                    if descriptor is not None:
                        os.close(descriptor)

    def _load(self, descriptor):
        if descriptor is None:
            return self.empty()
        try:
            source = os.open("preferences.json", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=descriptor)
        except FileNotFoundError:
            return self.empty()
        try:
            self._secure_file(source)
            with os.fdopen(source, "rb", closefd=False) as stream:
                raw = stream.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                raise ValueError("Navigation preferences exceed the supported bound")
            value = json.loads(raw)
            return self._upgrade(value)
        finally:
            os.close(source)

    @staticmethod
    def _validate(value):
        # Revalidate persisted display-only data without probing formerly saved
        # paths: disconnected volumes must remain removable in the GUI.
        if not isinstance(value, dict) or type(value.get("schemaVersion")) is not int:
            raise ValueError("Unsupported navigation preferences")
        fields = ("schemaVersion", "saved", "catalog")
        if value["schemaVersion"] == 2:
            fields += ("recent",)
        exact(value, fields, fields)
        if value["schemaVersion"] not in (1, 2) or not isinstance(value["saved"], list) or len(value["saved"]) != 3:
            raise ValueError("Unsupported navigation preferences")
        for slot, entry in enumerate(value["saved"], 1):
            if entry is None:
                continue
            exact(entry, ("slot", "path", "label"), ("slot", "path", "label"))
            if type(entry["slot"]) is not int or entry["slot"] != slot:
                raise ValueError("Invalid saved directory slot")
            if not Path(text(entry["path"], "Saved directory", 4096)).is_absolute():
                raise ValueError("Invalid saved directory")
            text(entry["label"], "Saved directory label", 80)
        recent = value.get("recent", [])
        if not isinstance(recent, list) or len(recent) > MAX_RECENT:
            raise ValueError("Unsupported recent project selections")
        selections = set()
        for entry in recent:
            NavigationStore._selection(entry)
            key = (os.path.normcase(entry["path"]), entry["project"])
            if key in selections:
                raise ValueError("Duplicate recent project selections")
            selections.add(key)
        source = value["catalog"]
        if source is not None:
            exact(source, ("projects", "sourceLabel", "observedAt", "publishedAt", "hostId", "coverage"),
                  ("projects", "sourceLabel", "observedAt", "publishedAt", "hostId", "coverage"))
            if source["hostId"] != "local" or not isinstance(source["projects"], list) or len(source["projects"]) > MAX_PROJECTS:
                raise ValueError("Invalid local project catalog")
            for name in ("sourceLabel", "observedAt", "publishedAt"):
                text(source[name], name, 120)
            exact(source["coverage"], ("recentThreadLimit", "activeDefinition", "pinnedDefinition"),
                  ("recentThreadLimit", "activeDefinition", "pinnedDefinition"))
            if source["coverage"] != {"recentThreadLimit": 50, "activeDefinition": "active-local-thread-in-recent-50",
                                     "pinnedDefinition": "pinned-project-section"}:
                raise ValueError("Invalid catalog observation coverage")
            seen_ids, seen_paths = set(), set()
            for entry in source["projects"]:
                exact(entry, ("projectId", "label", "path", "pinned", "active"),
                      ("projectId", "label", "path", "pinned", "active"))
                identifier = text(entry["projectId"], "Project ID", 160)
                text(entry["label"], "Project label", 160)
                path = text(entry["path"], "Project directory", 4096)
                if not Path(path).is_absolute() or type(entry["pinned"]) is not bool or type(entry["active"]) is not bool:
                    raise ValueError("Invalid project catalog record")
                if identifier in seen_ids or os.path.normcase(path) in seen_paths:
                    raise ValueError("Duplicate project catalog records")
                seen_ids.add(identifier)
                seen_paths.add(os.path.normcase(path))

    def read(self):
        if not self._persistent:
            with _STORE_LOCK:
                value = _MEMORY_STORES.get(self._memory_key, self.empty())
                return self._result(self._upgrade(value))
        with self._guard() as descriptor:
            value = self._load(descriptor)
        return self._result(value)

    def _write(self, mutate, before_commit=None):
        if not self._persistent:
            with _STORE_LOCK:
                original = _MEMORY_STORES.get(self._memory_key)
                value = copy.deepcopy(self._upgrade(original) if original is not None else self.empty())
                mutate(value)
                # A published candidate belongs to the caller. Detach it before
                # validation and the final nonce callback so neither can alter
                # the exact bounded snapshot that this transaction commits.
                value = copy.deepcopy(value)
                self._validate(value)
                raw = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
                if len(raw) > MAX_BYTES:
                    raise ValueError("Navigation preferences exceed the supported bound")
                if before_commit:
                    before_commit()
                # The final nonce guard may re-enter navigation. A nested
                # transaction must never be silently lost by this commit.
                if _MEMORY_STORES.get(self._memory_key) is not original:
                    raise ValueError("Navigation changed during its commit guard; retry the explicit action")
                _MEMORY_STORES[self._memory_key] = copy.deepcopy(value)
                return self._result(value)
        with self._guard(write=True) as descriptor:
            value = self._load(descriptor)
            mutate(value)
            self._validate(value)
            raw = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
            if len(raw) > MAX_BYTES:
                raise ValueError("Navigation preferences exceed the supported bound")
            temporary = ".preferences-" + secrets.token_hex(12)
            output = None
            try:
                output = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=descriptor)
                with os.fdopen(output, "wb", closefd=False) as stream:
                    stream.write(raw)
                    stream.flush()
                    os.fsync(output)
                os.close(output)
                output = None
                if before_commit:
                    before_commit()
                os.replace(temporary, "preferences.json", src_dir_fd=descriptor, dst_dir_fd=descriptor)
                os.fsync(descriptor)
            finally:
                if output is not None:
                    os.close(output)
                try:
                    os.unlink(temporary, dir_fd=descriptor)
                except FileNotFoundError:
                    pass
        return self._result(value)

    def save(self, payload):
        exact(payload, ("slot", "path", "label"), ("slot", "path"))
        slot = integer(payload["slot"], "Saved directory slot", 1, 3)
        path = directory(payload["path"])
        label = text(payload.get("label", Path(path).name or path), "Saved directory label", 80)
        return self._write(lambda value: value["saved"].__setitem__(slot - 1, {"slot": slot, "path": path, "label": label}))

    def remove(self, payload):
        exact(payload, ("slot",), ("slot",))
        slot = integer(payload["slot"], "Saved directory slot", 1, 3)
        return self._write(lambda value: value["saved"].__setitem__(slot - 1, None))

    def publish(self, value, before_commit):
        def update(preferences):
            existing = preferences["catalog"]
            if existing and datetime.fromisoformat(existing["observedAt"]) > datetime.fromisoformat(value["observedAt"]):
                raise ValueError("A newer catalog observation is already saved; refresh before publishing")
            preferences["catalog"] = value
        return self._write(update, before_commit)

    @staticmethod
    def _selection(entry):
        """Validate display-only history without probing disconnected folders."""
        exact(entry, ("path", "label", "project", "selectedAt", "source"),
              ("path", "label", "project", "selectedAt", "source"))
        if not Path(text(entry["path"], "Recent directory", 4096)).is_absolute():
            raise ValueError("Recent project selection needs an absolute directory")
        text(entry["label"], "Recent project label", 160)
        project = entry["project"]
        if project is not None:
            text(project, "Recent registered child", 80)
            if (not re.fullmatch(r"[A-Za-z](?:[A-Za-z0-9 _-]{0,78}[A-Za-z0-9])?", project)
                    or project.casefold() in {"root", "con", "prn", "aux", "nul"}
                    or re.fullmatch(r"(?:com|lpt)[1-9]", project, re.I)):
                raise ValueError("Use an exact registered child name")
        if not isinstance(entry["source"], str) or entry["source"] not in SELECTION_SOURCES:
            raise ValueError("Unknown recent project selection source")
        stamp = text(entry["selectedAt"], "Selection time", 64)
        try:
            observed = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
            if observed.tzinfo is None:
                raise ValueError("Selection time must include its timezone")
        except (ValueError, OverflowError) as exc:
            raise ValueError("Selection time must be ISO-8601 with timezone") from exc

    def remember(self, path, *, project=None, source="manual-selection"):
        """Remember an already validated explicit selection, never bind a scope.

        Only the server calls this after a successful controller selection.
        Reopening a suggestion must still pass Controller's current root and
        child guards. History is private navigation data, not desktop focus.
        """
        path = text(path, "Recent directory", 4096)
        entry = {"path": path, "label": (Path(path).name or path)[:160], "project": project,
                 "selectedAt": datetime.now(timezone.utc).isoformat(), "source": source}
        self._selection(entry)
        def update(value):
            key = (os.path.normcase(path), project)
            value["recent"] = [entry] + [row for row in value["recent"]
                if (os.path.normcase(row["path"]), row["project"]) != key][:MAX_RECENT - 1]
        return self._write(update)
