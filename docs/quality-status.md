# 当前能力、修复进度与产品资格

当前公开 [Claude Marketplace 索引](../.claude-plugin/marketplace.json)固定到 `0.4.0-rc.16` 生产输入与审阅证据对账评估候选（`b821eff1a5b1c849ed1214e854a46663fd6fd36b`）。[#142](https://github.com/YoloJoel/agent-repo-kit/pull/142) 独立复审后合入；修复树全量 710 个 Python 用例在云端 Linux 为 709 PASS、1 ERROR（原版同样 AF_UNIX 权限受限），公开同字节单例另在 Mac 1/1 PASS，零 FAIL、零 SKIP。rc.16 版本与分发变更另有原生分发 11/11、OpenSpec strict、wheel 与真实 Claude Code 2.1.322 临时索引安装/升级验证；合成消费仓保留原冻结队列、人工资产及合法分批收据，旧无有效不可变收据的审阅保持 PENDING，重新审阅才恢复覆盖 PASS。全局 onboarding 仍 PENDING。此前 rc.15（`e182d2ee10be80e51775fa62c5ffe24db55f1cec`）的 [#140](https://github.com/YoloJoel/agent-repo-kit/pull/140) 修复 L2 导航与全局收尾门禁；历史 [rc.14 源码预发布](https://github.com/YoloJoel/agent-repo-kit/releases/tag/v0.4.0-rc.14) 的 Linux 全量 **673/673**、Mac 公开夹具 I4/I5 `SIM_PASS` 只对应其原评估版。Windows 实际业务仓、正式 I4/I5 未验证，本轮生产推广仍为 `FAIL_DO_NOT_PROMOTE`。

主线具有后续回读、分能力接续、可执行反例、`decision_hazards`、`challenge-packet`、`behavior-compile` 与精简生成主路径。安装与自检见 [README](../README.md)。rc.3 的真实消费者验收仅可作为明确子集的部分行为参考；评估收尾不表示主线已通过同范围消费者复验。
[I0 资格索引](iterations/i0-evaluation-baseline.md)记录 Marketplace、主线与实际消费者内核的识别方式，以及原 `schedule` 134 项、外部 24 题、工程任务、宿主和发布的证据来源。
本页记录产品能力及其验证范围。研发接力进度见 [HANDOVER.md](../HANDOVER.md)。旧 roadmap、acceptance 和迭代报告保留各自的历史范围。

主线已合入 `optimize-performance` 与普通 Change 的性能门禁。Linux 实测包括 [#73 的旧版升级和绝对预算](evidence/i5-marketplace-upgrade.json)、[#74 的相对配对及缺源](evidence/i5-marketplace-relative.json)，以及 [Claude Code 2.1.332 从临时 Marketplace 索引安装固定候选并核查缓存](evidence/i5-claude-marketplace-install.json)。宿主活模型发现和调用仍为 `NOT_RUN`，完整 I5 和发布资格未取得。上述历史宿主验收不覆盖当前 `rc.16` pin；资格保持 `FAIL_DO_NOT_PROMOTE`。

| 层次 | 当前候选具备的能力 | 不能据此声称 |
| --- | --- | --- |
| 发现 | 源码独立候选、Python AST，以及 C/C++、Java、TS/JS、Go 词法风险线索（#60）、发现对账和未知语言提示 | 所有入口、动态调用和运行变体都已理解 |
| 规范 | 完整 Scenario 内容绑定、决定前提、共享契约别名/条件对账 | 程序已证明自然语言充分性或同义词完整性 |
| 回读 | 冻结输入→预测→裁定、原轮次保留、当前轮次覆盖与时效 | 文件分开即上下文隔离；猜对结果即可推导 |
| 执行 | 实际断言行或 JUnit/ARK case 报告、required case、本轮绑定 | 命令退出 0 即行为正确；报告即语义充分 |
| 演进 | explain、局部证据失效、规则来源复核、显式跨仓快照 | 完整调用图、远端运行兼容或自动跨仓事务 |
| changes | 当前/目标区分、原始锚点、回归与目标、原生归档，外部 `flash` 在 `config-relay` 三入口分别执行两次相关 Change（#55） | 已完成内部模型及长期大仓验收 |
| 评测 | 成对输入协议、初稿/审计/修补分列、分母/成本/留出资格校验 | 已缩小模块 M 相对人工 baseline 的质量差距 |

[本次通用流程与退出条件](iterations/general-workflow-rc5.md)减少重复证据填写，保留冻结回读
来源并诊断重复检查；[rc.4 记录](iterations/post-skill-repair-rc4.md)保留此前真实仓未关闭项。
私有完整问题清单可留在独立验收端，不是继续通用修复的前置条件。

[rc.7 检查器修复](iterations/validation-recognition-rc7.md)处理冻结试跑暴露的三类误拦截。
rc.6 的原始候选及评分保持冻结；修复后复查使用副本，不能将新结果回写为原候选通过。

[默认基线到连续 Changes 的接续验证](iterations/native-archive-continuation-rc8.md)已在冻结合成候选的副本上通过限定范围验收，并发现、修复原生归档后历史审计持续过期的问题。原候选评分未修改，全仓缺断言和当前审计债务仍如实保留。

[rc.9 回读完整性与生成顺序](iterations/readback-integrity-rc9.md)修复原始草稿被误认为正式预测的门禁缺陷，保留有效局部案例与全范围缺口的区别。公开工程的弱生成/强验收接续试验未通过全范围资格，不能据此宣称达到人工 baseline 标准。

[八轮实施计划](iterations/quality-repair-program.md)规定每轮退出条件；
[执行记录](iterations/quality-repair-results.md)列实际结果与 36 项问题的剩余验收；
[协议和迁移](quality-repair-protocol.md)列命令、兼容变化和数据格式；
[评测协议](evaluation.md)规定生成质量与工程资格的不同验收。

产品目标仍是：面向存量与新建仓库的 AI 工程基础设施，以 Behavior-oriented Generation
支持持续理解、架构演进、代码变更和质量保障，并使过程可追溯、可审计、可验证。
当前候选改善上述过程和可确定缺口的检出；最终“达到人工 baseline”以同范围独立实测为准。

[rc.10 证据准备与绑定修复](iterations/authoring-friction-rc10.md)处理原始刺激、冻结条款选择、原文绑定与有界导航。rc.9 公开工程试验曾因环境故障中断；从持久化检查点恢复的接续结果必须单列，不能称为一次未中断实验或 rc.10 语义资格证明。

[rc.11 空集合验证状态](iterations/verification-targets-rc11.md)修复没有评估任何已提升 Requirement 却显示局部 verification PASS 的问题，并直接澄清已授权的常规当前行为记录无需重复等待 owner。当前候选仍未取得实际 Claude Code + DeepSeek V4.1 Flash 的生成资格。

[rc.12 有界生成试点](iterations/bounded-generation-pilot-rc12.md)与[rc.13 草稿质询与执行证据候选](iterations/weak-review-flow-rc13.md)引入了 `work-packet`、早置源码质询、`readback` 响应契约与 `baseline verify`。当时 Claude Marketplace 固定在 `0.4.0-rc.13`（`ed21df0`）；其在 `schedule` 切片上的两轮预注册弱模型生成试点判定为 `FAIL_DO_NOT_PROMOTE`。

主线后续合入（PR `#37`–`#53`）补充了局部已验证回读绑定、`outcome_fields` 预声明、JSON 路径诊断、跨模块联动视图刷新、`behavior-tasks` 分能力接续、`baseline verify --counterexamples` 探针、格式失配转 `PENDING`，以及阶段 0/1 工程落地（`examples/task-dispatcher` 微基准、`decision_hazards`、`challenge-packet`、`behavior-compile`、178 行精简主路径、`challenge` 阶段前置反例硬门禁与 `ClassDef`/装饰器 owner 推断修复）。PR `#44`（`c1d6f5b`）后在 `schedule` 上的受控复测仍未达到 `121/134` 门槛（实验组 `78/134`、`79/134`，对照组 `82/134`、`80/134`）；PR `#48`（`bdbae73`）后在 `examples/task-dispatcher` 上进行了双 `flash` 盲测冒烟（`4/8 entailed`，见 [phase1c-micro-eval.json](evidence/quality-repair/phase1c-micro-eval.json)），题干微调后 PR `#51`（`cf544ff`）外部双 `flash` 复测取得 `8/8 entailed`（见 [micro-eval-v2-flash.json](evidence/quality-repair/micro-eval-v2-flash.json)）。PR `#52`（`db64d0c`）后在公开仓 `dbader/schedule@82a43db` 的 24 题确定性可执行探针上完成外部双 `flash` 全仓盲测（两份独立副本均 `23/24 entailed`、`status: FAIL`，所有 24/24 行为与重入语义一致，仅 `S03` 因题干写法出现 `["j2", "j1"]` vs `["fn2", "fn1"]` 命名差异，见 [schedule-phase1-flash.json](evidence/quality-repair/schedule-phase1-flash.json)）。PR `#54`（`397bda6`）完成了 `openspec/specs/toolkit/spec.md` 3 条长条款无损精简并通过 `openspec validate toolkit --strict` 零警告；PR `#55`（`0bfa0af`）在 `examples/config-relay` 隔离副本上由三个独立 `flash` 会话完成 `OpenSpec`、`Superpowers` 与 `Direct` 三入口连续两次演进变更及 4 项负向反例对照（均 `PASS`、`0` 误拦、零 `ark.json`/`deliver-change`，见 [phase2-three-entry-evolution.json](evidence/quality-repair/phase2-three-entry-evolution.json)）；PR `#56`（`701458f`）完成 `Claude Code 2.1.226` 真实插件发现/`SessionStart`、`.claude/settings.json` 与 `.codex/hooks.json` 有限 `Stop` 协议及跨 worktree/跨会话接续实测（`Codex CLI 0.169.0` 真实模型会话因外部额度耗尽未测、`OpenCode` 本机未安装，如实记录于 [phase2-live-hosts.json](evidence/quality-repair/phase2-live-hosts.json) 与 [compatibility.md](compatibility.md)）；PR `#57` 完成对留出仓 `fabfuel/circuitbreaker@f7f216c` 的外部双 `flash` 一次性启封盲测（两份独立副本分别取得 **`23/24 PASS`** 与 **`24/24 PASS`**，48/48 行为与重入语义零矛盾，上游源码与测试 100% 未改动，见 [circuitbreaker-holdout-flash.json](evidence/quality-repair/circuitbreaker-holdout-flash.json)）。内部 `DeepSeek V4.1 Flash` / `GLM 5.3` 复验及私仓模块 M `R1–R8` 对照仍未执行，当时生成资格保持 `FAIL_DO_NOT_PROMOTE`，Marketplace 仍固定在 `0.4.0-rc.13`。后续实施见[已批准的迭代设计](iterations/engineering-evolution.md)。此前[四阶段生成资格门槛](iterations/generation-efficiency-roadmap.md)及[阶段 1 技术方案](iterations/phase1-authoring-diet-design.md)保留作对照。
