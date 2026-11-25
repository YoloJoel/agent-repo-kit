# 当前真实项目状态（以源码与 GitHub 为准）

核对基线日期：2026-11-25（PR `#53` 分支验收）。

---

## 1. 仓库、提交与版本快照

| 维度 | 当前真实值 |
| --- | --- |
| GitHub 仓库 | `https://github.com/YoloJoel/agent-repo-kit` |
| `origin/main` 代码基线与交接状态 | 代码/Skill 基线已推进至 PR `#59` (`bd0f95a`)；PR `#60`（`ARK-BL-011`）完成 C/C++/Java/TS/JS/Go 结构化 `decision_hazards` 扩展 |
| 运行内核 `core.py` / `engine.py` SHA-256 | `5a31c013b52826393f823d8bf421a557fe27e06336cb51a98d4e1686ea91dc29` |
| `src/agent_repo_kit/core.py` 行数 | `7,666` 行（由 `src/agent_repo_kit/runtime/01_*.py..09_*.py` 组装，Python 3.11+ 标准库） |
| `openspec/specs/toolkit/spec.md` 行数 | `933` 行（`openspec validate toolkit --strict` 零警告通过） |
| `baseline-repo` 主路径文档行数 | `178` 行（`SKILL.md` 47 行 + `references/authoring-core.md` 131 行，原为 1,632 行/16 文件） |
| `initialize-repo/SKILL.md` 行数 | `65` 行 |
| 原生构建校验 | `python3 tools/build_native.py --check` → `{"status": "PASS", "stale": [], "unexpected": []}` |
| 本地单元测试 | `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests` → **413 项通过（`skipped=4`）** |
| GitHub Actions CI（PR `#52`–`#59`） | **8/8 全部通过**（`workflows` 6 个 OS×Python 矩阵 + `native-installers` + `behavior-probes`）；PR `#60` 因私仓 Actions 免费额度耗尽未启动远端执行（`NOT_RUN`），改以本地全量 413 项单测与探针验证 |
| Claude Marketplace 发布钉 | `0.4.0-rc.13`（固定提交 `ed21df0fa4ec8c8f4e177bb67cd83b999217fdad`，PR `#36`） |
| GitHub Releases / Git Tags | **无正式 Release，无 Git Tag**（`gh release list` 为空，`git tag -l` 为空） |
| 生成资格当前判定 | **`FAIL_DO_NOT_PROMOTE`**（留出仓 `circuitbreaker` 继续封存） |

> 注：本地 Homebrew Python 3.15 环境缺少 `setuptools`，离线 `pip install --no-build-isolation` 未能在本地跑通，但 GitHub Actions 6 组 OS×Python 矩阵每次 PR 均实际执行 `python -m pip install .` 与全量单测并已通过。

---

## 2. 五态严格核对表（绝不混淆）

### A. 已合入 `main`（真实代码与能力）
- **PR `#1`–`#18`, `#20`, `#26`–`#36`**：基础工具无关架构（`0.2.x`–`0.3.2`）、八轮质量修复（`rc.3`–`rc.11`）、有界工作包与草稿质询/执行证据（`rc.12`–`rc.13`，Marketplace 固定于 `ed21df0`）。
- **PR `#37`–`#44`**（`rc.13` 之后至 `c1d6f5b`）：局部已验证回读绑定、JSON 路径级不一致诊断、`outcome_fields` 预声明、跨版本回读重放与联动视图刷新、`behavior-tasks` 分能力可恢复阶段、可执行反例探针 `baseline verify --counterexamples`（含生成器挂起与 `unittest.SkipTest` 修复）、不可比观察保持 `PENDING`。
- **PR `#45`**（`ee8b0e8`，**阶段 0**）：修复 `__init__.py` 版本号漂移（统一导出 `core.VERSION` = `"0.4.0-rc.13"`）与版本一致性单测；落地 `docs/iterations/generation-efficiency-roadmap.md`、`phase1-authoring-diet-design.md`、`examples/task-dispatcher/` 单能力微基准、`tools/qualify_micro_eval.py` 与 `tests/test_micro_eval.py`。
- **PR `#46`**（`907fdb6`，**阶段 1 PR-1A**）：`discovery_scan` 新增 Python AST 风险线索 `decision_hazards`（`state-mutation`、`callback-or-reentrancy`、`exception-side-effect`、`default-sentinel`，不膨胀 `candidates`），并在 `work-packet` 输出摘要；新增只读自包含审阅包命令 `ark baseline challenge-packet`（剥离作者自评与 `source_outcome`，拒绝覆盖受保护路径）及 `REQ-CHALLENGE-PACKET-001`、单测 `tests/test_discovery_hazards.py`。
- **PR `#47`**（`c407af7`，**阶段 1 PR-1B**）：新增精简草稿编译器 `ark baseline behavior-compile --draft <path> [--output <path>] [--write]`（自动解析 `spec_path`、`normative_quote`、Scenario `{name, sha256}`、AST `owner`、归并 `evidence_catalog` 与 `surfaces`，未声明维度保持 `unknown` 绝不伪造 `reviewed`，不自动写 `.ai/behavior-review.json`，无损增量合并）及 `REQ-BEHAVIOR-COMPILE-001`、单测 `tests/test_behavior_compile.py`。
- **PR `#48`**（`bdbae73`，**阶段 1 PR-1C**）：将 `baseline-repo` 主路径必读文档从 1,632 行瘦身至 178 行（`SKILL.md` 47 行 + `references/authoring-core.md` 131 行），保留原参考为按需懒加载；修复默认 `source_paths: ["."]` 根布局下 `_is_protected_output_path` 误拦 `behavior-compile --write` 与 `challenge-packet --output` 的真实缺陷；补充 `role`/`dimensions`/`surface` 三行枚举图例；完成双 `flash` 微基准冒烟并冻结记录 `docs/evidence/quality-repair/phase1c-micro-eval.json`；新增 `tests/test_workflow_diet.py`。
- **PR `#49`**（文档同步与本地自主研发交接包）：经用户明确指令并入 `main`，同步 `README.md`、`CHANGELOG.md`、`docs/quality-status.md`、`docs/iterations/generation-efficiency-roadmap.md`、`docs/roadmap.md`、`docs/evaluation.md`、`docs/architecture.md`，并随仓提供 [agent-repo-kit-handover/](README.md) 供本地 Claude Code 直接读取接续。
- **PR `#50`**（`0efa9e0`）：重写根 `README.md`，首屏突出产品定位、Behavior-oriented Generation、8 项原则、三步闭环与诚实边界。
- **PR `#51`**（`cf544ff`，**`ARK-BL-001` 题干修复与私仓 CI 鉴权**）：修复 `tools/qualify_micro_eval.py` 中 `M1`/`M2`/`M7`/`M8` 题干描述（未改动冻结 `phase1c-micro-eval.json`），完成外部双 `flash` `8/8 entailed` 冒烟（`micro-eval-v2-flash.json`），并在 `.github/workflows/verify.yml` 为私有仓 `native-installers` 注入只读 `GITHUB_TOKEN` 鉴权。
- **PR `#52`**（`db64d0c`，**`ARK-BL-002` `challenge` 阶段前置反例硬门禁**）：在 `core.py` 实现 `verified_challenge_counterexamples` 与 `generation_stage_evidence` / `generation_attempt` 门禁，当能力存在已映射可执行 `counterexample_case` 时，要求最新冻结 `baseline verify --counterexamples` 对当前策略、源码与测试文件全部 `PASS` 才允许结束 `challenge` 阶段。
- **PR `#53`**（`21380e9`，`schedule` 外部双副本试跑证据与两项摩擦修复）：冻结记录 `dbader/schedule@82a43db` 外部双 `flash` 盲测（`schedule-phase1-flash.json`，双副本均 `23/24 entailed` / `24/24` 行为语义命中），修复 `_infer_python_owner` 对 `ClassDef`/装饰器行及多锚点回退的推断，并对齐 `baseline-repo` `WORKFLOW.md` 第 2 节阶段顺序与 `authoring-core.md` `PENDING` 退出码 `2` 提示。
- **PR `#54`**（`397bda6`，**`ARK-BL-013`**：`openspec/specs/toolkit/spec.md` 长条款精简）：无损精简 3 条 >500 字符前导说明，`openspec validate toolkit --strict --json` 零警告通过。
- **PR `#55`**（`0bfa0af`，**`ARK-BL-007` 外部三入口连续两次演进变更实测**）：在 `examples/config-relay` 隔离副本上由三个独立 `flash` 会话跑通 `OpenSpec`、`Superpowers`（`Workflow-Source:`）与 `Direct`（零 `openspec` CLI）连续两次相关变更及 4 项负向反例对照，冻结记录于 `docs/evidence/quality-repair/phase2-three-entry-evolution.json`。
- **PR `#56`**（`701458f`，**`ARK-BL-008` 真实宿主、Hook 与跨 worktree 实测**）：完成 `Claude Code 2.1.226` 真实插件发现与 `SessionStart`、`.claude/settings.json` 与 `.codex/hooks.json` 有限 `Stop` 协议、`npx skills@1.8.1` Codex 安装与跨 worktree/跨会话状态隔离实测；`Codex CLI 0.169.0` 真实模型会话因外部额度受限、`OpenCode` 本机未安装如实留空，证据见 `docs/evidence/quality-repair/phase2-live-hosts.json` 并同步 `docs/compatibility.md`。
- **PR `#57`**（`6b62a1a`，**`ARK-BL-005` 外部 `circuitbreaker` 一次性启封盲测**）：在 `fabfuel/circuitbreaker@f7f216c`（`2.1.3`）上使用 24 题密封确定性可执行探针完成双 `flash` 隔离盲测，`rep1` 取得 **`23/24 PASS`**（`C18` 因 `_circuit_breaker` 属性名未写出而诚实标 `ambiguous`）、`rep2` 取得 **`24/24 PASS`**，48/48 行为/重入零矛盾、上游源码与测试 100% 未改动，冻结于 `docs/evidence/quality-repair/circuitbreaker-holdout-flash.json`。
- **PR `#58`**（`4b2a4a5`，**`ARK-BL-012` 与 `circuitbreaker` 摩擦修复**）：关闭 6 个已通过 `#26` 合入的历史 Draft PR（`#19`、`#21`–`#25`，远端 open PR 清零），修复 `baseline behavior-compile` 自动将 `capability-map.json` `source_cases[].id` slug 解析为 `source-<sha256>` ID，并调整 `baseline-repo` `WORKFLOW.md` 第 4 节将 `behavior-view`/`behavior-refresh-views` 置于 `behavior-record` 之后。
- **PR `#59`**（`bd0f95a`，**`ARK-BL-010`**：运行内核模块化拆分与大仓性能验证）：将 `core.py` 无损拆分为 `src/agent_repo_kit/runtime/` 下 9 个领域模块（`01_foundation.py`–`09_cli_and_hooks.py`），升级 `tools/build_native.py` 自动组装 `core.py` 与 `engine.py` 并检测双端漂移，实测 1,000 模块合成大仓全命令亚秒级完成（`discover` `0.665s`、`inventory` `0.26s`、`check` `0.974s`、`behavior-status` `0.139s`、`check` 增量 `0.994s`，见 `docs/evidence/quality-repair/phase3-large-repo-perf.json`）。
- **PR `#60`**（**`ARK-BL-011`**：多语言结构化 `decision_hazards` 扩展）：在保持 Python 3.11+ 标准库零外部依赖及 Python AST 行为不变的前提下，为 C/C++、Java、TypeScript/JavaScript、Go 扩展注释与字面量掩码后的结构化词法 `decision_hazards`（覆盖 `state-mutation`、`callback-or-reentrancy`、`exception-side-effect`、`default-sentinel`），并诚实标记不支持语言限制；新增正反单测覆盖真实 `examples/control-hub` C 源码、C++、Java、TS/JS、Go 与不支持语言边界。本地 413 项 `unittest`、`build_native.py --check`、`openspec validate --strict`、`qualify_delivery_feedback`、`qualify_openspec` 及 C/C++/Python `qualify_behavior` 全部通过（远端 GitHub Actions 因私仓额度耗尽为 `NOT_RUN`，Java/Linux 专属探针本地缺 JDK/Linux 未跑）。

### B. 已提交但未合入 `main`
- 无（GitHub 上已无过期 open Draft PR）。

### C. 已修改但尚未提交
- 无（工作区干净）。

### D. 仅有设计方案（或仅工作流文字指引，尚未代码硬门禁化）
- 无（外部工程 backlog 项 `ARK-BL-010`–`ARK-BL-013` 均已实现并验证）。

### E. 已执行但尚未达到独立产品验收门槛
1. **`phase1c-micro-eval.json`（PR `#48`）**：双 `flash` 子代理在公开单能力夹具 `examples/task-dispatcher` 上的冒烟成绩为 `4/8 entailed`（`M3–M6` 命中；`M7–M8` 全部业务状态一致，仅 `raised_exception` 报出 `OSError('disk full')` vs 探针期望类名 `OSError`；`M1–M2` 因题目未约定 `fn` 返回值而诚实保留 `ambiguous`；`budget-or-unanswered=0`、`discovery-missed=0`）。**这仅是阶段 1 工程冒烟，且题目表述需微调，绝不替代 `schedule` / `circuitbreaker` / 模块 M**。
2. **`schedule` 受控切片对照试跑**：`rc.13`（`94/134`, `81/134`）与 PR `#44` 后复测（`78/134`, `79/134` vs 对照 `82/134`, `80/134`）均未跨过 `121/134` 门槛；PR `#48`（阶段 1 瘦身 + `behavior-compile` + `challenge-packet` + `decision_hazards`）之后尚未跑 `schedule` 复测。
3. **留出仓 `circuitbreaker`、私仓模块 M `R1–R8`、三入口真实连续变更与 Claude/Codex/OpenCode 真实宿主会话**：均未满足产品级退出门槛。
4. **历史 `openspec/changes/` 中 3 个未勾完任务文件及 11 条长条款 `strict` lint 警告**：依 `AGENTS.md` 原样保留，待后续专门整理（见 `ARK-BL-013`）。
