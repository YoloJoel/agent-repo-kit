# Native engineering verification and reproducibility

Read when establishing commands or interpreting test failures. Use `engineering-status` for
read-only source/test stack ranges and mapped command availability. It does not test external
services, install tools or prove runtime readiness. Configure actual roots, including nonstandard
C/C++ test directories and separate Java modules. Unknown stacks use the same argv/evidence
protocol; do not guess support from a file extension.

During knowledge-only onboarding, execute confirmed `policy.checks` with `baseline verify`
or `baseline verify --check NAME ...`. It saves exact argv/cwd, unedited output, exit/status,
available native case reports and input hashes in a unique run directory without a Change.
Candidates are not executable checks. Unselected/manual/external/unavailable checks stay
unexecuted; do not replace them with success declarations. Changed bound inputs invalidate
the run. If a necessary exploratory command is run directly, capture its command, cwd,
exit/status and original output during execution; later narrative is not an execution log.

To opt a confirmed native validator into local `ark check --base REF`, add
`"also_on_paths": ["manual/events.md", "manual/subscribers.md"]` to its existing
delivery command in `policy.checks`. Register exact repository files. Confirm the installed
consumer kernel supports the field by running a broken and repaired document pair on a
reviewed registration already present at the comparison revision. A policy change that
removes or expands a matching registration needs independent review before it can be used.
Inspect `document_checks` for matched paths, the current run and its log. Documentation-only
execution leaves the business count unchanged. Unbound inputs and unavailable tools stay
visible in the local result. List supporting inputs explicitly when the validator reads them.
The check distinguishes committed, staged and worktree changes. A relevant staged change
requires a matching index checkout of every known command input. The comparison uses the
index's versioned attributes in an isolated Git view with external filters disabled. Machine
line-ending defaults do not establish staged proof. Reproducible staged bytes use LF by
default for text and respect explicit versioned conversions such as `text eol=crlf`.
Inputs that cannot be reconstructed stay pending. The final diff is checked against the normal
business scope gates. A newly matched registration needs a fresh check. Retain native case
reports with the current run and its original log. Without a Git comparison, document routing stays pending and
independently runnable business checks retain their results.
When file routing is active, `check` reports local evidence only. Use the project's existing
explicit delivery and close entries to record its approval and archive inputs.

| Stack | Inspect before confirming commands | Typical native execution (adapt, do not copy blindly) |
| --- | --- | --- |
| C/C++ | CMake/Make targets, toolchain, features, ABI, native libraries, gtest/CTest setup, mocks | Configure/build existing targets; run ctest or actual test binary with recorded filters |
| Java | Wrapper/Maven/Gradle versions, modules, profiles, JDK, test plugins, skipped tests | Existing wrapper verify/test command; distinguish package/compile from tests |
| Python | Environment, source import roots, unittest/pytest conventions and dependencies | Actual project's native test command |

Persist reproduction evidence with each actual run: source commit AND dirty-source hashes,
exact argv/cwd, compiler/JDK/build-tool versions, OS/architecture, flags/features, selected modules,
dependency conditions, generated reports and exit/log results. Avoid dumping secrets/environment
credentials. If a local WSL/toolchain patch is needed, save its exact diff/hash and reason outside
immutable source snapshots; say whether the tested inputs include it. A clean-repo success cannot
be claimed from a patched worktree. Repository portability changes are a separate scoped change.

Distinguish PASS, actual test FAIL, crash/signal, NOT_RUN/unavailable service and filtered/skipped
scope. Do not relabel SIGILL as harmless because the test existed previously; investigate compiler,
architecture, mock framework and actual implementation, retaining uncertainty. Redis/DB absence
blocks dependent cases; it is neither a business pass nor evidence all remaining failures are
environmental. A filtered rerun is a different scope, not the full suite.

A CTest target is often a wrapper, not a GoogleTest case. Inspect the actual binary's test listing
and the effective filter, including parameterized names; then require the selected cases in a
fresh native report. A wrapper exit code 0 with `Running 0 tests from 0 test suites` is not PASS.
The runner conservatively flags explicit GoogleTest, unittest and CTest zero-selection output;
it does not infer total case counts from text. An aggregate command may run other suites.
Other tools still need native case evidence.
JUnit `status=notrun`, `result=suppressed`, disabled/skipped cases and empty native wrapper output
remain NOT_RUN. An assertion mapping needs the full statement inside its cited line interval;
a macro prefix/helper name or test declaration alone does not establish an executed assertion.

A historical record is not this run. Evaluate reuse against source/worktree, test/filter, build,
dependency and environment identity; date alone neither proves freshness nor proves invalidity.
Retain the historical full-suite failures even if a selected later run succeeds.

Tie assertions to actual checks with behavior-model.md. If interception fails, inspect a lower
boundary, adapter seam, transport harness or integration replay. Never weaken production behavior,
remove meaningful assertions or switch to manual merely to turn the result green. A justified
method change must retain history, alternatives, unverified scope and actual review. Manual tests
still need reproducible steps/expected output and actual execution evidence before verification.

Behavior-linked commands must produce actual execution evidence. Python script/-m/-c commands
can use the bundled assertion-line probe; uncalled assertions remain NOT_RUN. This probe reports
lines reached, not test-framework cases or semantic adequacy. It does not trace subprocesses.
For other runtimes or unsupported Python flags, configure `case_report` on the check:
`{"format":"junit","required_cases":["Suite::case"]}` or `format: ark-json`.
Write the report to `{case_report}` or ARK_CASE_REPORT; JSON requires schema_version 1, the
current ARK_RUN_ID and cases with unique id/status (PASS/FAIL/NOT_RUN; represent skipped cases
as NOT_RUN). JUnit IDs use
classname::name (name alone if classname is absent). Reports must be written in this run's
fresh path. For downstream consumer checks, the JUnit producer must set the root attribute
`ark_run_id` to the current `ARK_RUN_ID`. The JSON adapter uses its `run_id` field. A report from
a different invocation is unproven even when copied into the expected path.
Use behavior-plan `observations: {"check-name":["tests/file.py:L8"]}` (or native case IDs)
to require precise observations. Legacy preserve fixtures require a passing assertion in each
declared fixture; migrate critical behavior to exact IDs. Command PASS, skipped/missing required
cases and behavior PASS are separate. Review the test's final consumer/state observation, and
run a scoped correct→wrong→restored experiment for critical retained behavior.

Do not require all historical defects/tests to be repaired for a knowledge-only onboarding.
Report knowledge review, behavior evidence, build, selected tests, full-suite result and outstanding
debt independently. For later development, execute original affected behavior before risky changes,
then preserved regression and intended acceptance using the existing behavior-plan workflow.

For the goal-to-Change workflow, see `hack/ai/assets/engineering-standard.md`. Map each critical
consumer to actual behavior case IDs with the optional `consumers` object in the plan. Check
the observation at the consumer boundary, including failure paths. Omit the object when no
critical consumer is in scope. The `ready` result cannot establish the target. Bind an
observation for the target and verify it at `delivery`.

For a promise that must survive the Change, add `"continuity": ["path/to/runtime"]` beside
`consumers`. Give each enrolled case an explicit `observations` mapping and fixture paths.
Use `observation_inputs` on a case to include supporting files beyond its fixture and direct command
arguments. Direct Python scripts and resolvable project modules are bound as execution inputs,
including package initializers and the package entry point. An unresolved module leaves the
observation pending. Keep indirect imports and supporting files in the explicit declaration.
Close validates the raw results and records the effective plan, Proposal, scope, complete Spec
file set and verified observation inputs. Commit the acceptance receipt and the native archive together. An
external `policy.behavior_plans` entry produces a frozen `consumer-plan.json` in the native archive.
Later Changes touching registered runtime inputs receive `inherited_consumers` and require the
verified observations in the current run. For a deliberate replacement, provide a target case
with `replaces`, the original `before_checks` and observed case IDs, and an Accepted ADR with
`Consumer-Transition: CONSUMER OLD_CASE OLD_SHA256 NEW_SHA256`. The identities come from the
archived receipt and the candidate verification report. Run `ready` with the exact original inputs
for this Change, even if the replacement only affects tests. Keep its `consumer-original.json`
with the Change. Delivery, ordinary check and close verify that file against the trusted accepted
baseline and relevant original inputs. Commit native archives with their accepted runtime input
changes so Git can verify their publication. A matching baseline can reuse the proof in a clean
worktree. If the accepted inputs change, restore the correct original, then rerun `ready`.
You can repeat delivery after committing already verified runtime bytes. The accepted input
records remain stable across comparison points, and a verified deletion records the absence.
Within a Change's explicit scope, delivery, ordinary check and close also compare managed runtime
inputs with the accepted baseline. A Git-confirmed rename keeps both endpoints for that scope check,
including across a narrower comparison. Scope exclusions apply to both endpoints and to publication.
The affected Change's witnessed ready revision remains a Git comparison for recovering those endpoints.
Keep the ready outcome (`*.ready.json`) with its original behavior snapshot. The outcome binds
the successful run to the Change, original source revision and snapshot digest so the same
evidence can be checked in a fresh worktree. For an older anchor without its bound outcome,
restore the original inputs and run `ready` again before delivery.
Keep the close-generated `consumer-runtime.json` with the native archive. It records the accepted
input digests, the Change, the preceding runtime versions, the delivery run and the effective scope.
For a Git-backed native Change, retain the close-generated `consumer-scope.json` and
`native-delivery.json` with the archive. They bind the Proposal, scope policy and inference sources
to the final successful delivery run, fingerprint and revision. This applies to ordinary Changes
and persistent consumers, including policy defaults. Closing the same delivery keeps the evidence
bytes stable. After another delivery run, close again before archiving to bind the new evidence.
Use explicit Scope for intended paths,
including new or non-versioned paths. The parser recognizes a legacy bare reference from
versioned paths or the ledger at that revision. Archive replay uses the bound inputs regardless
of when unrelated files are committed.

Older archives can recover explicit paths or a provable historical policy default. Contextual
references matter only if they could change the effective scope. If the scope remains uncertain,
restore the original delivery evidence or verify a follow-up with explicit Scope. Successor Changes verify the linkage in archive
order, including when a later Change restores earlier bytes.
The replacement inherits the accepted coverage of the former observation. An identity-change
decision alone cannot adjust that coverage. A subsequent approved restoration makes the old
observation required again. If archived Spec files drift, restore the accepted file set and
contents. A later comparison commit supplies no substitute for a missing manifest.
Report unverified external peers separately.

For an inherited absolute performance clause, verify the candidate under the contract's
conditions and retain original functional characterization. For a relative budget, obtain
original and candidate samples under comparable conditions. Reuse scoped project-native
checks. Once a check is configured globally for delivery it runs as global project policy,
so keep a single Change's exploratory measurement scoped to that Change. Record missing
conditions and keep the clause pending until the required evidence exists.

Use the same AGENTS/standard/policy/checker through Claude, Codex, OpenCode or direct conversation.
Initialization and later upgrades preserve mappings/history and merge manual conflicts explicitly.
Hook trust/loading is host-owned; no native OpenCode lifecycle plugin is asserted. A manual Agent
can read the installed Skill and repository instructions and run the vendored Python entry.
