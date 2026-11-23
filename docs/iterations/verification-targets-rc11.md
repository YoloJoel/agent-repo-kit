# rc.11：验证范围与常规保留决策

`baseline spec-status` 之前只检查已提升且仍存在的 Requirement；没有目标时，空 findings
使局部 `verification_status` 显示 PASS。整体 handoff 仍为 PENDING，但这个局部标签不实。
现在零目标明确返回 PENDING，并报告 `verification_requirement_count` 与检查范围。
整仓 onboarding 的映射检查也报告真实目标数；零目标不伪造一条“缺失映射”。该范围仍
检查尚未提升的当前条款。已有非空映射继续按原规则评估，其他 scope 的 Requirement
不补足当前契约范围。原生 REMOVED／RENAMED 元数据不是当前条款，不能提升为新承诺，
也不能增加评估数量；此前已提升但现已删除的条款仍为 FAIL。映射通过不表示断言充分
或测试已执行。

默认流程直接说明：用户已授权的当前行为任务中，Agent 可以对源码已核实的常规行为
记录自己的 preservation reasoning 并继续；真实产品分歧、已接受契约冲突和缺陷仍需
明确处置，不能编造 human approval。这项澄清不授权自动保留错误行为。

修复仅依据通用空集合反例和决策边界，不修改冻结的公开工程候选或验收答案。
源码、wheel、原生安装与独立复核的最终结果由实际执行记录和对应 PR 报告；这些工程
结果不构成完整行为基线或实际 DeepSeek 生成资格。
