# Stable project identity

An adopted project keeps its current public identity at
`SYS_ID/PROJECT.systemx-id` inside its selected `.SYSTEMX` or registered child
`.SYSTEMXP` records. The reusable template contains no real identity.

The `.systemx-id` file is small, versioned UTF-8 JSON. `projectId` is 48 lowercase
hexadecimal characters generated from 24 cryptographically random bytes. This
is a 192-bit .SYSTEMX identifier, not the standard UUID format, a password,
authentication, a cryptographic signature, or a synchronization service.

On supported guarded-write platforms, installation and successful managed
updates initialize an absent identity once. Other platforms retain setup/update
behavior and report identity migration as pending, without unsafe fallback writes.
Existing valid identity bytes remain unchanged. A copy, backup, checkout or
device sync retains that identity because it still represents the same project.
The adapter maintains separate local workspace identity; path or device changes
must not silently create another project identity.

Use `identity status` or `identity validate` to inspect without writing. Use
`identity init` to preview initialization; `--apply` creates an absent record.
Add `--expected-sha256 absent` to require that it is still absent. To create an
independent project from a copy, first inspect the current digest, then preview
`identity fork --expected-sha256 DIGEST`. The same command with `--apply` creates
a new random project ID. It retains the previous exact bytes under
`SYS_ID/history/DIGEST.systemx-id` and links its parent ID and digest. History is
project provenance, not an access grant or proof against a malicious writer.

The reader rejects unknown versions, malformed or duplicate JSON fields,
symlinks, junctions, hard links, and changed immediate fork provenance. It never
repairs or rotates a present identity automatically. Reviewed writes require
guarded POSIX directory operations in this beta; inspection remains available
on other platforms. No ID or sample runtime history is shipped in this template.
The operational lock is `state/identity.lock`, inside the existing ignored
runtime area. It is not an identity record and must not be committed.
