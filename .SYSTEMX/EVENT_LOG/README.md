# Explicit activity journal

This directory ships with no activity records. A user can explicitly record
clock-in, clock-out and daily notes for the selected project. The labels and
times are self-reported statements, including records attributed to an agent,
BOT, DOT or automation. They do not authenticate an actor, prove attendance,
establish payroll, activate a worker or create a schedule.

Each event is a bounded JSON file named
`YYYY/MM/DD/EVENT_ID.systemx-event` beneath this directory. Project, session
and event IDs use 48 lowercase hexadecimal characters. New session/event IDs
come from the operating system's cryptographic random generator. Initialize
the selected scope's project identity before writing events.

Clock-in opens a session. Clock-out references that exact opening event ID,
canonical SHA-256 fingerprint and opening UTC date. Session-linked events
remain in the **opening date's UTC bucket**, including a next-day clock-out.
Their actual `occurredAt` and `recordedAt` times remain explicit UTC values.
Detached daily notes use their own occurrence date. An optional stated timezone
or local date is retained as a separate user statement; it does not rewrite UTC.

Writes preview first, then recheck the selected identity and bucket revision
under the canonical coordination lock and the identity engine's local lock.
Creation publishes complete bytes
exclusively and does not overwrite an existing event. Retain the preview's
event ID, session ID, normalized timestamps and complete candidate to retry:
the exact same event is a no-op, while a reused ID with different facts is
refused. Identity comparison and retry lookup cover the selected date bucket;
the reader does not claim to search every historical file for forced ID reuse.

There is no shared append file or mutable attendance index. Independent devices
can still record competing closures before their files are merged. Validation
reports multiple closures as `conflict`/`needsReview`; it never silently chooses
one, rewrites history or claims that Git synchronization occurred. Preserve
conflicting source files and record the owner's resolution separately.

Each record includes a SHA-256 fingerprint of its canonical JSON excluding the
`sha256` field: sorted keys, compact separators, UTF-8, unescaped Unicode and
no non-finite numbers. This detects accidental content changes. It is **not**
a signature, authentication, trusted timestamp or tamper-proof audit trail.

An explicit identity fork retains existing event files unchanged. Readers
follow the retained identity SHA-256 parent chain, bounded to 64 identity
records, to distinguish historical ancestors from unrelated project IDs.
Missing, changed or cyclic provenance needs manual review. A known historical
session stays readable, but a new identity cannot close or attach activity to
it. An unrelated ID is a conflict, never silently accepted as ancestry. A
detached note can retain an explanatory reference without rewriting history.

Reads select one explicit UTC date and stay beneath `EVENT_LOG`. Bounds are
1024 events, 16 MiB per selected bucket, 64 KiB per event, and pages of at most
100 entries. A missing empty bucket is a valid empty view. Malformed records,
merge markers, linked paths and unexpected bucket entries need manual review.
Guarded creation requires POSIX anchored no-follow operations. No daemon,
network request, automatic human log, Git commit or push is performed.

Keep passwords, credentials, private keys and secret values out of actor labels
and daily notes. Do not load every historical note into an assistant session
automatically; inspect only the selected date or session needed for the task.

The native panel can call the same typed preparation, apply and read contracts.
The advanced CLI exposes `event-log clock-in`, `clock-out`, `daily-note`, `list`,
`status` and `validate`. CLI writes use the exact IDs, timestamps and revision
returned by their preview. [The schema](schema.json) describes the stored format.
