## Context

The capability index already protects registered business inputs, accepted evidence and direct native command arguments. Path-triggered document checks additionally register exact repository-local files, which may be read internally by a native command.

## Decisions

- Use the existing document registration parser and compare the exact selected host path. Retain working, staged and HEAD declarations, reading the project's own policy from the containing Git worktree even when the project is a subdirectory.
- Include the intended Git merge base supplied by `--base` or established by matching verification receipts for the activated Change and current HEAD. New receipts pin the resolved comparison. A legacy receipt can prove an immutable Git commit. If the current comparison cannot be established, ask for an explicit base. Refuse an explicit base that contradicts a current verified comparison. An ordinary branch does not inherit another Change's registrations.
- Verify comparison identity independently of the verification phase or result. A published run refers to the preceding run identities for the same Change path and candidate. Resolve that order from original runtime receipts and corroborate the current identity with the current JSON or managed verification document. Inconsistent or insufficient ordering requires a fresh verification. Timestamps and a restored older mirror cannot select a comparison.
- Require an existing activation pointer to identify the current branch, session and Change. Classify an archive relative to the configured Change root. A root whose name is `archive` can contain active Changes, and its archive is its own `archive/` child.
- Treat an unreadable, ambiguous or unsupported policy copy as missing proof of writability. Apply the same supported policy version check to each visible copy. A demonstrably absent HEAD or index policy leaves ordinary first adoption available.
- Include a bound host in the existing protected-host set. On an explicit conflict, report the path and matching check names and point to an independent Markdown entrance. Recheck registration under the existing refresh lock before publication.
- Keep document registration separate from the capability evidence fingerprint and business execution accounting. Preserve the one-block rule when the host is changed.
