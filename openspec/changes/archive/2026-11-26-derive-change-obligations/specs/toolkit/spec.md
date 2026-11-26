## ADDED Requirements

### Requirement: Derive scoped Change obligations from the engineering goal (REQ-CHANGE-OBLIGATIONS-001)

Verification: automated and workflow review

The toolkit SHALL provide installed guidance to derive current behavior, preserved obligations,
proposed outcomes, unknowns, consumers and performance obligations in native Change artifacts.
Readiness and delivery SHALL report unresolved declared consumer mappings and SHALL NOT pass
with one.

#### Scenario: A new target remains unexecuted before candidate delivery

- GIVEN a Change with a target case and readiness verification
- WHEN readiness completes, including when a preserved case runs the same check
- THEN the report shows the target outcome as `NOT_RUN` until candidate delivery verifies it

#### Scenario: A committed candidate cannot become evidence for an earlier source

- GIVEN a comparison base containing established behavior and a candidate that changes the scoped source
- WHEN readiness runs on that candidate with the original comparison base
- THEN the result identifies the changed original inputs and does not create an original anchor
- AND delivery requires the anchored source hashes to match the known original inputs

#### Scenario: A critical consumer lacks a linked case

- GIVEN a behavior plan naming a critical consumer and no independent check failure
- WHEN the consumer has no mapping or a mapped behavior case is missing
- THEN readiness and delivery report the unresolved consumer and stay pending
