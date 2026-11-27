## MODIFIED Requirements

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

#### Scenario: Follow open questions to the original ledger

- **GIVEN** the project has a recognized decision ledger and a current reviewed capability map
- **WHEN** a maintainer inspects the capability index or explicitly refreshes its adopted block
- **THEN** a question with a complete, exact file scope links its original ID and open status to every mapped capability for those files
- **AND** questions with incomplete scope remain visible as awaiting attribution, with their original source
- **AND** a missing or opaque source is reported as unknown, separately from a recognized ledger containing zero open questions
- **AND** resolved questions leave the open view and remain available in the original ledger after a clean checkout
- **AND** the view preserves the existing execution results, input freshness, run identities, and fingerprints for the same project files and run evidence
