# 关键源码、文档、PR 与证据索引

本索引对应 `main` 提交 `bdbae73944891cea8a28de6d7b52a3cbdb470717`（`bdbae73`）。

---

## 1. GitHub 仓库与关键分支 / PR

- **仓库**：`https://github.com/YoloJoel/agent-repo-kit`
- **代码与 Skill 基线**：`bdbae73`（PR `#48`）
- **本地自主研发交接目录（已通过 PR `#49` 并入 `main`）**：[agent-repo-kit-handover/](README.md)
- **Marketplace 固定提交（`0.4.0-rc.13`）**：`ed21df0fa4ec8c8f4e177bb67cd83b999217fdad`（PR `#36` / `9530f1a`）

| PR 编号 | 标题 / 主题 | 状态 | 合并提交 |
| --- | --- | --- | --- |
| `#17`–`#18`, `#20` | `0.3.1`、`0.3.2`、Claude `0.4.0-rc.1` 默认发布 | Merged | `438dd03` / `514195e` / `07c1417` |
| `#19`, `#21`–`#25` | RC1/RC2 堆叠历史 Draft PR | Open (Superseded，已通过 `#26` 合入) | 祖先已并入 `ac7179f` |
| `#26`–`#36` | RC2–RC13 行为质量修复（Q1–Q8、readback、`work-packet`、`baseline verify`） | Merged | `ac7179f`..`9530f1a` |
| `#37`–`#44` | 局部绑定、`outcome_fields`、JSON 诊断、视图刷新、`behavior-tasks`、可执行反例、`PENDING` 对齐 | Merged | `b4e7cec`..`c1d6f5b` |
| **`#45`** | 阶段 0：四阶段路线图、版本守卫、`examples/task-dispatcher` 微基准 | **Merged** | `ee8b0e8` |
| **`#46`** | 阶段 1A：`decision_hazards` 线索、`work-packet` 摘要、`baseline challenge-packet` | **Merged** | `907fdb6` |
| **`#47`** | 阶段 1B：`baseline behavior-compile` 精简草稿编译器 | **Merged** | `c407af7` |
| **`#48`** | 阶段 1C：178 行主路径瘦身、根路径写盘守卫、`phase1c-micro-eval.json` | **Merged** | `bdbae73` |
| **`#49`** | 阶段收尾文档同步与 `agent-repo-kit-handover/` 本地自主研发交接包 | **Merged** | `5e8446e` |
| **`#50`** | 重写 `README.md` 突出产品定位、原则与工作流 | **Merged** | `0efa9e0` |
| **`#51`** | 修复微基准 `M1`/`M2`/`M7`/`M8` 题干、记录 `flash` `8/8` 冒烟及私仓 CI 鉴权 | **Merged** | `cf544ff` |
| **`#52`** | `behavior-tasks finish --stage challenge` 前置反例执行硬门禁 | **Merged** | `db64d0c` |
| **`#53`** | `dbader/schedule@82a43db` 外部盲测证据冻结与编译/工作流摩擦修复 | **Merged** | `21380e9` |
| **`#54`** | `ARK-BL-013`：`openspec/specs/toolkit/spec.md` 长条款精简并通过 `strict` 零警告 | **Merged** | `397bda6` |
| **`#55`** | `ARK-BL-007` 外部三入口（`OpenSpec`/`Superpowers`/`Direct`）连续两次演进变更证据 | **Merged** | `0bfa0af` |
| **`#56`** | `ARK-BL-008` `Claude 2.1.226` / `Codex 0.169.0` / 跨 worktree 宿主实测与兼容矩阵定稿 | **Merged** | `701458f` |
| **`#57`** | `ARK-BL-005` `fabfuel/circuitbreaker@f7f216c` 外部双 `flash` 一次性盲测证据冻结 | **Merged** | `6b62a1a` |
| **`#58`** | `ARK-BL-012` 关闭历史 Draft PR 与 `readback_questions` slug/视图顺序修复 | **Merged** | `4b2a4a5` |
| **`#59`** | `ARK-BL-010` `core.py` 9 领域模块拆分、`build_native.py` 组装与千文件性能实测 | **Merged** | `bd0f95a` |
| **`#60`** | `ARK-BL-011` C/C++/Java/TS/JS/Go 结构化 `decision_hazards` 扩展与正反单测（本地全量通过，远端 Actions 额度耗尽 `NOT_RUN`） | **Merged** | 见 `origin/main` |

---

## 2. 核心源码、构建与发布清单

- 运行内核源码模块（9 个领域模块，Python 3.11+ 标准库）：[src/agent_repo_kit/runtime/](../src/agent_repo_kit/runtime/)
- 组装后的单文件运行内核（7,666 行，勿手改）：[src/agent_repo_kit/core.py](../src/agent_repo_kit/core.py)
- 包版本入口：[src/agent_repo_kit/__init__.py](../src/agent_repo_kit/__init__.py)
- 规范 Skill 源与核心作者参考：
  - [src/agent_repo_kit/assets/skills/initialize-repo/WORKFLOW.md](../src/agent_repo_kit/assets/skills/initialize-repo/WORKFLOW.md)
  - [src/agent_repo_kit/assets/skills/baseline-repo/WORKFLOW.md](../src/agent_repo_kit/assets/skills/baseline-repo/WORKFLOW.md)
  - [src/agent_repo_kit/assets/skills/baseline-repo/references/authoring-core.md](../src/agent_repo_kit/assets/skills/baseline-repo/references/authoring-core.md)
- 原生打包生成与漂移检查脚本：[tools/build_native.py](../tools/build_native.py)
- 生成后的原生分发产物（严禁手改）：
  - [skills/baseline-repo/SKILL.md](../skills/baseline-repo/SKILL.md)（47 行）
  - [skills/baseline-repo/references/authoring-core.md](../skills/baseline-repo/references/authoring-core.md)（131 行）
  - [skills/initialize-repo/SKILL.md](../skills/initialize-repo/SKILL.md)（65 行）
  - [skills/initialize-repo/scripts/engine.py](../skills/initialize-repo/scripts/engine.py)（SHA-256 `5a31c013b52826393f823d8bf421a557fe27e06336cb51a98d4e1686ea91dc29`）
  - [skills/initialize-repo/scripts/resources.json](../skills/initialize-repo/scripts/resources.json)
  - [.claude-plugin/plugin.json](../.claude-plugin/plugin.json)、[.claude-plugin/marketplace.json](../.claude-plugin/marketplace.json)
- CI 流水线定义（8 项检查与版本锁）：[.github/workflows/verify.yml](../.github/workflows/verify.yml)

---

## 3. 规范、架构、路线图与评测工具

- 贡献者铁律：[AGENTS.md](../AGENTS.md)
- 当前规范（933 行）：[openspec/specs/toolkit/spec.md](../openspec/specs/toolkit/spec.md)
- 架构说明与 ADR：[docs/architecture.md](../docs/architecture.md)、[docs/adr/](../docs/adr/)
- 能力状态、CLI、兼容性与评测协议：
  - [docs/quality-status.md](../docs/quality-status.md)
  - [docs/cli.md](../docs/cli.md)
  - [docs/compatibility.md](../docs/compatibility.md)
  - [docs/evaluation.md](../docs/evaluation.md)
  - [docs/acceptance.md](../docs/acceptance.md)
- 路线图与技术方案：
  - [docs/iterations/generation-efficiency-roadmap.md](../docs/iterations/generation-efficiency-roadmap.md)
  - [docs/iterations/phase1-authoring-diet-design.md](../docs/iterations/phase1-authoring-diet-design.md)
  - [docs/iterations/quality-repair-program.md](../docs/iterations/quality-repair-program.md)
  - [docs/iterations/quality-repair-results.md](../docs/iterations/quality-repair-results.md)
- 微基准与资格脚本：
  - [examples/task-dispatcher/](../examples/task-dispatcher/)
  - [tools/qualify_micro_eval.py](../tools/qualify_micro_eval.py)
  - [src/agent_repo_kit/assets/quality_trial.py](../src/agent_repo_kit/assets/quality_trial.py)
  - [tools/qualify_behavior.py](../tools/qualify_behavior.py)、[tools/qualify_source_facts.py](../tools/qualify_source_facts.py)、[tools/qualify_openspec.py](../tools/qualify_openspec.py)
- 冻结实验证据（只读不可改）：
  - [docs/evidence/quality-repair/phase1c-micro-eval.json](../docs/evidence/quality-repair/phase1c-micro-eval.json)
  - [docs/evidence/quality-repair/](../docs/evidence/quality-repair/)
- 关键新单测：
  - [tests/test_micro_eval.py](../tests/test_micro_eval.py)
  - [tests/test_discovery_hazards.py](../tests/test_discovery_hazards.py)
  - [tests/test_behavior_compile.py](../tests/test_behavior_compile.py)
  - [tests/test_workflow_diet.py](../tests/test_workflow_diet.py)
  - [tests/test_native_distribution.py](../tests/test_native_distribution.py)
