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
