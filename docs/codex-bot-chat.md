# BOT Chat in the .SYSTEMX Codex panel

BOT Chat is the next integration for the native panel. Slack is the first
channel. The first pilot should connect one explicitly selected Slack
workspace and channel, read a bounded conversation page, open a specific
thread, and send a reviewed reply. A provider account label identifies a BOT
or DOT workspace. The Slack installation supplies the actual Slack identity
and permissions.

## SDK and connection

Use Slack's official **Python Slack SDK**, `slack_sdk.web.WebClient`, for the
first adapter. It fits the existing Python plugin backend. Keep the SDK an
optional integration dependency and make the native panel usable when Slack
is disconnected. [Python SDK](https://docs.slack.dev/tools/python-slack-sdk/) ·
[WebClient](https://docs.slack.dev/tools/python-slack-sdk/web/)

| Panel action | Slack operation | What to verify |
| --- | --- | --- |
| Verify connection | `auth.test` | Display the authenticated workspace and bot identity and compare the workspace ID to the chosen connection. |
| Read the selected channel | `conversations.history` | Read only one permitted channel and one bounded page per request. Retain the cursor when Slack supplies one. |
| Open one thread | `conversations.replies` | Use the exact channel ID and parent timestamp. Test the token and applicable history scope in the pilot workspace. |
| Send a reviewed message | `chat.postMessage` | Confirm the workspace, channel, sender, body and optional thread parent. Disable link previews initially and read back Slack's response. |

[Authentication identity](https://docs.slack.dev/reference/methods/auth.test/) ·
[Channel history](https://docs.slack.dev/reference/methods/conversations.history/) ·
[Thread replies](https://docs.slack.dev/reference/methods/conversations.replies/) ·
[Messages](https://docs.slack.dev/reference/methods/chat.postMessage/)

Pilot with an internal Slack app and an invited bot in a test channel. A bot
token can read conversations it belongs to with the relevant history scope.
Use `channels:history` for public channels or `groups:history` for private
channels as appropriate, and request `chat:write` only for sending. The panel
should display the exact sender and distinguish a provider account label from
the authenticated Slack sender. Validate connection setup outside the webview
and store credential values in a supported local secret store.

## Native panel behavior

1. The user selects a .SYSTEMX project, a Slack connection, and its permitted
   channel. A different project or channel selection clears stale content and
   invalidates outstanding send previews.
2. The panel reads one page on demand. It shows author, timestamp and source,
   with explicit reload and pagination. Render message text as external data.
   Only a user action may add a message to model context or project notes.
3. The user edits a draft and reviews the full destination and exact body.
   The send operation accepts the single reviewed request within the current
   binding. A network timeout with uncertain delivery requires readback before
   retry. Respect Slack's `Retry-After` header on HTTP 429.
4. A response can reference the Slack message by its channel and timestamp.
   Keep message bodies out of project files and reusable templates by default.

Keep connection metadata, credential storage, and project records separate.
Give future adapters the same small interface for connection status, bounded
conversation reading, thread reading and reviewed send. Resolve a route by
provider, workspace, conversation, and optional thread ID. Preserve provider
IDs as data so two workspaces with the same channel name remain separate.

## Events, distribution and host integrations

Start with explicit reads and sends. If an internal pilot needs inbound
events, Bolt for Python supports Socket Mode using an outbound WebSocket and
an app-level token. Slack currently excludes Socket Mode apps from its
public Marketplace. Treat an eventual public Slack integration as a separate
distribution design and review the documented HTTP Events and OAuth options.
[Bolt for Python](https://docs.slack.dev/tools/bolt-python/concepts/socket-mode/) ·
[Socket Mode and Marketplace](https://docs.slack.dev/apis/events-api/using-socket-mode/) ·
[Rate limits](https://docs.slack.dev/apis/web-api/rate-limits/)

An existing Slack connector in a Codex chat can support a human-operated
handoff through that chat. That connector's authorization is distinct from
the local plugin process. Slack's own Skills Plugin currently documents the
Codex install as skills-only. Slack also documents remote MCP with OAuth for
eligible Slack apps. Evaluate that separately rather than making native BOT
Chat depend on a host connector session. [Slack Skills Plugin](https://docs.slack.dev/ai/slack-skills-plugin/) ·
[Slack remote MCP](https://docs.slack.dev/ai/slack-mcp-server/)

The initial native implementation should pass simulated tests for workspace
mismatch, channel membership failure, missing scopes, thread boundaries,
stale send previews, uncertain send completion and rate limits. Then verify
read and reviewed send in the authorized pilot channel. This design does not
provision a Slack app or connect a workspace.
