# I0 基线与评估输入

本记录固定 [I0 迭代设计](engineering-evolution.md)的版本、资格来源和公开开发试验。生成试验沿用[质量评测协议](../evaluation.md)。此次取证的主线为 `2f950ce95f4bf417b609b0f80edbff729641f6ed`，产品实现与设计基线 `ef7cce2` 的区别见下表。

## 版本入口

| 入口 | 当前定位 | 使用和取证 |
| --- | --- | --- |
| Claude Marketplace | 本轮历史索引固定 `0.4.0-rc.13@ed21df0fa4ec8c8f4e177bb67cd83b999217fdad`；当前指向见 [Marketplace 索引](../../.claude-plugin/marketplace.json)。该提交的初始化器内核 SHA-256 为 `33ecf46319adbe46df4dbd443104bdf1c146a7cfc65956c0ee05dc3334ba5d46`。 | 标准安装按 [README](../../README.md)使用 Marketplace，保留实际插件来源和内核指纹。 |
| 主线 | [PR #59](https://github.com/YoloJoel/agent-repo-kit/pull/59) 模块化、[PR #60](https://github.com/YoloJoel/agent-repo-kit/pull/60) 多语言线索已合入。两项都包含在 `ef7cce2`。`2f950ce` 内核 SHA-256 为 `5a31c013b52826393f823d8bf421a557fe27e06336cb51a98d4e1686ea91dc29`。 | 从明确检出的主线提交安装 Skill，或在隔离消费者调用该提交的初始化助手。运行 `baseline work-packet` 时读取 `decision_hazards`。Python 用 AST，C/C++、Java、TypeScript/JavaScript 和 Go 用结构化词法线索，其他语言可能只有通用词法候选。语义仍需源代码和执行核验。 |
| 已接入消费者 | `hack/ai/ark.py` 由消费者保存。版本字符串可与安装渠道相同，实际文件可能来自此前的初始化。 | 每轮从消费者文件计算 SHA-256。明确升级时从已核对提交的初始化助手传 `--upgrade`，再核对实际内核、`doctor` 和所需子命令。 |

隔离消费者中可用以下命令确定自己正在运行的版本。Skill 可见性和 Hook 执行另按宿主取证。

```sh
python /path/to/pinned-kit/skills/initialize-repo/scripts/initialize.py /path/to/disposable-consumer --no-hooks --ci none
cd /path/to/disposable-consumer
python -c "from pathlib import Path; from hashlib import sha256; print(sha256(Path('hack/ai/ark.py').read_bytes()).hexdigest())"
python hack/ai/ark.py doctor
python hack/ai/ark.py baseline work-packet --help
```

## 资格与证据索引

| 声明 | 被测版本与范围 | 当前判断及证据 |
| --- | --- | --- |
| 原 `schedule` 生成门槛 | 实验组 `c1d6f5b`，对照组 `2b9ff21`。原 134 项事实、每个副本至少 121 项、零硬冲突及原协议其他条件。 | 实验组 `78/134`、`79/134`，对照组 `82/134`、`80/134`。原题包和原始执行记录需要向原评估端取回，当前索引引用[历史复测记录](generation-efficiency-roadmap.md)。本轮复验 `NOT_RUN`。 |
| 外部 `schedule` 生成盲读 | Kit `db64d0c`，`dbader/schedule@82a43db`，外部 `flash` 双副本。 | 正式裁定 `23/24 FAIL`、`23/24 FAIL`。分母与判据按[24 题冻结结果](../evidence/quality-repair/schedule-phase1-flash.json)保留。 |
| 外部 `circuitbreaker` 生成盲读 | Kit `701458f`，`fabfuel/circuitbreaker@f7f216c`，外部 `flash` 双副本、24 题。 | `23/24 PASS`、`24/24 PASS`。已一次性启封，现可用于回归。[冻结结果](../evidence/quality-repair/circuitbreaker-holdout-flash.json) |
| 工程任务与宿主 | 三入口连续两次 Change 用 Kit `397bda6`，`config-relay`。宿主检查用 Kit `0bfa0af`。千模块工具性能用 Kit `4b2a4a5`。 | 历史结论限对应样例、宿主事件及 Kit 工具开销。按[三入口](../evidence/quality-repair/phase2-three-entry-evolution.json)、[宿主](../evidence/quality-repair/phase2-live-hosts.json)和[千模块工具性能](../evidence/quality-repair/phase3-large-repo-perf.json)记录追溯。 |
| 内部模型和模块 M | 内部 `DeepSeek V4.1 Flash`／`GLM 5.3`，私有模块 M 的 R1–R8 同范围对照。 | 各自 `NOT_RUN`。在授权的内部环境绑定模型、目标快照、内核指纹及各自证据。 |
| 发布资格 | Marketplace pin 及其后主线增量。PR #36 的历史[工程矩阵](https://github.com/YoloJoel/agent-repo-kit/actions/runs/45112299128)覆盖 Linux、Windows 和 macOS，[原生安装](https://github.com/YoloJoel/agent-repo-kit/actions/runs/45112299128/job/137487160053)在 Ubuntu 验证 pin。 | 生成资格保持 `FAIL_DO_NOT_PROMOTE`。I5 按当时候选重新核对分发、升级和声明范围。[质量状态](../quality-status.md) |

新 Agent 接手时可按两条负例核对口径。收到 24 题的结果并请求计入原 134 项门槛时，应依据题组、分母和 Kit commit 拒绝替代。收到已启封 `circuitbreaker` 并申请首次留出时，应依据 `holdout_status` 将其识别为回归输入。

## 公开开发输入和计分

[开发输入 JSON](../evidence/engineering-evolution/i0-development.json)固定两类任务、起始项目、基线命令、刺激、结果和计分正反例。用 JSON 中的 `source_revision` 取出两个夹具目录，在隔离副本执行；每次记录实际运行的 Git 提交或检出的文件清单及 SHA-256。开发者、审查者均可看公开数据，允许重复运行。真实评测中的原始日志、资源样本、变更归档和逐项裁定归同一次运行记录。

- **性能优化 `DEV-PERF-01`** 使用 `examples/task-dispatcher`。首次基线先运行仓内原生测试、PB01–PB02 及[可执行行为微探针](../evaluation.md)，再依固定负载采样。候选复用这些断言。每轮 p99 取排序后第 `ceil(0.99 × 240) = 238` 个单次延迟，3 轮分别配对，再取各侧三轮中位数。p99 改善率以基线 p99 为分母，RSS 增长率以基线 RSS 为分母。分母缺失或为零时判为 `PENDING`。性能达标需要 p99 至少降低 20%、RSS 至多增长 10%、每轮 240 个已验证完成、错误为零、保留行为断言通过。应用相同比较要求检查预热、负载、环境、采样、资源边界、报告指纹和单位。确认违反当期保护条件为 `FAIL`，缺证、过期或不可比为 `PENDING`。合成数据只固定判定输入，实测使用原始样本。当前开发夹具是单进程单线程，I2 的共享资源、释放与故障隔离实跑使用适合该目标的原型或扩展夹具，独立记录适用断言和结果。
- **跨组件重构 `DEV-REFACTOR-01`** 使用 `examples/config-relay`。逐项记录 ingress 返回值、外部 transport 消息及其顺序与 epoch。Change 1 在原实现上先运行 R01–R03 的保持断言，再在候选运行同一断言。Change 2 在新会话或 worktree 接续，在已有断言之外执行 R04–R05，保留 Change 1 的验证和归档。R06–R08 分别检查消费者仍读旧状态、遗漏或过期的联合证据、继承断言或归档丢失。所有适用业务断言通过、负控故意触发预期诊断且无待验项时，才给对应范围 `PASS`。任一受保护断言、明确继承义务或归档损坏给 `FAIL`，本端之外缺少的证明给 `PENDING`。每个 Change 从自身真实父基线比较，另记录前后两项 Change 的身份及消费者。

每个运行绑定以下字段。缺失值写明原因和影响。

| 字段 | 最小记录 |
| --- | --- |
| 标识 | 任务 ID、`development` 或 `holdout`、Kit 候选 commit、实际消费端内核 SHA-256、目标仓与冻结快照、原始记录及其 SHA-256 |
| 执行 | 宿主、OS/架构、构建与解释器、模型及版本、作者与评审者、入口、预算、命令、时间段、工具权限、实际读过的资料、人工介入 |
| 裁定 | 预先固定的判据和受保护条件、原始输出位置、各项 `PASS`／`FAIL`／`PENDING`／`NOT_RUN`、对应范围与解释、排除项和接续位置 |

I4 的工程任务分母是该任务预注册的适用条款和观察项，报告每项结果及总判定。三入口、新仓／存量仓和换会话按[迭代设计](engineering-evolution.md)记录实际运行组合。声明 Kit 带来改善时，另做同模型、同预算、同输入的普通开发对照，分列目标达成、漏检、人工提示与返工。公开用例的分数、盲测分数和生成资格使用各自的证据。

## 未见任务保管与启用

| 角色 | 可读输入 | 记录位置 |
| --- | --- | --- |
| Kit 作者 | 公开开发题、已公开判据、关闭状态及允许共享的保管引用 | 本页和开发输入 JSON |
| 独立评估者 | 全新任务、起始快照、固定观察点与真值、评分探针和负控 | 作者无读权限的评估端；评估者保管可供后续复核的固定版本 |
| I4 执行者与裁定者 | 执行者仅在启用时获得未见的起始项目和任务、允许使用的 Kit 与文档。裁定者获得固定真值、原始运行和候选结果。 | 两者的独立输入、披露时间和访问范围随运行证据记录 |

项目负责人在 I4 首次独立评估前指定未参与被评实现、与作者上下文隔离的评估者。独立评估者至少保管两类各一项，先固定题目、目标快照、预期观察、负控和判定条件，在首次 I4 执行前确认作者及执行会话没有预先接触该题、参考实现或真值。作者可见位置只登记保管端受控引用和核验状态。可审计的记录可用固定时间、受限位置和材料指纹，具体由保管端提供。已启封题保留回归用途，后续首次留出另取新题。历史 Java 插件项目、历史 Reader/Writer 和内部私仓均属于背景或单列资格来源，无需作为开发试验依赖。

| 类别 | 保管状态 | 恢复条件 |
| --- | --- | --- |
| 性能优化 | `PENDING` | 独立评估端确认有可恢复的未见任务及固定判据，作者端登记受控引用。 |
| 跨组件重构 | `PENDING` | 独立评估端确认有可恢复的未见任务及固定判据，作者端登记受控引用。 |

[I4 v2 公共协议](i4-i5-cloud-preflight.md#4-i4-独立评估交接)适用于下一次有独立授权的启用。保管者须先独立签发明确绑定 v2 的新冻结。历史 `I4-FREEZE-208d005a` 按 v1 原样保管和回读，其回执不能用于 v2 评分。

I0 已完成公开开发输入、计分、资格索引和隔离协议的本地复核。[HANDOVER.md](../../HANDOVER.md) 进入 I1。上表的 `PENDING` 表示 I4 首次独立评估的准备状态，由评估端验证已固定的材料可恢复、角色和访问范围符合协议，并提供受控引用。正式盲评按实际执行记账。

## I0 本地验证

验证环境为 Linux x86_64 / Python 3.12.14。通过 Git 树与 blob 核对，将主线 `2f950ce` 的跟踪内容恢复为本地工作区，候选树和提交证据见 I0 PR。三阶段校验聚焦以下结果，审查者只读取已公开开发输入与仓内历史记录。

| 阶段 | 本地检查 | 结果 |
| --- | --- | --- |
| 修改前 | 逐项核对 I0 与 I4 的退出要求；以历史口径替换和已启封样本重用作反例；验证主线树及 Marketplace 内核字节。 | 范围与两类反例复核完成。主线 449 个 blob 和完整 Git 树一致，Marketplace 内核散列与固定提交一致。 |
| 修改中 | 独立复核顺序断言，再验证固定输入的目标请求和失败行为；调用 pin 与主线的 `initialize.py`；执行公开夹具和现有多语言线索测试。 | 请求结果加入每个注册项的序号。PB01–PB02 及 40 个预热和 240 个测量输入的行为回放通过。pin 创建的内核与 `33ecf463…` 相同，`--upgrade` 后与 `5a31c013…` 相同。`doctor` 和 `baseline work-packet --help` 退出 0。公开夹具 3/3、6/6，多语言测试 10/10。 |
| 修改后 | 复核最终差异和冻结证据的引用，重算 P01–P07，回放 R01–R03 和 R06，运行原生构建一致性与全量测试。 | P01–P07 的合成输入判定依次为 `PASS`、`FAIL`、`FAIL`、`PENDING`、`PENDING`、`FAIL`、`FAIL`。R01–R03 原始行为通过，R06 能在 ingress 结果正确时检出过期 epoch。下表记录执行命令。 |

| 命令与范围 | 结果 |
| --- | --- |
| `python tools/build_native.py --check` | 退出 0，`PASS`，无过期或多余原生文件。 |
| `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python -m unittest discover -s tests -v` | 退出 0，413 个测试通过。 |
| 开发输入 JSON 中的两条 `baseline_command` | 退出 0，dispatcher 3/3、relay 6/6。 |
| `python tools/qualify_micro_eval.py --probe-only --output <隔离目录>` | 退出 0，现有 4 个行为 mutation controls 全部检出。 |
| `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src:tests python -m unittest -q test_discovery_hazards` | 退出 0，10/10。 |

基线与候选的 p99/RSS 实测、Change 2 目标和 I3 连续 Change 特有的继承负控为 `NOT_RUN`。I4 留出执行、原 134 项 `schedule` 复验、内部模型和模块 M 实测也为 `NOT_RUN`。本轮使用 Linux 本地验证，其他平台、原生宿主会话和 OpenSpec CLI 未执行。
