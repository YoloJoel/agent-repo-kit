# I2 性能、资源与隔离验收

从 `197a14834266e275d60094e0d0fa9dfd6868bb89` 开工。该提交合入 [I1 PR #63](https://github.com/YoloJoel/agent-repo-kit/pull/63) 经设计者独立批准的 `c00b5203b3641ea931286d18ef853275c64a199e`。接手时 GitHub 无已有 I2 分支或开放 PR。[ADR-0006](../adr/0006-project-performance-agreements.md) 更新 ADR-0005 的分发决定，现行 Toolkit Spec 包含 `REQ-PERFORMANCE-001`，增量已用原生命令[归档](../../openspec/changes/archive/2026-11-26-i2-performance-evidence/proposal.md)。本页记录作者本地候选验证，设计者复审待进行。

## 实现与判定

项目决定适用接口、共享依赖、服务工况及门槛。可选的 `policy.performance_contracts` 映射现行承诺，普通 Change 按实际差异命中相关配置和路径。专项入口在行为计划引用实验，经过同一 `ready`、`delivery`、`check` 运行链路。`ready` 的相对指标原始结果绑定经确认的原版、固定输入和采集定义，`delivery` 追加候选原始结果。仅有绝对门槛时可只采候选，原有业务特征验证照常运行。

必需的绝对与相对门槛分别裁定。基线已违约时，报告保留对应门槛和值。采样口径或指纹不匹配时，受影响的裁定待证。完整输出、状态隔离、资源释放和重入、故障后邻域进度分别出具观测结果。拟议门槛通过原生 delta 和绑定旧、新协议哈希的 Accepted ADR 决策，活动期间保持现行映射。归档后复验允许同步已经批准的映射。

## 中性夹具与复算

自建夹具有两个服务域，一个容量为一的共享池，每轮投递 60 项固定业务。采集程式分别记录批次耗时、完成业务量、错失业务数和每轮域断言。优化复用静态计算结果。故障和资源探针独立注入耗尽、释放后重入、单域失败和邻域访问。原版与候选均预热一轮、实采四轮，使用相同的机器、解释器、负载和限额。分布式故障、生产工况与候选的通用性能收益未纳入此夹具。初次审查头的批次 p99 从原版约 208.8 ms 降到候选约 4.7 ms，绝对时限为 60 ms。漏工作版本约 2.3 ms，因未交齐 60 项而被拦截。[初次冻结样本](https://github.com/YoloJoel/agent-repo-kit/tree/9abc817d7debc3fdad8abaa5eb2f514c8472e704/docs/evidence/engineering-evolution/i2-performance)保留在审查头，当前工作树的样本为下面的复验结果。

| 证据 | 覆盖 |
| --- | --- |
| [qualification.json](../evidence/engineering-evolution/i2-performance/qualification.json) | 直接和普通 Change 的真实采集。原版已越绝对时限，候选满足绝对及相对门槛。跨负载、统计边界、吞吐分母、采样不足和过期采集定义为 `PENDING`。漏做工作产生表观提速，连同超时限、资源泄漏、跨域串数据和故障传播均为 `FAIL`。独立文案执行零项业务检查。 |
| [absolute-and-approval.json](../evidence/engineering-evolution/i2-performance/absolute-and-approval.json) | 仅有绝对门槛时不采原版性能，旧时限可拦截业务断言全绿的候选。放宽前缺决策为 `PENDING`，精确绑定批准后通过。保留归档布局同步后同一实现的原始观测。业务仓测试模拟原生归档布局，自身 OpenSpec 增量另用原生命令归档。 |
| [threshold-currency.json](../evidence/engineering-evolution/i2-performance/threshold-currency.json) | 同路径变更试验阈值后相对比较待证，同时不影响另一条仍有可比证据的已接受合约。 |

在任一 Python 3.11+ 环境可离线验算法与证据摘要。此程序独立读取样本和判据，无需导入 Kit。

```sh
python tools/fixtures/i2-performance/recompute.py docs/evidence/engineering-evolution/i2-performance/qualification.json
```

重新采集通过模拟已安装 Skill 文件夹、vendored CLI 和一次性业务 Git 仓执行。下面的测试退出码与每个 CLI 实测结果分别记录，由测试校验。

```sh
ARK_I2_EVIDENCE_DIR=/tmp/ark-i2-review PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src:tests \
  python -m unittest test_performance_verification test_native_distribution -v
```

## 分阶段验证

本地环境为 Linux x86_64、Python 3.12.14、Node 24.22.3、OpenSpec 2.0.0。候选内核 SHA-256 为 `3bf8d92f66c75896f99af162d67038848fea33858233b3f717b6ed7b7e9bbc60`，完整 Git 提交与树记录在 I2 PR。

| 阶段 | 各自取得的证据 |
| --- | --- |
| 修改前 | 核对 GitHub 合入、批准头与实际 `main`。原 `main` 生成物通过 `build_native.py --check`。OpenSpec 2.0.0 离线严格校验现行 Spec 通过。原版复制安装后 `doctor` 可运行且没有协议 1。原版全量 441 项通过。 |
| 修改中 | 安装入口测试先定位夹具的原版审核范围和独立 README diff 问题，调整夹具后 14 项通过。`openspec validate i2-performance-evidence --type change --strict --json --no-interactive` 通过。生成一致性与 `git diff --check` 通过。作者在单独读样本的进程复算主指标与域断言。 |
| 修改后 | 全量 `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python -m unittest discover -s tests -v` 的 445 项通过，用时 345.208 秒。安装与性能用例 14 项通过，用时 69.693 秒。冻结证据复算通过 13 次主实验运行及附加的批准和阈值时效性对照。离线 wheel、初始化与消费者 `doctor` 通过，安装后内核字节一致。原生 I2 归档、现行 Spec 严格校验通过。`tools/qualify_openspec.py` 的两次原生 Change、归档后复验和故障注入均符合预期。生成差异与 `git diff --check` 通过。 |

未实测项保留为 `NOT_RUN`。包括生产和历史业务负载、原 `schedule` 134 项及私题、内部模型与模块 M、Windows/macOS、真实模型宿主、无 Git 存量仓性能契约治理、I3/I4/I5 与 Actions。此处为已知的自建开发夹具，I4 的独立未见任务另行保管和验证。发布资格沿用主线记录。


## PR 64 对照与证据复验

原设计者审查头为 `9abc817d7debc3fdad8abaa5eb2f514c8472e704`，修复和原始证据继续在 [PR #64](https://github.com/YoloJoel/agent-repo-kit/pull/64)。本节为作者本地复核，独立设计者复审待进行。

| 复查点 | 验收边界 |
| --- | --- |
| 契约沿用 | 已登记的契约从 Git 接受历史解析。较晚的行为锚点以及显式较晚比较点均不能覆盖旧门槛。通过批准并归档的新协议可供下一 Change 使用，既有原始采样收据仍能验证。 |
| ADR 授权 | 公开的默认/显式 `delivery` 和普通 `check` 共用首次 Accepted 内容的校验。保留新 ADR 正例及 Accepted 文本被改后的拒绝。 |
| 专项冻结 | `ready` 为绝对门槛也留下一份可验证协议。改宽绝对门槛、移除相对门槛、撤掉专项或删除已提交收据均保留待证。 |
| 原生采集器 | 依据 `check.cwd` 检查直接 argv 可识别的项目内文件。未列入 `inputs` 的直接脚本不可开始采样。修改已绑定的采集定义或协议会使比较待证。 |
| 映射与改名 | 双向跨界改名在工作区和提交后均验证两端。保留同范围改名和独立文案零次压测。 |
| 关闭证据 | 完好收据经复算后交原生归档。候选样本缺失、摘要变化，以及摘要匹配但重算结论变化，均阻止关闭。 |
| 资源约束 | 持有资源期间经公开服务入口发起竞争，确认耗尽；持有操作返回后经同一入口检查重入。只在发生竞争后漏释放的版本正常完成 60 个常规工作单元，但仍触发资源断言。 |

复算使用上文同一命令。新的样本记录每轮竞争是否耗尽和是否重入。一旦发现冻结输入过期，记录指纹差异，采集器保持未执行。运行 ID 和摘要保存在每个冻结 JSON 中。

| 阶段 | 作者本地校验 |
| --- | --- |
| 修改前 | 核对开放 PR、分支、审查头、`main` 和已有证据。审查头生成文件一致。用审查头的实际安装入口重放三项控制，旧版分别遗漏绝对协议冻结、直接采集器绑定和关闭样本核对。原候选 445 项本地结果继续作比较记录。 |
| 修改中 | 安装入口九项定向检查通过。独立语法检查确认内核顶层定义唯一、分模块行数合规，生成器和差异检查通过。用更新后的离线程序复算初次记录以保留兼容。 |
| 修改后 | 全量 `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python -m unittest discover -s tests -v` 通过 450 项，用时 492.591 秒，包含 I1 原锚点及重命名回归。安装和性能用例通过 19 项，用时 180.046 秒。离线复算 14 条记录和批准/阈值对照通过。离线 wheel、生成物一致性、消费者 `doctor`、现行 Spec 严格校验、原生两次 Change 及归档后复验通过，故障负控按预期失败。差异检查通过。 |

环境为 Linux x86_64、Python 3.12.14、Node 24.22.3 和 OpenSpec 2.0.0。候选内核 SHA-256 为 `0dea6df0ff5820de9a7b36b1ea39c050e84ef30ab9ab937843e8852d88ccdd4c`。真实生产负载、跨平台与真实宿主、无 Git 存量仓性能契约治理、旧资格和 I3–I5 仍沿用 `NOT_RUN`。自建夹具用于开发验证，I4 独立留出仍按原流程。GitHub Actions 由 PR 头另行核对。
