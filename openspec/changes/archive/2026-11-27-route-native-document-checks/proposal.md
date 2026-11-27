## Why

A project can register its native documentation validator and still receive a passing local check on contradictory publisher and subscriber documents. A docs-only Change keeps the structural fast path, so established project validation needs an explicit way to run on those files.

## What Changes

- Extend a confirmed `policy.checks` delivery command with optional exact `also_on_paths` files for local `ark check`.
- Select commands from the actual Git diff, verify their registration at the comparison, and report each current run or missing evidence separately from business execution.
- Preserve existing Change routing, project validators, published acceptance and repository history. Adoption is an explicit project policy decision.

## Capabilities

### Modified Capabilities

- `toolkit` adds path-triggered execution of confirmed project documentation checks to the local verification workflow.

## Impact

Opted-in consumer policy, local check reports, runtime assets and installed Skills. Existing projects remain on their current route until they adopt specific paths. CI, release flows and native archive ownership stay with their existing entry points.
