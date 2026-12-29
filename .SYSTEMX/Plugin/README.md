# .SYSTEMX host addons

Host addons adapt the same selected-scope project records to an installed
assistant or tool. Agent 0, the canonical task ledger, Agenda, Access Matrix,
evidence and acceptance keep their existing responsibilities.

The exact directory is `.SYSTEMX/Plugin`. Host package names use the spelling
shown in [ADAPTERS.json](ADAPTERS.json). The catalog describes delivery status;
it does not install or enable an addon.

| Host | Package | Development status |
| --- | --- | --- |
| Codex | [Codex](Codex/README.md) | First native Codex plugin package; component `0.1.0-beta.7` |
| Chrome | Reserved `Chrome` slot | Planned; no Chrome extension is supplied |
| VS Code | Reserved `VSCode` slot | Planned; no VS Code extension is supplied |

## Common control contract

An addon must explicitly bind the containing project directory and, when
needed, one exact registered `Projects/NAME/.SYSTEMXP` child. The installed
plugin's cache directory is not an adopted project.

Read operations return bounded authoritative record snapshots. A change is
prepared as a typed preview, reviewed, then applied once against the expected
record revision. A stale revision requires a fresh read and preview. Addons
reuse canonical validators, history, lock discipline and generated views
rather than maintaining another task ledger.

Role registration and access intent remain metadata. A host owns its runtime,
authentication, sandbox and approval behavior. Addons must not imply provider
sign-in, permission grants, model execution, deployment, secret delivery or
continuous cross-host synchronization.

## Native host delivery

The Codex package uses Codex's documented plugin and local marketplace
interfaces, a local stdio MCP server and bundled skills. It supplies an MCP Apps
resources with dedicated Desktop global and thread entrypoint tools, titles
and a monochrome toolbar icon. Both interfaces start compact, with Advanced
controls expanding in the current pane. Empty entrypoint arguments open an
unselected view without an HTTP listener. Scope selection remains explicit
and read-only by default.

The Codex navigator provides an inline directory browser, three private saved
folder slots and a user-refreshed local project catalog. Preferences stay in
the plugin's private state directory. Catalog publication does not select a
scope or start work; pin and active labels describe observed host records,
not automatically discovered focus or access grants.

The `.SYSTEMX Project` thread panel can request an explicit current-chat
context handoff. It prepares an editable draft for the user to send, then
accepts the assistant's bounded read-only context response through a one-use
request. Context source and freshness remain visible. Project activity is
derived from canonical records; it is not a complete chat feed. Native host
layout controls determine panel placement; no left/right/bottom pinning or
automatic focused-project API is claimed.

The optional paired GUI uses an available high loopback port only when
`pairedGui: true` is requested or the direct GUI command is launched. A Codex
browser tab can show that helper. Fully restart the desktop app after local
package installation or refresh. Plugin installation, native tool calls,
native entrypoint rendering and paired-tab rendering remain separate checks.
Beta.2 native panel rendering, read-only selection and reviewed Markdown apply
were verified through MCP Apps; the beta.5 compact/thread/context additions
require their own host readback.

The catalog's Chrome and VS Code entries reserve future adapter identities.
They are not replacements for the Codex plugin and do not create folders,
processes, permissions or installed products.

## Source and lifecycle

The source preview is `1.12.0-beta.1`, with a separately versioned Codex
component. Published `1.11.0-beta.4` source, wheel, paper and media retain their
original identities. See the [portable changelog](../CHANGELOG.md) and
[Codex package guide](Codex/README.md).
