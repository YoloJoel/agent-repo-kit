## MODIFIED Requirements

### Requirement: Generate usable project artifacts (REQ-ARTIFACT-QUALITY-001)

Verification: automated

Onboarding SHALL produce a project-specific entrance, source-derived whole-scope capability map and independently understandable observable Specs with concrete Scenarios. Human/native rules SHALL be preserved. Uninspected or excluded business scope SHALL remain partial; Baseline citations cannot substitute for normative details and delegated current owners must exist.

#### Scenario: Curate the project entrance
- WHEN onboarding establishes the project entrance
- THEN it covers purpose/stack, constraints, asset navigation, source/runtime boundaries, confirmed commands, development workflow and authority
- AND it avoids a second outline or full build-manifest dump

#### Scenario: Declare actual quality and behavior scope
- WHEN reporting current onboarding quality
- THEN the report includes entry, whole-scope production/config/build capabilities, Specs and actual audit declarations
- AND current Specs determine observable inputs, rules, outputs, errors and side effects
- AND counts, format PASS, compilation or historical initialization do not establish semantic completeness or business-test execution

#### Scenario: Many build manifests
- WHEN a repository has dozens of module build files
- THEN AGENTS remains a structured project entrance and full inventory stays in context

#### Scenario: A few lifecycle specs but major code remains unanalyzed
- WHEN selected specs have valid IDs/links but production capabilities remain unmapped or unreviewed
- THEN current onboarding reports PARTIAL/PENDING with remaining scope

#### Scenario: Reference-only spec or missing current owner
- WHEN a current promise only delegates its normative body to Baseline or an uncreated required owner
- THEN the deterministic guard reports PENDING and source review must supply real contract detail

#### Scenario: Current quality versus old setup records
- WHEN a historical setup snapshot says PENDING and later compile checks passed
- THEN reports distinguish their phase/time/scope and current quality is recalculated
- AND actual business-test execution remains a separate reported outcome

#### Scenario: Add human notes around a generated project entrance
- GIVEN an existing generated project-specific entrance with source-backed facts
- WHEN human notes are added outside its intact managed block and the entry is refreshed
- THEN both the human notes and seven project sections are preserved
- AND a later initialization keeps that entrance rather than reducing it to generic integration
