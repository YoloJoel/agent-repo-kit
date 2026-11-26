## ADDED Requirements

### Requirement: Carry archived downstream consumer observations into affected Changes (REQ-CONTINUITY-001)

Verification: automated

The toolkit SHALL allow a behavior plan to declare the runtime paths on which its downstream consumer assertions remain required. An affected later Change SHALL discover accepted assertions from the verified effective plan and archive identity. It SHALL verify the accepted execution definition, observation inputs and downstream case identities in its own run.

#### Scenario: A later Change inherits downstream cases

- GIVEN a versioned archived Change with continuity paths and named consumer observations
- WHEN a later Change affects the declared paths
- THEN verification identifies the archive and requires current execution of the inherited observations
- AND an opted-in new target observation can become a preserved observation after archive
- AND the ordinary check recognizes registered inputs before lightweight classification, including Markdown
- AND a changed accepted command or run input remains an unresolved obligation unless a scoped delivery verifies its exact replacement

#### Scenario: Approve a replacement downstream assertion

- GIVEN a Change that verifies the inherited assertion on the original and a replacement assertion on the candidate
- WHEN an Accepted decision binds the exact old and new observation identities
- THEN delivery SHALL require a current-Change ready receipt with the exact original observation and its raw run-bound execution, including for Changes scoped only to tests
- AND the receipt SHALL bind the trusted accepted baseline and all relevant original inputs, including registered runtime Markdown, observer files and declared inputs
- AND a different accepted baseline requires another ready run on the proven original while an equivalent baseline can carry the evidence across worktrees
- AND repeating delivery of identical runtime inputs preserves their accepted records at narrower comparison points, including verified deletions and restorations
- AND check, delivery and close reconcile changed managed inputs across the Change's explicit scope against the trusted accepted baseline and honor its exclusions
- AND the verified native archive carries the replacement forward in acceptance order so that a later approved restoration of an old identity makes it required again
- AND the replacement retains the accepted coverage of its predecessor, including paths omitted by the replacement plan

#### Scenario: A persistent observation invokes a project Python module

- GIVEN a persistent downstream observation that directly executes a project Python module
- WHEN verification binds its execution definition
- THEN it records the resolved module or package entry and implementation files
- AND verification stays pending when it cannot identify the direct entry while supporting explicitly declared indirect input files

#### Scenario: Archived or execution evidence cannot be substituted

- GIVEN a relevant durable consumer observation
- WHEN its archive has changed, the inherited case is omitted, or a test result has a different run identity
- THEN verification fails or remains pending with the corresponding archive, coverage or execution diagnostic
- AND close reproduces downstream observations from the raw current-run JUnit or JSON report and its recorded digest
- AND the acceptance preserves the effective plan and actual Proposal and scope identity, including when policy supplied a separate plan file
- AND the acceptance seals the archived Spec file set and contents, which delivery, ordinary check and close verify independently of the candidate comparison revision
- AND an unverified external peer is reported separately

### Requirement: Report applicable expiring performance decisions (REQ-CONTINUITY-002)

Verification: automated

An accepted performance agreement MAY reference Accepted ADRs for operational exceptions. Delivery SHALL report applicability to the named metric and Change based on actual affected governed paths and the UTC expiration, while preserving the measured metric and guard verdicts.

#### Scenario: A performance decision has limited scope and duration

- GIVEN a measured inherited agreement and an Accepted exception naming a metric, a Change, allowed paths, an expiration and a recovery action
- WHEN affected governed paths fall inside or outside the approved scope, or the recorded expiration is reached
- THEN the verification report records the appropriate applicability and retains the measured gate outcome
- AND it requires both endpoints of a governed rename to fit the allowed paths
