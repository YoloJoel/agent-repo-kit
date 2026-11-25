# 历史实验数据、失败记录与留出仓保护规则

本文件如实保留截至 `main` (`bdbae73`) 的全部关键实证记录与失败结论。**严禁篡改、删减历史冻结档案或把局部冒烟替代大仓/留出仓门禁。**

---

## 1. 历史验收与对照试验台账

| 阶段 / 版本 | 测试对象 | 实测结果 | 结论与边界 | 证据位置 |
| --- | --- | --- | --- | --- |
| `0.2.0`–`0.3.2` | 公开夹具 / Java Maven 226→230 tests / OpenSpec 2.0.0 | 工程检查与两次 OpenSpec CLI 流程通过 | 仅证明工程/脚手架可达，不证明大仓生成质量 | [acceptance.md](../docs/acceptance.md) |
| `0.4.0-rc.3` | 真实消费者仓验收 | 仅作明确子集的部分行为参考，未达全范围静态基线目标 | 暴露 36 项语义与证据问题，触发 Q1–Q8 修复 | [quality-repair-results.md](../docs/iterations/quality-repair-results.md) |
| `0.4.0-rc.4`–`rc.11` | 修复分支与隔离副本 | 修复了 5 类反例（R1–R5）、空集 PASS 假象与绑定问题；250 项单测与 Claude `2.1.322` 安装通过 | 未完成模块 M 同范围对比与新 holdout 盲测 | [docs/evidence/quality-repair/](../docs/evidence/quality-repair/) |
| `0.4.0-rc.13` (`ed21df0`) / PR `#43` 后 | `schedule` 切片（30 分钟预算、弱作者模型） | 覆盖 **`94/134`** 与 **`81/134`**（门槛 **`121/134`**）；条件准确率 `8/21`、`7/21` 与 `8/27`、`7/27`；存在 **3 项硬冲突**，**10 项反例 `NOT_RUN`** | 判定 **`FAIL_DO_NOT_PROMOTE`**；暴露预算倒挂（长文指令 + 巨型 JSON 挤压精读与实跑） | [generation-efficiency-roadmap.md](../docs/iterations/generation-efficiency-roadmap.md) |
| PR `#44` (`c1d6f5b`) 后复测 | `schedule` 切片（同条件受控对照） | 实验组（`c1d6f5b`）：**`78/134`**、**`79/134`**；对照组（`2b9ff21`）：**`82/134`**、**`80/134`**（门槛 **`121/134`**） | 维持 **`FAIL_DO_NOT_PROMOTE`**；证实单纯堆叠修补 JSON 校验的边际收益为负，催生阶段 1 架构瘦身与编译器 | [quality-status.md](../docs/quality-status.md) |
| PR `#48` (`bdbae73`) 阶段 1C | `examples/task-dispatcher` 单能力微基准（双 `flash` 子代理隔离盲测） | 作者耗时 `228s`，读者耗时 `89s`；得分 **`4/8 entailed`**（`M3`–`M6` 全中；`M7`–`M8` 全部业务状态一致仅 `raised_exception` 类名 vs repr 格式差；`M1`–`M2` 因题干未约定 `fn` 返回值而诚实标 `ambiguous`；`budget-or-unanswered=0`、`discovery-missed=0`） | 仅作阶段 1 工程冒烟，成功暴露并修复了根路径写盘守卫 bug 与缺失枚举图例；**不可替代 `schedule`、`circuitbreaker` 或模块 M** | [phase1c-micro-eval.json](../docs/evidence/quality-repair/phase1c-micro-eval.json) |
| PR `#51` (`ARK-BL-001`) 微基准题干修复后复测 | `examples/task-dispatcher` 单能力微基准（双 `flash` 子代理隔离盲测） | 作者耗时 `348.46s`，读者耗时 `35s`；得分 **`8/8 entailed` (`PASS`)**，四桶失分均为 `0` | 外部 `flash` 冒烟通过，验证工作流瘦身 + 编译器 + 题干修复后可盲读自足；**仍待本地 `DeepSeek V4.1 Flash` + `GLM 5.3` 复验，且不可替代 `schedule` / `circuitbreaker` / 模块 M** | [micro-eval-v2-flash.json](../docs/evidence/quality-repair/micro-eval-v2-flash.json) |
| PR `#52` (`db64d0c`) 外部 `schedule` 24 题盲测 | `dbader/schedule@82a43db`（双 `flash` 作者副本 × 隔离 `flash` 盲读，24 题确定性可执行探针 `S01`–`S24`） | 双副本均 **`23/24 entailed`**（严格探针记为 `FAIL`，`state-reentrancy-error=1`，其余 3 桶为 `0`）；24/24 行为与重入语义一致，仅 `S03` 因题干写法出现 `["j2", "j1"]` vs `["fn2", "fn1"]` 命名差；上游 4 文件 100% 未改 | 证实阶段 1 主路径与 `challenge` 反例门禁可独立跑通外部仓，同时暴露 `_infer_python_owner` 缺 `ClassDef` 与 `WORKFLOW.md` 第 2 节顺序摩擦（PR `#53` 修复）；**仍保持 `FAIL_DO_NOT_PROMOTE`，不可替代内部 `121/134` 切片或 `circuitbreaker`** | [schedule-phase1-flash.json](../docs/evidence/quality-repair/schedule-phase1-flash.json) |
| PR `#54` (`397bda6`) 阶段 2 三入口连续两次演进实测 | `examples/config-relay`（`OpenSpec` / `Superpowers` / `Direct` 三个隔离 `flash` 会话 × 2 次连续相关变更 + 4 项负向反例） | 三入口两次变更均 **`PASS`**（`0` 误拦、零 `ark.json`/`deliver-change`、变更 1 归档未改动、`regression` 与 `acceptance-c1`/`c2` 独立执行）；4 项负向反例全部检出（回归突变 `FAIL`、归档篡改 `archive-history`、未勾计划 `unfinished-tasks`、缺必需 ADR `required-adr`） | 验证三类入口在真实模型会话下的连续变更继承与分离验证可行；**仍待内部 `DeepSeek V4.1 Flash` / `GLM 5.3` 大仓复验，不可替代 `circuitbreaker` 或模块 M** | [phase2-three-entry-evolution.json](../docs/evidence/quality-repair/phase2-three-entry-evolution.json) |
| PR `#55` (`0bfa0af`) 阶段 2 真实宿主与跨 worktree 实测 | `Claude Code 2.1.226`、`Codex CLI 0.169.0`、`OpenCode`（隔离 `examples/config-relay` 副本 + `git worktree`） | Claude `plugin validate`、`--plugin-dir` 技能发现与 `SessionStart:startup` `PASS`（1 轮 `--tools ""` 正常结束零循环）；`.claude/settings.json` 与 `.codex/hooks.json` 有限 `Stop` 协议（`block`→`systemMessage`→`stop_hook_active`→`paused`）`PASS`；Codex 项目级安装 `PASS`、真实模型会话 `BLOCKED_EXTERNAL_QUOTA`；`OpenCode` `NOT_INSTALLED_LOCALLY`；跨 worktree 与跨会话接续 `PASS` | 如实定稿 `docs/compatibility.md`（未夸大 Codex 真实模型会话与 OpenCode 支持度）；**仍保持 `FAIL_DO_NOT_PROMOTE`** | [phase2-live-hosts.json](../docs/evidence/quality-repair/phase2-live-hosts.json) |
| PR `#56` (`701458f`) 留出仓 `circuitbreaker` 一次性盲测 | `fabfuel/circuitbreaker@f7f216c` (`2.1.3`)（双 `flash` 作者 × 隔离 `flash` 盲读，24 题密封确定性可执行探针 `C01`–`C24`） | `rep1`：**`23/24 PASS`**（`spec-underdetermined=1`，`C18` 因 `_circuit_breaker` 属性名未写出诚实标 `ambiguous`）；`rep2`：**`24/24 PASS`**（四桶失分全为 `0`）；48/48 行为/重入零矛盾、上游源码与测试 100% 未改动 | 外部 `flash` 一次性启封盲测通过；**仍待内部 `DeepSeek V4.1 Flash` / `GLM 5.3` 与私仓模块 M `R1–R8` 验收，保持 `FAIL_DO_NOT_PROMOTE`** | [circuitbreaker-holdout-flash.json](../docs/evidence/quality-repair/circuitbreaker-holdout-flash.json) |

---

## 2. `phase1c-micro-eval.json` 逐题明细（冻结不可改）

- `spec_sha256`：`2b32cd249d13239a21c1e688aeb47d1b5dbbff6ac4b223f5edaac9682e87518c`
- `answers_sha256`：`b40c55057015807f85db94ec0badd71aa2ac9cc67bedb3ba7c170c70169b20b5`
- 逐题结果：
  - `M1`、`M2`（`duplicate-registration`）：`pending` / `spec-underdetermined`（读者正确推导 `active_count=2`、`call_count=2`、`remaining_ids=[2]`、`call_count=1`，因题干未给出 `fn` 返回值而拒绝猜测 `delivered` 值）。
  - `M3`、`M4`（`reentrant-unregister-on-error`）：`entailed`（自注销后抛异常不再重试、前序回调注销后续回调被跳过）。
  - `M5`、`M6`（`omitted-vs-none-precedence`）：`entailed`（`UNSET` 随 `update_default_retries` 动态生效，`None` 固定 `0` 重试，显式整数优先级最高）。
  - `M7`、`M8`（`partial-commit-before-sink-error`）：`contradicted` / `state-reentrancy-error`（`active_ids_after`、`succeeded_count`、`audit_failures`、`failed_count` 全中，仅 `raised_exception` 为 `"OSError('disk full')"` vs `"OSError"`，以及 `"ValueError('retries must be a non-negative integer or None')"` vs `"ValueError"`）。

> 本地接手后首个任务 `ARK-BL-001` 将在不修改 `phase1c-micro-eval.json` 的前提下，微调 `tools/qualify_micro_eval.py` 题干描述并用 `DeepSeek V4.1 Flash` + `GLM 5.3` 重跑验证 `8/8`。

---

## 3. 留出仓 `circuitbreaker` 严格封存保护规则

1. **严禁偷看或预调优**：在 `ARK-BL-003`（`schedule` 切片双副本稳定 `>= 121/134` 且零硬冲突）和 `ARK-BL-004`（`schedule` 整仓通过）同时达标前，**禁止任何 Agent 或开发者读取、分析 `circuitbreaker` 的源码、测试或题目来针对性修改提示词/启发式规则**。
2. **一次性启封原则**：达标后解封 `circuitbreaker` 仅允许**一次性盲测**，保留首次生成初稿、原始执行日志、消耗时间与裁定结果，不得“先看漏项再偷偷打补丁重跑后冒充首次盲测通过”。
3. **开发回归与留出隔离**：`examples/config-relay`、`examples/control-hub`、`examples/task-dispatcher` 与 `schedule` 仅用于开发期回归与受控对照，任何时候都不得代替留出仓 `circuitbreaker`。

---

## 4. 模块 M（`R1–R8`）人工对标要求

- 必须冻结同一源码修订与 `R1–R8` 能力范围。
- 人工 baseline 与 Kit 生成初稿必须剥离作者标签，由隔离的 `GLM 5.3` 读者回答同一组独立事实问题。
- 必须用 `src/agent_repo_kit/assets/quality_trial.py` 核对 `inputs` SHA-256、阶段分离与成对差值，分别报告：事实错误、遗漏、不可推导、矛盾、外部待验与时间/成本，不得以“文件数/字数/格式 PASS”代替业务语义分。
