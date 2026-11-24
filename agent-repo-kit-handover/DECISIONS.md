# 已确认的产品与技术决策

本文件汇总已由架构演进、ADR 与历史授权确认的关键决策，后续研发不得无故推翻。

---

## 1. 架构决策记录（`docs/adr/`）

| ADR | 状态 | 核心决策 |
| --- | --- | --- |
| [ADR-0001](../docs/adr/0001-separate-workflows-and-deterministic-runtime.md) | Superseded by ADR-0005 | 分离语义工作流（Skills）与确定性校验内核（Python 3.11+ 标准库）；JSON 配置避免外部 YAML 依赖。 |
| [ADR-0002](../docs/adr/0002-reuse-openspec-and-honest-evidence.md) | Accepted | 复用原生 OpenSpec 布局与归档，不造第二套 delta 合并器；区分哈希同步与语义等价。 |
| [ADR-0003](../docs/adr/0003-agent-led-onboarding-without-global-installation.md) | Superseded by ADR-0004 | 不要求全局 CLI 或繁琐手工接入；生成基于业务仓 vendored 内核的 Hook。 |
| [ADR-0004](../docs/adr/0004-native-plugin-and-standalone-skill-distribution.md) | Superseded by ADR-0005 | 规范源在 `assets/skills/*/WORKFLOW.md`，通过 `tools/build_native.py` 生成根 `skills/` 与自包含文本包；宿主负责 Skill 生命周期，项目初始化负责写入规则与 vendored `hack/ai/ark.py`。 |
| [ADR-0005](../docs/adr/0005-tool-independent-local-engineering.md) | Accepted | 默认仅暴露 `initialize-repo` 与 `baseline-repo`；日常开发不绑定 `deliver-change` 或 `ark.json`；业务仓不依赖 GitHub 或托管 CI，本地 `ark check` 为共同基础。 |

---

## 2. 阶段 0–1 确认的三大战略转向与技术决策

1. **三大架构转向**（来自 [generation-efficiency-roadmap.md](../docs/iterations/generation-efficiency-roadmap.md)）：
   - **作者界面极简化，机器账本编译化**：模型只维护可独立验收的 `spec.md` 与精简 `draft.json`（通过 `ark baseline behavior-compile` 自动解析 `normative_quote`、Scenario `sha256`、`owner`、归并 `evidence_catalog` 与 `surfaces`），绝不手写巨型全展开 JSON，且未声明维度必须保持 `unknown`。
   - **确定性风险线索扫描 + 可执行微探针前置**：`discovery_scan` 与 `work-packet` 输出 `decision_hazards`（提示状态写操作、回调重入、异常副作用与默认哨兵），将反例实跑前移至单能力定稿前，用确定性执行锁定边界替代弱模型静态心算。
   - **L1 全仓薄导航 + L2 能力级深度基线**：大仓先建立 L1（全仓能力地图 + 七段入口 + `policy.checks`）立即支撑日常门禁；核心或即将修改的能力按批推进至 L2 盲读自足 Spec，未升至 L2 的能力诚实保留 `PARTIAL`。
2. **四桶确定性归因框架**：所有微基准与生成实验统一按 `budget-or-unanswered`、`discovery-missed`、`state-reentrancy-error`、`spec-underdetermined` 归因，不得用总分掩盖结构缺陷。
3. **CI 发布版本锁定约束**：`.github/workflows/verify.yml` 第 75 行强校验 `plugin.json`、`marketplace.json`、`pyproject.toml`、`core.VERSION`、`resources.json` 五者版本号完全一致。在 `FAIL_DO_NOT_PROMOTE` 解除前，**所有提交必须保持版本为 `0.4.0-rc.13`**（固定在 `ed21df0`）。
4. **默认根路径写盘守卫决策（PR `#48`）**：在 `source_paths: ["."]`（默认初始化常见配置）下，`baseline_behavior_compile` 与 `baseline_challenge_packet` 通过 `_is_protected_output_path` 保护源码/测试/策略/Spec 目录，同时放行 `docs/baseline/behavior-inventory.json` 与 `.ai/runtime/challenge.json` 落盘。
5. **内部模型独立自主研发决策**：本地研发完全采用 `DeepSeek V4.1 Flash`（开发）+ `GLM 5.3`（独立审查）+ Subagents/Teammates + 本地确定性测试，**不把 GPT 或任何外部大模型服务作为前置或运行依赖**。
6. **交接直达 `main` 决策**：经用户确认（2026-11-24），将文档一致性修复与 `agent-repo-kit-handover/` 直接并入 `main`（PR `#49`），以便本地 Claude Code 无需切换分支即可直接接续研发；待阶段 3 正式发布 `v0.4.0` 时再按需归档或清理该交接目录。
