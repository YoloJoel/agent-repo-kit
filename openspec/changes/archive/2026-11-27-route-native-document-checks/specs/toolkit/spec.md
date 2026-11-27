## ADDED Requirements

### Requirement: REQ-WORKFLOW-013 Path-triggered project document checks

The local check SHALL use the actual Git comparison to run an eligible project delivery command when a changed path matches its reviewed `also_on_paths` registration. The check SHALL accept only explicit repository file paths and SHALL retain normal Change routing, scope constraints and delivery obligations.

#### Scenario: A registered document changes or moves

- **WHEN** a local check compares a candidate whose Git diff includes a registered file, including a deletion or either end of a rename
- **THEN** it records the matching paths and runs the registered command once through the existing runner, or reuses its same-input result from the current delivery or lightweight run
- **AND** it reports the current run, input binding, exit status and log separately from business execution

#### Scenario: The comparison or current proof is incomplete

- **WHEN** the comparison is unprovable, an affected command or path registration changes, an eligible tool is unavailable, or declared inputs change during execution
- **THEN** the local check reports the affected evidence as unverified and a missing required result prevents a passing conclusion
- **AND** a previously passing run cannot satisfy the current invocation

#### Scenario: Existing routing stays authoritative

- **WHEN** the repository has no path registration, the actual diff has no matching path, or the usual delivery checks report a failure
- **THEN** existing routing and delivery obligations continue to apply
- **AND** a successful documentation-only check does not establish business execution, write a project approval or change the native archive
