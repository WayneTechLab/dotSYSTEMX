"""CLI adapter for stable public project identity; no implicit discovery."""
import importlib.util
from pathlib import Path
import sys

import project_memory


def _identity_source():
    # The CLI preloads this exact helper under a fixed alias. Programmatic
    # imports (including project_workspaces) need the same explicit source
    # loader rather than a sys.path import or cached target bytecode.
    if "systemx_identity" in sys.modules:
        return sys.modules["systemx_identity"]
    source = Path(__file__).resolve().parent.parent / "identity.py"
    spec = importlib.util.spec_from_file_location("systemx_identity", source)
    if spec is None:
        raise ImportError("Cannot load the adjacent SYSTEMX identity helper")
    module = importlib.util.module_from_spec(spec)
    sys.modules["systemx_identity"] = module
    try:
        exec(compile(source.read_bytes(), str(source), "exec"), module.__dict__)
    except BaseException:
        if sys.modules.get("systemx_identity") is module:
            sys.modules.pop("systemx_identity", None)
        raise
    return module


identity = _identity_source()

COMMANDS = {"identity"}
REQUIRED = ("identity.py", "scripts/project_identity.py", "tests/test_identity.py",
            "SYS_ID/README.md", "SYS_ID/schema.json")

read = identity.read
validate_optional = identity.validate_optional
validate_template = identity.validate_template
lineage = identity.lineage


def add_cli(subparsers, scope=lambda command: command):
    parent = subparsers.add_parser("identity", help="stable 48-character public project identity")
    commands = parent.add_subparsers(dest="identity_action", required=True)
    scope(commands.add_parser("status", help="inspect identity without creating it"))
    scope(commands.add_parser("validate", help="validate present identity and bounded retained fork provenance"))
    for name in ("init", "fork"):
        command = scope(commands.add_parser(name, help="preview identity " + name + "; --apply writes"))
        command.add_argument("--apply", action="store_true")
        command.add_argument("--expected-sha256", required=name == "fork",
                             help="exact reviewed identity digest, or absent for first initialization")


def dispatch(root, defaults, args):
    action = args.identity_action
    if action == "status":
        return read(root)
    if action == "validate":
        return validate_optional(root)
    function = identity.ensure if action == "init" else identity.fork
    if not args.apply:
        return function(root, apply=False, expected_sha256=args.expected_sha256)
    with project_memory.coordination_lock(root):
        return function(root, apply=True, expected_sha256=args.expected_sha256)
