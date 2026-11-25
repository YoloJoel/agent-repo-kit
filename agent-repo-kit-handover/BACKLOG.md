# 未完成事项清单与执行顺序（Backlog）

本清单严格区分四类真实状态，**严禁将所有问题混标为 `TODO`**：
- `尚未实现`：代码、规则或脚本尚不存在，需新增开发。
- `已实现待验证`：代码或流程已合入 `main`，但尚未完成真实模型/大仓/宿主验证。
- `已验证未达产品质量门槛`：已真实运行过测试或对照实验，结果明确未跨过既定退出门槛。
- `外部条件不足暂无法验收`：依赖外部私有仓源码/数据/依赖或前置门槛封存条件，当前无法直接验收。

---

## 1. 依赖顺序总览

```mermaid
flowchart LR
  BL001["ARK-BL-001: 微基准题目微调与重跑"] --> BL003["ARK-BL-003: schedule 切片 >= 121/134"]
  BL002["ARK-BL-002: challenge 反例硬门禁(可选增强)"] --> BL003
  BL003 --> BL004["ARK-BL-004: schedule 整仓盲测"]
  BL004 --> BL005["ARK-BL-005: 一次性启封 circuitbreaker"]
  BL005 --> BL006["ARK-BL-006: 模块 M R1-R8 人工对照"]
  BL005 --> BL007["ARK-BL-007: 三入口连续变更与 L1/L2"]
  BL005 --> BL008["ARK-BL-008: Claude/Codex/OpenCode 真宿主"]
  BL006 --> BL009["ARK-BL-009: 正式 v0.4.0 发布与 Pin 升级"]
  BL007 --> BL009
  BL008 --> BL009
  BL009 --> BL010["ARK-BL-010: core.py 模块化拆分"]
  BL010 --> BL011["ARK-BL-011: 多语言 decision_hazards"]
```

并行可独立推进项：`ARK-BL-012`（需用户确认后关闭历史 Draft PR）、`ARK-BL-013`（11 条长条款 lint 整理）、`ARK-BL-014`（带 `setuptools` 环境的本地 wheel 校验）。

---

## 2. 总表

| ID | 优先级 | 阶段 | 当前状态 | 简述 | 需用户决策 |
| --- | --- | --- | --- | --- | --- |
| `ARK-BL-001` | P0 | 阶段 1 | `已实现待验证` | 题干修复与外部 `flash` `8/8` 已通过（PR `#51`）；尚待内部 `DeepSeek V4.1 Flash` + `GLM 5.3` 复验 | 否 |
| `ARK-BL-002` | P1 | 阶段 1 | `已合入 main (PR #52)` | `behavior-tasks finish --stage challenge` 前置反例执行硬门禁已完成并合入 `main` | 否 |
| `ARK-BL-003` | P0 | 阶段 1 | `已验证未达产品质量门槛` | PR `#48` 后 `schedule` 切片双副本对照复测（门槛 `>= 121/134`，零硬冲突） | 否 |
| `ARK-BL-004` | P0 | 阶段 1 | `已实现待验证` | `schedule` 整仓生成与 Spec-only 盲读验证 | 否 |
| `ARK-BL-005` | P0 | 阶段 1 | `外部 flash 一次性启封通过（PR #57），内部 DeepSeek/GLM 复验独立` | `fabfuel/circuitbreaker@f7f216c` 外部双 `flash` 24 题一次性盲测已通过（`23/24 PASS`、`24/24 PASS`，0 矛盾）；内部 `DeepSeek V4.1 Flash` + `GLM 5.3` 复验独立保留 | 否（外部已按协议启封并冻结） |
| `ARK-BL-006` | P0 | 阶段 2 | `外部条件不足暂无法验收` | 模块 M `R1–R8` 同范围人工 baseline vs Kit 盲读对照 | **是**（需提供/挂载冻结模块 M 仓与环境） |
| `ARK-BL-007` | P1 | 阶段 2 | `部分完成（外部 flash 已通，待内部大仓复验）` | 外部三入口（`OpenSpec`/`Superpowers`/`Direct`）`flash` 连续两次变更与 4 项负向反例已通过（PR `#55`）；尚待内部 `DeepSeek V4.1 Flash` + `GLM 5.3` 大仓 L1/L2 复验 | 否 |
| `ARK-BL-008` | P1 | 阶段 2 | `部分完成（Claude 与跨 worktree 已通；Codex 额度受限/OpenCode 未装）` | `Claude 2.1.226` 插件与 `SessionStart`、双宿主有限 `Stop` 协议及跨 worktree `PASS`（PR `#56`）；`Codex 0.169.0` 真实模型会话因外部额度受限、`OpenCode` 本机未安装 | 否 |
| `ARK-BL-009` | P1 | 阶段 3 | `尚未实现` | 解除 `FAIL_DO_NOT_PROMOTE`，更新 Marketplace pin 并发布 `v0.4.0` Release/Tag | **是**（发布/改远端 Pin 需批准） |
| `ARK-BL-010` | P2 | 阶段 3 | `已完成 (PR #59)` | 已将 `core.py` 拆分为 `src/agent_repo_kit/runtime/` 9 个领域模块，升级 `build_native.py` 组装单文件 `core.py`/`engine.py`，并完成 1,000 模块大仓性能实测 | 否 |
| `ARK-BL-011` | P2 | 阶段 3 | `尚未实现` | 扩展 C/C++/Java/TS/Go 多语言 `decision_hazards` 结构化扫描 | 否 |
| `ARK-BL-012` | P2 | 收尾 | `已完成` | 已核对祖先提交并关闭 GitHub 上 6 个已合入主干的历史 Draft PR（`#19`, `#21`–`#25`），open PR 清零 | 否 |
| `ARK-BL-013` | P2 | 阶段 3 | `已完成 (PR #54)` | `openspec/specs/toolkit/spec.md` 3 条长条款已完成无损精简并通过 `openspec validate toolkit --strict` 零警告；历史未归档 `openspec/changes/*` 依 `AGENTS.md` 保留 | 否（不弱化承诺前提下） |
| `ARK-BL-014` | P2 | 收尾 | `外部条件不足暂无法验收` | 在具备 `setuptools` 的本地环境执行离线 wheel 安装测试（CI 已覆盖） | 否 |

---

## 3. 逐项详细卡片

### `ARK-BL-001`：微基准题目清晰度修复与内部模型复验
- **唯一任务 ID**：`ARK-BL-001`
- **优先级**：P0
- **当前状态**：`已实现待验证`（题干修复与外部双 `flash` `8/8` 已通过 PR `#51`，尚待内部 `DeepSeek V4.1 Flash` + `GLM 5.3` 复验）
- **问题描述**：PR `#48` 的双 `flash` 微基准冒烟（[phase1c-micro-eval.json](../docs/evidence/quality-repair/phase1c-micro-eval.json)）为 `4/8 entailed`，暴露出 `M1`/`M2` 题干未说明 `fn` 返回值、`M7`/`M8` `outcome_fields` 未注明 `raised_exception` 仅填异常类名字符串。
- **相关源码或文档位置**：[tools/qualify_micro_eval.py](../tools/qualify_micro_eval.py)、[tests/test_micro_eval.py](../tests/test_micro_eval.py)、[micro-eval-v2-flash.json](../docs/evidence/quality-repair/micro-eval-v2-flash.json)、冻结档案 [phase1c-micro-eval.json](../docs/evidence/quality-repair/phase1c-micro-eval.json)（不可修改）。
- **已经完成的工作**：PR `#51` 已完成 `tools/qualify_micro_eval.py` 题干修复与 `tests/test_micro_eval.py` 回归断言，外部双 `flash` 隔离盲测已取得 `8/8 entailed` (`PASS`，`micro-eval-v2-flash.json`)。
- **尚未完成的工作**：使用内部模型 **`DeepSeek V4.1 Flash`（作者）+ `GLM 5.3`（独立 Spec-only 读者与裁定）** 在全新隔离工作区复跑一次微基准（**无需再改 `qualify_micro_eval.py`**）。
- **前置依赖**：无（基于 `main` `bdbae73` 立即启动）。
- **推荐执行方式**：遵循 [QUALITY-REQUIREMENTS.md](QUALITY-REQUIREMENTS.md) 三阶段 × 3 校验流程：先由 `DeepSeek V4.1 Flash` 修改题目与单测并跑通 `--probe-only`，再由隔离 `DeepSeek V4.1 Flash` 作者与隔离 `GLM 5.3` Spec-only 读者完成盲测并输出新报告（不得改写冻结的 `phase1c-micro-eval.json`）。
- **验收标准**：`tools/qualify_micro_eval.py --probe-only` 4 类变异全部检出；`tests/test_micro_eval.py` 全绿；`DeepSeek V4.1 Flash` + `GLM 5.3` 在隔离工作区达到 `8/8 entailed`、`0` 超时、`0` 漏发现。
- **所需独立审查**：`GLM 5.3` 独立审查修改 diff 与 Spec-only 盲读隔离性；确认冻结档案 `phase1c-micro-eval.json` 哈希未变。
- **是否需要用户决策**：否。

---

### `ARK-BL-002`：~~`behavior-tasks finish --stage challenge` 前置反例执行硬门禁~~（已通过 PR `#52` 合入 `main`，勿重做）
- **唯一任务 ID**：`ARK-BL-002`
- **优先级**：P1
- **当前状态**：`已合入 main`（PR `#52` 已完成实现与单元测试，严禁重复实现）
- **问题描述**：已完成：`core.py`（`verified_challenge_counterexamples`、`generation_stage_evidence`、`generation_attempt`）现要求当能力存在已映射可执行 `counterexample_case` 时，必须先对当前策略、源码与测试文件跑通冻结的 `baseline verify --counterexamples`（全部 `PASS`）才允许 `finish --stage challenge`。
- **相关源码或文档位置**：[src/agent_repo_kit/core.py](../src/agent_repo_kit/core.py)、[tests/test_behavior_tasks.py](../tests/test_behavior_tasks.py)、[openspec/specs/toolkit/spec.md](../openspec/specs/toolkit/spec.md)。
- **已经完成的工作**：`verified_challenge_counterexamples` 硬门禁、跨能力隔离（编辑无关能力不失效）与测试文件/源码变更重开机制、7 项等价回归场景单测及规格更新已合入 `main`。
- **尚未完成的工作**：无（随 `ARK-BL-003` 在 `schedule` 真实运行中自然覆盖）。
- **前置依赖**：无（建议与 `ARK-BL-001` 完成后、`ARK-BL-003` 之前决定是否一起合入）。
- **推荐执行方式**：`DeepSeek V4.1 Flash` 实现最小标准库校验与正反单测，`GLM 5.3` 审查边界（确保无 `checks` 的空/纯文档仓不被误拦）。
- **验收标准**：可执行仓跳过反例实跑时 `finish --stage challenge` 明确拒绝并给出修复命令；实跑且未通过时拒绝；无配置 `checks` 时不误拦；400+ 全量单测及 `build_native.py --check` 通过。
- **所需独立审查**：`GLM 5.3` 架构/边界审查 + 反例子代理构造误拦反例。
- **是否需要用户决策**：否。

---

### `ARK-BL-003`：阶段 1 门禁 2 — `schedule` 切片双副本对照复测（`>= 121/134`）
- **唯一任务 ID**：`ARK-BL-003`
- **优先级**：P0
- **当前状态**：`已验证未达产品质量门槛`
- **问题描述**：历史两次 `schedule` 切片实验（`rc.13` `94/134`、`81/134`；PR `#44` 后 `78/134`、`79/134`）均未达 `121/134` 门槛。PR `#46`–`#48` 已合入 `decision_hazards`、`challenge-packet`、`behavior-compile` 与 178 行工作流瘦身，急需在同范围 `schedule` 切片上验证是否跨越门槛。
- **相关源码或文档位置**：[docs/iterations/generation-efficiency-roadmap.md](../docs/iterations/generation-efficiency-roadmap.md)、[docs/evaluation.md](../docs/evaluation.md)、[src/agent_repo_kit/assets/quality_trial.py](../src/agent_repo_kit/assets/quality_trial.py)。
- **已经完成的工作**：阶段 1 全部工程工具与工作流瘦身（PR `#46`–`#53`）已合入 `main`；历史 `schedule` 两次 134 题切片实验基线已冻结；PR `#52` 后在公开 24 题可执行探针上完成外部双 `flash` 全仓盲测（双副本均 `23/24 entailed`、`24/24` 行为语义一致，见 [schedule-phase1-flash.json](../docs/evidence/quality-repair/schedule-phase1-flash.json)）。
- **尚未完成的工作**：使用 `DeepSeek V4.1 Flash`（作者，两份独立隔离工作区副本、固定 30 分钟预算）在 `schedule` 切片执行生成；由隔离上下文的 `GLM 5.3` 执行独立 Spec-only 回读预测与裁定；运行 `quality_trial.py` 校验成对记录、四桶归因与成本统计。
- **前置依赖**：`ARK-BL-001`（建议先确认微基准 `8/8`）。
- **推荐执行方式**：严格隔离作者工作区与裁定上下文；严禁根据待测题库微调提示词；保存原始日志、SHA-256、wall time 与模型标识。
- **验收标准**：双副本均稳定 **`>= 121/134`**、零硬冲突（`contradicted` 对关键条款为 0）、反例无大面积 `NOT_RUN`、`quality_trial.py` 记账校验 `PASS`。
- **所需独立审查**：`GLM 5.3` 隔离上下文独立裁定 + 子代理核查实验账本与文件哈希。
- **是否需要用户决策**：否（若连续两轮仍不达 `121/134`，需分析四桶归因再做一轮针对性修复，不降门槛）。

---

### `ARK-BL-004`：阶段 1 门禁 3 — `schedule` 整仓生成与盲读验证
- **唯一任务 ID**：`ARK-BL-004`
- **优先级**：P0
- **当前状态**：`已实现待验证`
- **问题描述**：验证阶段 1 重构后的生成流水线在 `schedule` 完整仓库范围内（而不仅是单一切片）也能保持低上下文开销、L1/L2 分层可用与高规格自足率。
- **相关源码或文档位置**：[docs/iterations/generation-efficiency-roadmap.md](../docs/iterations/generation-efficiency-roadmap.md)。
- **已经完成的工作**：分能力 `behavior-tasks`、`behavior-compile`、`challenge-packet` 与 `baseline-repo` 主路径已合入 `main`；PR `#52` 后在 `dbader/schedule@82a43db` 全仓完成外部双 `flash` 24 题盲测（`23/24 entailed`，`24/24` 行为语义命中，见 [schedule-phase1-flash.json](../docs/evidence/quality-repair/schedule-phase1-flash.json)）。
- **尚未完成的工作**：在 `schedule` 整仓副本执行接入与完整 Baseline/Spec 生成，并由隔离 `GLM 5.3` 读者做整仓抽样/全量盲读与本地 `ark check` 校验。
- **前置依赖**：`ARK-BL-003` 通过。
- **推荐执行方式**：`DeepSeek V4.1 Flash` 执行整仓接入与 Baseline；`GLM 5.3` 独立盲读与跨能力冲突检查。
- **验收标准**：整仓 `coverage-status`、`behavior-status`、`audit-status`、`readback` 全通，无未解释遗漏或硬冲突。
- **所需独立审查**：`GLM 5.3` 独立整仓盲读与交叉审计。
- **是否需要用户决策**：否。

---

### `ARK-BL-005`：阶段 1 门禁 4 — 一次性启封并盲测留出仓 `circuitbreaker`
- **唯一任务 ID**：`ARK-BL-005`
- **优先级**：P0
- **当前状态**：`外部 flash 一次性启封通过（PR #57），内部 DeepSeek/GLM 复验独立`
- **问题描述**：`circuitbreaker` 是预先封存的留出测试仓，防止针对 `schedule` 过拟合。只有在达到前置条件后才允许**一次性启封**。
- **相关源码或文档位置**：[docs/iterations/bounded-generation-pilot-rc12.md](../docs/iterations/bounded-generation-pilot-rc12.md)、[docs/iterations/weak-review-flow-rc13.md](../docs/iterations/weak-review-flow-rc13.md)、[docs/quality-status.md](../docs/quality-status.md)、[circuitbreaker-holdout-flash.json](../docs/evidence/quality-repair/circuitbreaker-holdout-flash.json)。
- **已经完成的工作**：留出仓隔离原则与退出门禁已冻结；PR `#57` 在 `fabfuel/circuitbreaker@f7f216c` 完成外部双 `flash` 一次性启封 24 题盲测，两份副本分别取得 `23/24 PASS` 与 `24/24 PASS`（零行为/重入矛盾、上游源码/测试 100% 未改）。
- **尚未完成的工作**：若内部线需要独立模型复验，由 `DeepSeek V4.1 Flash` + `GLM 5.3` 按独立流程复跑并由 `quality_trial.py` 核算。
- **前置依赖**：`ARK-BL-003` 与 `ARK-BL-004` 均已通过。
- **推荐执行方式**：只跑一次真实盲测，严禁提前读题或基于结果反复调优留出仓。
- **验收标准**：`circuitbreaker` 盲测达到预设最低 entailed 比例与零硬冲突门槛，账本完整不可篡改。
- **所需独立审查**：`GLM 5.3` 独立盲读与隔离审计；另一子代理核对首次生成与未污染证据链。
- **是否需要用户决策**：否（达标后按既定协议直接启封；若未达标，需停止并向用户汇报）。

---

### `ARK-BL-006`：阶段 2 — 模块 M（`R1–R8`）同范围人工 baseline 对照盲测
- **唯一任务 ID**：`ARK-BL-006`
- **优先级**：P0
- **当前状态**：`外部条件不足暂无法验收`
- **问题描述**：需要用真实私有大仓（模块 M `R1–R8`）验证工具包生成的 Spec 与人工 baseline 在同范围、盲读者、相同独立问题集下的质量差距。当前开源工具仓不包含模块 M 冻结源码与私有依赖。
- **相关源码或文档位置**：[docs/evaluation.md](../docs/evaluation.md#L28-L31)、[docs/iterations/quality-repair-results.md](../docs/iterations/quality-repair-results.md#L91-L96)。
- **已经完成的工作**：`quality_trial.py` 成对评测校验器、人工/Kit 同题对照协议与分维度统计格式已合入 `main`。
- **尚未完成的工作**：获取隔离冻结的模块 M 源码、人工 baseline、独立问题集与运行依赖；用 `DeepSeek V4.1 Flash` 生成 Kit 候选；由不看作者标签的 `GLM 5.3` 读者回答同一组独立问题并由 `quality_trial.py` 核算。
- **前置依赖**：`ARK-BL-005`（阶段 1 全部门禁通过）+ 用户提供模块 M 冻结测试环境。
- **推荐执行方式**：完全隔离作者与读者视图，分别输出事实错误、遗漏、不可推导、矛盾、外部待验与时间成本。
- **验收标准**：模块 M 达到可接受对标结论且满足 `quality_trial.py` 门禁。
- **所需独立审查**：`GLM 5.3` 盲读评审 + 独立数据核验子代理。
- **是否需要用户决策**：**是**（需用户提供/挂载本地隔离的模块 M 源码、人工 baseline 与运行环境）。

---

### `ARK-BL-007`：阶段 2 — 三类入口连续两次业务变更与大仓 L1/L2 低摩擦验证
- **唯一任务 ID**：`ARK-BL-007`
- **优先级**：P1
- **当前状态**：`部分完成（外部 flash 已通，待内部大仓复验）`
- **问题描述**：验证大仓初始化 L1 薄导航 + 核心模块 L2 深度基线后，分别通过 OpenSpec、Superpowers（普通文档/计划）和直接对话连续执行两次相关业务变更时，误拦率、提示成本、原始锚点保持与回归/目标测试分离效果。
- **相关源码或文档位置**：[docs/acceptance.md](../docs/acceptance.md)、[docs/iterations/generation-efficiency-roadmap.md](../docs/iterations/generation-efficiency-roadmap.md)、[tools/qualify_openspec.py](../tools/qualify_openspec.py)、[phase2-three-entry-evolution.json](../docs/evidence/quality-repair/phase2-three-entry-evolution.json)。
- **已经完成的工作**：CLI 级别 OpenSpec 两次变更脚手架检查（`qualify_openspec.py`）已在 CI 跑通；PR `#55` 在 `examples/config-relay` 隔离副本上由三个独立 `flash` 会话跑通 `OpenSpec`、`Superpowers` 与 `Direct` 连续两次相关变更及 4 项负向反例对照（均 `PASS`、`0` 误拦、零 `ark.json`/`deliver-change`）。
- **尚未完成的工作**：在真实多模块大仓中由内部 `DeepSeek V4.1 Flash` + `GLM 5.3` 复验三种入口 × 连续两次变更。
- **前置依赖**：`ARK-BL-005`。
- **推荐执行方式**：准备 3 个隔离业务仓副本，分别用 3 种入口完成变更 1 + 归档 + 变更 2，`GLM 5.3` 审查两次变更间的知识继承与回归证据。
- **验收标准**：三种入口均无需 `deliver-change` 或手写 `ark.json`，均能继承变更 1 的事实与 ADR，误拦率与提醒成本可控。
- **所需独立审查**：`GLM 5.3` 独立复核 3 组变更产物与审计日志。
- **是否需要用户决策**：否。

---

### `ARK-BL-008`：阶段 2 — Claude Code / Codex / OpenCode 真实宿主与 Hook 实测
- **唯一任务 ID**：`ARK-BL-008`
- **优先级**：P1
- **当前状态**：`部分完成（Claude 与跨 worktree 已通；Codex 额度受限/OpenCode 未装）`
- **问题描述**：目前 CI 仅验证了 Claude Code `2.1.322` 插件安装与 `--init-only`、Codex CLI Skills 安装、以及仓内 stdin/stdout Hook 协议单测；尚未验证三类宿主在真实多轮模型对话中的 Skill 自动发现、Hook 实际加载/信任、有限 Stop（防死循环）及跨会话/跨 worktree 接续。
- **相关源码或文档位置**：[docs/compatibility.md](../docs/compatibility.md)、[src/agent_repo_kit/core.py](../src/agent_repo_kit/core.py)（`hook_session` / `hook_stop` / `context`）、[phase2-live-hosts.json](../docs/evidence/quality-repair/phase2-live-hosts.json)。
- **已经完成的工作**：PR `#56` 完成 `Claude Code 2.1.226` 插件校验/真实发现/`SessionStart`、`.claude/settings.json` 与 `.codex/hooks.json` 有限 `Stop` 子进程协议、`npx skills@1.8.1` Codex 安装与跨 worktree/跨会话接续实测，并按实测更新 `docs/compatibility.md`（`Codex 0.169.0` 真实模型会话记录为 `BLOCKED_EXTERNAL_QUOTA`，`OpenCode` 记录为 `NOT_INSTALLED_LOCALLY`）。
- **尚未完成的工作**：待外部 Codex 额度恢复后补测一次带 `--enable hooks` 的真实 `codex exec` 模型会话，并在具备 `OpenCode` 的环境补测 Skill 发现。
- **前置依赖**：`ARK-BL-005`（或可与 `ARK-BL-007` 同步在阶段 2 执行）。
- **推荐执行方式**：逐个宿主建立隔离测试目录，保留原始会话日志与 `ark hook` 触发记录；未实测的宿主特性保持保守标注。
- **验收标准**：至少完成 Claude Code 完整真实会话实测；Codex 与 OpenCode 按实际环境完成可测项并诚实定稿支持矩阵，确认零 Stop 死循环。
- **所需独立审查**：`GLM 5.3` 核对 `docs/compatibility.md` 声明与原始宿主运行日志是否一一对应（无夸大支持声明）。
- **是否需要用户决策**：否（若本地未安装 Codex/OpenCode，需诚实标注环境受限而非假称 PASS）。

---

### `ARK-BL-009`：阶段 3 — 正式 `v0.4.0` 发布与 Claude Marketplace Pin 升级
- **唯一任务 ID**：`ARK-BL-009`
- **优先级**：P1
- **当前状态**：`尚未实现`
- **问题描述**：当前版本锁定在 `0.4.0-rc.13`（`ed21df0`），无正式 Release/Tag。需在阶段 1–2 全部退出门槛通过后正式发布 `v0.4.0`。
- **相关源码或文档位置**：`pyproject.toml`、`src/agent_repo_kit/core.py`（`VERSION`）、`.claude-plugin/plugin.json`、`.claude-plugin/marketplace.json`、`skills/initialize-repo/scripts/resources.json`、`CHANGELOG.md`。
- **已经完成的工作**：CI `.github/workflows/verify.yml` 第 75 行与 `test_package_runtime_and_plugin_versions_match` 已自动化守护五处版本号及提交钉一致性。
- **尚未完成的工作**：同步提升五处版本号至 `0.4.0`、更新 `marketplace.json` 固定提交 `sha`、运行 `tools/build_native.py`、更新 `CHANGELOG.md` 与 `docs/quality-status.md`、打 `v0.4.0` Tag 并创建 GitHub Release、验证原生更新升级路径。
- **前置依赖**：`ARK-BL-005`、`ARK-BL-006`、`ARK-BL-007`、`ARK-BL-008` 全部通过。
- **推荐执行方式**：先准备发布分支并在 CI 验证除远端 `sha` 外的全部测试，获用户明确批准后合入 `main`、更新 Marketplace 固定提交并打 Tag。
- **验收标准**：8/8 CI 绿灯、`claude plugin update` 与 `npx skills` 安装升级实测通过、版本与哈希全链路一致。
- **所需独立审查**：`GLM 5.3` 核查发布清单、版本一致性和文档诚实边界。
- **是否需要用户决策**：**是**（正式解除 `FAIL_DO_NOT_PROMOTE`、修改远端发布钉与打正式 Tag 必须经用户批准）。

---

### `ARK-BL-010`：~~阶段 3 — `core.py` 按领域模块化拆分与大仓性能验证~~（已完成 `PR #59`）
- **唯一任务 ID**：`ARK-BL-010`
- **优先级**：P2
- **当前状态**：`已完成 (PR #59)`
- **问题描述**：`src/agent_repo_kit/core.py` 已增长至 7,226 行单文件，维护成本持续上升；同时 ADR-0004/0005 要求业务仓 vendored 入口 `hack/ai/ark.py` 与 `skills/initialize-repo/scripts/engine.py` 保持零外部依赖单文件分发。
- **相关源码或文档位置**：[src/agent_repo_kit/runtime/](../src/agent_repo_kit/runtime/)、[src/agent_repo_kit/core.py](../src/agent_repo_kit/core.py)、[tools/build_native.py](../tools/build_native.py)、[phase3-large-repo-perf.json](../docs/evidence/quality-repair/phase3-large-repo-perf.json)。
- **已经完成的工作**：`core.py` 已无损拆分为 `01_foundation.py`–`09_cli_and_hooks.py` 9 个领域模块；`tools/build_native.py` 已升级为自动组装 `core.py` 与 `engine.py` 并检测双端漂移（`test_runtime_modules_parse_cleanly_and_detect_core_and_engine_drift`）；1,000 模块合成大仓实测全命令均在 1 秒内完成。
- **尚未完成的工作**：无。
- **前置依赖**：建议在 `ARK-BL-009`（`v0.4.0` 发布）之后进行，避免在生成质量达标前引入大重构风险。
- **推荐执行方式**：保持 CLI 与 JSON 输出契约 100% 向后兼容；每拆分一个模块即运行全量 400+ 单测与 `build_native.py --check`。
- **验收标准**：全部单测、CI 跨平台矩阵、wheel 安装与 `build_native.py --check` 通过；消费仓单文件 `hack/ai/ark.py` 无需 pip 即可运行；大仓增量检查耗时可控。
- **所需独立审查**：`GLM 5.3` 架构解耦审查 + 回归对抗审查。
- **是否需要用户决策**：否。

---

### `ARK-BL-011`：~~阶段 3 — 多语言结构化 `decision_hazards` 发现线索扩展~~（已完成 `PR #60`）
- **唯一任务 ID**：`ARK-BL-011`
- **优先级**：P2
- **当前状态**：`已完成 (PR #60)`
- **问题描述**：`decision_hazards_for_source`（PR `#46`）目前仅基于 Python `ast` 提取 `state-mutation`、`callback-or-reentrancy`、`exception-side-effect`、`default-sentinel`，C/C++/Java/TS/Go 尚无同类结构化线索。
- **相关源码或文档位置**：[src/agent_repo_kit/runtime/05_discovery_and_readback.py](../src/agent_repo_kit/runtime/05_discovery_and_readback.py)（`decision_hazards_for_source`）、[tests/test_discovery_hazards.py](../tests/test_discovery_hazards.py)。
- **已经完成的工作**：PR `#60` 在保持 Python 3.11+ 标准库零依赖与 Python AST 行为不变的前提下，为 C/C++、Java、TypeScript/JavaScript、Go 扩展注释/字符串掩码后的结构化词法 `decision_hazards` 提取，并在 [tests/test_discovery_hazards.py](../tests/test_discovery_hazards.py) 补齐真实 `examples/control-hub` C 源码、C++、Java、TS/JS、Go 与不支持语言的正反单测。
- **尚未完成的工作**：无。
- **前置依赖**：`ARK-BL-010`（建议在 `core.py` 模块化后实施）。
- **推荐执行方式**：先覆盖真实业务仓高频语言（如 C/C++、Java），不虚构跨语言完整语义图。
- **验收标准**：新增语言正反用例通过，未知语言仍诚实标记限制，原有 Python 行为零回归。
- **所需独立审查**：`GLM 5.3` 审查误报率与边界诚实性。
- **是否需要用户决策**：否。

---

### `ARK-BL-012`：~~清理 GitHub 上 6 个已合入主干的历史 Draft PR（`#19`, `#21`–`#25`）~~（已完成）
- **唯一任务 ID**：`ARK-BL-012`
- **优先级**：P2
- **当前状态**：`已完成`（6 个已通过 `#26` `ac7179f` 合入的过期 Draft PR 已全部关闭，open PR 清零）
- **问题描述**：GitHub 上仍有 6 个 2026-11-19 / 11-20 创建的历史 Draft PR（`#19`, `#21`, `#22`, `#23`, `#24`, `#25`）。经 `git merge-base --is-ancestor` 验证，这 6 个分支均已通过 PR `#26`（`ac7179f`）合入 `main`，留在列表容易误导后续 Agent 以为有未合入功能。
- **相关源码或文档位置**：GitHub PR `#19`, `#21`, `#22`, `#23`, `#24`, `#25`。
- **已经完成的工作**：已完成远端分支祖先校验，确认 6 个分支 100% 为 `origin/main` 祖先。
- **尚未完成的工作**：向用户确认后，在 GitHub 关闭这 6 个 superseded Draft PR 并备注已通过 PR `#26` 合入 `main`。
- **前置依赖**：无。
- **推荐执行方式**：用 `gh pr close <num> --comment "Superseded / already merged into main via #26 (ac7179f)."`。
- **验收标准**：`gh pr list --state open` 不再残留过期历史 PR。
- **所需独立审查**：无（纯 GitHub 状态核对）。
- **是否需要用户决策**：**是**（关闭历史 PR 属于远端状态变更，建议先征得用户同意）。

---

### `ARK-BL-013`：~~整理 `spec.md` 长条款 `strict` lint 警告~~（`toolkit/spec.md` 已通过 PR `#54` 零警告）
- **唯一任务 ID**：`ARK-BL-013`
- **优先级**：P2
- **当前状态**：`已完成 (PR #54)`（`openspec/specs/toolkit/spec.md` `openspec validate toolkit --strict` 已零警告通过；历史 `openspec/changes/*` 依 `AGENTS.md` 原样保留）
- **问题描述**：`openspec/specs/toolkit/spec.md` 原有 3 条 >500 字符 Requirement 前导说明在 `openspec validate toolkit --strict` 下报长条款警告；另有历史未归档 `openspec/changes/` 目录。
- **相关源码或文档位置**：[openspec/specs/toolkit/spec.md](../openspec/specs/toolkit/spec.md)、[openspec/changes/](../openspec/changes/)。
- **已经完成的工作**：PR `#54` 在不丢失任何规范承诺与 Scenario 的前提下精简该 3 条前导说明，已通过 `openspec validate toolkit --strict --json`（`"valid": true`, `"issues": []`）；历史 `openspec/changes/*` 按 `AGENTS.md` 原样保留。
- **尚未完成的工作**：无（若未来需要统一归档历史 `openspec/changes/*` 须单独开题并征得确认）。
- **前置依赖**：建议在阶段 2 或阶段 3 收尾时一并处理。
- **推荐执行方式**：`DeepSeek V4.1 Flash` 做纯结构性拆句，`GLM 5.3` 逐条对比拆句前后语义 100% 等价。
- **验收标准**：`openspec validate --strict` 警告清零且全量测试与行为承诺零丢失。
- **所需独立审查**：`GLM 5.3` 逐条语义等价性审查。
- **是否需要用户决策**：否。

---

### `ARK-BL-014`：具备 `setuptools` 环境的本地离线 wheel 安装验证
- **唯一任务 ID**：`ARK-BL-014`
- **优先级**：P2
- **当前状态**：`外部条件不足暂无法验收`
- **问题描述**：当前开发机 Homebrew Python 3.15 环境未预装 `setuptools`，离线 `python3 -m pip install --no-build-isolation --no-deps .` 无法本地执行（GitHub Actions 6 组 OS×Python 矩阵每次 PR 均已实际跑通 `pip install .` + 401 tests）。
- **相关源码或文档位置**：`pyproject.toml`、`AGENTS.md`。
- **已经完成的工作**：CI `workflows` 6 组环境持续验证安装与消费端行为。
- **尚未完成的工作**：在本地具备 `setuptools` 的虚拟环境或 Python 3.11/3.12 环境验证一次本地 wheel 构建与 `ark --version` / `unittest`。
- **前置依赖**：本地提供包含 `setuptools` 的 Python 3.11+ 环境。
- **推荐执行方式**：`python3 -m pip install --no-build-isolation --no-deps .` + `python3 -m unittest discover -s tests -v`。
- **验收标准**：本地 wheel 安装及全量测试通过。
- **所需独立审查**：检查执行日志与环境说明。
- **是否需要用户决策**：否。
