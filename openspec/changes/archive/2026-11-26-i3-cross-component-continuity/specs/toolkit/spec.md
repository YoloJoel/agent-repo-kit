## ADDED Requirements

### Requirement: Carry archived downstream consumer observations into affected Changes (REQ-CONTINUITY-001)

Verification: automated

The toolkit SHALL allow a behavior plan to declare the runtime paths on which its downstream consumer assertions remain required. An affected later Change SHALL discover the assertions from the first versioned native archive declaration and verify the same consumer identities, fixtures and observations in its own run.

#### Scenario: A later Change inherits downstream cases

- GIVEN a versioned archived Change with continuity paths and named consumer observations
- WHEN a later Change affects the declared paths
- THEN verification identifies the archive and requires current execution of the inherited observations
- AND an opted-in new target observation can become a preserved observation after archive

#### Scenario: Archived or execution evidence cannot be substituted

- GIVEN a relevant durable consumer observation
- WHEN its archive has changed, the inherited case is omitted, or a test result has a different run identity
- THEN verification fails or remains pending with the corresponding archive, coverage or execution diagnostic
- AND an unverified external peer is reported separately

### Requirement: Report applicable expiring performance decisions (REQ-CONTINUITY-002)

Verification: automated

An accepted performance agreement MAY reference Accepted ADRs for operational exceptions. Delivery SHALL report applicability to the named metric and Change based on actual affected governed paths and the UTC expiration, while preserving the measured metric and guard verdicts.

#### Scenario: A performance decision has limited scope and duration

- GIVEN a measured inherited agreement and an Accepted exception naming a metric, a Change, allowed paths, an expiration and a recovery action
- WHEN affected governed paths fall inside or outside the approved scope, or the recorded expiration is reached
- THEN the verification report records the appropriate applicability and retains the measured gate outcome
