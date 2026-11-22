# rc.7：修复检查器误拦截

rc.6 的完整默认流程和独立验收已冻结，原候选保持 PENDING/PARTIAL。该试跑还暴露了三类
可确定的工具识别问题；本轮先修通用规则，避免要求消费者为工具限制改动原测试或诊断文本。

| 问题 | 修复与保留的约束 |
| --- | --- |
| Python 上下文管理器断言未识别 | 识别完整 unittest assertion context 及其 body；拒绝 header、调用片段、字符串样例和缺行引用；不证明断言相关性或实际执行 |
| 错误字面量中的 must 被当作新规范条款 | Markdown code masking 保留位置及原始引用；仅以正文规范词识别义务；THEN 中的字面结果仍完整参与回读；不能用 code 中的 SHALL 冒充缺失的规范正文 |
| 新空 .gitkeep 被当作产品行为变更 | 仅豁免 configured Spec root 下新建、空、非可执行且未显式映射 behavior 的 marker；其他未知文件、其他目录、非空内容、既有内容/模式变化继续要求范围关联 |

这是验证逻辑修复，没有将某个消费者的输出格式或具体业务答案写进工具。源行为缺陷、
缺少持久断言、Spec 遗漏和宿主 trust/loading 未观察不会被自动关闭。

默认工作流和分析提示文本沿用已测试的 rc.6；rc.7 更新运行内核及版本分发。
验证使用通用正反例、完整源码/wheel 测试、原生安装和冻结候选的独立副本。
副本结果是验证器回归证据，不冒充新一轮默认生成或改写 rc.6 的原始评分。
完整私有消费者复验和人工 baseline 同条件对比仍待本地执行。

## 实际验证

源码与隔离 wheel 各 291 项通过（含 10 项新回归），wheel 38 个资产逐字节一致、无字节码。
OpenSpec 2.0.0 strict 通过。实际 Claude Code 2.1.322 新安装、rc.6→rc.7 和 rc.3→rc.7
直接升级通过，插件、Skill 文件、vendored runtime 与人工指令保留均核对。未执行模型会话。

在相同冻结输入的独立副本上分别调用旧/新验证器，三类误拦截消失，真实缺断言仍 PENDING。
原冻结候选无变化；副本中 101 个 Spec/Baseline/源码/测试/原说明文件逐字节不变。
由于副本仍保存 rc.6 安装元数据，新验证器如实提示版本未升级；该对照不冒充安装升级或
新一轮生成。安装升级由上面的原生隔离环境独立验证。完整 onboarding 未被宣布 PASS。

证据：[工程与同输入回放](../evidence/quality-repair/rc7-verification.json)、
[原生安装与直接升级](../evidence/quality-repair/rc7-claude-install.json)。
