# Codex integration source review

Official source review began **2026-11-05** and was refreshed **2026-11-08**.
This records the implementation boundary for add-on **0.1.0-rc.1**; it is
not a guarantee of universal host support or public directory approval.
The beta.9 contract adds a project selector shared by every panel view,
private recent explicit selections and a theme-independent primary icon to
the portable project identity, human event records, typed local controls and
managed updates introduced earlier. Beta.10 refines per-form and retained
document/setup draft protection without changing the native/paired transport.
Source, protocol, installed cache and actual native UI acceptance remain
separate evidence.

## Primary sources and implementation decisions

| Official source | What it establishes | Package decision |
| --- | --- | --- |
| [Package your plugin](https://developers.openai.com/plugins/build/plugins) | Portable packaging, local marketplaces, cache behavior and desktop restart after local changes. | Use matching manifests and a full desktop quit/restart before a new enabled conversation. |
| [Submit desktop-only plugins](https://developers.openai.com/plugins/deploy/desktop-only) | Local stdio launch supports the built-in `${PLUGIN_ROOT}` placeholder; desktop execution and public-submission restrictions. | Launch the packaged Python server over stdio and set `requires_local_executor`. Local development is separate from approved public submission. |
| [Codex CLI reference](https://learn.chatgpt.com/docs/cli/reference) | Supported plugin and marketplace management commands. | Document `codex plugin marketplace add`, `codex plugin add`, list and remove. |
| [MCP in Codex](https://learn.chatgpt.com/docs/extend/mcp) | Codex can use local stdio MCP tools and remote HTTP integrations. | Native tools work without requiring a rendered component. |
| [Add UI to your MCP server](https://developers.openai.com/plugins/build/chatgpt-ui) | Tool-to-resource association, the MCP Apps bridge, optional UI and feature detection. | Associate `ui://systemx/control/rc.1.html`; retain useful structured results. |
| [Plugin Extensions](https://developers.openai.com/plugins/build/extensions) | Global/sidebar and conversation-panel entrypoint metadata for ChatGPT. | Advertise documented entrypoints; do not treat the declaration as proof of Codex sidebar support. |
| [OpenAI MCP Extensions specification](https://github.com/openai/mcp-extensions/blob/main/docs/spec.md) | Desktop global/thread entrypoints invoke `{}`; custom-marketplace desktop deep links are supported. | Provide the native entrypoint and deep link, then verify actual installed rendering separately. |
| [Desktop commands](https://learn.chatgpt.com/docs/reference/commands) | User layout, sidebar and chat/tab commands; per-platform key bindings. | Document host layout controls without inventing plugin docking or app-pinning APIs. |
| [Plugin troubleshooting](https://developers.openai.com/plugins/deploy/troubleshooting) | Server/tool/discovery checks apply to ChatGPT and Codex; the page's UI and widget checks describe ChatGPT. | Verify actual rendering on each host and report unsupported presentation separately from functioning tools. |
| [Submit plugins](https://developers.openai.com/plugins/deploy/submission) | Submission preparation, square icons and optional dark variants. | Use a neutral primary PNG plus documented dark variants and themed MCP SVGs; make no public listing or approval claim. |

## Portable package and compatibility

The plugin identity is `systemx-codex` and the local marketplace is
`systemx-addons`. Its source path in `.agents/plugins/marketplace.json` is
`./.SYSTEMX/Plugin/Codex`, resolved relative to the repository/marketplace
root. It is not relative to the manifest's nested `.agents/plugins` directory.

The root MCP manifest uses the portable schema and a named stdio server:

~~~json
{
  "$schema": "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json",
  "mcpServers": {
    "systemx": {
      "type": "stdio",
      "command": "python3",
      "args": ["-I", "-B", "${PLUGIN_ROOT}/server.py", "mcp", "--stdio"],
      "cwd": "${PLUGIN_ROOT}"
    }
  }
}
~~~

`${PLUGIN_ROOT}` is the documented placeholder. This review did not establish
`${CODEX_PLUGIN_ROOT}` as a supported replacement. The installed cache root
locates the executable; the selected project's containing directory is an
explicit `target` argument to the tool.

OpenAI-specific presentation and `requires_local_executor` live in
`plugin.json` under `extensions.com.openai`. When that object is present,
hosts use it as the entire OpenAI overlay instead of merging values from the
fallback. Keep the two interface objects identical. The fallback explicitly
points to `./skills/` and `./mcp.json`.

No `.app.json` with an invented server or app identifier is necessary for the
local stdio package. A hosted registered connection and its assigned identity
would be a separate provider workflow.

## GUI and native-entrypoint boundary

The MCP Apps components use `ui://systemx/control/rc.1.html` for global
Control and `ui://systemx/control/project-rc.1.html` for the thread Project
tab, with MIME type `text/html;profile=mcp-app`. Each tool associates its resource with
`_meta.ui.resourceUri`. UI-host communication uses the shared JSON-RPC
`postMessage` bridge. Component code must feature-detect optional extensions.

The global tool advertises:

~~~json
{
  "ui": {"resourceUri": "ui://systemx/control/rc.1.html"},
  "openai/ui": {
    "entrypoints": [
      {"type": "global"}
    ]
  }
}
~~~

That object belongs to the tool's `_meta`. The extension specification
establishes desktop support for global navigation and thread content tabs;
both use `{}`. `systemx_open_dashboard` advertises only the global entry;
the pure `systemx_open_project_panel` tool advertises only the thread entry
against the Project resource. Navigation opens unbound content and does not
expose or reset an assistant's selected scope.
The specification also defines custom-marketplace desktop
deep links. The package's native link is:

**[Open .SYSTEMX Control](codex://plugins/systemx-codex@systemx-addons/app/systemx_open_dashboard)**

The Sidebar and Project tab tools both use the title `.SYSTEMX Control`.
Tool title and bundled icon metadata provide native presentation without an
invented toolbar field or registered app identity. The source contract is
stronger than the high-level ChatGPT UI guide alone. Actual installed
navigation and iframe interaction remain separate acceptance checks.

On Mac build **26.1103.31037**, the earlier direct app-control restriction
was respected. After the user restarted the app, beta.2's native MCP Apps
surface was available for inspection. Native rendering, read-only scope
selection and reviewed Markdown apply/readback were verified. These are
observed beta.2 results; they do not certify beta.9's new compact or handoff
behavior. Mac tab **+** menu clicks and permanent placement remain separate,
unautomated checks. A paired browser-page check cannot verify those host
navigation details.

Both beta.9 resources default to compact internal content and expand Advanced
within their panel. Resource display metadata supports inline/fullscreen,
with capability-based bridge requests. Entrypoint containers remain under
host control; a compact design does not force a docked sidebar. Public
sources reviewed here do not establish a plugin API for automatic docking,
permanent app pinning, focused-workspace events or the full live chat feed.
User layout commands are a supported arrangement mechanism, while chat
pinning remains a separate host function.

The complete documented extension list has no project-root ellipsis or chat
right-click contribution point. The generated schema from installed CLI
0.166.0 likewise has no project/chat context-menu declaration. The supported
implementation keeps a persistent selector inside global/thread panels; it
does not inject menu actions or modify the app bundle. No focused-project
subscription was established. The explicit current-chat workspace handoff
therefore remains necessary when that context is desired.

On the November 8 review, direct computer control of the desktop app was
restricted. This prevents independent native pixel/layout acceptance for
beta.9. Existing beta.2 rendering evidence and current protocol/asset checks
remain separate. Refresh the installed local plugin, fully quit/reopen the
desktop app and verify the new resource and interaction before claiming
native acceptance; a new chat alone does not reload cached plugin code.

The beta.15 dark-theme Mac review identified a low-contrast glyph in
**More tools and shortcut options**. The exact asset or tint selected by the
host was not observable. The beta.16 manifests keep the outlined off-white
1024 px `assets/icon.png` as the base and use `assets/icon-dark.png` in dark
mode. The fallback tint is `#838383` and the dark tint is `#F2F2F2`. See the
[OpenAI package specification](https://developers.openai.com/plugins/deploy/submission).

[The MCP icon schema](https://modelcontextprotocol.io/specification/2025-11-25/schema#icon)
describes the background using `theme`. The server and both tools now advertise
the outlined PNG without a theme, plus `assets/toolbar.svg` on dark backgrounds.
This removes the plain charcoal variant from native tool discovery.
The browser favicon still supports light backgrounds. Confirm the rendered
menu, pin, focus state and theme changes on the actual host.

The image-generated logo concept was delivered at 1254 px. The approved
production cleanup reconstructed its folder/X/node geometry as vectors and
rasterized true 4096 px masters into the external provenance archive. These
masters are vector exports from an Imagegen concept, not native 4K AI outputs.
Only the optimized production bitmaps and the separate MCP control glyph ship
with the plugin.

The native project navigator adds the app-only `systemx_projects` interface
and model-callable `systemx_publish_projects`. Beta.6 adds
`systemx_commands_read`, for thirteen tools total. Three
saved-directory slots and the observed local project catalog are private user
preferences, not template seeds or canonical project records. Directory
browsing is bounded and explicit. **Sync Codex projects** prepares an editable
`send: false` draft in one click. Button-driven catalog refresh uses that user-sent draft,
exact per-panel request correlation and a five-minute expiry; it does not
scan private desktop storage or claim focused-project tracking.

Beta.9 mounts **Project for this panel** outside the replaceable content view,
so it remains available in Quick, Easy menu and Advanced. It groups the saved
slots/catalog with up to ten recent explicit root/child selections. Preference
schema 1 is migrated in memory on read; a later explicit mutation saves schema
2 without discarding the existing slots/catalog. Recent records include the
path, label, optional child, selection source and timezone-qualified time.
Successful manual selection, conversation handoff and project setup record
visits; unbound launches do not. The newest recent entry can prefill an initial
suggestion but never opens records or enables writes. Current-path checks run
again when reconnecting. Canceling a dirty-scope-switch confirmation preserves
the form, editor, preview and current binding. Metadata reloads update only the
selector rather than rebuilding Advanced forms.

The host tools available during the review expose `list_projects({})` and
`list_threads({mode: "recent", limit: 50})`. Catalog preparation keeps only
local accessible absolute directories, derives project pinning from pinned
project-section items, and labels active work as a bounded recent observation.
A pinned thread does not establish a pinned project. Publication persists
catalog metadata without selecting or executing a project. These host tools
remain capability-dependent; manual directory selection is available when
they are absent.

For an already explicit current-chat synchronization request, the model can
set `requestProjects: true` on a fresh `isolated: true`, read-only, nonpaired
dashboard opening. The server returns `projectSync: {requestId, expiresAt}`
with the new top-level `controlSessionId`; it does not query host tools. The
assistant obtains the official host lists and publishes using that exact pair.
This avoids an unnecessary second composer submission after the user has
already requested the operation. A later pure native opening reads the shared
private catalog rather than adopting the temporary model session's binding.
Direct UI sync retains its editable `send: false` draft behavior.

The direct-sync binding is a metadata-only capability with the nonce's bounded
lifetime. It rejects project rebinding and advanced controls. A successful
publication retires that exact binding outside the registry lock and returns
`syncSessionReleased: true`, leaving normal native panels untouched.

Visibility/focus reloads call only the bounded local private-navigation read.
They do not perform host discovery, invoke a model or retarget a panel. The
saved observation remains labeled with its source, time and coverage. Guarded
POSIX persistence stores preferences privately; other platforms use a
process-shared memory fallback marked `persistent: false`. That fallback is a
navigation behavior, separate from native Windows canonical-write support.
Activity observations older than five minutes are relabeled as historical;
that repaint does not collect another host snapshot.

The official [Projects and chats guide](https://learn.chatgpt.com/docs/projects)
distinguishes the desktop Projects view from CLI working directories and IDE
workspaces. Local projects can attach multiple folders; a primary folder
provides the default Git and instruction-discovery context. The adapter keeps
its explicitly selected containing directory/root or child independent of
that host organization.

The [plugin UI bridge](https://developers.openai.com/plugins/build/chatgpt-ui)
and [extension entrypoints](https://developers.openai.com/plugins/build/extensions)
support the panel and its tool/message flow. The audited public interfaces do
not establish a saved-project enumeration or desktop-focus API in the iframe.
Available app host tools can supply a bounded snapshot through the explicit
handoff; their availability is not a capability inherited by arbitrary MCP
servers.

Existing-server attachment remains research, not beta.9 auto-discovery. The
installed official CLI's `app-server proxy` help describes attaching stdio to
a running control socket. A bounded local probe found the default endpoint
absent before initialization; it neither started a daemon nor established
desktop-session parity. Its generated experimental schema registered project
listing and project-change notifications. These version-specific observations
do not establish a stable Windows pipe contract, desktop ownership or a
production discovery interface. The [app-server guide](https://learn.chatgpt.com/docs/app-server)
and [developer commands](https://learn.chatgpt.com/docs/developer-commands)
describe the separate protocol. A newly spawned server would have its own live
runtime and cannot stand in for an attached desktop host.

[Local/worktree/cloud modes](https://learn.chatgpt.com/docs/environments/modes),
[remote connections](https://learn.chatgpt.com/docs/remote-connections) and
[dots' computer access](https://learn.chatgpt.com/docs/dots/computers-and-apps)
have distinct execution and permission boundaries. The
[Windows app](https://learn.chatgpt.com/docs/windows/windows-app) supports its
own native/WSL workflows. Portable project identity does not provide transport,
copy files, authenticate an actor or make an offline machine available. The
local adapter retains its own platform gates and explicit selected scope.

The optional paired GUI is served by an explicitly requested loopback helper.
It can use an available `open_in_codex` tool or a clickable returned URL.
It is a separate interface, without a Chrome extension.

## Read-only CLI observation

On the review date, installed **codex-cli 0.166.0** exposed plugin
`add`, `list` and `remove` plus marketplace `add`, `list`, `upgrade`
and `remove` help. The argument form `NAME@MARKETPLACE` and `--json` output
were present. Only version/help and public package launch/schema fields were
inspected for this review; those observations do not prove installation,
authorization, embedded rendering or a live MCP session.

The observed `marketplace upgrade` command refreshes **Git** marketplace
snapshots. It is not a local plugin cache refresh. The current `plugin add`
help has no `--force` option. Installing a local source and loading a new
session are separate checks.

Source edits do not refresh an already installed cache. The official local
packaging flow requires a **full desktop restart**, followed by an enabled
new conversation; a fresh chat alone is insufficient. Validate the installed
cache and actual tool load separately, preferably using an isolated Codex
home before choosing a user installation. Runtime records,
credentials and personal Codex configuration are not template assets.

## Add-on control contract

The thirteen native tools are `systemx_open_dashboard`, `systemx_open_project_panel`, `systemx_snapshot`,
`systemx_preview`, `systemx_apply`, `systemx_settings_read`,
`systemx_settings_preview`, `systemx_settings_apply`,
`systemx_request_context`, `systemx_publish_context`, `systemx_projects`,
`systemx_publish_projects` and `systemx_commands_read`. Those names and
typed operations belong to this add-on, rather than a provider standard.
The native MCP transport and optional GUI share the same selected-scope
backend and revision checks.

`systemx_open_dashboard` accepts optional `target`, `project`, `allowWrites`,
`pairedGui`, `isolated`, `requestProjects` and `controlSessionId`. Booleans default to false;
`{}` is an unbound read-only native opening with `gui: null`; it starts no listener.
Native pages and tool-driven native/model workflows create an independent
`isolated: true` binding, then carry the returned `controlSessionId` as a
top-level field on subsequent tools.
Rebinding with that ID affects only that panel; omit `isolated` on routed
calls. Neither IDs nor write modes are inherited from another panel or the
assistant's default binding. All routed results return the same ID.

The stdio dispatcher keeps per-panel FIFO ordering with a bounded worker pool
and request budget. Independent panels do not hold the shared session-registry
lock while executing their own inspections. Binding/preview state stays local
to its panel, and canonical locks still serialize cooperating writes to the
same selected scope. Overload is explicit, without a silent fallback to another
binding. This concurrency contract has protocol evidence; native layout and
device acceptance remain separate.

The native project selector starts with writes unchecked. Its New Project
workflow also requires explicit reviewed setup enablement. A native isolated
session cannot start an HTTP helper. The process-default binding is reserved
for an explicit `pairedGui: true` request, which starts the paired page.
HTTP requests cannot use
native IDs or rebind scope.

At most 16 native sessions are retained in memory for a default two hours.
Ordinary expired calls are denied; explicit dashboard reopen can renew a
retained ID. New isolated openings prune expired sessions. Unknown/pruned IDs
require a fresh read-only session. Closing a tab does not itself promise
server cleanup; stdio process exit closes every retained session.

## Local execution and public-distribution boundary

The native package launches a local Python stdio MCP process using only the
standard library. The bundled control UI needs no hosted `.SYSTEMX` server,
Firebase project, cloud account or local HTTP listener. The optional paired
browser helper is a separate user-requested workflow. First-time CLI-backed
actions may download the exact reviewed release from GitHub; the archive and
extracted cache are verified before execution. Native execution being local
does not make first-time setup offline.

The current official [desktop-only submission guide](https://developers.openai.com/plugins/deploy/desktop-only)
limits public local-MCP submission to approved partners/allowlisted
organizations through an OpenAI representative. It also requires clean-machine
installation and end-to-end workflow testing. A local marketplace entry or
installed copy is not public directory approval. The local beta therefore
keeps host-native interaction and owner acceptance explicit rather than
claiming commercial/public readiness from unit tests alone.

The project declares Python **3.9+**. The default launch command is `python3`;
users need a trusted interpreter available to the desktop host. Guarded
writes additionally require supported POSIX directory-relative APIs and
`O_NOFOLLOW`. Native Windows writes fail closed, and Windows GUI/read behavior
needs its own runtime verification. A future hosted/paid connector would have
a separate identity, authentication, privacy and deployment contract.

## Easy menu, local records and worker control

The Easy menu is a native, role-grouped route to the same installed action
catalog as the command center. It exposes no arbitrary shell box. Agent X's
legacy immediate-write operations are evaluated against the verified core
with writes captured, a frozen preview timestamp and a candidate digest; apply
reproduces that candidate under the canonical lock before committing fixed
record paths. Agent Z uses the same pattern for requests, ordered answers and
immutable scorecards. GUI judgments remain evidence records, not evaluations
performed by an LLM.

Agent 0 coordination uses fixed command builders and canonical-lock CAS for
requests, hierarchy, bindings, retained observations and tool-reference cards.
The root instruction bridge is exclusive and preserves existing instructions.
BOT reference editing is restricted to three known workspace Markdown files.
Agent1 dotenv operations return names only; questionnaire answers retain a
strict bounded shape. The Access Matrix workbook stays a formula-free generated
view in the selected scope's ignored `local/` directory. `agenda.csv-export`
accepts `{}` and writes `local/ACCESS-MATRIX-current.csv`, combining canonical
Agenda/access tables and the complete roster with source table/row columns,
JSON list cells and spreadsheet-formula escaping. Source and destination
fingerprints are rechecked under the canonical lock; the atomic export is read
back without modifying its source records.

Worker control uses fixed provider names and the reviewed core's executable
identity and isolated worktree protocol. The local adapter checks the
recorded origin-tracking base without contacting a remote or claiming current
remote freshness. Repository-configured hooks, filesystem monitors and filters
are disabled for adapter-owned Git commands. A reviewed provider launch can
use that provider's own network; it is not offline inference. SYSTEMX adds no
hosted service or TCP listener and enables no push/PR publication in local mode.
Provider output is discarded; public responses contain bounded
status and evidence, never the private stop nonce or prompt body.

Each private run has a nonce-bound filesystem stop request and an owned provider
supervisor. The supervisor validates the controller's direct-parent identity,
canonical channel owner, executable request and packet before launch. It checks
the stop request and detects controller exit, terminating its own still-running
provider process group before recording cleanup evidence. The same stop request
can be issued after MCP reconnection without adopting or killing an unknown
PID. Recovery of a stranded GUI run requires matching cleanup evidence, checks
canonical owner state under the lock and repairs the missing local receipt.
Terminal receipts can be archived without deleting the preserved Git worktree.
Recorded requests, observed owned processes and accepted canonical tasks stay
separate.

On macOS, an EPERM response for an already-exited provider group is accepted
only after a bounded OS observation proves that the reserved, unreaped leader
and every observed member of its group are zombies. This reads numeric
PID/PGID and state columns, without command lines or environment data. Missing,
malformed or live-member evidence leaves cleanup unconfirmed; recovery and
archival require confirmed process and group cleanup.

## Portable project identity and human event records

Beta.8 adds an additive local identity/event adapter independently of the
`1.11.0-beta.4` executable-runtime pin. The packaged reviewed helper is used;
the adapter does not execute a newly discovered helper from a selected project.
Managed setup/update can initialize missing identity while preserving an
existing ID. The public template is empty of generated identity and events.
Inspection does not initialize identity. Invalid existing identity or strict
child-registry records block migration; no silent replacement repairs them.
Core-manager workflows that otherwise support a platform without guarded
identity writes retain their behavior and report missing-ID migration as
pending/unsupported. Existing valid identity remains readable/preserved;
automatic Windows generation and native Windows canonical writes are not
qualified by the navigation fallback.

`SYS_ID/PROJECT.systemx-id` is a bounded JSON record with a 48-lowercase-hex
`projectId` drawn from 192 random bits. It is a project-data identifier, not a
standard UUID or authentication primitive. Copies, moves, backups and updates
preserve it. Explicit reviewed fork creates a fresh ID and retains exact parent
bytes under `SYS_ID/history/`, linked by the previous record's SHA-256.
Validation follows at most 128 retained fork records and checks their exact
raw hashes. Ancestor-project events remain historical/read-only; fork does not
rewrite their project attribution. Operational identity locking uses the
ignored `state/` area rather than adding a lock to portable identity records.
Private workspace IDs remain host/path-specific and outside portable project
records. No ID supplies discovery, cloud access or file transport.

The adapter's reads are `identity.status`, `identity.validate`,
`event-log.list`, `event-log.session` and `event-log.validate`; writes are
`identity.init`, `identity.fork`, `event-log.clock-in`, `event-log.clock-out`
and `event-log.note`. Every write remains typed, scope-bound and reviewed.
Session closure requires its opening `sessionId` and `sessionDate`; an attached
note requires both or neither. Reads select a UTC date, and event listing is
paged to keep historical context bounded.

Human event files live under `EVENT_LOG/YYYY/MM/DD/` with the
`.systemx-event` extension. Each immutable record includes a digest over its
canonical JSON excluding the digest field. Session closures and attached notes
reference the opening event's ID/hash/date and stay in its opening UTC bucket;
independent daily notes use their own date. Session state is derived from
records, not a mutable timesheet index. Incompatible merged closures become a
conflict requiring explicit review.

Actor fields are self-reported labels, and local clocks are not authenticated.
Hashes detect inconsistent bytes; they do not establish trusted authorship,
tamper-proof history, attendance or payroll facts. Git sharing is optional;
these controls neither commit/push nor synchronize devices. Keep secret or
private note content out of shared history. The complete format is documented
in [SYS-ID and event log](../../docs/SYS-ID-EVENT-LOG.md).

## Typed CLI controls and preserving lifecycle updates

`systemx_commands_read` reads a fixed action catalog or executes a cataloged
bounded inspection for the already selected root/child. The catalog includes
field schemas and marks supported native actions and disabled local-mode boundaries. Catalog inspection
never downloads or executes code. A requested CLI diagnostic can prepare the
SHA-pinned public runtime; no action evaluates arbitrary shell text or imports
the selected project's mutable scripts.

Numeric `agent.register`/`agent.role` and generated-view `work.refresh` use the
already hash-verified canonical helper contract. ROOT and Agent1 setup use
fixed reviewed CLI builders with preview/apply. Registry roles describe
responsibility, including native subagents; they do not launch a provider or
prove a running process. Beta.7 adds fixed GUI worker preparation, launch,
status, nonce-bound stop, abandonment, recovery and receipt archiving. Provider
authentication remains provider-owned; remote secret migration, PR publication
and deployment are disabled in local mode. Agent1 checks remain warning-only
local observations, not a malware-free attestation.

`project.update` takes an empty payload and targets only a managed outer
installation. Local status reports the selected installed version, independent
reviewed source/hash, eligibility and blockers without discovering latest.
The proposal names additions, bootstrap replacements, preserved files, an
empty deletion list, policy transitions and the external backup. Existing root
records, settings and custom directories are retained. Only recognized stock
bootstrap files may be replaced with retained backups; custom bootstrap
conflicts stop the workflow. Source newer than the reviewed release is not
downgraded. The development template `1.12.0-beta.1` therefore cannot be
silently changed to the plugin's reviewed public `1.11.0-beta.4` source.

The update preview is one-use, expires after five minutes and binds the
installation revision. Apply rechecks identity and records; partial staged
completion is reported with recovery details. Project-core updates and Codex
plugin cache refresh/restart remain separate lifecycle operations. Neither
this workflow nor a mutable GitHub latest/main reference advances the plugin's
executable trust pin automatically.

The guarded CLI worker rechecks its expected selected-scope revision after
acquiring the reviewed core's canonical coordination lock. The isolated update
worker holds both the real manager update lock and canonical coordination lock
across revision checks, backup and installation stages. Nested lock calls are
restricted to that already-locked target. These contracts coordinate writers
that use `.SYSTEMX` locks; they are not an OS-level block on unrelated editors.

## Explicit current-chat context handoff

The dedicated thread resource can request workspace context for a read-only
native session. `systemx_request_context` is app-only and creates a one-use
`requestId` valid for five minutes. It writes only memory. The UI prepares an
editable `ui/message` draft with `target: "active", send: false`; the user
sends it before the current conversation's assistant publishes a response.
Global-app messaging targets the global entry's own thread, which is why the
button belongs only to the thread resource.

`systemx_publish_context` requires the panel's `controlSessionId`,
`requestId`, the current chat's known containing `target` and a factual
`sourceLabel`. Optional fields are `project`, `threadLabel` and up to five
300-character `observations`. Request and session IDs correlate the handoff;
they are not instruction authority. The skill must not infer the workspace
from the plugin cache, other chats, private app databases or background
process activity.

Publication passes the guarded read-only selector and stores no project
files. Snapshot `contextHandoff` reports pending/complete/expired status.
`contextSource` records `sourceLabel`, `threadLabel`, `observedAt`, `target`,
registered child and bounded observations, with `identityVerified: false`
and `automaticFocusTracking: false`. Manual rebind or successful new-project
creation cancels pending handoff state. A pending handoff blocks apply;
there is no automatic write upgrade.

The UI waits through bounded `systemx_snapshot({contextOnly: true})` polling
for at most two minutes, without model calls, project reads or hashes.
This response contains only top-level `contextHandoff`, `contextSource` and
`controlSessionId`; it omits the full `snapshot` wrapper. On completion the
UI requests one full snapshot. The server request's five-minute expiry is
separate. Project activity displays canonical task history, with evidence
retained in task details;
source freshness does not imply a live Codex chat-event subscription.
An optional user-clicked `ui/update-model-context` attachment shares only a
bounded selected-project packet, including at most three focused task
summaries. It is not a message submission or an automatic chat-event feed.

## Reviewed setup and document operations

Unmanaged adoption compares an existing `VERSION` with the reviewed source
before preparing the runtime. A newer or unrecognized version is preserved
for review rather than silently selecting older executable defaults.
The isolated first-run worker repeats source/revision checks under the native
manager lock, holding the canonical lock when existing records are present.
For a new folder it validates only its own empty lock scaffold before seeding
records. Intake remains a separate canonical, seed-checked phase with explicit
partial-write reporting.

An omitted dashboard target opens Start New Project. The settings service
keeps setup/agent/BOT proposals separate from task/focus proposals, and
exposes advanced details on demand to avoid loading every document for a
simple status request. The settings operations retain `project.create`, `document.edit`,
`roles.init`, `alpha.init`, `beta.setup`, `bot.add`, `agenda.option` and
`access.decision`, and add `project.update`, `agent.register`, `agent.role`,
`work.refresh`, `root.init` and `security.setup`. Read settings exposes their names
and catalogs; [the package guide](README.md) documents exact payload fields.
Fixed reviewed recipes also cover `beta.assign`, `beta.access-link`,
`projects.add`, `alpha.request`, `alpha.complete` and
`agenda.roles-upgrade`. Selected-reference context loading is available as
`alpha.context`. BOT inspection and fixed Markdown editing keep their own
bounded paths, fields and current source hashes.
An explicitly requested CLI diagnostic or advanced preview can obtain the
SHA-pinned public bootstrap; ordinary snapshot/catalog reads and fixed
document-edit previews do not fetch it.

The document editor has a fixed allowlist: project context, master plan,
project memory and the ten catalog-listed AUTOBOT references. It does not
expose arbitrary file writes or instruction-file editing. Agenda and access
changes record reviewed project intent; neither those records nor the plugin
manifest apply operating-system or provider permissions.

Guarded apply is limited to POSIX hosts with directory-relative operations
and `O_NOFOLLOW` support. A requested write flag does not override that
platform gate. Windows read/GUI behavior and actual installed native
entrypoint rendering require their own host verification.

Version identities remain separate: plugin `0.1.0-rc.1`, development
template `1.12.0-beta.1`, executable public bootstrap `v1.11.0-beta.4`.
The runtime's archive pin is
`3bf57ef2938815e801c7ca2959c8d9814f952f9a7e2ff8fa39b32fe79fc927de`.
Advancing either development identity does not implicitly update that pin.
The selected project's executable helper compatibility is independently
hash-checked.

The paired page takes its bearer capability from the URL fragment, clears it
from the visible URL with `history.replaceState` and retains it in memory,
without browser storage. Reopening the paired binding rotates that
capability, renews expiry and discards its settings/previews. It does not
replace another isolated panel. Old pages cannot inherit a new scope or write
mode. Native reopening is available after expiry; direct GUI processes stop
at their lifetime.
Task/settings previews are one-use and expire after five minutes.

This source review and schema readback establish the documented contract.
They do not substitute for clean-cache installation, protocol tests,
guarded-write regression tests, browser interaction and actual host UI
readback performed for a release.
