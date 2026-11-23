---
name: baseline-repo
description: Understand an existing repository from effective source paths, reconcile whole-scope responsibilities, and create or refresh current behavior Specs with evidence, independent readback and explicit verification gaps.
---

# Establish current behavior

A bare invocation covers the whole repository. A batch is work ordering, not a scope reduction.
Use the target's `python hack/ai/ark.py` for commands abbreviated `ark`; initialize-repo supplies
it if absent. Preserve native paths, accepted requirements, IDs, decisions and dirty changes.
Do not repair business implementation to make generated wording true. Resolve incorrect drafts
against source; keep accepted contract conflicts and observed defects explicit.

Work in the following order. Do not start by writing one Spec per directory or by filling a
checklist from a previous Spec. `ark baseline next --record --compact` is bounded navigation and a progress checkpoint; `ark baseline next` retains every finding. Its declared PASS is
not an independent conclusion about the code.

1. **Establish the entire responsibility map before drafting.** Read repository rules and native
   source/build/deployment/test boundaries. Run `baseline inventory` and `baseline discover`.
   Read `references/generation.md` and complete its breadth pass across all source roots. Record
   the initial capability map with `baseline coverage-record`, including pending responsibilities
   and source_cases derived without Spec answers. Explicitly include operations, observability,
   build/packaging and local sides of external contracts. An unavailable external peer excludes
   its internals, not this repository's requests, errors or state effects. Keep the full denominator.
2. **Establish effective paths for one capability.** Read `references/source-facts.md` and
   `references/behavior-model.md`. Inspect entry/registration, ordered selection, actual consumer,
   branch and final observable effect. Write source facts and contrasting stimuli before prose.
   Trace callers back out: which return is propagated, ignored or delivered asynchronously?
   Record units and source cases in existing evidence. Definitions and unregistered operations
   remain observations; they cannot establish a current interface. Reconcile discovery candidates
   with `baseline discovery-record`; lexical scans do not prove reachability or exhaustiveness.
3. **Write each fact once, then connect the documents.** Read `references/specification.md` and
   `references/analysis.md`. Use the verified fact set to write current clauses and Scenarios,
   cohesive contracts/cases and useful module explanations. Put deciding conditions in the Spec.
   Record the behavior inventory after actual review; unresolved cases/assertions stay pending.
   For newly authored contracts/cases, use `baseline behavior-view` as described in analysis.md
   to derive their tables from this inventory. Refresh the cases view after frozen readback binding.
   Review/register the resulting documents; do not copy caller lists, preservation labels or
   execution status into every row. Preserve existing native/human documents during migration.
   Link shared facts
   through canonical keys and current requirements. If native prose repeats a fact, locate and
   update every current occurrence in modules/contracts/cases/specs; a corrected defect note does
   not repair an older contradictory contract. Preserve historical raw snapshots.
4. **Challenge each draft against source, then continue the breadth pass.** Reopen source independently of
   the draft's headings and seek competing outcomes for registrations, overlaps, thresholds,
   empty/absent values, ignored returns and worker failures. Correct unsupported drafts and record
   unresolved findings. This local source challenge does not require freezing another reader round
   after every capability. Build the complete question set as you go; do the final Spec-only
   readback after the scope's draft, policy and format are stable. Early readback can resolve a
   particular uncertainty, but must not repeatedly postpone the remaining accessible capabilities.
5. **Continue every pending capability.** A missing toolchain or unavailable device is an execution
   blocker, not a reason to abandon accessible static analysis of other responsibilities. Reconcile
   each batch against the whole map and all eleven behavior surfaces. Work pending unblocked rows
   automatically; preserve concrete inaccessible variants and their remaining local obligations.
   Use the existing single decision ledger for genuine unresolved product choices. For ordinary
   source-verified behavior within the user's current-behavior assignment, record the Agent's
   preservation reasoning and continue `baseline promote` without additional owner approval.
   Keep disputed intent, accepted-contract conflicts and defects pending; never invent human approval
   or silently turn an observed bug into an accepted promise.
6. **Stabilize and audit the complete current delivery.** Read
   `references/source-audit.md` and `references/artifact-quality.md`. Perform an actual source-first
   pass, record errors before edits, then a separate source recheck after fixes. Carry finding IDs
   forward and continue when a recheck reveals actionable errors. Check all current Baseline
   modules/contracts/cases, Specs, behavior inventory, capability map, entry and navigation against
   the same effective facts. Inspect unregistered referenced contracts too. Include canonical
   fact conflicts, actual link targets and exact source/test paths; ellipses are not evidence paths.
   Record with `baseline audit-record`. Hashes and two records do not prove two semantic reviews.
   Before the final readback/audit freeze, run the installed native Spec validator in strict mode
   when available, and fix applicable format warnings while preserving IDs and deciding conditions.
   Keep conditions in the owning Spec's clauses/Scenarios; never shorten by delegating them to
   Baseline. If the native CLI is unavailable, record NOT_RUN and continue accessible review.
7. **Qualify verification separately.** Read initialize-repo's engineering-verification guidance.
   Review each mapped assertion's full executable statement, stimulus, reached branch and observed
   result. Match command filters to actual native case IDs, including parameterized/disabled cases.
   Run available confirmed checks and preserve genuine failures; zero selected cases are NOT_RUN.
   Unavailable runs stay NOT_RUN/PENDING with concrete requirements and environment conditions.
   Do not downgrade required checks or Verification modes to get PASS. Build/test mapping is not
   execution; historical execution must be bound to its actual inputs and environment.
8. **Freeze the complete candidate and challenge its predictions.** Read `references/readback.md`.
   Set actual source/test roots, check mappings and supported Verification metadata before freezing.
   Give a fresh reader only current Specs and the accumulated stimuli; record predictions before
   source adjudication. Withhold source answers, expected errors and the author's rationale. Use a
   separate context when available; otherwise label same-agent review explicitly. Wrong/ambiguous
   predictions remain findings despite structural PASS. Repair actionable errors, recheck source,
   and open a new round only when its frozen inputs need to change. An unchanged status command
   or an unnecessary reader session does not advance coverage. Keep uncovered obligations visible.
9. **Refresh the final entry and report exact scope.** Reconcile AGENTS/project-entry/OpenSpec
   configuration using initialize-repo guidance. Refresh `baseline index-refresh` before final
   audit registration; include edited navigation and native prose in that audit. Run baseline
   status/validate/spec-status/coverage-status/behavior-status and `onboarding-status --record`.
   Structure PASS never overrides semantic findings. Report corrected drafts, unreviewed scope,
   static semantic gaps, mapped assertions, actual selected/executed cases and external limits
   separately. Use `baseline next --record` to continue any remaining authorized work. Repeated
   unchanged inputs/findings are a signal to do the concrete task or checkpoint its real blocker;
   running the same status command again is not progress. Missing assertions/execution do not
   require rewriting correct behavior. If only inaccessible
   work remains, checkpoint with the precise needed action; do not call partial onboarding complete.

Default completion includes current Specs and both real audit passes. A limited/analysis-only
user request takes precedence and must retain its exact boundary. For onboarding without a
candidate Change, execute confirmed native checks directly; do not create fake Changes/Git
history to clear `ark check`. Preserve its result separately. Later development refreshes affected
knowledge through native workflows; no daily toolkit Skill or CI is required.

Keep authoring economical: use behavior-model.md's named exact evidence anchors and readback.md's
frozen-case binding helper instead of copying evidence prose, observed values or Scenario hashes.
Do not create a second fact ledger. Send brief progress updates after each capability or review
pass, naming actual changes/findings and next work; keep working without routine continuation prompts.
