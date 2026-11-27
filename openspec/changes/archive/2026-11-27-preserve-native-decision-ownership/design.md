## Context

Source mapping provides navigation in governed repositories that already have their own ledger and approval process. An installation record can establish who manages the Kit writer's three files without creating a second authority.

## Decisions

- During first installation, record the exact source and both derived view paths, the created source digest and the initial absence of the views. Existing or explicitly mapped decision files retain their established ownership. Skip the optional writer and its ledger when a legitimate Baseline location puts its defaults under protected assets.
- Bind writes to the current paths and last verified bytes or known absence for every role. Reject aliases, protected project assets and changed files. The existing mutation lock serializes Kit callers. Park the file actually moved from the live path and verify it before publishing into the vacant path. Rollback uses the same rule. Keep an independent copy of reviewed bytes during publication because an open editor can still write to the parked inode. On failure, report the exact reviewed copy and digest alongside preserved live or parked edits when the old state cannot be restored intact.
- A legacy v1 ledger can be read before adoption. `ark decision migrate` previews the paths, digests and a confirmation value. Explicit confirmation applies only to that snapshot and adds the installation record without rewriting the source or views. An old view must match the legacy renderer or its proven checkout, or have an unused location.
- Verify EOL equivalence only against committed regular file objects, matching index entries, unchanged versioned attributes and the exact bytes produced by an isolated Git checkout conversion. Check the actual worktree bytes again during publication. Machine settings, external filters and edited files cannot supply this proof.
- Read supported decision data through the mapped source. Give its path and available original data for native formats. The native project retains its approvals. A Kit `resolve` records a declaration with the existing ID, history and evidence.
