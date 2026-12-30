# agent-repo-kit

> 面向存量与新建软件仓库的 AI 工程基础设施——以 **Behavior-oriented Generation（面向可观察行为的生成）** 为核心，通过标准化的知识模型、工程工作流、Agent Skills、质量约束与确定性验证，让 AI 持续参与软件理解、架构演进、代码变更与质量保障，并使全过程**可追溯、可审计、可验证**。

---

本源码版本为 `0.4.0-rc.17`，源码优先的行为决策导航评估候选（[#144](https://github.com/YoloJoel/agent-repo-kit/pull/144)）。Claude Marketplace 实际可安装版本与不可变源码 SHA 以 [main 分支公开索引](https://github.com/YoloJoel/agent-repo-kit/blob/main/.claude-plugin/marketplace.json) 为准；固定源码快照内的索引是历史目录，不等于该快照的插件或运行内核版本。历史 [`v0.4.0-rc.14` 源码评估预发布](https://github.com/YoloJoel/agent-repo-kit/releases/tag/v0.4.0-rc.14)及其证据保留。候选修复不代表生产验收通过；旧版证据见[历史维护交接](HANDOVER.md)和[质量状态](docs/quality-status.md)，当前候选变化见 [Changelog](CHANGELOG.md)。

## 为什么需要 agent-repo-kit

AI 辅助研发在真实软件仓库中常常失真，根源不在于代码补全不够快，而在于工程基础设施缺失：

- **存量仓失忆**：只按文件或函数罗列说明，无法回答“某个输入条件变化时，状态、异常传播与外部副作用究竟会怎样”。
- **Spec 不可独立验收**：规格夹杂源码片段或模糊措辞，脱离作者与源码就无法推导预期结果。
- **自写自审虚假 PASS**：同一上下文既写代码/Spec 又做裁定，或把格式校验、空跑命令、正则匹配当成语义正确。
- **绑定单一工作流或宿主**：更换开发工具（OpenSpec / 其他 Skills / 直接对话）、切换模型、换会话或切 worktree 后进度断档。

`agent-repo-kit` 将“知识整理与语义规范”和“本地确定性校验内核”解耦。两个核心 Skill 负责接入与行为基线，主线另提供可选的 `optimize-performance`。日常 Change 沿用项目原有入口，由仓内规则和本地 Python 标准库内核执行已登记的约束。

---

## 核心原则

1. **行为优先，而非文件优先**：以可观察业务行为（输入、前提、分支、状态变化、副作用、异常与可观察输出）组织知识，源码与行号仅作溯源锚点。
2. **事实与未知严格分层**：明确区分**当前有效行为、历史基线、已发现缺陷、推断与未知事实**；未核实项保持 `unknown` / `PENDING` / `defect`，不把推断或旧账伪装成承诺。
3. **Spec 完整自足、可盲读验收**：独立读者在不看源码、测试与作者自评的前提下，仅凭当前 `openspec/specs/` 即可推导出给定刺激下的精确结果。
4. **独立验收不可替代**：作者自审只用于自检修补；正式语义裁定（`readback`）、架构审查与产品验收必须由隔离上下文的独立审查者完成。
5. **工程校验与业务语义分离**：确定性脚本核查结构、指纹、引用、反例实跑与命令退出状态；语义正确性由源码审查、独立盲读与真实行为测试承担。
6. **开发入口自由**：接入后可自由使用原生 **OpenSpec**、其他开发 Skills（如 **Superpowers**）或**直接对话**；不要求 `deliver-change` 或手写 `ark.json`。
7. **跨会话、跨 Agent、跨 worktree 可接续**：通过仓内规则、分能力任务账本与哈希绑定指纹，在更换模型、会话或分支工作区时无歧义恢复进度。
8. **不依赖外部闭源模型或托管平台**：业务仓无需 GitHub 或远端 CI 即可本地运行全部校验；工具包设计支持内部模型独立完成研发闭环。

---

## 工作方式

```mermaid
flowchart LR
  A["1. initialize-repo<br/>一次接入项目规则与本地内核"] --> B["2. baseline-repo<br/>L1 全仓薄导航 + L2 深度行为 Spec"]
  B --> C["3. 日常自由开发<br/>OpenSpec / 其他 Skills / 直接对话"]
  C --> D["本地 ark check / CI<br/>真实差异、同步与证据守门"]
  D -.->|"行为演进或知识过期"| B
```

1. **一次接入（`initialize-repo`）**：识别新仓、普通存量仓或已有治理资产的仓库，保留原人工规则、OpenSpec 原生结构、编号与脏文件；写入简洁的 `AGENTS.md` / `CLAUDE.md` 入口、路径与验证命令映射（`.ai/policy.json`）及自包含运行内核（`hack/ai/ark.py`）。
2. **行为基线与独立回读（`baseline-repo`）**：
   - **L1（全仓薄导航）**：建立全仓能力覆盖地图、七段入口与真实 `policy.checks`，立即支撑日常变更影响分析。
   - **L2（能力级深度自足 Spec）**：通过 `work-packet`（先看 `source_review`、`decision_hazards` 和上下游源码，抽取对照条件及可观察结果）→ `spec.md` 与精简 `draft.json` → `behavior-compile` 编译补全 → `challenge-packet` 只读质询 → `baseline verify --counterexamples` 反例实跑 → 隔离 `readback` 盲读裁定，逐批沉淀可独立验收的规格。
3. **日常开发与本地守门**：开发者和 Agent 沿用自己喜欢的工具推进 Change，归档交由原生工具完成；本地 `python hack/ai/ark.py check --base <ref>` 持续校验受影响 Spec 同步、真实测试执行与证据新鲜度。

---

## 快速开始

### 1. Claude Code（原生 Plugin）

```text
/plugin marketplace add YoloJoel/agent-repo-kit
/plugin install agent-repo-kit@agent-repo-kit
/agent-repo-kit:initialize-repo
```

<details>
<summary>已有安装升级与主线能力自检命令</summary>

仓库已公开，无需私库访问权限。已安装旧版时，先更新 Marketplace 索引，再更新插件：

```bash
claude plugin marketplace update agent-repo-kit
claude plugin update agent-repo-kit@agent-repo-kit
claude plugin list --json
```

核对插件版本与 [main 分支公开索引](https://github.com/YoloJoel/agent-repo-kit/blob/main/.claude-plugin/marketplace.json) 一致；本源码评估候选为 `0.4.0-rc.17`。固定快照内的历史目录版本不是实际安装版本。如按项目或本地范围安装，在 `claude plugin update` 上补相应的 `--scope project` 或 `--scope local`。更新后开启新会话或执行 `/reload-plugins`。插件更新不会覆盖业务仓里的 `hack/ai/ark.py`；在已接入业务仓另行调用 `initialize-repo`，令其使用随插件的初始化助手及 `--upgrade` 显式升级，并保留原 L1、Spec、冻结队列和 attempt 收据。检查 `python hack/ai/ark.py --version` 及 `python hack/ai/ark.py baseline behavior-tasks status`；再按 `baseline-repo` 从现有队列续跑。当仍有未完成任务时，返回 PENDING 是正确的。草稿队列 `DRAFTS_COMPLETE` 不代表源码覆盖完成；同时检查 `baseline coverage-status`，缺少匹配不可变收据的旧审查行须择项重新审查，不删除历史证据。

复测主线能力时，从要验证的 Git 提交安装 Skill，或在隔离业务副本调用该提交的初始化助手。已接入的副本使用该助手的 `--upgrade`。核对消费端 `hack/ai/ark.py` 的 SHA-256 后运行：

```bash
python hack/ai/ark.py baseline --help
python hack/ai/ark.py baseline verify --help
```

第一条应列出 `behavior-refresh-views`、`behavior-tasks`、`counterexamples`、`challenge-packet` 和 `behavior-compile`；第二条应列出 `--counterexamples`。安装命令、三个版本入口和资格证据见 [I0 基线与评估输入](docs/iterations/i0-evaluation-baseline.md)。

</details>

### 2. Codex / OpenCode（标准 Skills）

```bash
# Codex 全局安装
npx skills@1.8.1 add YoloJoel/agent-repo-kit --skill "*" -a codex -g

# 在隔离业务仓按项目固定版本复测
npx skills@1.8.1 add <已检出的工具仓目录> --skill "*" -a codex --copy --yes
```

安装后在业务仓调用 `$initialize-repo`（OpenCode 使用 `-a opencode` 并调用 `initialize-repo`）。

> 主线 Skill 包含 `initialize-repo`、`baseline-repo` 和专项入口 `optimize-performance`。本源码评估候选为 `0.4.0-rc.17`，同样提供这三个入口。Marketplace 安装版本以 main 分支索引为准。初始化助手与运行内核随 Skill 打包，仅需 **Python 3.11+ 标准库**。

---

## 仓内资产与本地验证

初始化后在目标仓库维护以下清晰分工的资产，**无需托管平台或远端 CI 即可运行全部核心校验**：

| 位置 | 职责 |
| --- | --- |
| `AGENTS.md` / `CLAUDE.md` | 核心规则与上下文导航（严格保留人工区块） |
| `docs/engineering-standard.md` | 风险分级、工程工作要求与完成标准 |
| `docs/baseline/` | 模块、契约、源码证据、覆盖地图与缺口台账 |
| `docs/adr/` | 长期架构决策记录 |
| `openspec/specs/` | 当前有效可观察行为规格（Spec） |
| `openspec/changes/` | 原生或普通文档组织的变更计划与归档历史 |
| `.ai/policy.json` | 路径映射、真实验证命令与适用规则 |
| `hack/ai/` | 可独立执行的仓内 Python 标准库检查内核 |
| `.ai/runtime/` | 被忽略的执行日志、证据与可恢复工作区缓存 |

常用本地验证命令（由 Agent 调用，用户无需记忆）：

```bash
python hack/ai/ark.py doctor
python hack/ai/ark.py check
python hack/ai/ark.py check --base <提交或分支>
```

必需业务命令在 `policy.checks` 中确认；未运行（`NOT_RUN`）、缺失、失败或过期证据不会被汇总为完整交付 `PASS`。仅明确指定 `--ci github` 时才生成可选 CI 配置。

---

## 当前阶段状态与诚实边界

| 渠道 / 基线 | 当前状态 | 说明与边界 |
| --- | --- | --- |
| **Claude Marketplace** | [main 公开索引](https://github.com/YoloJoel/agent-repo-kit/blob/main/.claude-plugin/marketplace.json)指向不可变源码；本源码版本 `0.4.0-rc.17` | [#144](https://github.com/YoloJoel/agent-repo-kit/pull/144) 增强源码优先决策导航、对照行为和上下游证据。独立复审及公开合成夹具验证通过，不能等同于模型生成语义或生产验收。 |
| **历史 GitHub 评估预发布** | [`v0.4.0-rc.14`](https://github.com/YoloJoel/agent-repo-kit/releases/tag/v0.4.0-rc.14) 仅发布标签源码 | Linux 全量 673/673；Mac 公开夹具 I4/I5 为 `SIM_PASS`，正式 I4/I5 未执行，本轮不再安排。 |
| **已接入业务仓** | 以仓内 `hack/ai/ark.py` 为准 | 版本字符串相同的内核也可能来自不同提交。按实际文件计算 SHA-256，显式升级后复核。 |
| **主线实现** | `optimize-performance` 和普通 Change 的性能约束已合入 | Linux 的实际 Skill 和 wheel 安装已实跑固定旧版升级、绝对预算、相对配对和缺源控制。[#73 绝对预算](docs/evidence/i5-marketplace-upgrade.json) · [#74 相对预算与缺源](docs/evidence/i5-marketplace-relative.json) |
| **生成质量门禁** | **`FAIL_DO_NOT_PROMOTE`** | 确定性结构、证据或公开合成夹具通过，不等于独立真实消费者语义评估通过；仍需同范围复验。 |

rc.17 当前候选变化见 [Changelog](CHANGELOG.md)；此前实测范围、原始证据与未验项目见[历史能力与质量状态](docs/quality-status.md)、[质量评测协议](docs/evaluation.md)和[兼容范围](docs/compatibility.md)。历史范围和退出条件见[迭代设计](docs/iterations/engineering-evolution.md)。

---

## 开发本仓库与文档导航

```bash
python -m pip install -e .
python tools/build_native.py
python tools/build_native.py --check
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python -m unittest discover -s tests -v
```

> 根 `skills/` 与 `.claude-plugin/` 中的分发产物由 [build_native.py](tools/build_native.py) 从 `src/agent_repo_kit/assets/skills/*/WORKFLOW.md`、内核与资源生成，请勿直接手改生成副本。贡献规范见 [AGENTS.md](AGENTS.md)。

- **使用与设计**：[接入指南](docs/getting-started.md) · [当前实现架构](docs/architecture.md) · [目标架构](docs/target-architecture.md) · [CLI 参考](docs/cli.md) · [本地运行与 Hook](docs/local-operation.md)
- **验收与演进**：[实仓对标与最终验收](docs/acceptance.md) · [支持状态](docs/compatibility.md) · [历史路线图](docs/roadmap.md) · [Changelog](CHANGELOG.md)
- **维护交接**：[HANDOVER.md](HANDOVER.md) · [已批准的迭代设计](docs/iterations/engineering-evolution.md)
