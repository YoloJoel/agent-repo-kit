---
name: optimize-performance
description: Diagnose and implement measurable performance, resource, concurrency or isolation improvements using native project measurements and the same local verification as an ordinary Change.
---

# Optimize performance

1. Read `AGENTS.md`, the applicable current Spec and accepted ADRs, and [the evidence protocol](references/performance-protocol.md). Run `python hack/ai/ark.py doctor` and confirm `capabilities.performance_protocol` is `1`. Use the project initializer's explicit upgrade if the runtime is older.
2. Identify production work, deployment topology, active domains, resource ownership and release, shared dependencies and the fault boundary. Trace affected consumers, including shared configuration. Compare practical alternatives, identify the bottleneck and agree on the target, guard metrics and rollback conditions in the existing Change Design.
3. Freeze a versioned agreement and its workload, collection command, environment, limits, sampling rule and thresholds before seeing candidate results. Use the repository's tests and measurement tools. Link new experiments in `behavior-plan.json`; inherit accepted contract mappings from policy. Obtain approval for changed commitments through the repository's ordinary delta and ADR process.
4. On the confirmed original run `python hack/ai/ark.py verify --phase ready --change ID --base ORIGINAL`. Save the original snapshot. Implement the candidate, then run `python hack/ai/ark.py verify --phase delivery --change ID --base ORIGINAL` and `python hack/ai/ark.py check --base ORIGINAL`. Use actual worktree/current-base semantics when working locally. Ordinary Changes use those same commands and execute only affected experiments.
5. Compare required metrics and the behavior, resource and fault guards individually. Reconcile missing or incomparable evidence and preserve observed failures, already-breached original limits, tradeoffs and untested conditions. Keep the agreement, raw sample files, logs, current fingerprints and run IDs for review. Record a decision to adopt, decline or gather more evidence. Use the project's existing native synchronization and archive after acceptance.
