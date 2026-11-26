# I1 从工程目标导出 Change 验证义务

I1 基于 `main@4b2a3c9c8b364b090db9e971a0cb82c7aac938a7`。首次送审的运行内核 SHA-256 为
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

首次送审在 Linux x86_64、Python 3.12.14、OpenSpec 2.0.0 上完成。三位独立审查者分别检查需求与分发、运行时边界、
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

## PR 63 设计审查修复

设计审查对应提交 `05a6c12d13df2b69dc7c21ea191ce0cb428305ad`。修复候选及 Git 树见
[原 PR #63](https://github.com/YoloJoel/agent-repo-kit/pull/63)。修复候选的内核 SHA-256 为
`64af5124978a220d55906b576494fbf30101b94ba0fd36011f1c647c97b8cf6f`。环境为 Linux x86_64、Python 3.12.14、Node 24.22.3 和 OpenSpec 2.0.0。
本节记录作者的隔离本地验证，修复候选待设计者独立复审。

| 审查问题 | 回归与结果 |
| --- | --- |
| 显式旧比较点漏掉候选新增的输入 | 新增作用域内必读数据分别留在工作区和提交。两次 `ready` 均为 `PENDING`，命中 `baseline-late`，旧断言为 `NOT_RUN`，没有写锚点。 |
| 默认 `ready` 在已提交候选上误录原版 | 已提交候选触发 `baseline-late`。复现旧版误录锚点后，默认交付、显式旧比较点交付及 `check --base` 都要求有效原版。可核对的旧格式锚点经过归档后保持原字节，较新的合法原版也仍可通过较宽的 PR 比较点复验。 |
| 默认 `delivery` 漏掉已提交差异 | 只声明目录级范围的原生 Proposal 使用实际变更文件识别适用规则。候选提交前后，默认与显式交付均命中 `required-adr`。 |
| 原版锚点与初始化台账错配 | Git 原版晚于初始化，`ready` 与两种交付入口均按同一 Git 原版核对，合法更新在候选提交前后均通过。 |
| 新仓首个实现被视为旧行为 | `ready` 中目标仍为 `NOT_RUN`。首次交付验证实际目标，在首个提交前的暂存区、提交之后和连续复验均可通过。下一 Change 仍须说明已交付的旧行为。 |
| 文案路径跳过声明的消费方 | 空映射或悬空用例产生 `consumer-verification`。补齐映射后执行实际文档断言。仅有普通文案时执行零项业务检查。 |

| 本地验证 | 结果 |
| --- | --- |
| 修复前复现与规则核对 | 在审查基线执行两组回归，共 30 项、11 个失败项及子项。对照显式 Git 原版、提交后的必需 ADR、首次实现和文案分流，核对需要改动的判断位置。 |
| `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src:tests python -m unittest -q test_behavior_verification test_project_obligations` | 退出 0，32 项通过。另单独复跑原生 Proposal 从仓级收窄至新增路径的回归，退出 0。 |
| `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python -m unittest discover -s tests -v` | 退出 0，430 项通过（271.820 秒）。 |
| `python tools/build_native.py --check`、顶层函数重名检查、`git diff --check` | 退出 0。两个组装内核字节相同。 |
| 由离线 wheel 安装的 vendored CLI 对已提交候选执行默认和显式 `verify --phase delivery`，再执行 `check --base` | 三项均退出 2 并报告 `required-adr`。运行 ID 为 `20261126T083208-dd6f6e14`、`20261126T083209-f96da966`、`20261126T083210-fecb23ee`。 |
| 离线 wheel 构建、安装、初始化及 vendored `doctor` | 退出 0。消费者内核和随附工程指南与候选源文件逐字节一致。 |
| `python tools/qualify_openspec.py --output /tmp/i1-verified-native.json` 及 `openspec validate toolkit --type spec --strict --json --no-interactive` | 退出 0。使用 OpenSpec 2.0.0 的离线缓存。两项原生 Change 完成校验及归档，归档后复验通过。可控回归突变中保留行为断言失败，恢复后全部通过。 |

### 修复候选的原生夹具运行

- 首次交付 `20261126T083034-a6b43af1`，归档后 `20261126T083037-a786af75`。
- 下一轮原版 `20261126T083039-23a115dd`，候选 `20261126T083041-f32f8a98`，负控
  `20261126T083043-4cbe43e4`，恢复 `20261126T083045-6029a130`。最终本地 `check --base` 执行实际检查并通过。

专项性能实测、I3 跨组件评估、I4 独立留出、原 134 项 `schedule`、内部模型、模块 M、
Windows/macOS、原生模型宿主以及 GitHub Actions 为 `NOT_RUN`。本轮未变更发布资格。

## PR 63 独立复审后的修复

设计者在 `f60e4cc8677bf12eb509e1f4f2e5e21f7bd68d24` 上确认首轮六项用例通过，并关闭原第 4、5 项。
本轮修复随后发现的四条相邻路径，候选提交及 Git 树见 [PR #63](https://github.com/YoloJoel/agent-repo-kit/pull/63)。
运行内核 SHA-256 为 `e7bafa5d2ba228ca05f4f019c8cc0c1dc359d2954e3d55bfe75c85508ba7a757`。环境为 Linux x86_64、Python 3.12.14、Node 24.22.3 和
OpenSpec 2.0.0。以下为作者本地验证，设计者对修复候选的复审待进行。

| 路径 | 修复与回归 |
| --- | --- |
| 无 Git 的存量仓 | 按已建立的台账和快照核对作用域内完整路径集合和内容。新增输入即使能使旧断言通过，也得到 `baseline-late`，断言为 `NOT_RUN`。缺台账保持 `PENDING`。原输入和台账恢复后正常通过 ready 与 delivery，原快照字节保持一致。 |
| Proposal 晚于实现入库 | Proposal 历史定位差异。原版来源以显式旧版、与早期 Git 源码相符的内容或已提交的前一 Change 交付记录核对。后补 Proposal 的默认 ready 保持 `PENDING`。以旧格式模拟晚补锚点后，默认 delivery、显式旧基准及 `check --base` 均拒绝该锚点。真正完成前一 Change 后录得的原版通过默认和较早比较点复验。 |
| 交付范围 | 默认和显式 delivery 共用实际候选路径与范围规则。工作区及提交中的 `pool/config.json` 越界均触发 `scope`。重命名进入范围时仍核对旧路径。无越界差异的候选通过。 |
| 已提交的活动文档 Change | 已提交的 Proposal 通过显式 `docs/usage/` 范围与消费方声明路由后续文档 diff。工作区、已提交和删除变更均实际执行断言，破坏文档时失败，恢复后通过。未声明义务的普通 README 继续执行零项业务检查。 |

| 本地验证 | 结果 |
| --- | --- |
| 在审查头运行四个新回归 | 退出 1，七项及子项失败，分别复现四条路径。 |
| 安装 `skills/initialize-repo/scripts/initialize.py`，逐仓调用 vendored `verify` / `check` | 退出 0。8 个隔离仓用例全部通过。文档断言失败三次均退出 1 且实际执行一项检查，恢复后执行一项并退出 0。 |
| `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python -m unittest discover -s tests -v` | 退出 0，435 项通过（212.372 秒）。 |
| `python tools/build_native.py --check`、`git diff --check` | 均退出 0。组装内核一致。 |
| 离线 wheel 构建、安装、消费者初始化和 `doctor` | 退出 0。消费者内核和工程指南与源文件逐字节一致。 |
| `python tools/qualify_openspec.py --output /tmp/i1-r3-candidate-native.json`、现行 Toolkit Spec 严格校验 | 退出 0，现行 Spec 零问题。两项原生 Change 校验、归档及归档后本地复验通过，可控突变仍使原有回归失败。 |

原生夹具的首次交付、归档后复验、后续原版、候选、负控和恢复运行依次为 `20261126T085522-28571222`、`20261126T085524-900ed5e0`、`20261126T085526-f093e6e8`、`20261126T085527-7f1a4eca`、`20261126T085530-f9c64a8a`、`20261126T085531-8bd689fe`。

专项性能实测、I3 跨组件评估、I4 独立留出、原 134 项 `schedule`、内部模型、模块 M、
Windows/macOS、原生模型宿主及 GitHub Actions 仍为 `NOT_RUN`。

## PR 63 已接受状态与精确范围复验

设计者在 `5ad69fddfbe1632353e52d28e63d4f8e45914f9e` 上确认前轮四个反例符合预期，关闭默认与显式交付的范围问题。
本轮候选及 Git 树见 [PR #63](https://github.com/YoloJoel/agent-repo-kit/pull/63)。内核 SHA-256 为
`aa78d3874484941e374c357d88c66dc3f39beb368223fe67542ddff7d49b562b`。环境为 Linux x86_64、Python 3.12.14、Node 24.22.3 和 OpenSpec 2.0.0。
本节记录作者本地验证，新候选待设计者复审。

| 边界 | 结果 |
| --- | --- |
| 无 Git 存量仓的新增与删除 | 原版就绪后，使用精确路径的原生 Change 删除配置并更新台账。交付和原生归档布局下的复验通过。同一 Change 能读取原哈希，下一 Change 读到已接受的缺失状态。无关条目保留。随后补入同一旧配置会触发 `baseline-late`，移除后下一 Change 正常就绪。 |
| 初始 Git 字节、较晚已接受状态和旧锚点 | 合法交付后重新出现最早提交的字节，提交前后的默认 `ready` 均为 `PENDING`。晚补旧格式锚点在默认和显式交付中都被拒绝。旧文件名承载了新快照字节时，以当前证据判断。恢复真实原版后可按其提交重新验证，候选随后通过默认、真实原版和更早 PR 比较点。可核对的历史锚点与连续 Change 保持可用。 |
| 活动文档 Change 的文件和目录 | 已提交的 Change 在显式目录和精确文件范围上均路由消费方检查。后续正文修改分别在工作区和提交后核对，默认与显式 delivery 及普通 `check --base` 都能报告真实断言失败。删除时仍执行断言，恢复后通过。未声明义务的 README 执行零项业务检查。 |

原版证据不足时，恢复最后一次已接受的作用域输入，并对该提交执行 `verify --phase ready --change ID --base REV`。
若已有冲突锚点，在隔离工作树从已接受提交和批准的 Change 文档重建原版证据，保留旧记录供审查。随后带着新证据复验候选。

| 本地验证 | 结果 |
| --- | --- |
| 审查头定向复现 | 删除后的台账保留旧配置哈希，回到初始字节后误录原版，文件范围的普通检查误报通过。 |
| 原生安装入口和隔离仓中的 vendored `verify`、`check`、`change close` | 退出 0。11 个隔离用例通过，覆盖本轮边界矩阵及已关闭条目。 |
| `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python -m unittest discover -s tests -v` | 退出 0，437 项通过（319.940 秒）。 |
| `python tools/build_native.py --check`、`git diff --check`、离线 wheel 安装与消费者 `doctor` | 均退出 0。wheel 消费者的内核与工程指南匹配候选源文件。 |
| 两次 OpenSpec Change 的本地原生校验、归档、归档后复验及当前 Toolkit Spec 严格校验 | 退出 0。两轮均通过，小范围故障注入使保留行为断言失败，恢复后通过。 |

原生验证的首次交付为 `20261126T091622-23246ace`，第二次 Change 的原版和候选为 `20261126T091634-7b100608`、`20261126T091637-c5d2edde`。

专项性能、I3 跨组件评估、I4 独立留出、原 `schedule` 134 项、内部模型、模块 M、
Windows/macOS、原生模型宿主和 GitHub Actions 仍为 `NOT_RUN`。

## PR 63 原版证据与声明范围复验

设计者在 `081ef88529cf6bc5a8120a011539b5b7e70709db` 关闭无 Git 合法删除及文档精确文件消费方两项。
本轮候选及 Git 树见 [PR #63](https://github.com/YoloJoel/agent-repo-kit/pull/63)。运行内核 SHA-256 为
`be6ce57bf4c6ea524d58daeb46bb133e1274acb02610256b4775088fc3a1e2b7`。环境为 Linux x86_64、Python 3.12.14、Node 24.22.3 和 OpenSpec 2.0.0。
以下为作者本地验证，修复候选待设计者复审。

| 边界 | 结果 |
| --- | --- |
| 显式与默认 `ready` | 两入口使用同一已接受源码判定与作用域输入比对。中间版本交付后，候选恢复最早提交的相同字节，提交前后均为 `PENDING`，旧断言为 `NOT_RUN`，也未写锚点。恢复真实原版可取得证据，连续 Change、较早交付比较点和可核对的旧锚点通过。 |
| Proposal 的排除与正向声明 | 标明 `Out of scope` 的 README 从正向路径中排除，背景重复引用及围栏示例不改变正向声明。只改 README 时，提交前后普通 `check --base` 均执行零项业务检查。实际修改声明的指南时仍执行消费方断言。 |
| 首个实现与稳定范围 | 同一 Proposal 同时声明新增 `app.py` 和更新既有 `README.md`。源码未创建时即保留两条路径，目标为 `NOT_RUN`。候选在工作区及首个提交后保留范围和真实比较点，默认、显式 `delivery` 和 `check --base` 均执行并通过目标检查。 |

| 本地验证 | 结果 |
| --- | --- |
| 审查头定向复现 | 明知有较晚接受状态仍误录早期锚点、排除路径进入正向范围、首次实现前后范围漂移均复现。 |
| 原生安装入口与 vendored CLI 隔离用例 | 退出 0。13 个用例通过，包含本轮矩阵、无 Git 删除、精确文件与目录消费方及先前的范围回归。 |
| `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python -m unittest discover -s tests -v` | 退出 0，438 项通过（333.032 秒）。 |
| `python tools/build_native.py --check`、`git diff --check`、离线 wheel 与消费者 `doctor` | 均退出 0。wheel 消费者的内核和 Proposal 模板与候选源文件逐字节一致。 |
| 两次 OpenSpec Change 的原生校验、归档后复验和现行 Spec 严格校验 | 退出 0。原生两轮通过，负控仍能使保留行为检查失败，恢复后通过。现行 Spec 严格校验零问题。 |

原生夹具首次交付为 `20261126T093621-bbfaff9a`，第二个 Change 的原版和候选分别为 `20261126T093626-2d9a361d`、`20261126T093627-cc34413f`。

专项性能、I3 跨组件评估、I4 独立留出、原 `schedule` 134 项、内部模型、模块 M、
Windows/macOS、原生模型宿主和 GitHub Actions 仍为 `NOT_RUN`。

## PR 63 父目录与显式排除复验

设计者在 `7e610847afeebc89bf11bb1bb6ae58777110e047` 关闭前轮三项。本轮候选及 Git 树见
[PR #63](https://github.com/YoloJoel/agent-repo-kit/pull/63)。内核 SHA-256 为
`d79abbf070ab609f761c2a811390ee4233340dbdaf35903f577f468a7217881c`。环境为 Linux x86_64、Python 3.12.14、Node 24.22.3 和 OpenSpec 2.0.0。
本节记录作者本地验证，修复候选待设计者复审。

| 边界 | 结果 |
| --- | --- |
| 父目录内的排除项 | 提案同时纳入父目录并排除单文件、子目录与文案。交付校验和 Change 路由使用同一匹配规则，已提交和工作区内的排除行为改动均报错。允许的兄弟源码通过检查，排除项保留原台账状态。 |
| 重命名和文案 | 移出排除区时检查旧路径，移入排除区时检查新路径。默认和显式交付使用实际差异。普通 `check` 核对工作区，`check --base` 另含已提交差异。单改排除文案在提交前后均执行零项检查，包括该文件出现在工作流引用中的情况。 |
| 兼容 | 旧锚点在保留其字节的情况下按当前有效范围核对原版。保留原范围、无 Git 删除、文档精确路径、连续 Change 和台账回归。 |

| 本地验证 | 结果 |
| --- | --- |
| 审查头定向复现 | 排除文件在准备阶段被当成父目录内的旧行为，`ready` 错误要求补录。用审查头 wheel 安装的 CLI 另复现排除区新增行为后，默认和显式交付及普通 `check --base` 均错误退出 0。 |
| 原生安装入口与 vendored CLI | 退出 0。15 个隔离用例通过，覆盖文件、目录、重命名、兄弟路径、文案轻量检查及历史回归。 |
| `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python -m unittest discover -s tests -v` | 退出 0，440 项通过（307.523 秒）。 |
| `python tools/build_native.py --check`、`git diff --check`、离线 wheel 和消费者 `doctor` | 均退出 0。安装后的内核和 Proposal 模板与候选源文件逐字节一致。 |
| 两次原生 OpenSpec Change、归档后复验和当前 Spec 严格校验 | 退出 0。两轮原生流程通过，突变负例仍使既有回归失败，恢复后通过。现行 Spec 严格校验零问题。 |

原生夹具首次交付为 `20261126T103611-76a0592e`，后续 Change 的原版与候选分别为 `20261126T103617-89556704`、`20261126T103618-d589f4d2`。

专项性能、I3 跨组件评估、I4 独立留出、原 `schedule` 134 项、内部模型、模块 M、
Windows/macOS、原生模型宿主和 GitHub Actions 仍为 `NOT_RUN`。

## PR 63 混合类型重命名复验

设计者在 `4a5f2e064e2e28c61540995b097c5911b9f54a76` 确认显式排除、同类型跨界改名与普通文案路径。
本轮候选及 Git 树见 [PR #63](https://github.com/YoloJoel/agent-repo-kit/pull/63)，内核 SHA-256 为
`567d5c8145d9cb75da9762d758f143d30016a75a20b5654b2a6a6ff92f0daf49`。环境为 Linux x86_64、Python 3.12.14、Node 24.22.3 和 OpenSpec 2.0.0。
本节为作者本地验证，待设计者复审。

| 边界 | 结果 |
| --- | --- |
| Markdown 与受管配置跨界 | 同一结构化 Git 差异保留重命名两端。普通 `check` 和交付范围校验在任一端受管时核对两端。两个方向在工作区、暂存区和提交后均拒绝越界，差异包括 Git 可识别的改名后编辑。默认和显式交付一致，普通 `check` 核对待提交差异，已提交差异通过 `check --base` 核对。 |
| 允许和轻量路径 | 同范围的混合类型改名通过，旧锚点保留原字节。独立文案改动和仅涉及文案的改名执行零项业务检查。不相干的配置新增和文案删除各自判定。 |
| Git 状态 | 工作区未跟踪的目的路径通过临时索引参与 Git 重命名识别。用例核对真实暂存内容与对象库，验证前后相同。 |

| 本地验证 | 结果 |
| --- | --- |
| 审查头定向复现 | 两个跨界方向均错误通过普通检查，允许的同范围改名也遗漏 Markdown 一端。 |
| 原生安装入口与 vendored CLI | 退出 0。16 个隔离用例通过，用时 140.295 秒，覆盖本轮改名矩阵与历史回归。 |
| `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python -m unittest discover -s tests -v` | 退出 0。441 项通过，用时 302.409 秒。 |
| `python tools/build_native.py --check`、`git diff --check`、离线 wheel 和消费者 `doctor` | 均退出 0。原生生成物与安装后的消费者内核字节一致。 |
| 两次原生 OpenSpec Change、归档后复验和当前 Spec 严格校验 | 退出 0。两次原生 Change 及归档后复验通过，回归负控按预期失败，恢复后通过。当前 Spec 严格校验零问题。 |

原生夹具首次交付为 `20261126T105352-d6c3b23f`，后续 Change 的原版与候选分别为 `20261126T105356-90dea1db`、`20261126T105357-dcc715a7`。

专项性能、I3 跨组件评估、I4 独立留出、原 `schedule` 134 项、内部模型、模块 M、
Windows/macOS、原生模型宿主和 GitHub Actions 仍为 `NOT_RUN`。
