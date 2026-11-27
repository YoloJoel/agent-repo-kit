# Source-grounded analysis guide

## Contents
- Scope and authority
- Module and flow analysis
- Contracts and behavior cases
- Coverage, decisions and promotion
- Recording and maintaining knowledge

## Scope and authority

Read real source, callers, runtime configuration, build/deployment files and tests. Manuals
are navigation and candidate evidence; architecture targets are planned behavior. If an
external legacy source is absent, identify the claim as unverified rather than endorsing
its summary. Record revision and dirty-worktree evidence. Reuse document paths and IDs.

## Module and flow analysis

Explain responsibilities, inputs/outputs and collaborators. For each important request,
event or background activity trace entry, validation, branch conditions, transformations,
state changes, side effects and output. Walk failure paths as carefully as success paths.
Describe state ownership/lifetime, concurrency and consistency assumptions, retries,
timeouts, duplication, ordering, partial failure, recovery and cleanup where applicable.
Special compatibility branches need trigger and effect, not just a function name.

A reader should understand the scoped behavior without reading source, while evidence
citations let them locate details. Headings, line references and file counts alone cannot
prove that this goal is met. Review the actual explanation and expected important branches.
Use file:L1-LN for text sources. Empty marker files and opaque binary inputs have no usable
code lines; cite file@sha256:<actual digest> and explain their caller/contract and unresolved
semantics. A byte fingerprint records identity, not understanding of the data format.

## Contracts and behavior cases

Record API/message/shared-data/config/file shape, validation, errors, timing and observable
state/side effects. Identify producers/consumers and sources of compatibility obligations.
Separate observed facts from accepted promises and intended differences.

A behavior case states ID, preconditions, input/action, expected output/state/error, source
and verification method/status. Cover meaningful success, error and boundary branches.
Reuse existing tests. Derive missing characterization fixtures before altering behavior.
A written case is a plan until its actual check has run on an identified version.

For new contract/case tables, derive the repeated fields from the current reviewed behavior
inventory rather than writing another copy. After behavior-record, use:

```text
baseline behavior-view --document <inventory.json> --kind contract --output <baseline>/contracts/<name>.md --write
baseline behavior-view --document <inventory.json> --kind cases --output <baseline>/cases/<name>.md --write
```

Omit --write to preview; repeated --unit selects an explicit subset, otherwise every unit is
included. The helper copies declared owners, actual role-specific anchors, outcomes, challenges,
dispositions and unit-level assertion mappings. It never infers extra callers, grants preservation
approval or says a case executed. Create the contract after recording the source/Spec slice;
create or refresh cases after freezing and binding readback. Missing assertions remain gaps.
Review these views against source, then register them normally. They do not replace useful
module/architecture explanations, current Specs or the existing decision ledger.

For a cross-module observation, keep the entry, caller, reachable branch and failure effects
in the inventory evidence. Record the exact stimulus, typed return value and observable state
in the capability map's `source_cases`. Link it from the affected current unit with e.g.
`"source_case_refs": [{"capability": "send", "case": "offline"}]`. Record the capability
map and behavior inventory. Both views now read the sample from the reviewed map.

Run `baseline behavior-refresh-views --document <inventory.json> --contract <contract.md>
--cases <cases.md>` to refresh both views together. A PENDING response can include written
outputs. Check `clause_findings` for the affected requirement and source case. Use the
current Spec to predict the same input independently, reconcile its deciding premises with the
source and update the clause or acceptance case where appropriate. After that review, put
the finding's current `sha256` in the corresponding ref as `reviewed_sha256`, re-record the
inventory and refresh. The digest binds the clause, source sample and deciding evidence.
A mismatched prediction keeps the clause pending even if the digest is copied. Refresh
preserves Spec wording. Keep runtime execution evidence separately.

The managed block is checked against its canonical inventory. Changed facts require actual
re-review and regeneration; surrounding human prose remains intact. Unmanaged documents and
human edits inside a block are preserved, not silently overwritten. For existing native tables,
deliberately reconcile their schema/content or link a new derived view without duplicating
contradictory current facts. Do not copy mutable checker/audit/execution statuses into static
contracts; link the actual result record and report its inputs/scope separately.

A compound result can contain both an intentional property and a known deviation from accepted
rules. Split their disposition: preserve only the established properties in current promises,
retain the deviation with source evidence and its unresolved compatibility choice, and keep
the same boundary in Scenarios, decision records and Baseline. A generic 'preserve all rows'
label cannot approve a known conflict or override human authority.

## Coverage, decisions and promotion

Distinguish file inventory, explained modules, observed contracts, behavior cases, static
review and executed validation. Unread/uncertain areas remain explicit. Do not report a
whole repository understood merely because all file hashes exist.

The questions ledger is authoritative; summary/detail views derive from it. Classify facts,
behavior decisions, design tasks and validation gates. Resolve accessible facts and routine
design under accepted constraints. For material owner choices present options, impacts
and recommendation. Record the actual decision/reviewer without inventing human approval.

Promote only selected behavior backed by current evidence, an actual decision and existing
requirement declarations. Known defects need a compatibility choice. Keep raw snapshots
and decision history; retire obsolete knowledge explicitly rather than deleting history.

## Recording and maintaining knowledge

`baseline review` registers a complete module declaration; `baseline register --kind
contract/cases` records other knowledge without claiming whole-source understanding.
`baseline status` computes current/stale/historical state from source/document/decision
hashes. These are freshness checks and declarations, not semantic certification.

Default English/Chinese sections are supported. For existing manuals configure
`policy.knowledge_sections.<kind>.<role>` to point at equivalent sections, preserving prose.
Module roles: purpose, flow, state, evidence, gaps. Contract: evidence, interface, failure,
promotion. Cases: scope, cases. Mappings do not waive the underlying content requirements.

After code changes, update only related current explanations and re-record evidence; old
raw snapshots remain unchanged. Link cases, accepted requirements and actual tests without
copying entire business descriptions into every asset. Save checkpoints during long work.

Map the existing source with `policy.paths.questions`. Use `ark decision list` to read the
ledger or locate the original. Record changes to a native ledger through the project's own
workflow and read the outcome back. The built-in `add` and `resolve` commands require
installation records for the exact ledger and both view paths and their last written bytes.

After upgrading an older Kit project, run `ark decision migrate` to inspect the three paths
and byte digests for the v1 ledger and its views. A maintainer can choose the Kit writer with
`ark decision migrate --confirm <confirmation>` after reviewing that output. This records the
choice without rewriting the three files. Preserve any manual views and select unused
`policy.paths.decision_view` or `policy.paths.decision_details` paths before migration. If an
authorized file was subsequently edited, preserve the edit and recover its reviewed bytes
before retrying. If an editor saves while the writer runs, preserve the live or parked
edits at the reported paths. Verify the SHA-256 of the separate reviewed copy against the
reported digest, then restore that copy to the given path and retry. A clean Git checkout
can use an exact LF or CRLF conversion proven from its committed attributes and tracked file bytes.
