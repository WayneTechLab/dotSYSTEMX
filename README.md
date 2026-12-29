# .SYSTEMX

<img src="docs/assets/systemx-logo.png" alt=".SYSTEMX logo: a branching folder beside the uppercase wordmark" width="480">

**Portable project context, memory, and coordination for work with AI assistants.**

`.SYSTEMX` keeps a project's objective, plan, task state, evidence, and next step
in a reviewable folder. People and authorized tools maintain those records so
another session can understand the work and continue from an explicit checkpoint.
The format is stack-neutral: it does not require a particular AI model, editor,
application framework, or cloud provider.

**Development source:** `1.12.0-beta.1` (unreleased) · **Python package metadata:** `1.12.0b1`

**Latest published software:** `1.11.0-beta.4`. The pinned installation examples
and white paper below refer to that reviewed public release.

[Use this template](https://github.com/WayneTechLab/dotSYSTEMX/generate) ·
[Getting Started Easy Mode](https://github.com/WayneTechLab/dotSYSTEMX/wiki/Getting-Started-Easy-Mode) ·
[First-time setup](https://github.com/WayneTechLab/dotSYSTEMX/wiki/First-Time-Setup) ·
[Getting Started](https://github.com/WayneTechLab/dotSYSTEMX/wiki/Getting-Started) ·
[Agent 0 and subagents](https://github.com/WayneTechLab/dotSYSTEMX/wiki/Agent-0-and-Subagents) ·
[Agent 0 roster](docs/agent-0-roster.md) ·
[Manual](https://github.com/WayneTechLab/dotSYSTEMX/wiki) ·
[Current release report](docs/RELEASE-REPORT.md) ·
[White paper](.SYSTEMX/MEDIA/White-Paper/SYSTEMX-White-Paper.pdf) ·
[Complete synergy map](https://github.com/WayneTechLab/dotSYSTEMX/wiki/Synergy-Map) ·
[Current visual guide](#current-visual-guide)

> **BETA — USE AT YOUR OWN RISK.** The format may change and is provided without
> warranty. Review and pin a release, keep recoverable backups, and validate the
> result in your own project. Template checks do not certify an application or
> process as production ready. Read the
> [release policy](https://github.com/WayneTechLab/dotSYSTEMX/wiki/Release-Policy)
> and [version history](https://github.com/WayneTechLab/dotSYSTEMX/wiki/Versions-and-Changelog).

This beta includes opt-in Agent Beta BOT/DOT workspaces, Agent1 advisory
security checks, Agent Alpha Agenda settings with stock definitions, and
default-deny role rows and decision rules in the Access Matrix. Existing
projects retain their adopted files and update policy; a
template update does not start an agent or service or upload a secret.

## Codex plugin development preview

The first optional host adapter lives at [`.SYSTEMX/Plugin/Codex`](.SYSTEMX/Plugin/Codex/README.md).
Component `0.1.0-rc.1` packages thirteen MCP tools. Open **.SYSTEMX Control**
from the Sidebar or as a Project tab in a conversation.
Both begin read-only with explicit project selection and no HTTP listener.
Expand **Select project** or **Switch project** in any view. Check the full
folder path, then choose **Open read-only**. Use **Project access** to select
a registered subproject or allow reviewed changes. In narrow panels, **Sections**
opens the navigation list and Escape closes it.
The folder indicator reports whether `.SYSTEMX` exists. Choose
**Add .SYSTEMX** when the folder has no installation to open reviewed setup
for that folder.
An inline folder browser, three private saved-directory slots, up to ten recent
explicit selections and an observed Codex project list make selection easier
without putting user paths in the template. The newest recent selection can
prefill a suggestion; reconnecting remains explicit. Catalog refresh uses a
reviewed draft and a bounded host observation;
project pins and recently active work remain distinct from desktop focus.
Advanced controls expand inside the current pane. An explicit thread-context
handoff prepares an editable draft for the user to send; its result identifies
the context source and freshness. Project activity comes from canonical
records rather than a complete chat feed. An optional paired GUI uses a high
loopback port only when requested.

**Navigation in rc.1.** Refresh keeps the current section open. Search the
Easy menu for a provider, permissions, backup or Markdown, even before
selecting a folder. If the panel cannot verify a project it disables
editing until you retry verification or reconnect through Project access.

**Accessibility preview (beta.16).** The picker now offers an off-white
icon with an outlined fallback. The panel separates status labels and values,
wraps folder paths and keeps the picker clear of keyboard focus. Check the
[desktop verification notes](.SYSTEMX/Plugin/Codex/README.md#choose-a-folder-without-leaving-the-panel)
before relying on the current host appearance.

**Native macOS acceptance (December 4, 2026).** Add-on `0.1.0-beta.15`
passed all four dotSYSTEMX Page links and the full native walkthrough.
Reviewed setup completed for an empty folder and an existing codebase.
Project switching selected the exact folder and preserved an unsaved draft
when the switch was canceled. Three mock provider records remained scoped
to the test project. Independent disk verification confirmed the expected
Markdown bytes and original mode `0640`, preserved both custom files and
their modes, and found zero unexpected fixture changes.
[Native acceptance and browser compatibility](https://github.com/WayneTechLab/dotSYSTEMX/wiki/Codex-Plugin-Native-Acceptance).

The CLI command center provides typed local inspections and reviewed agent,
BOT/DOT, AUTOBOT and child-project controls. Register numeric worker or subagent
records, review security setup, link a BOT to a canonical task or reviewed
access decision, and keep the existing role boundaries. The Easy menu groups event/schedule management, local worker jobs, review answers,
BOT documents, security questionnaires and coordination controls by agent.
**Provider accounts** groups named BOT/DOT references and on-demand local CLI
discovery. See the [Slack-first BOT Chat design](docs/codex-bot-chat.md) for
planned channel and thread controls.
Local mode keeps remote publication and secret migration unavailable.
Update & repair selects an exact checksum-verified GitHub release, preserves
custom project files and settings, and records a verified external backup of
replaced stock bootstrap files. It refuses customized bootstrap conflicts and
downgrades. The native add-on uses local stdio and needs no hosted service.

The development format also adds a portable, random 48-character project ID in
`.SYSTEMX/SYS_ID/PROJECT.systemx-id` and immutable human session/daily-note
records in `.SYSTEMX/EVENT_LOG`. Setup and managed updates initialize absent
identities without replacing valid existing IDs. Copies retain the project ID;
private workspace IDs and isolated native panels distinguish checkouts. These
formats identify and reconcile work; they do not transfer files or grant access.
See [project identity and human sessions](.SYSTEMX/docs/SYS-ID-EVENT-LOG.md).

Use the [Codex plugin guide](docs/codex-plugin.md) for the exact native entry
link, local installation, project selection, and reviewed task/settings
controls, capability boundaries, and native layout shortcuts. The plugin does
not assign left/right/bottom docking or automatically discover the desktop's
focused project. The documented public extension API does not provide project
ellipsis or chat right-click menu contributions. The base icon now uses an
off-white symbol with a charcoal keyline for hosts that ignore its optional
dark variant. Fully quit and relaunch the desktop app after installing or
refreshing local plugin files, then start a new chat. Native beta.2 panel
rendering, explicit selection and reviewed Markdown apply were verified;
the current component's shared selector, draft handling, expanded controls
and icon painting require their own native readback.

This development preview adds no Chrome or VS Code extension. Their future
adapter slots are recorded in the [addon catalog](.SYSTEMX/Plugin/README.md).
The public template's project records remain blank; installing a plugin is
separate from selecting a project or authorizing a change.

## Add the folder to a project

Start with [Getting Started Easy Mode](https://github.com/WayneTechLab/dotSYSTEMX/wiki/Getting-Started-Easy-Mode)
for a no-command folder workflow, a paste-ready assistant prompt, and optional
pinned CLI setup for macOS, Linux, and Windows.

The canonical name is exactly **`.SYSTEMX`**, including the leading dot and
uppercase letters. Install it inside the containing project directory. New
installations pin the selected defaults and use manual updates.

The optional command tools require **Python 3.9+** and use its standard library.
Reading the documents requires no Python process. Git is needed for the
Git-based package installation below. Your chosen app, IDE, or CLI supplies
models, execution tools, credentials, and permissions separately.

On macOS or Linux, run this from the containing project directory:

```bash
python3 -m venv "$HOME/.venvs/dotsystemx"
"$HOME/.venvs/dotsystemx/bin/python" -m pip install \
  "git+https://github.com/WayneTechLab/dotSYSTEMX.git@v1.11.0-beta.4"
systemx() { "$HOME/.venvs/dotsystemx/bin/python" -I -B -m systemx "$@"; }

systemx first-run --target "$PWD" --profile project --version 1.11.0-beta.4
systemx first-run --target "$PWD" --profile project --version 1.11.0-beta.4 --apply
systemx status --target "$PWD"
systemx run --target "$PWD" --offline -- validate
systemx run --target "$PWD" --offline -- onboard plan
```

Inspect the preview before applying it. This short example selects an exact
release without an independent archive pin. For a SHA-256-pinned remote install,
obtain the exact release's **codeload tag ZIP** digest through a separately trusted
record and supply `--archive-sha256`. That digest differs from a folder-only
release archive's checksum. The
[installation guide](https://github.com/WayneTechLab/dotSYSTEMX/wiki/Installation-and-Updates)
explains verification, existing-installation migration, and recovery.
The read-only onboarding plan lists optional provider entry points and Agent1
security setup questions for this exact project. A provider name in that
catalog does not install, sign in, or run the provider.

For [Windows PowerShell](https://github.com/WayneTechLab/dotSYSTEMX/wiki/First-Time-Setup),
a reviewed folder copy, or [chat and Drive profiles](https://github.com/WayneTechLab/dotSYSTEMX/wiki/Getting-Started),
follow the corresponding setup instructions. A URL alone does not grant file
access or make a chat's records persist.

Read [.SYSTEMX/START-HERE.md](.SYSTEMX/START-HERE.md), then fill in only known
project facts. Define one accepted outcome and one bounded task before expanding
the plan. The [new-chat setup prompt](https://github.com/WayneTechLab/dotSYSTEMX/wiki/New-Chat-Setup-Prompt)
and [daily workflow](https://github.com/WayneTechLab/dotSYSTEMX/wiki/Daily-Workflow)
provide complete adoption and resume examples.

## Keep one authority for work

| Record | Responsibility |
| --- | --- |
| `.SYSTEMX/GLOBAL/CONTEXT.md` | Objective, audience, agreed facts, constraints, and source references |
| `.SYSTEMX/PLAN/MASTER-PLAN.md` | Outcomes, milestones, dependencies, and acceptance criteria |
| `.SYSTEMX/WORK/TASKS.json` | Canonical task status, ownership, dependencies, and completion evidence |
| `.SYSTEMX/WORK/FOCUS.json` | Selected current objective and existing task IDs |
| `.SYSTEMX/MEMORY/PROJECT.md` | Reviewed facts and useful checkpoints |
| `.SYSTEMX/AGENTS/<id>/MEMORY.md` | A worker's scoped observations and handoff |
| `.SYSTEMX/GLOBAL/ACCESS-MATRIX.json` | Default-deny role catalog and optional reviewed access decisions; no external grant |
| `.SYSTEMX/GLOBAL/ACCESS-MATRIX.xlsx` | Five-sheet stock view of role defaults, Agenda settings, decision rules, and Agent 0 roster; JSON is authoritative |
| `.SYSTEMX/GLOBAL/ACCESS-DECISION-RULES.json` | Stock decision outcomes, required fields, and review rules; no project decision |
| `.SYSTEMX/AUTOBOT/AGENDA-SETTINGS.json` | Stock context-setting values and safe defaults for the ten AUTOBOT references |
| `.SYSTEMX/GLOBAL/ACCESS-MATRIX.md` | Access intent, gaps, and evidence guidance |
| `.SYSTEMX/PLAN/MAP.md` | Optional source locations, interfaces, and system boundaries |

`WORK/TASKS.json` generates the TODO, WORKING-ON, BLOCKED, REVIEW, DONE, and
CANCELLED views. Plans, memory, event records, reviews, and external task lists
do not create competing task ledgers. A typical task moves from `todo` through
`in_progress` and `needs_review` to accepted `done`, with original evidence and
Agent 0 or user review.

The reusable project records start blank. They do not contain an application's
features, a private backlog, provider credentials, or inherited project history.
See the [task workflow](https://github.com/WayneTechLab/dotSYSTEMX/wiki/Task-Workflow)
and [standard format](https://github.com/WayneTechLab/dotSYSTEMX/wiki/Standard-Format).

## Coordinate people, workers, and tools

| Role | Supported responsibility | Boundary |
| --- | --- | --- |
| Agent 0 | Plan, assign scope, resolve dependencies, integrate results, and record acceptance | A coordinator role; the host provides its model and tools |
| Agent X | Record events, original times, revisions, evidence, and due items | Tracks schedules without executing jobs |
| Agent Y | Carry an authorized task to one selected installed CLI in an owned Git worktree, with optional draft PR handoff | Separate context and permissions; acceptance, merge, and cleanup remain distinct |
| Agent Z | Present a versioned policy of 100 questions in ten categories and score supplied answers | Does not perform the checks or grant acceptance |
| Agent Alpha | Route explicit requests to selected AUTOBOT reference detail | Separate from the ten reference functions; starts no model |
| Agent Beta | Record named BOT/DOT workspaces and optional online identity references | Starts no provider or background process |
| Agent1 | Review security and access with advisory All-In-One checks | Opt-in `agent.1`; findings do not block by default or prove a host clean |

The public seed registry contains Agent 0 only. Role initialization adds blank
records without starting processes or granting permissions. Native subagents
come from the chosen app or IDE. Assign useful independent work with distinct
write scopes, serialize shared-record updates, and verify combined results.
The available host capacity determines concurrency.

Agent 0 can inspect the selected role and instance roster without starting a
worker: `bash .SYSTEMX/SYSTEMX.sh root roster` from the containing project
directory. The [installable roster guide](.SYSTEMX/docs/AGENT-0-ROSTER.md)
explains source records, setup commands, and access boundaries. Multiple
external CLI programs may be installed, but Agent Y selects one verified
provider per bounded task. `bash .SYSTEMX/SYSTEMX.sh agent-y providers` detects
installed names only; authentication and permissions must be checked at the
chosen provider. The installed `systemx` command manages template lifecycle,
while GitHub CLI `gh` serves repository and PR operations.
The [provider onboarding guide](.SYSTEMX/docs/CLI-TOOLS.md#first-time-provider-and-credential-plan)
separates Codex CLI, IDE, SDK, and dot; Muse Code and personal Muse; Grok Build
and Grok Bot; and Kiro CLI, IDE, Web, and AWS account tooling. It also lists
six documented third-party CLI choices: Claude Code, OpenCode, BLACKBOX AI,
Gemini CLI, Cursor Agent, and Aider. `onboard plan` asks which surface and
credential consumer a project intends to use; those choices start unset, and
it starts no provider. A selected consumer proposes a new credential class
but creates no key. Only Codex CLI, Copilot CLI, and Muse Code have built-in
Agent Y task adapters in this beta. The Muse adapter is source-tested, with
live account and worktree trust still unverified. Other coding CLI entries
remain discovery and manual setup paths pending adapter review.
`onboard bridge` can preview a
short project-root `AGENTS.md` pointer to `.SYSTEMX/AGENTS.md` and only creates
it with an explicit, digest-guarded apply when the root file is absent.

The optional [Agent Beta, Agent1, and Agenda guide](docs/agent-beta-security-agenda.md)
defines the selected-scope records and commands. GitHub Actions secrets are
for workflow runtime and cannot be linked into a local `.env`. Agent1 separates
GitHub secret metadata and authorized upload from local credential handling;
the Access Matrix documents reviewed intent without granting permissions. A
read-only stdio session can be started explicitly and ends with its parent.
The [Agent 0 direct I/O guide](.SYSTEMX/docs/TOOLCHAIN-IO.md) gives a fixed
JSON-lines pipe example for CLI or IDE-owned processes and a separate guarded
CLI write route. It is not a native MCP, ACP, or IDE chat integration.
For an explicit repository or environment secret set, the CLI checks the
active GitHub account's repository admin permission before hidden input, then
reads back only name/scope metadata. A configured guest label is descriptive;
verified guest admins can proceed. Organization secret writes and local vault
delivery are outside this beta command.

On native Windows, Agent1's metadata-only first setup, status, questions, and
warning-only check remain available. Dotenv inventory/sanitization/migration,
`review --answers`, and changing an existing setup record fail closed because
their required anchored file-handle operations are unavailable. See the
[platform and setup limits](docs/agent-beta-security-agenda.md#session-and-platform-status)
before using those workflows.

The checked-in five-sheet XLSX shows stock default-deny roles, setting and
decision-rule definitions, and the Agent 0 roster. `agenda catalog` reads the
fixed Agenda and decision-rule definitions;
the selected `AUTOBOT/AGENDA.json` `options` and Access Matrix `decisions`
arrays still start empty. With no Agenda option, the stock state is `unset`:
nothing is included automatically. `exclude` records an explicit reviewed
choice. `agenda workbook-export` creates a revision-guarded, current
spreadsheet under an adopted scope's ignored `local/` directory. JSON options
and decisions remain authoritative.

From the containing project directory, inspect the catalog and active scope:

```bash
bash .SYSTEMX/SYSTEMX.sh agenda catalog
bash .SYSTEMX/SYSTEMX.sh agenda status
bash .SYSTEMX/SYSTEMX.sh agenda workbook-export
```

On Windows, use `pwsh -File .SYSTEMX/SYSTEMX.ps1 agenda catalog`. Preview a
real `agenda decision-add` or `agenda set` with the selected scope's current
revision; repeat the reviewed command with `--apply` only after checking its
proposed row. The [settings and access guide](.SYSTEMX/docs/ACCESS-AND-MAP.md)
lists the required fields and the boundary between recorded intent and actual
provider permissions.
Agent Beta can attach a same-actor reviewed decision to an existing BOT/DOT
record through `agent-beta access-link` after a combined record/matrix revision
check; the link leaves the workspace offline and grants no external access.
The `session-settings` command returns one bounded read-only packet of selected
role status, Access Matrix revisions, and canonical Rules file paths and hashes
for an IDE or harness; it exposes no rule text or credentials. Use
`session-settings --compact` to receive a rule count and revision digest instead
of individual paths and hashes when a short status packet is enough.

Agent Y's provider does not inherit the app chat automatically. Its selected
executable is pinned at preparation and checked before execution. PR publication
requires task opt-in; Agent Y has no merge command. A Git worktree, path check,
or PR gate is a workflow control, not an operating-system sandbox. Consult the
[Agent Y manual](https://github.com/WayneTechLab/dotSYSTEMX/wiki/Agent-Y)
before enabling that lane. A target repository's workflows and webhooks may run
when a branch or PR is published; their authorization, cost, and effects remain
part of that project's operation.

For complete role guidance, use the
[Agent 0](https://github.com/WayneTechLab/dotSYSTEMX/wiki/Agent-0-and-Subagents),
[Agent X](https://github.com/WayneTechLab/dotSYSTEMX/wiki/Agent-X), and
[Agent Z](https://github.com/WayneTechLab/dotSYSTEMX/wiki/Agent-Z) manuals.

## Select scope and detail explicitly

**ROOT** adds optional internal rules, milestone structure, plan links, and
bounded tool cards. It binds saved harness or bot observations to existing
canonical task IDs and reports a read-only delta. Agent 0 uses actual authorized
tools to reconcile affected state and records a fresh readback. Matching saved
observations do not establish continuous synchronization, and tool cards do not
execute automatically. Read [SX-RULES](.SYSTEMX/ROOT/SX-RULES.md),
[SX-MILESTONE](.SYSTEMX/ROOT/SX-MILESTONE.md), and the
[ROOT manual](https://github.com/WayneTechLab/dotSYSTEMX/wiki/ROOT-Planning-and-Task-Delta).

**AUTOBOT** supplies ten on-demand reference functions for design, purpose and
voice, memory, rules, research, brand, media, design tokens, data, and archives.
Agent Alpha selects a bounded subset; matching unchanged requests can reuse
retained results. These documents are reference material, not ten running models
or another task ledger. Project-owned brand, font, media, and CSS references
remain generic until deliberately populated. See [AUTOBOT](.SYSTEMX/docs/AUTOBOT.md).

**DATA** holds local temporary inputs, large files, imports, research, assets,
exports, caches, and archives. Supplied Git rules ignore payloads by default.
Ignore rules do not encrypt data, remove tracked files, control cloud sharing,
or authorize uploads. Pointers do not automatically ingest payloads. Inspect
adopted settings with the [DATA tools](.SYSTEMX/docs/DATA.md).

**SYSTEMX PROJECTS** provides named `.SYSTEMXP` records under one outer
installation. Each child owns its context, plan, tasks, memory, and evidence,
while sharing reviewed outer tools and defaults. Select the child explicitly:

```bash
systemx projects --target "/path/to/workspace" -- add Project-A --kind software
systemx projects --target "/path/to/workspace" -- add Project-A --kind software --apply
systemx projects --target "/path/to/workspace" -- context --project Project-A --agent agent.0
```

Creation previews before `--apply`. The target is the containing workspace,
not the child `.SYSTEMXP` folder. Do not nest another `.SYSTEMX` inside it.
See [SYSTEMX PROJECTS](https://github.com/WayneTechLab/dotSYSTEMX/wiki/SYSTEMX-Projects)
and the [CLI and tools guide](.SYSTEMX/docs/CLI-TOOLS.md).

Records can live in a repository, local directory, accessible saved attachment,
or locally synchronized Drive folder. Existing authorized clients or connectors
provide transport. Use one cooperating writer per scope and verify revisions
before switching sessions; a local lock is not a distributed lock.

## Current visual guide

The [complete synergy map](https://github.com/WayneTechLab/dotSYSTEMX/wiki/Synergy-Map)
is the newest detailed engineering companion: **49 system blocks, 120 directed
connections, and 92 vector icon instances** on a native **7680 × 4320** canvas.
It follows inputs, selected scope/context, Agent 0 coordination, specialist
roles, tools/processing, original evidence, accepted outputs, and feedback.

[![Complete .SYSTEMX synergy map: seven stages connect input signals, canonical records, Agent 0, specialist roles, tools, evidence, delivery and continuity. Open the guide for the full-resolution and interactive versions.](https://github.com/WayneTechLab/dotSYSTEMX/releases/download/media-synergy-map-v1.0/SYSTEMX-Synergy-Map-Preview.jpg)](https://github.com/WayneTechLab/dotSYSTEMX/wiki/Synergy-Map)

[Download the interactive package](https://github.com/WayneTechLab/dotSYSTEMX/releases/download/media-synergy-map-v1.0/SYSTEMX-Synergy-Map-Package.zip),
extract it, and open `SYSTEMX-Synergy-Map.html` in a browser to trace each block's
inputs and outputs, inspect paths/commands, search the catalogs, and follow
three worked routes. The offline viewer includes all 400 Agent1 questions,
100 Agent Z questions, and twenty provider/navigation targets. GitHub provides
the HTML as a download; it does not run the interactive viewer inside the wiki.

[Full 8K PNG](https://github.com/WayneTechLab/dotSYSTEMX/releases/download/media-synergy-map-v1.0/SYSTEMX-Synergy-Map-8K.png) ·
[Editable SVG](https://github.com/WayneTechLab/dotSYSTEMX/releases/download/media-synergy-map-v1.0/SYSTEMX-Synergy-Map.svg) ·
[Connection reading guide](https://github.com/WayneTechLab/dotSYSTEMX/releases/download/media-synergy-map-v1.0/SYSTEMX-Synergy-Map-Reading-Guide.md) ·
[Media release and checksums](https://github.com/WayneTechLab/dotSYSTEMX/releases/tag/media-synergy-map-v1.0).
Local synchronization, generated views, references, selected external actions,
review, and rework have separate labeled connection types. This companion
examines the beta.4 source; software remains `1.11.0-beta.4` and the white paper
remains edition 2.2.

### Canonical template graphics

The beta.3 current set has **twelve distinct SVGs**: four system maps, one detailed
graphic for each of seven agent roles, and one combined atlas assembled after
the individual guides. Each agent graphic shows its folder, example prompt,
CLI route, process flow, and boundary. Exact vector labels remain selectable
on the 7680 × 4320 canvas; the generated illustration inside has its own native
resolution. See the [full text alternative](.SYSTEMX/MEDIA/Reference/visual-guide.md)
and [media library](docs/media/README.md) for reading order and provenance.

[Open the canonical combined atlas](.SYSTEMX/MEDIA/Infographics/systemx-atlas.svg) ·
[Atlas text alternative](.SYSTEMX/MEDIA/Reference/visual-guide.md#combined-atlas)

For print or offline review, the [beta.3 8K PNG export pack](https://github.com/WayneTechLab/dotSYSTEMX/releases/download/v1.11.0-beta.3/dotsystemx-1.11.0-beta.3-current-graphics-8k.zip) contains all twelve current images, a source-bound manifest, checksums, and the text alternative. It is a release download, not a second source copy in this template.

| System map | Focus |
| --- | --- |
| [1. Architecture](.SYSTEMX/MEDIA/Infographics/systemx-map-architecture.svg) | Selected root and child scopes, context, plan, canonical tasks, and focus |
| [2. Task and evidence cycle](.SYSTEMX/MEDIA/Infographics/systemx-map-task-cycle.svg) | Agent 0 coordination, optional X/Y/Z work, ROOT observations, and owner acceptance |
| [3. Governance records](.SYSTEMX/MEDIA/Infographics/systemx-map-governance.svg) | Agent Alpha/Agenda, default-deny Access Matrix, offline Beta records, and Agent1 advice |
| [4. First run and toolchain](.SYSTEMX/MEDIA/Infographics/systemx-map-onboarding.svg) | Explicit setup, local DATA, host CLI/stdio I/O, and release versus deployment |

| Agent guide | One current detailed graphic |
| --- | --- |
| Agent 0 | [Coordinator and roster](.SYSTEMX/MEDIA/Infographics/systemx-agent-0.svg) |
| Agent X | [Events and time](.SYSTEMX/MEDIA/Infographics/systemx-agent-x.svg) |
| Agent Y | [Selected CLI handoff](.SYSTEMX/MEDIA/Infographics/systemx-agent-y.svg) |
| Agent Z | [Evidence review](.SYSTEMX/MEDIA/Infographics/systemx-agent-z.svg) |
| Agent Alpha | [AUTOBOT and Agenda](.SYSTEMX/MEDIA/Infographics/systemx-agent-alpha.svg) |
| Agent Beta | [Named BOT/DOT workspaces](.SYSTEMX/MEDIA/Infographics/systemx-agent-beta.svg) |
| Agent1 | [Security and access advice](.SYSTEMX/MEDIA/Infographics/systemx-agent-1.svg) |

The illustrations explain source behavior, not a live provider connection,
installed MCP/ACP extension, device-clean finding, permission grant, or
deployment. The [asset record](.SYSTEMX/MEDIA/Reference/ASSETS.json) separates
source-art resolution from the vector export size. Earlier four-part JPEGs,
beta.1 diagrams, role cards, and detail sheets remain in the
[immutable beta.2 source archive](https://github.com/WayneTechLab/dotSYSTEMX/tree/v1.11.0-beta.2/.SYSTEMX/MEDIA/Infographics)
and the verified external media archive; they are no longer current embeds.


## Current beta video guide

[Watch .SYSTEMX Beta.4 — The Complete Project Workflow on YouTube](https://www.youtube.com/watch?v=uCJ_o-3BsRg) ·
[Film guide and chapter map](https://github.com/WayneTechLab/dotSYSTEMX/wiki/Beta-Video-Guide) ·
[Media edition 2.0 and verified downloads](https://github.com/WayneTechLab/dotSYSTEMX/releases/tag/media-beta-explainer-v2.0).

The **10:55 4K film** follows one fictional task through first-run setup,
canonical task and evidence records, seven agent roles, Agenda and Access
Matrix defaults, Agent1 advice, and host-owned CLI/IDE routes. It opens with a
Blender folder sequence, reuses the original four system maps as full-screen
source views, and moves into readable commands and animated process details.
Eleven chapters and 133 English caption cues accompany the narration.
[Read the descriptive transcript](https://github.com/WayneTechLab/dotSYSTEMX/releases/download/media-beta-explainer-v2.0/SYSTEMX-Beta-Product-Film-Descriptive-Transcript.md) or
[download English captions](https://github.com/WayneTechLab/dotSYSTEMX/releases/download/media-beta-explainer-v2.0/SYSTEMX-Beta-Product-Film.en.srt).

The film’s original [8K engineering master map](https://github.com/WayneTechLab/dotSYSTEMX/releases/download/media-beta-explainer-v2.0/SYSTEMX-Master-Map-8K.png) is a separate
media companion with [editable SVG](https://github.com/WayneTechLab/dotSYSTEMX/releases/download/media-beta-explainer-v2.0/SYSTEMX-Master-Map.svg) and
[reading-order text](https://github.com/WayneTechLab/dotSYSTEMX/releases/download/media-beta-explainer-v2.0/SYSTEMX-Master-Map-Text.md). It connects the work loop, exact files,
seven roles, governance, and returned evidence. The twelve canonical template
graphics retain their beta.3 art provenance. For the expanded 49-block
companion and searchable connection tracing, use the [synergy map](https://github.com/WayneTechLab/dotSYSTEMX/wiki/Synergy-Map).

The film explains the immutable `v1.11.0-beta.4` source and white-paper edition
2.2. Local CLI excerpts were captured in an isolated fictional example;
provider execution, device security, deployment, and owner acceptance require
their own evidence. This media edition does not change the installer version.
The [earlier 10:47 beta film](https://www.youtube.com/watch?v=5A3k_sLzovU) and
[media edition 1.0](https://github.com/WayneTechLab/dotSYSTEMX/releases/tag/media-beta-explainer-v1.0) remain historical.

## Historical video guide: The Guided Folder

[Watch .SYSTEMX — The Guided Folder on YouTube](https://www.youtube.com/watch?v=77ZUBxEciXk).

The animated walkthrough demonstrates software **1.11.0-alpha.6**. Its media
edition is separate from this beta software version; it does not demonstrate
the Agent Beta, Agent1, or Agenda features. No video file ships in this codebase.

## White paper and operating manual

[**Portable Project Coordination for AI-Assisted Work**](.SYSTEMX/MEDIA/White-Paper/SYSTEMX-White-Paper.pdf)
is the current technical white paper, edition 2.2, examining the
`1.11.0-beta.4` source and package baseline. It covers the beta.2 stock
catalogs and beta.3 visual edition with their source, local, and provider
boundaries. [Edition 2.1](https://github.com/WayneTechLab/dotSYSTEMX/blob/v1.11.0-beta.1/.SYSTEMX/MEDIA/White-Paper/SYSTEMX-White-Paper.pdf)
examined beta.1; [edition 2.0](https://github.com/WayneTechLab/dotSYSTEMX/tree/v1.11.0-alpha.5/.SYSTEMX/MEDIA/White-Paper)
examined alpha.4. Their original bytes remain in tagged history.
Resource examples are illustrative, not measured savings or autonomous
completion claims.

[Editable manuscript](.SYSTEMX/MEDIA/White-Paper/SYSTEMX-White-Paper.md) ·
[Paper metadata](.SYSTEMX/MEDIA/White-Paper/SYSTEMX-White-Paper.json) ·
[Paper manual](https://github.com/WayneTechLab/dotSYSTEMX/wiki/White-Paper)

The [wiki manual](https://github.com/WayneTechLab/dotSYSTEMX/wiki) covers setup,
commands, prompts, security, troubleshooting, and release history. For a larger
project, the [one-shot guide](https://github.com/WayneTechLab/dotSYSTEMX/wiki/One-Shot-Project-Guide)
connects a researched brief to milestones, bounded tasks, execution, and review.
“One shot” describes the starting brief, not a promise of one-response completion.

## Preserve work and verify outcomes

Ordinary managed updates add selected versioned defaults and preserve adopted
project files and older snapshots. Stock root bootstrap replacement is a
separate reviewed operation with backups. Startup checks are opt-in notices;
they do not select a new version. Use the
[upgrade](https://github.com/WayneTechLab/dotSYSTEMX/wiki/Installation-and-Updates)
and [logged uninstall/restore](https://github.com/WayneTechLab/dotSYSTEMX/wiki/Uninstall-and-Cleanup)
guides before changing an active installation.

Format validation establishes record consistency within its stated scope. It
does not establish application correctness, deployment, live provider behavior,
production readiness, or owner acceptance. Keep failed and skipped checks
visible, retain original evidence, and recheck facts that can change.

Selected context may reduce repeated explanations and avoidable rework.
Maintaining records and coordinating workers also consumes time and tokens.
Measure the complete workflow against a practical alternative; no universal
savings percentage, billing result, speed improvement, or model-quality result
is promised. See [tokens, cost, and time](https://github.com/WayneTechLab/dotSYSTEMX/wiki/Tokens-Cost-and-Time)
and [evidence and acceptance](https://github.com/WayneTechLab/dotSYSTEMX/wiki/Evidence-and-Acceptance).

For untrusted prompts or providers, use actual host isolation and limit available
credentials and files. Role labels, an access matrix, and allowed-path checks are
not authentication or operating-system access control. The template installs no
hosted application, background agent runtime, cloud connector, or MCP server.
Application SDKs, business integrations, and live credentials belong in the
adopting project. GitHub Actions is disabled for this repository, and this
template ships no workflow. Maintainers run the documented checks locally.
An on-demand [release counter](.SYSTEMX/docs/RELEASE-COUNTERS.md)
reports published template releases separately from GitHub deployment records,
with an observation time and unknown status when the provider cannot be read.
Run `bash .SYSTEMX/SYSTEMX.sh release-counters` from a reviewed checkout or
use local menu option 32. It never increments a counter or deploys code.
Large authoring projects, including Blender sources, belong in external or
ignored project storage; the public template ships only reviewed references and
current publication assets.

## Support, license, and provenance

[Contributing](CONTRIBUTING.md) · [Support](SUPPORT.md) ·
[Security](SECURITY.md) · [MIT License](LICENSE)

A product of **Wayne Tech Lab LLC**, created by **Lucas (SatoshiUNO)**.
[Networks.Chat](https://Networks.Chat) · [WayneTechLab.com](https://WayneTechLab.com)

[Source provenance](.SYSTEMX/SOURCE.json) records the standalone template's
relationship to its private upstream. This repository is the public source.
Keep project-owned private records out of public exports and retain the license
and attribution when redistributing the folder.
