## Context

Source mapping provides navigation in governed repositories that already have their own ledger and approval process. An installation record can establish who manages the Kit writer's three files without creating a second authority.

## Decisions

- During first installation, record the exact source and both derived view paths, the created source digest and the initial absence of the views. Existing or explicitly mapped decision files retain their established ownership.
- Bind writes to the current paths and last verified bytes or known absence for every role. Reject aliases, protected project assets and changed files. The existing mutation lock serializes Kit callers. Preflight and condition each publication, then restore the operation's own writes on failure while retaining an intervening edit.
- A legacy v1 ledger can be read before adoption. `ark decision migrate` previews the paths, digests and a confirmation value. Explicit confirmation applies only to that snapshot and adds the installation record without rewriting the source or views. An older view must match the legacy renderer byte for byte or have an unused location.
- Read supported decision data through the mapped source. Give its path and available original data for native formats. The native project retains its approvals. A Kit `resolve` records a declaration with the existing ID, history and evidence.
