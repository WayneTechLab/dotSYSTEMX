#!/usr/bin/env python3
"""Standalone SYSTEMX tools. Python standard library only; no shell evaluation."""

import sys
if __name__ == "__main__" and not sys.flags.isolated:
    _bootstrap_os = sys.modules.get("os")
    if _bootstrap_os is None or not sys.executable:
        sys.exit("SYSTEMX requires Python's initialized OS module to enter isolated mode")
    try:
        _argv = [sys.executable, "-I", "-B", __file__, *sys.argv[1:]]
        if _bootstrap_os.name == "nt":
            # Windows' CRT execv can split a script path with spaces and return
            # success before the replacement Python process reports an error.
            # Import subprocess only from the interpreter's trusted stdlib.
            _base = _bootstrap_os.path.normcase(_bootstrap_os.path.realpath(sys.base_prefix))
            _stdlib = []
            for _entry in sys.path:
                if not _entry:
                    continue
                try:
                    _real = _bootstrap_os.path.normcase(_bootstrap_os.path.realpath(_entry))
                    if (_bootstrap_os.path.commonpath((_base, _real)) == _base
                            and "site-packages" not in _real.lower().split(_bootstrap_os.sep)):
                        _stdlib.append(_entry)
                except (OSError, ValueError):
                    pass
            sys.path[:] = _stdlib
            import subprocess as _bootstrap_subprocess
            sys.exit(_bootstrap_subprocess.call(_argv))
        _bootstrap_os.execv(sys.executable, _argv)
    except OSError as error:
        sys.exit("SYSTEMX could not enter isolated mode: " + str(error))

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
from urllib.parse import unquote, urlsplit

# Inspection commands must not create bytecode files in a copied distribution.
if __name__ == "__main__":
    sys.dont_write_bytecode = True
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
DEFAULTS = Path(__file__).resolve().parent.parent
SCRIPTS = Path(__file__).resolve().parent


def _load_local(name, path):
    """Load a named source file without searching local paths or reading pyc."""
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None:
        raise ImportError("Cannot load SYSTEMX helper: " + name)
    module = importlib.util.module_from_spec(spec)
    previous = sys.modules.get(name)
    sys.modules[name] = module
    try:
        exec(compile(path.read_bytes(), str(path), "exec"), module.__dict__)
    except BaseException:
        if previous is None:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = previous
        raise
    return module


if __name__ == "__main__":
    # Child workspaces import "systemx" lazily for config validation.
    sys.modules["systemx"] = sys.modules["__main__"]
for _name, _path in (
        ("systemx_paths", DEFAULTS / "systemx_paths.py"),
        ("versions", DEFAULTS / "versions.py"),
        ("systemx_identity", DEFAULTS / "identity.py"),
        ("project_memory", SCRIPTS / "project_memory.py"),
        ("project_identity", SCRIPTS / "project_identity.py"),
        ("human_events", SCRIPTS / "human_events.py"),
        ("agent_standards", SCRIPTS / "agent_standards.py"),
        ("project_workspaces", SCRIPTS / "project_workspaces.py"),
        ("agent_x", SCRIPTS / "agent_x.py"),
        ("agent_y", SCRIPTS / "agent_y.py"),
        ("agent_z", SCRIPTS / "agent_z.py"),
        ("autobots", SCRIPTS / "autobots.py"),
        ("agent_beta", SCRIPTS / "agent_beta.py"),
        ("security_agent1", SCRIPTS / "security_agent1.py"),
        ("agenda_access", SCRIPTS / "agenda_access.py"),
        ("session_service", SCRIPTS / "session_service.py"),
        ("session_settings", SCRIPTS / "session_settings.py"),
        ("release_counters", SCRIPTS / "release_counters.py"),
        ("data_tools", SCRIPTS / "data_tools.py"),
        ("root_coordination", SCRIPTS / "root_coordination.py"),
        ("agent_guide_bridge", SCRIPTS / "agent_guide_bridge.py"),
        ("onboarding", SCRIPTS / "onboarding.py")):
    _load_local(_name, _path)

import project_memory
import project_identity
import human_events
from systemx_paths import inspect_layout, lowercase_alias, record_directory
from versions import version_id
import project_workspaces
import agent_standards
import autobots
import agent_beta
import security_agent1
import agenda_access
import session_service
import session_settings
import release_counters
import data_tools
import root_coordination
import agent_guide_bridge
import onboarding

SYSTEMX = DEFAULTS
PROJECT_ROOT = SYSTEMX.parent
# Keep the optional adapter payload explicit so local GUI state and build caches
# cannot enter a portable template through a recursive directory scan.
PLUGIN_REQUIRED = (
    "Plugin/README.md", "Plugin/ADAPTERS.json",
    "Plugin/Codex/.codex-plugin/plugin.json", "Plugin/Codex/LICENSE",
    "Plugin/Codex/README.md", "Plugin/Codex/RESEARCH.md",
    "Plugin/Codex/plugin.json", "Plugin/Codex/mcp.json",
    "Plugin/Codex/assets/icon.png", "Plugin/Codex/assets/icon-light.png", "Plugin/Codex/assets/icon-dark.png",
    "Plugin/Codex/assets/toolbar.svg",
    "Plugin/Codex/control.py", "Plugin/Codex/navigation.py",
    "Plugin/Codex/runtime.py", "Plugin/Codex/settings.py", "Plugin/Codex/server.py",
    "Plugin/Codex/commands.py", "Plugin/Codex/lifecycle.py", "Plugin/Codex/recipes.py",
    "Plugin/Codex/creation.py",
    "Plugin/Codex/agent_records.py", "Plugin/Codex/workers.py",
    "Plugin/Codex/project_records.py", "Plugin/Codex/tests/test_project_records.py",
    "Plugin/Codex/references.py", "Plugin/Codex/coordination.py",
    "Plugin/Codex/skills/systemx-control/SKILL.md",
    "Plugin/Codex/tests/test_control.py", "Plugin/Codex/tests/test_runtime.py",
    "Plugin/Codex/tests/test_settings.py", "Plugin/Codex/tests/test_server.py",
    "Plugin/Codex/tests/test_navigation.py",
    "Plugin/Codex/tests/test_commands.py", "Plugin/Codex/tests/test_lifecycle.py", "Plugin/Codex/tests/test_recipes.py",
    "Plugin/Codex/tests/test_creation.py",
    "Plugin/Codex/tests/test_agent_records.py", "Plugin/Codex/tests/test_workers.py",
    "Plugin/Codex/tests/test_references.py", "Plugin/Codex/tests/test_coordination.py",
    "Plugin/Codex/web/index.html", "Plugin/Codex/web/app.css",
    "Plugin/Codex/web/app.js", "Plugin/Codex/web/panels.js",
)
REQUIRED = (
    ".gitignore", ".gitattributes", "README.md", "STANDARD.md", "LICENSE", "VERSION",
    "CHANGELOG.md", "SOURCE.json", "SYSTEMX.sh", "WSG-MENU.sh",
    "config/project.example.json", "docs/SETUP.md", "docs/DEVELOPMENT.md",
    "docs/ACCESS-AND-MAP.md", "GLOBAL/ACCESS-MATRIX.md", "GLOBAL/ACCESS-MATRIX.xlsx", "PLAN/MAP.md",
    "docs/SECURITY.md", "docs/QUALITY.md", "docs/OPERATIONS.md",
    "AI/README.md", "AI/AGENT-MESH-STANDARD.md", "AI/agent-mesh.schema.json",
    "AI/TOOLCALLING-AND-BROWSER-AUTOMATION.md",
    "AI/EXTERNAL-SERVICE-CONNECTOR-STANDARD.md", "AI/RECOVERY-PLAYBOOK.md",
    "templates/PROJECT-BRIEF.md", "templates/ARCHITECTURE.md",
    "templates/DECISION.md", "templates/TASK.md", "templates/HANDOFF.md",
    "templates/RELEASE.md", "scripts/systemx.py", "scripts/validate.sh",
    "scripts/quality-check.sh", "tests/test_systemx.py",
    "FORMAT.md", "config/template-records.json",
    "__init__.py", "__main__.py", "cli.py", "manager.py", "INSTALL.sh", "INSTALL.ps1", "SYSTEMX.ps1",
    "config/distribution.json", "config/profiles.json", "scripts/release.py", "tests/test_manager.py",
    "scripts/release_counters.py", "tests/test_release_counters.py", "docs/RELEASE-COUNTERS.md",
    "profiles/project.md", "profiles/directory.md", "profiles/drive.md", "profiles/chat.md",
    "docs/INSTALLATION.md", "docs/LIBRARY.md", "docs/EXACT-CASE.md", "systemx_paths.py", "tests/test_paths.py",
    "lifecycle.py", "tests/test_lifecycle.py", "docs/FIRST-RUN.md", "docs/UNINSTALL.md",
    "Setup/README.md", "Uninstall/README.md",
    "docs/TECHNICAL-GUIDE.md", "docs/STACK-GUIDE.md", "docs/ABOUT.md", "docs/EFFICIENCY.md",
    "versions.py", "tests/test_versions.py", "docs/RELEASE-POLICY.md",
    "docs/ONE-SHOT-PROJECT.md", "docs/SHARED-WORKSPACES.md", "docs/CLI-TOOLS.md",
    "docs/TOOLCHAIN-IO.md",
    "MEDIA/Infographics/systemx-map-architecture.svg",
    "MEDIA/Infographics/systemx-map-task-cycle.svg",
    "MEDIA/Infographics/systemx-map-governance.svg",
    "MEDIA/Infographics/systemx-map-onboarding.svg",
    "MEDIA/Infographics/systemx-agent-0.svg",
    "MEDIA/Infographics/systemx-agent-x.svg",
    "MEDIA/Infographics/systemx-agent-y.svg",
    "MEDIA/Infographics/systemx-agent-z.svg",
    "MEDIA/Infographics/systemx-agent-alpha.svg",
    "MEDIA/Infographics/systemx-agent-beta.svg",
    "MEDIA/Infographics/systemx-agent-1.svg",
    "MEDIA/Infographics/systemx-atlas.svg",
    "MEDIA/README.md",
    "MEDIA/Reference/ASSETS.json",
    "MEDIA/Reference/visual-guide.md",
    "MEDIA/White-Paper/SYSTEMX-White-Paper.json",
    "MEDIA/White-Paper/SYSTEMX-White-Paper.md",
    "MEDIA/White-Paper/SYSTEMX-White-Paper.pdf",
    "MEDIA/White-Paper/build_current_white_paper.py",
    "docs/AUTOBOT.md", "docs/DATA.md", "docs/AGENT-0-ROSTER.md", "docs/SYS-ID-EVENT-LOG.md",
) + project_memory.REQUIRED + project_identity.REQUIRED + human_events.REQUIRED + project_workspaces.REQUIRED + agent_standards.REQUIRED + autobots.REQUIRED + agent_beta.REQUIRED + security_agent1.REQUIRED + agenda_access.REQUIRED + session_service.REQUIRED + session_settings.REQUIRED + data_tools.REQUIRED + root_coordination.REQUIRED + onboarding.REQUIRED + ("scripts/agent_guide_bridge.py", "tests/test_agent_guide_bridge.py") + PLUGIN_REQUIRED
BLANK_RECORDS = (
    "GLOBAL/CONTEXT.md", "GLOBAL/ACCESS-MATRIX.md",
    "PLAN/MASTER-PLAN.md", "PLAN/MAP.md", "MEMORY/PROJECT.md",
    "AGENTS/agent.0/MEMORY.md", "AGENTS/REGISTRY.json", "WORK/TASKS.json",
    "WORK/FOCUS.json", "config/project.example.json",
    "templates/project/GLOBAL/ACCESS-MATRIX.md", "templates/project/PLAN/MAP.md",
    "AGENTB/BOTS.json", "AUTOBOT/AGENDA.json", "GLOBAL/ACCESS-MATRIX.json",
    "templates/agentb/BOTS.json", "templates/agenda/AGENDA.json",
    "templates/agenda/ACCESS-MATRIX.json",
)
IGNORED_DIRS = {"local", "logs", "state", ".git", ".systemx", "__pycache__", "node_modules", "DATA"}
LINK = re.compile(r"\]\((?:<([^>]+)>|([^\s)]+))(?:\s+\"[^\"]*\")?\)")


class ConfigError(Exception):
    """A readable, actionable configuration or template error."""


class RootSelector(argparse.Action):
    """Retained older bootstrap managers must not allow a second global target."""
    def __call__(self, parser, namespace, value, option_string=None):
        if getattr(namespace, self.dest, None) is not None:
            raise argparse.ArgumentError(self, "Select one global .SYSTEMX root; repeated targets are refused")
        setattr(namespace, self.dest, value)


def read_json(path):
    try:
        return project_memory.read_json(path.parent, path.name)
    except (OSError, UnicodeError, ValueError) as error:
        raise ConfigError("Cannot read {}: {}".format(path.name, error)) from error


def exact_keys(value, expected, label):
    if not isinstance(value, dict) or set(value) != set(expected):
        raise ConfigError("{} must contain exactly: {}".format(label, ", ".join(expected)))


def command_array(value, label, allow_empty=False):
    if not isinstance(value, list) or (not value and not allow_empty):
        raise ConfigError("{} must be {}argument array".format(
            label, "an " if allow_empty else "a nonempty "))
    if any(not isinstance(item, str) or not item.strip() or "\x00" in item for item in value):
        raise ConfigError("{} must contain nonempty strings without NUL characters".format(label))


def validate_config(config):
    exact_keys(config, ("schemaVersion", "project", "checks", "commands"), "config")
    if type(config["schemaVersion"]) is not int or config["schemaVersion"] != 1:
        raise ConfigError("schemaVersion must be the integer 1")
    exact_keys(config["project"], ("name", "description"), "project")
    if any(not isinstance(value, str) for value in config["project"].values()):
        raise ConfigError("project name and description must be strings")
    exact_keys(config["commands"], ("dev", "build", "deploy"), "commands")
    for name, command in config["commands"].items():
        command_array(command, "commands." + name, allow_empty=True)
    if not isinstance(config["checks"], list):
        raise ConfigError("checks must be an array")
    names = set()
    for check in config["checks"]:
        exact_keys(check, ("name", "command"), "each check")
        name = check["name"]
        if not isinstance(name, str) or not name.strip() or name in names:
            raise ConfigError("Each check needs a nonempty, unique name")
        names.add(name)
        command_array(check["command"], "check " + name)
    return config


def load_config():
    path = SYSTEMX / "project.json"
    if path.is_symlink():
        raise ConfigError("project.json must be a regular project file, not a symlink")
    if not path.is_file():
        raise ConfigError("No project.json. Run 'init', then configure the project commands.")
    return validate_config(read_json(path))


def template_files(include_runtime=False):
    for directory, dirs, files in os.walk(SYSTEMX, followlinks=False):
        dirs[:] = sorted(name for name in dirs if include_runtime or name not in IGNORED_DIRS)
        if not include_runtime and Path(directory) == SYSTEMX / "Projects":
            # Project code and records have their own explicit validation boundary.
            dirs[:] = []
        for name in dirs + sorted(files):
            path = Path(directory) / name
            if path.is_symlink():
                raise ConfigError("Symlinks are not supported in template files: " + str(path.relative_to(SYSTEMX)))
        for name in sorted(files):
            yield Path(directory) / name


def distribution_issues(files):
    issues = []
    extra = {path.relative_to(SYSTEMX).as_posix() for path in files} - set(REQUIRED)
    if extra:
        issues.append("Public template contains extra files: " + ", ".join(sorted(extra)))
    try:
        manifest = read_json(SYSTEMX / "config/template-records.json")
        exact_keys(manifest, ("schemaVersion", "sha256"), "Blank-record manifest")
        if type(manifest["schemaVersion"]) is not int or manifest["schemaVersion"] != 1:
            raise ConfigError("Blank-record schemaVersion must be the integer 1")
        exact_keys(manifest["sha256"], BLANK_RECORDS, "Blank-record hashes")
        for relative, expected in manifest["sha256"].items():
            if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{64}", expected):
                raise ConfigError("Invalid blank-record SHA-256 for " + relative)
            path = project_memory.managed(SYSTEMX, relative)
            # Universal-newline text reading makes Git CRLF checkouts equivalent.
            digest = hashlib.sha256(path.read_text(encoding="utf-8").encode("utf-8")).hexdigest()
            if digest != expected:
                issues.append("Public template record differs from its reviewed blank seed: " + relative)
        ledger, registry = project_memory.load(SYSTEMX)
        focus = project_memory.load_focus(SYSTEMX, ledger)
        config = read_json(SYSTEMX / "config/project.example.json")
        if ledger["tasks"] or focus["objective"] or registry["agents"] != [
                {"id": "agent.0", "role": "coordinator", "memory": "AGENTS/agent.0/MEMORY.md"}]:
            issues.append("Public template must have empty work/focus and only the agent.0 role")
        if (any(config["project"].values()) or config["checks"] or any(config["commands"].values())):
            issues.append("Public template command configuration must be empty")
        manager = _load_local("manager", DEFAULTS / "manager.py")
        manager.read_bundle(SYSTEMX)
        if project_workspaces.Workspaces(SYSTEMX, DEFAULTS).projects:
            issues.append("Public template must have an empty project registry")
        project_workspaces.blank_blueprint(SYSTEMX)
        import agent_z
        agent_z.validate_policy(agent_standards.read(SYSTEMX, "config/agent-z-policy.json"))
        autobots.validate_template(SYSTEMX, DEFAULTS)
        agent_beta.validate_template(SYSTEMX, DEFAULTS)
        agenda_access.validate_template(SYSTEMX, DEFAULTS)
        security_agent1.validate_template(SYSTEMX, DEFAULTS)
        data_tools.validate_template(SYSTEMX, DEFAULTS)
        root_coordination.validate_template(SYSTEMX, DEFAULTS)
        project_identity.validate_template(SYSTEMX)
    except (ConfigError, OSError, ValueError) as error:
        issues.append("Public template: " + str(error))
    return issues


def validate_template(distribution=False):
    issues = []
    for name in REQUIRED:
        if not (SYSTEMX / name).is_file():
            issues.append("Missing required file: " + name)
    version_path = SYSTEMX / "VERSION"
    if version_path.is_file():
        try:
            version_id(version_path.read_text().strip())
        except ValueError as error:
            issues.append("VERSION: " + str(error))
    try:
        files = list(template_files(include_runtime=distribution))
    except ConfigError as error:
        issues.append(str(error))
        files = []
    if distribution:
        extra = sorted(path.relative_to(SYSTEMX).as_posix() for path in files
                       if path.relative_to(SYSTEMX).as_posix() not in REQUIRED)
        if extra:
            issues.append("Public template contains extra files: " + ", ".join(extra))
            # Unexpected local payload is not an instruction or validation input.
            # Refuse its pathname without reading/parsing its contents.
            files = [path for path in files if path.relative_to(SYSTEMX).as_posix() in REQUIRED]
    markdown_count = 0
    for path in files:
        relative = path.relative_to(SYSTEMX).as_posix()
        if path.suffix == ".json":
            try:
                data = read_json(path)
                if relative in {"project.json", "config/project.example.json"}:
                    validate_config(data)
                if relative == "SOURCE.json" and version_path.is_file():
                    if not isinstance(data, dict) or data.get("templateVersion") != version_path.read_text().strip():
                        raise ConfigError("SOURCE.json templateVersion must match VERSION")
            except ConfigError as error:
                issues.append(relative + ": " + str(error))
        if path.suffix.lower() != ".md":
            continue
        markdown_count += 1
        try:
            content = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as error:
            issues.append(relative + ": " + str(error))
            continue
        # Only inline local file links are checked, not URLs or heading anchors.
        content = re.sub(r"^```.*?^```[^\n]*$", "", content, flags=re.M | re.S)
        for match in LINK.finditer(content):
            target = match.group(1) or match.group(2)
            parts = urlsplit(target)
            if parts.scheme or parts.netloc or not parts.path:
                continue
            local_path = unquote(parts.path)
            resolved = (path.parent / local_path).resolve()
            if not resolved.is_relative_to(PROJECT_ROOT) or not resolved.exists():
                issues.append(relative + ": broken or out-of-project link: " + target)
    try:
        project_memory.validate_work(SYSTEMX)
        agent_standards.validate_optional(SYSTEMX)
        project_identity.validate_optional(SYSTEMX)
        workspaces = project_workspaces.Workspaces(SYSTEMX, DEFAULTS)
        for name in workspaces.projects:
            workspaces.validate_scope(workspaces.select(name))
    except (OSError, ValueError) as error:
        issues.append("Project coordination: " + str(error))
    if distribution and not issues:
        issues.extend(distribution_issues(files))
    if issues:
        raise ConfigError("Template validation failed:\n- " + "\n- ".join(issues))
    print("SYSTEMX {} valid: {} files, {} Markdown documents checked.".format(
        "public template" if distribution else "structure", len(files), markdown_count), flush=True)
    return 0


def init_project():
    destination = SYSTEMX / "project.json"
    if destination.exists() or destination.is_symlink():
        raise ConfigError("project.json already exists; it was not changed.")
    config = validate_config(read_json(DEFAULTS / "config/project.example.json"))
    project_identity.validate_optional(SYSTEMX)
    try:
        with destination.open("x", encoding="utf-8") as output:
            output.write(json.dumps(config, indent=2) + "\n")
    except FileExistsError as error:
        raise ConfigError("project.json already exists; it was not changed.") from error
    with project_memory.coordination_lock(SYSTEMX):
        if project_identity.identity.writes_supported():
            project_identity.identity.ensure(SYSTEMX, apply=True)
        else:
            print("Project identity remains pending: initialization requires guarded POSIX writes.")
    print("Created .SYSTEMX/project.json. Fill in project context and commands before running checks.")
    return 0


def executable_available(command):
    executable = command[0]
    if "/" in executable or "\\" in executable:
        target = PROJECT_ROOT / executable
        return target.is_file() and os.access(target, os.X_OK)
    # Resolve relative PATH entries from the same working directory used at run time.
    search_path = os.pathsep.join(str(PROJECT_ROOT / entry) for entry in os.get_exec_path())
    return shutil.which(executable, path=search_path) is not None


def doctor():
    print(".SYSTEMX root (canonical exact case): {}".format(SYSTEMX))
    print("Lowercase path: " + inspect_layout(PROJECT_ROOT, required=True)["aliasStatus"])
    print("Project root: {}".format(PROJECT_ROOT))
    print("Python: {}.{}.{}".format(*sys.version_info[:3]))
    if shutil.which("git"):
        result = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=PROJECT_ROOT,
                                text=True, capture_output=True)
        if result.returncode == 0 and Path(result.stdout.strip()).resolve() == PROJECT_ROOT:
            status = subprocess.run(["git", "status", "--short", "--untracked-files=all"],
                                    cwd=PROJECT_ROOT, text=True, capture_output=True)
            branch = subprocess.run(["git", "symbolic-ref", "--quiet", "--short", "HEAD"],
                                    cwd=PROJECT_ROOT, text=True, capture_output=True)
            print("Git branch: " + (branch.stdout.strip() or "detached HEAD"))
            if status.returncode == 0:
                print("Git changed/untracked entries: {} (ignored files excluded)".format(
                    len(status.stdout.splitlines())))
            else:
                print("Git status unavailable")
        else:
            print("Git: project root is not the root of a Git working tree")
    else:
        print("Git: not installed (optional for template use)")
    if not (SYSTEMX / "project.json").exists() and not (SYSTEMX / "project.json").is_symlink():
        print("Project config: not initialized; run 'init' when adopting the template.")
        return 0
    config = load_config()
    print("Project: " + (config["project"]["name"] or "not named"))
    print("Configured checks: {}".format(len(config["checks"])))
    commands = [("check:" + check["name"], check["command"]) for check in config["checks"]]
    commands += list(config["commands"].items())
    missing = False
    for name, command in commands:
        available = bool(command) and executable_available(command)
        print("{}: {}".format(name, "unconfigured" if not command else (
            "executable available" if available else "executable missing")))
        missing = missing or (bool(command) and not available)
    print("Diagnostics only; authentication, project behavior, and service health were not checked.")
    return 2 if missing else 0


def command_plan(action, config):
    plan = []
    if action != "dev":
        if not config["checks"]:
            raise ConfigError("No project checks configured. Add real checks to project.json.")
        plan.extend(("check:" + check["name"], check["command"]) for check in config["checks"])
    if action in {"build", "deploy"}:
        if not config["commands"]["build"]:
            raise ConfigError("Build command is unconfigured.")
        plan.append(("build", config["commands"]["build"]))
    if action in {"dev", "deploy"}:
        if not config["commands"][action]:
            raise ConfigError(action.capitalize() + " command is unconfigured.")
        plan.append((action, config["commands"][action]))
    return plan


def run_action(action, dry_run=False):
    validate_template()
    return execute_action(action, dry_run)


def execute_action(action, dry_run=False):
    """Run configured commands after the caller validates its own record scope."""
    plan = command_plan(action, load_config())
    print("Working directory: " + str(PROJECT_ROOT), flush=True)
    for label, command in plan:
        print("{}: {}".format(label, shlex.join(command)), flush=True)
    if dry_run:
        print("Dry run: no project commands executed.", flush=True)
        return 0
    # Check the entire plan before executing any commands.
    for label, command in plan:
        if not executable_available(command):
            raise ConfigError("Executable unavailable for {}: {}".format(label, command[0]))
    for label, command in plan:
        print("Running " + label, flush=True)
        result = subprocess.run(command, cwd=PROJECT_ROOT, shell=False)
        if result.returncode:
            print("Stopped: {} failed (exit {}).".format(label, result.returncode), file=sys.stderr)
            return result.returncode if result.returncode > 0 else 128 - result.returncode
    print("Configured {} plan completed.".format(action), flush=True)
    return 0


def menu():
    choices = {"1": ("validate", False), "2": ("doctor", False), "3": ("init", False),
               "4": ("check", False), "5": ("dev", False), "6": ("build", False),
               "7": ("deploy", True), "8": ("deploy", False),
               "9": ("status", False), "10": ("context", False),
               "11": ("paths", False), "12": ("alias-create", False),
               "13": ("setup-guide", False), "14": ("removal-guide", False),
               "15": ("projects-guide", False), "16": ("projects-list", False),
               "17": ("standard-roles-guide", False), "18": ("tools-guide", False),
               "19": ("autobot-guide", False), "20": ("data-guide", False),
               "21": ("root-guide", False), "30": ("update-guide", False),
               "41": ("identity-guide", False)}
    nested = {"22": ("agent-beta", "status"), "23": ("agent-beta", "setup"),
              "24": ("agent-1", "status"), "25": ("agent-1", "setup"),
              "26": ("agent-1", "check"), "27": ("agenda", "status"),
              "28": ("agenda", "table"), "29": ("service", "status"),
              "31": ("session-settings",), "32": ("release-counters",),
              "33": ("root", "roster"), "34": ("onboard", "status"),
              "35": ("onboard", "plan"), "36": ("onboard", "bridge"),
              "37": ("agent-y", "providers"), "38": ("agenda", "catalog"),
              "39": ("identity", "status"), "40": ("identity", "init")}
    while True:
        print("\n.SYSTEMX\n1) Validate template\n2) Doctor\n3) Initialize config\n"
              "4) Project checks\n5) Development\n6) Build\n7) Preview deploy plan\n8) Deploy\n"
              "9) Project work status\n10) Agent 0 resume context\n"
              "11) Check exact .SYSTEMX casing and alias\n12) Enable local .systemx -> .SYSTEMX alias\n"
              "13) First-time setup guide\n14) Uninstall, restore, and cleanup guide\n"
              "15) SYSTEMX PROJECTS setup and selection\n16) List registered projects\n"
              "17) Agent X, Agent Y, and Agent Z setup and review guide\n"
              "18) CLI, tools, and .SYSTEMXP routing guide\n"
              "19) Agent Alpha and on-demand AUTOBOT guide\n20) Local DATA and Git-ignore audit guide\n"
              "21) ROOT planning, tool cards, and observed task delta guide\n"
              "22) Agent Beta status\n23) Agent Beta setup preview\n"
              "24) Agent1 setup status\n25) Agent1 first-run questions preview\n"
              "26) Agent1 All-In-One advisory check\n27) Agenda and Access Matrix status\n"
              "28) Agenda and Access Matrix table\n29) Local session service status\n"
              "30) Update and release guide\n31) Scoped session settings and Rules hashes\n"
              "32) Public GitHub release and deployment record counters\n"
              "33) Agent 0 agent, AUTOBOT, BOT, and CLI channel roster\n"
              "34) First-time provider and security status\n35) First-time provider setup plan\n"
              "36) Preview project AGENTS.md instruction bridge\n37) Installed CLI names\n"
              "38) Agenda settings and access decision rules\n"
              "39) Stable project identity status\n40) Preview identity initialization\n"
              "41) Human clock-in, clock-out and daily-note commands\n0) Exit")
        try:
            choice = input("Choice: ").strip()
        except EOFError:
            return 0
        if choice.lower() in {"0", "q", "quit", "exit"}:
            return 0
        if choice not in choices and choice not in nested:
            print("Choose a listed option.")
            continue
        try:
            if choice in nested:
                result = main(["--root", str(SYSTEMX), *nested[choice]])
                if result:
                    print("Action exited with status {}.".format(result))
                continue
            action, dry_run = choices[choice]
            if action == "deploy" and not dry_run:
                run_action("deploy", dry_run=True)
                if input("Type DEPLOY to execute this configured plan: ") != "DEPLOY":
                    print("Deployment cancelled.")
                    continue
            result = dispatch(action, dry_run)
            if result:
                print("Action exited with status {}.".format(result))
        except EOFError:
            return 0
        except (ConfigError, OSError, ValueError) as error:
            print("SYSTEMX: " + str(error), file=sys.stderr)


def dispatch(action, dry_run=False):
    record_directory(SYSTEMX)
    if action == "root-guide":
        for name in ("SX-RULES.md", "SX-MILESTONE.md"):
            print((DEFAULTS / "ROOT" / name).read_text(encoding="utf-8"))
        return 0
    if action in {"autobot-guide", "data-guide"}:
        name = "AUTOBOT.md" if action == "autobot-guide" else "DATA.md"
        print((DEFAULTS / "docs" / name).read_text(encoding="utf-8"))
        return 0
    if action == "tools-guide":
        print((DEFAULTS / "docs/CLI-TOOLS.md").read_text(encoding="utf-8"))
        return 0
    if action == "update-guide":
        print((DEFAULTS / "docs/INSTALLATION.md").read_text(encoding="utf-8"))
        return 0
    if action == "identity-guide":
        print((DEFAULTS / "docs/SYS-ID-EVENT-LOG.md").read_text(encoding="utf-8"))
        return 0
    if action == "standard-roles-guide":
        for name in ("AGENT-X.md", "AGENT-Y.md", "AGENT-Z.md"):
            print((DEFAULTS / "docs" / name).read_text(encoding="utf-8"))
        return 0
    if action == "projects-guide":
        print((DEFAULTS / "docs/PROJECTS.md").read_text(encoding="utf-8"))
        return 0
    if action == "projects-list":
        print(json.dumps(project_workspaces.Workspaces(SYSTEMX, DEFAULTS).registry, indent=2))
        return 0
    if action in {"setup-guide", "removal-guide"}:
        name = "FIRST-RUN.md" if action == "setup-guide" else "UNINSTALL.md"
        print((DEFAULTS / "docs" / name).read_text(encoding="utf-8"))
        return 0
    if action in {"paths", "alias-create"}:
        if action == "alias-create":
            manager = _load_local("manager", DEFAULTS / "manager.py")
            result = manager.alias(PROJECT_ROOT, create=True)
        else:
            result = lowercase_alias(PROJECT_ROOT)
        print(json.dumps(result, indent=2))
        return 0
    if action == "validate":
        return validate_template()
    if action == "doctor":
        return doctor()
    if action == "init":
        return init_project()
    if action == "menu":
        return menu()
    if action == "status":
        return project_memory.status(SYSTEMX)
    if action == "context":
        return project_memory.context(SYSTEMX, "agent.0")
    return run_action(action, dry_run)


def run_scoped_action(records, host, action, dry_run):
    global SYSTEMX, PROJECT_ROOT
    previous = SYSTEMX, PROJECT_ROOT
    try:
        SYSTEMX, PROJECT_ROOT = records, host
        return execute_action(action, dry_run)
    finally:
        SYSTEMX, PROJECT_ROOT = previous


def main(argv=None):
    global SYSTEMX, PROJECT_ROOT
    parser = argparse.ArgumentParser(description="Standalone .SYSTEMX project operations (exact-case directory)")
    parser.add_argument("--root", type=Path, action=RootSelector, help="project record directory when running versioned defaults")
    subparsers = parser.add_subparsers(dest="action")
    for action in ("validate", "doctor", "init", "menu", "help", "paths", "setup-guide", "removal-guide", "tools-guide", "update-guide", "autobot-guide", "data-guide", "root-guide", "identity-guide"):
        command_parser = subparsers.add_parser(action)
        if action == "validate":
            command_parser.add_argument("--template", action="store_true",
                                        help="require only distribution files and reviewed blank project records")
    command_parser = subparsers.add_parser("alias", help="inspect the local lowercase compatibility alias")
    command_parser.add_argument("--create", action="store_true", help="create a relative link if this filesystem needs one")
    command_parser = subparsers.add_parser("release-counters", help="read public GitHub release and deployment record counts")
    command_parser.add_argument("--repository", default=release_counters.DEFAULT_REPOSITORY,
                                type=release_counters.repository_id, help="GitHub OWNER/REPO")
    for action in ("check", "dev", "build", "deploy"):
        command_parser = subparsers.add_parser(action)
        command_parser.add_argument("--dry-run", action="store_true", help="print plan without executing commands")
    project_memory.add_cli(subparsers)
    project_identity.add_cli(subparsers)
    human_events.add_cli(subparsers)
    agent_standards.add_cli(subparsers)
    autobots.add_cli(subparsers)
    agent_beta.add_cli(subparsers)
    security_agent1.add_cli(subparsers)
    agenda_access.add_cli(subparsers)
    session_service.add_cli(subparsers)
    session_settings.add_cli(subparsers)
    data_tools.add_cli(subparsers)
    root_coordination.add_cli(subparsers)
    onboarding.add_cli(subparsers)
    project_workspaces.add_cli(subparsers)
    args = parser.parse_args(argv)
    if args.action == "help":
        parser.print_help()
        return 0
    try:
        SYSTEMX = record_directory(args.root if args.root is not None else DEFAULTS)
        PROJECT_ROOT = SYSTEMX.parent
        if args.action == "projects":
            return project_workspaces.dispatch(SYSTEMX, DEFAULTS, args, run_scoped_action)
        if args.action == "release-counters":
            result = release_counters.snapshot(args.repository)
            print(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False))
            return 0 if result["complete"] else 2
        if args.action in agent_standards.COMMANDS:
            return agent_standards.dispatch(SYSTEMX, DEFAULTS, args)
        if args.action in set().union(autobots.COMMANDS, agent_beta.COMMANDS,
                                      security_agent1.COMMANDS, agenda_access.COMMANDS,
                                      session_service.COMMANDS, session_settings.COMMANDS,
                                      data_tools.COMMANDS, onboarding.COMMANDS, project_identity.COMMANDS, human_events.COMMANDS,
                                      root_coordination.COMMANDS):
            module = next(item for item in (autobots, agent_beta, security_agent1,
                                            agenda_access, session_service, session_settings, data_tools, onboarding,
                                            root_coordination, project_identity, human_events) if args.action in item.COMMANDS)
            result = module.dispatch(SYSTEMX, DEFAULTS, args)
            if args.action != "service" or args.service_action != "start":
                if args.action == "onboard" and getattr(args, "format", "json") == "text":
                    print(onboarding.format_text(result))
                else:
                    print(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False))
            return 0
        if args.action == "alias":
            return dispatch("alias-create" if args.create else "paths")
        if args.action in {"context", "task-packet"} and SYSTEMX != DEFAULTS:
            print("Selected defaults: " + str(DEFAULTS))
            print("Read STANDARD.md and START-HERE.md from these defaults; read project records from " + str(SYSTEMX))
            print("Retained root guidance may be older or customized; reconcile it with the selected defaults and applicable instructions.")
        if args.action == "validate":
            if args.template and inspect_layout(PROJECT_ROOT)["aliasStatus"] == "linked":
                raise ConfigError("A public template must not include the local sibling .systemx alias")
            return validate_template(args.template)
        if args.action in project_memory.COMMANDS:
            return project_memory.dispatch(SYSTEMX, args, DEFAULTS)
        return dispatch(args.action or "menu", getattr(args, "dry_run", False))
    except (ConfigError, OSError, ValueError) as error:
        print("SYSTEMX: " + str(error), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\nSYSTEMX: interrupted.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    if sys.version_info < (3, 9):
        sys.exit("SYSTEMX requires Python 3.9 or newer.")
    sys.exit(main())
