# 最终产品目标与核心架构原则

## 1. 最终产品定位

> `agent-repo-kit` 是一个面向存量与新建软件仓库的 AI 工程基础设施，通过标准化的知识模型、工程工作流、Agent Skills、质量约束和验证机制，使 AI 能够持续参与软件理解、架构演进、代码变更和质量保障，并让整个过程可追溯、可审计、可验证。

核心生成思想是：**Behavior-oriented Generation（面向可观察行为的生成）**。

---

## 2. 八项不可缩减的核心原则

1. **以可观察业务行为为核心组织知识，而不是简单以文件、类、函数组织**
   - 知识单元按可观察输入、前提条件、决策分支、状态变化、外部副作用、异常传播与可观察结果组织；文件/函数仅作溯源锚点。
2. **区分当前行为、历史基线、缺陷、推断和未知事实**
   - 严禁把未核实的推断、缺陷行为或拟议设计写成当前有效承诺；未明事项必须显式保留 `unknown` / `PENDING` / `defect`。
3. **Spec 必须完整、自足、可独立推导和验收**
   - 独立读者在**不看源码、不看测试、不看作者自评**的前提下，仅凭当前 `openspec/specs/` 即可推导出相同刺激下的预期行为与边界条件。
4. **作者自审不能替代独立验收**
   - 作者（或作者同上下文自检）只能用于发现草稿明显问题；正式语义裁定（`readback`）、架构与质量审查、产品验收必须由隔离上下文的独立审查者/读者完成，且审查者不得直接代作者修改实现。
5. **工程校验与业务语义正确性必须分开**
   - `ark check` / `ark baseline behavior-status` / `unittest` 只能证明可确定的结构、哈希绑定、命令执行与反例不通过等工程事实；不能把“脚手架通过”、“格式 PASS”、“REQ 文本匹配”或“命令行退出 0”宣称为业务语义正确或等价。
6. **支持 OpenSpec、其他 Skills 和直接对话等不同开发入口**
   - 默认用户入口仅暴露两个接入 Skill（`initialize-repo` 与 `baseline-repo`）。日常开发不绑定私有 `deliver-change` 或手写 `ark.json`，业务仓无需依赖 GitHub/托管 CI 即可本地完成全部校验。
7. **支持换 Agent、换会话、换 worktree 后持续接续**
   - 通过仓内规则、`.ai/runtime/behavior-tasks.json`、Change 锚点、checkpoint 与确定性指纹，支持跨会话、跨分支/worktree、跨工具（Claude Code / Codex / OpenCode）无歧义接续。
8. **允许内部模型独立完成研发，不依赖 GPT 或外部模型服务**
   - 工具包自身与业务仓日常工作流都必须能在内部模型（如 `DeepSeek V4.1 Flash` + `GLM 5.3`）下独立闭环，不得把 GPT 或任何外部闭源模型 API 作为必要前置条件。

---

## 3. 工程与诚实性红线（来自 `AGENTS.md` 与 `openspec/specs/toolkit/spec.md`）

后续任何修改与研发报告必须严格遵守以下红线：

- **禁止零依赖破坏**：运行内核 `src/agent_repo_kit/core.py`（及打包后的 `skills/initialize-repo/scripts/engine.py` / 消费端 `hack/ai/ark.py`）只能使用 **Python 3.11+ 标准库**。
- **禁止手改生成物**：根 `skills/` 与 `.claude-plugin/` 中的同步产物必须通过 `python3 tools/build_native.py` 从 `src/agent_repo_kit/assets/skills/*/WORKFLOW.md`、`core.py` 与资源生成，并以 `python3 tools/build_native.py --check` 校验。
- **禁止破坏消费端已有资产**：保留业务仓人工规则、已有 OpenSpec 原生文件/ID、自定义配置与脏文件。
- **禁止虚假 PASS / 虚假认证**：
  - 不得将脚手架或微基准冒烟（`examples/task-dispatcher`）报告为语义基线达标（`schedule >= 121/134`、`circuitbreaker` 留出仓、模块 M）；
  - 不得将文本/正则 `REQ` 匹配当成测试断言质量；
  - 不得将未运行、跳过的检查（`NOT_RUN` / `skipped`）或缺失工具链环境宣称为 `PASS`；
  - 不得将 Hook JSON 配置存在宣称为宿主已加载或可信拦截；
  - 任何工作流或 Hook 都不得造成无限 Stop/Continue 死循环。
- **冻结历史证据不可篡改**：`docs/evidence/quality-repair/` 中的历史实测 JSON/log 属于冻结档案，不得事后改写或覆盖以美化旧成绩。
