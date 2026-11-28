---
name: baseline-repo
description: Understand an existing repository from effective source paths, reconcile whole-scope responsibilities, and create or refresh current behavior Specs with evidence, independent readback and explicit verification gaps.
---

# Establish current behavior

Read **only** this workflow and `references/authoring-core.md` on the standard path; load specialized `references/*.md` below only when their trigger condition applies.
A bare invocation covers the whole repository; honor explicit narrower scope. Use `python hack/ai/ark.py` for `ark`.
Preserve accepted native Specs, IDs, human documents, decisions, and dirty files. Never edit business code to make generated prose true.

## 1. L1 Whole-Scope Breadth Map

1. Run `ark baseline inventory` and `ark baseline discover`.
2. Inspect all in-scope source roots across the 7 responsibility groups (`api/messages`, `configuration/lifecycle`, `computation/storage`, `upgrade/background`, `operations`, `observability`, `build`).
3. Record `<baseline>/capability-map.json` via `ark baseline coverage-record --document <map> --reviewer <id>` and freeze the denominator with `ark baseline behavior-tasks open`.
   *L1 + `entry refresh` + confirmed `policy.checks` enables daily local checks immediately; L2 advances per capability while remaining scope stays honestly `PARTIAL`/`PENDING`.*

## 2. L2 Capability Source Pass, Self-Contained Spec & `behavior-compile`

For the next capability in `ark baseline behavior-tasks status`:
1. Start the `source` stage (`ark baseline behavior-tasks start --capability <ID> --stage source`) and run `ark baseline work-packet --capability <ID>`.
2. Inspect `context.decision_hazards` and omitted callers/consumers using the five checks in `references/authoring-core.md`. When a local runner can disambiguate a subtle branch, run a safe read-only check/probe rather than guessing.
3. Write self-contained `openspec/specs/<ID>/spec.md` (passing the self-containment gate in `references/authoring-core.md`) and compact `draft-<ID>.json`, then run `ark baseline behavior-compile --draft <draft> --write` (never hand-write SHA-256 scenario hashes or duplicate `evidence_catalog` blocks).
4. Finish `source` (`ark baseline behavior-tasks finish --capability <ID> --stage source`), then record `spec` (`start --stage spec` → `finish --stage spec`).

## 3. Draft Challenge (`challenge-packet`) & Pre-Freeze Counterexample Run

1. Start `challenge` and generate one self-contained review packet:
   `ark baseline challenge-packet --capability <ID> --output .ai/runtime/challenge-<ID>.json`
2. Pass **only** that file to a fresh challenger context when available (otherwise perform a separate source pass and disclose `same-agent-separate-pass`). Fix supported contradictions or missing conditions in `spec.md` and `draft-<ID>.json`, then re-run `behavior-compile --write`.
3. If `policy.checks` has an available automated runner, run `ark baseline counterexamples` and `ark baseline verify --counterexamples` now before finishing `challenge` (retaining missing/skipped cases as `NOT_RUN`).

## 4. Views, Blind Readback & Two-Pass Audit Closure

1. Reconcile source candidates with `ark baseline discovery-record`, then run frozen Spec-only readback: `readback-questions` → `readback-open` → fresh reader predicts from `reader.json` alone → `readback-judge` → `behavior-bind-readback` → `ark baseline behavior-record`.
2. After `behavior-record` succeeds, derive/refresh views (`ark baseline behavior-view --write` / `behavior-refresh-views`) and `ark baseline index-refresh`.
   Inspect `ark baseline capability-index` for current Specs, scoped evidence and known downstream runs. Its refresh status compares an adopted block with the persistent rendering. `ark check --base REV` can report the same read-only advice after verification when the final diff affects an adopted index. After reviewing the map and confirmed checks, use `ark baseline capability-index --write` to refresh the single project context block. If the activated Change has no usable verification receipt for its comparison, supply the intended `--base REV`. Set `paths.capability_index` to explicitly adopt an existing human-maintained Markdown entrance. Choose a separate entrance when the proposed host is registered as a native document check input. Resolve an existing block before moving the host. Keep native decisions, Specs and archives at their existing locations. Open items links attributable questions to the original decision source. Use `ark decision list` to inspect that source. After registering or resolving a question, follow the original run ID if the existing rules report stale evidence. Run `ark baseline verify` for a current baseline observation or the existing Change verification command for current delivery evidence.
3. Perform the two-pass audit (`source-audit.json`), run `ark baseline audit-record` and `ark onboarding-status --record` (and `ark baseline next --record --compact` if any gaps remain).

## On-Demand Specialized References (Load Only When Triggered)

- `references/readback.md`: `outcome_fields`, partial rounds, or `readback-open` / `readback-judge` errors.
- `references/source-audit.md`: Audit report rejections, historical archived audits, or open-finding rechecks.
- `references/behavior-model.md`: `contract_catalog` aliases, `behavior-change-record`, or verification downgrades.
- `references/specification.md`: Authoritative `doc/specs` reuse or non-OpenSpec Spec layouts.
- `references/analysis.md` / `references/artifact-quality.md`: Generating `behavior-view` tables or repairing `entry` quality findings.
- `references/generation.md` / `references/counterexample-review.md`: Multi-worker `behavior-tasks resume` or deep counterexample rubrics.
