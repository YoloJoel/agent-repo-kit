## MODIFIED Requirements

### Requirement: Automatic whole-repository onboarding (REQ-ONBOARDING-DEFAULTS-001)

Verification: manual

A bare initialization or baseline invocation SHALL cover all first-party behavior and relevant configuration/build inputs. The Agent SHALL continue batches without routine scope or continuation prompts, preserve remaining scope in checkpoints and distinguish batch from whole completion. Explicit user limits SHALL take priority, while real blockers remain visible and independent work continues.

#### Scenario: Resolve current authority before drafting
- WHEN preparing to author current specifications
- THEN the Agent reads actual rules/content, preserves authoritative paths and IDs, and otherwise uses OpenSpec layout
- AND it does not ask a routine doc/specs-versus-OpenSpec question or treat target designs as current promises

#### Scenario: Native setup is unavailable or unsafe
- WHEN a compatible installed CLI cannot safely initialize missing native setup noninteractively
- THEN native setup remains NOT_RUN, source-backed file authoring continues and package installation is not triggered

#### Scenario: Several business capabilities
- WHEN a bare invocation starts in an existing repository with several business capabilities
- THEN the Agent selects batch order and continues pending batches automatically
- AND retains the whole capability map as completion scope and reports genuine remaining gaps

#### Scenario: Current specification authority already exists
- GIVEN repository rules identify doc/specs as effective current specifications
- WHEN initialization runs
- THEN those paths and IDs are reused without migration or a competing OpenSpec spec tree

#### Scenario: Only target designs exist and native CLI is unavailable
- GIVEN doc/specs contains target designs and no current-spec authority is established
- WHEN bare initialization runs without an installed OpenSpec CLI
- THEN source-backed current specs are authored at openspec/specs and designs are preserved
- AND native initialization/validation is reported NOT_RUN separately from actual spec results

#### Scenario: Compatible native tool exists
- GIVEN a locally installed compatible CLI and missing native configuration
- WHEN initialization can run noninteractively without overwriting human or mapped assets
- THEN the Agent inspects installed help/version and performs native setup automatically
- AND reports actual native results without asking for a routine tooling choice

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
