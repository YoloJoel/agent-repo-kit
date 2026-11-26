# I3 跨组件重构与连续 Change 验收

在 `main@32a2f791dde9a315d22b5f3d2e982a76307b480e` 开工。已核对 I2 [PR #64](https://github.com/YoloJoel/agent-repo-kit/pull/64) 由负责人合入，原设计者批准 `1332a8d6590eb5ed8b8bda5d321c50bc03d241e9`。本轮按[已批准的迭代设计 I3](engineering-evolution.md)和[公开冻结 DEV-REFACTOR-01](../evidence/engineering-evolution/i0-development.json)执行。冻结来源与开工版本的原夹具字节一致。

## 从输出定位责任

从 `Transport.sent` 原样记录消息主题、设备、序列、epoch 和顺序，再沿 `Transport.publish` 追至 `Relay.accept`。配置读取器负责限制值，`SequenceState` 接管水位、容量和配置 epoch。Relay 继续解析输入并只转发已接纳的消息。无效输入不改变状态。离线事件仍推进水位，重新连接不补发已接纳事件。接受的配置变更才推进 epoch。Change 2 的批量入口逐项调用同一入口，保留已接受前缀，传播该项错误，留出未处理后缀。

第一项原生 Change 冻结 R01–R03 及输入，抽取所有权后将模拟外部条款 `PARTNER-RELAY-01` 接纳进项目映射。已选工况为 `pending=2`、一个预热组、五秒以内八个实测组。每组固定三个输入，选用当前可用的标量或批量入口，记录入口至本地传输返回的耗时与产出。绝对 p99 上限为 50 ms/组，顺序、去重与 epoch 为独立保护断言。本地处理当作外部承诺的可重复替代观测，外部服务端事实仍待验证。回退为恢复标量入口并回测相同条款。

第二项从第一项归档提交的干净 worktree 进入。初始 OpenSpec Feature Proposal 只给批量语义，发现阶段还没有 Design 或行为计划。公开 CLI 展示归档来源、继承的消费者 IDs 和已登记的性能条款。按 CLI 返回的归档路径读取继承用例并加入批量用例后，普通 `check` 走相同验证链，并实测批量路径。

## 验收矩阵

| 项目 | 已执行的对照 |
| --- | --- |
| R01–R03 | 原版和两项 Change 均核对 ingress、容量、离线去重、配置结果、按序事件及 epoch。 |
| R04–R05 | 标量和批量共享水位。同一批次在首个无效项抛出原异常，保留此前接受事件和去重状态，后续项可重新提交。 |
| R06 | 候选故意传旧 epoch。上游检查仍通过，R02 下游断言失败。恢复后通过。 |
| R07 | 只运行 ingress 时待证。将第一项的真实报告交给第二项验证时，同一次运行身份校验拒绝旧值，结果待证。 |
| R08 | 从第二项计划移除 R02 或改写第一项归档计划时失败。在交付通过后、关闭前改写归档，关闭也失败。恢复后两项原生归档都保留，第三项发现 R01–R05。独立文案通过且执行零项检查。 |
| 性能及限时例外 | 第一项报告例外限于另一 Change。第二项报告范围内生效和已到期两条决策。连带改动 `settings.py` 时两条都超范围。范围内注入超时采集对照，全部业务检查通过且测得绝对门槛违约，原门槛判定仍失败。 |

通过行为计划的可选 `continuity` 路径与 `consumers` 记录持久承诺。以后对相关运行路径的 Change 使用归档中已版本化的观察 ID 和新一次实际执行。新目标可在归档后成为保持义务。缺可信历史的可见声明报告待证。性能例外在已登记协议引用的 Accepted ADR 中描述 Change、指标、路径、UTC 到期和恢复动作，报告授权适用性并保存实际阈值和保护断言的结论。

## 复现与分阶段检查

```sh
PYTHONPATH=examples/config-relay python -m unittest discover -s examples/config-relay/tests -v
python tools/qualify_refactor_continuity.py --openspec /path/to/openspec --output /tmp/i3-refactor.json
python tools/fixtures/i3-continuity/recompute.py /tmp/i3-refactor.json
```

使用本地 OpenSpec 2.0.0。资格脚本启动已安装的 vendored CLI，临时消费者只有本地 Git 历史，原生 OpenSpec 同步与归档各执行两次。独立复算逐项核对摘要、运行身份、消费者真值和性能判定，无需导入 Kit。可复算的作者记录保存于 [I3 冻结运行](../evidence/engineering-evolution/i3-refactor-continuity.json)。

| 阶段 | 作者本地检查 |
| --- | --- |
| 修改前 | 核对 #64 合并、批准头和主线。比对公开冻结源的夹具字节。原夹具六项通过。核对 Kit 生成物并复算仓内 I2 原始证据。 |
| 修改中 | 在原代码上冻结并执行下游 R01–R03。正向走完两个原生 Change 和干净 worktree 接续。单独执行旧 epoch、旧运行结果、丢失观察及归档改写负控。新增范围对照验证排除子路径和默认仓库范围。严格校验并原生归档 Toolkit I3 增量。 |
| 修改后 | 最终内核通过 `unittest discover` 发现的全量 462 项。四组独立运行分别通过 146、103、194 和 19 项，最后一组单独运行 I2 性能检查。公开夹具 11 项、两次原生 Change 和关闭时改写归档对照通过。独立脚本复算 DEV-REFACTOR-01 八项及 12 次性能测量，新采样的 I2 14 项与保留记录判定一致。离线 wheel 安装、消费者 `doctor`、vendored 字节比对、生成物校验及现行 OpenSpec 严格校验通过。 |

本地环境为 Linux x86_64、Python 3.12.14、Node 24.22.3 和 OpenSpec 2.0.0。候选内核 SHA-256 为 `380388a6f7565edf90380b1579b6ca55712aee23a6f5fb41705af836931243dc`。真实远端对端、生产负载、Windows/macOS、真实模型会话、三宿主的 I4 独立重跑与未见任务均为 `NOT_RUN`。原小型原生探针的 C、C++、Python 实测通过，Java 因缺少编译器为 `NOT_RUN`。本轮公开夹具由作者完成，仍待原设计者复审。

## PR 65 消费者延续与当前证据

复审基线为 `469e819438364ca1a69f8d47ca0d1b296b270600`。本轮以同一选择、校验和关闭规则覆盖下列状态。

| 维度 | 进入条件与验收行为 |
| --- | --- |
| 有效计划 | 默认文件或 `policy.behavior_plans` 都按交付实际解析内容建立收据。相同用例还需匹配测试输入和命令身份。替换需带前置观测和绑定旧、新摘要的 Accepted ADR。 |
| 原生归档前 / 后 / 新 checkout | 关闭只接受本次可复算原始观测。归档对照有效计划、Proposal 与范围。归档缺失或不一致时保留已接受义务，待证或失败。版本化记录在新 checkout 可发现。 |
| 入口 | 默认或显式 `delivery`、普通 `check` 与 `close` 使用相同归档身份和范围规则。普通检查先识别登记输入，适用路径含 Markdown。有活动 Change 时路由到原验证，无活动 Change 时报告未跟踪。 |
| 报告格式 | 受管下游的 JSON 与 JUnit 都绑定本次运行。报告不存在、摘要不同、观察不全或运行身份过期均阻止交付或关闭。 |
| 性能适用路径 | 使用同一真实 diff 的改名关系。受管端命中后，例外必须同时覆盖源和目的。无关独立文案仍执行零项压测。 |

实际覆盖由同一个安装消费者完成。第二项的有效计划位于 `.ai/plans/batch-reviewed.json`，原生目录同时存在空的默认计划。验收收据记录有效源，并在归档保存已验的 `consumer-plan.json`。移除覆盖映射后从新 worktree 仍能读取 R04–R05。改写归档快照的核验待证，删除快照时后续仍报告两份已接受用例。更改第一项归档 Proposal 由默认及显式交付、普通检查和关闭识别。

第三项作为替换正控，在原版执行 R02，Accepted ADR 绑定旧、新观察摘要。新观察用本次 JUnit 通过交付并归档，后续保持阶段可执行。旧 JUnit 和旧 JSON 均因运行身份被拒绝。删除关闭原始报告，或只改变报告字节，均导致关闭失败。已登记 Markdown 改动在无活动 Change 时报告未跟踪，在有活动 Change 时触发继承观察核验。归档恢复后独立文案仍执行零项检查。暂存的受管改名保留两端，只有源端获例外授权时报告超范围。

| 阶段 | 作者本地检查 |
| --- | --- |
| 修改前 | 核对原 PR、主线、生成物和环境。独立复算上轮 I3 八个冻结观察、12 次采样及既有 I2 的 14 条记录。按受影响状态整理复审矩阵。 |
| 修改中 | 执行安装入口两轮原生 Change、有效计划覆盖和新 worktree。执行旧 JUnit 与 JSON、关闭时缺报告与摘要不同、有效归档及合法替换正负控。独立运行三个针对用例及公开夹具 11 项，严格校验现行 OpenSpec。 |
| 修改后 | `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python -m unittest discover -s tests -v` 全量 463 项通过，用时 705.573 秒。安装定向流程记录 29 次验证，独立复算覆盖公开冻结八项及 17 次测量。新采的 I2 14 条记录与冻结结果一致。离线 wheel、消费者 `doctor`、vendored 字节比对、生成一致性及 OpenSpec 严格校验通过。 |

[本轮原始记录](../evidence/engineering-evolution/i3-continuity-review.json)与[上轮原始记录](../evidence/engineering-evolution/i3-refactor-continuity.json)均可由同一个 `tools/fixtures/i3-continuity/recompute.py` 离线复算。

候选内核 SHA-256 为 `96323614aff31aaada72ec81fb8b1448338805dd7e4aec59b8042c9f0eafc178`。环境为 Linux x86_64、Python 3.12.14、Node 24.22.3 和 OpenSpec 2.0.0。外部对端、生产负载、Windows/macOS、模型会话和 I4 留出为 `NOT_RUN`。作者本地验证完成，等待原设计者独立复审。
