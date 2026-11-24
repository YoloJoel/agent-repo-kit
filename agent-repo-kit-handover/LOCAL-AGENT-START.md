# 本地 Claude Code 启动方法与完整自主研发指令

本文件专为本地 **Claude Code + `DeepSeek V4.1 Flash`（主力开发）+ `GLM 5.3`（独立审查与盲读）** 准备，开箱即用。

---

## 1. 环境准备与启动步骤

1. **确认本地模型接入已就绪**：
   - 主开发会话配置为 `DeepSeek V4.1 Flash`；
   - 独立审查 Subagent / Teammate 配置为 `GLM 5.3`（严禁使用 GPT 或外部收费闭源模型作为必要链路）。
2. **检查仓库工作区与分支**：
   - 在 `/Users/jianjunzu/Code/agent-repo-kit` 打开终端；
   - 查看交接文档请读 `handover/local-autonomous-dev` 分支的 `agent-repo-kit-handover/` 目录（或直接将本目录复制到隔离参考路径，**代码研发请切回基于 `main` (`bdbae73`) 的新功能分支**，勿把 `agent-repo-kit-handover/` 合入 `main`）。
3. **执行 60 秒基线自检**：
   ```bash
   git checkout main
   git pull --ff-only origin main
   git rev-parse HEAD
   # 期望: bdbae73944891cea8a28de6d7b52a3cbdb470717
   shasum -a 256 src/agent_repo_kit/core.py skills/initialize-repo/scripts/engine.py
   # 期望: 647cf1ec6306c532244a0eaae12811637b279d177a06541d0eb4bbf6cc791a85
   python3 tools/build_native.py --check
   PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v
   ```

---

## 2. 严禁重复执行清单（已合入 `main`，勿再重做）

- **PR `#45`（阶段 0）**：版本一致性护栏、`examples/task-dispatcher`、`tools/qualify_micro_eval.py`、四阶段路线图 —— **已合入 `main` (`ee8b0e8`)**。
- **PR `#46`（阶段 1A）**：`discovery_scan` 的 `decision_hazards`（`state-mutation` / `callback-or-reentrancy` / `exception-side-effect` / `default-sentinel`）、`work-packet` 摘要、`ark baseline challenge-packet` —— **已合入 `main` (`907fdb6`)**。
- **PR `#47`（阶段 1B）**：`ark baseline behavior-compile` 精简草稿编译器（自动解析 Spec/Scenario SHA-256、AST owner、归并 `evidence_catalog`，未声明维度保持 `unknown`）—— **已合入 `main` (`c407af7`)**。
- **PR `#48`（阶段 1C）**：`baseline-repo` 主路径瘦身至 178 行、`_is_protected_output_path` 根路径写盘修复、三行枚举图例、PR `#48` 盲测微基准冻结记录 `phase1c-micro-eval.json` —— **已合入 `main` (`bdbae73`)**。
- **历史 Draft PR `#19`, `#21`–`#25`**：均已通过 PR `#26`（`ac7179f`）合入 `main`，无新代码差异，**切勿重复开发或合并**。

---

## 3. 本地启动后第一项应立即执行的具体任务

**任务 ID：`ARK-BL-001`（微基准题干清晰度修复 + 内部模型 `8/8` 验证）**
1. 从 `main`（`bdbae73`）新建分支 `fix/micro-eval-stimulus-clarity`。
2. 修改 `tools/qualify_micro_eval.py`：
   - 为 `M1`、`M2` 题干补充 `fn` 确定性返回值约定（与 `run_probes_on_workspace` 中的 `v:1` / `v:2` 对齐）；
   - 为 `M7`、`M8` 的 `outcome_fields` 注明 `raised_exception` 仅记录异常类名字符串（如 `"OSError"`、`"ValueError"`）。
   - **严禁修改冻结档案 `docs/evidence/quality-repair/phase1c-micro-eval.json`**。
3. 补齐 `tests/test_micro_eval.py` 回归测试，运行 `--probe-only` 与全量单测。
4. 在全新隔离临时工作区，用 **`DeepSeek V4.1 Flash`（作者，遵循 178 行新主路径 + `behavior-compile` + `challenge-packet`）** 与 **`GLM 5.3`（独立 Spec-only 读者）** 跑通微基准至 `8/8 entailed`、`0` 超时、`0` 漏发现。
5. 合入后再立即推进 **`ARK-BL-003`（`schedule` 切片双副本 `>= 121/134` 对照验证）**。

---

## 4. 可直接复制给本地 Claude Code 的自主研发启动指令

```text
你现在作为 agent-repo-kit 的本地自主研发主代理（主开发模型：DeepSeek V4.1 Flash；独立架构与质量审查模型：GLM 5.3），从当前检查点接手持续研发，直到达成最终产品目标。

请先完整阅读交接分支 `handover/local-autonomous-dev` 上的 `agent-repo-kit-handover/` 全套文档（按 README.md -> PRODUCT-GOAL.md -> CURRENT-STATE.md -> ROADMAP.md -> BACKLOG.md -> QUALITY-REQUIREMENTS.md -> DECISIONS.md -> EXPERIMENTS.md -> SOURCE-REFERENCES.md 顺序），再对照 `main`（预期 bdbae73）运行基线自检命令。

严格遵守以下不可突破的约束：
1. 核心目标与 8 项原则以 PRODUCT-GOAL.md 为准（Behavior-oriented Generation），不得缩减任何阶段退出门槛，不得提前解除 FAIL_DO_NOT_PROMOTE 或修改 0.4.0-rc.13 版本锁（直到阶段 3 正式发布）。
2. 严禁重复实现已合入 main 的 PR #45–#48（behavior-compile、challenge-packet、decision_hazards、178 行工作流瘦身），也不要重复实现历史 Draft PR #19/#21-#25（已合入）。
3. 严禁提前查看或调优留出仓 `circuitbreaker`，必须等到 `schedule` 切片双副本稳定 >= 121/134（零硬冲突）且 `schedule` 整仓通过后才允许一次性启封。
4. 每个重要变更严格执行 QUALITY-REQUIREMENTS.md 的“修改前/修改中/修改后”三阶段 × 每阶段不少于 3 次独立检查：GLM 5.3 与 Subagents 负责独立审查与反例构造，且审查者绝对不能直接代改源码/Spec；所有模型身份、隔离方式、命令日志和 SHA-256 如实记录；不依赖 GPT。
5. 修改运行时只能使用 Python 3.11+ 标准库，修改 skills 源后必须运行 `python3 tools/build_native.py` 与 `--check`，不可直接手改生成后的 `skills/`；不要将 `handover/local-autonomous-dev` 交接目录合入 `main`。

确认环境与基线自检全绿后，无需再向我询问项目历史或规划，请直接基于 `main` 创建功能分支并按三阶段校验流程执行第一项任务 `ARK-BL-001`（修复 `tools/qualify_micro_eval.py` 中 M1/M2/M7/M8 题干表述并完成 DeepSeek V4.1 Flash + GLM 5.3 微基准闭环），随后按 BACKLOG.md 顺序推进阶段 1–3，遇到需要用户提供外部私有仓（如模块 M）或批准远端发布/关闭 PR 时再暂停向我请示。
```
