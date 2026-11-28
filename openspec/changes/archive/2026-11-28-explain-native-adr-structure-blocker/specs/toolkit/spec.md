## MODIFIED Requirements

### Requirement: Validate engineering relations without binding the development tool (REQ-RELATIONS-001)

Verification: automated

The toolkit SHALL validate applicable current/delta scenarios, identities, references, ADR and knowledge relations. Native titles/renames and foreign IDs SHALL remain usable. Format exceptions SHALL be explicit, content-bound, expiring and unable to waive required business checks. Human report content and accepted history SHALL be preserved. Specification-stage success SHALL NOT count as delivery success.

#### Scenario: Review native specifications before implementation

- WHEN valid native proposal/tasks/delta files still contain unfinished implementation tasks
- THEN specification review can pass without running business commands
- AND delivery remains pending until applicable checks and tasks are complete

#### Scenario: Complete composite dependency identity

- WHEN Depends-On names a composite REQ identity whose current owner is missing
- THEN validation reports that complete missing identity as pending
- WHEN the actual complete identity is current
- THEN that missing-owner finding is cleared

#### Scenario: Explain an existing ADR structure blocker

- WHEN the existing ADR layout check finds required headings absent in a scanned file
- THEN the FAIL reports its stable project-relative path, the exact heading literals absent under the existing check and actionable project review guidance
- AND the guidance preserves Accepted originals and does not offer relocation or supersession as a way to clear their structure blocker
- AND the scan, strict outcome, lifecycle and Accepted-body protections, business gates and native OpenSpec verification retain their existing behavior
