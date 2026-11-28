## MODIFIED Requirements

### Requirement: REQ-SOURCE-FACTS-001 Current clauses follow decisive source observations

Verification: manual

Onboarding SHALL record its source-derived capability map before drafting batches (requiring dispositions for omitted or reclassified capabilities), complete each batch through source facts, clauses and source challenge with visible assertion/readback gaps, and freeze Spec predictions before comparing source outcomes; disagreements fail, unclear cases stay pending and legacy inventories stay readable.

#### Scenario: Establish a fact before drafting
- WHEN a reviewer prepares a new current clause
- THEN existing Baseline/contract records retain the trigger/condition, actual outcome/side effects and decisive effective path for the same input domain
- AND literal sets, validation limits, safety, timing, precedence and lifecycle claims use actual registration, enforcement, trigger or override paths as applicable
- AND unknowns/defects keep explicit dispositions while accepted source/Spec conflicts retain decision history

#### Scenario: Assess assertion relevance separately from execution
- WHEN reviewing each clause and Scenario
- THEN the reviewer checks the actual test stimulus, reached branch and observed assertion
- AND missing or unrelated assertions remain verification gaps, actual execution is reported separately, and runtime declarations retain their consistency/currency scope

#### Scenario: A valid reference accompanies an incorrect expected result
- GIVEN the cited requirement and source anchors exist and unrelated tests pass
- WHEN the recorded Spec prediction differs from the recorded source outcome for the same stimulus
- THEN the current behavior review fails and identifies the behavior unit

#### Scenario: A legacy inventory lacks a Spec-only case
- WHEN the existing inventory is reviewed again
- THEN the missing comparison stays pending until the Spec and source have been reviewed

#### Scenario: A pending alternative shares a file with a specified capability
- WHEN a later batch omits the previously recorded alternative without a disposition
- THEN recording is rejected and the previous review snapshot remains available
- AND the changed live map cannot establish current coverage

#### Scenario: A definition disagrees with an effective path
- GIVEN a declared constant, validator or callback differs from effective registration, use or final installation
- WHEN current clauses are drafted and rechecked
- THEN the source record states the effective behavior and disposition with decisive evidence
- AND a defined capacity alone cannot establish safe validation or rejection

#### Scenario: Passing tests observe a different behavior
- GIVEN a passing initialization assertion and a separate unobserved temporal or dispatch promise
- WHEN its clause/scenario mapping is reviewed
- THEN that promise retains a verification gap
- AND execution counts remain separate from assertion and source-review coverage

#### Scenario: A mapped business capability has an unanswered source-derived question
- GIVEN an existing repository has two recorded source-derived inputs for the same capability
- WHEN a current requirement has a grounded readback for only one input
- THEN onboarding SHALL report one answered out of two and retain the other question as pending
- AND a comparison that disagrees with the recorded source outcome SHALL fail
- AND retiring a question or revising its stimulus or outcome SHALL require a disposition

#### Scenario: Whole responsibility pass precedes the first draft
- WHEN default existing-repository onboarding starts
- THEN the workflow SHALL reconcile entries and effects across all production roots before drafting its first capability
- AND operations, observability, build and local external-contract boundaries SHALL remain in scope
- WHEN a generated fact is corrected
- THEN the reviewer SHALL reconcile its current module, contract, case and Spec occurrences from source
- AND historical raw evidence SHALL remain intact
