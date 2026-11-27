# ChatGPT Work 研发交接

维护 `YoloJoel/agent-repo-kit` 时，每个新对话从 `main` 的本页接手。这里记录执行进度；[目标架构](docs/target-architecture.md)和[迭代设计](docs/iterations/engineering-evolution.md)记录已批准的范围与退出条件。[现行工具包 Spec](openspec/specs/toolkit/spec.md)与[质量状态](docs/quality-status.md)分别说明当前行为承诺和已取得的资格。

## 接力进度

**消费仓能力索引（本地候选，2026-11-27）。** 从 `main@1e2c4a2` 复原设计提交 `e6ebb2f`。在 `work/consumer-capability-index` 实现了只读 `ark baseline capability-index` 和单宿主显式 `--write`。新增承诺由 OpenSpec 原生同步到当前 `toolkit` Spec，可沿[设计与验收矩阵](openspec/changes/archive/2026-11-27-add-consumer-capability-index/design.md)及[任务](openspec/changes/archive/2026-11-27-add-consumer-capability-index/tasks.md)复核。

使用 Linux x86_64、Python 3.12.14 和 OpenSpec 2.0.0，逐项通过[安装后消费仓测试](tests/test_capability_index.py)。空知识聚合与结构 PASS 无业务执行。A 独有输入变化时，B 的观察与范围结论保留，整次运行输入另报。两轮原生 Change 验证了下游顺序回归、旧报告拒绝、新运行和旧档保留。两个无缓存 worktree 从同一提交重建得到逐字相同的索引。复验运行 `PYTHONPATH=src python3 -m unittest discover -s tests -v`、`python3 tools/build_native.py --check` 与 `openspec validate toolkit --type spec --strict --no-interactive`，并确保 OpenSpec 2.0.0 在 PATH 中以执行连续 Change 用例。候选 Git bundle 和实际执行报告随交接提供。

Astra 对原候选 `67183749cb08d41c205fe539b8a9f7ac44ff3206` 的复审为 `REQUEST_CHANGES`。本地修订通过同一原生参数解析保护检查读取的 Markdown，包括选项值、相对路径和别名。最新运行缺绑定时保留其身份，阻止把旧观察用作当前 PASS。完整判定同时检查各现行需求与已接受的下游用例。AGENTS 从初始化起链接实有宿主，尚无宿主时显示只读命令。新增回归及复现结果随新候选交付，等待 Astra 对精确新提交复审。

Astra 对修订候选 `2321c089a60a45c2f6211d5720f6eb616861fde8` 确认前四项修复，并要求修复两处证据退路。本轮索引通过匹配的 Git 归档记录重建可核查的验收义务与链接。当前归档证据不完整时标出受影响能力，并保留已写入的宿主字节。活动交付按运行 ID 核对原始结果与 Change 内记录，缺一侧时保留较新尝试及待核验状态。归档名须有运行或时间边界佐证，未能归属的新记录继续待核验。确证的当前命令失败继续显示。完整验证使用 `ARK_I2_NATIVE_OPENSPEC="$(command -v openspec)"` 指向同一 OpenSpec 2.0.0，避免模拟归档夹具的既有 `spec-repeated-purpose` 差异。新候选与验收报告一并交 Astra 独立复审。

| 项目 | 当前记录 |
| --- | --- |
| 最近交付 | [PR #64](https://github.com/YoloJoel/agent-repo-kit/pull/64) 的独立设计复审批准 `1332a8d6590eb5ed8b8bda5d321c50bc03d241e9`。负责人合入 `32a2f791dde9a315d22b5f3d2e982a76307b480e`，本轮已向 GitHub 核验批准头、合并提交及主线。[I2 验收](docs/iterations/i2-performance-evidence.md#pr-64-首次同步的文件基线)在主线保留。 |
| 当前迭代 | [PR #65](https://github.com/YoloJoel/agent-repo-kit/pull/65) 已在 `main@1e2c4a2` 合入。消费仓能力索引是独立兼容性 Change，本地候选待独立复审。 |
| I3 验收 | 已发 main 的旧档依据历史指纹实际读取的输入复算，按版本化 Git 属性恢复检出字节。旧读取会跳过的文件无需物化，显式指纹输入仍须验证。12 个检出对照和前轮 27 个历史回放符合预期，469 项本地测试通过，I3 安装入口完成 169 次运行。[本轮验收](docs/iterations/i3-cross-component-continuity.md#pr-65-旧档检出字节与指纹输入)记录实际旧安装对照及回归证据。 |
| 下一步 | 从本地候选的 Git bundle 恢复精确提交，由 Astra 独立复验 A–E 及保护边界，再由负责人决定后续动作。 |
| 后续次序 | I1 → I2 → I3 → I4 → I5。I2 和 I3 都依赖 I1，按负责人要求由不同 Work 对话依次执行。I4 汇合两条能力线，I5 单独处理分发与发布资格。 |
| 阻碍与授权 | 原 `schedule` 134 项缺原题包及对应评估环境，保留 `NOT_RUN`。I4 首次独立评估前，由负责人指定独立评估者并确认性能优化、跨组件重构各至少一项未见任务已固定并受控保管。内部模型、私有模块 M 和发布资格按原口径验收。升级 Marketplace pin、Tag 或 Release 另依发布授权。 |
| I3 已知限制 | 并行分支各自封存同一验收序号时，合流后会拒绝该顺序，需独立核对并协调。设计复审提及的两项过渡版异常诊断留待单列复核，本轮保留 `ef7b8e9` 合法接续。 |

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
- 已发布快照的入口为 `initialize-repo` 和 `baseline-repo`。主线已合入 I2 的 `optimize-performance` 及普通 Change 性能契约实测。原生宿主、迁移和发布资格分别在后续授权范围验收。[实现架构](docs/architecture.md)与[兼容范围](docs/compatibility.md)记录已交付部分。
- 生成资格仍为 `FAIL_DO_NOT_PROMOTE`，Marketplace 固定在 [`0.4.0-rc.13@ed21df0`](.claude-plugin/marketplace.json)。旧 `schedule` 的 134 事实门槛、内部模型和模块 M 的 R1–R8 对照分别验收。外部 [`schedule` 24 题](docs/evidence/quality-repair/schedule-phase1-flash.json)和[已启封的 `circuitbreaker`](docs/evidence/quality-repair/circuitbreaker-holdout-flash.json)有各自的冻结结果。具体门槛和旧任务映射见[迭代设计末表](docs/iterations/engineering-evolution.md)。
- 需要追溯旧任务卡、模型分工或实验背景时，查阅[旧交接包固定快照](https://github.com/YoloJoel/agent-repo-kit/tree/ef7cce2ef81f8c2953673e2e7fc2b917103587f7/agent-repo-kit-handover)、[历次 ADR](docs/adr/)和[原始证据](docs/evidence/)。当前执行次序以本页为准。
