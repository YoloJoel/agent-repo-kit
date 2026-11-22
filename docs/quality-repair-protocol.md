# 行为质量协议与迁移

rc.6 新增 `baseline behavior-view --document <inventory> --output <baseline>/<view>.md
--kind contract|cases [--unit <ID>] [--write]`。它要求当前已记录的行为审阅，允许显式验证缺口；
仅派生已声明字段，不批准保留范围或证明执行。新建支撑表使用该视图；原生/人工表保持原状，
迁移需实际审阅。管理区外人工内容保留，管理区内人工编辑不能被刷新覆盖。清单变化使视图
失效，刷新不能替代语义复查。检查忽略代码围栏中的示例和历史 raw 资产。

rc.5 增加可选 `evidence_catalog` 和 `readback_bindings`，保留 schema 1 行内证据/手写 case。
`baseline behavior-compact --document <inventory> [--write]` 只合并完整内容相同的锚点。
`baseline behavior-bind-readback --document <inventory> --id <round>` 从当前完整冻结回读
生成明确选择的 acceptance_cases；不会推断答案、覆盖手写 case 或刷新语义审阅。
`baseline next --record` 保存当前输入/发现指纹；连续不变时提示执行具体任务或记录真实阻碍。
默认 next 仍只读；验证缺口和 Spec 编写工作分列，任何诊断都不能豁免未完成证据。
详细边界和本轮资格见 [rc.5 迭代](iterations/general-workflow-rc5.md)。

以下为 rc.3 引入并继续保留的协议。

保留 schema_version 1 的旧记录可读性。缺少新证据的记录保持 PENDING，不自动补出审阅或执行。
现有仓升级后按 `baseline next` 处理受影响范围；保留已有 Spec、ID、ADR、原始锚点和历史。
runtime/Skill 更新使用原有显式 upgrade 和人工内容冲突流程，未更改全局宿主信任设置。

| 任务 | 命令 | 权威输入/结果 |
| --- | --- | --- |
| 当前待办 | `ark baseline next` | 从现有登记、Spec、审计和回读派生；不另建任务台账 |
| 独立发现 | `ark baseline discover` | 只读生产源码；原始候选状态 PENDING 是预期结果 |
| 发现对账 | `ark baseline discovery-record --document review.json --reviewer name` | 明确候选处置和来源；status 检查新候选与过期项 |
| 回读 | `ark baseline readback-open/predict/judge` | 见随包 baseline-repo/references/readback.md |
| 当前回读 | `ark baseline readback-status` | 当前活动轮次；`--id` 查看不可覆盖的旧轮次 |
| 查询 | `ark explain REQ-ID` / `ark explain BEH-ID` / `ark explain change-id` | 源码、Spec、断言、依赖、目标、ADR 引用、执行时效和缺口；只读 |
| 规则复核 | `ark rules record --reviewer name` / `ark rules status` | 已配置 artifact_rules 的源文件与规则内容同时绑定 |
| 跨仓快照 | `ark external record --document external.json --reviewer name` / `ark external status` | 仅显式本地绝对根与文件；不隐式联网、扫描整个外仓或归档外仓 |

跨仓映射示例：

```json
{"dependencies":[{"alias":"upstream","root":"/absolute/repository","files":["openspec/specs/protocol/spec.md"]}]}
```

同名文件用 `alias::path` 消歧。快照不可变，现行映射与外部文件变化使校验待审并改变交付指纹。
部署态、不可访问的外部消费者、移除/变更外部承诺仍需各仓原生 Change 和联合验收。

新执行协议：check 可声明 `case_report: {format: junit|ark-json, required_cases:[...]}`。
命令使用 `{case_report}` / ARK_CASE_REPORT 输出本轮报告；ARK JSON 还绑定 ARK_RUN_ID。
支持的 Python 命令自动记录实际断言行；复杂框架、并行子进程或其他语言使用原生报告。
behavior-plan 的 `observations: {check-name:[case-id]}` 指定每项保持/目标真正要求执行的观察。
旧 preserve fixtures 至少要求每个文件有断言实际通过，不能证明文件内所有分支已测试。
普通构建命令保持命令级契约。原测试命令语义不支持时保持待验，不静默换成推测命令。

Scenario 绑定新增完整块 name/sha256，包含 WHEN、THEN、表格和 fenced 输出，忽略 fenced 伪标题。
acceptance_cases 新增实际决定前提 premises。升级时重新审阅缺失的前提与场景，不能机械批量填 PASS。
共享 contract_catalog 负责明确别名和等价条件；未自动推断同义词。单元级过期保留无关单位统计，
新增未知文件仍使总体待审。老记录没有细粒度输入时保守失效，重新审阅后获得细粒度记录。

验收与恢复使用原生 Change。`explain` 不修改任何文件；`baseline next` 不自动循环执行，也不
要求用户逐批批准。source-audit 状态展示逐轮新增/重开/关闭和重复未解提示，帮助识别卡住原因。

运行器限制：源码扫描不是完整静态分析；断言行观测不是测试充分性；JUnit 的新路径不能阻止
执行器主动复制旧报告；reviewer 身份不能证明独立上下文。这些限制必须随实际成绩一起报告。
