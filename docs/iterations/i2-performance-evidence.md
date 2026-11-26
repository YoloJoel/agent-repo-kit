# I2 性能、资源与隔离验收

从 `197a14834266e275d60094e0d0fa9dfd6868bb89` 开工。该提交合入 [I1 PR #63](https://github.com/YoloJoel/agent-repo-kit/pull/63) 经设计者独立批准的 `c00b5203b3641ea931286d18ef853275c64a199e`。接手时 GitHub 无已有 I2 分支或开放 PR。[ADR-0006](../adr/0006-project-performance-agreements.md) 更新 ADR-0005 的分发决定，现行 Toolkit Spec 包含 `REQ-PERFORMANCE-001`，增量已用原生命令[归档](../../openspec/changes/archive/2026-11-26-i2-performance-evidence/proposal.md)。本页记录作者本地候选验证，设计者复审待进行。

## 实现与判定

项目决定适用接口、共享依赖、服务工况及门槛。可选的 `policy.performance_contracts` 映射现行承诺，普通 Change 按实际差异命中相关配置和路径。专项入口在行为计划引用实验，经过同一 `ready`、`delivery`、`check` 运行链路。`ready` 的相对指标原始结果绑定经确认的原版、固定输入和采集定义，`delivery` 追加候选原始结果。仅有绝对门槛时可只采候选，原有业务特征验证照常运行。

必需的绝对与相对门槛分别裁定。基线已违约时，报告保留对应门槛和值。采样口径或指纹不匹配时，受影响的裁定待证。完整输出、状态隔离、资源释放和重入、故障后邻域进度分别出具观测结果。拟议门槛通过原生 delta 和绑定旧、新协议哈希的 Accepted ADR 决策，活动期间保持现行映射。归档后复验允许同步已经批准的映射。

## 中性夹具与复算

自建夹具有两个服务域，一个容量为一的共享池，每轮投递 60 项固定业务。采集程式分别记录批次耗时、完成业务量、错失业务数和每轮域断言。优化复用静态计算结果。故障和资源探针独立注入耗尽、释放后重入、单域失败和邻域访问。原版与候选均预热一轮、实采四轮，使用相同的机器、解释器、负载和限额。分布式故障、生产工况与候选的通用性能收益未纳入此夹具。冻结记录中，批次 p99 从原版约 208.8 ms 降到候选约 4.7 ms，绝对时限为 60 ms。漏工作版本约 2.3 ms，但未交齐 60 项，因此被拦截。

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
