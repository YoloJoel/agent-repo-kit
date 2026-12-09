## MODIFIED Requirements

### Requirement: Complete existing behavior specification handoff (REQ-BASELINE-SPEC-001)

Verification: automated

Default onboarding SHALL continue from source-backed Baseline contracts to current observable Specs at the mapped path without another prompt. It SHALL preserve requirement IDs, record evidence and preservation reasoning, and separate defects/conflicts/unknowns from accepted promises. Handoff SHALL distinguish linkage, missing verification and actual execution. Explicit analysis-only scope SHALL exclude specification and report that boundary.

#### Scenario: Ungoverned existing repository
- WHEN baseline-repo is invoked without extra parameters
- THEN it writes/reuses meaningful current specs and scenarios with stable Baseline contract links
- AND does not require native OpenSpec CLI initialization for authoring files

#### Scenario: Preserve implementation evidence when revising a specification
- WHEN drafting or revising a current Spec or change delta
- THEN the promise retains its preconditions, observable results and stable contract links
- AND exact implementation/test line citations belong in supporting evidence
- AND a direct code line citation in Spec prose produces a file-and-line validation finding

#### Scenario: Missing specification or verification
- WHEN reviewed contracts lack current requirements or links
- THEN the handoff remains PENDING rather than claiming inventory-only completion
- WHEN the specification exists but lacks applicable tests/check mappings
- THEN specification status may PASS while verification remains PENDING

#### Scenario: Changed evidence or removed promises
- WHEN source, contract or preservation evidence changes, or a linked requirement disappears
- THEN the handoff reports stale PENDING or missing-requirement FAIL respectively

#### Scenario: Empty verification target set
- WHEN no promoted current requirements are evaluated in the selected contract scope
- THEN verification status is PENDING and the evaluated requirement count is zero
- AND unrelated promoted requirements do not supply targets for that scope
- AND a nonempty mapping result reports its evaluated requirement count without claiming test execution
- AND whole-repository onboarding evaluates all active current requirements, including unpromoted ones, and reports zero-target PENDING without inventing missing mappings
- AND native REMOVED or RENAMED metadata does not count as a current requirement or qualify for promotion
