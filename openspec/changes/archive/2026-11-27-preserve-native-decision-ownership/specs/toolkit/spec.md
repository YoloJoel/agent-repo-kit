## MODIFIED Requirements

### Requirement: Maintain source-backed knowledge and decisions (REQ-KNOWLEDGE-001)

Verification: automated and workflow review

The toolkit SHALL retain immutable static-review snapshots, source/document freshness,
separate module/contract/case coverage and explicit promotion/retirement records. Written
cases SHALL NOT be reported as executed tests. Promotion SHALL require current evidence,
real current requirements and an actual decision artifact. Existing section/ledger formats
SHALL be reusable; generated decision views SHALL have one authoritative source.

#### Scenario: Refresh explained source after a change

- GIVEN a registered source-backed explanation and immutable snapshot
- WHEN source changes and the explanation is refreshed
- THEN the old snapshot remains, freshness is explicit and a new declaration is recorded

#### Scenario: Preserve an existing native decision and manual views

- GIVEN a mapped native ledger and two manually maintained views
- WHEN the toolkit initializes, lists decisions, or receives an add or resolve request
- THEN the original decision and approval are readable and all three files retain their bytes
- AND both write requests fail with the location of the authoritative source

#### Scenario: Adopt the exact reviewed legacy ledger

- GIVEN an older Kit v1 decision ledger with no persisted writer authorization
- WHEN a maintainer confirms the exact ledger and compatible view paths, digests and recorded absences
- THEN the toolkit authorizes those assets without rewriting them
- AND confirmation for different paths or bytes fails
- AND subsequent Kit writes preserve identities, evidence and history

#### Scenario: Protect generated decision files across interrupted writes

- GIVEN an installed writer with the last written bytes or known absence recorded for all three files
- WHEN a decision write encounters conflicting roles, a protected project asset or changed input bytes
- THEN the toolkit rejects the operation
- AND the writer SHALL require persisted authority for the exact ledger and both views
- AND if publication fails, the toolkit restores its partial changes and preserves intervening edits
- AND publication and rollback preserve any newer file actually displaced and report where to recover it
- AND if an edit prevents restoring the reviewed bytes intact, the toolkit retains a separate copy and reports its path and digest
- AND a recorded resolution retains the decision identity, history and evidence without granting project approval

#### Scenario: Install alongside protected decision directories

- GIVEN an existing Baseline under a protected decisions directory with no requested writer
- WHEN the toolkit initializes the repository with that Baseline mapping
- THEN setup completes, preserving project assets and omitting the optional writer and ledger scaffold

#### Scenario: Read proven versioned checkout bytes

- GIVEN a recorded decision file whose committed object and versioned checkout rules account for the exact checked out line endings
- WHEN the maintainer resolves or migrates the decision in a clean checkout
- THEN the toolkit can use the proven bytes while preserving exact guards on actual inputs
- AND an unproven conversion or a manual change retains the original bytes and stops the write
