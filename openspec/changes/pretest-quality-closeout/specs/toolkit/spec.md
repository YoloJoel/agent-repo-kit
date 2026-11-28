## MODIFIED Requirements

### Requirement: Require real current delivery verification (REQ-VERIFY-001)

Verification: automated

Required checks SHALL actually run/pass or have current explicit external/manual evidence.
Missing, partial, stale or unavailable required checks SHALL prevent overall PASS.
Input mutation during checks SHALL fail. Handwritten/committed PASS alone SHALL not close work.

#### Scenario: Required command is unavailable

- GIVEN a required configured check
- WHEN its executable is missing
- THEN the check is NOT_RUN and delivery is PENDING

#### Scenario: Lightweight command mutates reviewed inputs

- GIVEN a content-bound lightweight declaration and a required command
- WHEN that command passes but changes reviewed inputs or the candidate diff during execution
- THEN the same run fails input currency and retains the actual command output


### Requirement: Preserve specification synchronization through archive (REQ-ARCHIVE-001)

Verification: automated

The toolkit SHALL reuse OpenSpec layout/workflows, record reviewed synchronization and
require fresh workspace delivery evidence. Archival SHALL retain valid in-Change artifact
references, usable CI and no stale active session pointer. Hashes SHALL NOT be described
as proof of semantic equivalence.

#### Scenario: Archive a verified change with an internal review artifact

- GIVEN synchronized current specs and a review artifact inside an active Change
- WHEN delivery passes and the Change is archived
- THEN the artifact reference resolves, candidate CI rechecks successfully and context
  does not point at a missing active checkpoint

#### Scenario: File-native archive remains native

- GIVEN a verified file-native change with no toolkit metadata sidecar
- WHEN toolkit close is requested before native synchronization and archive
- THEN it reports PENDING/native-archive-required with exit 2 and preserves the active files
- AND the selected native workflow remains responsible for synchronization and archive

#### Scenario: Retain the accepted scope of a Git-backed native Change

- GIVEN a Git-backed native Change has passed delivery verification
- WHEN toolkit close prepares it for native archive
- THEN it binds the exact final run, fingerprint and revision to the Proposal, scope policy and any path inference inputs
- AND this evidence is required for explicit scope, policy defaults and inferred scope, with or without persistent consumers
- AND repeating close for the same delivery preserves the evidence bytes
- AND archive replay uses the accepted inputs independently of the commits that publish the archive and later policy changes
- AND a new delivery requires its own final binding before archive replay can accept its scope


### Requirement: Validate engineering relations without binding the development tool (REQ-RELATIONS-001)

Verification: automated

The toolkit SHALL validate applicable current/delta scenarios, identities, references, ADR and knowledge relations. Native titles/renames and foreign IDs SHALL remain usable. Format exceptions SHALL be explicit, content-bound, expiring and unable to waive required business checks. Human report content and accepted history SHALL be preserved. Specification-stage success SHALL NOT count as delivery success.

#### Scenario: Review native specifications before implementation

- WHEN valid native proposal/tasks/delta files still contain unfinished implementation tasks
- THEN specification review can pass without running business commands
- AND delivery remains pending until applicable checks and tasks are complete

#### Scenario: Complete composite dependency identity

- WHEN Depends-On names a composite REQ identity whose current owner is missing
- THEN validation reports that complete missing identity as pending
- WHEN the actual complete identity is current
- THEN that missing-owner finding is cleared

#### Scenario: Explain an existing ADR structure blocker

- WHEN the existing ADR layout check finds required headings absent in a scanned file
- THEN the FAIL reports its stable project-relative path, the exact heading literals absent under the existing check and actionable project review guidance
- AND the guidance preserves Accepted originals and does not offer relocation or supersession as a way to clear their structure blocker
- AND the scan, strict outcome, lifecycle and Accepted-body protections, business gates and native OpenSpec verification retain their existing behavior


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

