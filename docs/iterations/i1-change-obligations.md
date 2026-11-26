# I1 从工程目标导出 Change 验证义务

本轮基于 `main@4b2a3c9c8b364b090db9e971a0cb82c7aac938a7`。运行内核 SHA-256 为
`7bcd76857de09749468e9aea8be2746e50ddf1a3df6d16ea330060838a6602a8`。候选提交和 Git 树见 PR。
设计边界见 [I1 迭代设计](engineering-evolution.md)，
原生 Change 已归档到 [`derive-change-obligations`](../../openspec/changes/archive/2026-11-26-derive-change-obligations/proposal.md)。

## 使用方式

- 从消费者 `AGENTS.md` 读取工程标准和 [Kit 随附指南](../../src/agent_repo_kit/assets/engineering-standard.md)。
  已接入仓显式升级后可以通过同一个入口读取新版指南，项目已有工程规范保留原文。
- 从目标沿 L1 找入口、状态所有者和相关消费方，再对受影响的 L2 行为回源。Proposal、Design、ADR
  和行为计划承载获准变化、保留行为、未知项、负责人和证据。低风险文案仍走轻量检查。
- 在 `behavior-plan.json` 的可选 `consumers` 中把关键消费方映射到 `preserve`/`target` 用例 ID。
  空映射和悬空 ID 触发 `consumer-verification`。现有运行证据表明必需检查是否执行，断言是否真正
  观察消费方和拟议结果是否混入现行 Spec 由独立审查回源确认。
- 在原版运行 `verify --phase ready --change ID --base REV`，显式比较点用于核对旧 Git 内容；新仓的
  `target` 在目标执行前保留 `NOT_RUN`。候选使用 `verify --phase delivery --change ID` 或
  `check --base REV`。交付复验原锚点、快照哈希、回归及目标结果，接受候选谱系中晚于较早 PR 比较点
  的真实锚点，同时保留 Git 原始或正常检出源码的精确匹配。
- 普通 Change 在 Design 引用命中的现行性能契约或项目预算，按实际 diff 复核工况、消费者和证据。
  绝对门槛依约定工况验证候选，相对预算需要可比的原版与候选结果；没有相关义务时记录具体依据。

## 本地验证

Linux x86_64，Python 3.12.14，OpenSpec 2.0.0。三位独立审查者分别检查需求与分发、运行时边界、
原生消费者流程。只读审查限定在公开设计、本轮候选和隔离仓，作者负责实现与修复。

| 阶段 | 独立检查及结果 |
| --- | --- |
| 修改前 | 核对 I1 退出条件及原生入口；复现候选提交被当成原版和相同路径旧哈希错配；基线全量测试 413 项通过。验证原有新仓、存量仓运行路径和原生归档可用。 |
| 修改中 | 核对升级后指南入口与项目自有规范字节；用真实原版、候选和负控运行 vendored CLI；复核 Git 比较点、原版锚点的提交谱系、LF/CRLF 及 Git 索引标记并修复边界。 |
| 修改后 | 独立复跑正常与负向消费者流程，复查差异、原生分发、现行 Spec 和归档增量。全量回归发现组装内核中的辅助函数重名，修复后检查 216 个顶层函数无重名，再以最终版本复跑全量及消费者验收。 |

| 命令或对照 | 结果 |
| --- | --- |
| `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python -m unittest discover -s tests -v` | 退出 0，420 项通过（114.043 秒）。 |
| `python tools/build_native.py --check` 和 `git diff --check` | 均退出 0。生成内核、原生资源和工作流一致。 |
| `openspec validate derive-change-obligations --type change --strict --json --no-interactive`、`openspec archive derive-change-obligations --yes --json`、`openspec validate toolkit --type spec --strict --json --no-interactive` | 均退出 0，新增一项现行 Requirement，严格校验零警告。 |
| 离线 `python -m pip wheel --no-deps --no-build-isolation --no-index`，安装到临时目录，再用 `python -m agent_repo_kit ... init` 建立消费者 | 退出 0。wheel 和消费者中的新版指南、模板、vendored 内核按源文件核对；实际 `python hack/ai/ark.py doctor` 退出 0。另从 I0 安装器显式升级，项目自有标准哈希不变，AGENTS 可访问新版指南。 |
| 新仓 `add-greeting` | 原版 `ready` 退出 0，未执行目标且未产生锚点。实现后实际断言通过。原生 Change 严格校验及归档、现行 Spec 校验及 vendored 归档后复验均退出 0。 |
| 存量仓 `add-offset` | 原版 `ready` 只执行既有消费方断言。候选 `delivery` 的保持和目标断言均通过。原生校验、归档和归档后复验退出 0，原锚点与快照字节保持一致。 |
| 已提交候选上补录原版、关键消费方漏映射、交付仅选 `--check target` | vendored `ready`／`delivery` 各退出 2，`PENDING`。分别命中 `baseline-late`、`consumer-verification` 和必需消费方检查 `NOT_RUN`。同路径原版哈希错配、已初始化的候选台账、Git `assume-unchanged` 与 `skip-worktree` 另有 [行为验证回归](../../tests/test_behavior_verification.py)。 |
| 提前把目标写进当前 Spec | 独立审查拒绝提升。新仓目标尚未实现且为 `NOT_RUN`；另在 `config-relay` 公开夹具复跑离线接受、重连、重试，观察到 `duplicate` 且无 transport 消息，与人为加入当前 Spec 的拟议回放结果冲突。 |
| 仅修改 README 文案 | `check --base REV` 退出 0，零项检查，没有新建 Change，未启动已有项目 benchmark。依据是 diff 范围不触及性能条款适用路径。 |

隔离消费者从生成的 `skills/initialize-repo/scripts/initialize.py` 初始化，三个 `hack/ai/ark.py` 指纹均与本页内核一致。

| 夹具 | 原始和候选快照 | 原始、候选和归档后运行 ID |
| --- | --- | --- |
| `add-greeting` | 原始 `22297318e1a8457d79ce0fa90a2cccf73d79f472`；候选在该提交的隔离工作区增加目标实现和断言 | `20261126T071523-e1ca27a4`、`20261126T071523-e1f10034`、`20261126T071524-5ca48349` |
| `add-offset` | 原始 `937265102deec1361fcc2e194bd15e227a3ff1f6`；候选 `f7bd90b05832e0e39b529c5d3dc735677627771c` | `20261126T071527-66b005af`、`20261126T071528-618f2b11`、`20261126T071530-34dbc769` |
| README 文案 | 原始 `f5d90046b8a6db01b2fa856696334ee139357631`；候选在该提交的隔离工作区仅改 README | 原生轻量检查，命令数 0 |

`add-offset` 锚点 SHA-256 为 `27173c957d42472c928cef3bff191fde2794575537c910f1b83fe1efddabfe60`，
原始快照 SHA-256 为 `1d027d67cf9112fface15928b45a061e124d98da477a5573013b287db18fb90d`。

I1 验收范围为公开小仓、普通 Change 指南及本地工具行为。专项性能测量与定量门槛判定、I3 连续 Change
继承试验、I4 留出评估、原 134 项 `schedule` 复验、内部模型、模块 M、Windows/macOS 和原生模型宿主
会话均为 `NOT_RUN`。生成与发布资格沿用 [质量状态](../quality-status.md)。
