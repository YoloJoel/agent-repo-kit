# Agent Repo Kit behavior

## Purpose

Generic repository initialization and continuing AI-assisted engineering. Skills own
semantic work; the CLI owns deterministic scaffolding, references, checks and evidence.

## Requirements

### Requirement: Prepare readback without rewriting reader decisions (REQ-READBACK-AUTHORING-001)

Verification: automated

The toolkit SHALL copy literal stimuli from the recorded capability map without outcomes or source anchors, and reject unasked recorded cases unless partial coverage is explicit. Frozen premise selectors SHALL resolve exact Requirement or Scenario blocks only from the reader packet, preserving submitted choices, whitespace and typed predictions, without inferring entailment, repairing wrong predictions or certifying source-case completeness.

#### Scenario: Recorded cases are omitted or paraphrased
- WHEN an opening omits a recorded stimulus without allowing partial coverage
- THEN it fails before replacing the active round
- AND distinct source cases retain their question count even with identical stimulus text
- WHEN a partial round is explicitly allowed
- THEN its valid local evidence remains usable while whole coverage retains frozen omissions
- AND editing an unrecorded capability map cannot clear those omissions

#### Scenario: Source sample declares observation fields
- WHEN an examiner declares neutral top-level outcome fields on a source case
- THEN the recorded source object must have exactly those fields and the prepared question carries only the ID, stimulus and field names
- AND full-round coverage requires the same stimulus and field set, preserving the number of occurrences

#### Scenario: A registered sample uses a different observation format
- WHEN a grounded comparison agrees internally but uses prose where the source sample uses an object or array, or vice versa
- THEN source-case reconciliation reports a pending format mismatch and leaves the case unanswered
- AND an explicit disagreement between the prediction and its source observation still fails

#### Scenario: A reader selects a complete Scenario
- WHEN an exact frozen path, Requirement identity and unique Scenario name are selected
- THEN recording copies the owning declaration and complete Scenario with original whitespace
- AND inline-code titles remain exact and original choices and typed predictions are retained
- AND unknown, duplicate or malformed choices fail without selecting another block

#### Scenario: Selected text includes a fenced output and a commented fake heading
- WHEN a complete selected Scenario includes fenced output and HTML comments
- THEN its real raw content can be bound after adjudication and reconciled with source cases
- AND the commented fake heading does not create an additional Scenario obligation

#### Scenario: A valid selection accompanies a wrong prediction
- WHEN prediction and source observation disagree
- THEN resolution leaves the prediction unchanged and it cannot receive an entailed judgment

### Requirement: Bound navigation without hiding acceptance debt (REQ-NAVIGATION-COMPACT-001)

Verification: automated

Compact navigation SHALL retain the complete report's status, total finding count and stage counts, show at most five bounded examples for the next stage and identify the full-report command. It SHALL NOT waive findings or create acceptance evidence.

#### Scenario: Many source findings remain
- WHEN compact navigation is requested with hundreds of unresolved findings
- THEN it returns bounded examples, complete counts and the full-report command
- AND its status matches the complete report

### Requirement: Validate recorded readback stages before using their evidence (REQ-READBACK-INTEGRITY-001)

Verification: automated

The toolkit SHALL validate prediction and judgment envelopes, frozen question coverage, Spec quotations, declared reader identity and input bindings before reporting completion or copying evidence. New rounds SHALL write stage receipts atomically and separate drafts from reserved records while keeping valid legacy records readable. Checks SHALL NOT claim semantic truth, cryptographic authentication or enforced context isolation.

#### Scenario: A raw reader draft occupies the reserved prediction path
- WHEN predictions.json contains raw answers without a valid recorded envelope
- THEN source adjudication rejects it and status remains PENDING without claiming frozen predictions
- AND the original draft is preserved

#### Scenario: A recorded stage changes or loses its receipt
- WHEN a new-format stage or its receipt no longer matches its frozen binding
- THEN status remains PENDING and it cannot close behavior review
- AND a genuine recorded source contradiction remains FAIL when its evidence is intact

#### Scenario: One current round passes while another responsibility is unasked
- WHEN a current round has complete entailed judgments but the whole capability map includes other unasked source cases
- THEN its explicitly selected valid cases can be bound without expiring their evidence
- AND whole-scope readback and onboarding remain PENDING for the missing questions
- AND subsequent frozen source or Spec changes still expire the round

#### Scenario: Unsupported Verification metadata is found before freezing
- WHEN an actual Verification declaration uses an unsupported value
- THEN readback-open rejects it before creating a round or replacing the active round
- AND code examples and legacy Specs without a Verification declaration do not trigger this preflight

### Requirement: Recognize bounded executable evidence and setup markers (REQ-CHECK-RECOGNITION-001)

Verification: automated

The toolkit SHALL distinguish complete Python assertion contexts, normative prose and new empty Spec-root directory markers from partial evidence, literal diagnostic text and behavior changes.

#### Scenario: A test helper compares values and raises on mismatch
- WHEN a complete selected Python conditional compares values and has a direct terminal raising branch
- THEN its syntax is recognized within the existing test-root and command mapping checks
- AND a standalone raise, helper invocation, conditional header or incomplete range is insufficient
- AND recognition does not establish relevance, reachability, failure propagation or selected-case execution

#### Scenario: A context manager checks an operation
- WHEN the complete unittest assertion context and its protected body occur in selected source lines
- THEN its executable location is recognized without certifying relevance or execution
- AND a header, call fragment, literal example or incomplete line range does not establish that location

#### Scenario: A normative word occurs inside Markdown code
- WHEN inline or fenced code contains SHALL or MUST
- THEN the word does not create a prose obligation or satisfy a missing normative statement
- AND real normative prose outside code remains subject to exact original-clause review
- AND a THEN outcome retains its literal diagnostic content for readback

#### Scenario: Native initialization adds an empty directory marker
- WHEN a new non-executable empty .gitkeep exists directly at the configured Spec root and is not explicitly mapped as behavior
- THEN delivery classification treats that marker as setup without executing or waiving product checks
- AND other locations, nonempty content, existing content or mode changes and explicit behavior mappings retain impact review

### Requirement: Derive support tables from current behavior evidence (REQ-BEHAVIOR-VIEW-001)

Verification: automated

The toolkit SHALL derive new contract/case views from current reviewed behavior declarations without inferring callers, preservation approval or case execution. Views SHALL retain typed observations, role-specific evidence and actual unit-level mappings. Canonical changes SHALL reopen view freshness. Refresh SHALL preserve native documents, human block edits, surrounding prose and immutable history.

#### Scenario: Change a canonical observation
- WHEN an inventory changes after its support view was generated
- THEN current checks identify the stale view and regeneration requires current behavior review
- AND missing assertions remain gaps after the table is regenerated

#### Scenario: Reconcile a changed cross-module source sample
- WHEN a reviewed behavior unit links to a changed capability source case
- THEN the paired contract and case refresh shows the same typed source observation in both documents
- AND the affected requirement remains pending until the source sample and independent Spec comparison are reconciled and reviewed
- AND a conflict in either managed block preserves both original documents

#### Scenario: Preserve human and native content
- WHEN an output has no complete managed block or its block contains human edits
- THEN a write preserves the document and reports the conflict
- WHEN an unchanged managed block is refreshed
- THEN surrounding human prose is retained

#### Scenario: Display unit-level assertions honestly
- WHEN a unit has an assertion and several static compared cases
- THEN the view shows the unit mapping separately and does not claim every case executed or passed

### Requirement: Reuse evidence without inventing review (REQ-EVIDENCE-AUTHORING-001)

Verification: automated

Evidence authoring SHALL support exact named anchors without local overrides or chained references. Frozen readback binding SHALL require explicit unit/question/Scenario associations, complete cited Scenario content and a shared decisive source anchor. Helpers SHALL preserve hand-authored cases and old snapshots; their success cannot establish semantic review or test execution.

#### Scenario: Different observations share source lines
- WHEN evidence is compacted
- THEN only identical anchors share a catalog entry, different explanations remain distinct, and subsequent edits invalidate review currency

#### Scenario: Reuse an adjudicated prediction
- WHEN a current source-agreeing readback is bound to explicitly selected Scenarios
- THEN typed observations, source provenance and actual Scenario hashes are copied without retyping answers
- AND stale rounds, incomplete premises, forged copied answers and missing decisive anchors cannot close review

#### Scenario: Declare observable fields before a readback
- WHEN an examiner supplies a list of observation fields on a question before freezing the round
- THEN the reader sees those names and both a prediction and any supplied source observation must use exactly those top-level fields
- AND a malformed envelope is rejected before recording the stage, while a well-formed contradicted judgment records a failed round
- AND questions without declared fields retain their existing typed output forms

#### Scenario: Bind verified questions while another question is ambiguous
- WHEN a current round has complete, validated judgments and one unselected question is ambiguous
- THEN explicitly selected entailed questions with all required evidence can be bound and reviewed
- AND the round remains PENDING

### Requirement: Report recoverable onboarding progress (REQ-ONBOARDING-PROGRESS-001)

Verification: automated

Onboarding SHALL deduplicate identical findings and distinguish verification debt from Spec authoring work. A recorded next-work observation SHALL retain its input/finding fingerprint and identify repeated unchanged observations without waiving findings, declaring a timeout failure or claiming progress. The default next-work query SHALL remain read-only.

#### Scenario: Repeated checks without source or evidence work
- WHEN three recorded observations have the same inputs and findings
- THEN the report advises completing a concrete task or checkpointing its actual blocker and retains the original completion status
- WHEN inputs subsequently change
- THEN the consecutive-unchanged count resets

### Requirement: Install through native plugin or Skill distribution (REQ-NATIVE-001)

Verification: automated and native-tool checks

Claude Code SHALL receive a native plugin and marketplace. All three Skills, including
optimize-performance, SHALL be installable from standard root skills/<name>/SKILL.md folders.
The initialize-repo folder SHALL work independently of the repository and Python packages.
Project initialization SHALL preserve installer-owned Skills without duplicating them.

#### Scenario: Initialize from a copied installed Skill

- GIVEN only the complete initialize-repo folder in a host's installed Skills directory
- WHEN the Agent invokes its bundled initializer
- THEN project rules/runtime are created, existing content is preserved, and installed
  Skills remain the platform's responsibility rather than copied into every repository

### Requirement: Onboard without a global package installation (REQ-ONBOARD-001)

Verification: automated and workflow review

The recommended entry SHALL let the Agent bootstrap a complete toolkit snapshot into the
target without pip, a virtual environment or a global ark executable. Generated hooks
SHALL use the target's vendored runtime and remain usable after the toolkit source is removed.
Existing owned global-command hooks SHALL migrate without losing unrelated user handlers.

#### Scenario: Dispose of the toolkit after initialization

- GIVEN a target and a temporary complete toolkit snapshot
- WHEN the Agent bootstraps without installed packages and removes the snapshot
- THEN generated hooks work from nested target directories and semantic onboarding
  remains an explicit Agent task rather than being falsely reported complete

### Requirement: Preserve existing repository assets (REQ-INIT-001)

Verification: automated

Initialization SHALL support empty and existing repositories, merge human instructions,
preserve existing specs/IDs/settings/dirty content and reject unmanaged conflicts.

#### Scenario: Initialize and repeat on an existing repository

- GIVEN human AGENTS content, native OpenSpec artifacts and uncommitted changes
- WHEN installation runs twice with unchanged inputs
- THEN human content/IDs remain and the second installation makes no asset changes

### Requirement: Distinguish evidence inventory and understanding (REQ-BASELINE-001)

Verification: automated and workflow review

Inventory SHALL remain distinct from source-grounded static review. Review SHALL require
filled module explanations, valid scoped citations and current source/document digests.
Raw evidence SHALL be retained. Ready verification SHALL anchor pre-change evidence.

#### Scenario: Source changes after a reviewed pre-change anchor

- GIVEN reviewed source and a successful scoped ready verification
- WHEN implementation changes but historical evidence is preserved
- THEN delivery uses the anchor and current checks without rewriting old behavior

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

### Requirement: Isolate resumable work and bound hook continuation (REQ-CONTEXT-001)

Verification: automated

Session pointers SHALL be isolated by worktree/branch/session. Startup SHALL avoid full
inventory/tests. Stop continuation SHALL be bounded and permit blocked handoff.

#### Scenario: Verification cannot finish in the current environment

- GIVEN an explicitly blocked checkpoint
- WHEN a Stop hook executes
- THEN normal handoff remains possible with saved next steps

### Requirement: Check actual candidate differences (REQ-CI-001)

Verification: automated

CI SHALL cover behavior/configuration differences with related changes or exact lightweight
declarations, rerun confirmed checks, protect raw/accepted decision history and avoid trusting
committed PASS reports. Declared native adapter support SHALL distinguish configuration,
protocol validation and live-runtime verification.

#### Scenario: Source changes after a lightweight declaration

- GIVEN a declaration bound to the former contents
- WHEN a further source change changes its digest
- THEN the stale declaration no longer covers the new candidate change

### Requirement: Support tool-independent and local-only development (REQ-PORTABLE-001)

Verification: automated and native-tool checks

The toolkit SHALL read native OpenSpec or mapped ordinary change files without requiring
ark.json, a development Skill, a session activation or the toolkit archive command.
Local checks SHALL work without a remote or hosted CI. GitHub Actions generation SHALL be opt-in.
Native tools SHALL own synchronization and archive. Proposed deltas SHALL remain distinct from
current accepted specifications; synchronization SHALL be checked after native archive.

#### Scenario: Develop using ordinary native assets

- GIVEN a locally initialized repository and proposal/tasks/delta files
- WHEN the selected development tool implements and tests the scoped behavior
- THEN local verification runs real checks without a toolkit lifecycle or remote service
- AND ambiguous associations or unsynchronized archived specifications cannot pass

### Requirement: Observe project facts and preserve context (REQ-CONTEXTUAL-001)

Verification: automated and workflow review

Initialization SHALL observe languages, build manifests, declared versions and roots from
actual repository files. Unknown business architecture SHALL remain unknown. Existing human
context SHALL be preserved. Risk-appropriate templates and a local engineering standard
SHALL be available without requiring every task to produce every asset.

#### Scenario: Initialize a mixed-language repository

- GIVEN actual Java/C source, a Maven declaration and human context
- WHEN initialization observes the repository and repeats
- THEN source-backed facts are navigable, human context is preserved, and repeated setup is inert

### Requirement: Maintain source-backed knowledge and decisions (REQ-KNOWLEDGE-001)

Verification: automated and workflow review

The toolkit SHALL retain immutable static-review snapshots, source/document freshness,
separate module/contract/case coverage and explicit promotion/retirement records. Written
cases SHALL NOT be reported as executed tests. Promotion SHALL require current evidence,
real current requirements and an actual decision artifact. Existing section/ledger formats
SHALL be reusable; generated decision views SHALL have one authoritative source.

#### Scenario: Refresh explained source after a change

- GIVEN a registered source-backed explanation and immutable snapshot
- WHEN source changes and the explanation is refreshed
- THEN the old snapshot remains, freshness is explicit and a new declaration is recorded

#### Scenario: Preserve an existing native decision and manual views

- GIVEN a mapped native ledger and two manually maintained views
- WHEN the toolkit initializes, lists decisions, or receives an add or resolve request
- THEN the original decision and approval are readable and all three files retain their bytes
- AND both write requests fail with the location of the authoritative source

#### Scenario: Adopt the exact reviewed legacy ledger

- GIVEN an older Kit v1 decision ledger with no persisted writer authorization
- WHEN a maintainer confirms the exact ledger and compatible view paths, digests and recorded absences
- THEN the toolkit authorizes those assets without rewriting them
- AND confirmation for different paths or bytes fails
- AND subsequent Kit writes preserve identities, evidence and history

#### Scenario: Protect generated decision files across interrupted writes

- GIVEN an installed writer with the last written bytes or known absence recorded for all three files
- WHEN a decision write encounters conflicting roles, a protected project asset or changed input bytes
- THEN the toolkit rejects the operation
- AND the writer SHALL require persisted authority for the exact ledger and both views
- AND if publication fails, the toolkit restores its partial changes and preserves intervening edits
- AND publication and rollback preserve any newer file actually displaced and report where to recover it
- AND if an edit prevents restoring the reviewed bytes intact, the toolkit retains a separate copy and reports its path and digest
- AND a recorded resolution retains the decision identity, history and evidence without granting project approval

#### Scenario: Install alongside protected decision directories

- GIVEN an existing Baseline under a protected decisions directory with no requested writer
- WHEN the toolkit initializes the repository with that Baseline mapping
- THEN setup completes, preserving project assets and omitting the optional writer and ledger scaffold

#### Scenario: Read proven versioned checkout bytes

- GIVEN a recorded decision file whose committed object and versioned checkout rules account for the exact checked out line endings
- WHEN the maintainer resolves or migrates the decision in a clean checkout
- THEN the toolkit can use the proven bytes while preserving exact guards on actual inputs
- AND an unproven conversion or a manual change retains the original bytes and stops the write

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

### Requirement: Execute preserved and target behavior verification (REQ-BEHAVIOR-001)

Verification: automated

Changes SHALL bind executed pre-change characterization to source, plan, fixtures, commands and environment. Delivery SHALL rerun required preserved regression and intended target checks separately; missing original environments, stale fixtures or partial execution cannot yield PASS. New repositories SHALL acquire baseline obligations as business code is committed or delivered.

#### Scenario: Normalize JSON replay
- WHEN replay normalizes captured JSON
- THEN normalization is explicit and preserves observable business differences

#### Scenario: Positive target passes while retained failure behavior breaks

- WHEN the refactor returns the intended normal result but loses a preserved error/boundary case
- THEN the actual regression command fails and delivery is FAIL
- AND the original executed evidence remains unchanged

### Requirement: Maintain daily local feedback without a required development entry (REQ-MAINTENANCE-001)

Verification: automated and native startup exercise

Context SHALL associate diffs with native work without activation, retain ambiguous overlaps and avoid full builds or inventory on startup. Local checks SHALL persist actual phase/command outcomes and protect history against HEAD without CI. Paused checkpoints SHALL preserve the selected native workflow; optional Git checks SHALL preserve custom hooks and work without hosted services.

#### Scenario: Report runtime support
- WHEN reporting runtime qualification
- THEN actual startup execution, protocol tests, native trust and unverified model-conversation behavior remain separate claims

#### Scenario: Pause directly developed native work

- WHEN native work is selected by its actual diff and a paused checkpoint is saved
- THEN context can resume it without a toolkit activity pointer or sidecar
- AND Stop allows the handoff without forcing a development Skill or infinite continuation

### Requirement: Reuse native schemas and migrate owned assets safely (REQ-MIGRATION-001)

Verification: automated and real-repository qualification

Initialization SHALL map existing assets before scaffolding, preserve native ledgers/report formats and avoid incompatible generic ADR documents. Machine evidence SHALL support a mapped immutable location. Explicit legacy upgrade SHALL retire only unmodified owned copies, preserve customization/history and restore its own deleted/written files on failure.

#### Scenario: Qualify a release
- WHEN publishing release support claims
- THEN each claim is bounded by actual native-tool, real-repository and platform evidence

#### Scenario: Initialize a repository with a dated native raw-evidence schema

- WHEN initialization maps machine evidence and the existing native ledger before writing
- THEN original raw batches, IDs, native formats and human work remain valid
- AND mapped execution evidence is still immutable and distinct from business source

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

### Requirement: Complete existing behavior specification handoff (REQ-BASELINE-SPEC-001)

Verification: automated

Default onboarding SHALL continue from source-backed Baseline contracts to current observable Specs at the mapped path without another prompt. It SHALL preserve requirement IDs, record evidence and preservation reasoning, and separate defects/conflicts/unknowns from accepted promises. Handoff SHALL distinguish linkage, missing verification and actual execution. Explicit analysis-only scope SHALL exclude specification and report that boundary.

#### Scenario: Ungoverned existing repository
- WHEN baseline-repo is invoked without extra parameters
- THEN it writes/reuses meaningful current specs and scenarios with stable Baseline contract links
- AND does not require native OpenSpec CLI initialization for authoring files

#### Scenario: Preserve implementation evidence when revising a specification
- WHEN drafting or revising a current Spec or change delta
- THEN the promise retains its preconditions, observable results and stable contract links
- AND exact implementation/test line citations belong in supporting evidence
- AND a direct code line citation in Spec prose produces a file-and-line validation finding

#### Scenario: Missing specification or verification
- WHEN reviewed contracts lack current requirements or links
- THEN the handoff remains PENDING rather than claiming inventory-only completion
- WHEN the specification exists but lacks applicable tests/check mappings
- THEN specification status may PASS while verification remains PENDING

#### Scenario: Changed evidence or removed promises
- WHEN source, contract or preservation evidence changes, or a linked requirement disappears
- THEN the handoff reports stale PENDING or missing-requirement FAIL respectively

#### Scenario: Empty verification target set
- WHEN no promoted current requirements are evaluated in the selected contract scope
- THEN verification status is PENDING and the evaluated requirement count is zero
- AND unrelated promoted requirements do not supply targets for that scope
- AND a nonempty mapping result reports its evaluated requirement count without claiming test execution
- AND whole-repository onboarding evaluates all active current requirements, including unpromoted ones, and reports zero-target PENDING without inventing missing mappings
- AND native REMOVED or RENAMED metadata does not count as a current requirement or qualify for promotion

### Requirement: Reopen source after baseline generation (REQ-SOURCE-AUDIT-001)

Verification: automated

Default onboarding SHALL reopen source after drafting, rebuild branch/flow coverage, check omissions and unsupported claims, record issues before edits and reopen source after fixes. Audit declarations SHALL bind source/artifact/report bytes; missing, stale or open audits remain PENDING. Accepted conflicts SHALL retain their disposition, and unresolved repeated work SHALL checkpoint rather than loop.

#### Scenario: Report the actual review boundary
- WHEN a source audit records its passes
- THEN it distinguishes same-agent separate review from independent review, retains first-pass finding IDs and keeps new unreviewed issues open
- AND structural checks are not presented as proof of rereading or semantic correctness

#### Scenario: First draft contains unsupported claims or omitted branches
- WHEN generated Baseline/spec artifacts are ready
- THEN the Agent reopens actual source/config/callers to rebuild coverage and reverse-check claims
- AND records actual issues before fixes and rechecks corrected and neighboring paths from source

#### Scenario: Incomplete review or stale audit
- WHEN one pass, scoped coverage or a first-pass disposition is missing
- THEN the audit record cannot complete
- WHEN reviewed source, artifacts or report changes after recording
- THEN audit status is PENDING until relevant source review is refreshed

#### Scenario: Closed audit moved by native archive
- WHEN a closed audit's active Change is absent and one native dated archive contains its unchanged report
- THEN audit status exposes that record as historical with its archive path without modifying the ledger or snapshots
- AND it neither invalidates a fresh current audit nor substitutes for one; explicit historical selection remains PENDING

#### Scenario: Archive cannot conceal unresolved or damaged evidence
- WHEN an archived audit has open findings, its report is missing or changed, the archive is ambiguous, or an active Change reuses the identity
- THEN the original record remains pending and does not silently become historical

#### Scenario: Unresolved conflict or second-pass discovery
- WHEN an accepted spec conflicts with source or a new unreviewed issue appears
- THEN it remains explicitly unresolved rather than being silently closed for PASS
- WHEN the Agent corrects a new issue and repeats the scoped source review
- THEN it can append another source-recheck to the same report, retaining all prior finding IDs
- AND newly discovered findings start open, and the final recheck determines outstanding findings

### Requirement: Generate usable project artifacts (REQ-ARTIFACT-QUALITY-001)

Verification: automated

Onboarding SHALL produce a project-specific entrance, source-derived whole-scope capability map and independently understandable observable Specs with concrete Scenarios. Human/native rules SHALL be preserved. Uninspected or excluded business scope SHALL remain partial; Baseline citations cannot substitute for normative details and delegated current owners must exist.

#### Scenario: Curate the project entrance
- WHEN onboarding establishes the project entrance
- THEN it covers purpose/stack, constraints, asset navigation, source/runtime boundaries, confirmed commands, development workflow and authority
- AND it avoids a second outline or full build-manifest dump

#### Scenario: Declare actual quality and behavior scope
- WHEN reporting current onboarding quality
- THEN the report includes entry, whole-scope production/config/build capabilities, Specs and actual audit declarations
- AND current Specs determine observable inputs, rules, outputs, errors and side effects
- AND counts, format PASS, compilation or historical initialization do not establish semantic completeness or business-test execution

#### Scenario: Many build manifests
- WHEN a repository has dozens of module build files
- THEN AGENTS remains a structured project entrance and full inventory stays in context

#### Scenario: A few lifecycle specs but major code remains unanalyzed
- WHEN selected specs have valid IDs/links but production capabilities remain unmapped or unreviewed
- THEN current onboarding reports PARTIAL/PENDING with remaining scope

#### Scenario: Reference-only spec or missing current owner
- WHEN a current promise only delegates its normative body to Baseline or an uncreated required owner
- THEN the deterministic guard reports PENDING and source review must supply real contract detail

#### Scenario: Current quality versus old setup records
- WHEN a historical setup snapshot says PENDING and later compile checks passed
- THEN reports distinguish their phase/time/scope and current quality is recalculated
- AND actual business-test execution remains a separate reported outcome

#### Scenario: Add human notes around a generated project entrance
- GIVEN an existing generated project-specific entrance with source-backed facts
- WHEN human notes are added outside its intact managed block and the entry is refreshed
- THEN both the human notes and seven project sections are preserved
- AND a later initialization keeps that entrance rather than reducing it to generic integration

### Requirement: Automatic whole-repository onboarding (REQ-ONBOARDING-DEFAULTS-001)

Verification: manual

A bare initialization or baseline invocation SHALL cover all first-party behavior and relevant configuration/build inputs. The Agent SHALL continue batches without routine scope or continuation prompts, preserve remaining scope in checkpoints and distinguish batch from whole completion. Explicit user limits SHALL take priority, while real blockers remain visible and independent work continues.

#### Scenario: Resolve current authority before drafting
- WHEN preparing to author current specifications
- THEN the Agent reads actual rules/content, preserves authoritative paths and IDs, and otherwise uses OpenSpec layout
- AND it does not ask a routine doc/specs-versus-OpenSpec question or treat target designs as current promises

#### Scenario: Native setup is unavailable or unsafe
- WHEN a compatible installed CLI cannot safely initialize missing native setup noninteractively
- THEN native setup remains NOT_RUN, source-backed file authoring continues and package installation is not triggered

#### Scenario: Several business capabilities
- WHEN a bare invocation starts in an existing repository with several business capabilities
- THEN the Agent selects batch order and continues pending batches automatically
- AND retains the whole capability map as completion scope and reports genuine remaining gaps

#### Scenario: Current specification authority already exists
- GIVEN repository rules identify doc/specs as effective current specifications
- WHEN initialization runs
- THEN those paths and IDs are reused without migration or a competing OpenSpec spec tree

#### Scenario: Only target designs exist and native CLI is unavailable
- GIVEN doc/specs contains target designs and no current-spec authority is established
- WHEN bare initialization runs without an installed OpenSpec CLI
- THEN source-backed current specs are authored at openspec/specs and designs are preserved
- AND native initialization/validation is reported NOT_RUN separately from actual spec results

#### Scenario: Compatible native tool exists
- GIVEN a locally installed compatible CLI and missing native configuration
- WHEN initialization can run noninteractively without overwriting human or mapped assets
- THEN the Agent inspects installed help/version and performs native setup automatically
- AND reports actual native results without asking for a routine tooling choice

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

#### Scenario: Excluded supporting responsibility and unrelated candidate evidence
- GIVEN current production inputs map to a supporting responsibility excluded from standalone specification
- WHEN coverage is evaluated before the inputs have current module review evidence
- THEN coverage SHALL remain PENDING and expose production source-review counts
- AND next-work navigation SHALL route the outstanding source review to discovery
- AND current source-review counts SHALL use distinct current input paths, retaining historical removal blockers separately
- WHEN a module review is rejected or its knowledge evidence cannot be recorded
- THEN it SHALL NOT advance the production coverage receipt
- WHEN an existing reviewed coverage row lacks matching immutable module knowledge evidence
- THEN review SHALL remain PENDING without modifying the original row; valid historical batches sharing the same document remain eligible
- WHEN a reviewed module is retired by a recorded decision
- THEN matching immutable original review and retirement evidence, including the unchanged original receipt fields before lifecycle transition, MAY support current file-review accounting while the retired artifact remains historical, not a current knowledge contract
- WHEN a specified source candidate cites cases or requirements of unrelated capabilities
- THEN discovery SHALL keep it pending unless its cited cases and requirements share owning source scope with the candidate
- AND these structural associations SHALL NOT certify sampled behavior or semantic completeness
- WHEN current two-pass audits cover the declared artifacts but omit some production inputs
- THEN onboarding SHALL expose the missing source paths and remain PENDING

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

### Requirement: Recover capability-scoped generation stages (REQ-GENERATION-TASKS-001)

Verification: automated

The default baseline workflow SHALL freeze the declared capability denominator before tracking source inspection,
Spec drafting and counterexample review per capability. Stage completion SHALL refer to the current scoped
artifacts and keep the duration of each finished attempt. It SHALL preserve independent current work across
interruptions and keep lost or blocked capabilities visible.

#### Scenario: Interrupt and resume one author
- WHEN a worker stops during Spec drafting
- THEN another capability can finish independently and the first resumes from its unfinished stage
- AND resuming preserves the denominator, prior completed-stage receipts and the unknown end time of the interrupted attempt

#### Scenario: Change source, Spec or counterexample evidence
- WHEN one requirement changes in a shared Spec document
- THEN its Spec and counterexample stages reopen and the independent capability stays current
- WHEN a declared source dependency changes
- THEN source inspection and downstream stages reopen for the affected capability

#### Scenario: Require fresh executable counterexamples before finishing challenge
- WHEN a capability has mapped executable `counterexample_case` probes bound to configured `command` checks
- THEN `baseline behavior-tasks finish --stage challenge` SHALL fail unless a fresh, frozen `baseline verify --counterexamples` run has recorded `PASS` for those probes against the current policy, capability sources, and mapped test files
- AND mutating the mapped test or source bytes SHALL reopen the `challenge` stage while leaving unrelated capabilities unaffected

#### Scenario: A resumed L2 queue still has unfinished capabilities
- WHEN a reviewed frozen generation queue exists and its current drafts are not complete
- THEN baseline next SHALL prioritize the next available capability stage or report the concrete wait or blocker without changing the queue
- AND full readback and successful onboarding closure SHALL NOT be admitted until the queue is current and complete
- AND an explicitly partial readback SHALL remain diagnostic rather than attest whole-scope completion

### Requirement: Bounded behavior work packets preserve unresolved obligations

Verification: automated

The baseline runtime SHALL derive a bounded source work packet from the existing capability map and behavior inventory. The packet SHALL retain the full pending denominator and explicit omitted context. It SHALL provide incomplete draft scaffolding without inventing source facts, editing authored inventory, or approving behavior.

#### Scenario: A source window exceeds the configured packet budget
- WHEN pending work has more source context than fits the byte or excerpt limit
- THEN the packet SHALL include only bounded excerpts and identify omitted context
- AND an excerpt boundary SHALL NOT imply that callers, dependencies or alternatives are out of scope

#### Scenario: Recording navigation cannot clear unchanged evidence debt
- WHEN a recorded packet is requested repeatedly without a substantive input change
- THEN navigation SHALL advance through remaining eligible work and stop repeating exhausted inputs
- AND unresolved obligations SHALL remain pending
- AND timestamp-only review recordings SHALL NOT count as authoring progress

#### Scenario: A caller requests a packet without recording
- WHEN the packet command is invoked without --record
- THEN the runtime SHALL leave runtime state and authored artifacts unchanged
- AND missing draft fields SHALL remain explicitly incomplete

### Requirement: A frozen readback packet supplies a source-free response contract

Verification: automated

New readback rounds SHALL include the response shape and available frozen Requirement/Scenario
references in the reader packet. The packet SHALL contain no source outcomes, authored answers
or question-specific premise selections. A reader produces a draft; the author records the
actual reader identity and independence limits. Existing contractless receipts remain readable.

#### Scenario: A reader receives only the frozen packet
- WHEN a new reader packet is prepared
- THEN it SHALL explain prediction and ambiguity shapes and how to cite frozen premises
- AND accepted Baseline declaration lines SHALL be removed regardless of letter case
- AND the schema/catalog SHALL NOT supply answers or attest that an independent reader ran

#### Scenario: A new draft mixes an ambiguous answer with a prediction
- GIVEN the round has the new response contract
- WHEN a submitted ambiguous row also contains expected or premises fields
- THEN recording SHALL reject it before writing a prediction receipt
- AND older contractless round validation SHALL retain its existing compatibility behavior

### Requirement: Baseline checks retain actual execution without a synthetic Change

Verification: automated

The baseline verification command SHALL execute confirmed configured commands without creating
a Change or changing Git history. It SHALL retain original output, command status, available
native case reports and source/test/build/config/policy input binding in a unique run directory.
It SHALL NOT approve semantic correctness, update coverage or complete onboarding.

#### Scenario: A selected command succeeds while other checks remain unexecuted
- WHEN the user selects valid configured checks
- THEN actual selected command results SHALL be recorded
- AND unselected and manual/external checks SHALL remain NOT_RUN
- AND command candidates SHALL NOT execute and unknown selections SHALL be rejected before execution

#### Scenario: A command has no native report or observes an empty suite
- WHEN a command exits zero without a configured native case report or an active assertion probe
- THEN known case execution SHALL remain unassessed
- WHEN its inspected log contains a recognized zero-selection marker
- THEN command_status SHALL preserve PASS while verification remains PENDING
- AND an empty suite marker SHALL NOT establish the aggregate number of executed cases

#### Scenario: An executed command changes bound inputs
- WHEN source, test, build, configuration or policy inputs change during verification
- THEN the execution record SHALL be invalidated for current evidence and retain the changed paths
- AND remaining commands SHALL stay NOT_RUN
- AND unavailable commands, failures and timeouts SHALL retain their actual outcomes and logs

#### Scenario: A behavior challenge has a mapped executable counterexample
- WHEN the author previews the behavior inventory
- THEN the toolkit SHALL show test file existence, executable assertion presence, explicit mapping and NOT_RUN separately
- WHEN the author runs baseline verification with counterexamples enabled
- THEN the toolkit SHALL bind each mapped outcome to the exact check and observed case in that run
- AND missing, unmapped, skipped and unexecuted cases SHALL remain NOT_RUN
- AND the Python probe SHALL retain NOT_RUN for an assertion suspended before completion or a skipped unittest case
- AND a failing mapped assertion SHALL retain FAIL and changed inputs SHALL invalidate the run

### Requirement: Draft source challenges precede final evidence formatting

Verification: manual

The generation workflow SHALL challenge a scoped draft's deciding conditions against source
before polishing its remaining evidence records. A fresh reviewer, when available, uses the
authorized generation model and returns findings rather than replacement Spec text. The author
checks findings, revises the draft and reopens affected paths. This review SHALL NOT substitute
for independent acceptance or the later complete source-first and source-recheck passes.

#### Scenario: A normal-path promise omits an earlier veto or state-dependent effect
- WHEN the source challenge finds a reachable contrary input
- THEN it SHALL identify the exact claim, stimulus, source outcome and deciding evidence
- AND the author SHALL reconcile the affected current Requirement, Scenario and supporting views
- AND unresolved omissions, conflicting accepted contracts and uninspected ranges SHALL remain visible

#### Scenario: A focused source reviewer is later considered for Spec-only reading
- GIVEN the reviewer has seen source or expected outcomes
- WHEN preparing a fresh Spec-only readback
- THEN that reviewer SHALL NOT be represented as a source-isolated reader
- AND unavailable fresh contexts SHALL be reported honestly without fabricating independence
- AND focused challenge records SHALL NOT masquerade as complete formal audit passes

### Requirement: Surface source decision hazards and self-contained challenge packets (REQ-CHALLENGE-PACKET-001)

Verification: automated

The toolkit SHALL detect stateful mutations, callback reentrancy, exception side effects and sentinel identity checks as non-blocking decision hazards in source scans and work packets. It SHALL bundle drafted Specifications, bounded source excerpts, decision hazards and outcome-free stimuli into a self-contained challenge packet without exposing author self-grades or recorded source outcomes.

#### Scenario: Scan stateful and reentrant Python sources
- WHEN `discovery_scan` or `baseline work-packet` inspects Python source with instance collection writes, callback invocations, exception handlers or sentinel comparisons
- THEN decision hazards are surfaced with line references and review prompts without inflating unreviewed `discovery-candidate` obligations

#### Scenario: Scan multi-language lexical decision hazards and disclose unsupported languages
- WHEN `discovery_scan` or `baseline work-packet` inspects C/C++, Java, TypeScript/JavaScript or Go sources
- THEN it surfaces comment- and literal-masked lexical `decision_hazards` with line references and owner clues while disclosing lexical-only limitations, and returns empty `decision_hazards` with an explicit limitation for unsupported languages

#### Scenario: Assemble a source-isolated challenge packet
- WHEN `baseline challenge-packet` bundles a scoped capability with drafted Specifications and source files
- THEN it strips `Baseline:` links, author self-grades and `source_outcome` values, returns `READY` only with current excerpts for every required owned and identified adjacent source, otherwise `PENDING` with unresolved paths/edges (neither status is semantic approval), and refuses to overwrite protected source or Specification paths

#### Scenario: Source-first decision navigation before Spec authoring
- GIVEN an existing capability with late guards, return paths or an import edge to another production input
- WHEN work or challenge packets are assembled
- THEN bounded independent source clues and their exact references SHALL be exposed alongside per-source shown/omitted counts, candidate cross-source edges and explicit semantic limitations
- AND the source-only discovery page SHALL permit reading the remaining clues by source and offset, reject changed or unbound continuation identities, and not record a review
- AND identifiable adjacent caller/producer inputs SHALL have bounded contextual excerpts and source hashes or explicit unresolved navigation; import/include clues and source-case anchor overlaps remain non-semantic associations
- AND no syntax token or import clue SHALL be counted as proven reachable behavior or semantic coverage

#### Scenario: Contiguous source walkthrough and typed case transport

- **WHEN** an author reviews a production file before extracting behavioral cases
- **THEN** the toolkit SHALL provide bounded contiguous physical source slices with line numbers and a stable source hash without rescanning other repository files, rather than treating navigator excerpts as complete review
- **AND** a continuation with a changed source or missing expected hash SHALL be refused
- **AND** an oversized or undecodable source fragment SHALL remain explicit inspection work
- **WHEN** an author drafts a Spec from a current registered source case map
- **THEN** the toolkit SHALL expose editable candidate Scenario text preserving the stimulus and each exact typed observable result, with stable case identity and paged map plus reviewed source snapshot provenance and explicit output bounds
- **AND** legacy untyped cases SHALL remain author review work, and candidates SHALL NOT modify native Specs or assert independent semantic approval
- **AND** the source-side case draft SHALL NOT be given to the blind Spec-only reader
- **WHEN** a historical source case cites a nonexistent physical source line
- **THEN** current coverage and readback SHALL remain pending until the case is reconciled and re-recorded; immutable historical evidence SHALL be preserved

#### Scenario: Conventional directory names and separate test inventory

- **WHEN** independently inventoried files live under conventional build, target or dist directory names
- **THEN** the directory name alone SHALL NOT exclude those inputs; Git ignore or explicit policy may exclude generated outputs
- **AND** observed built-in and managed-layout exclusions SHALL be identified separately from policy matches without reading excluded bytes
- **AND** the visible test input list SHALL be separate from production scope and SHALL NOT imply case review, assertion quality or test execution


#### Scenario: Explain observed denominator exclusions
- WHEN coverage status is requested
- THEN the current production paths, pending review paths, unmapped and outside-root paths, observed policy-excluded inputs and supporting capability exclusion rationale SHALL be distinguishable without treating a policy match as semantic approval

### Requirement: Compile compact behavior drafts without fabricating review (REQ-BEHAVIOR-COMPILE-001)

Verification: automated

The toolkit SHALL compile compact capability-scoped behavior drafts into schema-valid behavior inventories by resolving existing Specifications, Scenario hashes, Python owners and duplicate anchor catalog entries deterministically. Unstated behavior dimensions and surfaces SHALL remain `unknown` without recording a review or fabricating `reviewed` or `not-applicable` status.

#### Scenario: Compile a compact draft and preserve unstated gaps
- WHEN `baseline behavior-compile` processes a compact draft with `applicable_dimensions` and `not_applicable_dimensions_reason`
- THEN it expands normative quotes and Scenario hashes from current Specifications, merges incrementally without overwriting existing units or human keys, and keeps unstated dimensions and surfaces `unknown`

### Requirement: Derive scoped Change obligations from the engineering goal (REQ-CHANGE-OBLIGATIONS-001)

Verification: automated and workflow review

The toolkit SHALL provide installed guidance to derive current behavior, preserved obligations,
proposed outcomes, unknowns, consumers and performance obligations in native Change artifacts.
Readiness and delivery SHALL report unresolved declared consumer mappings and SHALL NOT pass
with one.

#### Scenario: A new target remains unexecuted before candidate delivery

- GIVEN a Change with a target case and readiness verification
- WHEN readiness completes, including when a preserved case runs the same check
- THEN the report shows the target outcome as `NOT_RUN` until candidate delivery verifies it

#### Scenario: A committed candidate cannot become evidence for an earlier source

- GIVEN a comparison base containing established behavior and a candidate that changes the scoped source
- WHEN readiness runs on that candidate with the original comparison base
- THEN the result identifies the changed original inputs and does not create an original anchor
- AND delivery requires the anchored source hashes to match the known original inputs

#### Scenario: A critical consumer lacks a linked case

- GIVEN a behavior plan naming a critical consumer and no independent check failure
- WHEN the consumer has no mapping or a mapped behavior case is missing
- THEN readiness and delivery report the unresolved consumer and stay pending

### Requirement: Verify scoped performance agreements through the common Change lifecycle (REQ-PERFORMANCE-001)

Verification: automated

The toolkit SHALL support optional versioned agreements for project-native performance
collectors, binding the source and collector inputs, workload, environment, limits, sampling
rules, metric semantics and thresholds. The same evaluator SHALL run for the task Skill and
ordinary Changes matched by affected paths, including mapped shared configuration.

#### Scenario: Candidate meets the applicable limits and guard assertions

- GIVEN an agreement and a confirmed original with comparable raw samples for each relative metric
- WHEN delivery collects the candidate samples for the same conditions and metric scope
- THEN the report retains the source and run fingerprints and raw evidence, evaluates all required absolute and relative limits, reports original limit breaches and reports behavior, resource and fault guards separately

#### Scenario: Failed or incomparable candidate evidence

- GIVEN an affected agreement with a required limit or guard
- WHEN a valid sample or guard shows a breach
- THEN delivery fails even if the ordinary functional tests pass
- WHEN evidence is insufficient, mismatched or stale and no valid evidence already establishes a breach
- THEN the affected obligation remains pending

#### Scenario: Ordinary work outside the agreement

- GIVEN an accepted agreement mapped to service and shared dependencies
- WHEN an ordinary Change edits unrelated documentation
- THEN normal lightweight verification applies without running the performance collector

#### Scenario: Proposed change to an accepted budget

- GIVEN an accepted agreement and a proposal to change the threshold or the measured conditions
- WHEN the author verifies the Change before native archive
- THEN the accepted agreement remains intact and the target is used only with a delta and an Accepted decision that binds the exact old and target agreements

#### Scenario: Freeze a scoped experiment and hand off a verified delivery

- GIVEN readiness for an explicit performance experiment, including an absolute-only experiment
- WHEN delivery recomputes the agreement against the frozen criteria and closure checks its recorded outcome
- THEN delivery requires the same criteria and bound collector inputs, and closure requires intact candidate samples that reproduce the passing judgment

#### Scenario: Retain an accepted performance agreement across behavior baselines

- GIVEN a registered performance agreement and a more recent behavior anchor
- WHEN an active Change proposes weaker metrics or an edited approval
- THEN ready, delivery and check retain the accepted agreements from Git policy history and require an unmodified Accepted decision for an authorized replacement

#### Scenario: Admission requires complete governance evidence

- GIVEN incomplete Git history or a registered agreement whose authority could not be verified
- WHEN a Change affects that agreement
- THEN verification reports missing acceptance evidence and preserves the last verified agreement, if any
- AND complete history or the original local governance receipt can reestablish the applicable authority

#### Scenario: Performance scope follows both rename endpoints

- GIVEN a performance path registered globally or in an active experiment and a rename across declared scope
- WHEN local verification reads the candidate difference
- THEN it checks both rename endpoints under the common scope rules

#### Scenario: Retain a visible registration in a shallow checkout

- GIVEN an agreement visible at a comparison revision or in readable shallow history
- WHEN readiness, delivery or ordinary check detects its removal or a change within the union of its earlier and candidate scopes, including when the identifier is unchanged
- THEN it reports missing acceptance evidence without collecting samples until complete history can confirm the obligation

#### Scenario: Advance only verified local files after acceptance

- GIVEN a local governance receipt and two successive Changes over governed files or Accepted ADRs
- WHEN a Change passes scope and delivery verification
- THEN its verified files and Accepted ADR identities advance together, and the next Change compares with the accepted state
- AND excluded or otherwise unverified files retain their previous evidence

#### Scenario: Replay an archived Change without advancing local acceptance

- GIVEN an archived Change and a valid local governance receipt
- WHEN delivery rechecks the archive immediately or after later Changes
- THEN it can re-evaluate evidence while retaining the current accepted files, ADR identities and agreements
- AND the first synchronization of a new approved agreement requires its verified active delivery receipt and the same accepted predecessor
- AND that first synchronization records the verified agreement and the exact digest of its registered file in one local acceptance update when the file belongs to the project inventory
- AND other files retain their recorded state, including when the registered agreement remains in the archive

### Requirement: Carry archived downstream consumer observations into affected Changes (REQ-CONTINUITY-001)

Verification: automated

The toolkit SHALL allow a behavior plan to declare the runtime paths on which its downstream consumer assertions remain required. An affected later Change SHALL discover accepted assertions from the verified effective plan and archive identity. It SHALL verify the accepted execution definition, observation inputs and downstream case identities in its own run.

#### Scenario: A later Change inherits downstream cases

- GIVEN a versioned archived Change with continuity paths and named consumer observations
- WHEN a later Change affects the declared paths
- THEN verification identifies the archive and requires current execution of the inherited observations
- AND an opted-in new target observation can become a preserved observation after archive
- AND the ordinary check recognizes registered inputs before lightweight classification, including Markdown
- AND a changed accepted command or run input remains an unresolved obligation unless a scoped delivery verifies its exact replacement

#### Scenario: Approve a replacement downstream assertion

- GIVEN a Change that verifies the inherited assertion on the original and a replacement assertion on the candidate
- WHEN an Accepted decision binds the exact old and new observation identities
- THEN delivery SHALL require a current-Change ready receipt with the exact original observation and its raw run-bound execution, including for Changes scoped only to tests
- AND the receipt SHALL bind the trusted accepted baseline and all relevant original inputs, including registered runtime Markdown, observer files and declared inputs
- AND a different accepted baseline requires another ready run on the proven original while an equivalent baseline can carry the evidence across worktrees
- AND repeating delivery of identical runtime inputs preserves their accepted records at narrower comparison points, including verified deletions and restorations
- AND check, delivery and close reconcile changed managed inputs across the Change's explicit scope against the trusted accepted baseline and honor its exclusions
- AND reconciliation retains both endpoints of a Git-confirmed managed rename, including when the caller compares against its candidate commit
- AND reconciliation can recover rename endpoints from the applicable, witnessed ready revision independently of the caller's comparison
- AND a retained successful ready result binds the Change, original source revision and snapshot digest and is evaluated the same way in a fresh checkout
- AND close binds each changed runtime input's digest, Change identity and immediately preceding acceptance to the verified delivery; a later Change checks this linkage in the native archive before reusing the baseline
- AND a native Proposal without declared Scope uses the effective source paths from the policy at acceptance, including during archive replay
- AND native acceptance binds the verified Proposal and scope policy to the revision used to resolve legacy contextual paths
- AND consumer receipts identify the same final successful delivery as the native scope evidence
- AND archive replay derives inferred scope from the accepted revision independently of unversioned directories
- AND the verified native archive carries the replacement forward in acceptance order so that a later approved restoration of an old identity makes it required again
- AND the replacement retains the accepted coverage of its predecessor, including paths omitted by the replacement plan

#### Scenario: A persistent observation invokes a project Python module

- GIVEN a persistent downstream observation that directly executes a project Python module
- WHEN verification binds its execution definition
- THEN it records the resolved module or package entry and implementation files
- AND verification stays pending when it cannot identify the direct entry while supporting explicitly declared indirect input files

#### Scenario: Archived or execution evidence cannot be substituted

- GIVEN a relevant durable consumer observation
- WHEN its archive has changed, the inherited case is omitted, or a test result has a different run identity
- THEN verification fails or remains pending with the corresponding archive, coverage or execution diagnostic
- AND close reproduces downstream observations from the raw current-run JUnit or JSON report and its recorded digest
- AND the acceptance preserves the effective plan and actual Proposal and scope identity, including when policy supplied a separate plan file
- AND the acceptance seals the archived Spec file set and contents, which delivery, ordinary check and close verify independently of the candidate comparison revision
- AND an unverified external peer is reported separately

### Requirement: Report applicable expiring performance decisions (REQ-CONTINUITY-002)

Verification: automated

An accepted performance agreement MAY reference Accepted ADRs for operational exceptions. Delivery SHALL report applicability to the named metric and Change based on actual affected governed paths and the UTC expiration, while preserving the measured metric and guard verdicts.

#### Scenario: A performance decision has limited scope and duration

- GIVEN a measured inherited agreement and an Accepted exception naming a metric, a Change, allowed paths, an expiration and a recovery action
- WHEN affected governed paths fall inside or outside the approved scope, or the recorded expiration is reached
- THEN the verification report records the appropriate applicability and retains the measured gate outcome
- AND it requires both endpoints of a governed rename to fit the allowed paths

### Requirement: Navigate reviewed capabilities in the consumer repository (REQ-CAPABILITY-INDEX-001)

The toolkit SHALL derive one reproducible capability view from the reviewed capability map and the project's current records. Each capability SHALL identify its effective Spec or gap, explicitly related downstream consumers, evidence or decision sources, attributable execution and open questions. The view SHALL preserve the difference between established behavior, a proposed target and an observation about a specific run.

#### Scenario: Read a partially established business repository

- **GIVEN** two mapped capabilities, only one with a verified downstream observation and a recorded run
- **WHEN** a maintainer inspects the index
- **THEN** both capabilities are visible in stable order with their actual coverage
- **AND** the observed result names its scope and input version or fingerprint
- **AND** the other capability shows the missing evidence, without inheriting a result from the first

#### Scenario: A source or a proof changes

- **GIVEN** two capabilities with disjoint registered source inputs and a verified historical run
- **WHEN** only the first source changes
- **THEN** the view names the affected source and first capability, retains the second capability's source currency, and preserves the historical run with its original scope
- **AND** a shared changed dependency is reported for each affected capability
- **AND** a missing or stale proof, zero business executions or an unrelated successful check cannot establish current execution success

#### Scenario: Resume a second native Change on a clean checkout

- **GIVEN** a native archive with a scoped downstream assertion and durable execution evidence
- **WHEN** a later Change touches the relevant inputs in a clean checkout without prior session caches
- **THEN** inspection leads to the current Spec, source decision when present, archive and applicable consumer
- **AND** the ordinary diff-based check requires fresh verification of that consumer
- **AND** a downstream regression fails even if the entry-point test passes, while the first Change's report remains historical

#### Scenario: Follow open questions to the original ledger

- **GIVEN** the project has a recognized decision ledger and a current reviewed capability map
- **WHEN** a maintainer inspects the capability index or explicitly refreshes its adopted block
- **THEN** a question with a complete, exact file scope links its original ID and open status to every mapped capability for those files
- **AND** questions with incomplete scope remain visible as awaiting attribution, with their original source
- **AND** a missing or opaque source is reported as unknown, separately from a recognized ledger containing zero open questions
- **AND** resolved questions leave the open view and remain available in the original ledger after a clean checkout
- **AND** the view preserves the existing execution results, input freshness, run identities, and fingerprints for the same project files and run evidence

### Requirement: Keep generated navigation inside its adopted host (REQ-CAPABILITY-INDEX-002)

Inspection SHALL be read-only. Explicit refresh SHALL render the view in one managed block of the configured project context or one explicitly mapped repository-local Markdown entrance. The toolkit SHALL preserve native authority, file identities, human content and release-independent OpenSpec operations.

#### Scenario: Empty setup and repeatable adoption

- **GIVEN** an ordinary repository with no reviewed map
- **WHEN** an index is requested
- **THEN** the missing coverage is reported and no placeholder table or business promise is written
- **WHEN** the map has been reviewed and the maintainer explicitly refreshes twice
- **THEN** only the selected block is written and the second refresh produces no file change

#### Scenario: Native governance, conflicts and authority

- **GIVEN** a project with its own entrance, decision records, Spec paths, commands and archives
- **WHEN** a maintainer selects its writable local entrance and refreshes
- **THEN** bytes outside the managed block, native identifiers, approval records, archived history and the project's validation entry are preserved
- **AND** an unsafe destination, conflicting edits or malformed ownership markers abort the write without altering project files
- **AND** neither refresh nor inspection can approve behavior, retire an assertion or certify independent readback

#### Scenario: Protect an exact registered document check input

- **GIVEN** the selected index host is explicitly bound to a native document check in a working, staged or committed repository policy
- **WHEN** a maintainer previews or explicitly refreshes the capability index
- **THEN** preview leaves project bytes unchanged and refresh refuses to write, identifies the host and check, and preserves the native input
- **AND** removing the binding from only the worktree or index does not authorize a write while a checked policy still binds the input
- **AND** missing registration proof blocks publication and a separately selected eligible host can be refreshed idempotently
- **AND** these operations do not supply a native check result or business execution credit

#### Scenario: Establish the active comparison and project policy identity

- **GIVEN** an activated Change removes a native input registration from its candidate policy
- **WHEN** the maintainer previews or explicitly refreshes the capability index
- **THEN** the intended Git comparison policy also protects the exact input whether the project is at the Git root or beneath it
- **AND** the comparison is established by current matching verification receipts or an explicit resolvable base that agrees with any current receipt
- **AND** missing or ambiguous comparison evidence blocks the write and gives the maintainer a way to establish the comparison
- **AND** a visible policy copy with an unsupported or missing schema blocks publication without altering the original files

#### Scenario: Preserve comparison identity across verification and navigation

- **GIVEN** a Change has public verification receipts for successive comparisons at one candidate revision
- **WHEN** a maintainer previews or refreshes the index after an older projection is restored
- **THEN** the current comparison must follow corroborated original run identities and their publication order, across every supported verification phase
- **AND** conflicting or missing ordering evidence requires recovery before publication
- **AND** a present but invalid activation identity blocks publication
- **AND** navigation and the index use the configured Change root to distinguish active work from its archive child

#### Scenario: Compare the adopted block without publishing

- **GIVEN** the project has an adopted capability-index block and its approved input records
- **WHEN** a maintainer inspects the index
- **THEN** the query compares the actual managed block with the existing persistent rendering and identifies its host, reason, and applicable explicit refresh command
- **AND** it distinguishes unadopted, current, refresh needed, conflict, protected, and unavailable comparison conditions
- **AND** the rendered block includes sealed evidence and leaves local unsealed executions in the query
- **AND** only an actual explicit write reports a change, with the surrounding human bytes preserved and an identical second refresh reporting no change
- **AND** malformed or duplicate markers, a missing committed block, and protected inputs retain the existing write safeguards

#### Scenario: Show advice after local verification

- **GIVEN** a maintainer runs a local check with an explicit comparison base
- **WHEN** the final actual diff intersects inputs of an adopted index
- **THEN** the result may carry the read-only refresh advice separately from checks and findings
- **AND** the advice starts no project commands and leaves native and business results, evidence, and exit status unchanged
- **AND** unadopted hosts and unrelated changes skip persistent index reconstruction
- **AND** a changed Markdown file containing a second managed block exposes the host conflict
- **AND** archive changes route through identified archived Change records and Git paths are scoped to the project directory

### Requirement: REQ-WORKFLOW-013 Path-triggered project document checks

The local check SHALL use the actual Git comparison to run an eligible project delivery command when a changed path matches its reviewed `also_on_paths` registration. The check SHALL accept only explicit repository file paths and SHALL retain normal Change routing, scope constraints and delivery obligations.

#### Scenario: A registered document changes or moves

- **WHEN** a local check compares a candidate whose Git diff includes a registered file, including a deletion or either end of a rename
- **THEN** it records the matching paths and runs the registered command once through the existing runner, or reuses its same-input result from the current delivery or lightweight run
- **AND** it reports the current run, input binding, exit status and log separately from business execution

#### Scenario: The comparison or current proof is incomplete

- **WHEN** the comparison is unprovable, an affected command or path registration changes, an eligible tool is unavailable, or declared inputs change during execution
- **THEN** the local check reports the affected evidence as unverified and a missing required result prevents a passing conclusion
- **AND** a previously passing run cannot satisfy the current invocation

#### Scenario: Existing routing stays authoritative

- **WHEN** the repository has no path registration, the actual diff has no matching path, or the usual delivery checks report a failure
- **THEN** existing routing and delivery obligations continue to apply
- **AND** a successful documentation-only check does not establish business execution, write a project approval or change the native archive
