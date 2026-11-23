# rc.10：证据准备、冻结条款选择与导航

本修订修复通用记录障碍，不证明生成质量达到人工 baseline。正在进行的公开工程试验
固定使用 rc.9；不能将它们的结果归给 rc.10。环境中断后，本实现从已合并 rc.9 重新
构建，并重新测试；中断前未保存的测试结果不计入本次发布验证。

## 行为变化

- Python 支持完整的比较条件与直接终止的抛异常分支作为断言语法候选。完整行范围、
  测试根目录与 required command 仍需满足。裸 helper 调用、单独 raise、片段仍不足。
  静态映射不证明调用可达或异常能传播；真实测试选择、实际结果和失配反例仍需验证。
- `baseline readback-questions` 复制已记录 source-case 原始刺激，保留稳定 ID 与同文
  多案例数量，可合并显式 Scenario 问题，不输出源码答案/锚点。`readback-open` 提前
  拒绝漏问；显式 `--allow-partial` 允许局部轮次，全范围保留冻结的遗漏及当前缺口。
- 读者可选择冻结路径、Requirement ID 与 Scenario 名。工具只复制冻结原文，保留
  原始选择和 typed prediction；错误选择失败，错误预测不会被修复。旧引文格式仍支持。
  引文、绑定和 source-case 对账统一使用真实文本与相同 Baseline 链接过滤规则；
  围栏输出和空白保留，注释中的伪 Scenario 不成为新义务。
- `baseline next --compact` 保留全量状态、总数与阶段计数，最多展示五个有界样例，
  并提供完整报告入口。这只减少展示量，不减少审核分母或改变完成条件。

## 验证状态

最终运行时 SHA-256 为 `5c2143ae1dc75a0747c995b40fcb9f3a6aa50815f582b3bc7d7b47f51f69119e`。
源码全套 316 项通过；安装后 wheel 全套 316 项通过，38 项包资源与源码一致且不含
缓存字节码。强模型独立复核 9 组对照及 38 项专项测试通过，三条原生 CLI 合成流程
完成行为绑定与 source-case 对账。初审发现的 Scenario 内 Baseline 行、隐藏 THEN 和
注释中的旧 Requirement ID 问题均已修复并重新验证；原始反例保留。

实际 Claude Code 2.1.322 全新安装与 rc.9→rc.10 升级通过，20 项 Skill 文件一致，
人工 AGENTS 指令保留；此项没有执行模型会话。详见
[原生安装记录](../evidence/quality-repair/rc10-claude-install.json)。
CI 状态由对应 PR 的实际检查单独报告。这些结果不构成生成质量或人工 baseline 等价证明。

完整职责覆盖、决定性前提与入口调用方向仍需源码审阅。公开工程只提供受限压力测试，
不等于实际 Claude Code + DeepSeek V4.1 Flash 生成验证。回执是记录一致性校验，
不等于签名、身份认证或 OS 沙箱。
