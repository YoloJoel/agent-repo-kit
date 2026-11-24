# 本地自主研发模型分工与质量验证要求

本文件规定交接后本地 Claude Code 自主研发的模型分工、三阶段独立校验红线与诚实证据规范。

---

## 1. 本地模型与工具分工（零 GPT 依赖）

| 角色 | 指定模型 / 工具 | 职责与权限边界 |
| --- | --- | --- |
| **主要开发与作者** | **`DeepSeek V4.1 Flash`** | 负责需求实现、代码修改、单测编写、微基准/实验中的生成作者、`behavior-compile` 草稿撰写与根据审查意见修复问题。 |
| **独立架构与质量审查者** | **`GLM 5.3`** | 负责修改前/中/后的架构合规审查、Spec 独立盲读（`readback`）、语义等价性审查与质量验收。**严格禁止直接代作者修改源码或 Spec！** |
| **并行审查与反例构造** | **Subagents / Teammates** | 充分用于并行独立审计、构造可破坏当前实现的边界反例（counterexamples）、孤立上下文盲测读者与多视角核查。 |
| **最终工程验证依据** | **本地确定性测试** | `python3 tools/build_native.py --check`、`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v`、`tools/qualify_*.py` 与 GitHub CI 8 项检查。 |

> **零外部依赖原则**：所有研发、审查、盲测与日常业务仓流程必须完全能在内部模型（`DeepSeek V4.1 Flash` / `GLM 5.3`）与本地 Python 3.11+ 下闭环，**严禁把 GPT 或任何外部闭源模型服务作为必要条件**。

---

## 2. 三阶段 × 每阶段不少于三次独立校验规范

每个重要变更（代码、工作流、Spec、实验协议变更）必须完整保留**修改前、修改中、修改后**三个阶段的独立校验记录，**每个阶段至少三次独立检查**：

### 阶段一：修改前（Pre-change，>= 3 次独立检查）
1. **架构与需求边界审查（`GLM 5.3`）**：核对目标改动是否符合 [PRODUCT-GOAL.md](PRODUCT-GOAL.md)、`AGENTS.md`、`openspec/specs/toolkit/spec.md` 与 [DECISIONS.md](DECISIONS.md)，确认不与已合入功能重复。
2. **反例与风险假设构造（独立 Subagent）**：在写代码前预设至少 2–3 个可证伪的失败反例或边界场景（如根路径 `["."]`、空仓、外部命令缺失、未声明维度等）。
3. **基线确定性快照（本地命令）**：记录修改前 `git rev-parse HEAD`、运行 `build_native.py --check` 与受影响模块/全量基线测试作为对照基线。

### 阶段二：修改中（Mid-change，>= 3 次独立检查）
1. **约束合规性检查（`GLM 5.3`）**：确认运行时零外部第三方依赖（仅 Python 3.11+ 标准库）、未破坏 CI 版本锁（`0.4.0-rc.13` 除非专门执行 `ARK-BL-009`）、未手改 `skills/` 生成物。
2. **对抗性边界审查（独立 Subagent）**：针对阶段一构造的反例与新增代码分支，独立构造破坏性输入或竞态/重入用例进行压力审视。
3. **增量确定性验证（本地命令）**：对新增/修改逻辑跑通定向单元测试、静态编译与 `build_native.py` 同步检查。

### 阶段三：修改后（Post-change，>= 3 次独立检查）
1. **独立 Diff 与语义一致性审查（`GLM 5.3`，隔离上下文）**：审查者仅基于最终 `git diff`、当前 Spec 与测试证据独立给出 PASS/FAIL 结论；发现任何问题只出清单，由 `DeepSeek V4.1 Flash` 修复后重新提交复验。
2. **独立盲测或反例实跑复验（独立 Subagent）**：在隔离目录/副本中实际运行正反例探针（`qualify_micro_eval.py` / `qualify_behavior.py` / `qualify_source_facts.py`）或 Spec-only 盲读。
3. **全量确定性回归与分发校验（本地 + CI）**：
   - `python3 tools/build_native.py --check` → `PASS`
   - `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v` → 全部通过（记录精确通过数与 `skipped` 数，不得隐藏跳过项）
   - 若涉及打包或初始化，核对 wheel 与消费端 `hack/ai/ark.py` SHA-256。

---

## 3. 审查者隔离与不可代改红线

- **作者与审查者分离**：`DeepSeek V4.1 Flash` 与 `GLM 5.3` 不得共享“已看源码的同一推导上下文”来进行 Spec-only 盲读裁定。
- **审查者不得代改代码**：`GLM 5.3` 或审查子代理发现缺陷后，只能输出问题位置、复现条件与违反原则；必须交回 `DeepSeek V4.1 Flash` 修改并由审查者对新快照复验。

---

## 4. 如实记录要求（反虚报清单）

每次实验、审查与交付记录必须原实保留以下字段：
1. **模型真实身份与版本**：例如 `DeepSeek V4.1 Flash`、`GLM 5.3`（不得用模糊别名遮盖）。
2. **上下文隔离情况**：如实标明 `separate-subagent-process-boundary-shared-host` / `same-agent-separate-pass` / 独立工作目录，不得把文件分离吹嘘为 OS 沙箱隔离。
3. **真实执行命令、退出码与时间戳**：记录完整 `argv`、`cwd`、`returncode` 与耗时（不得把缺失成本填为 `0`）。
4. **输入与产物 SHA-256**：记录源码提交、Spec、草稿、预测与裁定文件摘要；未运行项必须标为 `NOT_RUN` 或 `PENDING`。
