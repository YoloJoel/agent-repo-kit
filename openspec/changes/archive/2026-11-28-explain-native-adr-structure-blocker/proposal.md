## Why

Kit preserves pre-existing ADRs during scaffolding. The installed Skill then performs a health check, and ordinary structural verification checks the mapped ADR directory against the Kit layout. An older Accepted ADR with a short layout can therefore block verification even when setup kept the original bytes and the project worker passes. The current diagnostic identifies the file only in prose. It leaves the reader to infer which headings triggered the blocker and what can safely be done.

The paired installed Skill and wheel replay is recorded in Library `libfile_fde3_f-c2dfd64d8e2481919817df3b1a370d6b_e4612d552810819199b55b040f849b3a`, SHA-256 `19022ff809952a8d1814156e30af85196f022e10f1c3ae1e55a80398fc63c87e`. Its product input was Kit #84. This design is based on #85 `797e6464afade986a109231c4e4942362383fce0`.

## What Changes

- Explain each existing `adr-structure` finding with a stable repository-relative path, the required heading literals absent under the existing check, and an action the project maintainer can evaluate.
- Tell readers to preserve Accepted content and consult the project's ADR owner about the format conflict. For an editable draft, direct the reader to its normal review.
- Keep the same structural gate, exit behavior and project verification paths. Short-format compatibility remains unavailable.

## Capabilities

### Modified Capabilities

- `toolkit` makes the existing ADR structure blocker actionable under REQ-RELATIONS-001.

## Impact

The proposed work affects the shared structural diagnostic, its user guidance, installed Skill and wheel distributions, and focused checks. [ADR-0005](https://github.com/YoloJoel/agent-repo-kit/blob/7a078dc85a52090530b843a819854814c307ccbe/docs/adr/0005-tool-independent-local-engineering.md) remains the governing design. The project retains ownership of its ADRs and native OpenSpec lifecycle.
