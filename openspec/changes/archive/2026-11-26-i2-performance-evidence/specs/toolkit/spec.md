## MODIFIED Requirements

### Requirement: Install through native plugin or Skill distribution (REQ-NATIVE-001)

Verification: automated and native-tool checks

Claude Code SHALL receive a native plugin and marketplace. All three Skills, including
optimize-performance, SHALL be installable from standard root skills/<name>/SKILL.md folders.
The initialize-repo folder SHALL work independently of the repository and Python packages.
Project initialization SHALL preserve installer-owned Skills without duplicating them.

#### Scenario: Initialize from a copied installed Skill

- GIVEN only the complete initialize-repo folder in a host's installed Skills directory
- WHEN the Agent invokes its bundled initializer
- THEN project rules/runtime are created, existing content is preserved, and installed
  Skills remain the platform's responsibility rather than copied into every repository

## ADDED Requirements

### Requirement: Verify scoped performance agreements through the common Change lifecycle (REQ-PERFORMANCE-001)

Verification: automated

The toolkit SHALL support optional versioned agreements for project-native performance
collectors, binding the source and collector inputs, workload, environment, limits, sampling
rules, metric semantics and thresholds. The same evaluator SHALL run for the task Skill and
ordinary Changes matched by affected paths, including mapped shared configuration.

#### Scenario: Candidate meets the applicable limits and guard assertions

- GIVEN an agreement and a confirmed original with comparable raw samples for each relative metric
- WHEN delivery collects the candidate samples for the same conditions and metric scope
- THEN the report retains the source and run fingerprints and raw evidence, evaluates all required absolute and relative limits, reports original limit breaches and reports behavior, resource and fault guards separately

#### Scenario: Failed or incomparable candidate evidence

- GIVEN an affected agreement with a required limit or guard
- WHEN a valid sample or guard shows a breach
- THEN delivery fails even if the ordinary functional tests pass
- WHEN evidence is insufficient, mismatched or stale and no valid evidence already establishes a breach
- THEN the affected obligation remains pending

#### Scenario: Ordinary work outside the agreement

- GIVEN an accepted agreement mapped to service and shared dependencies
- WHEN an ordinary Change edits unrelated documentation
- THEN normal lightweight verification applies without running the performance collector

#### Scenario: Proposed change to an accepted budget

- GIVEN an accepted agreement and a proposal to change the threshold or the measured conditions
- WHEN the author verifies the Change before native archive
- THEN the accepted agreement remains intact and the target is used only with a delta and an Accepted decision that binds the exact old and target agreements

#### Scenario: Freeze a scoped experiment and hand off a verified delivery

- GIVEN readiness for an explicit performance experiment, including an absolute-only experiment
- WHEN delivery recomputes the agreement against the frozen criteria and closure checks its recorded outcome
- THEN delivery requires the same criteria and bound collector inputs, and closure requires intact candidate samples that reproduce the passing judgment

#### Scenario: Retain an accepted performance agreement across behavior baselines

- GIVEN a registered performance agreement and a more recent behavior anchor
- WHEN an active Change proposes weaker metrics or an edited approval
- THEN ready, delivery and check retain the accepted agreements from Git policy history and require an unmodified Accepted decision for an authorized replacement

#### Scenario: Admission requires complete governance evidence

- GIVEN incomplete Git history or a registered agreement whose authority could not be verified
- WHEN a Change affects that agreement
- THEN verification reports missing acceptance evidence and preserves the last verified agreement, if any
- AND complete history or the original local governance receipt can reestablish the applicable authority

#### Scenario: Performance scope follows both rename endpoints

- GIVEN a performance path registered globally or in an active experiment and a rename across declared scope
- WHEN local verification reads the candidate difference
- THEN it checks both rename endpoints under the common scope rules

#### Scenario: Retain a visible registration in a shallow checkout

- GIVEN an agreement visible at a comparison revision or in readable shallow history
- WHEN readiness, delivery or ordinary check detects its removal or a change within the union of its earlier and candidate scopes, including when the identifier is unchanged
- THEN it reports missing acceptance evidence without collecting samples until complete history can confirm the obligation

#### Scenario: Advance only verified local files after acceptance

- GIVEN a local governance receipt and two successive Changes over governed files or Accepted ADRs
- WHEN a Change passes scope and delivery verification
- THEN its verified files and Accepted ADR identities advance together, and the next Change compares with the accepted state
- AND excluded or otherwise unverified files retain their previous evidence

#### Scenario: Replay an archived Change without advancing local acceptance

- GIVEN an archived Change and a valid local governance receipt
- WHEN delivery rechecks the archive immediately or after later Changes
- THEN it can re-evaluate evidence while retaining the current accepted files, ADR identities and agreements
- AND the first synchronization of a new approved agreement requires its verified active delivery receipt and the same accepted predecessor
- AND that first synchronization records the verified agreement and the exact digest of its registered file in one local acceptance update when the file belongs to the project inventory
- AND other files retain their recorded state, including when the registered agreement remains in the archive
