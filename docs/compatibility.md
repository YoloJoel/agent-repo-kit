# Compatibility and deployment status

Current Marketplace pin: `0.4.0-rc.13` (`ed21df0`), with post-`rc.13` improvements on `main` under `FAIL_DO_NOT_PROMOTE` generation gating. Current capability/evidence status is maintained in [quality-status.md](quality-status.md) and [README](../README.md).
Historical 0.3.2 pretest qualification is documented in docs/repairs/pretest-readiness-0.3.2.md.
Source-fact workflow qualification remains documented in docs/repairs/source-facts-0.3.1.md.
Behavior evidence and evaluation changes remain documented in docs/iterations/IT-08.md and docs/evaluation.md.
0.2.6 configuration/content/final-state changes remain documented in docs/repairs/onboarding-completeness-0.2.6.md.
Historical compatibility matrix checked: 2026-11-13, against product 0.2.1; environment-specific live trust is not inferred for later versions. A declared API shape,
generated config, a protocol test and a live trusted runtime are different claims.

| Surface | Shipped behavior | Local validation | Environment-specific follow-through |
| --- | --- | --- | --- |
| Python package/CLI | Python 3.11+, stdlib runtime, packaged resources and console entry | Unit/consumer tests and installed-wheel exercise | Python on each developer/CI machine |
| Standalone Skills | Standard root `skills/<name>/SKILL.md`; self-contained initialize helper | Actual Skills CLI discovery/installation and copied-folder execution | Host controls installation scope/loading; invoke initialize-repo per repository |
| Codex instructions/skills | Installed Skills plus generated project AGENTS | `npx skills@1.8.1` project-local install (`initialize-repo`, `baseline-repo`) and project runtime checks verified; live `codex exec` (`0.169.0`) blocked by external quota (`phase2-live-hosts.json`) | Confirm live model session with available quota; host controls skill loading |
| Codex Hooks | `.codex/hooks.json`, SessionStart and bounded Stop | Exact `.codex/hooks.json` SessionStart & bounded Stop subprocess protocol verified (`PASS`); live `codex 0.169.0` hooks-enabled session blocked by external quota (CLI notes `[features].hooks` replaces `[features].codex_hooks`) | Project/config trust (`--enable hooks` / trusted project); live runtime behavior when quota available |
| Claude plugin | Native plugin/marketplace metadata plus root skills/ | `claude plugin validate` passed; Claude Code `2.1.226` `--plugin-dir` live session discovered `agent-repo-kit:initialize-repo` and `agent-repo-kit:baseline-repo` | Marketplace remote pin update on formal release |
| Claude instructions/skills | Plugin Skills plus project CLAUDE/AGENTS | Live `2.1.226` plugin skill discovery + cross-worktree/session handoff verified (`phase2-live-hosts.json`) | Avoid duplicate project Skill copies after platform installation |
| Claude Hooks | Merge `.claude/settings.json`, SessionStart/Stop | Live `2.1.226` `SessionStart:startup` (`exit_code: 0`) and 1-turn clean termination verified; exact `.claude/settings.json` `SessionStart` & bounded `Stop` (`block` -> `systemMessage` -> `stop_hook_active` -> `paused`) verified via subprocess | Host permissions and Python interpreter apply; live multi-turn `Stop` in interactive TUI remains separate from `--print` |
| OpenCode | AGENTS and `.opencode/skills` | Native discovery layout generated (`NOT_INSTALLED_LOCALLY` during Phase 2 host check) | Install OpenCode and confirm live skill discovery; lifecycle plugin not implemented |
| Local Git check | Optional pre-commit command, custom-hook preservation | Actual rejecting commit exercise; no remote required | Opt-in, bypassable local check; no server protection claim |
| Other pipelines | Same CLI with actual comparison base | Generic documented command protocol | Native runner/toolchain/artifact setup remains project-owned |
| GitHub Actions | Consumer workflow plus toolkit OS/Python matrix | Local check/CI command exercises | Remote Actions execution and separately required check rules |
| Other runtimes | Human-readable rules and vendored CLI | No native adapter claim | Implement and validate a thin adapter before declaring support |

Local development executes on Linux/Python 3.12. The toolkit CI is configured for Linux,
Windows and macOS with Python 3.11/3.13; inspect actual workflow runs for their result.
A configured matrix is not a claim that it has already passed remotely.

Install once through Claude plugin or a Skills installer, then invoke initialize-repo per
repository. Its code/resources are inside the Skill folder; no source bootstrap, additional
checkout, URL instructions or global CLI is needed. Generated hooks use the vendored project
runtime. Skill loading and runtime trust remain host-owned. The source bootstrap/package
are developer compatibility entries, not normal user setup. Initialization does not modify
global instructions, silently authorize hooks or configure branch protection.

## Primary documentation

- [Codex project customization](https://learn.chatgpt.com/docs/customization/overview)
- [Codex AGENTS discovery](https://learn.chatgpt.com/docs/agent-configuration/agents-md)
- [Codex Hooks and trust](https://learn.chatgpt.com/docs/hooks)
- [Claude project instructions/imports](https://code.claude.com/docs/en/memory)
- [Claude Skills](https://code.claude.com/docs/en/skills)
- [Claude Hook event/output reference](https://code.claude.com/docs/en/hooks)
- [OpenCode instructions](https://opencode.ai/docs/instructions/)
- [OpenCode Skill discovery](https://opencode.ai/docs/skills/)
- [OpenCode plugin configuration](https://opencode.ai/docs/plugins/)

Adapters use the shared runtime; the toolkit does not assume that matching event names
across products imply identical trust, configuration, loading or blocking behavior.

## Final qualification

The 0.2.0 final iteration ran 102 source/installed workflow tests and native artifact checks. The
toolkit CI executes actual local/remote Skills installation and real OpenSpec 2.0.0 two-change
qualification in addition to Linux/Windows/macOS × Python 3.11/3.13. Actual final-head job
results, not this configuration description, establish platform acceptance. A real isolated
reference snapshot passed its unchanged Java/Maven native verify (226 tests), then a scoped
refactor with four new old-version characterization tests (230 tests) and a negative mutation.
Full-repository business semantics, production systems and unavailable old external source
are not certified. See acceptance.md for evidence and remaining runtime boundaries.
