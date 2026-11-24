---
name: baseline-repo
description: Understand an existing repository from effective source paths, reconcile whole-scope responsibilities, and create or refresh current behavior Specs with evidence, independent readback and explicit verification gaps.
---

# Establish current behavior

A bare invocation covers the whole repository; honor explicit narrower user scope. A batch never
changes that denominator. Use `python hack/ai/ark.py` for `ark`; initialize-repo supplies it.
Preserve accepted native Specs, IDs, human documents, decisions and dirty changes. Fix unsupported
new drafts against source. Record accepted-contract conflicts and observed defects separately;
do not modify business implementation to make generated prose true.

## 1. Open the complete scope before polishing a capability

Read repository rules and source/build/test boundaries. Run `baseline inventory` and
`baseline discover`, then read `references/generation.md`. Inspect registrations and observable
outputs in every in-scope source root. Record the initial capability map with
`baseline coverage-record`: retain pending API/message, configuration/lifecycle,
computation/storage, upgrade/background, operations, observability and build responsibilities.
An absent external peer excludes its internals, not local requests and failure handling.

Before polishing a contract, give every applicable capability an initial source-grounded behavior
outline in the existing inventory: trigger, deciding condition, observer/effect, source anchors
and unresolved questions. Read `references/behavior-model.md` for its schema. Unknown fields stay
unknown; a draft is not verified coverage. Do not introduce another ledger or invent likely defaults.
Reconcile lexical candidates as navigation, not one behavior per function or proof of reachability.

## 2. Complete bounded source tasks and advance the remaining scope

After recording the capability map, run `baseline behavior-tasks open` to freeze the denominator.
On a new session run `baseline behavior-tasks status`. Follow its next capability and stage.
Start the stage, save the returned attempt ID, and finish it after writing the source, Spec
or counterexample evidence. If an author was interrupted, continue other available tasks or
resume the interrupted stage using its attempt ID. See `references/generation.md` for the commands.

Use `baseline work-packet --capability <ID>` for the selected task. The packet shows
pending work, bounded source excerpts, omitted context and a draft seed. It is navigation, not
an analysis result. Each displayed source case carries its own finding codes. For
`source-case-format-mismatch`, identify the observables, declare neutral `outcome_fields`
for an object-shaped sample and obtain a new independent prediction. Keep the frozen
prediction intact. Read omitted callers, registrations and dependencies when they can determine
the result. An excerpt boundary is never a behavior boundary.

Read `references/source-facts.md` and `references/specification.md` for source analysis and
the actual Spec location/format before drafting. Establish this chain for each behavior:

1. **Entry and input domain:** actual route/caller and registration, active backend/build,
   configuration, caller-controlled setup and accepted input types.
2. **Earlier decisions:** guards or competing handlers that prevent reaching the branch.
   Where conditions can overlap, include a well-formed input satisfying multiple conditions.
   Otherwise record why they cannot overlap and use the nearest reachable alternative.
3. **Local decision:** exact predicate, equality/empty/absent cases and the nearest contrasting
   input. Keep the deciding expression or branch beside its precise source anchor.
4. **Propagation and observer:** follow returns, ignored errors, callbacks and later checks.
   Separate immediate return, enqueue, worker result and remote completion.
5. **State and variants:** committed effects before failure, reset/update order, other active
   conditions and material backend/configuration differences.

Persist inspected facts in the same inventory/source_cases. Keep source results separate from
later independent Spec predictions. Write each Requirement over the supported input domain,
with deciding conditions and observable outcomes in its own Spec. Group cohesive behavior, not
directories. Challenge each draft with a concrete counterexample from the chain, fix it and
reopen source. Leave unavailable variants pending, then continue accessible capabilities.

If no facts changed, inspect the concrete missing branch or advance another unblocked unit.
Do not repeatedly reopen identical readback inputs or reformat unchanged evidence while other
capabilities lack drafts. Packet rotation does not resolve the earlier gap.

## 3. Challenge the draft before formatting the remaining evidence

Once accessible capabilities have meaningful drafts, read `references/counterexample-review.md`.
Use a fresh source reviewer when the environment provides one, with the same authorized
generation model/strength. Give it the declared scope, actual source and current drafts; withhold
the author's diagnosis and self-grades. Request deciding omissions and concrete counterexamples,
not replacement prose. The author fixes supported draft findings and reopens affected paths.
Keep uncertainty and accepted-contract conflicts explicit. If fresh review is unavailable,
perform a separate source pass and record that limitation. A focused challenge does not replace
the complete source audits below or establish independent acceptance.

At an unconditional claim, run or trace the same entry twice, changing one reachable
deciding condition. Write down both stimuli and the first guard or side effect where their
outcomes diverge. Put that condition in the owning Requirement and its affected Scenario.
For example, check whether a callback can mutate the state that the caller promises to preserve.
Review defaults and partially initialized/reused state as part of the effective input domain.
Distinguish a selected operation from a reached callback, the caller's writes from callback writes,
and one added occurrence from final collection cardinality. Reconcile every current normative
occurrence of the same promise, including Scenario THEN lines, before recording it as supported.

## 4. Enrich the existing inventory and derive its views

Once each capability has a meaningful draft, enrich units with dimensions, assertion evidence,
challenge results and exact normative references. `baseline behavior-record` still requires
the complete review schema; saving a draft never satisfies it. Retain all unresolved obligations.
Use named evidence anchors instead of copying exact observations repeatedly.
Reconcile scanner candidates and limitations using the document format in generation.md, then
run `baseline discovery-record --document <reconciliation> --reviewer <actual identity>` and
`baseline discovery-status`. Scanner reconciliation does not replace the full behavior inventory.

Read `references/analysis.md`. Use `baseline behavior-view`
for new contract/case tables, preserve human prose, and register documents and selected promises.
For ordinary source-verified behavior already authorized by the current-behavior assignment,
record the Agent's preservation reasoning and continue without repeated owner approval. Actual
product choices, accepted-contract conflicts and defects need explicit disposition.

Link cross-module source samples with source_case_refs. Use baseline behavior-refresh-views to
refresh the contract and cases together, then reconcile affected pending clauses.
Review every current occurrence of a changed fact across modules/contracts/cases/Specs. Different
observers or conditions are not automatically equivalent. Never overwrite a prediction with a
source outcome to clear a mismatch. Refresh navigation with `baseline index-refresh`.

## 5. Qualify the stable candidate

Read `references/source-audit.md` and `references/artifact-quality.md`. Perform a real source-first
audit and a separate source recheck, preserving original and new findings. Include the entire
declared scope, current support materials and referenced unregistered documents. Persist the
actual passes now; bind the final audit record after all affected artifact edits below.
Hashes and two records do not establish two semantic reviews.

Read initialize-repo's engineering-verification guidance. Check actual assertion statements,
reached branches and native case IDs; run confirmed available checks. Preserve failures, skips
and zero-selection as such. Missing assertions remain gaps, never a reason to relabel automated
verification as manual. Use `baseline verify` for confirmed configured checks without a Change;
retain its actual command records and logs. Before freezing the evidence, preview the mappings with
`baseline counterexamples` and run `baseline verify --counterexamples`. Follow the executable
counterexample protocol in `references/behavior-model.md` for case IDs and failure controls. If running a check directly, save the actual argv,
working directory, exit status and unedited output at execution time. A later prose claim is not
a captured run. Do not invent Changes or Git history merely to run native tests.

Before freezing, stabilize source/test roots, policy, Verification metadata and native format.
Run the available strict native Spec validator; unavailable validation remains NOT_RUN. Read
`references/readback.md`; use `readback-questions` for literal source-case stimuli plus distinct
Scenario questions. Freeze after the full draft is stable. Give a fresh reader only reader.json,
which includes frozen Specs, stimuli and the source-free response contract. The reader writes
predictions only; the author records them with the actual reader identity before source
adjudication. Never reuse the source reviewer as this fresh reader. If no unused context exists
and the task does not require independent readback, use `same-agent-separate-pass` and disclose
the source exposure. If independence is required, retain that gate as pending and continue
unaffected work. Preserve wrong/ambiguous answers.
Open another round only when frozen inputs change; byte-identical input reuse retains actual
reader identity/provenance. No strong reviewer silently replaces weak-generated text or predictions.

## 6. Report and resume concrete gaps

Refresh entry/configuration using initialize-repo guidance and refresh cases/index after final
readback bindings. Reopen affected source paths and recheck the final edited artifacts; append
the actual recheck when needed, then use `baseline audit-record` to bind final bytes. Run
baseline status/validate/spec-status/coverage-status/behavior-status and `onboarding-status --record`.
Report semantic gaps, coverage, mappings and actual execution separately. Use
`baseline next --record --compact` for remaining stages and `baseline work-packet --record`
for concrete capability work. Neither command approves work. Environment blockers affect only
dependent tasks; continue accessible work. If only inaccessible obligations remain, checkpoint
the exact dependency and needed action. Partial or time-limited work stays partial.

Default completion still requires current Specs and both real audits across the declared scope.
Save recoverable progress after each capability or review pass, give brief factual updates and
continue without routine permission prompts.
