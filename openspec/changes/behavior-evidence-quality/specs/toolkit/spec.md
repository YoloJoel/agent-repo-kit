## MODIFIED Requirements

### Requirement: REQ-BEHAVIOR-QUALITY-001 Behavior evidence and candidate review

Verification: automated

Existing-code onboarding SHALL require source-derived behavior review separately from file coverage. Reviews SHALL bind source/Spec/test/policy inputs, retain immutable snapshots and verification-change/removal dispositions, and expose declared transitive impact and new unmapped sources. The same affected-review conditions SHALL apply to local, CI, direct delivery and toolkit close.

#### Scenario: Review source-derived claims
- WHEN a behavior unit is reviewed
- THEN source-path/branch/effect obligations, every declared normative clause, attempted counterexamples, canonical same-condition conflicts and actual assertion/check mappings are assessed
- AND unknown/inferred/defect observations are retained without becoming new current promises
- AND coverage describes the declared discovered inventory, with execution assessed separately

#### Scenario: Review an intentional native delta
- WHEN a two-pass source/target/assertion candidate review supports intentional changes
- THEN it may support delivery without declaring the current baseline synchronized
- AND actual tests and native archive remain separate obligations

#### Scenario: Directory coverage and comment-only tests
- WHEN file/capability maps and REQ comments exist but observable-unit, effective-path, clause or assertion evidence is absent
- THEN existing-repository onboarding remains pending rather than being certified by structure or counts

#### Scenario: Contradiction, uncertainty and repeated contracts
- WHEN a current promise has an unresolved counterexample, inferred/unknown/defect support, or a declared same-key/same-condition contract conflict
- THEN the inconsistency prevents a successful behavior review
- WHEN a reviewed fact is intentionally not promoted or evidence is unavailable
- THEN its baseline/gap disposition and limited coverage remain explicit

#### Scenario: Source or test drift and candidate lifecycle
- WHEN affected source/test/spec evidence changes or a new unmapped production input appears
- THEN delivery/close cannot rely on stale behavior evidence, including when old impact units are empty
- WHEN an actual closed two-pass candidate audit covers all native targets, affected/new sources, current specs, inventory and actual assertion tests
- THEN candidate review may support delivery while the old current baseline remains pending refresh
- WHEN actual audit inputs or targets subsequently change
- THEN that candidate declaration is invalid until reviewed again

#### Scenario: Native readiness and meaningful regression probes
- WHEN the native toolchain or external prerequisites are unavailable
- THEN readiness/NOT_RUN is reported separately from actual build/test results
- WHEN an assertion sees original, deliberately broken and restored bounded sample behavior
- THEN actual pass/fail/pass results and logs are retained without certifying arbitrary projects

#### Scenario: Executable assertion location and native command cwd
- WHEN a claimed assertion exists only in a Python literal/docstring or supported C-family literal/comment, or only by joining disjoint selected ranges
- THEN it cannot satisfy the executable assertion-location obligation
- WHEN a configured relative executable uses the repository root or a declared subdirectory as cwd
- THEN readiness resolves it from that cwd and reports availability separately from execution

#### Scenario: Verified Baseline disagrees with a current shared fact
- GIVEN verified Baseline and current Spec units declare the same canonical key and effective condition
- WHEN their typed values differ
- THEN behavior review SHALL fail without silently discarding the Baseline observation
- AND different effective conditions SHALL remain distinct

#### Scenario: Older surface map or narrowed traversal omits responsibilities
- WHEN an older eight-surface inventory lacks operations, observability or build review
- THEN it SHALL remain readable with the missing surface reviews pending
- WHEN production/build/config inputs remain outside configured source_paths
- THEN coverage/discovery SHALL identify the omitted paths instead of certifying whole-repository coverage

#### Scenario: A macro prefix or skipped native case is offered as proof
- WHEN a native assertion snippet is unbalanced or occurs only inside another identifier
- THEN it SHALL not establish an executable assertion location
- WHEN a JUnit case is suppressed, disabled, skipped or contains an explicit zero-case GoogleTest marker
- THEN its case result SHALL be NOT_RUN unless an explicit failure/error makes it FAIL
- WHEN an otherwise successful command logs that zero-case marker within its inspected trailing log
- THEN command_status SHALL remain PASS while verification status is PENDING

#### Scenario: Current knowledge links point at absent local files
- WHEN a current Baseline/Spec/entry Markdown link points to a missing or unsafe local destination
- THEN structure and onboarding SHALL report a pending broken-link finding
- AND fenced examples, external URLs and raw historical evidence SHALL not be treated as current local destinations
