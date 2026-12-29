"""Native MCP and paired-loopback tests; all mutable fixtures are disposable."""
import base64
from datetime import datetime, timezone
import hashlib
import http.client
import importlib.util
import json
import queue
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest import mock

PLUGIN = Path(__file__).resolve().parents[1]
SOURCE = PLUGIN.parents[1]
spec = importlib.util.spec_from_file_location("_systemx_codex_test_server", PLUGIN / "server.py")
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)
control = sys.modules[server.Controller.__module__]


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="systemx-codex-server-")
        self.base = Path(self.temporary.name)
        self.session = server.Session(self.base / "plugin-state")
        self.mcp = server.MCP(self.session)
        self.port = None

    def tearDown(self):
        self.session.close()
        self.temporary.cleanup()

    def initialize(self, version="2025-11-25"):
        return self.rpc("initialize", {"protocolVersion": version, "capabilities": {},
                                       "clientInfo": {"name": "disposable-test", "version": "1"}})

    def rpc(self, method, params=None, identifier=1):
        value = {"jsonrpc": "2.0", "id": identifier, "method": method}
        if params is not None:
            value["params"] = params
        return self.mcp.request(value)

    def tool(self, name, args=None):
        return self.rpc("tools/call", {"name": name, "arguments": args or {}})

    def start(self):
        gui = self.session.start_gui()
        self.port = gui["port"]
        return gui

    def request(self, method, path, payload=None, *, auth=True, headers=None, raw=None):
        if self.port is None:
            self.start()
        request_headers = {"Host": "127.0.0.1:" + str(self.port)}
        if auth:
            request_headers["Authorization"] = "Bearer " + self.session.token
        body = raw
        if payload is not None:
            body = json.dumps(payload).encode()
            request_headers["Content-Type"] = "application/json"
        if headers:
            request_headers.update(headers)
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            connection.request(method, path, body=body, headers=request_headers)
            response = connection.getresponse()
            raw_result = response.read()
            result_headers = dict(response.getheaders())
            result = (json.loads(raw_result) if response.getheader("Content-Type", "").startswith("application/json")
                      else raw_result)
            return response.status, result_headers, result
        finally:
            connection.close()

    def project(self, name="project"):
        destination = self.base / name
        records = destination / ".SYSTEMX"
        required = [*control.CORE_FILES, "VERSION",
                    "AGENTS/agent.0/MEMORY.md", "CURRENT.md", "Projects/REGISTRY.json",
                    *control.HELPER_HASHES,
                    *("WORK/" + name for name in ("TODO.md", "WORKING-ON.md", "BLOCKED.md", "REVIEW.md", "DONE.md", "CANCELLED.md")),
                    "AUTOBOT/CATALOG.json", "AUTOBOT/AGENDA.json", "AUTOBOT/AGENDA-SETTINGS.json",
                    "GLOBAL/ACCESS-MATRIX.json", "scripts/onboarding.py"]
        for relative in required:
            target = records / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(SOURCE / relative, target)
        return destination

    @staticmethod
    def tree(directory):
        return {str(path.relative_to(directory)): hashlib.sha256(path.read_bytes()).hexdigest()
                for path in directory.rglob("*") if path.is_file()}

    def test_initialize_negotiates_supported_protocol_and_server_identity(self):
        result = self.initialize()["result"]
        self.assertEqual(result["protocolVersion"], "2025-11-25")
        self.assertEqual(result["serverInfo"], {"name": "systemx-codex", "title": ".SYSTEMX Control", "version": server.PLUGIN_VERSION, "icons": server.MCP_ICONS})
        self.assertIn("tools", result["capabilities"])
        self.assertIn("resources", result["capabilities"])
        self.assertIn("secret", result["instructions"])
        self.assertEqual(self.initialize("unsupported")["result"]["protocolVersion"], server.PROTOCOLS[0])

    def test_mcp_requires_initialize_and_valid_jsonrpc_envelope(self):
        self.assertEqual(self.rpc("tools/list")["error"]["code"], -32002)
        for envelope in ([], {}, {"jsonrpc": "1.0", "id": 1},
                         {"jsonrpc": "2.0", "id": True, "method": "initialize"},
                         {"jsonrpc": "2.0", "id": None, "method": "initialize"}):
            self.assertEqual(self.mcp.request(envelope)["error"]["code"], -32600)
        self.assertEqual(self.rpc("initialize", [])["error"]["code"], -32602)
        self.assertIsNone(self.mcp.request({"jsonrpc": "2.0", "method": "notifications/initialized"}))

    def test_mcp_lists_only_documented_tools_and_ui_resource(self):
        self.initialize()
        tools = self.rpc("tools/list")["result"]["tools"]
        names = {tool["name"] for tool in tools}
        self.assertEqual(names, {"systemx_open_dashboard", "systemx_snapshot", "systemx_preview", "systemx_apply",
                                 "systemx_settings_read", "systemx_settings_preview", "systemx_settings_apply",
                                 "systemx_open_project_panel", "systemx_request_context", "systemx_publish_context",
                                 "systemx_projects", "systemx_publish_projects", "systemx_commands_read"})
        for tool in tools:
            self.assertFalse(tool["inputSchema"]["additionalProperties"])
        self.assertTrue(next(tool for tool in tools if tool["name"] == "systemx_snapshot")["annotations"]["readOnlyHint"])
        self.assertFalse(next(tool for tool in tools if tool["name"] == "systemx_apply")["annotations"]["readOnlyHint"])
        resources = self.rpc("resources/list")["result"]["resources"]
        self.assertEqual([value["uri"] for value in resources], [server.UI_URI, server.QUICK_UI_URI])
        self.assertEqual([value["name"] for value in resources], [".SYSTEMX Control"] * 2)
        self.assertEqual(self.rpc("resources/templates/list")["result"], {"resourceTemplates": []})

    def test_mcp_ui_resource_is_self_contained_public_markup(self):
        self.initialize()
        contents = self.rpc("resources/read", {"uri": server.UI_URI})["result"]["contents"]
        self.assertEqual(len(contents), 1)
        resource = contents[0]
        self.assertEqual(resource["mimeType"], "text/html;profile=mcp-app")
        self.assertIn("<style>", resource["text"])
        self.assertIn("<script>", resource["text"])
        self.assertNotIn('<script src="app.js"', resource["text"])
        self.assertNotIn('<link rel="stylesheet" href="app.css">', resource["text"])
        self.assertNotIn(self.session.token, resource["text"])
        self.assertEqual(resource["_meta"]["ui"]["csp"]["connectDomains"], [])

    def test_mcp_rejects_unknown_methods_tools_and_arguments(self):
        self.initialize()
        self.assertEqual(self.rpc("unknown/method")["error"]["code"], -32601)
        self.assertTrue(self.tool("unknown_tool")["result"]["isError"])
        self.assertTrue(self.tool("systemx_snapshot", {"unexpected": True})["result"]["isError"])
        self.assertTrue(self.tool("systemx_open_dashboard", {"allowWrites": "true"})["result"]["isError"])
        self.assertTrue(self.tool("systemx_open_dashboard", {"project": "child"})["result"]["isError"])
        self.assertTrue(self.tool("systemx_preview", {"operation": "task.create"})["result"]["isError"])
        self.assertEqual(self.rpc("tools/call", {"name": "systemx_snapshot", "extra": True})["error"]["code"], -32602)
        self.assertEqual(self.rpc("resources/read", {"uri": "file:///etc/passwd"})["error"]["code"], -32602)

    def test_unbound_snapshot_is_readonly_empty_and_has_no_local_state_writes(self):
        self.initialize()
        snapshot = self.tool("systemx_snapshot")["result"]["structuredContent"]["snapshot"]
        self.assertTrue(snapshot["setupRequired"])
        self.assertIsNone(snapshot["scope"])
        self.assertFalse(snapshot["writable"])
        self.assertEqual(snapshot["tasks"], [])
        self.assertEqual(snapshot["capabilities"]["operations"], [])
        self.assertFalse((self.base / "plugin-state").exists())
        self.assertTrue(self.tool("systemx_preview", {"operation": "task.create", "payload": {}})["result"]["isError"])

    def test_native_open_binds_explicit_root_and_keeps_default_readonly(self):
        target = self.project()
        before = self.tree(target)
        result = self.session.call("systemx_open_dashboard", {"target": str(target)})
        snapshot = result["snapshot"]
        self.assertEqual(snapshot["scope"]["projectRoot"], str(target.resolve()))
        self.assertFalse(snapshot["scope"]["writable"])
        self.assertEqual(result["uiResource"], server.UI_URI)
        self.assertIsNone(result["gui"])
        self.assertIsNone(self.session.http)
        self.assertEqual(before, self.tree(target))

    def test_native_entrypoint_accepts_empty_arguments_without_listener_or_writes(self):
        result = self.session.call("systemx_open_dashboard", {})
        self.assertTrue(result["snapshot"]["setupRequired"])
        self.assertFalse(result["snapshot"]["writable"])
        self.assertIsNone(result["gui"])
        self.assertIsNone(self.session.http)
        self.assertFalse((self.base / "plugin-state").exists())
        self.assertEqual(self.tree(self.base), {})

    def test_empty_native_launcher_preserves_existing_model_binding_and_pending_review(self):
        target = self.project()
        self.session.call("systemx_open_dashboard", {"target": str(target), "allowWrites": True, "pairedGui": True})
        preview = self.session.call("systemx_preview", {"operation": "task.create",
            "payload": {"title": "Pending assistant task", "acceptance": ["Preserve this reviewed proposal"]}})
        settings = SimpleNamespace()
        self.session._settings = settings
        identifier = self.session.call("systemx_open_dashboard", {"isolated": True})["controlSessionId"]
        child = self.session.native_sessions[identifier]
        controller = self.session.controller
        before = (self.session.writable, self.session.token, self.session.deadline, self.session.expires,
                  self.session.http, self.session.thread)
        pending = dict(controller._previews)
        tree = self.tree(target)
        launched = self.session.call("systemx_open_dashboard", {})
        self.assertTrue(launched["snapshot"]["setupRequired"])
        self.assertIsNone(launched["snapshot"]["scope"])
        self.assertFalse(launched["snapshot"]["writable"])
        self.assertIsNone(launched["gui"])
        self.assertIs(self.session.controller, controller)
        self.assertIs(self.session._settings, settings)
        self.assertEqual((self.session.writable, self.session.token, self.session.deadline, self.session.expires,
                          self.session.http, self.session.thread), before)
        self.assertEqual(controller._previews, pending)
        self.assertEqual(self.session.native_sessions, {identifier: child})
        self.assertEqual(self.tree(target), tree)
        result = self.session.call("systemx_apply", {"previewId": preview["previewId"],
                                                   "expectedRevision": preview["expectedRevision"]})
        self.assertTrue(result["applied"])
        self.assertEqual(len(result["snapshot"]["tasks"]), 1)

    def test_native_entrypoints_have_distinct_titles_icons_and_supported_display_modes(self):
        self.initialize()
        tool = next(t for t in self.rpc("tools/list")["result"]["tools"]
                    if t["name"] == "systemx_open_dashboard")
        self.assertEqual(tool["title"], ".SYSTEMX Control")
        self.assertEqual(tool["_meta"]["openai/ui"]["entrypoints"], [{"type": "global"}])
        self.assertEqual(tool["_meta"]["ui"]["resourceUri"], server.UI_URI)
        self.assertEqual(tool["icons"], self.initialize()["result"]["serverInfo"]["icons"])
        self.assertEqual(len(tool["icons"]), 2)
        neutral=tool["icons"][0]
        self.assertNotIn("theme",neutral)
        self.assertEqual(neutral["mimeType"],"image/png")
        self.assertEqual(neutral["sizes"],["1024x1024"])
        self.assertEqual(base64.b64decode(neutral["src"].split(",",1)[1]),
                         (PLUGIN / "assets/icon.png").read_bytes())
        toolbar=(PLUGIN / "assets/toolbar.svg").read_text()
        self.assertIn('stroke="#F2F2F2"', toolbar)
        self.assertIn('stroke-width="1.33"', toolbar)
        self.assertIn('viewBox="0 0 20 20"', toolbar)
        self.assertNotIn("currentColor", toolbar)
        dark = tool["icons"][1]
        self.assertEqual(dark["theme"], "dark")
        self.assertEqual(dark["mimeType"], "image/svg+xml")
        self.assertEqual(dark["sizes"], ["20x20"])
        self.assertTrue(dark["src"].startswith("data:image/svg+xml;base64,"))
        self.assertNotIn("#303030", toolbar)
        self.assertEqual(base64.b64decode(tool["icons"][1]["src"].split(",", 1)[1]), toolbar.encode())
        quick = next(t for t in self.rpc("tools/list")["result"]["tools"] if t["name"] == "systemx_open_project_panel")
        self.assertEqual(quick["title"], ".SYSTEMX Control")
        self.assertEqual(quick["icons"], tool["icons"])
        self.assertEqual(quick["_meta"]["openai/ui"]["entrypoints"], [{"type": "thread"}])
        self.assertEqual(quick["_meta"]["ui"]["resourceUri"], server.QUICK_UI_URI)
        resource = self.rpc("resources/read", {"uri": server.UI_URI})["result"]["contents"][0]
        self.assertEqual(resource["_meta"]["openai/ui"],
                         {"preferredDisplayMode": "inline", "availableDisplayModes": ["inline", "fullscreen"]})
        self.assertIn('data-presentation="quick" data-entry="global"', resource["text"])
        quick_resource = self.rpc("resources/read", {"uri": server.QUICK_UI_URI})["result"]["contents"][0]
        self.assertIn('data-presentation="quick" data-entry="thread"', quick_resource["text"])
        self.assertEqual(quick_resource["uri"], server.QUICK_UI_URI)

    def test_picker_fallbacks_in_both_manifests(self):
        portable = json.loads((PLUGIN / "plugin.json").read_text())["extensions"]["com.openai"]
        local = json.loads((PLUGIN / ".codex-plugin/plugin.json").read_text())
        for manifest in (portable, local):
            interface = manifest["interface"]
            for field in ("composerIcon", "logo"):
                self.assertEqual(interface[field], "./assets/icon.png")
                self.assertEqual(interface[field + "Dark"], "./assets/icon-dark.png")
            self.assertEqual(interface["brandColorDark"], "#F2F2F2")
            # The unthemed tint must stay legible against both menu colors.
            tint = bytes.fromhex(interface["brandColor"].lstrip("#"))
            self.assertEqual(len(set(tint)), 1)
            def grey(v):
                return ((v / 255 + .055) / 1.055) ** 2.4 + .05
            self.assertGreaterEqual(grey(tint[0]) / grey(33), 3)
            self.assertGreaterEqual(grey(255) / grey(tint[0]), 3)

    def test_thread_entrypoint_is_a_pure_compact_launch_and_cannot_select_a_scope(self):
        target = self.project()
        self.session.call("systemx_open_dashboard", {"target":str(target), "allowWrites":True})
        controller, token, deadline = self.session.controller, self.session.token, self.session.deadline
        before = self.tree(target)
        launched = self.session.call("systemx_open_project_panel", {})
        self.assertEqual(launched["uiResource"], server.QUICK_UI_URI)
        self.assertEqual((launched["presentation"], launched["entry"]), ("quick", "thread"))
        self.assertIsNone(launched["snapshot"]["scope"])
        self.assertFalse(launched["snapshot"]["writable"])
        self.assertEqual((self.session.controller, self.session.token, self.session.deadline), (controller, token, deadline))
        self.assertEqual(self.tree(target), before)
        self.assertIsNone(self.session.http)
        with self.assertRaises(ValueError):
            self.session.call("systemx_open_project_panel", {"target":str(target)})

    def test_context_request_is_native_only_readonly_and_does_not_guess_or_write(self):
        with self.assertRaises(server.ReadOnlyError):
            self.session.call("systemx_request_context", {})
        target = self.project()
        identifier = self.session.call("systemx_open_dashboard", {"isolated":True,"target":str(target),"allowWrites":True})["controlSessionId"]
        with self.assertRaises(server.ReadOnlyError):
            self.session.call("systemx_request_context", {"controlSessionId":identifier})
        self.session.call("systemx_open_dashboard", {"controlSessionId":identifier,"target":str(target),"allowWrites":False})
        before = self.tree(target)
        navigation_before = self.tree(self.base / "plugin-state")
        requested = self.session.call("systemx_request_context", {"controlSessionId":identifier})
        self.assertEqual(requested["contextHandoff"]["state"], "pending")
        self.assertEqual(requested["contextHandoff"]["requestId"], requested["requestId"])
        self.assertNotIn("deadline", requested["contextHandoff"])
        self.assertEqual(requested["snapshot"]["scope"]["projectRoot"], str(target.resolve()))
        self.assertIsNone(requested["snapshot"]["contextSource"])
        self.assertFalse(requested["snapshot"]["scope"]["writable"])
        self.assertEqual(self.tree(target), before)
        self.assertEqual(self.tree(self.base / "plugin-state"), navigation_before)
        self.assertIsNone(self.session.http)
        self.initialize()
        request_tool = next(t for t in self.rpc("tools/list")["result"]["tools"] if t["name"]=="systemx_request_context")
        self.assertEqual(request_tool["_meta"]["ui"]["visibility"], ["app"])

    def test_context_publication_binds_only_requested_panel_readonly_and_is_one_use(self):
        first, second = self.project("context-first"), self.project("context-second")
        a = self.session.call("systemx_open_dashboard", {"isolated":True})["controlSessionId"]
        b = self.session.call("systemx_open_dashboard", {"isolated":True,"target":str(second),"allowWrites":True})["controlSessionId"]
        request = self.session.call("systemx_request_context", {"controlSessionId":a})
        before = self.tree(first)
        args={"controlSessionId":a,"requestId":request["requestId"],"target":str(first),
              "sourceLabel":"Current conversation handoff","threadLabel":"Explicit test chat",
              "observations":["Caller supplied the known containing workspace."]}
        result=self.session.call("systemx_publish_context", args)
        self.assertTrue(result["published"])
        self.assertTrue(result["readOnly"])
        snapshot=result["snapshot"]
        self.assertEqual(snapshot["scope"]["projectRoot"], str(first.resolve()))
        self.assertFalse(snapshot["scope"]["writable"])
        self.assertEqual(snapshot["contextHandoff"]["state"], "complete")
        self.assertEqual(snapshot["contextHandoff"]["requestId"], request["requestId"])
        source=snapshot["contextSource"]
        self.assertEqual(source["kind"], "assistant-handoff")
        self.assertEqual(source["threadLabel"], "Explicit test chat")
        self.assertFalse(source["identityVerified"])
        self.assertFalse(source["automaticFocusTracking"])
        self.assertEqual(source["target"], str(first.resolve()))
        self.assertTrue(source["observedAt"])
        self.assertEqual(self.tree(first), before)
        other=self.session.call("systemx_snapshot", {"controlSessionId":b})["snapshot"]
        self.assertTrue(other["scope"]["writable"])
        self.assertEqual(other["scope"]["projectRoot"], str(second.resolve()))
        self.assertIsNone(other["contextSource"])
        with self.assertRaises(server.ConflictError):
            self.session.call("systemx_publish_context", args)

    def test_context_nonce_is_cross_panel_expiring_replaced_and_cancelled_on_manual_rebind(self):
        target=self.project()
        a=self.session.call("systemx_open_dashboard", {"isolated":True})["controlSessionId"]
        b=self.session.call("systemx_open_dashboard", {"isolated":True})["controlSessionId"]
        first=self.session.call("systemx_request_context", {"controlSessionId":a})
        other=self.session.call("systemx_request_context", {"controlSessionId":b})
        def publish(identifier,nonce):
            return self.session.call("systemx_publish_context", {"controlSessionId":identifier,"requestId":nonce,
                "target":str(target),"sourceLabel":"Test conversation"})
        for identifier,nonce in ((b,first["requestId"]),(a,other["requestId"]),(a,"not-the-nonce")):
            with self.assertRaises(server.ConflictError):publish(identifier,nonce)
        replacement=self.session.call("systemx_request_context", {"controlSessionId":a})
        self.assertNotEqual(first["requestId"],replacement["requestId"])
        with self.assertRaises(server.ConflictError):publish(a,first["requestId"])
        self.session.native_sessions[a].context_handoff["deadline"]=time.monotonic()-1
        self.assertEqual(self.session.call("systemx_snapshot", {"controlSessionId":a})["snapshot"]["contextHandoff"]["state"],"expired")
        with self.assertRaises(server.ConflictError):publish(a,replacement["requestId"])
        pending=self.session.call("systemx_request_context", {"controlSessionId":a})
        self.session.call("systemx_open_dashboard", {"controlSessionId":a,"target":str(target)})
        self.assertIsNone(self.session.native_sessions[a].context_handoff)
        with self.assertRaises(server.ConflictError):publish(a,pending["requestId"])
        failed_selection=self.session.call("systemx_request_context", {"controlSessionId":a})
        old_controller=self.session.native_sessions[a].controller
        with self.assertRaises(ValueError):
            self.session.call("systemx_open_dashboard", {"controlSessionId":a,"target":str(self.base/"missing")})
        self.assertIs(self.session.native_sessions[a].controller,old_controller)
        self.assertIsNone(self.session.native_sessions[a].context_handoff)
        with self.assertRaises(server.ConflictError):publish(a,failed_selection["requestId"])

    def test_context_publication_rejects_unknown_fields_bounds_and_invalid_target_without_consuming(self):
        target=self.project()
        identifier=self.session.call("systemx_open_dashboard", {"isolated":True})["controlSessionId"]
        request=self.session.call("systemx_request_context", {"controlSessionId":identifier})
        args={"controlSessionId":identifier,"requestId":request["requestId"],"target":str(target),"sourceLabel":"Test"}
        invalid=({"allowWrites":True},{"sourceLabel":""},{"observations":"not a list"},
                 {"observations":["x"]*6},{"observations":["x"*301]},{"observations":[""]},
                 {"observations":["\ud800"]},{"target":str(self.base/"missing")},
                 {"target":"."},{"target":"relative/project"},{"target":""},{"target":"~/project"})
        for changes in invalid:
            with self.subTest(changes=changes), self.assertRaises((ValueError,OSError)):
                self.session.call("systemx_publish_context", {**args,**changes})
        child=self.session.native_sessions[identifier]
        self.assertIsNone(child.controller)
        self.assertEqual(child.context_handoff["state"],"pending")
        self.assertTrue(self.session.call("systemx_publish_context", args)["published"])

    def test_pending_context_gates_apply_and_creation_or_manual_selection_clears_attribution(self):
        target=self.project()
        identifier=self.session.call("systemx_open_dashboard", {"isolated":True})["controlSessionId"]
        request=self.session.call("systemx_request_context", {"controlSessionId":identifier})
        for name in ("systemx_apply","systemx_settings_apply"):
            with self.assertRaises(server.ReadOnlyError):
                self.session.call(name,{"controlSessionId":identifier,"previewId":"unreviewed","expectedRevision":"none"})
        self.session.call("systemx_publish_context", {"controlSessionId":identifier,"requestId":request["requestId"],
            "target":str(target),"sourceLabel":"Test"})
        child=self.session.native_sessions[identifier]
        self.assertTrue(child.context_source)
        child._settings=SimpleNamespace(apply=mock.Mock(return_value={"applied":True,"operation":"project.create","target":str(target)}))
        child.call("systemx_settings_apply",{"previewId":"fixture","expectedRevision":"fixture"})
        self.assertIsNone(child.context_handoff)
        self.assertIsNone(child.context_source)

    def test_context_expiry_is_rechecked_after_workspace_validation_before_binding(self):
        target=self.project()
        snapshot=server.Controller(target).snapshot()
        identifier=self.session.call("systemx_open_dashboard", {"isolated":True})["controlSessionId"]
        request=self.session.call("systemx_request_context", {"controlSessionId":identifier})
        child=self.session.native_sessions[identifier]
        def delayed_snapshot():
            child.context_handoff["deadline"]=time.monotonic()-1
            return snapshot
        candidate=SimpleNamespace(snapshot=delayed_snapshot)
        with mock.patch.object(server,"Controller",return_value=candidate), self.assertRaises(server.ConflictError):
            self.session.call("systemx_publish_context", {"controlSessionId":identifier,"requestId":request["requestId"],
                "target":str(target),"sourceLabel":"Test"})
        self.assertIsNone(child.controller)
        self.assertIsNone(child.context_source)

    def test_context_only_poll_does_not_snapshot_or_read_project_records(self):
        target=self.project()
        identifier=self.session.call("systemx_open_dashboard", {"isolated":True,"target":str(target)})["controlSessionId"]
        request=self.session.call("systemx_request_context", {"controlSessionId":identifier})
        child=self.session.native_sessions[identifier]
        with mock.patch.object(child.controller,"snapshot",side_effect=AssertionError("poll read project")), \
             mock.patch.object(control,"_bytes",side_effect=AssertionError("poll read files")):
            result=self.session.call("systemx_snapshot",{"controlSessionId":identifier,"contextOnly":True})
        self.assertEqual(set(result),{"controlSessionId","contextHandoff","contextSource"})
        self.assertEqual(result["contextHandoff"]["requestId"],request["requestId"])
        self.assertIsNone(result["contextSource"])
        self.assertNotIn("snapshot",result)
        self.assertNotIn("tasks",result)
        self.assertIn("snapshot",self.session.call("systemx_snapshot",{"controlSessionId":identifier,"contextOnly":False}))
        with self.assertRaises(ValueError):
            self.session.call("systemx_snapshot",{"controlSessionId":identifier,"contextOnly":"true"})

    def navigation(self, identifier, operation, payload=None):
        args = {"controlSessionId": identifier, "operation": operation}
        if payload is not None:
            args["payload"] = payload
        return self.session.call("systemx_projects", args)

    def project_publication(self, identifier, request, target):
        return {"controlSessionId": identifier, "requestId": request["requestId"],
                "projects": [{"projectId": "local-one", "label": "Local One", "path": str(target),
                              "pinned": True, "active": False}], "sourceLabel": "Documented local Codex queries",
                "observedAt": datetime.now(timezone.utc).isoformat(), "coverage": {"recentThreadLimit": 50}}

    def test_navigation_is_native_only_app_metadata_and_no_scope_or_listener_inference(self):
        self.initialize()
        tool = next(value for value in self.rpc("tools/list")["result"]["tools"] if value["name"] == "systemx_projects")
        self.assertEqual(tool["_meta"]["ui"]["visibility"], ["app"])
        self.assertNotIn("resourceUri", tool["_meta"]["ui"])
        with self.assertRaises(server.ReadOnlyError):
            self.session.call("systemx_projects", {"operation": "read"})
        a = self.session.call("systemx_open_dashboard", {"isolated": True})["controlSessionId"]
        with mock.patch.object(server.Controller, "snapshot", side_effect=AssertionError("Navigation does not read project records")):
            self.assertEqual(self.navigation(a, "read"), {"saved": [None, None, None], "catalog": None, "recent": [],
                                                        "navigationStorage": server.NavigationStore(self.session.state_dir).storage(),
                                                        "catalogHandoff": None, "controlSessionId": a})
            request = self.navigation(a, "request-codex")
            self.assertEqual(self.navigation(a, "status")["catalogHandoff"]["requestId"], request["requestId"])
        self.assertIsNone(self.session.native_sessions[a].controller)
        self.assertIsNone(self.session.native_sessions[a].http)
        self.assertFalse((self.base / "plugin-state").exists())

    def test_folder_inspection_keeps_the_native_scope_and_preferences_unchanged(self):
        present = self.project("bound-project").resolve()
        candidate = (self.base / "prospective-project").resolve()
        candidate.mkdir()
        identifier = self.session.call("systemx_open_dashboard",
            {"isolated": True, "target": str(present), "allowWrites": True})["controlSessionId"]
        view = self.session.native_sessions[identifier]
        binding = view.controller
        before = self.tree(self.base)
        with mock.patch.object(server.Controller, "snapshot", side_effect=AssertionError("Inspection read records")), \
             mock.patch.object(server.NavigationStore, "__init__", side_effect=AssertionError("Inspection opened preferences")):
            for target, expected in ((present, "present"), (candidate, "absent")):
                response = self.navigation(identifier, "inspect", {"path": str(target)})
                self.assertEqual(response, {"folderStatus": {"path": str(target), "state": expected},
                                            "controlSessionId": identifier})
        self.assertIs(view.controller, binding)
        self.assertEqual(self.tree(self.base), before)
        self.assertIsNone(view.http)
        with self.assertRaises(server.ReadOnlyError):
            self.session.call("systemx_projects", {"operation": "inspect", "payload": {"path": str(candidate)}})

    def test_navigation_saved_slots_share_private_state_without_project_binding(self):
        target = self.project("saved-directory")
        original = self.tree(target)
        a = self.session.call("systemx_open_dashboard", {"isolated": True})["controlSessionId"]
        b = self.session.call("systemx_open_dashboard", {"isolated": True})["controlSessionId"]
        result = self.navigation(a, "save", {"slot": 2, "path": str(target), "label": "Saved Directory"})
        self.assertEqual(result["saved"][1]["path"], str(target.resolve()))
        self.assertEqual(self.navigation(b, "read")["saved"], result["saved"])
        self.assertIsNone(self.session.native_sessions[a].controller)
        self.assertIsNone(self.session.native_sessions[b].controller)
        self.assertIsNone(self.navigation(b, "remove", {"slot": 2})["saved"][1])
        self.assertEqual(self.tree(target), original)

    def test_recent_explicit_project_selections_survive_reopen_as_suggestions_without_rebinding(self):
        first,second=self.project("recent-first"),self.project("recent-second")
        originals={str(target):self.tree(target) for target in (first,second)}
        a=self.session.call("systemx_open_dashboard",{"isolated":True,"target":str(first),"allowWrites":True})["controlSessionId"]
        b=self.session.call("systemx_open_dashboard",{"isolated":True,"target":str(second)})["controlSessionId"]
        expected=[str(second.resolve()),str(first.resolve())]
        self.assertEqual([row["path"] for row in self.navigation(a,"read")["recent"]],expected)
        with self.assertRaises(ValueError):
            self.session.call("systemx_open_dashboard",{"controlSessionId":a,"target":str(self.base/"absent")})
        self.assertEqual([row["path"] for row in self.navigation(a,"read")["recent"]],expected)
        self.assertEqual(self.session.native_sessions[a].controller.target,first.resolve())
        self.assertEqual(self.session.native_sessions[b].controller.target,second.resolve())
        launched=self.session.call("systemx_open_project_panel",{})
        self.assertTrue(launched["snapshot"]["setupRequired"])
        fresh=self.session.call("systemx_open_dashboard",{"isolated":True})["controlSessionId"]
        with mock.patch.object(server.Controller,"snapshot",side_effect=AssertionError("History read must not inspect projects")):
            history=self.navigation(fresh,"read")["recent"]
        self.assertEqual([row["path"] for row in history],expected)
        self.assertIsNone(self.session.native_sessions[fresh].controller)
        self.assertFalse(self.session.native_sessions[fresh].writable)
        for target in (first,second):self.assertEqual(self.tree(target),originals[str(target)])

    def test_recent_registered_child_is_separate_from_same_root_and_revalidated_on_selection(self):
        target=self.project("recent-child-root")
        outer=target/".SYSTEMX"
        child=outer/"Projects/Child/.SYSTEMXP"
        shutil.copytree(outer,child,ignore=shutil.ignore_patterns("Projects"))
        (outer/"Projects/REGISTRY.json").write_text(json.dumps({"schemaVersion":1,"projects":[{
            "name":"Child","path":"Projects/Child","records":"Projects/Child/.SYSTEMXP","kind":"software"}]}))
        a=self.session.call("systemx_open_dashboard",{"isolated":True,"target":str(target)})["controlSessionId"]
        self.session.call("systemx_open_dashboard",{"controlSessionId":a,"target":str(target),"project":"Child"})
        history=self.navigation(a,"read")["recent"]
        self.assertEqual([row["project"] for row in history],["Child",None])
        (outer/"Projects/REGISTRY.json").write_text(json.dumps({"schemaVersion":1,"projects":[]}))
        fresh=self.session.call("systemx_open_dashboard",{"isolated":True})["controlSessionId"]
        with self.assertRaisesRegex(ValueError,"not registered"):
            self.session.call("systemx_open_dashboard",{"controlSessionId":fresh,"target":history[0]["path"],"project":history[0]["project"]})
        self.assertIsNone(self.session.native_sessions[fresh].controller)
        self.assertEqual(self.navigation(fresh,"read")["recent"],history)

    def test_recent_preference_failure_is_explicit_warning_and_preserves_selected_readonly_scope(self):
        target=self.project("recent-write-failure")
        original=self.tree(target)
        with mock.patch.object(server.NavigationStore,"remember",side_effect=ValueError("Private preferences rejected")):
            opened=self.session.call("systemx_open_dashboard",{"isolated":True,"target":str(target)})
        a=opened["controlSessionId"]
        self.assertEqual(opened["snapshot"]["scope"]["projectRoot"],str(target.resolve()))
        self.assertFalse(opened["snapshot"]["scope"]["writable"])
        self.assertTrue(any("recent-folder preference was not saved" in warning for warning in opened["snapshot"]["warnings"]))
        self.assertEqual(self.tree(target),original)
        self.assertEqual(self.navigation(a,"read")["recent"],[])
        rebound=self.session.call("systemx_open_dashboard",{"controlSessionId":a,"target":str(target)})
        self.assertFalse(any("recent-folder preference was not saved" in warning for warning in rebound["snapshot"]["warnings"]))

    def test_recent_conversation_handoff_source_is_saved_without_inventing_desktop_focus(self):
        target=self.project("recent-context")
        original=self.tree(target)
        a=self.session.call("systemx_open_dashboard",{"isolated":True})["controlSessionId"]
        request=self.session.call("systemx_request_context",{"controlSessionId":a})
        published=self.session.call("systemx_publish_context",{"controlSessionId":a,"requestId":request["requestId"],
            "target":str(target),"sourceLabel":"Current conversation workspace"})
        row=self.navigation(a,"read")["recent"][0]
        self.assertEqual(row["source"],"conversation-handoff")
        self.assertEqual(row["path"],str(target.resolve()))
        self.assertFalse(published["snapshot"]["contextSource"]["automaticFocusTracking"])
        self.assertFalse(published["snapshot"]["scope"]["writable"])
        self.assertEqual(self.tree(target), original)

    def test_catalog_publication_is_view_nonce_bound_one_use_and_never_rebinds_writable_scope(self):
        target = self.project("catalog-directory")
        original = self.tree(target)
        a = self.session.call("systemx_open_dashboard", {"isolated": True, "target": str(target), "allowWrites": True})["controlSessionId"]
        b = self.session.call("systemx_open_dashboard", {"isolated": True})["controlSessionId"]
        child = self.session.native_sessions[a]
        controller = child.controller
        request = self.navigation(a, "request-codex")
        other_request = self.navigation(b, "request-codex")
        args = self.project_publication(a, request, target)
        with self.assertRaises(server.ConflictError):
            self.session.call("systemx_publish_projects", {**args, "controlSessionId": b})
        result = self.session.call("systemx_publish_projects", args)
        self.assertTrue(result["published"])
        self.assertNotIn("syncSessionReleased", result)
        self.assertIs(self.session.native_sessions[a], child)
        self.assertFalse(child._closed)
        self.assertEqual(result["catalogHandoff"]["state"], "complete")
        self.assertEqual(result["catalogSummary"]["hostId"], "local")
        self.assertEqual(result["catalogSummary"]["coverage"]["activeDefinition"], "active-local-thread-in-recent-50")
        self.assertIs(child.controller, controller)
        self.assertTrue(child.writable)
        self.assertEqual(self.navigation(b, "read")["catalog"]["projects"][0]["projectId"], "local-one")
        self.assertEqual(self.navigation(b, "status")["catalogHandoff"]["requestId"], other_request["requestId"])
        with self.assertRaises(server.ConflictError):
            self.session.call("systemx_publish_projects", args)
        self.assertEqual(self.tree(target), original)

    def test_model_catalog_publication_never_returns_saved_private_directories(self):
        target = self.base / "catalog-project"
        target.mkdir()
        private = self.base / "private-unrelated-administration"
        private.mkdir()
        a = self.session.call("systemx_open_dashboard", {"isolated": True})["controlSessionId"]
        self.navigation(a, "save", {"slot": 1, "path": str(private), "label": "Unrelated private shortcut"})
        request = self.navigation(a, "request-codex")
        result = self.session.call("systemx_publish_projects", self.project_publication(a, request, target))
        encoded = json.dumps(result)
        self.assertNotIn(str(private), encoded)
        self.assertNotIn("Unrelated private shortcut", encoded)
        self.assertNotIn("saved", result)
        self.assertNotIn("catalog", result)
        self.assertNotIn("projects", result["catalogSummary"])
        self.assertEqual(result["catalogSummary"]["projectCount"], 1)
        self.assertEqual(self.navigation(a, "read")["saved"][0]["path"], str(private.resolve()))

    def test_catalog_nonce_expires_replaces_and_manual_rebind_cancels_even_on_failure(self):
        target = self.project("catalog-nonces")
        a = self.session.call("systemx_open_dashboard", {"isolated": True})["controlSessionId"]
        child = self.session.native_sessions[a]
        first = self.navigation(a, "request-codex")
        second = self.navigation(a, "request-codex")
        with self.assertRaises(server.ConflictError):
            self.session.call("systemx_publish_projects", self.project_publication(a, first, target))
        child.catalog_handoff["deadline"] = time.monotonic() - 1
        self.assertEqual(self.navigation(a, "status")["catalogHandoff"]["state"], "expired")
        with self.assertRaises(server.ConflictError):
            self.session.call("systemx_publish_projects", self.project_publication(a, second, target))
        third = self.navigation(a, "request-codex")
        with self.assertRaises((ValueError, OSError)):
            self.session.call("systemx_open_dashboard", {"controlSessionId": a, "target": str(self.base / "absent")})
        self.assertIsNone(self.navigation(a, "status")["catalogHandoff"])
        with self.assertRaises(server.ConflictError):
            self.session.call("systemx_publish_projects", self.project_publication(a, third, target))
        self.assertFalse((self.base / "plugin-state").exists())

    def test_catalog_expiry_after_validation_or_at_final_commit_never_updates_preferences(self):
        target = self.project("catalog-race")
        a = self.session.call("systemx_open_dashboard", {"isolated": True})["controlSessionId"]
        child = self.session.native_sessions[a]
        request = self.navigation(a, "request-codex")
        real_catalog = server.project_catalog
        def expire_during_validation(*args):
            value = real_catalog(*args)
            child.catalog_handoff["deadline"] = time.monotonic() - 1
            return value
        with mock.patch.object(server, "project_catalog", side_effect=expire_during_validation), self.assertRaises(server.ConflictError):
            self.session.call("systemx_publish_projects", self.project_publication(a, request, target))
        self.assertFalse((self.base / "plugin-state").exists())
        request = self.navigation(a, "request-codex")
        real_replace = sys.modules[server.NavigationStore.__module__].os.replace
        real_fsync = sys.modules[server.NavigationStore.__module__].os.fsync
        def expire_after_write(descriptor):
            real_fsync(descriptor)
            child.catalog_handoff["deadline"] = time.monotonic() - 1
        with mock.patch.object(sys.modules[server.NavigationStore.__module__].os, "fsync", side_effect=expire_after_write), \
                mock.patch.object(sys.modules[server.NavigationStore.__module__].os, "replace", wraps=real_replace) as replace, \
                self.assertRaises(server.ConflictError):
            self.session.call("systemx_publish_projects", self.project_publication(a, request, target))
        replace.assert_not_called()
        self.assertIsNone(self.navigation(a, "read")["catalog"])

    def test_catalog_publish_schema_bounds_invalid_paths_and_unknown_fields_preserve_request(self):
        target = self.project("catalog-schema")
        a = self.session.call("systemx_open_dashboard", {"isolated": True})["controlSessionId"]
        request = self.navigation(a, "request-codex")
        args = self.project_publication(a, request, target)
        entry = args["projects"][0]
        for changes in ({"projects": "invalid"}, {"projects": [entry] * 101},
                        {"projects": [{**entry, "path": "."}]}, {"projects": [{**entry, "active": "active"}]},
                        {"projects": [{**entry, "unknown": True}]}, {"coverage": {"recentThreadLimit": True}},
                        {"coverage": {"recentThreadLimit": 100}}, {"observedAt": "no-time"},
                        {"unknown": True}):
            with self.subTest(changes=repr(changes)[:100]), self.assertRaises((ValueError, OSError)):
                self.session.call("systemx_publish_projects", {**args, **changes})
        self.assertEqual(self.navigation(a, "status")["catalogHandoff"]["state"], "pending")
        self.assertFalse((self.base / "plugin-state").exists())
        self.assertTrue(self.session.call("systemx_publish_projects", args)["published"])

    def test_catalog_status_does_not_read_store_snapshot_or_files(self):
        a = self.session.call("systemx_open_dashboard", {"isolated": True})["controlSessionId"]
        request = self.navigation(a, "request-codex")
        with mock.patch.object(server.NavigationStore, "read", side_effect=AssertionError("No preference read")), \
                mock.patch.object(server.Controller, "snapshot", side_effect=AssertionError("No project snapshot")), \
                mock.patch.object(Path, "read_bytes", side_effect=AssertionError("No file content read")):
            result = self.navigation(a, "status")
        self.assertEqual(set(result), {"controlSessionId", "catalogHandoff"})
        self.assertEqual(result["catalogHandoff"]["requestId"], request["requestId"])

    def test_paired_http_cannot_use_native_project_navigation_or_publish(self):
        status, _, result = self.request("POST", "/api/tools/systemx_projects", {"operation": "read"})
        self.assertEqual(status, 403)
        self.assertIn("isolated native", result["error"])
        status, _, result = self.request("POST", "/api/tools/systemx_projects", {"operation": "read", "controlSessionId": "other"})
        self.assertEqual(status, 403)
        self.assertIn("cannot select", result["error"])

    def test_isolated_native_open_never_inherits_the_model_or_another_panels_scope(self):
        target = self.project()
        self.session.call("systemx_open_dashboard", {"target": str(target), "allowWrites": True})
        one = self.session.call("systemx_open_dashboard", {"isolated": True})
        two = self.session.call("systemx_open_dashboard", {"isolated": True, "pairedGui": False})
        self.assertNotEqual(one["controlSessionId"], two["controlSessionId"])
        for opened in (one, two):
            self.assertTrue(opened["snapshot"]["setupRequired"])
            self.assertFalse(opened["snapshot"]["writable"])
            self.assertIsNone(opened["gui"])
            self.assertIsNone(self.session.native_sessions[opened["controlSessionId"]].http)
        self.assertEqual(self.session.snapshot()["scope"]["projectRoot"], str(target.resolve()))
        self.assertTrue(self.session.writable)

    def test_native_panels_keep_projects_writes_and_previews_independent(self):
        first, second = self.project("panel-first"), self.project("panel-second")
        a = self.session.call("systemx_open_dashboard", {"isolated": True, "target": str(first), "allowWrites": True})["controlSessionId"]
        b = self.session.call("systemx_open_dashboard", {"isolated": True, "target": str(second)})["controlSessionId"]
        preview = self.session.call("systemx_preview", {"controlSessionId": a, "operation": "task.create",
            "payload": {"title": "Panel A task", "acceptance": ["Only panel A project changes"]}})
        review = {"previewId": preview["previewId"], "expectedRevision": preview["expectedRevision"]}
        with self.assertRaises(server.ReadOnlyError):
            self.session.call("systemx_apply", {"controlSessionId": b, **review})
        self.session.call("systemx_open_dashboard", {"controlSessionId": b, "target": str(second), "allowWrites": True})
        with self.assertRaises(server.ConflictError):
            self.session.call("systemx_apply", {"controlSessionId": b, **review})
        applied = self.session.call("systemx_apply", {"controlSessionId": a, **review})
        self.assertEqual(applied["controlSessionId"], a)
        self.assertEqual(len(applied["snapshot"]["tasks"]), 1)
        other = self.session.call("systemx_snapshot", {"controlSessionId": b})
        self.assertEqual(other["controlSessionId"], b)
        self.assertEqual(other["snapshot"]["scope"]["projectRoot"], str(second.resolve()))
        self.assertEqual(other["snapshot"]["tasks"], [])
        self.assertTrue(self.session.snapshot()["setupRequired"])
        self.assertIsNone(self.session.http)

    def test_navigation_memory_metadata_is_shared_without_binding_panels_or_writing_disk(self):
        target=self.project("memory-shortcut")
        a=self.session.call("systemx_open_dashboard",{"isolated":True})["controlSessionId"]
        b=self.session.call("systemx_open_dashboard",{"isolated":True})["controlSessionId"]
        with mock.patch("navigation.guarded_persistence_available",return_value=False):
            saved=self.navigation(a,"save",{"slot":1,"path":str(target),"label":"Temporary shortcut"})
            read=self.navigation(b,"read")
        self.assertEqual(read["saved"][0]["path"],str(target.resolve()))
        self.assertEqual(saved["navigationStorage"]["kind"],"memory")
        self.assertFalse(read["navigationStorage"]["persistent"])
        self.assertTrue(read["navigationStorage"]["resetOnProcessExit"])
        self.assertIsNone(self.session.native_sessions[a].controller)
        self.assertIsNone(self.session.native_sessions[b].controller)
        self.assertFalse((self.base/"plugin-state").exists())

    def test_explicit_fresh_catalog_sync_returns_one_use_nonce_without_retargeting_a_panel(self):
        first,second=self.project("catalog-model"),self.project("catalog-native")
        self.session.call("systemx_open_dashboard",{"target":str(first),"allowWrites":True})
        other=self.session.call("systemx_open_dashboard",{"isolated":True,"target":str(second),"allowWrites":True})["controlSessionId"]
        before=self.tree(first)
        opened=self.session.call("systemx_open_dashboard",{"isolated":True,"requestProjects":True})
        identifier=opened["controlSessionId"];nonce=opened["projectSync"]["requestId"]
        child=self.session.native_sessions[identifier]
        self.assertTrue(opened["snapshot"]["setupRequired"])
        self.assertFalse(opened["snapshot"]["writable"])
        self.assertIsNone(opened["gui"])
        self.assertEqual(nonce,child.catalog_handoff["requestId"])
        published=self.session.call("systemx_publish_projects",{"controlSessionId":identifier,"requestId":nonce,
            "sourceLabel":"Explicit Codex project list request","observedAt":datetime.now(timezone.utc).isoformat(),
            "coverage":{"recentThreadLimit":50},"projects":[{"projectId":"local-first","label":"First",
                "path":str(first.resolve()),"pinned":True,"active":False}]})
        self.assertTrue(published["published"])
        self.assertTrue(published["syncSessionReleased"])
        self.assertEqual(published["controlSessionId"],identifier)
        self.assertNotIn(identifier,self.session.native_sessions)
        self.assertTrue(child._closed)
        self.assertIsNone(child.controller)
        self.assertEqual(self.session.controller.target,first.resolve())
        self.assertEqual(self.session.native_sessions[other].controller.target,second.resolve())
        self.assertTrue(self.session.native_sessions[other].writable)
        self.assertEqual(before,self.tree(first))
        with self.assertRaises(server.ReadOnlyError):
            self.session.call("systemx_publish_projects",{"controlSessionId":identifier,"requestId":nonce,
                "sourceLabel":"Duplicate request","observedAt":datetime.now(timezone.utc).isoformat(),
                "coverage":{"recentThreadLimit":50},"projects":[]})

    def test_one_shot_catalog_sync_is_metadata_only_and_preserves_failed_request_for_retry(self):
        target=self.project("sync-only-scope")
        before=self.tree(target)
        opened=self.session.call("systemx_open_dashboard",{"isolated":True,"requestProjects":True})
        identifier=opened["controlSessionId"];child=self.session.native_sessions[identifier]
        request=opened["projectSync"]
        attempts=[("systemx_open_dashboard",{"target":str(target),"allowWrites":True}),
                  ("systemx_open_dashboard",{}),("systemx_snapshot",{}),
                  ("systemx_settings_read",{}),("systemx_commands_read",{"action":"catalog"}),
                  ("systemx_settings_preview",{"operation":"worker.start","payload":{}}),
                  ("systemx_settings_apply",{"previewId":"unused","expectedRevision":"unused"}),
                  ("systemx_preview",{"operation":"task.create","payload":{}}),
                  ("systemx_apply",{"previewId":"unused","expectedRevision":"unused"}),
                  ("systemx_request_context",{}),
                  ("systemx_publish_context",{"requestId":"unused","target":str(target),"sourceLabel":"Test"})]
        attempts.extend(("systemx_projects",{"operation":operation,"payload":payload})
                        for operation,payload in (("read",{}),("browse",{"path":str(target)}),
                            ("save",{"slot":1,"path":str(target)}),("remove",{"slot":1}),("request-codex",{})))
        with mock.patch.object(server.Session,"settings",side_effect=AssertionError("No controls may be instantiated")):
            for name,args in attempts:
                with self.subTest(name=name,args=args),self.assertRaises(server.ReadOnlyError):
                    self.session.call(name,{"controlSessionId":identifier,**args})
        with mock.patch.object(server.Controller,"snapshot",side_effect=AssertionError("Metadata never reads a project")):
            status=self.navigation(identifier,"status")
            metadata=self.session.call("systemx_snapshot",{"controlSessionId":identifier,"contextOnly":True})
        self.assertEqual(status["catalogHandoff"]["requestId"],request["requestId"])
        self.assertEqual(metadata,{"contextHandoff":None,"contextSource":None,"controlSessionId":identifier})
        args=self.project_publication(identifier,request,target)
        with self.assertRaises(ValueError):
            self.session.call("systemx_publish_projects",{**args,"projects":[{**args["projects"][0],"path":"relative"}]})
        with self.assertRaises(server.ConflictError):
            self.session.call("systemx_publish_projects",{**args,"requestId":"wrong-request"})
        self.assertIs(self.session.native_sessions[identifier],child)
        self.assertEqual(self.navigation(identifier,"status")["catalogHandoff"]["state"],"pending")
        self.assertIsNone(child.controller)
        self.assertFalse(child.writable)
        self.assertIsNone(child._settings)
        self.assertIsNone(child.http)
        self.assertEqual(before,self.tree(target))
        self.assertTrue(self.session.call("systemx_publish_projects",args)["syncSessionReleased"])

    def test_successful_one_shot_catalog_syncs_do_not_exhaust_normal_panel_budget(self):
        normal=self.session.call("systemx_open_dashboard",{"isolated":True})["controlSessionId"]
        retained=self.session.native_sessions[normal]
        for number in range(server.MAX_NATIVE_SESSIONS+5):
            opened=self.session.call("systemx_open_dashboard",{"isolated":True,"requestProjects":True})
            identifier=opened["controlSessionId"]
            result=self.session.call("systemx_publish_projects",{"controlSessionId":identifier,
                "requestId":opened["projectSync"]["requestId"],"projects":[],"sourceLabel":"Explicit test sync "+str(number),
                "observedAt":datetime.now(timezone.utc).isoformat(),"coverage":{"recentThreadLimit":50}})
            self.assertTrue(result["syncSessionReleased"])
            self.assertEqual(set(self.session.native_sessions),{normal})
            self.assertIs(self.session.native_sessions[normal],retained)
        self.assertTrue(self.session.call("systemx_snapshot",{"controlSessionId":normal})["snapshot"]["setupRequired"])
        other=self.session.call("systemx_open_dashboard",{"isolated":True})["controlSessionId"]
        self.assertIn(other,self.session.native_sessions)

    def test_one_shot_catalog_sync_expiry_is_bounded_and_pruned_without_renewal(self):
        opened=self.session.call("systemx_open_dashboard",{"isolated":True,"requestProjects":True})
        identifier=opened["controlSessionId"];child=self.session.native_sessions[identifier]
        self.assertEqual(child.deadline,child.catalog_handoff["deadline"])
        self.assertLessEqual(child.deadline,time.monotonic()+server.CONTEXT_REQUEST_SECONDS)
        self.assertEqual(child.expires,opened["projectSync"]["expiresAt"])
        self.assertEqual(child.expires,child.catalog_handoff["expiresAt"])
        child.deadline=time.monotonic()-1
        with self.assertRaises(server.ReadOnlyError):self.navigation(identifier,"status")
        self.session.call("systemx_open_dashboard",{"isolated":True})
        self.assertNotIn(identifier,self.session.native_sessions)
        self.assertTrue(child._closed)
        short=server.Session(self.base/"short-plugin-state",lifetime=1)
        try:
            opened=short.call("systemx_open_dashboard",{"isolated":True,"requestProjects":True})
            child=short.native_sessions[opened["controlSessionId"]]
            self.assertLessEqual(child.deadline,time.monotonic()+1)
            self.assertEqual(child.deadline,child.catalog_handoff["deadline"])
            self.assertEqual(child.expires,opened["projectSync"]["expiresAt"])
        finally:short.close()

    def test_one_shot_sync_retirement_closes_outside_registry_lock(self):
        target=self.base/"retiring-catalog-project";target.mkdir()
        normal=self.session.call("systemx_open_dashboard",{"isolated":True})["controlSessionId"]
        opened=self.session.call("systemx_open_dashboard",{"isolated":True,"requestProjects":True})
        identifier=opened["controlSessionId"];child=self.session.native_sessions[identifier]
        real_close=child.close
        entered=threading.Event();release=threading.Event();independent_done=threading.Event();errors=[];results=[]
        def held_close():
            entered.set();release.wait(3);real_close()
        child.close=held_close
        def publish():
            try:results.append(self.session.call("systemx_publish_projects",self.project_publication(identifier,opened["projectSync"],target)))
            except Exception as exc:errors.append(exc)
        def independent():
            try:self.session.call("systemx_snapshot",{"controlSessionId":normal});independent_done.set()
            except Exception as exc:errors.append(exc)
        publishing=threading.Thread(target=publish);reading=threading.Thread(target=independent)
        try:
            publishing.start();self.assertTrue(entered.wait(1))
            self.assertNotIn(identifier,self.session.native_sessions)
            reading.start();self.assertTrue(independent_done.wait(1),"Sync retirement held an unrelated panel's registry lock")
        finally:
            release.set()
            for thread in (publishing,reading):
                if thread.ident is not None:thread.join(timeout=3)
        self.assertFalse(errors,errors)
        self.assertTrue(child._closed)
        self.assertTrue(results[0]["syncSessionReleased"])

    def test_catalog_sync_flag_is_limited_to_fresh_isolated_readonly_creation(self):
        identifier=self.session.call("systemx_open_dashboard",{"isolated":True})["controlSessionId"]
        for args in ({"requestProjects":True},{"requestProjects":False},
                     {"isolated":True,"requestProjects":True,"allowWrites":True},
                     {"isolated":True,"requestProjects":True,"pairedGui":True},
                     {"isolated":True,"requestProjects":True,"target":str(self.base)},
                     {"isolated":True,"requestProjects":True,"project":"Child"},
                     {"controlSessionId":identifier,"requestProjects":True}):
            with self.subTest(args=args),self.assertRaises(ValueError):
                self.session.call("systemx_open_dashboard",args)
        opened=self.session.call("systemx_open_dashboard",{"isolated":True,"requestProjects":False})
        self.assertNotIn("projectSync",opened)
        self.assertIsNone(self.session.native_sessions[opened["controlSessionId"]].catalog_handoff)

    def test_pruning_slow_expired_panel_does_not_hold_other_panels_registry_lock(self):
        a=self.session.call("systemx_open_dashboard",{"isolated":True})["controlSessionId"]
        b=self.session.call("systemx_open_dashboard",{"isolated":True})["controlSessionId"]
        child=self.session.native_sessions[a]
        entered=threading.Event();release=threading.Event();b_done=threading.Event();errors=[]
        def held(name,args):
            with child.lock:
                entered.set();release.wait(3)
                return {"snapshot":self.session.setup_snapshot()}
        child.call=held
        def invoke(function):
            try:function()
            except Exception as exc:errors.append(exc)
        first=threading.Thread(target=invoke,args=(lambda:self.session.call("systemx_snapshot",{"controlSessionId":a}),))
        opening=threading.Thread(target=invoke,args=(lambda:self.session.call("systemx_open_dashboard",{"isolated":True}),))
        independent=threading.Thread(target=invoke,args=(lambda:(self.session.call("systemx_snapshot",{"controlSessionId":b}),b_done.set()),))
        try:
            first.start();self.assertTrue(entered.wait(1));child.deadline=time.monotonic()-1
            opening.start()
            opening.join(timeout=1)
            self.assertFalse(opening.is_alive(),"Expired in-flight panel blocked opening an independent panel")
            self.assertIn(a,self.session.native_sessions)
            independent.start();self.assertTrue(b_done.wait(1),"Unrelated panel was blocked by expired-panel cleanup")
        finally:
            release.set()
            for thread in (first,opening,independent):
                if thread.ident is not None:thread.join(timeout=3)
        self.assertFalse(errors,errors)
        self.session.call("systemx_open_dashboard",{"isolated":True})
        self.assertNotIn(a,self.session.native_sessions)
        self.assertTrue(child._closed)

    def test_native_binding_rejects_unknown_ids_nested_panels_and_http_service(self):
        for identifier in ("", "unknown", "x" * 128):
            with self.assertRaises(server.ReadOnlyError):
                self.session.call("systemx_snapshot", {"controlSessionId": identifier})
        identifier = self.session.call("systemx_open_dashboard", {"isolated": True})["controlSessionId"]
        for args in ({"controlSessionId": identifier, "isolated": True},
                     {"controlSessionId": identifier, "pairedGui": True},
                     {"isolated": True, "pairedGui": True}):
            with self.assertRaises(ValueError):
                self.session.call("systemx_open_dashboard", args)
        self.assertEqual(len(self.session.native_sessions), 1)
        child = self.session.native_sessions[identifier]
        self.assertIsNone(child.http)
        with self.assertRaises(ValueError):
            child.call("systemx_snapshot", {"controlSessionId": identifier})

    def test_native_panel_limit_prunes_expiry_but_does_not_evict_active_panels(self):
        identifiers = [self.session.call("systemx_open_dashboard", {"isolated": True})["controlSessionId"]
                       for _ in range(server.MAX_NATIVE_SESSIONS)]
        with self.assertRaises(server.ReadOnlyError):
            self.session.call("systemx_open_dashboard", {"isolated": True})
        self.assertEqual(len(self.session.native_sessions), server.MAX_NATIVE_SESSIONS)
        self.session.native_sessions[identifiers[0]].deadline = time.monotonic() - 1
        new = self.session.call("systemx_open_dashboard", {"isolated": True})["controlSessionId"]
        self.assertNotIn(identifiers[0], self.session.native_sessions)
        self.assertIn(new, self.session.native_sessions)
        self.assertEqual(len(self.session.native_sessions), server.MAX_NATIVE_SESSIONS)
        with self.assertRaises(server.ReadOnlyError):
            self.session.call("systemx_snapshot", {"controlSessionId": identifiers[0]})

    def test_expired_native_panel_refuses_reads_but_explicit_reopen_renews_only_it(self):
        a = self.session.call("systemx_open_dashboard", {"isolated": True})["controlSessionId"]
        b = self.session.call("systemx_open_dashboard", {"isolated": True})["controlSessionId"]
        first, second = self.session.native_sessions[a], self.session.native_sessions[b]
        first.deadline = time.monotonic() - 1
        second_deadline, second_token = second.deadline, second.token
        with self.assertRaises(server.ReadOnlyError):
            self.session.call("systemx_snapshot", {"controlSessionId": a})
        reopened = self.session.call("systemx_open_dashboard", {"controlSessionId": a})
        self.assertEqual(reopened["controlSessionId"], a)
        self.assertGreater(first.deadline, time.monotonic())
        self.assertFalse(reopened["snapshot"]["writable"])
        self.assertEqual((second.deadline, second.token), (second_deadline, second_token))
        self.session.close()
        self.assertEqual(self.session.native_sessions, {})
        self.assertIsNone(first.controller)
        self.assertIsNone(second.controller)

    def test_authenticated_http_page_cannot_address_native_control_bindings(self):
        identifier = self.session.call("systemx_open_dashboard", {"isolated": True})["controlSessionId"]
        for name, payload in (("systemx_snapshot", {}), ("systemx_settings_read", {}),
                              ("systemx_preview", {"operation": "focus.set", "payload": {"clear": True}})):
            status, _, body = self.request("POST", "/api/tools/" + name,
                                          {"controlSessionId": identifier, **payload})
            self.assertEqual(status, 403)
            self.assertIn("native control session", body["error"])

    def test_high_loopback_port_and_fragment_capability(self):
        gui = self.start()
        self.assertGreaterEqual(gui["port"], 49152)
        self.assertLessEqual(gui["port"], 65535)
        self.assertEqual(gui["url"], "http://127.0.0.1:" + str(gui["port"]) + "/#token=" + self.session.token)
        self.assertEqual(self.session.http.server_address[0], "127.0.0.1")
        self.assertEqual(gui, self.session.start_gui())

    def test_invalid_or_occupied_ports_do_not_replace_any_listener(self):
        for port in (-1, 80, 49151, 65536):
            with self.assertRaises(ValueError):
                self.session.start_gui(port)
        gui = self.start()
        other = server.Session(self.base / "other-state")
        try:
            with self.assertRaisesRegex(ValueError, "already in use"):
                other.start_gui(gui["port"])
            self.assertEqual(self.request("GET", "/api/health", auth=False)[0], 200)
        finally:
            other.close()

    def test_http_snapshot_requires_current_bearer(self):
        for headers, auth in ((None, False), ({"Authorization": "Bearer incorrect"}, True),
                              ({"Authorization": "Bearer \u00ff"}, True)):
            self.assertEqual(self.request("GET", "/api/snapshot", auth=auth, headers=headers)[0], 403)
        status, headers, body = self.request("GET", "/api/snapshot")
        self.assertEqual(status, 200)
        self.assertTrue(body["snapshot"]["setupRequired"])
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])

    def test_http_host_origin_and_fetch_site_are_restricted(self):
        for headers in ({"Host": "attacker.example"}, {"Host": "localhost:1"},
                        {"Origin": "https://attacker.example"}, {"Origin": "null"},
                        {"Sec-Fetch-Site": "cross-site"}, {"Sec-Fetch-Site": "same-site"}):
            self.assertEqual(self.request("GET", "/api/snapshot", headers=headers)[0], 403)
        self.start()
        origin = "http://127.0.0.1:" + str(self.port)
        self.assertEqual(self.request("GET", "/api/snapshot", headers={"Origin": origin, "Sec-Fetch-Site": "same-origin"})[0], 200)
        self.assertEqual(self.request("OPTIONS", "/api/apply", auth=False)[0], 405)

    def test_http_post_validates_auth_content_body_and_unknown_fields(self):
        valid = {"operation": "task.create", "payload": {"title": "Bounded", "acceptance": ["Reviewed"]}}
        self.assertEqual(self.request("POST", "/api/preview", valid, auth=False)[0], 403)
        self.assertEqual(self.request("POST", "/api/preview", raw=b"{}", headers={"Content-Type": "text/plain"})[0], 400)
        self.assertEqual(self.request("POST", "/api/preview", raw=b"{}", headers={"Content-Type": "application/json", "Transfer-Encoding": "chunked"})[0], 400)
        self.assertEqual(self.request("POST", "/api/preview", raw=b"", headers={"Content-Type": "application/json"})[0], 413)
        self.assertEqual(self.request("POST", "/api/preview", raw=b"{}", headers={"Content-Type": "application/json", "Content-Length": str(server.MAX_INPUT + 1)})[0], 413)
        self.assertEqual(self.request("POST", "/api/preview", raw=b'{"operation":"a","operation":"b","payload":{}}', headers={"Content-Type": "application/json"})[0], 400)
        self.assertEqual(self.request("POST", "/api/preview", raw=b'{"operation":NaN,"payload":{}}', headers={"Content-Type": "application/json"})[0], 400)
        self.assertEqual(self.request("POST", "/api/preview", {**valid, "unknown": True})[0], 400)
        self.assertEqual(self.request("POST", "/api/unknown", {})[0], 404)

    def test_authenticated_page_cannot_rebind_or_increase_write_permission(self):
        target = self.project()
        self.session.controller = server.Controller(target)
        self.assertEqual(self.request("POST", "/api/tools/systemx_open_dashboard", {"target": str(target), "allowWrites": True})[0], 403)
        self.assertFalse(self.session.controller.allow_writes)
        self.assertFalse(self.session.writable)

    def test_http_readonly_preview_and_apply_do_not_write_canonical_records(self):
        target = self.project()
        self.session.controller = server.Controller(target)
        before = self.tree(target)
        status, _, preview = self.request("POST", "/api/preview", {"operation": "task.create", "payload": {"title": "Preview", "acceptance": ["Reviewed"]}})
        self.assertEqual(status, 200)
        status, _, body = self.request("POST", "/api/apply", {"previewId": preview["previewId"], "expectedRevision": preview["revision"]})
        self.assertEqual(status, 403)
        self.assertTrue(body["error"])
        self.assertEqual(before, self.tree(target))

    def test_http_rechecks_capability_after_body_parsing_before_dispatch(self):
        first = self.project("first")
        second = self.project("second")
        self.session.call("systemx_open_dashboard", {"target": str(first)})
        original_decode = server.decode_json

        def decode_then_rebind(raw):
            value = original_decode(raw)
            self.session.call("systemx_open_dashboard", {"target": str(second), "allowWrites": True})
            return value

        with mock.patch.object(server, "decode_json", side_effect=decode_then_rebind):
            status, _, _ = self.request("POST", "/api/preview", {"operation": "focus.set", "payload": {"clear": True}})
        self.assertEqual(status, 403)
        self.assertEqual(self.session.snapshot()["scope"]["projectRoot"], str(second.resolve()))

    def test_fixed_assets_are_served_without_exposing_traversal_or_project_files(self):
        for path, typ in (("/", "text/html"), ("/app.css", "text/css"),
                          ("/app.js", "text/javascript"), ("/favicon.png", "image/png"),
                          ("/favicon.svg", "image/svg+xml"), ("/favicon.ico", "image/svg+xml")):
            status, headers, body = self.request("GET", path, auth=False)
            self.assertEqual(status, 200, path)
            self.assertTrue(headers["Content-Type"].startswith(typ))
            self.assertTrue(body)
            if path=="/":
                self.assertIn(("/favicon.svg?v="+server.PLUGIN_VERSION).encode(), body)
            if path in ("/favicon.svg","/favicon.ico"):
                self.assertIn(b"prefers-color-scheme:dark",body)
                self.assertIn(b"#303030",body)
                self.assertIn(b"#F2F2F2",body)
                self.assertIn(b"var(--systemx-ink)",body)
        for path in ("/../server.py", "/%2e%2e/server.py", "/.env", "/control.py", "/web/index.html"):
            self.assertEqual(self.request("GET", path, auth=False)[0], 404)

    def test_expired_native_and_http_calls_refuse_access(self):
        self.start()
        self.session.deadline = time.monotonic() - 1
        with self.assertRaises(server.ReadOnlyError):
            self.session.call("systemx_snapshot", {})
        self.assertEqual(self.request("POST", "/api/preview", {"operation": "focus.set", "payload": {"clear": True}})[0], 403)
        self.assertEqual(self.request("GET", "/api/snapshot")[0], 403)

    def test_native_rebind_revokes_the_previous_gui_capability(self):
        first = self.project("first")
        second = self.project("second")
        first_open = self.session.call("systemx_open_dashboard", {"target": str(first), "pairedGui": True})
        old_port = first_open["gui"]["port"]
        old_token = self.session.token
        second_open = self.session.call("systemx_open_dashboard", {"target": str(second), "allowWrites": True, "pairedGui": True})
        self.assertNotEqual(old_token, self.session.token)
        self.port = second_open["gui"]["port"]
        self.assertEqual(self.request("GET", "/api/snapshot", headers={"Authorization": "Bearer " + old_token})[0], 403)
        self.assertEqual(self.request("GET", "/api/snapshot")[2]["snapshot"]["scope"]["projectRoot"], str(second.resolve()))
        if old_port == self.port:
            self.assertEqual(self.request("POST", "/api/preview", {"operation": "focus.set", "payload": {"clear": True}},
                                          headers={"Authorization": "Bearer " + old_token})[0], 403)

    def test_explicit_native_open_renews_expired_session_and_revokes_old_token(self):
        self.session.call("systemx_open_dashboard", {"pairedGui": True})
        old_token = self.session.token
        self.session.deadline = time.monotonic() - 1
        with self.assertRaises(server.ReadOnlyError):
            self.session.call("systemx_snapshot", {})
        reopened = self.session.call("systemx_open_dashboard", {"pairedGui": True})
        self.assertGreater(self.session.deadline, time.monotonic())
        self.assertNotEqual(self.session.token, old_token)
        self.assertTrue(reopened["snapshot"]["setupRequired"])
        self.port = reopened["gui"]["port"]
        self.assertEqual(self.request("GET", "/api/snapshot", headers={"Authorization": "Bearer " + old_token})[0], 403)
        self.assertEqual(self.request("GET", "/api/snapshot")[0], 200)

    def test_successful_project_create_binds_new_scope_with_existing_write_setting(self):
        for writable in (False, True):
            with self.subTest(writable=writable):
                target = self.project("created-" + str(writable))
                service = SimpleNamespace(apply=mock.Mock(return_value={"applied": True, "operation": "project.create", "target": str(target)}))
                self.session._settings = service
                self.session.writable = writable
                result = self.session.call("systemx_settings_apply", {"previewId": "reviewed-setup", "expectedRevision": "reviewed-revision"})
                self.assertTrue(result["applied"])
                self.assertEqual(result["snapshot"]["scope"]["projectRoot"], str(target.resolve()))
                self.assertEqual(result["snapshot"]["scope"]["writable"], writable)
                self.assertEqual(self.session.controller.allow_writes, writable)
                self.assertIsNone(self.session._settings)
                service.apply.assert_called_once_with("reviewed-setup", "reviewed-revision")

    def test_applied_creation_binding_failure_reports_committed_result_and_preserves_scope(self):
        target = self.project()
        existing = server.Controller(target)
        self.session.controller = existing
        self.session._settings = SimpleNamespace(apply=mock.Mock(return_value={"applied": True, "operation": "project.create", "target": str(self.base / "missing")}))
        result = self.session.call("systemx_settings_apply", {"previewId": "reviewed-setup", "expectedRevision": "reviewed-revision"})
        self.assertTrue(result["applied"])
        self.assertTrue(result["warnings"])
        self.assertIn("setup applied", result["warnings"][0].lower())
        self.assertNotIn("snapshot", result)
        self.assertIs(self.session.controller, existing)

    def test_non_creation_and_unapplied_results_never_rebind(self):
        for result in ({"applied": False, "operation": "project.create", "target": "unused"},
                       {"applied": "true", "operation": "project.create", "target": "unused"},
                       {"applied": True, "operation": "document.edit", "target": "unused"}):
            with self.subTest(result=result):
                self.session._settings = SimpleNamespace(apply=mock.Mock(return_value=dict(result)))
                with mock.patch.object(server, "Controller") as constructor:
                    actual = self.session.call("systemx_settings_apply", {"previewId": "reviewed", "expectedRevision": "revision"})
                    self.assertEqual(actual, result)
                    constructor.assert_not_called()
                self.assertIsNone(self.session.controller)

    def test_strict_json_decoder_and_output_bound(self):
        for raw in (b'{"x":1,"x":2}', b'{"x":NaN}', b'{"x":Infinity}'):
            with self.assertRaises(ValueError):
                server.decode_json(raw)
        with mock.patch.object(server, "MAX_OUTPUT", 8):
            with self.assertRaises(ValueError):
                server.tool_result({"bounded": "too much"})

    def test_command_catalog_is_local_unbound_and_does_not_authorize_inspection(self):
        with mock.patch("runtime.urlopen", side_effect=AssertionError("catalog downloaded code")):
            catalog = self.session.call("systemx_commands_read", {})
        self.assertTrue(catalog["actions"])
        self.assertFalse((self.base / "plugin-state").exists())
        self.assertIsNone(self.session.http)
        with self.assertRaises(ValueError):
            self.session.call("systemx_commands_read", {"action": "catalog", "payload": {"argv": ["run"]}})
        with self.assertRaises(ValueError):
            self.session.call("systemx_commands_read", {"action": "security.status"})

    def test_numeric_agent_preview_is_private_to_panel_and_apply_preserves_template(self):
        target = self.project()
        template = target / ".SYSTEMX/templates/AGENT-MEMORY.md"
        template.parent.mkdir()
        shutil.copyfile(SOURCE / "templates/AGENT-MEMORY.md", template)
        panels = [self.session.call("systemx_open_dashboard", {"isolated": True})["controlSessionId"] for _ in range(2)]
        for identifier in panels:
            self.session.call("systemx_open_dashboard", {"controlSessionId": identifier,
                "target": str(target), "allowWrites": True})
        proposal = self.session.call("systemx_settings_preview", {"controlSessionId": panels[0],
            "operation": "agent.register", "payload": {"agentId": "agent.2", "role": "Local subagent review"}})
        self.assertFalse((target / ".SYSTEMX/AGENTS/agent.2").exists())
        apply = {"previewId": proposal["previewId"], "expectedRevision": proposal["expectedRevision"]}
        with self.assertRaises(control.ConflictError):
            self.session.call("systemx_settings_apply", {**apply, "controlSessionId": panels[1]})
        result = self.session.call("systemx_settings_apply", {**apply, "controlSessionId": panels[0]})
        self.assertTrue(result["applied"])
        self.assertFalse(result["executedProvider"])
        self.assertTrue((target / ".SYSTEMX/AGENTS/agent.2/MEMORY.md").is_file())
        with self.assertRaises(control.ConflictError):
            self.session.call("systemx_settings_apply", {**apply, "controlSessionId": panels[0]})

    def test_completed_or_partial_update_rebinds_readonly_and_invalidates_old_services(self):
        target = self.project()
        for applied,partial in ((True,False),(True,True),(None,True),(False,True)):
            with self.subTest(applied=applied,partial=partial):
                old = server.Controller(target, allow_writes=True)
                self.session.controller = old
                self.session.writable = True
                self.session._settings = SimpleNamespace(apply=mock.Mock(return_value={
                    "applied": applied, "operation": "project.update", "target": str(target),
                    "partial": partial, "complete": not partial}))
                result = self.session.call("systemx_settings_apply", {"previewId": "lifecycle:fixture", "expectedRevision": "fixture"})
                self.assertFalse(result["snapshot"]["scope"]["writable"])
                self.assertFalse(self.session.writable)
                self.assertIsNot(self.session.controller, old)
                self.assertIsNone(self.session._settings)

    def test_update_binding_failure_discards_old_writable_snapshot_and_services(self):
        target = self.project()
        self.session.controller = server.Controller(target, allow_writes=True)
        self.session.writable = True
        self.session._settings = SimpleNamespace(apply=mock.Mock(return_value={
            "applied": True, "operation": "project.update", "target": str(self.base / "missing"),
            "snapshot": {"scope": {"writable": True}}}))
        result = self.session.call("systemx_settings_apply", {"previewId": "lifecycle:fixture", "expectedRevision": "fixture"})
        self.assertTrue(result["partial"])
        self.assertFalse(result["complete"])
        self.assertFalse(result["snapshot"]["writable"])
        self.assertIsNone(self.session.controller)
        self.assertIsNone(self.session._settings)
        self.assertFalse(self.session.writable)

    def test_uncertain_creation_clears_old_writes_and_requires_explicit_recovery(self):
        existing = self.project()
        self.session.controller = server.Controller(existing, allow_writes=True)
        self.session.writable = True
        self.session._settings = SimpleNamespace(apply=mock.Mock(return_value={
            "applied": None, "partial": True, "complete": False, "operation": "project.create",
            "target": str(self.base / "uncertain-project"), "warnings": ["Inspect partial setup"]}))
        result = self.session.call("systemx_settings_apply", {"previewId": "setup", "expectedRevision": "fixture"})
        self.assertIsNone(result["applied"])
        self.assertTrue(result["partial"])
        self.assertTrue(result["snapshot"]["setupRequired"])
        self.assertFalse(self.session.writable)
        self.assertIsNone(self.session.controller)

    def test_stdio_transport_emits_jsonrpc_only_and_closes_cleanly(self):
        messages = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "systemx_snapshot", "arguments": {}}},
        ]
        result = subprocess.run([sys.executable, "-I", "-B", str(PLUGIN / "server.py"), "mcp", "--stdio", "--state-dir", str(self.base / "child-state")],
                                input="".join(json.dumps(value) + "\n" for value in messages), text=True,
                                capture_output=True, timeout=10, check=True)
        self.assertEqual(result.stderr, "")
        replies = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual([value["id"] for value in replies], [1, 2])
        self.assertTrue(replies[1]["result"]["structuredContent"]["snapshot"]["setupRequired"])
        self.assertFalse((self.base / "child-state").exists())


class ConcurrentStdioTests(unittest.TestCase):
    """Real pipes exercise the production stdio dispatcher, not only Session.call."""
    def setUp(self):
        self.temporary=tempfile.TemporaryDirectory(prefix="systemx-concurrent-stdio-")
        self.base=Path(self.temporary.name)
        self.process=None;self.lines=queue.Queue();self.reader=None

    def tearDown(self):
        for name in ("one","two"):(self.base/("release-"+name)).touch()
        if self.process:
            if self.process.stdin and not self.process.stdin.closed:
                try:self.process.stdin.close()
                except BrokenPipeError:pass
            try:self.process.wait(timeout=6)
            except subprocess.TimeoutExpired:
                self.process.terminate()
                try:self.process.wait(timeout=3)
                except subprocess.TimeoutExpired:self.process.kill();self.process.wait(timeout=3)
            if self.reader:self.reader.join(timeout=1)
            for stream in (self.process.stdout,self.process.stderr):
                if stream:stream.close()
        self.temporary.cleanup()

    def launch(self,workers=8,pending=32,legacy_encoding=None):
        # The fixture introduces a held action in a Session subclass. It adds no
        # product tool or delay hook and still runs production MCP/stdio routing.
        code='''
import sys,time
from pathlib import Path
if sys.argv[5]!='default':sys.stdout.reconfigure(encoding=sys.argv[5])
sys.path.insert(0,sys.argv[1])
import server
base=Path(sys.argv[2])
server.MAX_TOOL_WORKERS=int(sys.argv[3]);server.MAX_TOOL_PENDING=int(sys.argv[4])
OriginalSession=server.Session
class HeldSession(OriginalSession):
 def call(self,name,args):
  if name=='systemx_commands_read' and (self._native_child and args.get('action')=='fixture-hold' or args.get('action')=='fixture-hold-model'):
   with self.lock:
    key=args['payload']['key'];(base/('entered-'+key)).touch()
    deadline=time.monotonic()+5
    while not (base/('release-'+key)).exists():
     if time.monotonic()>deadline:raise ValueError('Fixture release deadline exceeded')
     time.sleep(.005)
    return {'snapshot':self.snapshot(),'held':key}
  return super().call(name,args)
server.Session=HeldSession
server.stdio(HeldSession(base/'state'))
'''
        self.process=subprocess.Popen([sys.executable,"-I","-B","-c",code,str(PLUGIN),str(self.base),str(workers),str(pending),legacy_encoding or "default"],
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding="utf-8",bufsize=1)
        def read_lines():
            for line in self.process.stdout:
                try:self.lines.put(json.loads(line))
                except ValueError:self.lines.put({"invalidFrame":line})
        self.reader=threading.Thread(target=read_lines,daemon=True);self.reader.start()

    def send(self,identifier,method,params=None):
        value={"jsonrpc":"2.0","id":identifier,"method":method}
        if params is not None:value["params"]=params
        self.process.stdin.write(json.dumps(value)+"\n");self.process.stdin.flush()

    def reply(self,identifier=None):
        value=self.lines.get(timeout=5)
        self.assertNotIn("invalidFrame",value)
        if identifier is not None:self.assertEqual(value["id"],identifier,value)
        return value

    def tool(self,identifier,name,args=None):
        self.send(identifier,"tools/call",{"name":name,"arguments":args or {}})

    def panels(self):
        self.send(1,"initialize",{"protocolVersion":"2025-11-25"});self.reply(1)
        identifiers=[]
        for identifier in (2,3):
            self.tool(identifier,"systemx_open_dashboard",{"isolated":True})
            identifiers.append(self.reply(identifier)["result"]["structuredContent"]["controlSessionId"])
        return identifiers

    def wait_entered(self,key):
        deadline=time.monotonic()+5
        while not (self.base/("entered-"+key)).exists() and time.monotonic()<deadline:time.sleep(.005)
        self.assertTrue((self.base/("entered-"+key)).exists(),"Held fixture never entered")

    def test_independent_panels_overlap_over_real_stdio_and_same_panel_stays_fifo(self):
        self.launch();a,b=self.panels()
        self.tool(10,"systemx_commands_read",{"controlSessionId":a,"action":"fixture-hold","payload":{"key":"one"}})
        self.wait_entered("one")
        for identifier in range(12,21):self.tool(identifier,"systemx_snapshot",{"controlSessionId":a})
        self.tool(11,"systemx_snapshot",{"controlSessionId":b})
        reply=self.reply(11)
        self.assertEqual(reply["result"]["structuredContent"]["controlSessionId"],b)
        self.send(30,"ping");self.assertEqual(self.reply(30)["result"],{})
        with self.assertRaises(queue.Empty):self.lines.get(timeout=.05)
        (self.base/"release-one").touch()
        self.assertEqual(self.reply(10)["result"]["structuredContent"]["held"],"one")
        for identifier in range(12,21):
            self.assertEqual(self.reply(identifier)["result"]["structuredContent"]["controlSessionId"],a)
        self.assertFalse((self.base/"state").exists())

    def test_backpressure_rejects_excess_without_starting_it_and_protocol_remains_responsive(self):
        self.launch(workers=1,pending=2);a,b=self.panels()
        self.tool(10,"systemx_commands_read",{"controlSessionId":a,"action":"fixture-hold","payload":{"key":"one"}})
        self.wait_entered("one")
        self.tool(12,"systemx_snapshot",{"controlSessionId":a})
        self.tool(11,"systemx_snapshot",{"controlSessionId":b})
        rejected=self.reply(11)
        self.assertEqual(rejected["error"]["code"],-32000)
        self.assertIn("No action was started",rejected["error"]["message"])
        self.send(13,"ping");self.reply(13)
        (self.base/"release-one").touch();self.reply(10);self.reply(12)

    def test_slow_legacy_model_binding_does_not_block_native_panel_registry(self):
        self.launch();_,b=self.panels()
        self.tool(10,"systemx_commands_read",{"action":"fixture-hold-model","payload":{"key":"one"}})
        self.wait_entered("one")
        self.tool(11,"systemx_snapshot",{"controlSessionId":b})
        self.assertEqual(self.reply(11)["result"]["structuredContent"]["controlSessionId"],b)
        (self.base/"release-one").touch();self.reply(10)

    def test_initialize_is_a_barrier_and_invalid_json_does_not_corrupt_frames(self):
        self.launch()
        self.tool(1,"systemx_snapshot")
        self.send(2,"initialize",{"protocolVersion":"2025-11-25"})
        self.assertEqual(self.reply(1)["error"]["code"],-32002)
        self.assertEqual(self.reply(2)["result"]["protocolVersion"],"2025-11-25")
        self.process.stdin.write('{not-json}\n');self.process.stdin.flush()
        self.assertEqual(self.reply()["error"]["code"],-32700)
        self.tool(3,"systemx_snapshot")
        self.assertTrue(self.reply(3)["result"]["structuredContent"]["snapshot"]["setupRequired"])

    def test_stdio_unicode_frames_do_not_depend_on_an_inherited_shell_encoding(self):
        self.launch(legacy_encoding="ascii")
        identifier="réponse-✓-中文"
        self.send(identifier,"initialize",{"protocolVersion":"2025-11-25"})
        self.assertEqual(self.reply(identifier)["result"]["protocolVersion"],"2025-11-25")
        self.send("π-ping","ping");self.assertEqual(self.reply("π-ping")["result"],{})

    def test_eof_cancels_unstarted_queue_but_does_not_close_an_active_scope_early(self):
        self.launch(workers=1,pending=4);a,_=self.panels()
        self.tool(10,"systemx_commands_read",{"controlSessionId":a,"action":"fixture-hold","payload":{"key":"one"}})
        self.wait_entered("one")
        self.tool(12,"systemx_snapshot",{"controlSessionId":a})
        self.send(13,"ping");self.reply(13)
        self.process.stdin.close()
        cancelled=self.reply(12)
        self.assertIn("before this queued action started",cancelled["error"]["message"])
        self.assertIsNone(self.process.poll())
        (self.base/"release-one").touch()
        self.assertEqual(self.reply(10)["result"]["structuredContent"]["held"],"one")
        self.assertEqual(self.process.wait(timeout=5),0)
        self.assertEqual(self.process.stderr.read(),"")


if __name__ == "__main__":
    unittest.main()
