"""Fixed CLI recipes for reviewed local records, never arbitrary shell input.

Each write recipe uses the pinned core's genuine preview/``--apply`` contract.
Agent X writes and numeric agent registration deliberately do not appear here:
those historical commands write immediately and cannot safely serve as previews.
The caller owns session authorization, target binding, CAS, and execution.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re

import control

AUTOBOTS = tuple("autobot." + name for name in
                 ("design", "soul", "memory", "rules", "research", "brand", "media", "tokens", "data", "archive"))
CALLERS = ("agent.0", "agent.x", "agent.y", "agent.z", "agent.a", "agent.b", "tools")
KINDS = ("general", "software", "research", "operations", "channel")
COMMON_PATHS = ("AGENTS/REGISTRY.json", "WORK/TASKS.json", "WORK/FOCUS.json", "PLAN/MASTER-PLAN.md")


def _field(key, label, *, type="text", required=True, options=None, maximum=2000):
    value = {"key": key, "label": label, "type": type, "required": required, "maxLength": maximum}
    if options is not None:
        value["options"] = list(options)
    return value


def _recipe(identifier, label, description, fields=(), *, paths=(), read_only=False, root_only=False):
    return {"id": identifier, "label": label, "description": description,
            "fields": list(fields), "revisionPaths": list(dict.fromkeys((*COMMON_PATHS, *paths))),
            "readPaths": list(paths), "readOnly": read_only, "rootOnly": root_only,
            "supportsApply": not read_only, "runtimeStarted": False, "accessGranted": False}


CATALOG = (
    _recipe("beta.assign", "Assign a BOT/DOT task reference",
            "Record an existing canonical TASK reference in a local BOT/DOT. Task state and provider execution stay unchanged.",
            (_field("name", "BOT/DOT name", maximum=32), _field("task", "Canonical TASK ID", maximum=64)),
            paths=("AGENTB/BOTS.json",)),
    _recipe("beta.access-link", "Link reviewed BOT/DOT access intent",
            "Link an existing reviewed-intent ACC row to its BOT/DOT identity. This does not grant provider or OS access.",
            (_field("name", "BOT/DOT name", maximum=32), _field("accessDecisionId", "Reviewed ACC ID", maximum=64)),
            paths=("AGENTB/BOTS.json", "GLOBAL/ACCESS-MATRIX.json", "AUTOBOT/AGENDA.json")),
    _recipe("projects.add", "Create a registered child project",
            "Add a new isolated .SYSTEMXP scope from blank creation seeds. Existing directories and settings are preserved.",
            (_field("name", "Child project name", maximum=80),
             _field("kind", "Project kind", type="select", options=KINDS),
             _field("description", "Description", type="textarea", required=False, maximum=2000)),
            paths=("Projects/REGISTRY.json",), root_only=True),
    _recipe("alpha.request", "Record a selected AUTOBOT request",
            "Retain a bounded request and its input fingerprints. Caller labels are local claims; no assistant is activated.",
            (_field("caller", "Claimed registered caller", type="select", options=CALLERS),
             _field("purpose", "Purpose", type="textarea", maximum=4000),
             _field("inputRevision", "Observed input revision", maximum=1024),
             _field("bots", "Selected AUTOBOT IDs, one per line", type="lines", options=AUTOBOTS),
             _field("task", "Canonical TASK ID", required=False, maximum=64)),
            paths=("AUTOBOT/CATALOG.json", "AUTOBOT/AGENTA.MD", "AUTOBOT/REQUESTS.json")),
    _recipe("alpha.complete", "Record an AUTOBOT response",
            "Retain the supplied response summary and original evidence. A response does not accept its task.",
            (_field("requestId", "AUTOBOT request ABR ID", maximum=64),
             _field("summary", "Response summary", type="textarea", maximum=4000),
             _field("responseRevision", "Response revision", maximum=1024),
             _field("evidence", "Original evidence references, one per line", type="lines", maximum=2000)),
            paths=("AUTOBOT/CATALOG.json", "AUTOBOT/AGENTA.MD", "AUTOBOT/REQUESTS.json")),
    _recipe("agenda.roles-upgrade", "Upgrade legacy Access Matrix role defaults",
            "Add the fixed default-deny role catalog to a legacy scope while preserving all existing decisions.",
            paths=("GLOBAL/ACCESS-MATRIX.json", "AUTOBOT/AGENDA.json")),
)

INDEX = {item["id"]: item for item in CATALOG}
FAMILIES = {"beta.assign": "bots", "beta.access-link": "access", "projects.add": "projects",
            "alpha.request": "autobots", "alpha.complete": "autobots", "agenda.roles-upgrade": "access"}
CLI = {"beta.assign": "agent-beta assign BOT_NAME --task TASK_ID",
       "beta.access-link": "agent-beta access-link BOT_NAME --access-decision-id ACC_ID",
       "projects.add": "projects add NAME --kind KIND --description TEXT",
       "alpha.request": "autobot request --caller ROLE --purpose TEXT --input-revision REF --bot AUTOBOT_ID",
       "alpha.complete": "autobot complete ABR_ID --summary TEXT --response-revision REF --evidence REF",
       "agenda.roles-upgrade": "agenda roles-upgrade --expected-revision SHA256"}
RECIPES = {item["id"]: (FAMILIES[item["id"]], item["label"], tuple(item["fields"]), CLI[item["id"]])
           for item in CATALOG}


def catalog():
    """Return plain JSON-compatible copies, safe for a UI to annotate locally."""
    return copy.deepcopy(list(CATALOG))


def _text(value, label, maximum=2000, *, required=True):
    text = control._text(value, label, maximum, empty=not required)
    if len(text.encode("utf-8")) > maximum:
        raise ValueError(label + " exceeds its UTF-8 byte limit")
    if text.startswith("-") or any(ord(char) < 32 and char not in "\n\t" for char in text):
        raise ValueError(label + " must not begin with a CLI flag or contain unsafe control characters")
    return text


def _list(value, label, *, maximum=16, options=None):
    if not isinstance(value, list) or not 1 <= len(value) <= maximum:
        raise ValueError(label + " must be a nonempty bounded list")
    result = [_text(item, label + " entry") for item in value]
    if len(set(result)) != len(result) or (options is not None and any(x not in options for x in result)):
        raise ValueError(label + " must contain distinct supported values")
    return result


def _identifier(value, prefix):
    value = _text(value, prefix + " ID", 64)
    pattern = prefix + (r"-[0-9a-f]{20}" if prefix == "ABR" else r"-[0-9]{3,12}")
    if not re.fullmatch(pattern, value) or (prefix != "ABR" and int(value.split("-")[1]) == 0):
        raise ValueError("Use a valid " + prefix + " ID from the selected scope")
    return value


def _name(value):
    value = _text(value, "BOT/DOT name", 32)
    if not re.fullmatch(r"[A-Z][A-Z0-9_]{0,31}", value):
        raise ValueError("Use an uppercase BOT_NAME")
    return value


def _project_name(value):
    value = _text(value, "Child project name", 80)
    if (not re.fullmatch(r"[A-Za-z](?:[A-Za-z0-9 _-]{0,78}[A-Za-z0-9])?", value)
            or value.casefold() in {"root", "con", "prn", "aux", "nul"}
            or re.fullmatch(r"(?:com|lpt)[1-9]", value, re.I)):
        raise ValueError("Use a portable child project name without reserved OS names")
    return value


def validate(action, payload):
    """Reject unknown fields and validate the exact advertised schema."""
    if action not in INDEX or not isinstance(payload, dict):
        raise ValueError("Unsupported fixed local recipe")
    fields = {field["key"]: field for field in INDEX[action]["fields"]}
    required = {key for key, field in fields.items() if field["required"]}
    if set(payload) - set(fields) or required - set(payload):
        raise ValueError("Recipe payload fields do not match this fixed action")
    normalized = {}
    for key, spec in fields.items():
        value = payload.get(key, "")
        if spec["type"] == "lines":
            normalized[key] = _list(value, spec["label"], maximum=10 if key == "bots" else 16,
                                    options=spec.get("options"))
        else:
            normalized[key] = _text(value, spec["label"], spec["maxLength"], required=spec["required"])
            if spec["type"] == "select" and value not in spec["options"]:
                raise ValueError("Choose an advertised " + spec["label"])
    if action.startswith("beta."):
        _name(normalized["name"])
        _identifier(normalized["task"], "TASK") if action == "beta.assign" else _identifier(normalized["accessDecisionId"], "ACC")
    if action == "projects.add":
        _project_name(normalized["name"])
    if action == "alpha.request" and normalized["task"]:
        _identifier(normalized["task"], "TASK")
    if action == "alpha.complete":
        _identifier(normalized["requestId"], "ABR")
    return normalized


def build(action, payload, controller):
    """Validate typed input and return fixed CLI arguments and CAS dependencies.

    Arguments deliberately exclude target/root selectors and ``--apply``; the
    binding service supplies them. ``applyRevisionKey`` identifies a revision
    returned by a genuine CLI preview that must be carried into apply. This
    module never executes a command or creates a directory.
    """
    payload = validate(action, payload)
    recipe = INDEX[action]
    if controller is None:
        raise ValueError("Connect an explicit project before using a local recipe")
    if recipe["rootOnly"] and controller.project is not None:
        raise ValueError("Select the outer root before creating a child project")
    args, extra, revision_key = [], [], None
    if action in ("beta.assign", "beta.access-link"):
        name = _name(payload["name"])
        relative = "AGENTB/.SYSTEMXB-" + name + "/BOT.json"
        extra.append(relative)
        if action == "beta.assign":
            args = ["agent-beta", "assign", name, "--task", _identifier(payload["task"], "TASK")]
        else:
            args = ["agent-beta", "access-link", name, "--access-decision-id",
                    _identifier(payload["accessDecisionId"], "ACC")]
            revision_key = "revisionBefore"
    elif action == "projects.add":
        name = _project_name(payload["name"])
        if payload["kind"] not in KINDS:
            raise ValueError("Select a supported child project kind")
        args = ["projects", "add", name, "--kind", payload["kind"], "--description",
                _text(payload.get("description", ""), "Description", required=False)]
    elif action == "alpha.request":
        selected = _list(payload["bots"], "Selected AUTOBOTs", maximum=10, options=AUTOBOTS)
        args = ["autobot", "request", "--caller", payload["caller"],
                "--purpose", _text(payload["purpose"], "Purpose", 4000),
                "--input-revision", _text(payload["inputRevision"], "Input revision", 1024)]
        task = _text(payload.get("task", ""), "TASK ID", 64, required=False)
        if task:
            args += ["--task", _identifier(task, "TASK")]
        filenames = {"autobot." + key.lower(): key for key in
                     ("Design", "Soul", "Memory", "Rules", "Research", "Brand", "Media", "Tokens", "Data", "Archive")}
        for bot in sorted(selected):
            args += ["--bot", bot]
            extra.append("AUTOBOT/" + filenames[bot] + ".MD")
    elif action == "alpha.complete":
        args = ["autobot", "complete", _identifier(payload["requestId"], "ABR"),
                "--summary", _text(payload["summary"], "Response summary", 4000),
                "--response-revision", _text(payload["responseRevision"], "Response revision", 1024)]
        for evidence in _list(payload["evidence"], "Original evidence", maximum=16):
            args += ["--evidence", evidence]
        # Complete freshness depends on the original request's selected files.
        # Fixed ten-reference hashing is bounded and avoids trusting a record path.
        extra += ["AUTOBOT/" + key + ".MD" for key in
                  ("Design", "Soul", "Memory", "Rules", "Research", "Brand", "Media", "Tokens", "Data", "Archive")]
    elif action == "agenda.roles-upgrade":
        raw = control._bytes(controller.records, "GLOBAL/ACCESS-MATRIX.json")
        access = control._json(raw)
        revision = hashlib.sha256(json.dumps(access, sort_keys=True, ensure_ascii=False,
                                             separators=(",", ":"), allow_nan=False).encode()).hexdigest()
        args = ["agenda", "roles-upgrade", "--expected-revision", revision]
    paths = list(dict.fromkeys((*recipe["revisionPaths"], *extra)))
    return {"args": args, "paths": paths, "outer": recipe["rootOnly"],
            "applyRevisionKey": revision_key}


def apply_args(action, payload, preview_result):
    """Return only additional apply flags bound to a successful CLI preview."""
    validate(action, payload)
    if action != "beta.access-link":
        return []
    value = preview_result.get("revisionBefore") if isinstance(preview_result, dict) else None
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise ValueError("BOT access-link preview did not return its required source revision")
    return ["--expected-revision", value]


def guard(action, payload, controller):
    """Return bounded extra identity data that must participate in the CAS."""
    payload = validate(action, payload)
    if controller is None:
        raise ValueError("Connect an explicit project first")
    if action != "projects.add":
        return {}
    if controller.project is not None:
        raise ValueError("Select the outer root before creating a child project")
    relative = "Projects/" + payload["name"]
    candidate = control._guard(controller.outer, relative, missing=True)
    # A newly occupied child name invalidates an earlier preview. Do not crawl
    # or read that directory: the core creator refuses any existing directory.
    if candidate.exists():
        info = candidate.lstat()
        return {"destination": relative, "exists": True,
                "identity": [info.st_dev, info.st_ino, info.st_mode, info.st_mtime_ns]}
    return {"destination": relative, "exists": False}
