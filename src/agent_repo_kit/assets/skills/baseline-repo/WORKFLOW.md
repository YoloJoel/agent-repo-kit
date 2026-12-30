---
name: baseline-repo
description: Understand an existing repository from effective source paths, reconcile whole-scope responsibilities, and create or refresh current behavior Specs with evidence, independent readback and explicit verification gaps.
---

# Establish current behavior

Read **only** this workflow and `references/authoring-core.md` on the standard path; load specialized `references/*.md` below only when their trigger condition applies.
A bare invocation covers the whole repository; honor explicit narrower scope. Use `python hack/ai/ark.py` for `ark`.
Preserve accepted native Specs, IDs, human documents, decisions, and dirty files. Never edit business code to make generated prose true.

## 1. L1 Whole-Scope Breadth Map

Before dispatch, distinguish whole-repository work from an explicit narrower request.
Only whole-repository work may use whole-queue dispatch and reach Step 4. For a narrower
request, use the existing map/queue, select only authorized in-scope rows and report
scoped evidence and out-of-scope gaps. Do not replace or shrink the frozen denominator.

1. Run `ark baseline inventory` and `ark baseline discover`.
2. Inspect all in-scope source roots across the 7 responsibility groups (`api/messages`, `configuration/lifecycle`, `computation/storage`, `upgrade/background`, `operations`, `observability`, `build`).
3. Reconcile the independent source candidate inventory against those responsibilities before freezing; use `baseline coverage-status` → `source_denominator` to inspect exact production, pending, unmapped, outside-root and observed policy-excluded paths. Review conventional build/target/dist paths as inputs when Git-visible; explicit exclusions need justification. Inspect other_excluded_observed_inputs and test_inputs separately (test inventory is not assertion review). Explain each exclusion in review; a policy match or mapping a file does not review its production input. Record missing responsibilities as pending, not as broad coverage.
4. On a fresh run, record `<baseline>/capability-map.json` via `ark baseline coverage-record --document <map> --reviewer <id>` and freeze the denominator with `ark baseline behavior-tasks open`. For an existing queue, resume at Step 2; do not redo L1 or reopen the denominator as a routine step. Review genuine scope drift explicitly before extending the queue.
   *L1 + `entry refresh` + confirmed `policy.checks` enables daily local checks immediately; L2 advances per capability while remaining scope stays honestly `PARTIAL`/`PENDING`.*

## 2. L2 Capability Source Pass, Self-Contained Spec & `behavior-compile`

Use `ark baseline behavior-tasks status` as the L2 dispatch authority. For whole-repository
work, use `next` as the exact capability and stage, and repeat until `DRAFTS_COMPLETE`.
For narrower work, select eligible `pending`/`stale` stages from authorized rows in
`tasks`; skip out-of-scope `next` and never start or resume an out-of-scope attempt.
Start the selected stage with `ark baseline behavior-tasks start --capability <ID> --stage <stage>`.
Save the work, finish with the returned `--attempt` token, then refresh the queue.
A batch boundary does not stop remaining authorized work.

- **source:** Run `ark baseline work-packet --capability <ID>`. Inspect `context.source_review` before any Spec drafting, then `context.decision_hazards` and callers/consumers using `references/authoring-core.md`. Page unshown clues with `ark baseline discover --source <path> --offset <next_offset> --limit 64 --expected-index-sha256 <index_sha256>`; inspect actual source ranges, including caller and downstream result. Read each owned production input end to end, not only its indexed clues: use
  `ark baseline source-slice --source <path>` and continue with
  `--start <next_start> --expected-sha256 <source_sha256>` for long files, or read the
  complete local file directly. Resolve oversized lines/encoding directly. Trace the
  entry-to-return/effect chain, including caller and sink, before grouping. For each distinct reachable decision capture contrasting source cases (precise initial state/input, deciding guard, ordered observable effects and failure) before writing clauses; group equivalent clues and justify non-applicable/unreachable ones without inventing behavior. Persist owned draft units
  (stable id, capability, owner, trigger, deciding condition, outcome, evidence objects
  with path/reference/role/explains, depends_on including [] when none, and contract_facts
  if present) in the existing reviewed behavior inventory, using the same explicit values
  that the compact Spec draft will compile, or `<baseline>/behavior-inventory.json` if no inventory is registered. Preserve
  native paths, unrelated rows and stable IDs. Record contrasting business `source_cases` in
  the existing reviewed capability map and re-register changed map evidence with
  `coverage-record --document <map> --reviewer <id>`. Do not reopen the queue or run global
  readback/audit merely to save stage outputs. Run a safe read-only probe where useful.
- **spec:** Run `ark baseline case-drafts --capability <ID>` against the current registered
  source map; if a legacy line reference is invalid, reconcile the physical anchor and re-record the map without deleting old receipts; page all cases using next_offset and --expected-index-sha256 <index_sha256>. If a case exceeds the output budget, inspect the precise registered case directly before continuing. Use its exact typed source-side candidate scenarios as the starting text,
  not as verification. Carry every distinct decisive stimulus and observable field into
  the owning Requirement/Scenario; merge equivalent cases only when all conditions and
  results stay explicit. Keep unknown or unsupported cases pending. Do not pass these
  source-side drafts to the Spec-only reader. Write the self-contained current Spec and compact `draft-<ID>.json`. Run
  `ark baseline behavior-compile --draft <draft> --write` (when reusing a registered nondefault
  inventory, explicitly pass `--output <existing-inventory>`); do not hand-write scenario hashes
  or duplicate evidence catalogs. Compiler PASS means the authoring transformation worked;
  it does not certify structure, scenario coverage, independently compared acceptance cases
  or test evidence. Run `ark spec validate` for structure and `ark baseline spec-status` (only
  the latter accepts --scope for a limited contract source/document scope) and fix actual structural defects and missing registered provenance. A Scenario
  binding must include its readback question and the full observable conditions/result;
  compared acceptance cases remain PENDING until the independent Step 4 readback and
  behavior-bind-readback. Refresh the queue; if compilation or repair changed any earlier
  source facts, use the first stale stage and re-record its actual reviewed outputs before
  finishing the Spec stage.

## 3. Per-Capability Challenge and L2 Exit

- **challenge:** Run `ark baseline challenge-packet --capability <ID> --output .ai/runtime/challenge-<ID>.json`.
  Give only that packet to a fresh challenger when available; request independent contrasting cases from source clues, not only authored stimuli. Provide additional source windows for omitted paths/edges as needed, otherwise leave gaps pending. If no fresh challenger is available, disclose
  `same-agent-separate-pass`. Fix proven defects and recompile. Where mapped automated
  probes are available, run `ark baseline counterexamples` and
  `ark baseline verify --counterexamples` before finishing; missing runs remain `NOT_RUN`.
- A blocked or running capability does not stop unrelated `next` work. When no work is
  offered, resolve concrete blockers or wait for active workers. Resume a confirmed stopped
  worker with `behavior-tasks resume --capability <ID> --stage <stage> --attempt <old-token>`;
  keep its replacement token. If scope drift needs reconciliation, retain the frozen rows
  and record the actual map review before extending them.
- For whole-repository work, enter Step 4 only on fresh `DRAFTS_COMPLETE`. An empty `next`, a finished batch, or a
  local readback is not readiness. Before then leave global closure pending, and if
  genuinely blocked, report the next item and blocker from the existing queue. An explicit
  partial readback may support diagnostics, not whole-scope closure.

## 4. Views, Blind Readback & Two-Pass Audit Closure

1. Re-open source roots independently of the authored map and compare discovered responsibilities, production inputs and high-risk outcomes. Extend the existing frozen queue for newly reviewed capabilities (do not replace it); return to Step 2 for missing/stale work. Complete concrete module source reviews for the production inputs listed by coverage-status, including supporting exclusions. Reconcile source candidates with `ark baseline discovery-record`, then run frozen Spec-only readback: `readback-questions` → `readback-open` → fresh reader predicts from `reader.json` alone → `readback-judge` → `behavior-bind-readback` → `ark baseline behavior-record`.
2. After `behavior-record` succeeds, derive/refresh views (`ark baseline behavior-view --write` / `behavior-refresh-views`) and `ark baseline index-refresh`.
   Inspect `ark baseline capability-index` for current Specs, scoped evidence and known downstream runs. Its refresh status compares an adopted block with the persistent rendering. `ark check --base REV` can report the same read-only advice after verification when the final diff affects an adopted index. After reviewing the map and confirmed checks, use `ark baseline capability-index --write` to refresh the single project context block. If the activated Change has no usable verification receipt for its comparison, supply the intended `--base REV`. Set `paths.capability_index` to explicitly adopt an existing human-maintained Markdown entrance. Choose a separate entrance when the proposed host is registered as a native document check input. Resolve an existing block before moving the host. Keep native decisions, Specs and archives at their existing locations. Open items links attributable questions to the original decision source. Use `ark decision list` to inspect that source. After registering or resolving a question, follow the original run ID if the existing rules report stale evidence. Run `ark baseline verify` for a current baseline observation or the existing Change verification command for current delivery evidence.
3. Perform the two-pass audit (`source-audit.json`), run `ark baseline audit-record` and `ark onboarding-status --record` (and `ark baseline next --record --compact` if any gaps remain). Follow its actionable findings until reviewed work is exhausted or a real external blocker is recorded. Do not call DRAFTS_COMPLETE global coverage, and do not mistake a correct static declaration for executed business verification.

## On-Demand Specialized References (Load Only When Triggered)

- `references/readback.md`: `outcome_fields`, partial rounds, or `readback-open` / `readback-judge` errors.
- `references/source-audit.md`: Audit report rejections, historical archived audits, or open-finding rechecks.
- `references/behavior-model.md`: `contract_catalog` aliases, `behavior-change-record`, or verification downgrades.
- `references/specification.md`: Authoritative `doc/specs` reuse or non-OpenSpec Spec layouts.
- `references/analysis.md` / `references/artifact-quality.md`: Generating `behavior-view` tables or repairing `entry` quality findings.
- `references/generation.md` / `references/counterexample-review.md`: Multi-worker `behavior-tasks resume` or deep counterexample rubrics.
