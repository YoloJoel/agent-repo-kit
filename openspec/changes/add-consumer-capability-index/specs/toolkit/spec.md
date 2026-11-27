## ADDED Requirements

### Requirement: Navigate reviewed capabilities in the consumer repository (REQ-CAPABILITY-INDEX-001)

The toolkit SHALL derive one reproducible capability view from the reviewed capability map and the project's current records. Each capability SHALL identify its effective Spec or gap, explicitly related downstream consumers, evidence or decision sources, attributable execution and open questions. The view SHALL preserve the difference between established behavior, a proposed target and an observation about a specific run.

#### Scenario: Read a partially established business repository

- **GIVEN** two mapped capabilities, only one with a verified downstream observation and a recorded run
- **WHEN** a maintainer inspects the index
- **THEN** both capabilities are visible in stable order with their actual coverage
- **AND** the observed result names its scope and input version or fingerprint
- **AND** the other capability shows the missing evidence, without inheriting a result from the first

#### Scenario: A source or a proof changes

- **GIVEN** two capabilities with disjoint registered source inputs and a verified historical run
- **WHEN** only the first source changes
- **THEN** the view names the affected source and first capability, retains the second capability's source currency, and preserves the historical run with its original scope
- **AND** a shared changed dependency is reported for each affected capability
- **AND** a missing or stale proof, zero business executions or an unrelated successful check cannot establish current execution success

#### Scenario: Resume a second native Change on a clean checkout

- **GIVEN** a native archive with a scoped downstream assertion and durable execution evidence
- **WHEN** a later Change touches the relevant inputs in a clean checkout without prior session caches
- **THEN** inspection leads to the current Spec, source decision when present, archive and applicable consumer
- **AND** the ordinary diff-based check requires fresh verification of that consumer
- **AND** a downstream regression fails even if the entry-point test passes, while the first Change's report remains historical

### Requirement: Keep generated navigation inside its adopted host (REQ-CAPABILITY-INDEX-002)

Inspection SHALL be read-only. Explicit refresh SHALL render the view in one managed block of the configured project context or one explicitly mapped repository-local Markdown entrance. The toolkit SHALL preserve native authority, file identities, human content and release-independent OpenSpec operations.

#### Scenario: Empty setup and repeatable adoption

- **GIVEN** an ordinary repository with no reviewed map
- **WHEN** an index is requested
- **THEN** the missing coverage is reported and no placeholder table or business promise is written
- **WHEN** the map has been reviewed and the maintainer explicitly refreshes twice
- **THEN** only the selected block is written and the second refresh produces no file change

#### Scenario: Native governance, conflicts and authority

- **GIVEN** a project with its own entrance, decision records, Spec paths, commands and archives
- **WHEN** a maintainer selects its writable local entrance and refreshes
- **THEN** bytes outside the managed block, native identifiers, approval records, archived history and the project's validation entry are preserved
- **AND** an unsafe destination, conflicting edits or malformed ownership markers abort the write without altering project files
- **AND** neither refresh nor inspection can approve behavior, retire an assertion or certify independent readback
