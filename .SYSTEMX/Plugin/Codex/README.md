# .SYSTEMX Control for Codex

**Add-on version: 0.1.0-rc.1.** This is an installable local Codex plugin with
native MCP tools and a packaged desktop control panel. It uses Codex's
plugin/marketplace format and a local stdio server. Each native panel selects
its own `.SYSTEMX` project; an optional paired loopback interface remains
available by explicit request.
Thirteen native tools cover project navigation, three private saved folders,
the compact project panel, explicit workspace and project-catalog handoffs,
project setup, canonical tasks, agent/BOT records, reviewed Agenda/access
choices, fixed project Markdown, a typed CLI command center and managed
installation updates. Canonical records retain their existing
responsibilities.

The package lives at `.SYSTEMX/Plugin/Codex`; its repo marketplace is
`.agents/plugins/marketplace.json`. An installed plugin cache and a selected
project are distinct locations.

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

## Local execution and network use

The native add-on runs inside Codex through a packaged Python **stdio MCP
process**. It needs no hosted `.SYSTEMX` service, Firebase project, cloud
account, API key or browser listener. Its HTML, CSS and JavaScript are packaged
with the plugin. The optional paired browser helper is a separate, explicitly
requested workflow; it is not required for native controls.

Local execution is distinct from offline installation. A first explicitly
requested CLI-backed action can download the reviewed public core from
GitHub into the plugin's private cache. The archive is pinned by version and
SHA-256 and checked before execution. Later uses verify that cache. Opening a
native panel, reading its catalogs and inspecting ordinary canonical records
do not fetch a bootstrap. GitHub update support does not silently execute a
moving branch or upgrade every selected project.

The current plugin is a local beta. Source checks, a working stdio process,
an installed cache, native rendering and owner acceptance are separate
verification steps. Public OpenAI directory approval is also separate from
local installation.

Existing unmanaged `.SYSTEMX` folders with a newer `VERSION` are preserved
and refused before a download or adoption. An unrecognized version needs
manual review. Update the add-on's reviewed source before selecting newer
defaults; setup does not silently downgrade development work.
First-run and adoption recheck that revision under the native installation
lock. Initial intake follows separately under the canonical record lock and
checks the blank source before writing. Interrupted setup reports confirmed
changed paths or an unknown partial result rather than claiming rollback.

## Install in Codex

Requirements: a supported local Codex client and **Python 3.9+**. The bundled
launch configuration uses `python3`, which must be available on the Codex host.
On native Windows, use the installed Python launcher in a reviewed MCP
configuration if `python3` is unavailable. The add-on needs no OpenAI API key
and does not install Python or a model.

Guarded writes in this beta require POSIX directory-relative operations and
`O_NOFOLLOW` support, as provided by supported macOS/Linux environments.
On other platforms the backend keeps writes disabled, even when requested.
Native Windows inspection and client-specific GUI behavior need their own
runtime verification; changing the Python launcher does not enable writes.

From the root of a reviewed `dotSYSTEMX` checkout:

~~~bash
codex plugin marketplace add . --json
codex plugin add systemx-codex@systemx-addons --json
codex plugin list --json
~~~

These explicit installation commands register a local marketplace and install
the plugin in that Codex environment. Reading the template does not run them.
The catalog entry is `AVAILABLE`, rather than installed by default.

**Fully quit and restart the desktop app after local marketplace or plugin
changes.** A fresh chat alone does not reload a local install. After restart,
open a new conversation with the plugin enabled. Use `/plugins` to inspect the
plugin and `/mcp` to inspect its connection. The
[official packaging guide](https://developers.openai.com/plugins/build/plugins)
requires the desktop restart for local changes.

Codex loads an installed cache copy. Changing source files alone does not
prove that an existing session uses them. Refresh/reinstall through the
supported client and verify the loaded version; keep the source outside the
cache.

`codex plugin marketplace upgrade` refreshes configured **Git** marketplace
snapshots. It does not reload an installed local source copy. The reviewed
CLI has no `plugin add --force` option; use the supported client refresh or
remove/reinstall workflow, fully restart the app and verify the loaded version.

## Open the native control panel

After installation and a full desktop restart:

**[Open .SYSTEMX Control in Codex](codex://plugins/systemx-codex@systemx-addons/app/systemx_open_dashboard)**

This link uses the documented desktop scheme and the actual custom-marketplace
identity. Global navigation offers `.SYSTEMX Control` through
`systemx_open_dashboard`. Inside a conversation, the native tab **+** menu can
offer **.SYSTEMX Control** through `systemx_open_project_panel`. Each opens
its own compact interface with `{}`; neither launch selects a project.
The [official OpenAI extension specification](https://github.com/openai/mcp-extensions/blob/main/docs/spec.md)
documents these desktop entrypoints and custom-marketplace deep links.

The compact view is the default for both entries. Expand **Advanced controls** for the
full task, agents, settings and document workspace. Global and thread tools
use separate UI resources, so model tool activity does not replace another
panel's selection.

Under **Project access**, choose the project folder and optionally a
subproject already registered in that folder. **Enable reviewed local
controls for this selected project** starts unchecked.
Opening a scope and enabling writes are explicit selections; task and
settings mutations still use their exact preview/apply workflow. **Start New
Project** has its own explicit setup-write choice.

Each panel binds an isolated in-memory control session so another panel's
scope or write mode cannot silently replace it. The browser helper is not
started for a default native opening. A native control tab uses the MCP Apps
bridge instead of an HTTP bearer URL.

## Choose a folder without leaving the panel

Expand **Select project** or **Switch project** in Quick, Easy menu or Advanced.
The current path stays visible when the selector is closed. Use
**Choose a project, then open it read-only** to stay in the panel. Avoid
clicking Codex's main project sidebar, which navigates the host away from the
plugin. The selector combines the observed Codex catalog, three saved folders
and up to ten recent explicit selections. Its **Containing project folder**
field shows the destination; **Open read-only** makes the selection without
enabling changes.

Recent folder choices stay in a consistent path and child order as recency
changes. A refresh leaves the focused dropdown intact. Choosing an entry
shows the exact containing folder and registered child or outer root.
Use **Open read-only** to connect to that destination.

The selected-folder indicator checks the exact directory for a real
`.SYSTEMX` directory. **Yes** marks a detected directory. **No** appears
only when the directory is available and the marker is absent. A blocked or
unavailable check explains the result. **Add .SYSTEMX** appears for a
confirmed absence and opens reviewed setup with the same containing folder
filled in. Review **Preview** and **Apply** before setup writes to it.

On an unbound first opening, the newest recent entry can prefill **Last selection**, with its recorded time and root or named-child
scope. That suggestion does not open records, enable writes or change another
panel. If the suggestion is the intended scope, click **Open read-only**
to reconnect. Choose another dropdown entry to stage its exact destination.
Last used in this plugin is distinct from the currently focused Codex chat.
The thread panel's **Use this chat’s project** remains an explicit handoff
with a source and observation time. A project with active work is never
substituted for the focused project.

The three saved slots start empty. Save a typed directory to a slot, open a
slot read-only, or forget it without changing project files. **Browse, sync
Codex list and saved folders** expands the additional navigation controls.
**Project access** opens the folder, subproject and reviewed change options.
In a narrow window, **Sections** opens the full navigation list. Escape closes
the list and returns focus to **Sections**. In **Start New Project**, check
the acknowledgement and choose **Enable reviewed setup**. That step keeps
your setup entries and writes no project files. Finish other open changes
before enabling setup. Review the destination and file changes before **Apply**.
If a form, document or preview has unsaved work, confirm its discard before
switching scopes; cancel keeps the current view and draft. Navigation-metadata
reloads preserve the current editor and selection.

**Browse folders** opens an inline directory picker with locations, parent and
child folders, and bounded paging. **Use this folder** fills the path field;
**Open read-only** makes the explicit project selection. Merely opening the
picker or filling a path does not adopt a project or enable writes.
The browser scans at most 2048 entries and shows bounded pages of folder names.
A scan-limit error or a limited page requires a narrower absolute path; do not
assume every directory was shown.

Recent selections, saved folders and the observed Codex catalog live in the plugin's private
state directory at `navigation/preferences.json`, with guarded atomic writes
and mode `0600`. They are user preferences, outside `.SYSTEMX` project records
and outside this public template. Saving a folder does not grant filesystem
access, authenticate a provider, or start a worker.
Preference schema 2 accepts the previous schema 1 without rewriting it during
a read; a subsequent explicit preference change saves the new schema while
preserving saved slots and the catalog. Recent entries retain their selection
source and time and are deduplicated by containing-root/child pair. Stored
paths are checked again when selected, so a remembered directory is not proof
it is still available.
Guarded POSIX persistence retains these preferences across restarts. Platforms
without it use process-shared, memory-only navigation and report
`persistent: false`. The saved slots and catalog then disappear when the local
process exits. This supports navigation fallback without claiming native
Windows project writes; an empty read creates no preference records.

**Reload saved folders** reads private metadata. **Sync Codex projects**
prepares an editable `send: false` draft in one click when the host supports
safe draft creation. Review and send it before the assistant reads the host's project catalog
and bounded recent thread summary. In the global panel, the draft belongs to
the sidebar app's own conversation; it does not address an arbitrary focused
chat. The context handoff for this chat's workspace remains thread-only.

Catalog publication changes no panel's selected scope. Entries report the
source, observation time and bounded coverage. A project pin comes from a
project item in the host's pinned section, not from a pinned chat. Active means
observed running local work in the recent-50 thread listing, not focused or a
complete inventory of every running conversation.
The model-facing publication result contains counts, source/observation
metadata and request status. It does not return saved shortcuts or catalog
paths; the app-only read supplies the private selector data.

Visibility/focus reloads read only the bounded private catalog and saved slots.
They trigger no host inventory or model call and never retarget the selected
project. Use **Sync Codex projects** for a new host observation. Observation
time and coverage stay visible so a saved snapshot is not mistaken for a live
desktop subscription.
Activity observations older than five minutes are shown as stale or previously
active; the freshness repaint performs no host/model call.

If the user has already asked the assistant in chat to sync Codex projects, the
assistant can prepare a fresh isolated, read-only request with
`systemx_open_dashboard({isolated: true, requestProjects: true})`. The response
contains a top-level `controlSessionId` and
`projectSync: {requestId, expiresAt}`. The assistant then reads the available
official host lists and publishes with those exact IDs. Request preparation
does no host query, and publication selects no project. The native UI can load
that private catalog without an extra composer roundtrip. This does not turn a
quoted request into authorization or enable automatic model calls.

The temporary direct-sync binding is metadata-only. It cannot select a project
or enable writes. Successful publication returns `syncSessionReleased: true`
and retires it; open the ordinary panel or a separate isolated binding for
project work. Repeated successful syncs therefore do not fill the panel limit.

The desktop host can attach multiple folders to a local project, while this
panel explicitly selects one containing directory or registered child for
`.SYSTEMX` operations. The host project's primary folder and the selected
record scope are different concepts. The host's cloud/remote projects also
require the correct execution environment; a portable ID or saved entry does
not move files between computers. See [Projects and chats](https://learn.chatgpt.com/docs/projects)
and [execution modes](https://learn.chatgpt.com/docs/environments/modes).

The UI bridge provides plugin controls, rather than an automatic desktop
project/focus subscription. Host synchronization is the explicit snapshot
handoff described above. An optional existing-server proxy was researched but
is not an implemented discovery backend. Launching another Codex server would
not verify the desktop's live sessions. See the [MCP UI guide](https://developers.openai.com/plugins/build/chatgpt-ui)
and [app-server documentation](https://learn.chatgpt.com/docs/app-server).

The [official extension list](https://developers.openai.com/plugins/build/extensions)
documents global sidebar and conversation-panel entries. It does not provide
a project-root ellipsis or chat right-click menu contribution point. This
package therefore opens through those supported entries and keeps project
selection within the panel. It does not modify the Codex application bundle.

The native panel always begins unbound and read-only, even when an assistant
previously selected a project. Its bridge creates `isolated: true` and keeps
the returned `controlSessionId` in page memory. Rebind that panel with the
same ID and omit `isolated`. Native isolated sessions cannot start a paired
HTTP helper. An HTTP page cannot use native session IDs or change its binding.

The backend retains at most 16 native sessions, each with a two-hour default
lifetime. Explicit reopen can renew a retained ID; ordinary expired calls are
denied. Creating another session prunes expired IDs, so an unknown/pruned ID
needs a fresh read-only isolated opening. Closing a tab does not guarantee
immediate backend cleanup; process exit closes all retained sessions.

## Select a project through native tools

Mention **.SYSTEMX Control** or invoke `systemx-control` and provide the
containing project directory plus one concrete goal:

~~~text
Use .SYSTEMX Control for /absolute/path/to/my-project.
Select the outer .SYSTEMX root. Open its native control tool read-only,
then show the current objective, relevant tasks, registered agents and
settings. Keep missing and stale information visible.
Use an isolated binding and retain its controlSessionId for later calls.
~~~

For a registered child, name it explicitly. `target` still selects the
directory containing the outer `.SYSTEMX`; `project` selects the named child
under `Projects/NAME/.SYSTEMXP`. Do not infer that choice from the cache or a
previous chat.

For native/model selection, set `isolated: true` on the opening call and keep
its returned `controlSessionId`. Supply that same ID at the top level on every
snapshot, inspection, preview, apply and rebind; omit `isolated` when reusing
it. This keeps parallel chats from sharing a process-default selection. The
default binding is reserved for an explicitly requested paired interface.

One panel's calls retain their order while different isolated panels can make
progress independently. Binding, write mode and preview stores stay per panel;
same-project cooperating writes still use its canonical lock. Queue overload
is reported explicitly. These are server/protocol properties, separate from
the native host's tab placement and visual acceptance.

| Native tool | Purpose |
| --- | --- |
| `systemx_open_dashboard` | Open/bind `{target?, project?, allowWrites?, pairedGui?, isolated?, requestProjects?, controlSessionId?}`. Native/model workflows set `isolated: true` and retain `controlSessionId`. `requestProjects: true` is restricted to a fresh isolated read-only/nonpaired session and prepares catalog IDs without querying the host. |
| `systemx_open_project_panel` | Pure thread/content-tab entrypoint accepting only `{}`. Opens the compact **.SYSTEMX Control** resource without touching any selected scope. |
| `systemx_snapshot` | Refresh the bound scope. Optional `contextOnly: true` returns only in-memory `contextHandoff`/`contextSource`/`controlSessionId` without project reads or hashing. |
| `systemx_preview` | Prepare `{operation, payload}` for `task.create`, `task.update` or `focus.set`, returning a concrete proposal and revision. |
| `systemx_apply` | Apply the still-current, explicitly reviewed `{previewId, expectedRevision}` when the binding allows writes. |
| `systemx_settings_read` | Load the fixed Markdown documents and advanced settings/setup catalogs on demand. |
| `systemx_settings_preview` | Prepare a typed onboarding, agent/BOT, Agenda/access or fixed-document proposal. The first explicitly requested CLI-backed preview can fetch the SHA-pinned public bootstrap. |
| `systemx_settings_apply` | Apply that exact authorized settings proposal after checking its revision and source identity again. |
| `systemx_commands_read` | Read the typed command catalog with `action: "catalog"`, or inspect a catalog-listed read action with `{action, payload}`. The containing project and optional child remain the selected panel's scope. |
| `systemx_request_context` | App-only preparation of a one-use, five-minute workspace handoff request for an isolated read-only panel. Changes only in-memory request state. |
| `systemx_publish_context` | Complete the explicit request using this chat's known project directory and bounded source attribution; binds that panel read-only. |
| `systemx_projects` | App-only native navigation: `read`, `browse`, `inspect`, `save`, `remove`, `request-codex` or memory-only `status`; includes the panel's `controlSessionId`. Inspection accepts `payload: {path}` and returns `folderStatus: {path, state, reason?}` for the exact path. |
| `systemx_publish_projects` | Complete the exact catalog request using local accessible absolute project directories, truthful pinned/active labels, observation time and recent-thread coverage. Saves private catalog metadata without selecting a project. |

The packaged resources are **`ui://systemx/control/rc.1.html`** for global
Control and **`ui://systemx/control/project-rc.1.html`** for the thread
Project tab. Both use the MCP Apps bridge. A native opening returns
`gui: null`. Selected-scope and handoff tools accept a top-level
`controlSessionId`; the pure project-panel launcher accepts only `{}`.
This routing field accompanies the existing arguments rather than appearing
inside an operation's `payload`. Keep the exact returned ID in page memory.

For a separately requested paired interface, call
`systemx_open_dashboard` with `pairedGui: true` and without a native
`controlSessionId` or `isolated: true`. Only then use its returned
`gui.url`, `gui.port` and `gui.expiresAt`. An available `open_in_codex` tool
can open that local URL in a browser tab; otherwise provide the clickable
URL. Do not silently switch from a native panel to the paired browser flow.

## Native and paired verification

The November 16 beta.9 local acceptance run covered new setup, adoption of
an existing application and a genuine published beta.3 → beta.4 managed update.
Custom files and permissions, canonical records and project identities were
checked separately from later authorized test edits. Copied projects with
the same portable ID remained isolated by physical path and panel session.
The beta.10 follow-up addresses saved-form discard warnings; a saved form
retires only its own matching draft, while other document/setup drafts and
failed or partial changes remain protected. Native desktop pixel and click
acceptance still require current-version evidence after reload. Local test
fixtures, logs and receipts stay outside the public template.

The beta.11 follow-up incorporates the beta.10 source reviews. Escape and the
visible Cancel controls retain the same selected project and drafts. Refresh
exposes busy state for the current panel binding; announcements use one live
region, with errors marked assertive. Keyboard skip navigation becomes visible
on focus, narrow task boards stack, and host light/dark selection covers the
advanced controls and dialogs. Setup, subproject, preview and document-refresh
help states the destination and draft behavior in plain language. Canceling a
form also retires its related preview, and conflict messages distinguish a
successful refresh from unavailable readback. Source and
simulated-transport checks do not establish native desktop or assistive
technology acceptance.

The official extension specification establishes desktop global/sidebar,
thread/content-tab and deep-link support. This package advertises the tool
entrypoints, title, icon and UI resource through documented MCP fields;
there is no fabricated app ID or arbitrary toolbar manifest field.

Use a fresh panel to verify the displayed version. An older open panel can
keep its own version and unsaved work. Check the **.SYSTEMX Control** icon
in the chat tab menu at rest, on hover and with keyboard focus. Record
pinned placement, light theme and screen-reader output separately.

| Surface | Current verification boundary |
| --- | --- |
| Native MCP tools | Their protocol and selected-scope operations can be tested independently of a renderer. |
| Native beta.2 panel | MCP Apps render, read-only project selection and reviewed Markdown apply/readback verified after restart. |
| Native beta.11 quick/thread panel | The Mac walkthrough covered switching, draft preservation, fresh setup, adoption and managed update. |
| Native beta.12 quick/thread panel | Markdown save modes passed. One keyboard selection opened a different read-only folder. |
| Native beta.13–14 controls | Added staged folder selection, folder status, the setup shortcut and provider account labels. |
| Native beta.15 on Mac | All four Page links, setup, project switching, draft protection, account isolation and a Markdown save passed. A later dark-theme review found a low-contrast picker icon and secondary text. |
| Beta.16 accessibility preview | Check the painted icon, narrow and wide views, keyboard order, text contrast and composer clearance in the running desktop app. |
| Paired loopback page | A separate explicit interface; its browser checks do not prove native panel rendering. |

See [the official-source and implementation review](RESEARCH.md).

The optional paired helper selects an unused high loopback port. It uses a
session capability in the URL fragment, bearer requests, host/origin checks
and expiry. Its page consumes the fragment into memory, clears it with
`history.replaceState` and uses no browser storage. Keep the capability URL
out of shared records. Reopening that same control session renews its
deadline and revokes its prior page capability and previews. Use the newly
returned URL; other isolated panels retain their own scope.

## Use this conversation's workspace

The **.SYSTEMX Control** thread panel offers **Use this chat’s project**.
Its review dialog clears this panel's selection and write capability before
preparing the request; project records are preserved. It is an explicit handoff:

1. In a read-only native thread panel, request context. The backend returns a
   fresh `requestId` bound to this panel's `controlSessionId`, valid once for
   five minutes.
2. The UI uses `ui/message` with
   `_meta["openai/message"] = {target: "active", send: false}` to prepare an
   editable draft. **The user sends it.** Preparing the draft starts no
   assistant turn automatically.
3. That conversation's assistant calls `systemx_publish_context` with the
   returned IDs and its actual known containing workspace. It uses the
   current chat's directory, not the plugin server/cache working directory.
4. The panel displays the read-only selected scope, source label,
   observation time and bounded observations. While waiting, it polls only
   `systemx_snapshot` with `contextOnly: true` for at most two minutes,
   then reads one full snapshot on completion. Status polling does not call
   a model, read project files or hash the project.
   After automatic checking stops, **Check connection status** can read the
   same still-valid request without preparing or sending another message.

The publication arguments are `controlSessionId`, `requestId`, `target`
and `sourceLabel`, with optional `project`, `threadLabel` and
`observations`. Labels are limited to 120/160 characters; observations are
at most five strings of 300 characters. Send reference facts, never a full
chat transcript, credentials or hidden instructions. A request ID correlates
the handoff; it grants no authority to run unrelated instructions.

Source identity is attributed rather than authenticated. Freshness reflects
the recorded `observedAt` timestamp, not continuous tracking of UI focus.
Changing scope manually cancels an older request. If the assistant has no
known workspace, use explicit project selection instead of guessing.

This button is limited to the dedicated thread resource: global-app messages
belong to that global app's thread and cannot discover another foreground
chat. The public host bridge does not provide a full live chat feed or
automatic focused-workspace tracking. **Project activity** displays canonical
task-history events; task details retain the original evidence references.
These records are distinct from Codex chat events.

When the host advertises model-context attachment support, **Share project
context** sends a compact packet through `ui/update-model-context`: selected
path, scope/revision, objective, task IDs and at most three focused task
summaries. It does not submit a chat message. The thread resource attaches
to its conversation; the global resource attaches to its own app thread.

## Arrange the desktop workspace

The plugin provides compact and Advanced content inside its host container.
The desktop app controls pane placement, tab layout and any pin/dock
behavior. Entry points may open in the host's fullscreen app container even
when their internal layout is compact. Supported inline/fullscreen display
requests do not create a public docking API.

Use the host's layout commands to arrange the view. On macOS,
`⌘⇧B` cycles workspace layout, `⌘⌥B` switches between chat and tabs,
`⌘B` toggles the sidebar, and `⌘/` opens keyboard shortcuts.
Review bindings for the current platform in
[the official desktop commands guide](https://learn.chatgpt.com/docs/reference/commands).
Its **Pin chat** command concerns chats; it does not promise a pinned plugin
app or fixed dock position.

## Start New Project and advanced controls

Open the plugin without a target to enter **Start New Project**. This starts
an unbound control workspace without selecting another project's records. Choose
an existing absolute containing project directory and setup values in the
wizard, prepare a preview, inspect the proposed scope and files, then apply
only the reviewed proposal in a
write-enabled session. The download uses an exact release and SHA-256;
opening the dashboard or reading the catalog does not download or execute a
bootstrap. Current bootstrap provenance is returned by the setup service.

Project intake is written only for a new installation. Adoption preserves
existing project context; it does not replace it with newly supplied facts.
Linked paths, records directories and nested outer installations are refused.
Use an explicitly registered child to work below an existing outer root.

For an adopted project, the control interface provides:

- A task board and reviewed task/focus changes using canonical records.
- Agent and BOT setup through typed role, Alpha, Beta and named BOT operations.
- Agenda options and Access Matrix decisions with catalog-defined choices.
- A fixed Markdown editor for `GLOBAL/CONTEXT.md`, `PLAN/MASTER-PLAN.md`,
  `MEMORY/PROJECT.md` and the ten catalog-listed AUTOBOT references.
- An Easy menu with role cards and typed forms for local event, review, worker,
  BOT, reference, security and coordination workflows.
- A CLI command center exposing those same bounded local controls without
  requiring a terminal or accepting an arbitrary command.
- An installation lifecycle view and a reviewed managed-update workflow that
  retains user records and custom files.

The Markdown editor checks the selected file's current revision and previews
the change. Its allowlist excludes arbitrary paths, `AGENTS.md` and host
instruction files. It does not rewrite the project rules to grant the plugin
authority. Advanced setup and document operations use the settings preview/
apply pair; task changes use the task preview/apply pair.

The settings preview envelope is `{operation, payload}`. The base setup and
canonical-reference operations are listed below. The Easy menu section
summarizes the additional local agent controls; the installed action catalog
is authoritative for their exact fields, defaults and allowed values.

| Operation | Required payload fields | Optional fields and constraints |
| --- | --- | --- |
| `project.create` | `target`, `name`, `purpose`, `outcome` | `audience`, `constraints`; target is an existing absolute containing directory. |
| `project.update` | Empty object `{}` | Managed outer installation only. Preview the pinned source, preserved paths, bootstrap changes, policy transition and external backup; no deletes or downgrade. |
| `document.edit` | `path`, `content`, `expectedSha256` | Fixed allowlist only; UTF-8 content up to 128 KiB. Use the current document's `sha256` from settings read. |
| `roles.init` | Empty object `{}` | Initialize the selected-scope X/Y/Z role records through the canonical command. |
| `alpha.init` | Empty object `{}` | Initialize Alpha and Agenda as reviewed steps. |
| `beta.setup` | Empty object `{}` | Initialize selected-scope Agent Beta records. |
| `bot.add` | `name`, `kind` | `kind` is `bot` or `dot`; name matches `[A-Z][A-Z0-9_]{0,31}`. Omit `provider` or leave it empty; this operation creates local workspaces without provider identity. |
| `beta.assign` | `name`, `task` | Link an existing canonical `TASK-001` reference to an uppercase BOT/DOT name; does not change task status or execute the bot. |
| `beta.access-link` | `name`, `accessDecisionId` | Link an existing reviewed-intent `ACC-001` row; no OS/provider permission grant. |
| `projects.add` | `name`, `kind` | Outer root only. Optional `description`; kind is `general`, `software`, `research`, `operations` or `channel`. Creates an isolated blank `.SYSTEMXP` scope without replacing existing paths. |
| `alpha.request` | `caller`, `purpose`, `inputRevision`, `bots` | Optional `task`; `bots` is a distinct list of up to ten fixed AUTOBOT IDs. Caller is a claimed catalog-listed role, not authentication. |
| `alpha.complete` | `requestId`, `summary`, `responseRevision`, `evidence` | Use the returned `ABR-` request ID and original evidence; response completion does not accept a canonical task. |
| `agenda.roles-upgrade` | Empty object `{}` | Add fixed default-deny roles to a legacy Access Matrix while preserving existing decisions. |
| `agent.register` | `agentId`, `role` | Positive numeric ID such as `agent.2`; records a responsibility without starting a CLI/native worker. |
| `agent.role` | `agentId`, `role` | Change an existing numeric agent's recorded responsibility; preserve its memory and task history. |
| `work.refresh` | Empty object `{}` | Refresh canonical generated task views from current records. |
| `root.init` | Empty object `{}` | Add missing selected-scope ROOT scaffolds through the reviewed runtime. |
| `security.setup` | `accountContext`, `repository`, `reviewScope`, `actorRole`, `secretTarget`, `localSecretStore`, `envHistoryReviewed`, `rotationDecision` | Use the command catalog's enumerated choices. `repository` is an `OWNER/REPO` identifier; no credential values are accepted. |
| `agenda.option` | `id`, `botId`, `state`, `rules`, `reason`, `evidence`, `reviewedAt` | `state` is `include` or `exclude`; `rules` matches the setting's `providerRulesPath`. `include` requires a suitable `accessDecisionId` with reviewed intent. |
| `access.decision` | `id`, `actor`, `resource`, `action`, `environment`, `decision`, `owner`, `evidence`, `reviewedAt` | `decision` is `reviewed-intent`, `denied` or `gap`. Optional `policyRef` and `recheck`; reviewed intent requires a policy reference under canonical validation. |

Agenda IDs use `AGA-001` and access IDs use `ACC-001` with a positive
3–12 digit suffix. Evidence contains 1–16 reference strings, never credentials.
Review timestamps include a timezone, such as `2026-11-06T16:30:00Z`.
Initialize Alpha/Agenda before recording its options or access decisions;
canonical commands validate the actor, catalog and linked decisions again.

For `security.setup`, `accountContext` is `personal` or `enterprise`;
`reviewScope` is `root` or `project`; `actorRole` is `owner`, `operator` or
`guest`; and `secretTarget` is `repository`, `environment` or `none`.
`localSecretStore` is `macos-keychain`, `windows-credential-manager`,
`linux-secret-service` or `none`. `envHistoryReviewed` is `yes` or `no`, and
`rotationDecision` is `rotated`, `needed` or `not-applicable`. These are setup
answers and intent, not an OS/provider permission grant or a successful
credential migration.

Settings read returns `documents` entries with `path`, `content`, `sha256`
and `editable`, plus operation names, catalogs, `commandCatalog`, local
`lifecycle` status and bootstrap provenance.
The tools remain strict: unknown payload fields are rejected. Successful
settings apply can return a partial multi-step result or intake warning;
inspect `complete`, `partial` and `warnings` and refresh the actual records.
Do not infer all setup steps completed merely from a successful transport.

## Easy menu

Select one containing project and root/registered child, then choose **Easy
menu**. Role cards expose actual catalog actions for Agent 0, X, Y, Z, Alpha,
Beta, Agent1 and numeric/subagent records. Agenda/access and project cards keep
related controls together. Search by role or action, open its form, review the
exact target and effects, and apply only with reviewed writes enabled.
Project identity and **Human sessions and daily notes** have their own cards;
their format and action IDs are described below.

The menu includes first-time setup, project selection, task board, fixed
Markdown, managed updates and Worker jobs. It is the simple route to the same
strict backend used by the command center. Missing or unsupported actions are
identified explicitly; a card does not substitute a different operation.

The local action catalog is authoritative for fields, defaults, enum choices
and scope availability. The additional groups are:

| Group | Inspection and reviewed action IDs |
| --- | --- |
| Agent X | `events.add`, `events.schedule`, `events.close`, `events.list`, `events.schedules`, `events.due`, `events.validate` |
| Agent Z | `review.prepare`, `review.answer`, `review.answers`, `review.score`, `review.policy`, `review.list`, `review.request`, `review.report`, `review.compare`, `review.validate` |
| Agent Y | `workers.prepare`, `workers.run`, `workers.stop`, `workers.abandon`, `workers.recover`, `workers.archive`, `workers.jobs`, `workers.job`, `workers.show`, `workers.providers`, `workers.validate`, `workers.archived` |
| Alpha/Beta | `alpha.context`, `alpha.request-status`, `beta.reference-add`, `beta.inspect`, `beta.document-edit`, plus the setup/task/access/request operations above |
| Agent1 | `security.env-inventory`, `security.env-sanitize`, `security.review-template`, `security.review`, `security.review-save`, `security.review-read`, plus setup/check/questions |
| Access Matrix exports | `agenda.workbook-check`, `agenda.workbook-export`, `agenda.csv-export`; generated views are `local/ACCESS-MATRIX-current.xlsx` and `local/ACCESS-MATRIX-current.csv` in the selected scope |
| Agent 0/projects | `coord.request`, `coord.node`, `coord.bind`, `coord.observe`, `coord.card`, `coord.packet`, `coord.records`, `coord.delta`, `coord.roster`, `projects.validate`, `projects.status`, `projects.context`, `projects.refresh`, `onboard.plan`, `onboard.bridge-status`, `onboard.bridge` |

Agent Z's editor retains the fixed 100 ordered answers and evidence. Agent1's
editor loads the selected profile's questions, with All-In-One covering 400.
Unknown or unanswered items remain unknown. Editing answers records supplied
judgments; scoring and validation do not run a model or authenticate evidence.
The structured JSON view is optional. Fixed BOT document actions accept only
README, memory and rules files returned by that BOT's inspection, protected by
their current SHA-256.

Dotenv inventory and sanitization return names only. Sanitization creates or
explicitly replaces the names-only sibling `.env.example` and preserves the
source. It does not upload values, wire a local secret store or rotate a key.

The CSV export accepts `{}` and combines canonical Agenda/access tables and the
complete roster in one UTF-8 file. Table and row columns retain each record's
origin; list cells contain JSON text. Formula-like values are escaped for
spreadsheet use. Exporting changes neither canonical records nor the roster.

## Project identity and human event log

The native catalog exposes these local controls without a terminal:

| Purpose | Read controls | Reviewed mutations |
| --- | --- | --- |
| Portable project identity | `identity.status`, `identity.validate` | `identity.init`, `identity.fork` |
| Human event records | `event-log.list`, `event-log.session`, `event-log.validate` | `event-log.clock-in`, `event-log.clock-out`, `event-log.note` |

Use the installed catalog for the exact typed fields and bounds. Each operation
uses the selected containing project/root or registered child, and a mutation
requires a reviewed writable binding.

For a session, enter the explicit self-reported `actorLabel` in **Clock-in**,
review the proposed record and Apply. To close it, use that opening record's
`sessionId` and `sessionDate`, including when the session crossed midnight.
Daily notes require a note and actor label; attach a note to a session only by
supplying both its ID and opening UTC date. Read or validate the selected date
bucket afterward. The list uses bounded pages rather than loading all project
history into the model.

`SYS_ID/PROJECT.systemx-id` is relative to that scope's `.SYSTEMX` or child
`.SYSTEMXP`. It is a bounded JSON record containing a random 48-character
lowercase hexadecimal project ID: 192 random bits, with a `.SYSTEMX` format
rather than a standard UUID. Copies, backups, moves and preserving updates
retain it. Explicit fork creates a new ID and archives the exact previous
record under `SYS_ID/history/` with its hash and parent relationship. Private
workspace IDs identify local host/path bindings separately.
Fork ancestry is retained and validated. Existing ancestor events stay
historical/read-only rather than being rewritten under the new project ID.

Managed setup/update can add a missing identity through the packaged adapter
without replacing the SHA-pinned public core. Existing project IDs remain
stable. The reusable template has no generated project ID, identity history
or personal event files. An ID provides no authentication, device ownership,
cloud availability or synchronization transport.
Identity inspection creates no files. Malformed identity or child-registry
records block automatic migration and remain available for explicit review.
An otherwise supported manager install/update on a platform without guarded
identity writes can continue with an explicit pending/unsupported migration
warning. It preserves an existing valid ID; it does not qualify automatic ID
generation or native canonical writes on Windows.

Each human event is an immutable `.systemx-event` JSON record under
`EVENT_LOG/YYYY/MM/DD/`. Session closures and attached notes use the opening
UTC-date bucket and retain their own occurrence/recording timestamps. A daily
note can be separate from a clock session. Actor labels and supplied times are
self-reported; this is an explicit activity record rather than trusted
presence or payroll evidence. Multiple incompatible closures after a merge
produce a conflict for review.
Human sessions/notes are separate from Agent X events and due items, and from
Agent Y provider-run receipts.

These controls do not commit or push Git changes. Sharing identity/event files
is a repository-owner choice; keep secrets and private notes out of published
history. A matching project ID on two computers neither moves their files nor
reconciles conflicting records. See [SYS-ID and event-log format](../../docs/SYS-ID-EVENT-LOG.md).

## Provider accounts

Open **Provider accounts** from Easy menu or Advanced in a selected scope.
Create one named BOT or DOT workspace for each account label you want to
distinguish. The reviewed preview shows the canonical `.SYSTEMXB-*`
destination. Existing entries expose their account labels, offer reviewed
task and access links, and open the BOT rules and memory editor. Use labels
without secrets.

The panel offers Codex, GitHub Copilot and Gemini CLI presets, with an
explicit local CLI discovery action. It also offers manual app references
for Meta Muse, Codex Dot and Grok Bot. Use each provider's own app or CLI
to sign in or switch accounts. Discovery checks executable availability.
Agent Y worker support has its own requirements.

## Worker jobs

Prepare a handoff for a canonical task already in progress, choose an installed
Codex/Copilot/Muse CLI, enter the prompt and allowed paths in the native form,
and review the proposed executable identity and base revision. This performs
no provider run. Applying the separate Run proposal launches an owned local
runner in an isolated worktree. The adapter uses locally recorded
origin-tracking refs without Git network access; this is not a claim that the
remote branch remains current. The selected provider can use its own
network/account, and the core can commit allowed local changes. Local mode
enables no remote push or pull request.

The provider must already be installed and authenticated through its own
application. SYSTEMX does not collect credentials. Provider stdout/stderr is
not returned or stored by this adapter; private run receipts contain bounded
status and commit evidence. Registry rows and prepared handoffs do not prove
that a process is running.

Read Worker jobs to inspect the current observation. A stop action sends a
nonce-bound request for that specific run, including after a panel or MCP
reconnection. Its owned supervisor stops the provider process group and records
cleanup evidence; the controller does not kill an unverified PID. The
supervisor also detects controller exit and cleans up a still-running provider
after a controller crash. Requesting stop is not the same as observing its
terminal receipt. Recovery of a stranded GUI run requires matching cleanup
evidence, checks the core channel's owner/state, and repairs the local receipt.
The task and worktree remain available for inspection.

Completed run receipts can be archived through the panel to preserve them and
release the active receipt budget. Archiving does not delete an isolated Git
worktree, clean a remote branch, change canonical task status or accept output.

## CLI command center

Open **CLI command center** in Advanced for the selected project's supported
command catalog. `systemx_commands_read({action: "catalog"})` supplies the same
families, action IDs, field definitions and execution modes. The catalog is
data: reading it does not execute a command, start a provider or enable writes.

Each executable action has fixed input fields. Read actions perform bounded
inspection and return the selected scope, observation time and runtime
provenance. Reviewed actions use the existing settings preview/apply pair.
They show the concrete proposed change and recheck the selected records
before applying it. There is no free-form shell box or arbitrary target-script
execution path.

The fixed reads include Agent 0 status/roster/delta; Alpha references/request
status; Beta status/validation; Agent X events/due items; Agent Y handoff records
and installed CLI names; Agent Z policy; Agenda/access catalogs and table;
Agent1 status, questions and warning-only posture check; session rule hashes;
local service capabilities; child projects; DATA status; and onboarding status.
The catalog supplies exact action IDs and optional bounds such as row limits,
security profile and category. Inspect one needed result instead of loading
every questionnaire, document and roster row into a model conversation.
Recording a request or supplied response uses the fixed AUTOBOT catalog and
retains a bounded selected-reference record; neither performs an LLM call.

Numeric agent registration and role changes create canonical registry records.
Those records may describe a local agent or a native subagent, but they do not
start Codex workers or another provider. The roster distinguishes a recorded
identity from observed running work. Agent1 setup and checks remain advisory;
an unanswered or unavailable check is not a pass or a device-cleanliness
guarantee.

Provider authentication stays with the installed provider application; the
panel does not collect passwords, keys or sign-in codes. Local mode disables
remote PR publication, secret migration and deployment rather than silently
executing them. Keep credential values out of the panel, MCP arguments, task
records and model context. Fixed local worker launch, stop, abandonment and
recovery controls are available in the GUI.

## Update an existing installation

Use **Update & repair** after selecting the containing project root. A
registered child uses its outer installation's shared defaults and cannot
independently update that installation. Lifecycle status is local and does
not fetch a release. The update preview uses the exact public runtime reviewed
for this plugin; it does not execute code from the selected project's mutable
scripts or claim that a moving GitHub branch has been approved.

Review the source version/hash, target, preserved files, proposed bootstrap
changes and backup location before applying. The managed update retains
existing project records, custom directories and settings, adds missing stock
files, and stores versioned defaults. A stock bootstrap refresh is a distinct
reviewed step with retained backups; customized or unrecognized bootstrap
files require manual reconciliation. The workflow does not delete user files.
Its preview reports `add`, `replace`, `preserve`, an empty `delete` array,
`conflicts`, the before/after update policy and `externalBackup`. Existing
auto-update policy is retained; an existing version pin transitions to the
reviewed version only as part of the explicitly reviewed update.

An unmanaged `.SYSTEMX` folder must first be adopted through setup. A source
newer than the reviewed runtime is not downgraded. In particular, this checkout's
development `1.12.0-beta.1` identity does not become public `1.11.0-beta.4`
through the update button. A newer GitHub release becomes executable only after
the plugin's source pin and compatibility have been reviewed and advanced.
Updating a project's core and refreshing the installed Codex add-on are
separate operations.

Update proposals are one-use and revision-bound. Changes to the installation
after preview require a new review. Read `complete`, `partial`, `warnings` and
the returned backup/readback details after apply; a failed later step can
require recovery even when an earlier reviewed step completed. Refresh the
selected project before preparing another change.

The isolated update worker acquires the real manager update lock and canonical
coordination lock, then rechecks the preview revision before backup and the
first installation change. It holds those locks across the reviewed stages.
This serializes cooperating `.SYSTEMX` writers; it does not prevent unrelated
editors from changing files outside that locking protocol.

## Reviewed controls and canonical records

Inspection is read-only by default. A write-enabled binding is an explicit
choice for one authorized scope. Prepare a concrete preview, review the
target/change/revision, and apply that exact proposal. Changed source requires
a fresh preview.

Task and settings previews are one-use, expire after five minutes and bind
the selected records' revisions. Explicitly rebinding a panel clears its
outstanding previews; opening a navigation entrypoint does not replace
another selection. A stale or consumed proposal needs a new review.
Direct registry/generated-view writes recheck their revision under the
canonical coordination lock. CLI-backed record actions perform that check
inside their isolated worker under the reviewed core's real coordination
lock before applying the fixed operation.

Task and focus operations use canonical `.SYSTEMX` validators. Status, owners,
dependencies, acceptance and evidence remain in `WORK/TASKS.json`; current
selection remains in `WORK/FOCUS.json`. Generated status pages and `CURRENT.md`
remain projections. Provider output, a role row or a review score is not
accepted completion.

Agenda and the Access Matrix remain records of reviewed intent. Real
OS/GitHub/cloud/provider rights stay at their actual boundaries. Agent1
findings remain advisory. Keep credential values out of MCP payloads, shared
records and assistant messages.

Role and BOT initialization requires its own reviewed setup operation.
Recorded roles do not start provider workers, authenticate accounts, install
a background daemon or publish an application. Public template seeds stay
blank; exercise writes in an adopted project or a disposable fixture.

## Package and development

~~~text
Codex/
├── plugin.json                    Portable identity and presentation
├── mcp.json                       Local stdio MCP launch
├── .codex-plugin/plugin.json       Compatibility fallback
├── skills/systemx-control/        Selection and reviewed-control workflow
├── assets/icon.png                Off-white base icon with charcoal keyline
├── assets/icon-light.png          Paired browser PNG favicon
├── assets/icon-dark.png           Optimized dark-theme composer/logo bitmap
├── assets/toolbar.svg             Monochrome 20 px MCP navigation icon
├── server.py                      MCP entry point
├── control.py                     Bounded canonical record adapter
├── navigation.py                  Private recent/saved folders/catalog and bounded browsing
├── settings.py                    Typed setup and settings controls
├── commands.py                    Typed local CLI action catalog and controls
├── recipes.py                     Fixed selected-reference/BOT/child CLI builders
├── agent_records.py               Reviewed Agent X events and Agent Z answers/reports
├── project_records.py             Portable identity and reviewed human event records
├── workers.py                     Owned local worker lifecycle and nonce-bound stop
├── references.py                  BOT documents, Agent1 answers and workbook/CSV controls
├── coordination.py                ROOT records, scoped project and onboarding controls
├── creation.py                    Guarded first-run installation and adoption
├── lifecycle.py                   Preserving managed-installation updates
├── runtime.py                     SHA-pinned opt-in bootstrap
└── web/                           Paired and packaged control interface
~~~

The two manifests use `assets/icon.png` for the base logo and composer icon
and `assets/icon-dark.png` for dark backgrounds. The base symbol is off-white
with a charcoal outline. The 1024 × 1024 images follow the
[package icon guidance](https://developers.openai.com/plugins/deploy/submission).
Both native tools and the server advertise the outlined PNG by default
and the off-white 20 px vector on dark surfaces. The browser-only charcoal
favicon is excluded from this list. Codex controls the menu, pinned state,
keyboard model and any tint it applies.

The paired browser page advertises a versioned SVG favicon from that same
glyph. Its appearance media query selects charcoal for light backgrounds and
off-white for dark backgrounds; the PNG route remains available for callers
that request it explicitly. Native MCP resources keep their host presentation.

The brand family began as a 1254 px Imagegen concept. Its geometry was then
reconstructed as vectors and rasterized to true 4096 px masters in the external
provenance archive; those are not native 4K AI outputs. Only optimized
production PNGs belong in this package.

These three versions describe different artifacts:

| Artifact | Current identity | Meaning |
| --- | --- | --- |
| This Codex add-on | `0.1.0-rc.1` | Plugin interface and adapter release. |
| Template in this checkout | `1.12.0-beta.1` | Current development template identity; not a claim of public release. |
| Bootstrap used by advanced CLI-backed setup | Public `v1.11.0-beta.4` | Retained, SHA-pinned executable runtime; it does not silently track the development checkout. |

The bootstrap archive SHA-256 is
`3bf57ef2938815e801c7ca2959c8d9814f952f9a7e2ff8fa39b32fe79fc927de`.
Its source cache is verified before execution. An updated template or plugin
version does not advance this pin automatically. Selected-project helper
compatibility is also pinned; an unsupported helper revision is refused
until reviewed.

The MCP host runs the equivalent of:

~~~bash
python3 -I -B /installed/plugin/root/server.py mcp --stdio
~~~

That is a protocol process; standard output is reserved for MCP messages.
`${PLUGIN_ROOT}` resolves the installed package root and never selects a
project implicitly. Root `plugin.json`, `mcp.json` and `skills/` are canonical.
The compatibility manifest matches the same identity and components. Current
hosts use the entire inline `extensions.com.openai` object in preference to
the fallback rather than merging them.

To launch the paired interface directly for an explicit project, run:

~~~bash
python3 -I -B .SYSTEMX/Plugin/Codex/server.py gui --target /absolute/path/to/project --port 0
~~~

Add `--project NAME` for an explicitly selected registered child, and
`--allow-writes` only for authorized changes. `--port 0` requests an unused
port; use the URL printed by that process. Stop this process to end its
local session. This direct launch does not register or install a Codex plugin.

Omit `--target` to open Start New Project. Add `--allow-writes` for an
authorized setup apply. The default port allocation stays in the high
49152–65535 range and leaves occupied ports and their processes untouched.

## Disable or remove

Disable the plugin in the client's plugin browser. Uninstall through a
compatible CLI with:

~~~bash
codex plugin remove systemx-codex@systemx-addons --json
~~~

This removes the installed add-on rather than an adopted project's records.
Marketplace removal is separate and can affect other add-ons later exposed by
the same source:

~~~bash
codex plugin marketplace remove systemx-addons --json
~~~

## Publication and compatibility

This is a local-first beta add-on. Local/repo marketplace development is
separate from workspace or public directory publication. Current public
submission of local MCP plugins requires approved partner/organization
access. No universal-directory listing or public approval is implied.

Codex is this edition's implementation target. Other adapters belong to their
own reviewed packages in the shared Plugin layout.
See [source references and the read-only CLI observation](RESEARCH.md).
