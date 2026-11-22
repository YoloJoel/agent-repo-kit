# rc.5 通用流程迭代

本轮使用真实消费者的脱敏摘要归纳故障类别；不要求私有完整问题答案进入开发或生成上下文。
具体 50 项可以继续保留在独立验收端。公开验证不能证明这些私有问题全部关闭。

## 实施与退出条件

| 工作 | 修改 | 退出条件 |
| --- | --- | --- |
| 重复证据 | 可选 evidence_catalog；仅合并完全相同的锚点 | 展开等价、不同解释不合并、修改失效、旧快照保留 |
| 重复回读填写 | 冻结预测/裁定到显式 unit/question/Scenario 绑定 | 完整决定条件、类型、来源与实际 Scenario hash 保留，过期/伪造不可关闭 |
| 无进展循环 | next --record；发现去重；验证债务独立归类 | 默认只读，重复观察提示真实下一步，不超时放行，不把缺断言当作改写 Spec |
| 原生交付 | 默认冻结前 strict 校验；重排本仓 11 条过长 Requirement | 保留原 ID/既有 Scenario，条件仍在 Spec，真实 strict 通过 |
| 跨类型试跑 | 新上下文在另一类小仓执行最终安装 bundle | 源码/测试不修补，验收答案隔离，保留首次问题和默认修复，冻结后只读评分 |
| 分发 | source/wheel/vendored、Claude 安装升级与 CI | 同一 payload 与安装版本/固定提交/字节一致，通过后合并 |

## 兼容与语义边界

原有行内证据和手写 acceptance_cases 仍可读取。catalog 不支持覆盖或引用链；同一行不同
解释仍是不同观察。behavior-compact 是无损转换，不自动刷新审阅。快照保留展开事实和
原始紧凑写法。behavior-bind-readback 只复制已冻结且当前的观察；明确关联和语义充分性
仍需实际审阅，工具不推断源结果。手写 case 不会被自动覆盖。工具不运行产品测试。

默认流程引用这些帮助命令，减少重复填写；不引入第二份业务事实清单。原生 strict 只验证
原生格式；找不到 CLI 保持 NOT_RUN。全范围静态缺口、断言映射和实际执行分别报告。

新试跑由独立上下文先创建原始仓和验收事实。生成者只收到原始仓与安装 Skill，验收答案
在产物冻结前不进入生成/实现上下文。试跑使用另一类型的小型合成样本，不能替代消费者
本地同 revision 的独立复验或大仓受控对比。宿主共享文件系统，隔离是流程边界。

## 已执行工程资格

- 源码与隔离 wheel 各 272 项测试通过，其中 14 项新增 authoring/progress 回归。
- wheel 38 个资产逐字节一致，未打包字节码；试跑 21 个安装文件与发布候选一致。
- 保留 23 个既有 Requirement ID 和 58 个既有 Scenario 的原文；11 条过长前言的决定条件
  保留在同一 Spec 的条款/新增 Scenario 内。OpenSpec 2.0.0 strict 实际通过，无警告。
- Claude Code 2.1.322 实际新安装、rc.4 → rc.5 插件升级和消费者 vendored runtime 升级通过。
  Marketplace 固定 payload 提交 `07c568ded0f6413bbed6c7464efee7cde05c06a4`。
- 证据：[工程资格](../evidence/quality-repair/rc5-verification.json)、
  [原生安装升级](../evidence/quality-repair/rc5-claude-install.json)。Claude 模型会话未执行。

独立默认试跑仍在执行，冻结后另行验收；没有结果前不声明其质量通过。
