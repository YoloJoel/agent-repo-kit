# Performance protocol 1

Use the current service Spec or approved project budget as authority for an accepted contract. Choose concrete affected path or directory prefixes for `paths`. Include ingress, shared dependencies and their configuration when relevant. Keep the authority clause, collector code, fixed load, fixture definitions and measurement configuration in versioned inputs. Use separate ordinary business checks in `policy.checks` and the behavior plan for characterization and functional regression.

```json
{
  "schema_version": 1,
  "id": "query-budget",
  "source": {"path": "openspec/specs/query/spec.md", "clause": "REQ-QUERY-PERF"},
  "paths": ["src/query/", "config/shared-worker.json"],
  "inputs": ["tools/measure-query.py", "tests/fixtures/query-load.json"],
  "check": "measure-query",
  "conditions": {
    "workload": {"profile": "representative", "jobs": 1000},
    "environment": {"runtime": "project-runner-v1", "tier": "test"},
    "resource_limits": {"concurrency": 2},
    "warmup": 2,
    "window_seconds": 30,
    "repetitions": 5
  },
  "metrics": {
    "batch-p99": {
      "unit": "ms", "boundary": "public API end-to-end", "denominator": "completed request",
      "aggregate": "max", "direction": "lower", "absolute": 100, "relative_max_regression_pct": 5
    }
  },
  "guards": {"behavior": ["completed-work"], "resource": ["released"], "fault": ["neighbor-progress"]}
}
```

Map accepted agreements in `.ai/policy.json` under `performance_contracts`, for example `{"query-budget": "contracts/query-budget.json"}`. Register the required collector check with `"argv": ["{python}", "hack/ai/assets/performance_gate.py", "{python}", "tools/measure-query.py"]`. The gate requires a verified protocol invocation, so an old engine that attempts to run this required command cannot treat it as success. The newer engine skips it for unrelated scopes. List each directly invoked repository file in `inputs`, including a local executable or an interpreter script passed by its literal argument. Use the check working directory when resolving arguments. Declare tooling located through imports, modules or shell commands explicitly as needed. It runs only as a collector, separate from behavior checks. Confirm the gate and runtime both exist at the consumer before registering a mapping. An old runtime without the required project check remains old-protocol evidence.

For a task-specific agreement, keep the existing behavior-plan `cases` and add `"performance": [{"agreement": "contracts/query-experiment.json"}]`. To replace an accepted agreement, use the same ID in a separate target file, cite the approved Change delta, and add `"replaces": "query-budget"` and `"decision": "docs/adr/0042-query-budget.md"` to the entry. The Accepted ADR contains `Performance-Transition: query-budget OLD_SHA256 TARGET_SHA256`, binding the exact old and target agreement bytes. Record the consumer impact and conditions of adoption in the decision. Keep the accepted mapping and file unchanged through the active Change. Synchronize the accepted mapping with the native archive. Accepted agreements follow complete Git policy history and approved archive transitions. A behavior checkpoint does not reset their thresholds. In a shallow clone, restore complete history before verifying inherited criteria, even if the candidate removed a registration that is still visible at a comparison revision. For projects without Git, keep the local governance receipt written to `.ai/established.json` by the original initializer. It records complete registrations and Accepted ADR identities, and advances verified scope and Accepted ADR identities together. Excluded paths retain their prior state, and the next Change compares with the latest accepted files, including governed Markdown configuration. Restore missing receipts from a trusted project copy. Reinitializing an existing installation does not infer past acceptance from the current files. Accepted ADR content is immutable, including when the Change supplies an explicit Git base. Absolute breaches by the original remain in the output even when the candidate repairs them. Required metric failures are always visible and block adoption under the evaluated agreement. A one-time operational exception can be recorded in the Change decision with scope, expiration and recovery, with the original gate outcome left visible.

The collector reads `ARK_PERFORMANCE_REPORT`, `ARK_PERFORMANCE_PHASE` (`baseline` or `candidate`), `ARK_PERFORMANCE_ID` and `ARK_RUN_ID`. It writes new UTF-8 JSON at the report path. Use observed values, not copied contract values, for comparable conditions and metric scope. Report actual workload inputs, tier/runtime and effective limits. Give each required metric exactly the prescribed repetitions, after warmup, and emit each guard assertion for each observation. Example data shape follows.

```json
{
  "schema_version": 1,
  "run_id": "the value of ARK_RUN_ID",
  "experiment": "query-budget",
  "phase": "candidate",
  "conditions": {"workload": {}, "environment": {}, "resource_limits": {}, "warmup": 2, "window_seconds": 30, "repetitions": 5},
  "samples": {"batch-p99": {"unit": "ms", "boundary": "public API end-to-end", "denominator": "completed request", "values": [31, 34, 32, 33, 35]}},
  "guards": {"behavior": {"completed-work": [true, true, true, true, true]}, "resource": {"released": [true, true, true, true, true]}, "fault": {"neighbor-progress": [true, true, true, true, true]}}
}
```

Use `min`, `max`, `mean`, `median`, or nearest-rank `p99`. Relative regression uses `100 × (candidate − original) / |original|` for lower-is-better measures and the reversed sign for higher-is-better measures. A negative threshold requires an improvement. A zero original leaves a relative result pending. All required gates must pass; `required: false` makes a metric observational. Comparable inputs require the same predefined conditions and metric unit, boundary and denominator. To compare distinct intended conditions, define separate experiments and describe which results can be generalized.

Run `ready` to freeze every explicit experiment before implementation, including an absolute-only experiment. Absolute-only readiness records the protocol without collecting an original sample. Restore the recorded criteria if an experiment changes unexpectedly; establish a new Change and freeze a new version for an intentional change. Keep original pointers and content-addressed snapshots in the existing Change and baseline evidence paths. The output JSON and command log for each candidate run remain in its `.ai/runtime/runs/` directory, outside the input signature. The closure check reopens the candidate sample for the specific delivery run, checks its digest and recomputes the decision. Rerun delivery if the local sample is missing or damaged. Copy reviewed raw material to the project's evidence location if another checkout must recompute it. A changed agreement, measurement input, collector definition or baseline environment invalidates the pair. Restore the frozen inputs or collect a new baseline on the genuinely original version. Preserve the old evidence. Report command execution and semantic or external limitations separately.

For a time-limited operational decision, an agreement may list Accepted decision paths in
`exceptions`. Each ADR declares `Performance-Exception: AGREEMENT_ID METRIC CHANGE_ID`,
`Exception-Scope: path/one, path/two`, `Expires: YYYY-MM-DDTHH:MM:SSZ` and a `Recovery:` action.
Delivery reports whether the operation applies to the current Change and its actual governed
paths at the recorded UTC time. The metric and guard verdicts still determine the gate outcome.
Both the source and destination of an affected rename must be inside the exception scope.
