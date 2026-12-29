"""Reviewed bootstrap trust-boundary tests with no network or target execution."""
import hashlib
import importlib.util
import io
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock
import zipfile

PLUGIN = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("_systemx_codex_test_runtime", PLUGIN / "runtime.py")
runtime = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runtime)


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="systemx-codex-runtime-")
        self.base = Path(self.temporary.name).resolve()
        self.subject = runtime.TrustedRuntime(self.base / "plugin-state")
        self.raw = self.archive()
        self.sha = mock.patch.object(runtime, "ARCHIVE_SHA256", hashlib.sha256(self.raw).hexdigest())
        self.sha.start()
        self.addCleanup(self.sha.stop)

    def tearDown(self):
        self.temporary.cleanup()

    @staticmethod
    def archive(extra=(), omit=()):
        entries = [("release/.SYSTEMX/" + name, content, stat.S_IFREG | 0o600) for name, content in (
            ("VERSION", runtime.VERSION.encode()),
            ("manager.py", b"# trusted fixture: never execute\n"),
            ("config/distribution.json", b"{}\n"),
            ("scripts/systemx.py", b"# trusted fixture: never execute\n")) if name not in omit]
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as archive:
            for name, content, mode in [*entries, *extra]:
                info = zipfile.ZipInfo(name)
                info.create_system = 3
                info.external_attr = mode << 16
                archive.writestr(info, content)
        return stream.getvalue()

    def inventory(self, raw):
        with mock.patch.object(runtime, "ARCHIVE_SHA256", hashlib.sha256(raw).hexdigest()):
            return self.subject._inventory(raw)

    def prepare(self):
        with mock.patch.object(runtime, "urlopen", return_value=io.BytesIO(self.raw)) as fetch:
            core = self.subject.prepare()
        return core, fetch

    def test_status_is_local_metadata_only_and_never_downloads(self):
        with mock.patch.object(runtime, "urlopen", side_effect=AssertionError("status must not fetch")), \
             mock.patch.object(runtime.subprocess, "run", side_effect=AssertionError("status must not execute")):
            result = self.subject.status()
        self.assertFalse(result["prepared"])
        self.assertFalse(result["downloadOnRead"])
        self.assertEqual(result["pinnedVersion"], runtime.VERSION)
        self.assertEqual(result["archiveSha256"], hashlib.sha256(self.raw).hexdigest())
        self.assertFalse(self.subject.state_dir.exists())

    @unittest.skipUnless(hasattr(os, "mkfifo"), "POSIX FIFO protection")
    def test_cached_fifo_is_rejected_without_blocking_the_control_process(self):
        fifo = self.base / "source.zip"
        os.mkfifo(fifo)
        code = (
            "import importlib.util,sys\n"
            "spec=importlib.util.spec_from_file_location('trusted_runtime',sys.argv[1])\n"
            "module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)\n"
            "try: module._read_regular(sys.argv[2],1024)\n"
            "except ValueError: sys.exit(0)\n"
            "sys.exit(1)\n"
        )
        result = subprocess.run([sys.executable, "-I", "-B", "-c", code,
                                 str(PLUGIN / "runtime.py"), str(fifo)],
                                capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_prepare_fetches_fixed_release_once_and_reuses_verified_bytes(self):
        core, fetch = self.prepare()
        request = fetch.call_args.args[0]
        self.assertEqual(request.full_url, runtime.URL)
        self.assertTrue(request.full_url.startswith("https://codeload.github.com/WayneTechLab/dotSYSTEMX/"))
        self.assertEqual(fetch.call_args.kwargs, {"timeout": 45})
        self.assertEqual((core / "VERSION").read_text(), runtime.VERSION)
        self.assertEqual((core / "manager.py").read_bytes(), b"# trusted fixture: never execute\n")
        with mock.patch.object(runtime, "urlopen", side_effect=AssertionError("verified cache must not refetch")):
            self.assertEqual(self.subject.prepare(), core)
        self.assertEqual(list(self.subject.cache.glob("extract-*")), [])
        self.assertEqual(list(self.subject.cache.glob("source-*.tmp")), [])

    def test_wrong_sha_download_is_refused_before_cache_publication(self):
        with mock.patch.object(runtime, "urlopen", return_value=io.BytesIO(self.raw + b"tampered")):
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                self.subject.prepare()
        self.assertFalse(self.subject.archive.exists())
        self.assertFalse(self.subject.core.exists())

    def test_download_limit_is_enforced_before_archive_parsing(self):
        with mock.patch.object(runtime, "MAX_ARCHIVE", 64), \
             mock.patch.object(runtime, "urlopen", return_value=io.BytesIO(self.raw)):
            with self.assertRaisesRegex(ValueError, "download exceeded"):
                self.subject.prepare()
        self.assertFalse(self.subject.archive.exists())

    def test_archive_refuses_traversal_drive_paths_links_and_special_files(self):
        candidates = [
            ("release/.SYSTEMX/../escape", stat.S_IFREG | 0o600),
            ("/release/.SYSTEMX/escape", stat.S_IFREG | 0o600),
            ("release/.SYSTEMX/dir\\escape", stat.S_IFREG | 0o600),
            ("release/.SYSTEMX/C:/escape", stat.S_IFREG | 0o600),
            ("release/.SYSTEMX/link", stat.S_IFLNK | 0o700),
            ("release/.SYSTEMX/device", stat.S_IFCHR | 0o600),
        ]
        for name, mode in candidates:
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    self.inventory(self.archive([(name, b"payload", mode)]))

    def test_archive_inventory_required_identity_and_extraction_bounds(self):
        with self.assertRaises(ValueError):
            self.inventory(self.archive(omit=("manager.py",)))
        with mock.patch.object(runtime, "MAX_FILES", 3):
            with self.assertRaisesRegex(ValueError, "extraction bound"):
                self.inventory(self.raw)
        with mock.patch.object(runtime, "MAX_UNPACKED", 16):
            with self.assertRaises(ValueError):
                self.inventory(self.raw)

    def test_changed_archive_or_extracted_code_never_reaches_execution(self):
        core, _ = self.prepare()
        (core / "manager.py").write_text("raise AssertionError('untrusted')\n")
        with mock.patch.object(runtime.subprocess, "run") as execute, \
             mock.patch.object(runtime, "urlopen", side_effect=AssertionError("tamper must not trigger refetch")):
            with self.assertRaisesRegex(ValueError, "cache changed"):
                self.subject.run(["status"])
            execute.assert_not_called()
        self.subject.archive.write_bytes(self.raw + b"changed")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            self.subject.prepare()

    def test_extra_and_missing_cache_files_are_refused(self):
        core, _ = self.prepare()
        (core / "unexpected.py").write_text("# unreviewed\n")
        with self.assertRaisesRegex(ValueError, "cache changed"):
            self.subject.prepare()
        (core / "unexpected.py").unlink()
        (core / "manager.py").unlink()
        with self.assertRaisesRegex(ValueError, "inventory is incomplete"):
            self.subject.prepare()

    def test_symlinked_cache_root_and_descendant_are_refused(self):
        core, _ = self.prepare()
        original = self.base / "copied-reviewed-core"
        core.rename(original)
        try:
            core.symlink_to(original, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("platform does not permit symlink creation")
        with self.assertRaises(ValueError):
            self.subject.prepare()
        core.unlink()
        original.rename(core)
        (core / "manager.py").unlink()
        (core / "manager.py").symlink_to(core / "scripts/systemx.py")
        with self.assertRaises(ValueError):
            self.subject.prepare()

    def test_hardlinked_cache_file_is_refused(self):
        core, _ = self.prepare()
        original = self.base / "same-bytes.py"
        original.write_bytes((core / "manager.py").read_bytes())
        (core / "manager.py").unlink()
        os.link(original, core / "manager.py")
        with self.assertRaises(ValueError):
            self.subject.prepare()

    def test_state_parent_symlink_is_refused_without_download(self):
        actual = self.base / "actual-state"
        actual.mkdir()
        linked = self.base / "linked-state"
        try:
            linked.symlink_to(actual, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("platform does not permit symlink creation")
        with mock.patch.object(runtime, "urlopen") as fetch:
            with self.assertRaises(ValueError):
                runtime.TrustedRuntime(linked).prepare()
            fetch.assert_not_called()

    def test_subprocess_has_fixed_interpreter_script_and_no_shell_or_stdin(self):
        core = self.base / "fixture-core"
        arguments = ["status", "literal $(no-command); value"]

        def execute(argv, **options):
            options["stdout"].write(b'{"ok":true}\n')
            return SimpleNamespace(returncode=0)

        with mock.patch.object(self.subject, "prepare", return_value=core), \
             mock.patch.object(runtime.subprocess, "run", side_effect=execute) as invoke:
            self.assertEqual(self.subject.run(arguments), '{"ok":true}\n')
            self.assertEqual(invoke.call_args.args[0], [sys.executable, "-I", "-B", str(core / "manager.py"), *arguments])
            options = invoke.call_args.kwargs
            self.assertIs(options["shell"], False)
            self.assertEqual(options["stdin"], subprocess.DEVNULL)
            self.assertEqual(options["cwd"], core.parent)
            self.assertEqual(options["timeout"], 45)
            self.assertIs(options["check"], False)
            self.subject.run(["projects", "status"], project_commands=True)
            self.assertEqual(invoke.call_args.args[0][3], str(core / "scripts/systemx.py"))

    def test_invalid_runtime_arguments_never_spawn(self):
        with mock.patch.object(self.subject, "prepare", return_value=self.base / "fixture-core"), \
             mock.patch.object(runtime.subprocess, "run") as invoke:
            for value in ("status", [1], ["bad\x00value"], None):
                with self.subTest(value=value):
                    with self.assertRaises(ValueError):
                        self.subject.run(value)
            invoke.assert_not_called()

    def test_timeout_and_bounded_process_failures_are_tool_errors(self):
        with mock.patch.object(self.subject, "prepare", return_value=self.base / "fixture-core"), \
             mock.patch.object(runtime.subprocess, "run", side_effect=subprocess.TimeoutExpired("fixture", 45)):
            with self.assertRaises(ValueError):
                self.subject.run(["status"])

        def fail(argv, **options):
            options["stderr"].write(b"bounded explanation")
            return SimpleNamespace(returncode=2)

        with mock.patch.object(self.subject, "prepare", return_value=self.base / "fixture-core"), \
             mock.patch.object(runtime.subprocess, "run", side_effect=fail):
            with self.assertRaisesRegex(ValueError, "bounded explanation"):
                self.subject.run(["status"])

        def oversized(argv, **options):
            options["stdout"].write(b"x" * 17)
            return SimpleNamespace(returncode=0)

        with mock.patch.object(self.subject, "prepare", return_value=self.base / "fixture-core"), \
             mock.patch.object(runtime, "MAX_OUTPUT", 16), \
             mock.patch.object(runtime.subprocess, "run", side_effect=oversized):
            with self.assertRaisesRegex(ValueError, "output exceeded"):
                self.subject.run(["status"])


if __name__ == "__main__":
    unittest.main()
