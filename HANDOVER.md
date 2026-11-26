# ChatGPT Work 研发交接

维护 `YoloJoel/agent-repo-kit` 时，每个新对话从 `main` 的本页接手。这里记录执行进度；[目标架构](docs/target-architecture.md)和[迭代设计](docs/iterations/engineering-evolution.md)记录已批准的范围与退出条件。[现行工具包 Spec](openspec/specs/toolkit/spec.md)与[质量状态](docs/quality-status.md)分别说明当前行为承诺和已取得的资格。

## 接力进度

| 项目 | 当前记录 |
| --- | --- |
| 最近交付 | [PR #62](https://github.com/YoloJoel/agent-repo-kit/pull/62) 已合入 `4b2a3c9`，完成 [I0 基线与评估输入](docs/iterations/i0-evaluation-baseline.md)。 |
| 当前迭代 | **I1 设计审查的六项阻断已修复，待设计者复审。** 仍由 [PR #63](https://github.com/YoloJoel/agent-repo-kit/pull/63) 交付。回复审查意见时从原分支接续，验证范围与结果见 [I1 审查修复](docs/iterations/i1-change-obligations.md#pr-63-设计审查修复)。 |
| 下一步 | 由设计者复审 PR #63。收到合并确认后核对实际合并状态与最新 `main`，再按明确授权从[迭代设计](docs/iterations/engineering-evolution.md)接续 I2。 |
| I1 本地验证 | Linux x86_64、Python 3.12.14、OpenSpec 2.0.0。审查修复覆盖已提交和工作区变更、默认与显式交付、连续 Change 的真实原版、归档兼容及文案轻量路径。全量回归、离线 wheel、原生流程及跳过项见 [本轮验收证据](docs/iterations/i1-change-obligations.md#pr-63-设计审查修复)。 |
| 后续次序 | I1 → I2 → I3 → I4 → I5。I2 和 I3 都依赖 I1；按负责人本次要求，由不同 Work 对话依次执行。I4 汇合两条能力线；I5 单独处理分发与发布资格。 |
| 待接手分支 / PR | [PR #63](https://github.com/YoloJoel/agent-repo-kit/pull/63)，分支 [`work/i1-goal-to-behavior`](https://github.com/YoloJoel/agent-repo-kit/tree/work/i1-goal-to-behavior)。设计审查基于 `05a6c12d13df2b69dc7c21ea191ce0cb428305ad`。本表的 I1 候选进度随 PR 合入生效。 |
| 阻碍与授权 | 原 `schedule` 134 项缺原题包及对应评估环境，保留 `NOT_RUN`。I4 首次独立评估前，由负责人指定独立评估者并确认性能优化、跨组件重构各至少一项未见任务已固定并受控保管。内部模型、私有模块 M 和发布资格按原口径验收。升级 Marketplace pin、Tag 或 Release 另依发布授权。 |

## 在新对话中开始

在 ChatGPT Work 关联本仓库后，可以直接发送这段话：

> 继续维护 YoloJoel/agent-repo-kit。先读取最新 main 的 HANDOVER.md，核对当前迭代、开放 PR 和实际提交。有未完成工作就从已有分支和证据继续，否则执行交接页列出的下一项。按已批准的迭代设计完成本轮验证、更新同一份 HANDOVER.md，并把结果持久化到仓库。我会在新对话启动下一轮。

1. **接手。** 从最新 `main` 读取本页、[贡献规范](AGENTS.md)和本轮设计。若已有本轮分支或 PR，核对其最新提交和该分支的本页，恢复尚未合入的工作。旧会话中的消息或未提交工作区不作为接力依据。
2. **执行。** 保持一个正在交接的迭代。按本轮范围修改、运行验证、记录结果。遇到实际阻碍时，在对应分支保存可恢复的变更，在本页写明阻碍、可独立完成项与恢复条件，并保留可由新对话找到的 PR。
3. **收尾。** 将本页更新与本轮改动放进同一个 PR。交接表写清完成的迭代或子项、工作分支或 PR、可定位证据、运行结果及跳过项、遗留事项和下一动作。标注哪些状态随该 PR 合入生效，避免候选状态被当作主线状态。合入后用 GitHub 的实际 PR 和提交核实，后续对话从 `main` 继续。
4. **处理并发。** 如主线的交接记录或同一迭代的 PR 已变化，先合并最新事实、复核退出条件，再更新本页。详细执行记录放在对应 Change、PR 或证据目录，本页保留恢复所需的结论与定位。

## 验证与适用边界

- 后续迭代统一在本地工作区执行验证。合入依据为本轮实际执行的本地检查，PR 和交接记录注明候选提交、环境、命令、退出码与跳过项。至少按本轮范围执行适用的测试，涉及分发时运行 `python tools/build_native.py --check` 并验证安装路径。需要跨平台或特定宿主证据时，在可用的本地环境补跑，缺失环境记为 `NOT_RUN`。GitHub Actions 已改为手动触发，日常 Work 接力无需触发或等待远端作业。

- 重要代码、Skill、Spec 或实验协议变更沿用修改前、修改中、修改后三阶段校验，每阶段至少三次独立检查。按阶段分别覆盖需求和反例及基线、实现和边界及定向检查、最终差异和独立复验及全量回归。作者负责修复，审查者独立复核；记录角色与隔离范围、被测版本、命令、结果和跳过项。维护 Kit 使用 ChatGPT Work；声称支持某个内网模型或宿主时，需保留该模型或宿主自己的实测。
- 当前可安装入口为 `initialize-repo` 和 `baseline-repo`。专项 `optimize-performance` 及普通 Change 的性能契约继承属于获批设计，实施与验证安排在 I1–I4。[实现架构](docs/architecture.md)与[兼容范围](docs/compatibility.md)记录已交付部分。
- 生成资格仍为 `FAIL_DO_NOT_PROMOTE`，Marketplace 固定在 [`0.4.0-rc.13@ed21df0`](.claude-plugin/marketplace.json)。旧 `schedule` 的 134 事实门槛、内部模型和模块 M 的 R1–R8 对照分别验收。外部 [`schedule` 24 题](docs/evidence/quality-repair/schedule-phase1-flash.json)和[已启封的 `circuitbreaker`](docs/evidence/quality-repair/circuitbreaker-holdout-flash.json)有各自的冻结结果。具体门槛和旧任务映射见[迭代设计末表](docs/iterations/engineering-evolution.md)。
- 需要追溯旧任务卡、模型分工或实验背景时，查阅[旧交接包固定快照](https://github.com/YoloJoel/agent-repo-kit/tree/ef7cce2ef81f8c2953673e2e7fc2b917103587f7/agent-repo-kit-handover)、[历次 ADR](docs/adr/)和[原始证据](docs/evidence/)。当前执行次序以本页为准。
