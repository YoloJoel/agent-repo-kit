# ADR-0006: Project performance agreements and a selectable task Skill

Status: Accepted

## Context

ADR-0005 made project checks local and development-tool independent. Performance and
isolation changes need a dedicated entry to compare measurable tradeoffs. Ordinary Changes
can affect the same service budget through source, callers or shared configuration.

## Decision

This decision supersedes the two-Skill distribution convention of ADR-0005. Retain the
approach to local checks and native lifecycle ownership. Ship `optimize-performance`
alongside `initialize-repo` and `baseline-repo`. Both the task Skill and ordinary Changes
use the same scoped protocol through `ready`, `delivery` and `check`.

Projects own the metrics, authority clauses, representative workload and collector. Kit
freezes comparison inputs, binds original and candidate evidence, and evaluates all
applicable absolute limits, relative budgets and guards. Proposed replacements use a
separate agreement, Change delta and Accepted ADR that binds both versions.

## Alternatives

A benchmark-only Skill would leave ordinary deliveries unchecked. A mandatory benchmark
for every Change would add unnecessary work and encourage nominal results. Standardizing
one profiler would constrain projects without establishing representative workloads.

## Consequences

Applicable Changes require versioned evidence and must retain reviewable raw observations.
Ordinary unrelated Changes retain their existing path. The collector compatibility gate
requires an upgraded consumer runtime when the project enables the new protocol. The Kit
can check the evidence and decision linkage. Independent review establishes the adequacy
of the measurement, assertions and domain coverage.
