# agent-repo-kit 本地自主研发交接包

本目录（`agent-repo-kit-handover/`）面向接手 `agent-repo-kit` 持续研发的**本地 Claude Code + 内部模型（`DeepSeek V4.1 Flash` 主开发 + `GLM 5.3` 独立架构与质量审查）**。

阅读本目录与当前仓库源码即可完整接续研发，**无需回溯原对话记录、无需重新制定产品路线、无需依赖 GPT 或任何外部大模型服务**。

---

## 1. 分支与仓库拓扑

| 分支 / 位置 | 用途与规则 |
| --- | --- |
| `main`（已合入最新源码：`bdbae73`） | 工程主线（含阶段 0 `#45`、阶段 1 工程实现 `#46`–`#48`）。后续代码研发基于 `main`（或从 `main` 拉取功能分支）推进。 |
| `handover/local-autonomous-dev` | **专用交接分支**，包含：1) 文档一致性同步提交 `0df6494`；2) 本交接包 `agent-repo-kit-handover/`。**严禁直接将本交接分支整体合入 `main`**（文档修复提交 `0df6494` 可按需 cherry-pick，交接目录仅作研发交接载体）。 |
| Claude Marketplace 发布钉（`0.4.0-rc.13` / `ed21df0`） | 受 `FAIL_DO_NOT_PROMOTE` 门禁保护，在阶段 1–2 全部门槛未通过前**严禁提前提升版本号**（`.github/workflows/verify.yml` 第 75 行强校验版本一致）。 |

---

## 2. 推荐阅读顺序（冷启动必读）

1. **[LOCAL-AGENT-START.md](LOCAL-AGENT-START.md)** — 启动核对命令、严禁重复执行清单、**第一项立即执行的任务（`ARK-BL-001`）**，以及可直接复制的本地自主研发启动指令。
2. **[PRODUCT-GOAL.md](PRODUCT-GOAL.md)** — 最终产品定位、`Behavior-oriented Generation` 核心思想、8 项不可缩减原则与诚实性红线。
3. **[CURRENT-STATE.md](CURRENT-STATE.md)** — 截至 `main` (`bdbae73`) 的五态严格核对表（已合入 / 已提交未合入 / 未提交 / 仅设计 / 已执行未验收）、内核 SHA-256、测试数与历史 PR 状态。
4. **[ROADMAP.md](ROADMAP.md)** — 四阶段研发路线与全部硬性退出门槛（不允许降级门槛）。
5. **[BACKLOG.md](BACKLOG.md)** — 14 项结构化未完成任务（`ARK-BL-001`–`ARK-BL-014`），严格区分四类未完成状态并附依赖 DAG。
6. **[QUALITY-REQUIREMENTS.md](QUALITY-REQUIREMENTS.md)** — `DeepSeek V4.1 Flash` + `GLM 5.3` + Subagents/Teammates 分工、**修改前/中/后三阶段 × 每阶段不少于 3 次独立校验**、审查者不可代改代码红线。
7. **[DECISIONS.md](DECISIONS.md)** — ADR-0001 至 ADR-0005 与关键工程决策（含 CI 版本锁、根路径写盘守卫、生成物禁手改）。
8. **[EXPERIMENTS.md](EXPERIMENTS.md)** — 历史实验数据（`rc.3`–`rc.13`、`schedule` 两次对照试跑、PR `#48` 微基准 `4/8` 冒烟）、`circuitbreaker` 留出仓封存保护与模块 M 盲测协议。
9. **[SOURCE-REFERENCES.md](SOURCE-REFERENCES.md)** — GitHub 提交、PR `#1`–`#48`、源码/Skill/测试/工具/ADR/OpenSpec/冻结证据完整索引。

---

## 3. 开工前 60 秒自检命令

```bash
git rev-parse HEAD
shasum -a 256 src/agent_repo_kit/core.py skills/initialize-repo/scripts/engine.py
python3 tools/build_native.py --check
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v
```

期望结果（相对 `main` `bdbae73`）：
- `core.py` 与 `engine.py` SHA-256 均为 `647cf1ec6306c532244a0eaae12811637b279d177a06541d0eb4bbf6cc791a85`
- `build_native.py --check` 输出 `{"status": "PASS", "stale": [], "unexpected": []}`
- 单元测试跑通 `401` 项（其中 `skipped=4`）
