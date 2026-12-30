# Core Authoring Protocol (High-Signal Checklist)

Use this single reference alongside `SKILL.md` on the standard drafting path. Inspect actual source code before writing clauses; never edit business code to make generated prose true. Commands reporting `PENDING` exit with code `2` (normal for incremental progress); avoid chaining them with `&&` and inspect JSON stdout instead.

## 1. Five Decisive Source & Hazard Checks

Pair every `decision_hazards` clue from `baseline discover` or `baseline work-packet` with these five checks:

1. **Entry & Validation Order:** Trace from the public entry/registration through every guard. Verify whether invalid arguments raise *before* mutating instance state, IDs, or counters.
2. **Collection Cardinality & Duplicate Registration (`state-mutation`):** Check whether registering or adding the same `(topic, handler)` or key twice appends a second independent entry, overwrites, or deduplicates. Trace what removing one `entry_id` leaves active.
3. **Omitted Sentinel vs Explicit `None` (`default-sentinel`):** Check private sentinels (`UNSET = object()`) vs `None` vs explicit values—both at registration time and after dynamic default updates (`update_default_*`). State clearly which entries inherit later default changes and which stay pinned.
4. **Callback Reentrancy & Retry Cancellation (`callback-or-reentrancy`):** Check snapshot vs live collection iteration during dispatch. Trace what happens when callback 1 unregisters callback 2, or unregisters its own `entry_id` and then raises an error: do retries stop immediately, does the entry stay removed, and how do failure counters and error maps update?
5. **Partial Commit Before Downstream Failure (`exception-side-effect`):** Trace mutations committed before a later callback or audit/transport sink raises. State explicitly whether prior state/counters remain committed or roll back and which exception propagates.

6. **Business-generic high-risk checks:** Trace exact status/error codes, missing/null inputs, equality thresholds, length/capacity limits, ordering of validation and effects, state transitions and rollback, concurrent ownership/retry/recovery, and effective runtime build/configuration precedence. Compare a normal input with its nearest contrasting input from the real source; write independently observable fields (return, error, state, outgoing effect, persistence) for each applicable path. Do not mark an uninspected variant N/A.

### Source-first extraction loop (before prose)

Use contiguous source slices (or complete local files) together with the cue index to seek distinct reachable decisions, not to mechanically generate one clause per syntax token. Inspect the unshown ranges and page the full indexed clues per file. Retain unresolved dispatch, build selection and external consumers as gaps. For each relevant entry, identify a normal and nearest contrasting reachable input or prior state; trace early rejection, downstream failures and effects (including unchanged state), and distinguish the exact caller-visible return/error from internal results. For example, a guard may accept a value at the threshold but its downstream sink may throw after a counter changes: the Spec must describe the threshold, failure, counter state and propagated result, not just acceptance. Record these stimuli and typed outcome fields with source anchors as source cases before the Spec draft; use case-drafts to transport the exact typed stimuli and all outcomes into candidate Scenario text before consolidating prose; merge related cases into coherent behavior groups. A cue without a reachable observable effect may be excluded only after inspecting its context and recording a reason. Neither syntax nor file counts establish independent behavioral coverage.

## 2. Spec Self-Containment Gate (Preventing `ambiguous` Blind Readback)

Re-read `openspec/specs/<capability>/spec.md` with source hidden. A blind Spec-only reader MUST be able to derive every observable outcome without guessing; carry the contrasting cases into frozen readback and keep hypotheses or unsupported outcomes pending:
- Exact input types/validation rules, initial defaults, and dynamic update precedence.
- Duplicate registration cardinality, ordering, and unregister return values (`True`/`False`).
- Reentrancy rules (snapshot vs live check, self-unregister + error retry stopping, counter deltas).
- Return dictionary/value shapes, side effects, and propagated exception types.
- Keep file/line citations out of Spec prose; use `Baseline: docs/baseline/contracts/<cap>.md` (or mapped contract path) for provenance.

### Canonical current Requirement structure

Use the native format and a real registered Baseline contract path (write and register the
contract with `ark baseline register --kind contract --document <path> --files <sources> --reviewer <id>`
before linking; never use the example path as a placeholder). After writing the real
Requirements, use `ark baseline promote --document <path> --requirements <IDs> --decision <preservation-record> --reviewer <id>`
to record the selected current promises. The only native Verification values are automated, manual, and external.
Describe the intended method; missing actual evidence stays PENDING/NOT_RUN rather than
inventing a passing label or switching method. Use the same Requirement ID in the registered
contract/promotion and compiled units. For example:

```markdown
### Requirement: REQ-DISP-001 Register and dispatch handlers
Verification: automated
Baseline: docs/baseline/contracts/task-dispatch.md
Registration SHALL append a new entry for each valid registration, and dispatch SHALL invoke each active entry independently.
#### Scenario: Duplicate registration
- WHEN the same callable is registered twice on jobs and dispatch("jobs", "a") is called
- THEN active_count is 2 and call_count is 2
- AND delivered is ["v:1", "v:2"]
```

For each actual Scenario, bind its exact name to the relevant source-case question in the
compact draft. Compilation is not the independent comparison: preserve PENDING until the
frozen Spec-only reader and judge have been bound using behavior-bind-readback.

## 3. Compact Authoring Templates

### A. Capability Map (`docs/baseline/capability-map.json`)
```json
{
  "capabilities": [
    {
      "id": "task-dispatch",
      "kind": "business",
      "status": "specified",
      "purpose": "Register, unregister, configure retries, and dispatch topic handlers.",
      "sources": ["dispatcher.py", "config.py"],
      "requirements": ["REQ-DISP-001"],
      "source_cases": [
        {
          "id": "dup-reg",
          "stimulus": "Register fn twice on 'jobs' then dispatch('jobs', 'a').",
          "path": "dispatcher.py",
          "reference": "dispatcher.py:L31-L40",
          "outcome_fields": ["active_count", "call_count", "delivered"],
          "source_outcome": {"active_count": 2, "call_count": 2, "delivered": ["v:1", "v:2"]}
        }
      ]
    }
  ]
}
```

### B. Compact Draft (`docs/baseline/draft-<cap>.json` for `baseline behavior-compile`)
```json
{
  "schema_version": 1,
  "capability": "task-dispatch",
  "sources": ["dispatcher.py", "config.py"],
  "not_applicable_surfaces": {
    "messages": "In-memory synchronous dispatcher; no external broker."
  },
  "units": [
    {
      "id": "BEH-DISP-001",
      "surface": "api",
      "requirement": "REQ-DISP-001",
      "scenarios": ["Duplicate registration"],
      "trigger": "register(topic, handler, retries=UNSET)",
      "condition": "topic is non-empty str and handler is callable",
      "outcome": "Appends new entry_id without deduplicating (topic, handler).",
      "confidence": "verified",
      "disposition": "current",
      "anchors": [
        {"reference": "dispatcher.py:L31-L40", "role": "entry", "explains": "Validates and appends entry."},
        {"reference": "dispatcher.py:L39", "role": "effect", "explains": "Appends _Entry unconditionally."}
      ],
      "applicable_dimensions": ["normal", "boundary"],
      "not_applicable_dimensions_reason": {
        "concurrency": "Single-threaded in-memory dispatcher."
      },
      "challenge": {
        "counterexample": "Register same fn twice and dispatch once.",
        "alternative": "Second call could deduplicate.",
        "result": "supported",
        "reason": "Two distinct entry_id entries remain active and both execute."
      },
      "readback_questions": ["dup-reg"],
      "tests": [
        {
          "reference": "tests/test_dispatcher.py:L15",
          "input": "register twice then dispatch",
          "expected": "2 calls",
          "assertion": "assert len(res['delivered']) == 2",
          "detects": "Deduplicating returns 1 call.",
          "checks": ["unit"],
          "counterexample_case": "tests/test_dispatcher.py:L15"
        }
      ]
    }
  ]
}
```
- **Valid `role`:** `entry`, `branch`, `call`, `effect`, `definition`, `config-use`
- **Valid `dimensions`:** `normal`, `negative`, `boundary`, `recovery`, `concurrency`, `resources`, `compatibility`
- **Valid `surface`:** `api`, `messages`, `configuration`, `lifecycle`, `computation`, `upgrade`, `storage`, `background`, `operations`, `observability`, `build`
*Unstated dimensions and surfaces stay `unknown` automatically; never fabricate `reviewed` without inspecting them.*

### C. Discovery Reconciliation (`docs/baseline/discovery-review.json`)
```json
{
  "schema_version": 1,
  "candidates": [
    {"id": "SRC-...", "source_sha256": "...", "disposition": "specified", "reason": "Covered by REQ-DISP-001.", "requirements": ["REQ-DISP-001"], "source_cases": ["dup-reg"]}
  ]
}
```

### D. Two-Pass Source Audit (`docs/baseline/source-audit.json`)
```json
{
  "review_mode": "same-agent-separate-pass",
  "passes": [
    {"kind": "source-first", "sources": [{"path": "dispatcher.py", "evidence": "dispatcher.py:L1-L99", "checked": "All branches and hazards"}], "artifacts": [{"path": "openspec/specs/task-dispatch/spec.md", "checked": "Clauses and scenarios"}], "findings": []},
    {"kind": "source-recheck", "sources": [{"path": "dispatcher.py", "evidence": "dispatcher.py:L1-L99", "checked": "Post-fix recheck"}], "artifacts": [{"path": "openspec/specs/task-dispatch/spec.md", "checked": "Rechecked scenarios"}], "findings": []}
  ],
  "quality_checks": [
    {"topic": "project-entry", "status": "PASS", "checked": "AGENTS entrance checked."},
    {"topic": "capability-coverage", "status": "PASS", "checked": "All 7 surfaces mapped."},
    {"topic": "spec-self-containment", "status": "PASS", "checked": "Spec readable without source."}
  ]
}
```
