# 四阶段研发路线图与退出门槛

以仓库 [generation-efficiency-roadmap.md](../docs/iterations/generation-efficiency-roadmap.md) 为准，结合阶段 0–1 已合入提交核对如下。**所有阶段的原有退出门槛完整保留，严禁为了宣称完成而降低任何门槛。**

---

## 阶段总览与当前位置

```
[阶段 0: 已完成 PR #45] ──▶ [阶段 1: 工程已合入 #46-#48 | 质量门禁待验] ──▶ [阶段 2: 大仓与真实演进待验] ──▶ [阶段 3: 发布与模块化待办]
                                    ▲
                             当前交接断点在这里
```

---

## 阶段 0：质量诊断与微基准 —— 已完成（PR `#45` `ee8b0e8`）

- **已合入工作（严禁重做）**：
  - 统一四桶失分归因框架（`budget-or-unanswered`、`discovery-missed`、`state-reentrancy-error`、`spec-underdetermined`）。
  - 修复 `src/agent_repo_kit/__init__.py` 版本号漂移并加装一致性单测 `test_package_runtime_and_plugin_versions_match`。
  - 落地公开单能力微基准 `examples/task-dispatcher/` + `tools/qualify_micro_eval.py` + `tests/test_micro_eval.py`。
  - 定稿阶段 1 技术方案 [phase1-authoring-diet-design.md](../docs/iterations/phase1-authoring-diet-design.md)。
- **退出门槛复核**：
  - `build_native.py --check` 通过 ✅
  - 微基准 4 类变异探针全部检出且源码测试全绿 ✅
  - 文档明确当前未达标边界 ✅

---

## 阶段 1：生成机制重构 —— 工程已合入 `main`，生成质量门禁待验

- **已合入 `main` 的工程实现（严禁重做）**：
  - `discovery_scan` 风险线索（`state-mutation`、`callback-or-reentrancy`、`exception-side-effect`、`default-sentinel`）与 `work-packet` 的 `decision_hazards`（PR `#46` `907fdb6`）。
  - 单文件只读 `ark baseline challenge-packet`（剥离作者自评与 `source_outcome`）（PR `#46` `907fdb6`）。
  - 精简草稿编译器 `ark baseline behavior-compile`（PR `#47` `c407af7`）。
  - `baseline-repo` 主路径必读文档瘦身（1,632 行 → 178 行）、`_is_protected_output_path` 根布局写盘修复与三行枚举图例（PR `#48` `bdbae73`）。
  - 仓库已具备 L1（全仓能力地图 `coverage-record` + 七段入口 `entry refresh` + `policy.checks`）与 L2（分能力 `behavior-tasks` + `behavior-compile` + `challenge-packet` + `readback`，未升至 L2 保持 `PARTIAL`）基础设施。
- **阶段 1 剩余工作**：
  1. 修复 `tools/qualify_micro_eval.py` 中 `M1`/`M2` `fn` 返回值未定义与 `M7`/`M8` `raised_exception` 格式描述（见 `ARK-BL-001`），并用 `DeepSeek V4.1 Flash` + `GLM 5.3` 重跑微基准。
  2. （建议工程增强）在 `behavior-tasks finish --stage challenge` 中增加可执行反例探针前置门禁（`ARK-BL-002`）。
  3. 用 `DeepSeek V4.1 Flash`（作者）+ `GLM 5.3`（独立裁定与审查）在 `main` 上执行 `schedule` 切片对照实验、整仓测试与留出仓 `circuitbreaker` 一次性盲测（`ARK-BL-003`–`ARK-BL-005`）。
- **阶段 1 完整退出门槛（全部满足才算阶段 1 真正完成）**：
  1. 微基准冒烟通过（`8/8 entailed`，`0` 超时、`0` 漏发现）。
  2. `schedule` 切片双副本稳定 **`>= 121/134`**（且零硬冲突、完整记录时间/成本/孤立上下文模式）。
  3. `schedule` 整仓生成与 Spec-only 盲读通过。
  4. 在满足第 2、3 项之后，**一次性启封**留出仓 `circuitbreaker` 盲测通过（封存前不得提前偷看或针对其调优）。

---

## 阶段 2：真实大仓与持续演进 —— 待验收

- **核心工作**：
  - 冻结隔离业务仓模块 M（`R1–R8`）人工 baseline 对照与盲读评测（不看作者标签，分列事实错误、遗漏、不可推导、矛盾、外部待验和成本）（`ARK-BL-006`）。
  - 检验 L1 全仓薄导航 + L2 按需深度行为 Spec 在真实大仓中的日常增量演进。
  - 使用 OpenSpec、Superpowers（普通文档/计划格式）与直接对话三种入口，分别执行**连续两次相关业务变更**，检验原始锚点、行为保留、目标变更、归档同步与误拦率（`ARK-BL-007`）。
  - 完成 Claude Code、Codex、OpenCode 三类宿主的真实模型会话、Hook 加载/信任、有限 Stop（无死循环）与跨会话/跨 worktree 接续实测（`ARK-BL-008`）。
- **阶段 2 完整退出门槛**：
  1. 模块 M 达到可接受对标结论（由同范围独立实测数据证明）。
  2. 三类入口连续两次变更均低摩擦通过，日常演进误拦率与人工提醒成本可控。
  3. Claude Code / Codex / OpenCode 支持等级矩阵按真实运行态实测结果定稿（未实测能力不得混写为完全支持）。

---

## 阶段 3：正式发布与产品化 —— 待实施

- **核心工作**：
  - 解除 `FAIL_DO_NOT_PROMOTE`；在获得用户批准后同步更新 `.claude-plugin/marketplace.json` 固定提交、`plugin.json`、`pyproject.toml`、`core.VERSION`、`resources.json`，发布正式 `v0.4.0` GitHub Release 与 Tag，并验证原生安装/升级与离线 wheel 分发（`ARK-BL-009`、`ARK-BL-014`）。
  - 按领域拆分 `src/agent_repo_kit/core.py`（当前 7,136 行），同时通过 `tools/build_native.py` 维持消费端零依赖单文件 `hack/ai/ark.py` 与 `skills/` 打包一致性，并验证大仓性能（`ARK-BL-010`）。
  - 深化非 Python 语言（C/C++/Java/TS/Go）的结构化 `decision_hazards` 发现线索（`ARK-BL-011`）。
  - 整理历史 11 条 `openspec validate --strict` 长条款警告与遗留未关闭变更/Draft PR 清理（`ARK-BL-012`、`ARK-BL-013`）。
- **阶段 3 完整退出门槛**：
  1. 正式 Tag、GitHub Release 与 `.claude-plugin/marketplace.json` 固定提交完全一致，且原生安装/升级自检全绿。
  2. `core.py` 模块化拆分后，全量单测、CI 跨平台矩阵、wheel 安装测试与消费端 vendored 入口全部通过。
  3. 所有对外文档（`README.md`、`docs/compatibility.md`、`docs/quality-status.md`）与实际支持矩阵完全一致。
