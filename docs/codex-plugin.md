# .SYSTEMX Codex plugin

See [the Slack-first BOT Chat design](codex-bot-chat.md) for the SDK,
connection and review flow planned for the native panel.

The first host addon is an installable **Codex plugin** at
[.SYSTEMX/Plugin/Codex](../.SYSTEMX/Plugin/Codex/README.md). Its component
version is `0.1.0-rc.1`. The containing template source is an unreleased
`1.12.0-beta.1` development preview. CLI-backed controls use the separately
reviewed public `1.11.0-beta.4` runtime, pinned by archive SHA-256.

The package includes a native plugin manifest, a repository marketplace entry,
bundled workflow instructions, thirteen local stdio MCP tools, and separate native
global and thread control entrypoints. Both interfaces start with compact
controls and expose advanced controls inside the current pane. An optional
paired loopback GUI supports an explicitly requested browser workflow. The
project records remain ordinary selected-scope `.SYSTEMX` data.

The native workflow is local: Codex launches the packaged Python stdio MCP
process and renders the bundled control interface. There is no required
hosted `.SYSTEMX` service, Firebase project, cloud account, API key or
loopback browser listener. A first explicitly requested CLI-backed operation
may fetch the pinned core from GitHub; the cache is verified before reuse.
Local execution does not imply that first-time installation is offline.
The optional paired browser page remains an explicit separate choice.

Setup preserves an existing unmanaged folder and refuses adoption if its
`VERSION` is newer than the reviewed runtime or cannot be interpreted. This
check runs before preparing the GitHub runtime, so adopting a newer source
checkout cannot silently select older defaults.
The final first-run check runs under the native installation lock; intake
then uses its own seed-checked canonical lock. Partial results retain the
installation receipt and confirmed changed paths for recovery.

## Keyboard and review controls

Use **Sections** in a narrow panel. Escape closes the list and returns to
**Sections**. Use **Select project** to stage a folder and check its full
path before **Open read-only**. Correct any message next to a field before
continuing. Steps in **Start New Project** focus the first field of the new
step. The preview begins at its heading. Tab through the change details,
then use **Back to edit** or Escape to return without applying the change.
If the source changed, check your draft against the latest source before
preparing another preview.

## Find a control in rc.1

Open **.SYSTEMX Control** in the Sidebar or a Project tab. Each panel has
its own selection. **Refresh** reads the current section again. If a read
cannot confirm the selected project, editing stays off. Choose **Retry
verification** or reconnect through **Project access**.

- **Select project** opens the same picker from the header and Easy menu.
  **Last used** is a suggestion. **Check this folder** inspects it without
  opening it. Check the parent folder and full path under **Ready to open**
  before choosing **Open read-only**. **Open now** identifies the active folder.
- Search **Easy menu** for Codex, Copilot, Gemini, Muse or Grok to find
  **Provider accounts**. Try **permissions**, **backup**, **Markdown** or
  **set up** to jump to other sections. Search works locally before you
  select a project. Project-specific actions appear after selection.
- **Project access** selects a registered subproject or allows reviewed
  changes in this panel. Opening a section or searching never grants access.

## Install from a reviewed checkout

Use an installed Codex CLI that supports `codex plugin` and a trusted Python
3.9+ interpreter. From the containing repository directory:

```bash
codex plugin marketplace add . --json
codex plugin add systemx-codex@systemx-addons --json
codex plugin list --marketplace systemx-addons --json
```

The repository marketplace file is
[.agents/plugins/marketplace.json](../.agents/plugins/marketplace.json). Its
local source points to `./.SYSTEMX/Plugin/Codex` from the marketplace root.
Codex installs a cached copy; it does not run the package directly from an
arbitrarily selected project's folder. After installation or a local source
refresh, fully quit and relaunch the desktop app running Codex, then start a
new chat. The [official packaging guide](https://developers.openai.com/plugins/build/plugins)
requires a desktop restart for local package changes to load. Opening another
chat alone does not perform that refresh.

On systems whose Python executable is not named `python3`, review the package's
stdio command and use the installed trusted interpreter. Installation does not
install Python, authenticate a model, open a project, or authorize writes.
The package's [README](../.SYSTEMX/Plugin/Codex/README.md) records the actual
tested installation and host boundaries.

## Open the native controls

The package declares a dedicated tool for each native entrypoint, with a
readable title and a monochrome navigation icon. The
[official MCP extensions specification](https://github.com/openai/mcp-extensions/blob/main/docs/spec.md#mcp-app-entrypoints)
documents both entrypoints on Desktop, and the
[official interface patterns](https://github.com/openai/mcp-extensions/blob/main/docs/patterns.md#entrypoint-declaration)
recommend separate tools.

The `composerIcon` and `logo` fields use the outlined off-white `assets/icon.png`.
The `composerIconDark` and `logoDark` fields use `assets/icon-dark.png`. Both
native tools advertise the outlined PNG as their default, plus an off-white
20 px SVG for dark backgrounds. The charcoal PNG is a browser favicon.
See the [OpenAI submission guide](https://developers.openai.com/plugins/deploy/submission).
Inspect the actual **.SYSTEMX Control** row in the chat tab menu before
accepting visibility. Codex controls tint, focus order and pin placement.

The official package format permits assets up to 5 MiB; this template's
portable inventory limits every file to 2 MiB. The 1254 px Imagegen logo
concept was reconstructed as vectors and rasterized to true 4096 px masters
for the external provenance archive. Those masters are not native 4K AI
outputs; only optimized production PNGs ship here.

| Native entry | Tool | Purpose |
| --- | --- | --- |
| `.SYSTEMX Control` (Sidebar) | `systemx_open_dashboard` | Global navigation and explicitly selected project controls |
| `.SYSTEMX Control` (Project tab) | `systemx_open_project_panel` | A project control content tab associated with one chat |

The installed package's global entry can also be addressed with this desktop
deep link:

```text
codex://plugins/systemx-codex@systemx-addons/app/systemx_open_dashboard
```

Both entrypoints accept `{}` and open unselected, read-only controls without
an HTTP listener. Empty launcher calls preserve existing bindings; the thread
launcher is a pure entrypoint. The thread tool advertises the native content-tab contract;
the exact top **+** menu label and placement require host readback. Select the
containing directory and the outer root or exact registered child before
inspecting project records, or complete the explicit chat-context handoff
below. A write-enabled selection remains a separate choice.

The beta.2 native MCP Apps panel, read-only project selection, and a reviewed
Markdown apply were verified through the native MCP Apps surface after a full
desktop restart. That evidence does not establish beta.9's new thread-tab
discovery or context workflow. Native Codex navigation chrome and top **+**
menu placement remain separate observations. The package's verification notes
identify the tested component and actual host surface.

## Compact controls and host layout

Compact mode shows the selected project, context source/freshness, task focus,
and bounded activity derived from canonical project records. **Advanced controls**
expands controls inside the current pane; it does not open another browser or
automatically move the app to a different part of the desktop window.

The resources and app bridge advertise `inline` and `fullscreen`. The host
chooses the actual display mode; the official contract uses fullscreen for
entrypoints even when the app prefers inline presentation for model-invoked
controls. The compact interface stays responsive within the space the host
provides. [Display-mode contract](https://github.com/openai/mcp-extensions/blob/main/docs/spec.md#display-modes).

Use the desktop's own layout controls for placement and viewing:

| Host action | macOS shortcut |
| --- | --- |
| Cycle full, split, or hidden-tab layouts | `⌘⇧B` |
| Enter or exit full view | `⌘⇧F` |
| Toggle the Codex bottom panel | `⌘J` |
| Toggle the sidebar | `⌘B` |
| Pin or unpin a chat | `⌘⌥P` |

These are [documented desktop commands](https://learn.chatgpt.com/docs/app/commands).
The chat pin command applies to a chat. No documented plugin API was found for
pinning an MCP App to the left, right, or bottom; the addon does not claim to
control those host positions.

## Select the project in Codex

Ask the installed plugin to open the selected project's controls, or invoke its
bundled workflow:

```text
Use .SYSTEMX Control for this project's containing directory.
Select the outer .SYSTEMX scope explicitly, read the current objective,
tasks, agent records and settings, and show the supported control interface.
Start read-only. Preserve existing records and do not start another provider.
Create an isolated binding and retain its controlSessionId for every later call.
```

For a named child, state its exact registered name rather than supplying an
arbitrary child path. Root and child task IDs, memory, Agenda choices and
access decisions remain separate.

The native MCP tool `systemx_open_dashboard` accepts the explicit `target` and
optional `project` child selection, returning structured records and native GUI
resource metadata. `pairedGui` defaults to `false`; the native entry needs no
loopback page. Each native view selects its own project scope.
`systemx_snapshot` refreshes the selected scope. The plugin does not infer a
project from its cache or another view's previous selection.

The bundled native UI initializes with `isolated: true` and retains the returned
`controlSessionId` for later selection, snapshot, preview and apply calls.
Custom native clients must carry that same identifier to keep separate panels'
controllers and proposals independent. It identifies the local view; write
authorization still comes from that view's explicit `allowWrites` selection.

Tool-driven native/model workflows also create `isolated: true` bindings and
retain the returned `controlSessionId`. Carry it at the top level on later
calls, including a rebind, and omit `isolated` when addressing that retained
view. An omitted ID uses process-default state rather than identifying a chat;
reserve that default for the explicitly requested paired helper.

Calls within one isolated panel keep their order. Different panels retain
independent bindings and can make progress separately; cooperating writes to
the same selected project still serialize under its canonical lock. A full
request queue returns an error rather than silently reordering work. This
protocol isolation does not certify the desktop host's layout or docking.

## Saved folders, project list and inline browsing

Expand **Select project** or **Switch project** in Quick, Easy menu or
Advanced. The current path stays visible. On narrow panels, **Sections**
opens the navigation list. Escape closes the list and restores focus. **Choose a project, then open it read-only**
groups the observed Codex catalog, three saved folders and up to ten recent
explicit selections. Use it while keeping the plugin open; clicking Codex's
main project sidebar navigates the host to that project instead.

Choose a dropdown entry to fill **Containing project folder** and see its
root or registered child. Use **Open read-only** to connect to that exact scope.
On an unbound first opening, **Last selection** can prefill
the newest recent root/child pair and show its recorded time. Clicking
**Open read-only** reconnects to the path shown in the field. Merely displaying
the suggestion reads no project records and does not enable writes or track
desktop focus. **Use this chat’s project** retains the thread-only explicit
context handoff; the global app cannot identify an arbitrary focused chat.

**Browse, sync Codex list and saved folders** expands additional navigation;
**Project access** opens the folder, registered subproject and access options.
Three private saved slots start empty. Each can save the typed directory,
open its directory read-only, or forget that preference. Before switching with
an unsaved form, document or preview, the panel asks to discard it. Cancel
keeps the view and draft. Local navigation-metadata reloads update the selector
without rebuilding Advanced editors.

**Browse folders** opens the directory browser inside the panel, with location
choices, parent/child folders and bounded paging. **Use this folder** fills
the path field; it does not bind or adopt the directory. Use **Open read-only**
for an explicit project selection. This browser lists directories rather than
providing an arbitrary file-content API.
The browser scans at most 2048 entries, with pages of at most 50 folders.
An oversized directory returns a scan-limit error; `pageLimitReached` marks a
limited page set. Type a narrower absolute path when either limit is reached.

The app-only `systemx_projects` tool supports `read`, `browse`, `save`, `remove`,
`request-codex` and `status` for the panel's isolated `controlSessionId`.
`save` uses `{slot, path, label?}` with slot 1, 2 or 3; `remove` uses `{slot}`.
`browse` accepts an explicit absolute path and bounded offset/limit. A user
click can open the home location when no path is supplied.

Private recent selections, saved folders and catalog metadata are stored as
`navigation/preferences.json` under the plugin's state directory, using
guarded atomic writes and file mode `0600`. They are not public template
seeds, canonical task records, access grants or provider credentials.
Preference schema 2 migrates schema 1 in memory during a read without changing
the file. The next explicit preference mutation persists schema 2 and retains
saved slots/catalog data. Recent entries store the containing path, label,
optional child, source and selection time; at most ten distinct root/child
pairs remain. Available sources are successful manual selection, conversation
handoff and project setup. Reopening a panel does not invent a new visit.
An unavailable remembered path must be selected again and pass current path
checks; its saved entry does not authorize access.
On platforms with guarded POSIX persistence, these preferences survive a
restart. A memory-only navigation fallback supports platforms without those
operations and reports `persistent: false`; its saved slots and catalog last
only for the local process. This fallback does not enable canonical project
writes on native Windows. An empty read creates no preference records.

**Reload saved folders** reads that metadata. **Sync Codex projects** creates a
five-minute one-use catalog request and prepares an editable draft in one
click, using `send: false`. Review and send the draft. The global panel uses
its own app conversation; the thread
panel uses its associated chat. This catalog flow does not infer the focused
project. The assistant reads the available host's `list_projects({})` and
`list_threads({mode: "recent", limit: 50})`, then calls
`systemx_publish_projects` with the exact `controlSessionId` and `requestId`.

The catalog includes only local accessible absolute project directories.
Pinned means actual `codex:project:ID` membership in the host's pinned project
section; a pinned chat does not pin its project. Active means a matching
local active-thread status observed in the bounded recent-50 listing, not
focused or a complete live-chat feed. Source, observation time and coverage
stay visible. Catalog publication stores metadata without selecting a project
or starting any work. Missing host tools leave manual/saved-folder navigation
available.

Returning to the panel can reload its bounded private catalog and saved slots.
That local reload does not ask a model to inspect the host again or change the
selected project. Use **Sync Codex projects** when a fresh host observation is
needed; freshness labels distinguish the saved snapshot from current host
state.
After five minutes, saved activity is labeled stale or previously active. This
changes presentation rather than performing another host inspection.

Successful publication returns `catalogSummary` counts and source/coverage
metadata with handoff status. It does not return saved shortcuts or catalog
paths to the model. The app-only read supplies those private selector entries;
`status` returns only the in-memory catalog handoff while waiting.

An already explicit chat request can synchronize the catalog directly, without
preparing another user draft. The assistant opens a fresh read-only session
with `{isolated: true, requestProjects: true}` and no paired service. It uses
the returned `controlSessionId` and `projectSync.requestId` to publish the
official host-project and bounded thread observation through the same
`systemx_publish_projects` path. Preparing this request performs no host query.
Opening the native selector afterward loads the shared private catalog; it
does not inherit the temporary request session's selected scope or write mode.

The temporary direct-sync session is metadata-only and cannot bind a project or
enable writes. Successful publication returns `syncSessionReleased: true` and
retires it, so repeated synchronizations do not consume ordinary panel slots.
Open the ordinary native entry or a separate isolated project binding for work.
Direct sidebar/tab entry still loads saved metadata, and its **Sync Codex
projects** button still prepares a `send: false` draft for the user to send.

## Use this chat's project context

The documented MCP Apps bridge does not expose the desktop's currently
focused project, working directory, or complete chat feed. The thread panel
therefore uses an explicit handoff when the user wants the associated chat's
project context:

1. Open `.SYSTEMX Control` in the intended chat with writes disabled and
   request its context from the panel. The app-only `systemx_request_context`
   requires that isolated, read-only view and creates a one-use request that
   expires after five minutes.
2. The panel prepares an editable user draft through `ui/message`, with
   `target: "active"` and `send: false`. Review the draft and press **Send**.
   This workflow is offered only in the thread entrypoint, where it belongs
   to that conversation. A global entrypoint's active target is its own app
   thread, so the global panel does not claim to address an arbitrary focused
   chat.
3. The assistant obtains its own known current project directory and bounded
   work summary, then answers the exact request through the model-callable
   `systemx_publish_context`. The handoff selects read-only context; it does
   not authorize project mutations.
4. Refresh the panel to inspect the resulting source and freshness labels.
   A later context request needs a fresh one-use handoff.

The draft carries its `controlSessionId` and `requestId`. Publication supplies
those exact fields plus the assistant's known absolute `target` and a
`sourceLabel`. Empty, relative, and tilde paths are refused rather than resolved
against the installed plugin's working directory.
Optional `project`, `threadLabel`, and up to five short `observations` provide
bounded context. Labels are descriptive: the snapshot reports
`identityVerified: false` and `automaticFocusTracking: false`. It does not
authenticate a desktop chat identity or establish which app tab has focus.

Snapshots expose `contextHandoff` as pending, complete, or expired and record
the context source's observation time. A pending request blocks apply. A new
request replaces the previous nonce; any explicit project-selection attempt
or successful project creation cancels the previous handoff and source.
Enable writes only
through a separate explicit project selection after reviewing that scope.

For efficient waiting, `systemx_snapshot` accepts `contextOnly: true` with the
view's `controlSessionId`. This returns only top-level `contextHandoff` and
`contextSource` metadata plus the view identifier, without reading or hashing
project records. The native UI uses bounded metadata polling while waiting,
then loads one full snapshot when the handoff completes. Omitting that flag
retains the ordinary full `{snapshot}` result.

The panel's activity is derived from `.SYSTEMX` task history and the published
context summary. It is not a live copy of the chat transcript. Missing or old
context remains visible. The workflow does not read private desktop databases,
guess a project from the plugin cache, or use an undocumented app endpoint.

## Native bridge and SDK capability boundaries

| Capability | Documented interface | Addon behavior and boundary |
| --- | --- | --- |
| Native navigation and chat tab | Global/thread MCP App entrypoints | Separate tools and isolated project views; top **+** placement remains host-owned. |
| Project ellipsis and chat right-click menus | No contribution point in the audited public extension API | Open through supported global/thread entries and switch projects inside the panel; no app-bundle modification. |
| Compact or expanded presentation | Resource/app display modes and host context | Advertises inline/fullscreen and responds to actual container size; internal Advanced controls stay in the pane. |
| Editable chat draft | `ui/message` | Explicit thread-only handoff uses `target: "active"`, `send: false`; user submits it. |
| Observed Codex project catalog | Available host `list_projects` and bounded `list_threads` tools | Explicit user-sent catalog request; local accessible directories only, with real project-pin membership and timestamped recent-50 active coverage. |
| Attach selected context to a model | `ui/update-model-context`, when advertised | A host capability for bounded app-to-model context, not a transcript-reading or project-discovery API. |
| Open a known local file | `openai/files/open`, when advertised | Requires an already known absolute path; it does not reveal the selected desktop workspace. |
| Selected-thread history or events | Codex App Server with an explicit server connection and thread ID | A possible future opt-in connector, not an automatic focused-chat feed in this plugin. |

The [OpenAI extension specification](https://github.com/openai/mcp-extensions/blob/main/docs/spec.md)
defines the bridge features and capability checks. The
[Codex App Server documentation](https://learn.chatgpt.com/docs/app-server)
documents explicit thread reads and history APIs. An available API does not
mean this plugin has connected to it or selected a user's thread.

The desktop host can organize several projects and multiple folders within a
local project. Its primary folder and each explicitly selected `.SYSTEMX`
scope remain separate choices. This panel works on the selected containing
directory or registered child; selecting a host project does not authorize
every folder attached to it. See [Projects and chats](https://learn.chatgpt.com/docs/projects).

Local, worktree, remote, cloud and dot contexts also have different execution
locations. A catalog entry or project ID does not transfer files, provide
credentials or make an unavailable computer accessible. Keep the host and
absolute selected scope visible before applying a change. See
[environment modes](https://learn.chatgpt.com/docs/environments/modes),
[remote connections](https://learn.chatgpt.com/docs/remote-connections) and
[dot computer access](https://learn.chatgpt.com/docs/dots/computers-and-apps).

An existing-server `app-server proxy` connector is research only, outside the
implemented beta.9 synchronization path. Its availability, server identity,
version and project parity would need verification. Starting a separate server
would not establish desktop-session visibility. The public
[app-server interface](https://learn.chatgpt.com/docs/app-server) remains a
separate experimental integration; this panel uses the explicit host snapshot.

## Open the optional paired GUI

Request `pairedGui: true` in `systemx_open_dashboard` only when a paired browser
panel is wanted. Its result then includes the actual session panel location,
which a supported Codex browser operation can open in a task tab. For example,
the native tool's arguments can be:

```json
{"target": "/path/to/project", "pairedGui": true}
```

Open this helper as a separate tool selection, without an isolated native
view's `controlSessionId`. An isolated native session cannot enable its own
paired HTTP service.

The paired panel runs only on loopback, on an available dynamic high port. It
does not require a Chrome extension. Launch it for an existing selected project:

```bash
python3 -I -B .SYSTEMX/Plugin/Codex/server.py gui --target "/path/to/project"
```

The launcher prints the actual allocated location. Use that result rather than
assuming a fixed port. Task writes remain opt-in; add `--allow-writes` only for
the intended adopted project. For a new project, the target may be omitted so
the setup panel can collect and preview an explicit project choice:

```bash
python3 -I -B .SYSTEMX/Plugin/Codex/server.py gui
```

The startup flow can open the resulting local panel through Codex's supported
browser-tab operation. Preserve its session-specific access mechanism, and
avoid copying a sensitive session URL into a public issue or shared record.
Stop the owned panel when finished. It is not an operating-system login service.

The first-run wizard prepares the published `1.11.0-beta.4` core from a
SHA-256-pinned source archive after an explicit setup preview. Opening the panel
or reading its setup catalog does not fetch or run that archive. A new project's
core version therefore remains distinct from this development checkout and the
installed `0.1.0-rc.1` plugin component.

## Inspect and control work

| Control | Behavior |
| --- | --- |
| Project overview | Current objective, selected scope, revision, task counts and record paths |
| Tasks | Canonical task details, acceptance criteria, dependencies, evidence and history |
| Agents and BOTs | Registered roles and stock instance/reference metadata, distinct from running processes |
| Agenda and access | Selected option and reviewed-decision views; no permission grant |
| Context and handoff | Bounded selected facts and exact next action |
| Create task | Prepare a typed candidate with owner, acceptance, scope, dependencies and next action |
| Update task | Prepare a supported status/owner/next-action/blocker/evidence/reviewer/note change |
| Set focus | Prepare an objective and up to ten existing task IDs |
| Project setup | Select an existing project or preview first-run setup from the reviewed pinned template |
| Reference editing | Review a bounded Markdown change in an approved selected-scope record |
| Role and BOT setup | Preview supported selected-scope role or named-workspace setup |
| Plugin settings | Review settings through the plugin's bounded control contract |
| Easy menu | Role cards and activity links for the selected project, including setup, agents, BOTs, reviews, workers and updates |
| Worker jobs | Inspect owned runs, request a nonce-bound stop and archive a completed run receipt |
| CLI command center | Typed forms for local agent, BOT, reference, event, review and coordination controls |
| Update & repair | Preview/apply a managed, pinned-source update while preserving custom files and settings |

Task and focus control retain canonical operation boundaries. A task status
update does not edit title, scope, acceptance or dependencies when the
underlying operation does not support those changes. Setup, reference and
settings controls use their own reviewed operations.

Writes require a write-enabled selection. `systemx_preview` creates a bounded,
expiring candidate without writing project records. Review the operation,
selected scope, before/after data and expected revision. An explicitly
authorized `systemx_apply` consumes that preview once and rechecks the same
record revision under the canonical coordination lock.

A changed record or expired preview requires a new read and preview. After an
uncertain response, inspect the authoritative snapshot before retrying; a
record can have been written even when a later derived-view write fails.

Completion retains the ordinary task lifecycle:
`todo → in_progress → needs_review → done`. Evidence and a recorded Agent 0
or user reviewer are required for accepted completion. Blocked and cancelled
states retain their required explanation, and dependency validation still
applies.

## Easy menu and local agent controls

Open the native panel, select the containing folder and outer root or registered
child, and choose **Easy menu**. The menu groups available actions by Agent 0,
X, Y, Z, Alpha, Beta, Agent1, numeric agents/subagents, Agenda/access and
projects. Its search filters the actual installed catalog; opening a card or
reading a status does not start work. **Start New Project**, project selection,
tasks, documents and **Update & repair** are available from the same menu.

For a change, enable reviewed writes for that selection, open the action's
form, enter its bounded fields and choose **Review**. Confirm the exact project,
records path, proposed data and effects before **Apply**. The settings preview
and apply tools keep one-use, expiring revision checks. Unbound or read-only
panels cannot apply changes. A scope change discards earlier forms and responses.

The native controls cover these local workflows:

| Agent or activity | Native controls |
| --- | --- |
| Agent 0 | Roster and work packets, request and hierarchy records, harness/BOT bindings, retained observations, deltas and tool-reference cards |
| Agent X | Add observed/planned events, track due items, inspect history and close a due item with its reason/evidence |
| Agent Y | Prepare a handoff from an in-panel prompt, inspect installed CLI availability, review a run, inspect its process receipt, request stop, abandon an unrun handoff and recover an ended run |
| Agent Z | Prepare a fixed-policy review, edit one or all 100 answers, publish an immutable advisory scorecard and inspect/compare reports |
| Agent Alpha | Load selected AUTOBOT context and retain bounded requests/responses |
| Agent Beta | Create local or provider-reference BOT/DOT workspaces, inspect identity/rules/memory, edit the fixed BOT documents and link tasks or reviewed access intent |
| Agent1 | Configure warning-only checks, inspect dotenv names, create a names-only example and complete/save/read its selected evidence questionnaire |
| Agenda/access | Review options and decisions, upgrade legacy default-deny roles, inspect the table, check/export its local formula-free workbook, or use `agenda.csv-export` with `{}` to export `local/ACCESS-MATRIX-current.csv` |
| Project identity | Inspect or initialize the portable project ID and explicitly fork its identity with retained provenance |
| Human sessions and daily notes | Review clock-in, clock-out and note records, inspect a dated session and validate conflicts |
| Projects | Create a blank registered child, read its context/status, validate it and refresh its retained status snapshot |

The **CLI command center** exposes the same catalog as typed forms. Each row
identifies its fields and read or reviewed-write mode; there is no shell box or
arbitrary target-script execution input. Questionnaire forms can load fixed
questions and edit answer rows; structured JSON is an advanced view rather than
a requirement to open a terminal. Review and BOT inspection results provide
links to the corresponding answer or fixed-document editing forms.

A numeric agent, BOT identity, tool card or access row remains a record of
responsibility or intent. Only an explicitly applied **Worker run** action
launches an installed provider CLI. Provider authentication stays with the
provider's own application/account. This local adapter provides no credential-entry workflow and enables no
remote PR publication, secret migration or deployment. Keep credential values
out of prompts, evidence and other reference fields.

## Project identity and human event log

Each initialized scope can retain a portable project identity in
`SYS_ID/PROJECT.systemx-id`, relative to the selected `.SYSTEMX` or registered
child `.SYSTEMXP`. Its JSON record contains a randomly generated 48-character
lowercase hexadecimal `projectId` with 192 bits of randomness. This is a
`.SYSTEMX` identifier, not a standard UUID, account credential or access grant.
Copies, backups, moves and preserving updates keep the same project ID. Use
the separately reviewed fork action when a derivative should receive a new
ID; it preserves exact parent identity bytes and their hash under
`SYS_ID/history/`.
Retained ancestor events remain historical records; a fork does not rewrite
them as activity belonging to the new project ID.

The local plugin also has private workspace identities for host/path bindings.
Those are separate from the portable project ID and do not turn a copied
project into an authenticated or synchronized device. The public template
contains neither a real project ID nor user event records. Managed setup and
update handle missing project identity additively through the packaged
adapter, while retaining the independently pinned core runtime.
Inspection creates no identity. A malformed existing identity or child registry
requires explicit reconciliation; setup/update preserves it and refuses an
automatic replacement.
Where guarded identity writes are unavailable, an otherwise supported manager
install/update can retain its existing behavior and report identity migration
as pending/unsupported. It does not generate a Windows identity or enable
native Windows canonical writes. Existing valid IDs remain readable and
preserved.

The native action catalog includes `identity.status`, `identity.validate`,
`identity.init` and `identity.fork`. Human event controls are
`event-log.clock-in`, `event-log.clock-out` and `event-log.note`, with
`event-log.list`, `event-log.session` and `event-log.validate` inspections.
Use their typed forms and review the exact selected scope before applying.

Human events are separate immutable `.systemx-event` files in dated
`EVENT_LOG/YYYY/MM/DD/` buckets. Clock-out events and notes attached to a session
use that session's opening UTC date, preserving their own occurrence and
recording timestamps. Actor names and kinds are self-reported. These records
do not establish identity, actual attendance, payroll eligibility or a trusted
clock. A merge containing incompatible closures needs explicit review; the
adapter does not resolve it silently.
Human records remain separate from Agent X's event/due-item bookkeeping and
Agent Y's provider-process receipts.

Share identity or event files through Git only when their contents are suitable
for the repository's audience. Avoid secrets and private daily notes in shared
history. The controls create no automatic commit, push, cloud connection or
file-synchronization service. See the [identity and event-log specification](../.SYSTEMX/docs/SYS-ID-EVENT-LOG.md).

## Worker runs and local scope

**Worker jobs** separates recorded Agent Y handoffs from owned background
runs. Prepare a handoff for an in-progress task and select its installed Codex,
Copilot or Muse CLI. The prompt is staged privately only after its local Git
exclusion and source checks pass. Review the selected executable identity,
base revision, allowed paths and provider/network effects before launch.

A run uses the core's isolated worktree and may commit observed allowed local
changes. The adapter uses the locally recorded origin-tracking base without
fetching or contacting a remote; it does not claim that the remote branch is still
current. The selected provider can use its own network/account, so local
control does not promise offline inference. The panel starts no hosted
`.SYSTEMX` service or browser listener and does not push or create a pull
request in local mode.

Status reads are on demand. **Stop** writes a private nonce-bound request for
that run. Its owned supervisor stops the provider process group and retains
cleanup evidence. This remains possible after a panel or MCP reconnection
without signalling an unverified PID. The supervisor also detects controller
exit, so a controller crash can trigger cleanup. A stop request is distinct
from confirmed cleanup; read the result before recovery. Recovery of a stranded
GUI run requires matching provider-cleanup evidence and repairs its local
receipt while retaining the canonical channel and worktree. **Archive**
preserves a terminal run's receipt in a private archive. It does not delete the
Git worktree or accept its task.

## Preserving installation updates

The settings read result includes `commandCatalog` and local `lifecycle`
status. Lifecycle status identifies the installed version, reviewed source
version/hash, update availability and any blocker without contacting GitHub.
The update action is `project.update` with an empty payload `{}`. Its preview
shows the exact source, target, additions, replacements, preserved paths,
conflicts, policy transition and external backup. `delete` is empty.

Managed updates add missing stock files and versioned defaults while retaining
project records, custom directories and settings. Only recognized stock
bootstrap files may be refreshed, with byte-for-byte backups. Customized or
unrecognized bootstrap files need manual reconciliation. The updater does not
traverse and rewrite custom directories or execute the target's mutable code.
The operation is one-use and revision-bound, and reports partial completion
when an earlier step succeeds but a later stage requires recovery.
The isolated apply worker rechecks the expected revision under the canonical
coordination lock; installation updates additionally hold the real manager
update lock across their reviewed stages. Cooperating writers are serialized;
ordinary external editors do not automatically participate in these locks.

An unmanaged folder must first be adopted. Select the outer project to update
shared defaults; a child cannot update its outer installation independently.
The current independently pinned runtime is public `v1.11.0-beta.4`, so a
newer development installation such as `1.12.0-beta.1` is refused rather than
downgraded. This is an explicit reviewed-source update, not automatic trust
in a mutable `main` branch or a promise that the newest GitHub release was
approved. Refreshing the installed add-on and updating a selected project's
core are separate workflows.

The [package guide](../.SYSTEMX/Plugin/Codex/README.md) documents exact tool
and payload contracts. Test writes in a disposable or intentionally adopted
project; reusable template records remain blank.

## GUI compatibility

Component beta.10 replaces the sticky global edited flag with per-form and
retained-document/setup draft tracking. Successfully saving one reviewed
change clears only the matching saved draft. Reverted or explicitly discarded
fields stop producing stale warnings; unrelated unsaved documents, setup
fields, active previews and failed or partial applies retain their protection.
The local three-project report distinguishes installed-process functionality
and automated UI checks from native desktop click/pixel acceptance.

Component beta.11 applies the beta.10 wording and frontend review findings.
Escape and Cancel preserve the same project selection and drafts. Refresh
reports pending work for the current binding, and one live region announces
results. Focused skip navigation is visible, task cards stack on narrow panes,
and explicit host theme selection covers advanced views and dialogs. Help
explains setup destinations, registered subprojects, one-use previews and
document refresh without implying automatic Codex focus tracking.

Component beta.12 keeps the focused dropdown stable through recents refreshes
and binds choices to the exact folder and registered child. Reviewed saves
of existing project and BOT Markdown retain the original POSIX access mode.

Component beta.13 separates choosing a destination from opening it. Keyboard
navigation changes only the pending choice. **Open read-only** confirms the
shown folder and root or registered child, with the same unsaved-draft guard.

Component beta.14 checks the chosen folder for an exact `.SYSTEMX`
directory. The indicator reports **Yes**, **No**, or an unavailable status.
From **No**, **Add .SYSTEMX** prefills the folder in the reviewed setup
wizard. The folder check and setup shortcut are available before a project
has been opened. **Provider accounts** creates and inspects labeled BOT/DOT
workspaces and checks for installed CLI executables on request. Use the
vendor's app or CLI for sign-in and account switching.

Component beta.15 passed the four Page links and the native Mac project
walkthrough. Component beta.16 adds the compact project selector, improved
contrast, keyboard navigation and full path readback. Setup keeps its own
draft when access is enabled and refuses to discard other edited forms.
Confirm the folder and proposed files before applying. Native accessibility
verification requires a separate run on the displayed build.

The package supplies `ui://systemx/control/rc.1.html` for the global control
interface and `ui://systemx/control/project-rc.1.html` for the dedicated
thread panel. Versioned URIs distinguish these components from prior cached
resources. Both use the MCP Apps bridge; tools also return useful structured
records when a surface does not render custom components.

The optional paired local panel is a separate workflow, enabled only by
`pairedGui: true` or direct `server.py gui` launch. Treat package installation,
native tool calls, native entrypoint rendering, and paired-tab rendering as
separate observations. Read the package's verification notes before claiming a host renders
or pins a particular panel.

## Data and authority

The controller loads selected canonical records and fixed catalogs. Directory
navigation uses the explicit bounded picker; arbitrary file-content browsing,
secret values, arbitrary shell commands, automatic login and external
permission changes are outside the local control contract. Provider execution
is available only through the fixed reviewed worker workflow. Catalog membership and reviewed access intent do not prove
that a provider account, device or service is ready.

The public template stays blank. Try mutations in a disposable project or an
explicitly adopted project, with real acceptance criteria. The plugin does not
populate this reusable repository with a private task backlog.

## Remove the plugin

```bash
codex plugin remove systemx-codex@systemx-addons --json
```

Remove the marketplace separately only when no installed plugin still needs
it. Plugin removal does not delete project records, terminate unrelated
providers, close pull requests, change cloud access or uninstall the core
`.SYSTEMX` folder. Follow the core uninstall guide for that separate operation.

## Local beta and publication readiness

This package is a desktop-only local beta. The default launch has no remote
service dependency and does not provision future paid or hosted support.
Guarded writes require POSIX directory-relative operations with
`O_NOFOLLOW`; native Windows inspection and rendering need their own host
verification, and requested writes remain disabled there. A different Python
launcher does not bypass that boundary.

Current public submission of local MCP plugins is restricted to approved
partners/allowlisted organizations through an OpenAI representative. Local
installation does not imply listing or approval. The official
[desktop-only submission guide](https://developers.openai.com/plugins/deploy/desktop-only)
also requires clean-machine installation and end-to-end workflow verification.
Native rendering, current-version interaction and owner acceptance must be
recorded separately from source, protocol or paired-browser checks before a
marketplace readiness claim.

## Official interface references

- [Package a plugin](https://developers.openai.com/plugins/build/plugins)
- [Desktop-only stdio plugins](https://developers.openai.com/plugins/deploy/desktop-only)
- [Add an MCP Apps UI](https://developers.openai.com/plugins/build/chatgpt-ui)
- [Official MCP extensions: entrypoints and deep links](https://github.com/openai/mcp-extensions/blob/main/docs/spec.md#mcp-app-entrypoints)
- [Official interface patterns](https://github.com/openai/mcp-extensions/blob/main/docs/patterns.md)
- [Desktop layout commands](https://learn.chatgpt.com/docs/app/commands)
- [Codex App Server](https://learn.chatgpt.com/docs/app-server)
- [Codex MCP configuration](https://learn.chatgpt.com/docs/extend/mcp)
- [Codex CLI reference](https://learn.chatgpt.com/docs/cli/reference)
