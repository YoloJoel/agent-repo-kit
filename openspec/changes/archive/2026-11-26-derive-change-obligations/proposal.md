# Derive Change obligations from the engineering goal

## Why

An ordinary development request needs a way to turn the goal into scoped current behavior,
proposed outcomes and executable verification. I1 also closes gaps found in original evidence
provenance and the reporting of target checks during readiness.

## What Changes

- Update consumer guidance and templates for the same native Change across development tools.
- Allow a behavior plan to associate declared critical consumers with existing verification cases.
- Honor the original Git comparison point for readiness and bind delivery to its original source.
- Keep target outcomes unexecuted in readiness reports and screen inherited performance obligations
  in the ordinary Change design and actual-diff review.

## Capabilities

- Modified capability `toolkit`.

## Impact

- Runtime in `src/agent_repo_kit/runtime/08_verification.py` and consumer guidance in
  `src/agent_repo_kit/assets`.
- Existing behavior plans and the lightweight workflow continue to apply. The project retains
  responsibility for identifying consumers, accepted contracts and appropriate evidence.

Kind: feature
