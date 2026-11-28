## Context

The paired red reproduction uses the mapped `architecture/decisions` root, one ordinary numbered Accepted ADR, existing OpenSpec and Codex configuration, and the same requirement and worker mapping in both fixtures. Wheel `ark init` reports its scaffold result separately. Skill setup reports scaffold and health together. Its health check and the vendored structure checks share `structure_findings`.

A layout exception would need a candidate-external approval and a verifiable first-installation boundary. The existing wheel, Skill helper, `check --base`, and bare cold reads provide neither. A future compatibility design requires separate review and proof of that authority. This Change has no compatibility outcome.

## Decisions

### Report the existing failure

Keep the existing sorted numeric Markdown scan under the effective `paths.adr` root, the same safe path resolution and read, and the existing presence predicate. That predicate is a literal, case-sensitive substring check for `## Context`, `## Decision`, `## Alternatives`, and `## Consequences`. Compute the missing list once with that same predicate, in that order, and use it both to decide whether there is a finding and to explain the result. Do not turn this work into a new Markdown parser or add checks for heading placement or section content. A layout that passed or failed the existing predicate retains its result.

Each existing failing file emits one `adr-structure` entry with `status: FAIL`, a `path` using the file's canonical project-relative POSIX spelling, and a `missing_headings` array containing the exact absent heading literals. Keep the existing message prefix and path available for users and add the ordered missing headings and a short action in the same human-readable message. The shared producer should make the same fields visible in the Skill's nested health diagnostics and in vendored `doctor`, `spec validate`, `verify --phase structure` and `check --base` whenever those entry points currently surface the finding.

Suggested guidance: “For an editable draft, complete these sections through the project's ADR review. For an Accepted ADR, preserve the original and ask the project ADR owner to review the format conflict.” The message never instructs people or agents to rearrange, move, replace or hide an Accepted original. A valid superseding decision may be part of the project's lifecycle, but it does not cure the original's structural failure. Do not promise an exception or a successful validation outcome after escalation.

### Keep the existing verification contract

The report is read-only with respect to ADR files and policy. Keep the set of files scanned, number and ordering of findings, strict severity, aggregate outcomes and entry-point exit codes. Wheel scaffolding retains its setup-only status. The installed Skill's health step retains its failure when the structure check fails. A cold clone without runtime cache rebuilds the same finding. A candidate-owned declaration or the comparison ref provided to `--base` supplies no change to this gate.

Do not add policy fields, an approval path, scope exceptions, an allowlist or an ADR write path. Do not widen the generic `format_exceptions` codes. The new diagnostic path is reporting data. Keep it out of exception matching if attaching it earlier would cause the existing matcher to treat an unsupported ADR declaration differently. Keep duplicate number, lifecycle status, successor checks, and Accepted-body protection independently effective wherever they already apply. Existing business mappings, real worker failures, phase selection, and native OpenSpec validation continue through the same entry points. A worker PASS remains distinct from a structural failure. Existing ADR and settings bytes, Spec IDs and history remain under project authority.

## Alternatives

Leaving the current message alone retains the gate and the ambiguity. Documenting the four headings only in the CLI reference does not identify which are missing in a particular project. Improving the shared diagnostic addresses the observed problem within the existing check. Genuine native short-format support would require independent authority and a separate reviewed design.
