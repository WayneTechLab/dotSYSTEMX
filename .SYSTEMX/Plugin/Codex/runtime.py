"""SHA-pinned, opt-in SYSTEMX bootstrap runtime; never imports target code."""
from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
from urllib.request import Request, urlopen
import zipfile

VERSION = "1.11.0-beta.4"
URL = "https://codeload.github.com/WayneTechLab/dotSYSTEMX/zip/refs/tags/v" + VERSION
ARCHIVE_SHA256 = "3bf57ef2938815e801c7ca2959c8d9814f952f9a7e2ff8fa39b32fe79fc927de"
MAX_ARCHIVE = 16 * 1024 * 1024
MAX_UNPACKED = 40 * 1024 * 1024
MAX_FILES = 500
MAX_OUTPUT = 2 * 1024 * 1024
_LOCK = threading.RLock()


def _directory(path, create=False):
    raw = Path(path).expanduser().absolute()
    for parent in reversed((raw, *raw.parents)):
        if parent.is_symlink() or (parent.exists() and getattr(parent.lstat(), "st_reparse_tag", 0)):
            raise ValueError("Runtime state must not use links or reparse points")
        if parent.exists() and not parent.is_dir():
            raise ValueError("Runtime state parent is not a directory")
    if create:
        raw.mkdir(parents=True, exist_ok=True, mode=0o700)
    return raw


def _read_regular(path, limit):
    path = Path(path)
    if path.is_symlink():
        raise ValueError("Runtime files must be regular unlinked files")
    descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > limit:
            raise ValueError("Runtime file is linked or exceeds its bound")
        with os.fdopen(descriptor, "rb", closefd=False) as stream:
            raw = stream.read(limit + 1)
        if len(raw) > limit:
            raise ValueError("Runtime file exceeds its bound")
        return raw
    finally:
        os.close(descriptor)


class TrustedRuntime:
    """Cache a reviewed release only after an explicit GUI setup preview."""
    def __init__(self, state_dir):
        self.state_dir = Path(state_dir).expanduser().absolute()
        self.cache = self.state_dir / "reviewed-core" / VERSION
        self.archive = self.cache / "source.zip"
        self.core = self.cache / ".SYSTEMX"

    def status(self):
        return {"prepared": self.archive.is_file() and self.core.is_dir(),
                "pinnedVersion": VERSION, "archiveSha256": ARCHIVE_SHA256,
                "downloadOnRead": False}

    def _inventory(self, raw):
        if hashlib.sha256(raw).hexdigest() != ARCHIVE_SHA256:
            raise ValueError("Downloaded source did not match the reviewed SHA-256")
        result = {}
        total = 0
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            for info in archive.infolist():
                parts = PurePosixPath(info.filename).parts
                if (info.filename.startswith(("/", "\\")) or "\\" in info.filename
                        or ":" in info.filename
                        or any(p in ("", ".", "..") or p.endswith((".", " ")) for p in parts)):
                    raise ValueError("Source archive has a non-portable path")
                mode = info.external_attr >> 16
                if stat.S_ISLNK(mode):
                    raise ValueError("Source archive contains a link")
                if len(parts) < 3 or parts[1] != ".SYSTEMX" or info.is_dir():
                    continue
                if mode and stat.S_IFMT(mode) not in (0, stat.S_IFREG):
                    raise ValueError("Source archive contains a special file")
                relative = "/".join(parts[2:])
                if relative in result or info.file_size > MAX_UNPACKED:
                    raise ValueError("Source archive has duplicate or oversized files")
                total += info.file_size
                if total > MAX_UNPACKED or len(result) >= MAX_FILES:
                    raise ValueError("Source archive exceeds the reviewed extraction bound")
                content = archive.read(info)
                if len(content) != info.file_size:
                    raise ValueError("Source archive entry changed")
                result[relative] = content
        if (result.get("VERSION", b"").decode().strip() != VERSION
                or "manager.py" not in result or "config/distribution.json" not in result):
            raise ValueError("Source archive is not the selected SYSTEMX distribution")
        return result

    def _verify_tree(self, files):
        _directory(self.core)
        if not self.core.is_dir():
            raise ValueError("Reviewed runtime cache root is unavailable")
        actual = set()
        for directory, dirs, names in os.walk(self.core, followlinks=False):
            for name in dirs + names:
                p = Path(directory) / name
                if p.is_symlink() or getattr(p.lstat(), "st_reparse_tag", 0):
                    raise ValueError("Reviewed runtime cache contains a link")
            for name in names:
                path = Path(directory) / name
                relative = path.relative_to(self.core).as_posix()
                actual.add(relative)
                if relative not in files or _read_regular(path, MAX_UNPACKED) != files[relative]:
                    raise ValueError("Reviewed runtime cache changed; recover it before execution")
        if actual != set(files):
            raise ValueError("Reviewed runtime cache inventory is incomplete")

    def prepare(self):
        with _LOCK:
            _directory(self.cache, create=True)
            if not self.archive.exists():
                request = Request(URL, headers={"User-Agent": "SYSTEMX-Codex-Setup/0.1"})
                with urlopen(request, timeout=45) as response:
                    raw = response.read(MAX_ARCHIVE + 1)
                if len(raw) > MAX_ARCHIVE:
                    raise ValueError("Reviewed source download exceeded 16 MiB")
                self._inventory(raw)
                fd, temporary = tempfile.mkstemp(prefix="source-", suffix=".tmp", dir=self.cache)
                try:
                    with os.fdopen(fd, "wb") as stream:
                        stream.write(raw)
                        stream.flush()
                        os.fsync(stream.fileno())
                    os.replace(temporary, self.archive)
                finally:
                    if os.path.exists(temporary):
                        os.unlink(temporary)
            files = self._inventory(_read_regular(self.archive, MAX_ARCHIVE))
            if not self.core.exists():
                staging = Path(tempfile.mkdtemp(prefix="extract-", dir=self.cache))
                try:
                    for relative, content in files.items():
                        path = staging / relative
                        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                        with path.open("xb") as stream:
                            stream.write(content)
                    os.replace(staging, self.core)
                finally:
                    if staging.exists():
                        shutil.rmtree(staging)
            self._verify_tree(files)
            return self.core

    def run(self, arguments, *, project_commands=False):
        """Arguments come only from fixed SettingsService command builders."""
        core = self.prepare()
        if not isinstance(arguments, list) or any(not isinstance(x, str) or "\x00" in x for x in arguments):
            raise ValueError("Invalid typed runtime arguments")
        with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
            script = core / ("scripts/systemx.py" if project_commands else "manager.py")
            try:
                process = subprocess.run([sys.executable, "-I", "-B", str(script), *arguments],
                                         stdin=subprocess.DEVNULL, stdout=output, stderr=errors,
                                         cwd=core.parent, shell=False, timeout=45, check=False)
            except subprocess.TimeoutExpired as exc:
                raise ValueError("Reviewed SYSTEMX command exceeded its 45 second limit") from exc
            output.seek(0); errors.seek(0)
            raw, error = output.read(MAX_OUTPUT + 1), errors.read(MAX_OUTPUT + 1)
        if len(raw) > MAX_OUTPUT or len(error) > MAX_OUTPUT:
            raise ValueError("Reviewed command output exceeded its bound")
        if process.returncode:
            message = (error or raw).decode("utf-8", errors="replace").strip()
            raise ValueError("Reviewed SYSTEMX command refused: " + message[:2000])
        return raw.decode("utf-8")
