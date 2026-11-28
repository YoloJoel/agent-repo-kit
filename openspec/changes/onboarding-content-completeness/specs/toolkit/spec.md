## MODIFIED Requirements

### Requirement: Complete project configuration and final onboarding evidence (REQ-ONBOARDING-CONTENT-001)

Verification: automated

Onboarding SHALL reconcile applicable OpenSpec schema/context/rules with source-backed facts while preserving human/native content. It SHALL check current contracts independently of the registry, refresh Baseline navigation and re-evaluate final structure/declarations after edits. Final records SHALL bind actual inputs; later or concurrent input changes prevent current completion.

#### Scenario: Review generated configuration honestly
- WHEN configuration is generated or reconciled
- THEN schema, rules, comments and human edits are preserved, generation is distinguished from actual content review, and native CLI reading/validation is reported separately
- AND bounded guards/review hashes are not described as general YAML/schema parsing or semantic certification

#### Scenario: Preserve non-PASS verification and limited structure
- WHEN tests/check mappings are missing or the Spec tree is empty
- THEN missing mappings remain non-PASS without inferred execution, and empty-spec structure PASS declares limited scope without claiming semantic onboarding

#### Scenario: Inputs change during the final check
- WHEN source, configuration, tests, registry or audit inputs change while final onboarding is being evaluated
- THEN the final result cannot be complete

#### Scenario: Empty or framework/language-only config
- WHEN a project has no substantive context or applicable artifact rules
- THEN configuration content remains pending even if native setup or structure checks previously passed
- AND generation alone does not record an actual review or native CLI validation

#### Scenario: Native schema and human configuration
- GIVEN native configuration or an edited generated configuration
- WHEN refresh or upgrade runs
- THEN the existing content is preserved for in-place reconciliation and actual review
- AND an established non-OpenSpec mapping does not acquire a competing OpenSpec workflow

#### Scenario: Referenced contract missing from registry
- GIVEN a current specification cites a contract that was not registered
- WHEN baseline specification/onboarding status runs
- THEN the contract is discovered, completion is blocked and its artifact remains expected for source audit

#### Scenario: Navigation refresh
- WHEN knowledge is registered, promoted or retired
- THEN generated navigation reflects the declaration while retaining native front matter and prose
- WHEN source changes make knowledge stale
- THEN navigation needs refresh rather than continuing to imply fresh evidence

#### Scenario: Final snapshot and changed audit input
- WHEN a final onboarding declaration is recorded after all final artifact and audit-registration edits
- THEN its current inputs and limited verification scope are stored
- WHEN source, configuration, tests, registry or audit evidence subsequently changes
- THEN the previous final record is stale and cannot establish current completion
- WHEN only a timestamp changes without input bytes changing
- THEN timestamp ordering alone does not invalidate that record
