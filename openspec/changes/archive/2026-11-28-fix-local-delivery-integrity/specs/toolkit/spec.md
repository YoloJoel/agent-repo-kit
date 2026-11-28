## MODIFIED Requirements

### Requirement: Reject incomplete local delivery evidence (REQ-INTEGRITY-001)

Verification: automated

Verification SHALL include unknown non-document inputs, configuration, build files and resources, with configurable runtime-read document paths. All effective requirements SHALL retain test references or required delivery-check mappings, even without a delta; mappings cannot downgrade manual/external declarations. Changed current knowledge SHALL be rechecked before full delivery, and explicit retirement SHALL preserve history.

#### Scenario: Modify a configuration file outside the former suffix list

- WHEN application.properties or an unknown runtime input changes without scoped work
- THEN local verification fails rather than returning document-only PASS

#### Scenario: Remove a test while unrelated tests still pass

- GIVEN a current automated requirement whose only reference is the removed test
- WHEN the remaining test suite passes
- THEN local verification remains PENDING until the effective requirement has valid coverage

#### Scenario: Deliver with a stale current explanation

- WHEN affected registered source or explanation changes
- THEN delivery stays PENDING until re-review or explicit retirement
- AND unrelated stale knowledge does not block a scoped task and original snapshots remain
