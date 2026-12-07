## MODIFIED Requirements

### Requirement: Reopen source after baseline generation (REQ-SOURCE-AUDIT-001)

Verification: automated

Default onboarding SHALL reopen source after drafting, rebuild branch/flow coverage, check omissions and unsupported claims, record issues before edits and reopen source after fixes. Audit declarations SHALL bind source/artifact/report bytes; missing, stale or open audits remain PENDING. Accepted conflicts SHALL retain their disposition, and unresolved repeated work SHALL checkpoint rather than loop.

#### Scenario: Report the actual review boundary
- WHEN a source audit records its passes
- THEN it distinguishes same-agent separate review from independent review, retains first-pass finding IDs and keeps new unreviewed issues open
- AND structural checks are not presented as proof of rereading or semantic correctness

#### Scenario: First draft contains unsupported claims or omitted branches
- WHEN generated Baseline/spec artifacts are ready
- THEN the Agent reopens actual source/config/callers to rebuild coverage and reverse-check claims
- AND records actual issues before fixes and rechecks corrected and neighboring paths from source

#### Scenario: Incomplete review or stale audit
- WHEN one pass, scoped coverage or a first-pass disposition is missing
- THEN the audit record cannot complete
- WHEN reviewed source, artifacts or report changes after recording
- THEN audit status is PENDING until relevant source review is refreshed

#### Scenario: Closed audit moved by native archive
- WHEN a closed audit's active Change is absent and one native dated archive contains its unchanged report
- THEN audit status exposes that record as historical with its archive path without modifying the ledger or snapshots
- AND it neither invalidates a fresh current audit nor substitutes for one; explicit historical selection remains PENDING

#### Scenario: Archive cannot conceal unresolved or damaged evidence
- WHEN an archived audit has open findings, its report is missing or changed, the archive is ambiguous, or an active Change reuses the identity
- THEN the original record remains pending and does not silently become historical

#### Scenario: Unresolved conflict or second-pass discovery
- WHEN an accepted spec conflicts with source or a new unreviewed issue appears
- THEN it remains explicitly unresolved rather than being silently closed for PASS
- WHEN the Agent corrects a new issue and repeats the scoped source review
- THEN it can append another source-recheck to the same report, retaining all prior finding IDs
- AND newly discovered findings start open, and the final recheck determines outstanding findings
