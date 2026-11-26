# agent-repo-kit contributor instructions

This repository builds a generic toolkit; keep business domains, programming languages,
model providers and runtime adapters separate. The user's requested scope takes priority.

For work on the toolkit itself, start at [HANDOVER.md](HANDOVER.md). Resume the current iteration or its open PR and update that same handover in the change before passing work to the next conversation.

- Runtime implementation: authoritative domain modules in `src/agent_repo_kit/runtime/` (`01_*.py`–`09_*.py`, Python 3.11+ standard library only); `python tools/build_native.py` deterministically assembles both `src/agent_repo_kit/core.py` and `skills/initialize-repo/scripts/engine.py` (vendored as `hack/ai/ark.py`). Never hand-edit generated `core.py` or `engine.py`.
- Distribution assets: `src/agent_repo_kit/assets/`. Native installers manage Skills;
  project initialization writes rules/runtime and preserves installer-owned folders;
  editing these does not install a personal ChatGPT skill or authorize changing global settings.
- Native release: root `skills/` plus `.claude-plugin/`; regenerate using
  `python tools/build_native.py` after runtime/workflow/resource changes, and check with
  `python tools/build_native.py --check`. Never hand-edit generated native resources.
- Workflow sources are `assets/skills/*/WORKFLOW.md`; root SKILL.md files are generated.
  Installed plugin/Skills are the primary user entry; source bootstrap remains compatibility.
- Behavioral promises: `openspec/specs/toolkit/spec.md`. Architecture choices: `docs/adr/`.
- Reuse current source, specifications and actual execution results; distinguish planned
  adapter support from implemented configuration/protocol/live-runtime verification.
- Preserve consumer human instructions, native OpenSpec artifacts/IDs, settings and dirty files.
- Do not report scaffolding as semantic baseline approval, textual REQ matches as assertion
  quality, unavailable checks as PASS, or Hook config as trusted/live runtime integration.
- Use local validation for toolkit changes. Record the candidate commit, environment,
  commands, results and skipped checks in the PR or handover. GitHub Actions runs are
  manual. Use local evidence for routine verification and record unavailable platforms as `NOT_RUN`.
- Confirm changes with `python -m unittest discover -s tests -v` after installing the package,
  or `PYTHONPATH=src python -m unittest discover -s tests -v` during development.
- Validate built-wheel assets and the vendored consumer path when packaging or initialization
  changes. Keep tests focused on observable workflow guarantees rather than implementation mirrors.
- Save recoverable progress before interruptions. Use independent scoped changes for larger
  follow-up work; no workflow or Hook should force an infinite stop/continue cycle.
