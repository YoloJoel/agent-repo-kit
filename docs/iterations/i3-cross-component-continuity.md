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

## PR 65 观察身份与归档完整性

| 生命周期 | 核对入口与可信状态 | 控制 |
| --- | --- | --- |
| 声明和首次验收 | `ready` 与 `delivery` 使用同一命令输入身份 | 直接 Python 模块和包入口绑定实现，不能确认时待证。间接依赖仍以显式文件声明为准。 |
| 递交观察更替 | `ready` 以原观察身份运行，默认及显式 `delivery`、`check` 和 `close` 复核凭证 | 测试路径专用的 Change 也须留存本轮凭证。更替尚未实测或凭证损坏保持待证。 |
| 原生归档与后继 | 依验收顺序重放更替 | A → B → A，恢复的 A 必须在后继观察中执行。 |
| 已验收输入漂移 | 普通 `check` 将义务配给真正覆盖它的交付 | 无关活动 Change 无权代收漂移。独立文案保持零执行。 |
| 已验收归档内容 | 默认及显式 `delivery`、`check` 和 `close` 共用计划、Proposal 与 Spec 文件集合指纹 | 新 worktree 及晚于归档的比较点仍校验已验收文件。增加、删除、改写和恢复分别核对。 |

正反两次更替均在测试路径内。首次 Proposal 只列出新增 Python 包，CLI 仍选择相关旧义务。默认和显式交付在缺凭证时待证，错误方向的凭证同样待证；关闭会拒绝缺原版凭证的交付。经原生归档后，下一 Change 省略恢复的 R02 失败，补上后实际观测正确。持久命令和模块输入漂移分别与无关活动 Change 同时核验。逆向更替持有效凭证覆盖同一义务时，普通检查通过。

归档后修改已接受 Spec，并把该修改提交到干净 worktree 的比较点。单独的普通检查与直接交付都检测到该改写。打开第二项 Change 时测试了归档文件缺失、增加和恢复，关闭亦拒绝缺件。恢复后独立文案执行零项。缺少旧版封存清单时保持待证，须恢复独立验收证据。

| 阶段 | 作者本地检查 |
| --- | --- |
| 修改前 | 核对远端 #65、主线、仓规和生成物。复算上一轮 I3 记录的 8 项冻结观察和 17 次采样。独立核对生命周期及五个出口。 |
| 修改中 | 执行五项针对性单测，使用前轮安装入口验证已有控制。检查测试专用 Change 的真实原版运行、批准后的 A → B → A 与无关 Change 中的漂移。 |
| 修改后 | 设置 `PYTHONDONTWRITEBYTECODE=1`、`PYTHONPATH=src` 和下述原生 OpenSpec 变量后，`python -m unittest discover -s tests -v` 全量 465 项通过，用时 701.440 秒。最终候选安装入口留存 45 次运行，独立复算 8 项冻结观察与 21 次性能测量。公开夹具 11 项通过。新采的 14 条 I2 记录复算判定与冻结结果逐项一致。离线 wheel 安装、消费者 `doctor`、vendored 字节比对、生成物及现行工具包 Spec 的严格校验通过。全仓 OpenSpec 批量校验的九项历史 Change 失败与 `93d486a` 的诊断逐字一致。 |

最终候选内核 SHA-256 为 `791692c73ecee38d323d97f1334acff30269f5dbb47145b050df90a2969faa58`。环境为 Linux x86_64、Python 3.12.14、Node 24.22.3 和 OpenSpec 2.0.0。外部对端、生产负载、Windows/macOS、模型会话和 I4 留出均为 `NOT_RUN`。

I2 的双轮归档控制使用 `ARK_I2_NATIVE_OPENSPEC` 指向本地 OpenSpec 2.0.0，原生单测通过。未指定该变量时，两个模拟归档生成相同的 Purpose，上一审查头和本轮候选均复现 `spec-repeated-purpose`。本轮保留该夹具和原有校验。

[本轮原始记录](../evidence/engineering-evolution/i3-observation-lifecycle-review.json)可用 `python tools/fixtures/i3-continuity/recompute.py docs/evidence/engineering-evolution/i3-observation-lifecycle-review.json` 离线复算。

## PR 65 原版基线与继承覆盖

| 基线来源与输入 | 验收入口 | 对照 |
| --- | --- | --- |
| 同一可信基线，相关运行输入与观察身份相同 | `ready` 后在新 worktree 交付与关闭 | 凭证可移交，普通文案为零执行。 |
| 已接受的相关状态推进，或显式选择不同的相关文件状态 | 默认与显式 `delivery`、普通 `check` 和 `close` | 旧凭证待证，在正确原版重跑 `ready` 后恢复。 |
| 运行输入含登记的 Markdown、观察器和显式辅助文件 | `ready` 使用与普通检查相同的受管路径匹配 | 已修改的受管输入不能形成原版凭证。 |
| 无 Git 的封存库存 | 原版基线定向单测 | 缺封存库存待证，未归档候选不推进基线，归档完成后可恢复。 |
| 原观察覆盖范围比替代计划声明更宽 | 原生归档后从新 worktree 接续 | 命中任一原范围要执行当前替代观察，观察身份 ADR 不改变既有覆盖。 |

公开夹具的 transport 读取一份已登记的 Markdown 配置。实测改变其 mode 会把下游 topic 从 `events` 改为 `alternate:events`。在测试路径专用的更替草稿中，分别修改该运行配置、观察器和显式辅助文件，`ready` 均拒绝生成原版凭证。

对已确认的旧输入实测后，从独立 worktree 交付并原生归档一个保持既有观察的普通 Change。它推进同一文件的已接受摘要。默认与显式交付及普通检查拒绝沿用旧凭证，`close` 同样拒绝重新放回的旧凭证。恢复到可信新基线重跑 `ready` 更新草稿锚点，原始快照仍可复核。新 worktree 使用相同已接受输入完成交付。

替代计划只列 `relay.py`。原生归档后另开一份干净 worktree，只触及旧覆盖内的 Markdown 文件，仍须执行当前替代观察。省略该观察会失败。独立文案继续零执行。无 Git 单测核对封存库存、未归档候选、已归档状态推进及相关观察器输入。

**并行验收序号。** 不同分支独立封存相同序号时，合流会拒绝不明确的验收顺序，需独立复核后协调。此限制与本轮单线交付验证分开。

| 阶段 | 作者本地检查 |
| --- | --- |
| 修改前 | 核对远端 #65 的评审头与主线，验证生成物一致性，复算上一轮 I3 与冻结 I2 记录。 |
| 修改中 | 在安装入口复跑上一轮观察生命周期对照，检查相关运行文件的可信来源和普通检查匹配，执行包含无 Git 受管库存与更替回放的 6 项定向单测。 |
| 修改后 | 设置 `PYTHONDONTWRITEBYTECODE=1`、`PYTHONPATH=src` 和 `ARK_I2_NATIVE_OPENSPEC`（指向本地 OpenSpec 2.0.0），`python -m unittest discover -s tests -v` 全量 466 项通过，用时 653.575 秒。安装入口留存 58 次运行，独立复算 8 项冻结观察与 21 次 I3 性能测量。新采的 14 条 I2 记录与冻结判定逐项一致。11 项公开夹具检查、离线 wheel 安装、消费者 `doctor` 及 vendored 字节比对、工具包 Spec 严格校验和生成物一致性通过。 |

最终候选内核 SHA-256 为 `f942df7b53a39934a437db8c7d00a995dcddf329ad1c3ea8afcc3d11dbcbb8cf`。环境为 Linux x86_64、Python 3.12.14、Node 24.22.3 和 OpenSpec 2.0.0。外部对端、生产负载、Windows/macOS、模型会话和 I4 留出均为 `NOT_RUN`。上一轮已记录全仓 OpenSpec 的九项历史问题及 I2 模拟归档的重复 Purpose。

[本轮原始记录](../evidence/engineering-evolution/i3-accepted-baseline-review.json)可用 `python tools/fixtures/i3-continuity/recompute.py docs/evidence/engineering-evolution/i3-accepted-baseline-review.json` 离线复算。

## PR 65 重复交付与已接受输入

| 场景 | 验收判据 |
| --- | --- |
| 已验证字节重复交付 | 默认重试、提交后缩窄比较、普通检查及归档复验保留同一输入记录。 |
| 将实际不同的字节提交到缩窄比较点 | 仍执行对应下游检查。失败不能替换已验证记录。 |
| 真实删除与下一项 Change 恢复 | 两次原生归档分别记录缺失、恢复摘要及前驱，重复验证仍保留两者。 |
| 原版凭证接续 | 默认和显式交付拒绝旧基线凭证。在正确基线重跑后，同基线干净 worktree 可接续。 |

在审查头 `d5797bc` 的安装版 CLI 上复现了同一文件已提交、比较差异为空、重试却丢失输入记录。修复后，第一项普通 Change 更新下游 channel 的登记文件并实际删除同一受管目录的 annotations。第二项普通 Change 恢复原 annotations 字节，并延续第一项的 channel 记录。两轮都核对归档提交中的台账，确认删除与恢复分别保存缺失和 SHA-256，恢复记录指向前一轮的已接受缺失。

额外对照先提交会改变下游 topic 的备选字节。用该提交作比较点时，普通检查仍执行实际观察并失败，原有输入记录保留。两轮归档后，默认及显式交付和普通检查拒绝旧原版凭证。同基线干净 worktree 的交付通过。前轮的继承覆盖、真实下游观察和无关文案零执行继续纳入复算。

| 阶段 | 作者本地检查 |
| --- | --- |
| 修改前 | 核对远端 #65、主线及生成物。复算上一轮 I3 和 I2 冻结记录。在旧审查头的安装入口用同字节提交和缩窄比较复现记录丢失。 |
| 修改中 | 验证 6 项消费者定向单测，核对两轮原生归档台账及失败交付对照。比较已归档基线与旧凭证，并验证干净 worktree 接续。 |
| 修改后 | 设置 `PYTHONDONTWRITEBYTECODE=1`、`PYTHONPATH=src` 和 `ARK_I2_NATIVE_OPENSPEC`（指向本地 OpenSpec 2.0.0），`python -m unittest discover -s tests -v` 全量 466 项通过，用时 680.579 秒。安装入口留存 69 次运行，独立复算 8 项冻结观察及 21 次 I3 测量。新采的 14 条 I2 记录与冻结判定逐项一致。11 项公开夹具检查、离线 wheel 安装、消费者 `doctor`、vendored 字节比对、工具包 Spec 严格校验及生成物一致性通过。 |

最终候选内核 SHA-256 为 `83352f74f1ec1a6329e9970aeec2c21e0698cfa7fee56c42a7e706149df310fd`。环境为 Linux x86_64、Python 3.12.14、Node 24.22.3 和 OpenSpec 2.0.0。外部对端、生产负载、Windows/macOS、模型会话和 I4 留出均为 `NOT_RUN`。并行验收序号、九项历史 OpenSpec 问题与 I2 模拟归档重复 Purpose 延续前轮留档。

[本轮原始记录](../evidence/engineering-evolution/i3-repeated-delivery-review.json)可用 `python tools/fixtures/i3-continuity/recompute.py docs/evidence/engineering-evolution/i3-repeated-delivery-review.json` 离线复算。

## PR 65 活动范围内的输入切换

| 场景 | 验收判据 |
| --- | --- |
| 同一 Change 恢复已记录的 A 并开始修改同级 B | 显式范围与已登记运行范围的交集按可信基线确认，所有实际发生变化的输入均参与核验。 |
| B 影响真实下游且已提交 | 提交前的完整比较、提交后的默认检查及窄比较仍执行下游观察并拒绝错误结果。 |
| B 恢复正确行为 | 窄比较的普通检查发布 B 记录，完整交付复验保留同一记录。关闭前会复核对应记录是否齐全。 |
| 范围排除、归档和新 worktree | 排除文件和独立文案不入账。原生归档后的前置凭证读取 B 的正确摘要，A 保留原验收摘要。 |

旧审查头 `82c1503` 的安装版 CLI 在 profile 恢复且错误的 channel 已提交时，默认 `check` 返回通过，未执行下游检查。本轮安装版在提交前的完整比较、提交后的默认及窄比较检查、以及窄比较交付中均执行真实 transport 观察并检出错误。错误出现时，台账仍保留此前验证的 profile 候选证据。

改回正确的 channel 并先提交，再用该提交作基准。普通检查发布正确的 channel 摘要，撤回 profile 的临时记录。完整交付复验保留同一记录。单独移除 channel 记录会使关闭失败，恢复后可以原生归档。在独立 worktree 中，显式排除的同级 Markdown 和范围外文案均不进入此次记录。归档后的新前置凭证保留 profile 和排除输入的原验收状态，并采用 channel 的新验收摘要。前两轮的重复交付、真删除和恢复及文案零检查均保留对照。

| 阶段 | 作者本地检查 |
| --- | --- |
| 修改前 | 核对远端 #65、主线及生成物。复算前轮 I3 与 I2 冻结记录。在旧审查头的安装入口复现提交后的同级输入漏检。 |
| 修改中 | 验证 6 项消费者定向单测，核对完整和缩窄比较点、排除路径及关单缺记录。 |
| 修改后 | 设置 `PYTHONDONTWRITEBYTECODE=1`、`PYTHONPATH=src` 和 `ARK_I2_NATIVE_OPENSPEC`（指向本地 OpenSpec 2.0.0），`python -m unittest discover -s tests -v` 全量 466 项通过，用时 698.575 秒。安装入口留存 76 次运行，独立复算 8 项冻结观察和 21 次 I3 测量。新采的 14 条 I2 记录复算结果与冻结判定一致。11 项公开夹具检查、离线 wheel 安装、消费者 `doctor`、vendored 字节比对、工具包 Spec 严格校验及生成物一致性通过。 |

候选内核 SHA-256 为 `99ed13032ef219e582cf394124de050704a1265d01d70db0459d2ce9eda93b46`。环境为 Linux x86_64、Python 3.12.14、Node 24.22.3 和 OpenSpec 2.0.0。外部对端、生产负载、Windows/macOS、模型会话和 I4 留出均为 `NOT_RUN`。并行验收序号和前轮 OpenSpec 及 I2 模拟夹具的历史问题继续单列。

[本轮原始记录](../evidence/engineering-evolution/i3-runtime-input-switch-review.json)可用 `python tools/fixtures/i3-continuity/recompute.py docs/evidence/engineering-evolution/i3-runtime-input-switch-review.json` 离线复算。

## PR 65 重命名与验收来源

| 变更状态 | 比较点和入口 | 验收判据 |
| --- | --- | --- |
| 受管文件移出显式范围，或明确排除的文件移进范围 | 暂存态全量比较，已提交后默认和无端点 diff 的窄比较。分别走普通检查与交付。 | Git 的重命名保留两端，跨界返回失败，无法关闭。 |
| 受管范围内改名 | 同样的普通检查与交付矩阵，随后关闭并执行原生归档。 | 两端通过范围检查，归档收据分别记录源路径缺失和目标摘要。另行编辑排除的独立文案时执行零项检查。 |
| 字节相同、待关闭记录的归属、直接前驱或摘要错误 | 最近一轮本地交付后单独更改台账，再调用关闭。 | 关闭拒绝，恢复已验证记录后可继续。 |
| 两次原生归档删除和恢复相同字节 | 重试默认、窄比较交付和普通检查，核对归档收据。 | 重试记录稳定。恢复的摘要与最初相同，直接前驱仍是上一轮已接受删除。 |
| 恢复字节正确，归档归属、前驱、摘要或收据失效 | 独立 worktree 以该归档为比较基准执行后继 `ready`。 | 四种错误均保持待证。可信基线上的 fresh `ready` 和同基线干净 worktree 交付通过。 |

在旧头 `efd4ab7` 的安装入口，提交后默认普通检查丢失跨界改名的一端。后继 `ready` 在恢复字节相同但归档前驱错误时也返回通过。旧头的恢复路径可用本地前轮已记录的两次原生归档复核。

| 阶段 | 作者本地检查 |
| --- | --- |
| 修改前 | 核对远端 #65 和主线，检查生成物一致性，复算上一轮 I3 及 I2 冻结证据。 |
| 修改中 | 在旧安装版复现两项阻断，在候选安装版核对已提交和暂存的双向改名，跑 6 项消费者定向检查。 |
| 修改后 | 设置 `PYTHONDONTWRITEBYTECODE=1`、`PYTHONPATH=src` 和 `ARK_I2_NATIVE_OPENSPEC`（指向本地 OpenSpec 2.0.0），运行 `python -m unittest discover -s tests -v`，全量 466 项通过，用时 825.290 秒。安装入口留存 92 次运行，独立复算 8 项冻结观察和 21 次 I3 测量。新采的 14 项 I2 判定与冻结证据一致。公开夹具 11 项、离线 wheel 安装、消费者 `doctor`、vendored 内核及分发说明字节比对、工具包 Spec 严格校验及生成物一致性通过。 |

候选内核 SHA-256 为 `d509f0dd63b2d95d414d23541209ac687d51471b2717ce805451b1422fe8b296`。环境为 Linux x86_64、Python 3.12.14、Node 24.22.3 和 OpenSpec 2.0.0。外部对端、生产负载、Windows/macOS、模型会话和 I4 留出均为 `NOT_RUN`。并行验收序号、九项历史 OpenSpec 问题及 I2 模拟归档重复 Purpose 延续前轮留档。

[本轮原始记录](../evidence/engineering-evolution/i3-runtime-provenance-review.json)可用 `python tools/fixtures/i3-continuity/recompute.py docs/evidence/engineering-evolution/i3-runtime-provenance-review.json` 离线复算。

## PR 65 较晚 ready 锚点与有效归档范围

| 场景 | 比较和入口 | 验收判据 |
| --- | --- | --- |
| Proposal 之后新增或删除排除区文档，随后 ready | 对照较早 Git diff 和较晚 ready 的 R100。暂存态、提交后默认比较、显式 ready 比较和候选 HEAD 窄比较。 | 只要经核验的原版与当前 Change 适用，普通检查和交付都检查两端并拒绝双向越界，无法关闭。 |
| 在干净 worktree 恢复 ready 证据，或将锚点替换为候选提交 | 窄比较交付及关闭。 | 有 Git 佐证的原版仍能检出越界。替换的锚点无对应 ready 收据，交付待证，关闭失败。 |
| 同范围改名与独立文案 | 保留上一轮较早边界和归档对照，再单独编辑排除区文案或 README。 | 同范围可以原生归档。独立文案的普通检查执行零项。 |
| 省略 Scope 与显式等价范围 | 项目 policy 在归档时纳入受管目录。先提交运行输入，再以候选 HEAD 进行普通检查及交付，并做默认交付和原生归档。 | 两种 Proposal 接纳同一受管输入。新的独立克隆可继承正确的 Change 和摘要，即使后继 policy 的源路径已收窄。 |
| 无关归档、错误范围及缺收据 | 从各自确切 Git 版本独立克隆，运行后继 `ready`。 | 无关归档不替代已接受记录。范围错误或缺少收据时保持 `PENDING (consumer-original)`。 |

在旧头 `4b9868a` 的安装入口复现。两种跨界方向从较晚 ready 提交看都是 R100，显式以该提交比较会失败，改用候选 HEAD 时旧版交付却通过并允许进入原生归档。省略 Scope 的交付也可原生归档，但其合法运行输入在后继 ready 时报 `consumer-original`。

| 阶段 | 作者本地检查 |
| --- | --- |
| 修改前 | 核对 #65 和 main 的确切远端头，检查生成物一致性，复算 R7 安装入口和冻结 I2 判定。 |
| 修改中 | 在旧安装版复现两个阻断，在候选安装版定向核对 ready 锚点与归档范围。运行消费者定向单测及运行时分发结构检查。 |
| 修改后 | 设置 `PYTHONPATH=src`、`PYTHONDONTWRITEBYTECODE=1` 及 `ARK_I2_NATIVE_OPENSPEC` 为本地 OpenSpec 2.0.0，执行 `python -m unittest discover -s tests -v`，全量 466 项通过，用时 681.062 秒。安装入口运行 118 次，独立复算 8 项冻结观察和 21 次 I3 性能测量，另存可单独复算的 38 次增量对照。新采的 14 项 I2 判定与冻结证据一致。公开夹具 11 项、离线 wheel 安装及 `doctor`、vendored 内核和说明字节比对、工具包 Spec 严格校验与生成物一致性通过。 |

候选内核 SHA-256 为 `776cb5fc3d9e95d74da030a93e67be1c9e68e3b33490cc75bd7b45a9623fd1f5`。环境为 Linux x86_64、Python 3.12.14、Node 24.22.3 和 OpenSpec 2.0.0。外部对端、生产负载、Windows/macOS、模型会话和 I4 留出均为 `NOT_RUN`。既有并行验收序号、九项历史 OpenSpec 问题及 I2 模拟归档重复 Purpose 继续单列。

[本轮增量记录](../evidence/engineering-evolution/i3-ready-anchor-scope-review.json)可用 `python tools/fixtures/i3-continuity/recompute.py docs/evidence/engineering-evolution/i3-ready-anchor-scope-review.json` 离线复算。前轮 [R7 记录](../evidence/engineering-evolution/i3-runtime-provenance-review.json)保留。

## PR 65 ready 证据与历史树视图

| 场景 | 本地组合 | 验收判据 |
| --- | --- | --- |
| 首次发布的锚点缺少成功结果，或结果指向错误原版 | 同一锚点和快照在原 worktree 验证，随后提交并在干净 worktree 重开。两处均走默认与显式比较。 | 交付始终待证，关闭失败。 |
| 真实较晚 ready、同范围和排除文案 | 保留两种比较模式、提交前后双向越界、干净 worktree、同范围原生归档及独立文案对照。 | 可核验的 ready 使用同一原版。合法范围交付可归档，双向越界失败，独立文案和 README 执行零项检查。 |
| 归档时不存在的旧式裸引用在当前树出现 | 同一后继草稿分别在无关文档提交前后执行 ready，比较点固定为原归档。 | 两次均通过且前置证据中的已接受基线相同。旧式引用是否存在依原归档树判断。 |
| 省略 Scope 后接显式等价范围 | 同一受管输入连续两次交付与原生归档，再从本地干净克隆接续。 | 第二轮引用第一轮的 Change 及摘要。错误范围或缺收据仍待证。 |

旧安装版 `bdd88cc` 仅提交锚点与快照即可把 PENDING 变为 PASS。在归档后的当前树新增独立文档，也会让本来能接续的后继报告 `consumer-original`。新写入的 `*.ready.json` 独立记录成功结果并绑定 Change、原版 revision 和快照摘要。旧锚点缺少这种证据时，需要在原版输入上重跑 ready。另在缺收据对照的干净 worktree 实测，恢复原版重跑后写入新收据，交付随即通过。

| 阶段 | 作者本地检查 |
| --- | --- |
| 修改前 | 核对 #65 和 main 的远端头，复算 R8 增量及冻结 I2 判定，在旧安装入口复现两项差异。 |
| 修改中 | 核对 ready 首次提交与重开前后的诊断，比较原归档及变动后当前树的前置基线。检查分发构建和历史记录变更的拒绝路径。 |
| 修改后 | 设置 `PYTHONPATH=src`、`PYTHONDONTWRITEBYTECODE=1` 和 `ARK_I2_NATIVE_OPENSPEC` 指向本地 OpenSpec 2.0.0，`python -m unittest discover -s tests -v` 全量 466 项通过，用时 686.596 秒。安装入口运行 127 次，独立复算 8 项冻结观察及 21 次 I3 性能测量。保存 47 次可独立复算的对照，包含 9 次新增运行。新采的 14 项 I2 判定与冻结证据一致。公开夹具 11 项、离线 wheel 安装、`doctor`、vendored 内核与说明字节比对、Spec 严格校验和生成物一致性通过。 |

候选内核 SHA-256 为 `afdf77d2be0661f4cb6e83719ec36e40369fcdea4b68a7fc6f28bed35994cfce`。环境为 Linux x86_64、Python 3.12.14、Node 24.22.3 和 OpenSpec 2.0.0。外部对端、生产负载、Windows/macOS、模型会话和 I4 留出均为 `NOT_RUN`。既有并行验收序号、历史 OpenSpec 问题及 I2 模拟归档重复 Purpose 继续单列。

[本轮增量记录](../evidence/engineering-evolution/i3-ready-witness-history-review.json)可用 `python tools/fixtures/i3-continuity/recompute.py docs/evidence/engineering-evolution/i3-ready-witness-history-review.json` 离线复算。

## PR 65 验收时的原生范围

| 场景 | 本地组合 | 验收判据 |
| --- | --- | --- |
| 同一原生归档与无关文档分批或同批提交 | 两条 Git 历史的最终树、运行收据和独立范围证据逐字节相同。分别从干净克隆运行后继 ready。 | 两次通过，后继有效基线相同。 |
| 工作区中的空目录和忽略目录 | 在接受 revision 不变时，分别创建 Proposal 中提及的空目录，及其中被 Git 忽略的文档。 | 活动交付通过并使用相同范围输入。 |
| 省略 Scope 接显式范围 | 同一受管输入连续通过默认及窄比较，执行两次原生归档，再从干净克隆接续。 | 第二轮引用第一轮的 Change 与摘要。明确范围及已在验收树中版本化的旧式裸路径可识别。 |
| 错误或缺失证据 | 分别替换范围声明或解析 revision，删除运行收据或独立范围证据。 | 后继保持待证。对错误解析 revision 重新封存摘要也不能通过。 |

旧安装版 `ef7b8e9` 对同一最终树和收据在分批发表时返回 PASS，同批发表时返回 `PENDING (consumer-original)`。仅创建同名空目录也会让活动交付待证。

新原生验收生成 `consumer-scope.json`，保存成功交付使用的 Proposal 摘要、范围策略和解析 revision。运行收据和持久观测收据引用此证据。归档回放重新计算范围后核对收据。当前 worktree 只从版本树识别上下文中的旧式裸路径。早期归档仍可核验明确路径和策略默认范围。旧收据若依赖缺少验收树证据的隐式路径，保持待证。

| 阶段 | 作者本地检查 |
| --- | --- |
| 修改前 | 核对 #65 和 main 的远端头，检查生成物一致性，复算 R9 和冻结 I2 记录，在上一版安装入口复现分组差异和空目录差异。 |
| 修改中 | 核对版本化旧式路径、无版本化目录和明确路径边界，执行消费者定向检查与分发结构检查。用两份旧版归档验证已有默认范围收据还能一致解析。 |
| 修改后 | 设置 `PYTHONPATH=src`、`PYTHONDONTWRITEBYTECODE=1` 和 `ARK_I2_NATIVE_OPENSPEC` 指向本地 OpenSpec 2.0.0，运行 `python -m unittest discover -s tests -v`，全量 467 项通过，用时 764.286 秒。安装入口运行 133 次，独立复算 8 项冻结观察及 21 次 I3 性能测量。保存 53 次可独立复算的对照，含 6 次本轮新增运行。新采的 14 项 I2 判定与冻结证据一致。公开夹具 11 项、离线 wheel 安装、`doctor`、vendored 内核与说明字节比对、Spec 严格校验及生成物一致性通过。 |

候选内核 SHA-256 为 `9da22db6ecd26e51e2ca11376de5aa91a6fcedf7e45ee284d8b3acaa175206ac`。环境为 Linux x86_64、Python 3.12.14、Node 24.22.3 和 OpenSpec 2.0.0。外部对端、生产负载、Windows/macOS、模型会话和 I4 留出均为 `NOT_RUN`。既有并行验收序号、历史 OpenSpec 问题和 I2 模拟归档重复 Purpose 继续单列。

[本轮增量记录](../evidence/engineering-evolution/i3-native-scope-acceptance-review.json)可用 `python tools/fixtures/i3-continuity/recompute.py docs/evidence/engineering-evolution/i3-native-scope-acceptance-review.json` 离线复算。

## PR 65 范围证据生命周期

| 入口 | 明确范围 | 策略默认 | 版本树推断 |
| --- | --- | --- | --- |
| 普通原生 Change | 初次交付、再次交付及归档复验通过，可从 Proposal 重建。 | 初次交付、再次交付及归档复验通过，可从历史 policy 重建。 | 初次交付存独立范围证据，再次交付更新到其验收 revision，干净 worktree 复验通过。 |
| 持久消费者 | 初次和再次交付的范围证据、运行收据和观测收据对齐，归档复验通过。 | 同左，使用交付时策略。 | 同左，另可重建版本树路径的推断来源。 |

矩阵在第二次交付之前先提交第一轮暂存收据，随后验证最终原生归档采用第二轮 run、fingerprint 和 Git revision。再次关闭同一交付保留已有证据字节，重新交付即使范围相同也更新证据。归档后独立 README 文案执行零项检查。

| 兼容来源 | 核验口径 |
| --- | --- |
| 已发 main `32a2f791dde9a315d22b5f3d2e982a76307b480e` | I2 已发格式尚无 I3 原生运行收据。普通原生 Change 的明确范围及可证明的历史策略默认值仍可使用。 |
| PR 中间格式 `4b9868a1ac72148b7cf9fca9186718667dd9e1c0` | 检查真实运行收据，其省略 `scope`。明确范围与无歧义的历史默认值可正常重建。若旧 Proposal 的隐式路径无法独立重建，保持待证。 |
| PR 中间格式 `ef7b8e9aef8969194bc0d0f10b426c2cb9808e5b` | 检查真实运行收据，其包含 `scope`。已记录的默认值须与历史 policy 一致。推断值还须由同一交付的可核验 Git revision 重新解析。 |

对仍待证的旧档，恢复原始交付及范围证据，或以明确 Scope 验证补充 Change。当前较宽的策略默认值不会替代已失去来源的历史范围。

| 阶段 | 作者本地检查 |
| --- | --- |
| 修改前 | 核对 #65 和 main 的远端头，检查两版中间格式的代码与原始收据，并复算 R10 安装证据及 I2 冻结判定。 |
| 修改中 | 先运行合同层检查，核对同一交付重复关闭、同范围的新交付、明确/default 历史读取与隐式缺证。再运行原生安装矩阵。 |
| 修改后 | 使用 `unittest` 发现全量测试，按性能、工作流及其他模块分为三个互斥组。以 `PYTHONPATH=src:tests`、`PYTHONDONTWRITEBYTECODE=1` 及本地 OpenSpec 2.0.0 运行，19、187、263 项均通过，共 469 项。无 Git 的普通归档交接兼容对照通过。安装入口完成 157 次运行，留存 24 次矩阵运行并独立复算，前轮 8 项冻结观察和 21 次 I3 测量亦复算通过。重采 14 项 I2 判定与冻结证据一致。公开夹具 11 项、离线 wheel 安装、`doctor`、vendored 内核与说明字节比对、Spec 严格校验及生成物一致性通过。 |

候选内核 SHA-256 为 `24c86d413e915e5358f13b6c7fcd8c0bfb1cb215f5bc1b40bbea7a1be22e2871`。环境为 Linux x86_64、Python 3.12.14、Node 24.22.3 和 OpenSpec 2.0.0。外部对端、生产负载、Windows/macOS、模型会话和 I4 留出均为 `NOT_RUN`。并行验收序号、历史 OpenSpec 问题和 I2 模拟归档重复 Purpose 继续单列。

[本轮矩阵证据](../evidence/engineering-evolution/i3-native-scope-contract-review.json)可用 `python tools/fixtures/i3-continuity/recompute.py docs/evidence/engineering-evolution/i3-native-scope-contract-review.json` 离线复算。

## PR 65 原生归档的最终交付范围

Git 原生 Change 的 `close` 同时保留 `consumer-scope.json` 和 `native-delivery.json`。前者保存 Proposal 摘要、有效策略、解析 revision 和推断来源。后者将范围证据摘要绑定到最终交付的 Change、run、fingerprint 和 revision。复验同时核对活动交付时保留下来的运行身份，避免将过期但自洽的收据当成本次收据。归档复验保留交付身份，同一交付重复关闭保留原字节。运行和观察收据继续引用同一份范围证据。

| 安装入口对照 | 实测结果 |
| --- | --- |
| 普通与持久消费者 × 明确、策略默认、版本树推断 | 六格均完成 ready、两次交付和干净 worktree 归档复验。每次交付有独立绑定，同一交付重复关闭保持两份文件字节不变，README 单改执行零项。 |
| 普通 Change 将范围从 `review-target` 扩展至 `review-target`、`extra-notes` | 两次交付通过。缺少最终绑定的副本，以及恢复了原 Proposal 和完整第一轮绑定的副本，均返回 `PENDING (native-scope-origin)`。最终关闭并原生归档后，复验通过，并恢复第二轮的范围、run、fingerprint 和 revision。 |
| 普通策略默认随后改变 | 验收时 scope 为 `review-target`。归档与默认策略改为 `extra-notes` 同批或分批提交，两种历史的最终树、收据字节和复验范围均相同。 |
| 已发 main 原生归档兼容 | 使用 `32a2f791dde9a315d22b5f3d2e982a76307b480e` 的实际安装器生成原生旧档。正文中的裸引用 `editorial` 已被明确排除。Git 树中有无该路径，R11 安装入口均待证，候选安装入口均通过并恢复同一范围。另从两份升级提交各建干净 worktree，直接交付复验及随后普通 Change 的 `ready` 均通过。 |

无法重建历史有效范围的旧档仍保持待证。已有交付证据时保留原始 Proposal、策略和解析来源用于复核。缺少新格式最终绑定时，从活动 Change 的输入重新执行交付并关闭，再按原生流程归档。

| 阶段 | 作者本地检查 |
| --- | --- |
| 修改前 | 核对始点和已发 main、R11 记录及旧格式。用已发 main 安装器生成两份原生旧档，并以 R11 安装入口复现明确排除引用仍待证。 |
| 修改中 | 在合同层检查同一次关闭的幂等性、新交付替换与旧绑定拒绝。用实际安装入口新增 12 次运行。原生交付和绝对性能契约的模拟归档按交接顺序执行 `close`，另保留缺最终绑定和旧绑定的负控。 |
| 修改后 | 本地 469 项通过。`unittest` 发现后分为工作流 187 项、其他 263 项及性能 19 项，性能组含更新模拟归档顺序后重跑通过的 1 项。真实安装入口运行 169 次，独立复算 8 项冻结观察和 21 次 I3 性能测量，留存并复算 36 次范围矩阵运行。新采 I2 的 14 项判定、批准后预算和门槛时效与冻结证据一致。公开夹具 11 项、离线 wheel 安装、vendored `doctor`、分发文件字节比对、Spec 严格校验及生成物一致性通过。 |

候选内核 SHA-256 为 `fbee4b3891813b9b9de67d2ebb775b6fe30894d5ded16a992eca633fc2167c50`。环境为 Linux x86_64、Python 3.12.14、Node 24.22.3、OpenSpec 2.0.0。外部对端、生产负载、Windows/macOS、模型会话和 I4 留出均为 `NOT_RUN`。既有并行验收序号、OpenSpec 历史校验项和 I2 模拟归档的重复 Purpose 继续单列。

[原始范围矩阵](../evidence/engineering-evolution/i3-final-native-delivery-review.json)可用 `python tools/fixtures/i3-continuity/recompute.py docs/evidence/engineering-evolution/i3-final-native-delivery-review.json` 离线复算。

## PR 65 历史范围重建

历史读取先解释 Proposal 的纳入项，再应用排除。没有可证明纳入项时才可能采用策略默认值。旧格式用纳入前缀与排除前缀一起表达空覆盖，保留原有来源标签。过渡收据中的范围和来源作为同一个历史身份核验。当文字本身不足以重建该身份时，核对与旧收据匹配的已通过交付、指纹和可用的验收 revision，再用该树重建。当前分支中新交付的范围绑定和收据格式沿用前轮契约。

| 历史安装入口 | 组合与预期 |
| --- | --- |
| 已发 main `32a2f791dde9a315d22b5f3d2e982a76307b480e` | 8 个原生归档全部通过。零项含空 Scope 声明，按历史默认并应用排除。单项或多项纳入时，未排除或部分排除按原样恢复。全部排除时，有效覆盖为空，来源仍为 `proposal`。R12 对单项全排除曾错误恢复为覆盖 `fallback` 的 `repository`。 |
| 过渡版 `ef7b8e9aef8969194bc0d0f10b426c2cb9808e5b` | 实际生成的 `consumer-runtime.json` 记录 `proposal` 来源。推断路径等于或不同于策略默认的 2 个正例均通过。报告缺失、运行标识不符、指纹不符或旧 revision 不支持推断的 8 个负例均返回 `PENDING (native-scope-origin)`。R12 曾把同默认路径重判为 `repository`。 |

无法独立重建且会改变实际覆盖的旧范围仍保持待证。恢复原交付报告及其 Git 历史，或用明确 Scope 验证后续 Change。负控只替换临时 worktree 中的报告，原归档及收据字节保留。公开夹具以外的旧归档格式和环境沿用现有适用边界。

| 阶段 | 作者本地检查 |
| --- | --- |
| 修改前 | 核对 #65 和 main 精确提交、逐一阅读两版实际旧 CLI 范围规则、在发布版 main 和过渡安装版生成原生归档并复现 R12 的两项差异。 |
| 修改中 | 核对旧元数据的纳入、排除和来源解释，复算实际过渡收据和报告的身份。对比 R12 与候选的 288 组当前范围解析结果，输出一致。历史安装入口的 18 次归档回放均符合预期。 |
| 修改后 | 469 项本地回归全部通过，分为工作流 187 项、性能 19 项、其他 263 项。I3 实际安装入口运行 169 次，复算 8 项冻结观察、21 次性能测量和 R12 六格的 36 次矩阵运行。重采 I2 的 14 项判定、批准预算及门槛时效与冻结证据一致。公开夹具 11 项、离线 wheel 安装、vendored `doctor` 和字节比对、Spec 严格校验、生成物一致性均通过。 |

候选内核 SHA-256 为 `811c5cf741d1e6b96b880215b02b218110e4b2cca168947f8aa9f61bb125a10f`。环境为 Linux x86_64、Python 3.12.14、Node 24.22.3 和 OpenSpec 2.0.0。外部对端、生产负载、Windows/macOS、模型会话和 I4 留出均为 `NOT_RUN`。

用 `python tools/qualify_legacy_native_scope.py --openspec <本地 OpenSpec 2.0.0> --output /tmp/i3-legacy-scope.json` 重建对照。[历史矩阵原始记录](../evidence/engineering-evolution/i3-legacy-native-scope-review.json)

## PR 65 已发主线归档的交付指纹

旧主线档案的正文存在会改变覆盖的裸路径时，读取原成功交付报告，核对 Change、运行及可用祖先 revision。用保留的 Proposal 和候选 Git 原始文件复算完整旧版指纹，匹配后才恢复该树解释的范围。验收时已提交的输入及归档时随同保留的输入都可独立复算。复算读取 Git blob，不加载历史安装器或运行历史项目命令。新格式的原生收据和过渡版合规接续沿用前轮契约。

| 对照 | 安装验收 |
| --- | --- |
| 发布版 main 的裸目录及带斜杠正控 | 原交付与各自的干净归档克隆均 `PASS`，完整旧指纹逐字相同。R13 将裸目录归档判为待证，候选两条均恢复 `proposal` 及空有效范围。 |
| 仅归档树可复算 | 原验收 revision 未提交 Proposal，实际归档含同一 Proposal，完整指纹匹配后可恢复。 |
| 仅验收树可复算 | 归档同批发布了无关文档，归档指纹不同，已提交验收树仍可复算原交付。 |
| 缺证或不匹配 | 缺原报告、指纹不符、阶段不符、revision 不可用，以及原交付的未跟踪输入已丢失，均返回 `PENDING (native-scope-origin)`。 |

若旧档依赖未载入 Git 的原输入、不可用的历史对象或外部环境，仍需恢复可核验输入或通过明确 Scope 的后续 Change 接续。设计复审提及的两项过渡版异常诊断继续列为局限，本轮验证其已发布合法流程及前轮负控。外部对端、生产负载、Windows/macOS、模型会话及 I4 留出均为 `NOT_RUN`。

| 阶段 | 作者本地检查 |
| --- | --- |
| 修改前 | 核对 #65 和 main 精确提交，比对实际旧指纹组成，使用已发 main 安装器重建两份旧档和干净克隆，在 R13 复现裸目录待证。 |
| 修改中 | 核对完整指纹、原报告和历史树绑定。安装入口的 4 个正例和 5 个负例均符合预期。复核原始报告字节摘要，另在相同的 5 个当前 I3 输入上确认候选与 R13 的非历史模式指纹一致。 |
| 修改后 | 469 项本地回归全部通过，分为工作流 187 项、性能 19 项和其他 263 项。I3 原生安装运行 169 次，复算 8 项冻结观察、21 次性能测量和 R12 六格的 36 次矩阵运行。前轮 18 次历史回放符合预期。重采 I2 的 14 项判定、批准预算和门槛时效与冻结证据一致。公开夹具 11 项、离线 wheel 安装、vendored `doctor` 和字节比对、Spec 严格校验及生成物校验均通过。 |

候选内核 SHA-256 为 `a9c83d4124fe86bd7bcbde6b46dd036cefda3248dc98dd898d5bc48e282c527d`。环境为 Linux x86_64、Python 3.12.14、Node 24.22.3 和 OpenSpec 2.0.0。

用 `python tools/qualify_legacy_native_scope.py --fingerprint --openspec <本地 OpenSpec 2.0.0> --output /tmp/i3-legacy-fingerprints.json` 重建发布版对照。[原交付指纹证据](../evidence/engineering-evolution/i3-released-native-fingerprint-review.json)

## PR 65 旧档检出字节与指纹输入

发布版旧档继续用原成功报告的完整指纹决定能否恢复历史范围。复算先应用旧清单的排除和路径安全判定，再读取实际参与指纹的文件。旧指纹另行引用的文件按需读取，即使常规清单排除了它们。解析范围仍使用对应历史 Git 树。复算在独立 Git 配置中应用已版本化的属性，只读取所需路径上的属性文件。已声明而无法独立支持的外部过滤器使相关输入待证。

| 发布版 main 安装入口对照 | 候选验证 |
| --- | --- |
| 根 `.gitattributes` 指定 CRLF，blob 保持 LF | 原交付与原版干净克隆的指纹一致。R14 待证，候选复算通过并恢复空范围。 |
| 嵌套属性覆盖根规则并明确停用过滤器 | 带空格的路径按嵌套规则转换，候选复算通过。 |
| 排除目录的 POSIX 文件名包含冒号 | 原版清单跳过该路径。R14 待证，候选安全跳过并恢复空范围。 |
| 常规清单排除的基线 README 是明确指纹输入 | 仍按版本化规则转换后参与完整指纹。缺该 blob 待证，无关排除 blob 缺失仍通过。 |
| 外部过滤器标记 | 需读取的路径声明过滤器时待证，未使用的路径声明过滤器时通过。候选仓的测试过滤器标记始终未生成。 |
| 缺报告、错误指纹、错误阶段或不可用 revision | 保持 `PENDING (native-scope-origin)`。 |

版本化 Git 数据不足以重建的工作区输入、本机过滤器或未版本化的转换设置仍待证。未发布过渡版的两项异常诊断继续留作局限，已通过的合法接续继续覆盖。外部对端、生产负载、Windows/macOS、模型会话及 I4 留出均为 `NOT_RUN`。

| 阶段 | 作者本地检查 |
| --- | --- |
| 修改前 | 核对 #65 和 main 精确提交，核对原版指纹实际输入与排除逻辑，用真实发布版和干净历史克隆复现 R14 两项待证。 |
| 修改中 | 核对隔离 Git 的属性来源、旧规则的按需文件读取和完整指纹门槛。6 个范围恢复正例与 6 个保持待证的负例均符合预期，原报告、原版运行和检出字节的摘要已核对。相同的 5 个现行 I3 指纹与 R14 一致。 |
| 修改后 | 本地 469 项通过，分为工作流 187 项、性能 19 项和其他 263 项。I3 实际安装入口运行 169 次，复算 8 项冻结观察、21 次性能测量和 R12 六格的 36 次矩阵运行。前轮 27 次历史回放符合预期。I2 重采的 14 项判定、批准预算和门槛时效与冻结证据一致。公开夹具 11 项、离线 wheel 安装、vendored `doctor` 和字节比对、Spec 严格校验及生成物校验均通过。 |

候选内核 SHA-256 为 `a42a171254cd00c3e7249b0e85b14682658e57ad6954e14e93c11801be856079`。环境为 Linux x86_64、Git 2.56.1、Python 3.12.14、Node 24.22.3 和 OpenSpec 2.0.0。

用 `python tools/qualify_legacy_native_scope.py --checkout-inputs --openspec <本地 OpenSpec 2.0.0> --output /tmp/i3-checkout-inputs.json` 重建对照。[旧档检出原始记录](../evidence/engineering-evolution/i3-legacy-checkout-inputs-review.json)

## 历史归档策略无法证明时的诊断

基线为 [PR #105 合并提交](https://github.com/YoloJoel/agent-repo-kit/commit/f69a680d54fd7bfbc89ed92f2afccecb2ec290e6)。用 `ef7b8e9aef8969194bc0d0f10b426c2cb9808e5b` 的原生初始化助手生成公开合成仓和归档。在隔离副本分别改变首次归档或交付来源提交中的策略，保留有效的当前工作树策略。主线上的实装 Skill 和 wheel 各复现 32 个对照中的 28 个异常结果。数组触发未捕获异常，空对象可能返回 `PASS/0`，策略缺失已经返回 `PENDING/2`。

读端先核对历史 v1 对象、必要映射、路径与列表类型和原有排除规则，再认定范围来源。历史版本字段沿用数值 v1。从原始 JSON 保留小数或指数的版本字面量，仅对该字段作十进制精确比较。`1`、`1.0` 和 `100e-2` 可用于历史范围重建。近似值和无法转换的极端指数保持待核。当前策略仍要求整数 `1`。缺证用现有 `native-scope-origin`，不以现行策略补写原收据。同一条命令生成新的验证报告，提交中的历史归档、提案和消费者收据原字节保留。复验脚本在 disposable 检出将报告恢复到实跑前字节并比较。

在原生 OpenSpec 2.0.0 下，用已安装 Skill 的助手目录运行 `python tools/qualify_legacy_native_scope.py --policy-origin --reader-scripts <installed-skill-scripts> --openspec <openspec> --output <report.json>`。本地源码 wheel 安装到独立 venv 后，用 `--wheel-ark <venv-bin-ark>` 替换 `--reader-scripts`。每路覆盖 2 个整数版本接续正例、8 个既有回执负例、归档和交付历史策略的 60 个负例（两种范围关系，各 15 种输入），以及 1 个重复验收序号拒绝。

合计两路各 **75/75** 个归档回放对照，包含 4 个历史数值正例，覆盖两种范围关系和 `1.0`、`100e-2` 两种写法。原生 OpenSpec 2.0.0 的既有默认、`--fingerprint` 和 `--checkout-inputs` 矩阵均通过，全仓 strict **11/11**、Toolkit **1/1**。`python3 tools/build_native.py --check` 无过期或额外分发件。分发内核 SHA-256 为 `fae27c19441950bede4170825257471eb7a324468a3a0b7e97e9852bd32087cc`。全量复验命令为 `ARK_I2_NATIVE_OPENSPEC=<openspec> PYTHONPATH=src python3 -m unittest discover -s tests -v`。

独立复审发现首个候选 `ae9fc7554ea090a9c79a2af771b1faa52c17ba14` 错用当前整数约束。用同一个已安装的 `ef7b8e9` 写端让 `1.0` 随真实交付和原生归档进入历史，然后只将读端工作区改回整数 `1`。运行上述复验命令并以 `--version-origin` 替换 `--policy-origin`。默认范围相同和不同时，#105 的 Skill 与 wheel 均 `PASS/0`，首个候选两路均 `PENDING/2`，修订后均恢复 `PASS/0`。上一轮也用同一份合成归档树 `ddc1be96bb675828f15d5da6339a8bae5881e556` 在六个读端检出中对照。各轮均保留历史策略 blob 和归档树。两路各自拒绝把 `1.0`、`true` 或字符串 `"1"` 用作当前策略版本。

第二次独立复审发现 `ea693dcde877032b235347cb2e271fa4746f36e6` 会把 `1.0000000000000001` 等三个近似写法舍入为 v1。本轮在归档首次记录与交付来源分别复现，两个安装入口均观察到 12 个虚假通过。修复后两路均给出 `native-scope-origin / PENDING / 2`，保留真实旧写端的等值小数与指数正例。单元回归还对照两侧邻近值、指数边界、字符串、布尔和非有限值。用于指纹的原始文件及解析出的其余字段保留。

边界留档。旧 CLI 用 Python 的 `!= 1` 比较，实装写端也能交付并归档布尔 `true`，#105 两路可以回读。旧 JSON Schema 的 `const: 1` 要求数值。本轮修复数值 v1，布尔归档在此证据规则下仍为待核，不将旧 CLI 的隐式转换视为数值协议。字符串 `"1"`、其他数值以及类型或路径不合格的策略继续待核。

此修复仅处理可复现的历史策略缺证诊断。既有先前未命名的两项过渡诊断没有逐一识别或关闭。实机外部对端、真实消费者、I4、I5、CI 和发布未运行。
