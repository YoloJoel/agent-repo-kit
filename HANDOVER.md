# agent-repo-kit 维护交接

## 当前状态：rc.16 生产输入与审阅证据对账评估候选

| 项目 | 状态 |
| --- | --- |
| 公开分发 | [Claude Marketplace](.claude-plugin/marketplace.json) 固定到 `0.4.0-rc.16`（源码 `b821eff1a5b1c849ed1214e854a46663fd6fd36b`），插件、包、内核版本一致。既有 [rc.14 GitHub 评估预发布](https://github.com/YoloJoel/agent-repo-kit/releases/tag/v0.4.0-rc.14) 保持原标签与证据，不移用旧版资格。 |
| 历史评估 | rc.14 候选在 Linux 上通过 Python 全量 **673/673**（零跳过）与原生 OpenSpec 2.0.0 strict；[#132](https://github.com/YoloJoel/agent-repo-kit/pull/132) 的 Mac 公开夹具 I4/I5 均为 `SIM_PASS`。切换索引时另在云端 Linux 验证了所固定源码的初始化与 `rc.13` → `rc.14` 升级。 |
| 本轮修复 | [#142](https://github.com/YoloJoel/agent-repo-kit/pull/142) 已独立复审合入，核对生产输入、源范围与不可变审阅收据。修复树云端 Linux 全量 710 个用例中 709 PASS、1 ERROR（原版同样受 AF_UNIX 权限限制）；同字节公开 socket 单例在 Mac 补测 1/1 PASS，零 FAIL、零 SKIP。rc.16 仅版本、生成分发资产、变更记录及 pin 文档更新，原生分发 11/11、OpenSpec strict、wheel 及缓存字节核对通过。云端 Linux Claude Code 2.1.322 临时索引实装 rc.15 → rc.16，合成旧仓保留冻结队列、既有收据与人工资产，旧假 PASS 转 PENDING 后由有效重审恢复；全局 onboarding 仍 PENDING。实际业务仓、Windows 宿主未验证。 |
| 下一步 | 维护者按 [README](README.md#快速开始)更新插件，再执行随插件初始化助手的 `--upgrade`，保留已冻结任务，按 next 续跑。Windows 宿主验证为 `NOT_RUN`，非正式 I4/I5 的替代。 |
| 本轮不再安排 | 正式 I4/I5、生产 Codex 调度、真实模型调用及原生 Skill 调用未验证，正式 I4/I5 保持 `NOT_RUN`；生产推广仍为 `FAIL_DO_NOT_PROMOTE`。Mac 模拟通过不改变这一判定。 |

接手先看本节、[现行工具包 Spec](openspec/specs/toolkit/spec.md)和[质量状态](docs/quality-status.md)。下方按发生时点保留历史，不是当前待办；有关 `rc.13`、正式验收前置条件与当时阻断的描述按各自记录理解。[目标架构](docs/target-architecture.md)和[迭代设计](docs/iterations/engineering-evolution.md)记录范围与退出条件。

**主线回归维护（不改 rc.14 标签）。** I2 治理回归由合成且已标记的时间样本驱动，继续实跑服务和守卫，保留性能阈值、采样条件以及正常、超窗、拒绝和归档恢复等断言。真实墙钟取证入口仍需显式设置 `ARK_I2_EVIDENCE_DIR`，详见 [I2 取证说明](docs/iterations/i2-performance-evidence.md)。本变更不升级评估版、运行时代码或正式验收状态。

## L2 持续调度维护（rc.15 / [#140](https://github.com/YoloJoel/agent-repo-kit/pull/140) 的历史接续修复）

已有冻结队列的业务仓在升级后读取 `ark baseline behavior-tasks status`，使用
`next.capability`、`next.stage` 与 attempt 回执续跑，无须重做 L1 或清空已有产物。
`baseline next` 优先呈现未完成的 L2；只有当前队列进入 `DRAFTS_COMPLETE`
后才开始全范围 readback 和审计。显式部分 readback 是诊断证据，不是完整性声明。
最终语义验收、业务执行和 Marketplace 安装是独立验证；真实业务仓由维护者本地续跑。

## rc.16 质量加固（已独立复审合入）

覆盖判定对所有登记生产输入核对当前模块审查证据，支持性排除不再等同于文件已审查；
discovery 的 specified 候选须绑定候选源所属能力的实际 Requirement 与 source case。
onboarding 对所有当前 source-first/recheck 审计的来源范围取并集，对未审查生产输入继续 PENDING；
next 将模块审查欠账归入 discovery 并展示数量；独立复核退回的目录/文件替换计数与
拒绝的模块审查收据失败关闭已修正：当前计数仅按当前输入的去重路径，旧移除仍保留发现；
非空 reviewer、实际范围和知识登记/导航核验后才推进覆盖，失败不会生成已审覆盖。
第二轮复核的非空 reviewer 旧账假 PASS 亦已加固：每个有效已审行须匹配真实不可变模块
review snapshot 的源、文档、reviewer 与记录摘要（兼容 CRLF 文档的历史规范化快照），
同文档分批历史合法收据继续有效；缺收据仅置 PENDING，保留旧证据。合法退役的
原始静态审阅需同时匹配不可变退休事件、当前决定哈希与原始审阅快照；退役条目去除
决定/生命周期字段后必须精确匹配其原始 snapshot，不得将已损坏的 reviewer 或 source 收据
通过退役事件固化为可信；保留其历史事实
而不恢复为当前承诺。工作流要求独立反查源范围、补齐既有
冻结队列、精确观察高风险分支及副作用。DRAFTS_COMPLETE 仍仅表示草稿队列闭合，
现有行为和执行验证门槛保持不变。合成反例回归及实测限制见 [#142](https://github.com/YoloJoel/agent-repo-kit/pull/142)，
真实业务质量仍待维护者独立本地复验。正式 I4/I5 不安排，生产仍 FAIL_DO_NOT_PROMOTE。

## 历史交接记录

**消费仓能力索引（已合入并验收，2026-11-27）。** [PR #66](https://github.com/YoloJoel/agent-repo-kit/pull/66) 经 Astra 独立审查的头为 `576b838a1318139780984ef71714019b992c2dc5`，合并提交为 `145e7b65bdec7d576de68ed00321d679995e87b2`。消费仓可用 `ark baseline capability-index` 只读查询，并以显式 `--write` 刷新已有项目上下文中的索引。新增承诺已同步到[当前工具包 Spec](openspec/specs/toolkit/spec.md)。验收依据见[归档设计与矩阵](openspec/changes/archive/2026-11-27-add-consumer-capability-index/design.md)和[任务记录](openspec/changes/archive/2026-11-27-add-consumer-capability-index/tasks.md)。

在 Linux x86_64、Python 3.12.14 上用同一 OpenSpec 2.0.0 显式运行原生复验。审查头全量 **477/477**，A–E、审查问题和证据删除与破坏的定向回归 **40/40**，PR 前基线全量 **469/469**。普通仓与原生治理仓的安装验收、分发产物一致性检查和当前 `toolkit` Spec 严格校验均通过。两个无缓存工作树从同一提交重建出逐字相同的索引。

空知识聚合或结构 PASS 无业务实跑。索引按现行需求、已接受的下游断言与候选修订的执行证据判定。归档或运行绑定缺证时保留可核验的义务、链接及较新的尝试，受影响能力显示待核验，已证实的当前失败仍显示。显式刷新保护原生业务输入。已验证 A 独有输入变更时 B 的结论保留，也验证两轮原生 Change 下的下游回归拦截与旧报告拒绝。相关回归保留在[消费仓测试](tests/test_capability_index.py)。

仓库级 `openspec validate --all --strict` 在 PR 前基线与审查头均有相同的 9 条历史诊断。未设置 `ARK_I2_NATIVE_OPENSPEC` 时，两个版本的模拟归档夹具均复现 `spec-repeated-purpose`。完整原生复验须按下文验证版本并显式设置该变量。

**原生文档校验按实际差异路由（已合入并验收，2026-11-27）。** [PR #67](https://github.com/YoloJoel/agent-repo-kit/pull/67) 的最终头为 `c8fb43c65f780ab5cd43d68e409c562bd564a3a7`，合并提交为 `f373e004591a7b3afc0f1058220ef0ad51c029fb`。项目可显式配置 `policy.checks[].also_on_paths`。本地 `ark check` 用 Git 比较选择确切文件，按既有命令执行或复用本次同输入结果，单列 `document_checks` 和日志。未获比较基线佐证的绑定、缺工具和运行中输入变化会留下待核证据。普通旧仓与无关文件保持原路由。原生决定登记写适配、索引自动写入、通配路由和远端工作流留待各自批准的范围。

Astra 独立批准的产品头为 `3ddd2c7078f6c69b7e0093270b2ead1d07081e95`。Linux x86_64、Python 3.12.14 和原生 OpenSpec 2.0.0 上实跑全量 **499/499**、定向 **75/75**，九项反例均关闭。两轮原生 Change、安装入口、I3 六组历史检出矩阵、分发一致性及当前 Toolkit Spec 严格校验通过。复验入口见[消费仓测试](tests/test_document_checks.py)、[OpenSpec 归档](openspec/changes/archive/2026-11-27-route-native-document-checks/design.md)和[本轮 PR 的验收记录](https://github.com/YoloJoel/agent-repo-kit/pulls?q=is%3Apr+head%3Afeature%2Fnative-document-check-routing)。

独立复审退回 `64039f9aed49eeea93b1e60bb46d5673a121267c` 后，安装回归覆盖暂存区与工作树分叉、运行中新命中、无 Git 的原业务门禁、语义相同的 JSON 注册键，以及运行后断言原件删除或替换。按确切暂存对象和工作树字节核对受检输入；分叉与新增而未经本次验证的文件保持待核。无 Git 继续运行原业务检查并保留真实失败。成功结果发布或复用前核对当次日志和断言报告原件。全量、两轮原生归档和历史诊断的执行记录随本地候选交付。

复审 `6777a20deaa0a54084acf828018fe5a8835aeb2b` 确认上述五项，并新增部分暂存、文档校验生成未归属源码、合法 CRLF 暂存三项反例。触发暂存证明时，在隔离 Git 视图内按暂存的版本化属性核对命令的全组输入及模式。未知或分叉的转换待核，比对期间禁用外部过滤器。最终实际差异重新经过原有业务归属与重叠门禁，保留已执行的文档结果，新增未归属源码当次即阻断。安装红绿、原生全量与已知基线诊断随修订候选交付。

复审 `5817de21c9d89878a10ca58e543c1ca5009c5574` 确认上述八项，退回仅机器级 `core.autocrlf` 或 `core.eol` 可使同一暂存树在工作区与干净克隆结论不同的问题。本轮暂存证明独立重建版本化字节和模式。机器设置造成受检字节不符时待核，字节可重建或已版本化的 CRLF 可验证。I3 旧档继续使用历史指纹恢复入口及其原有回退规则。随候选保留安装红绿、嵌套属性、原生 Change 和历史恢复的实跑记录。

**消费仓决定登记写权（第一切片，已合入并验收，2026-11-27）。** [PR #68](https://github.com/YoloJoel/agent-repo-kit/pull/68) 的三个远端提交由 Astra 逐个独立审查，最终头 `13e715076ac9e839064f3a32ea5fd1d48069800c` 获批，合并提交为 `bf914673c54f55098d473d038136197f9b4dd598`。初始化只为 Kit 自己创建的源及派生视图建立写入凭证。原生及归属未明的决定源可读，写操作在预检时退出。旧 Kit v1 用 `ark decision migrate` 查看确切路径和原字节摘要，经维护者确认后采用。写失败恢复本次部分更新并保全人工编辑。验收入口见[回归测试](tests/test_decision_ownership.py)及[归档设计](openspec/changes/archive/2026-11-27-preserve-native-decision-ownership/design.md)。

Astra 对 `9f26ad9b1ebd4ad5e5da5d327d5f289c7f287480` 复现三项 P1。本次修订在发布和回滚时保留实际移出的文件，以不覆盖已有文件的方式发布。人工编辑保留在原位或错误报告所指的恢复位置。受保护目录中的合法 Baseline 可继续安装，跳过可选决定写入器。干净 LF 和 CRLF 检出按已提交对象、匹配的暂存条目及版本化属性核验确切字节。实际手改及无法验证的转换保留原件。复验覆盖安装 Skill 和 wheel、发布边界上的人工保存和故障、目录映射及无缓存检出。

上一修订在 Linux x86_64、Python 3.12.14 和显式指定的 OpenSpec 2.0.0 上原生全量 **511/511**、定向 **30/30**。两种安装入口各实跑六个发布与回滚、七个检出和三个目录用例，均验证 Marketplace 固定版 wheel 的 CRLF 旧仓升级与显式迁移。分发一致性、新 Change 和当前 Toolkit Spec 严格校验通过，原生归档重放得到逐字相同的当前 Spec。基线和候选仍有相同的 9 个历史全仓严格校验失败目标，模拟归档 `spec-repeated-purpose` 单列。

Astra 对 `dbe8d09916a3057b9f3d43f69202112ee4bd89ac` 发现一处剩余 P1。编辑器可经原文件句柄改写移出的台账，导致旧清单所绑定的版本在回滚后无处可取。本修订在发布前独立存放已审核字节，回滚逐文件保全原位和暂存编辑，并报告可核验的恢复副本及 SHA-256。维护者可先保存人工版本，再用报告指定的副本恢复原路径并重试。

#68 最终版以显式指定的 OpenSpec 2.0.0 实跑原生全量 **512/512**、定向 **31/31**。安装 Skill 和 wheel 各重放最终核对与清单 I/O 失败两条分支，均用提示中的路径和摘要恢复未提交的旧台账并成功重试。两种入口还实跑六个发布、八个检出及三个目录用例。多文件编辑、原位与暂存冲突及干净回滚收尾通过回归。分发一致性、新 Change 和当前 Toolkit 严格校验通过，归档重放逐字一致。全仓历史 9 个失败目标和模拟归档 `spec-repeated-purpose` 与基线一致。

**保护能力索引宿主与原生校验输入（第二切片，已合入）。** [PR #69](https://github.com/YoloJoel/agent-repo-kit/pull/69) 的三个远端提交已逐个审核，获批头为 `c22a6d6cf7538c42885093fb40602b38c0076b3c`，合并提交为 `25bfe63709ea3fd328041f95d833c8def1b8ef3c`。 `ark baseline capability-index --write` 在指定宿主是原生文档校验的精确 `also_on_paths` 输入时拒写，报告路径和检查名。工作树、暂存区、`HEAD` 和活动 Change 的确切 Git 比较基线均参与保护，发布前重查。证据缺失或过期时，使用维护者确认的 `--base REV` 建立比较。Git 父仓中的项目按自身相对路径验证每份策略，未知策略版本保留原件。预览保持只读，独立合格宿主可重复刷新。原生校验路由、执行证据及业务执行计数仍按各自入口判定。验收入口见[能力索引回归](tests/test_capability_index.py)及[归档设计](openspec/changes/archive/2026-11-27-protect-capability-index-document-inputs/design.md)。

安装 Skill 和 wheel 均复现主线的 `bound_refresh` 红例。Astra 随后在 `5aa4b6ecff6e6947982517d1c4805ea3e65a874f` 发现活动 Change 比较基线、Git 子目录和策略版本三项缺口。两种安装入口各重放六个反例，每次均改写原件并使原生校验从通过变为失败。修订后每种入口通过 24 个复审矩阵用例、4 个交互回归及旧收据升级和多重 Git 比较对照。拒写时原件逐字保留。原生校验如实返回 PASS 或 FAIL，业务执行数为零。独立宿主可重复刷新。

Linux 上先核对 OpenSpec 2.0.0，再显式设置 `ARK_I2_NATIVE_OPENSPEC`，实跑原生全量 **519/519**、定向 **47/47**。分发检查、新 Change 与当前 Toolkit Spec 严格校验通过，归档重演逐字生成同一份当前 Spec。全仓严格扫描与主线同为 3/12，九项历史失败目标及诊断逐条一致。未启用原生工具的模拟归档在两树均单独复现 `spec-repeated-purpose`。该版本随后由 Astra 独立复查。

Astra 在 `67a8c21b83bb6c7d1e2f43449d335505b2832bb2` 实测四项写保护缺口。修订将公开验证阶段及验证身份用于比较判定，按同一 Change 路径和候选的原始运行替代关系、以及仍可核对的发布副本确认当前基线。恢复旧投影不能重新获得写权。活动指针存在时必须能核实身份。导航、运行投影和拒写判断按实际 Change 根区分活跃目录与归档子目录。最终候选随后获批并通过 PR #69 合入。

本次修订在安装 Skill 和 wheel 上各重现四项红例，修订后逐项拒写并保留原件及原生校验通过结果。两种入口各通过 24 个既有矩阵场景、11 个比较对照和 6 个交互回归。Linux 上用显式核验的 OpenSpec 2.0.0 实跑原生全量 **521/521**、定向 **49/49**。分发、当轮 Change 和当前 Toolkit 严格校验通过，原生归档重演逐字一致。全仓九项历史严格诊断和不绑定原生工具时的模拟归档差异保留前述口径。

**已登记未决问题的只读视图（第三切片，已合入）。** [PR #70](https://github.com/YoloJoel/agent-repo-kit/pull/70) 的两笔远端提交经独立核对，审查头为 `3ea851cdc968fe863f3cd654bb296c579e670da0`，合并提交为 `3b3fd24c2e35fe3b21902428ea53e2354968d1f4`。从 PR #69 合并提交独立实现。预览和显式生成的 Open items 投影现有台账中可精确归属的未决问题，共享文件可关联多行。来源不透明、缺失或范围不完整时保留来源和待核说明。解决后仍可从原台账冷检出回查。登记或解决后若原规则判旧证据过期，请按原 run ID 回读，需要当前结果时运行 `ark baseline verify` 或现有 Change 验证命令。验收设计见[当轮归档](openspec/changes/archive/2026-11-27-show-registered-open-questions/design.md)。

安装 Skill 与 wheel 各在同一消费仓目录对照主线与候选，九组完整原有 JSON 字段逐值相同，包括候选、最近实跑、非空归档历史、新鲜度、运行 ID 和指纹。两种入口各通过三个定向验收，覆盖问题归属、零写预览、原生宿主保护及显式写入幂等。Linux 显式绑定 OpenSpec 2.0.0 后，原生全量 **523/523**、定向 **64/64**；分发、当轮 Change 与当前 Toolkit strict、归档逐字重演通过。九个历史 Change 的全仓 strict 诊断与基线一致，模拟归档差异单列。

独立复审发现，已通过覆盖检查的地图若同时用 `shared.py` 和 `./shared.py` 登记同一文件，未决问题只连到前一行。视图现按同一仓内路径键匹配地图和问题 scope，保留原始拼写、出处及文件存在检查。地图登记和证据比较沿用既有规则。

修订在安装 Skill 与 wheel 上分别重放复审，两个合法拼写均关联 A、B 两行，原件和覆盖记录保留。两入口各通过四项 CLI 验收及九组同一运行证据的完整原有 JSON 对照，含非空归档历史。显式绑定 OpenSpec 2.0.0 后原生全量 **524/524**、定向 **65/65**，分发、当轮 Change 与当前 Toolkit strict、归档逐字重演通过。全仓九个历史 Change 诊断及模拟归档差异与基线一致。

**已知基线局限。** 设计者确认，当前发行线可能把同一输入只归给通过 argv 声明的行，漏掉由其他行的 `observation_inputs` 声明的共有输入。该证据归属局限独立记录，留给单独的证据比较变更。

**已采纳索引的只读刷新提示（第四切片，已合入并独立联验，2026-11-28）。** [PR #71](https://github.com/YoloJoel/agent-repo-kit/pull/71) 的审查头为 `3ba5282cdaad4371ee074ee797c6f41c9cd43e83`，合并提交为 `58ca9a87355d327fdb078a5a4b4862635b36dfec`。查询比较实际受管块与原有持久渲染，报告宿主、状态、原因和适用的显式命令。带明确比较基线的本地检查仅在最终实际差异涉及已采纳索引时追加提示，原生和业务执行结论仍由既有检查产生。人工字节、受管块保护和原生校验输入沿用已有守卫。未封存的实跑留在查询，持久正文沿用已有渲染规则。设计见[当轮归档](openspec/changes/archive/2026-11-27-advise-adopted-index-refresh/design.md)。

安装 Skill 与 wheel 各通过四项验收，原始查询与检查结果同主线逐值对照，原有结论、证据和执行计数一致。A 独有源改变时旧证据过期，B 仍当前。真实业务和原生失败、执行次数、最终差异、保护状态、冷检出和只写受管块均已实跑。显式绑定 OpenSpec 2.0.0 后原生全量 **528/528**、定向 **69/69**。分发、当轮 Change 与当前 Toolkit strict、原生归档逐字重演通过。全仓九个历史 Change 诊断及模拟归档差异单列。

Astra 在 `d898f2d5e087e76f3a194a8727f13358db931cfc` 的两种安装入口复现三处提示路由问题。修订后，已采纳宿主的受管块副本触发原有冲突提示，普通 Markdown 维持快路径。归档根的说明文件跳过，已识别的归档记录变化继续触发。Git 子目录只用自身的项目相对路径匹配提示输入，父仓同名文件不会串入。相关用例保留在[消费仓测试](tests/test_capability_index.py)，原有业务 FAIL 和退出状态由既有门禁给出。

本次路由修订在安装 Skill 和 wheel 各通过 **7/7**。两种入口均重放三个独立问题，并核对普通说明、已识别归档及父仓同名文件对照。显式绑定 OpenSpec 2.0.0 后，原生全量 **531/531**、定向 **72/72**。分发、当轮 Change 和当前 Toolkit 严格校验、原生归档逐字重演均通过。九个历史失败目标及模拟归档 `spec-repeated-purpose` 与基线相同。

Astra 在 `272f29e32f04652ebb5485980210327cfe73be62` 确认前三项修订，另复现 Git 子目录加无关原生文档绑定时的提示漏报。提示现在区分文档路由缺少差异与已核实的空差异。缺少差异时沿用已有只读 Git 查询和项目相对路径匹配。原生文档 PENDING、业务 FAIL、实际命令计数和退出码仍由既有门禁决定。

合入前的组合回归在实际 Skill 和 wheel 各通过 **8/8**。同输入对照确认项目内改动有提示，空差异、父仓和相邻项目同名文件改动无提示。原生 PENDING、业务 FAIL、零次项目命令和原退出码均保留。显式绑定 OpenSpec 2.0.0 后，原生全量 **532/532**、定向 **73/73**。分发、当轮 Change 和当前 Toolkit 严格校验、归档逐字重演通过。九个历史失败目标及模拟归档差异与基线一致。

**四切片合并后独立联验通过（2026-11-28）。** 决定登记写权、索引宿主保护、未决问题视图和只读刷新提示分别通过 PR #68–#71 合入。设计者使用 OpenSpec 2.0.0 在 `main@58ca9a87355d327fdb078a5a4b4862635b36dfec` 独立验收。空仓起步、普通已有仓和原生治理仓三类合成消费仓各用独立安装的 Skill 和 wheel 实跑通过。[固定测试提交](https://github.com/YoloJoel/agent-repo-kit/commit/58ca9a87355d327fdb078a5a4b4862635b36dfec)

原生治理仓的两个安装入口均完成 `extract-sequence-owner` 和 `add-batch-ingress` 的真实 OpenSpec 归档，第二轮从包含首轮归档记录的提交创建无运行缓存的 worktree 接续。第二轮注入订阅排序回归后，下游 `transport` 业务实跑返回 FAIL/1。重放旧报告得到 PENDING/2，重新实跑得到 PASS/0。最终冷克隆可回查两笔已封存运行的历史 PASS，本次归档后的新 HEAD 上当前业务行显示 STALE。

独立验收证据包为非公开证据包 `kit-main-58ca9a87-final.zip`，SHA-256 `60e8ffce14a962a7bd00463f38ae92a2e5ab52220691c2055e0b25366272425f`。包内 `REVIEW.md` 和 `matrix.json` 索引安装矩阵、原始命令记录和归档证据。仓库级 OpenSpec strict 实跑为 **3/12**，九个既有 Change 校验失败。共享输入归属专项、正式 I4、GitHub CI 和发布均为 `NOT_RUN`。

**I5 本地安装与升级兼容（#73 已合入，2026-11-28）。** [PR #73](https://github.com/YoloJoel/agent-repo-kit/pull/73) 的独立复验为 **8/8**，合并提交为 `5b85b60260ed36af5f8a19453e179a92f48c3a29`。从 [#72 合并后的固定提交](https://github.com/YoloJoel/agent-repo-kit/commit/68872df8789bb37da1053986ed16277b1764f3f7) 实装候选 Skill 和 wheel，从公开 Marketplace `0.4.0-rc.13@ed21df0fa4ec8c8f4e177bb67cd83b999217fdad` 实装旧版。两内核都显示 `0.4.0-rc.13`，源提交和消费仓实际内核 SHA-256 不同。[复跑驱动](tools/qualify_marketplace_compat.py)和[资格记录](docs/evidence/i5-marketplace-upgrade.json)索引实际命令、退出码、原始报告和可恢复快照。

两种安装入口的旧版 `ark check --base` 均实跑 `batch-output` 并返回 PASS/0，新性能义务为 `NOT_RUN`。登记公开兼容守卫后，旧版 `ark baseline verify --check measure` 返回 FAIL/1，守卫退出 2、零采样。显式升级后在相同条款下实跑，越界 9/9/9 返回 FAIL/1，不可比 6/6/6 返回 PENDING/2，合格 3/3/3 返回 PASS/0。业务用例均通过。专项 Skill 文档的 delivery 命令也实跑 PASS/0，纯文档对照零采样、零业务执行。

两种入口均在写前拦下受管文件冲突，恢复旧内核的确切字节后升级成功。旧运行报告、原生归档与 Spec、项目策略、人工区、未跟踪和脏文件逐字核对。旧 READY 锚点作为历史保留，合格对照从已确认的原始检出显式建立当前 READY。重复升级的托管变更为空，初始化报告按既有行为刷新。已核对三个候选 Skill 的安装文件。#73 的采样为绝对预算，后续相对配对和缺源结果见下文。活模型发现、宿主 Marketplace 客户端、其他平台、正式 I4、发布和远端 CI 为 `NOT_RUN`，发布资格仍为 `FAIL_DO_NOT_PROMOTE`。

复跑驱动提交 `91b8f751988982d5beb81cc054fb5c52d08b93fd` 在 Linux x86_64、Python 3.12.14 上显式绑定 OpenSpec 2.0.0。原生全量 **532/532**、定向 **35/35**、分发一致性和当前 Toolkit Spec 严格校验均通过。已从 [资格记录](docs/evidence/i5-marketplace-upgrade.json)所列 Library 验收包恢复八个合成消费仓快照。全仓 strict 和模拟归档沿用前序诊断，本轮未重跑。

**I5 相对预算配对与缺源（#74 已合入，2026-11-28）。** [PR #74](https://github.com/YoloJoel/agent-repo-kit/pull/74) 的两个提交已获 Astra 独立批准，合并提交为 `a8e41f3950e8450c57fe36a27355b729b5de4047`。该轮从固定 `main@5b85b60260ed36af5f8a19453e179a92f48c3a29` 复用公开旧 Git pin、实际 Skill 和 wheel 安装入口。升级后，从已核对的原始检出实跑 `verify --phase ready`，两种入口均得 `6/6/6`。`ark check --base` 候选分别实跑 `3/3/3` 与 `9/9/9`。绝对上限 12 全部 PASS，相对上限 +25% 对应 −50% PASS/0 与 +50% FAIL/1。`verify --phase delivery` 复现 PASS/0，原始 receipt、候选报告、run ID 和采样摘要可互查。

只有旧业务 PASS 且无可比原始采样时，以及采集输入 `fixtures/measurement-load.json` 缺失时，两种入口均返回 PENDING/2、零采样，业务断言仍实跑通过。恢复采集输入后由新 run 得到 PASS/0。旧版结果及已冻结的原始采样逐字保留。未声明该文件时，独立范围门禁返回 FAIL/1，性能仍为 PENDING。原始试跑已保存在 [资格记录](docs/evidence/i5-marketplace-relative.json)所列证据中。[复跑驱动](tools/qualify_marketplace_relative.py)分 `old` 和 `upgrade` 两阶段，升级前检查点已从 Library 回读并恢复。该轮不含宿主安装，后续宿主结果见下文。

驱动提交 `1e10a71a12d9f875305b17bd3b3262cdcf995423` 在 Linux x86_64、Python 3.12.14 上显式绑定原生 OpenSpec 2.0.0。全量 **532/532**、定向 **35/35**、分发一致性、当前 Toolkit Spec 严格校验和 #73 绝对预算驱动的双入口复跑均通过。全仓 strict 和模拟归档的历史诊断本轮未重跑，发布资格仍为 `FAIL_DO_NOT_PROMOTE`。

**I5 Claude Marketplace 候选安装（#75 已合入，2026-11-28）。** [PR #75](https://github.com/YoloJoel/agent-repo-kit/pull/75) 的两个提交已获 Astra 独立批准，合并提交为 `a343e4264a4a3b3021fd65407316c593e00d31a2`。Claude Code `2.1.332` 在两套全新隔离配置中从临时 Marketplace 索引安装 `a8e41f3950e8450c57fe36a27355b729b5de4047`。实跑 Git 记录包含公开 HTTPS URL 的浅克隆、固定 SHA 获取和检出。安装清单登记该 SHA，缓存中两份清单及三个 Skill 目录内共 26 个文件与 Git 对象逐字一致。原公开目录的 `0.4.0-rc.13@ed21df0` pin 保留。[原始安装与复跑索引](docs/evidence/i5-claude-marketplace-install.json)

用缓存内初始化器接入两个合成仓，均运行普通 `ark check --base`。没有调用 `optimize-performance`，业务断言通过，性能上限 6 对应实测 `9/9/9` FAIL/1、`3/3/3` PASS/0。两次隔离配置的 `claude auth status` 均退出 1，活模型发现、调用及会话内普通 Change 保持 `NOT_RUN`。历史 [Ubuntu 安装任务](https://github.com/YoloJoel/agent-repo-kit/actions/runs/45112299128/job/137487160053)验证公开 pin，[Phase 2 宿主记录](docs/evidence/quality-repair/phase2-live-hosts.json)验证旧版 `--plugin-dir`，各自保留原范围。完整 I5、正式 I4、共享证据归属、远端 CI 和发布未运行，发布资格仍为 `FAIL_DO_NOT_PROMOTE`。

本轮宿主验收的本地回归与上文 #74 的测试分别记录。Linux x86_64、Python 3.12.14 和显式绑定的原生 OpenSpec 2.0.0 下，全量 **532/532** 在快照 `77b35cb2cb49e32910defb7dbb82e1c8f66dd333` 通过。审查头 `a23070207810c5633fda31930f5b5e2d8abefc33` 相对该快照只调整了三处文档标点，其定向 **16/16**、分发一致性检查及当前 Toolkit Spec 严格校验均通过。验证包 `kit-i5-claude-validation-and-diff.zip` 的SHA-256 为 `e42753abc9df0b6f8ab4f5fd24a91f6531b676e707f00404be4c0d9af24b04c1`。包内 `validation.json` 索引精确提交，`full.log`、`final-targeted.log` 和 `tested-to-final.diff` 保留实际结果与差异。

**I5 仓库 OpenSpec 严格校验复验（#76 已合入，2026-11-28）。** [PR #76](https://github.com/YoloJoel/agent-repo-kit/pull/76) 的记录提交 `568468d3321f51236598fc0125987ed232259fdf` 经 Astra 独立批准，合并提交为 `3dceff23a97600bee8e855b6ce46ba83de0ce92b`。在 #75 固定合并提交和 #71 合并对照 `58ca9a87355d327fdb078a5a4b4862635b36dfec` 上，以同一原生 OpenSpec 2.0.0 实跑。全仓 strict 两树均为 **3/12**、退出 1，九个顶层历史 Change 的结果和诊断逐条一致。当前 Toolkit Spec 两树均 **1/1**、退出 0，零诊断。已归档任务检查两树均 **9/9**、退出 0。两个 `openspec/` 树逐字相同，复验前后检出均干净。该轮未发现当前 Toolkit 需求失败，归档重放与模拟归档未运行。[逐目标证据与复跑索引](docs/evidence/i5-openspec-strict-qualification.md)

I5 已留存 Linux Skill/wheel 安装升级、绝对和相对预算、缺源、本地 Claude Marketplace 安装与普通 Change 的实跑。活模型 Skill 发现、调用和会话内普通 Change 仍为 `NOT_RUN`，#75 的两个隔离配置认证检查均为未登录、退出 1，本轮保持该记录。其他平台、完整 I5、正式 I4、远端 CI 和发布继续为 `NOT_RUN`。发布资格仍为 `FAIL_DO_NOT_PROMOTE`。

**I5 首项历史 strict 诊断修复（#77 已合入，2026-11-28）。** [PR #77](https://github.com/YoloJoel/agent-repo-kit/pull/77) 的 delta 和 HANDOVER 两个提交均获 Astra 独立批准，合并提交为 `be6743ea209bcf5135921ddf0eab8cc1921209b7`。原 [PR #9](https://github.com/YoloJoel/agent-repo-kit/pull/9) 提交 `069bc32795fad856cde13ce9a0bbb82b538edd27` 已写入 `REQ-INTEGRITY-001`，其 Change 缺少对应 delta。提交 `686825c509533952cd696d513e0ab124a495d08a` 用一份 `MODIFIED` delta 记录现行需求的确切文本和全部三个场景。原提案、任务和验证证据原样保留。原生 OpenSpec 2.0.0 验证目标由 FAIL/1 变为 PASS/0，全仓 **4/12**、退出 1，其余八项失败及诊断逐条不变。分发一致性检查通过。

先确认目标通过，再在一次性检出和固定 delta 提交的独立工作树各执行一次 `openspec archive fix-local-delivery-integrity --yes --json`。两次均退出 0，现行 Toolkit 和既有归档的 38 个文件逐字不变，演练树的归档任务完成度 **10/10**、退出 0，全仓 **3/11**、退出 1。#77 的合并树将 Change 保留在顶层，已归档任务检查仍为 **9/9**。未修改运行时、门禁或现行规范，未重跑 Python 全量。全仓严格检查仍为红，发布资格继续为 `FAIL_DO_NOT_PROMOTE`。

首轮红例和基线 bundle 保存在非公开证据包 `kit-fix-local-delivery-preflight-3dceff2.zip`，SHA-256 `eff6a2d1d6ba99d1ed3d6673f7608c51f7427f890e1264fb12e63221a2ad8a12`。两次演练的原始命令、退出码、摘要比较及复跑脚本见 `kit-fix-local-delivery-integrity-evidence.zip`，SHA-256 `a6118de82ae248952ab58f5486c7d34c3dd38a0b2e77d8c080fc4731226bb858`。

**I5 历史交付完整性 Change 原生归档（#78 已合入，2026-11-28）。** [PR #78](https://github.com/YoloJoel/agent-repo-kit/pull/78) 的候选 `e248e8734d188bd02ce1547daef7c06c28868c3f` 经 Astra 独立复核，合并提交为 `c1b740d661bd13558c10d2063414b0bdfeb87204`。从 #77 的固定合并提交，以同一原生 OpenSpec 2.0.0 验证 `fix-local-delivery-integrity` 严格校验 **1/1**、退出 0，并确认九个原任务均已完成。执行 `openspec archive fix-local-delivery-integrity --yes --json`，退出 0。六个文件按原字节移动到 `openspec/changes/archive/2026-11-28-fix-local-delivery-integrity/`，Git 将它们识别为六个 `R100`。现行 Toolkit 和既有归档的 38 个文件逐字不变。归档 delta 仍逐字匹配现行需求块，原 #9 的三个场景和自动验证类型均保留。[原始验证报告](openspec/changes/archive/2026-11-28-fix-local-delivery-integrity/verify-report.md)

归档后当前 Toolkit **1/1**、归档任务完成度 **10/10**，均退出 0。全仓严格检查 **3/11**、退出 1。失败项仍为 `automatic-whole-repo-onboarding`、`behavior-evidence-quality`、`complete-baseline-spec-handoff`、`onboarding-content-completeness`、`pretest-quality-closeout`、`project-artifact-quality`、`source-first-post-generation-audit` 和 `source-grounded-spec-facts`，八项诊断逐条不变。Kit 分发一致性检查通过。历史报告保留原归属，本轮未重跑 Python 全量或业务验证，远端 CI、活模型、正式 I4、完整 I5 和发布为 `NOT_RUN`。发布资格保持 `FAIL_DO_NOT_PROMOTE`。

归档前检查点见非公开证据包 `kit-i5-integrity-archive-checkpoint.zip`，SHA-256 `4c87dec482f62584942259e5e71a9fc728d54691291b59b97041dfa6674a8f3f`。原始命令、退出码、字节比较和复跑脚本见 `kit-i5-integrity-native-archive-evidence.zip`，SHA-256 `389756b7114d0716b9786f49ab80c052c5dbe8ec7dfe4c80e3ba6da223149fa7`。

**I5 历史 Baseline 规格交接 strict 修复（#79 已合入，2026-11-28）。** [PR #79](https://github.com/YoloJoel/agent-repo-kit/pull/79) 的两个提交经独立复核，合并提交为 `848ba7abd765dbb5f164e2c0efbb4162cadfe562`。Change 随 PR 保持活动。 [PR #10](https://github.com/YoloJoel/agent-repo-kit/pull/10) 的合并提交为 `bd49e8de698db920136359060df3a99bfeed995e`。原 Change 有四个已勾选任务和一项已接纳需求 `REQ-BASELINE-SPEC-001`。原 `ADDED` delta 遇到已存在的需求，strict 返回 FAIL/1。提交 `544c99faf6750d0231f0c4f7b11bcfc8caf951a6` 的 [MODIFIED delta](openspec/changes/archive/2026-12-09-complete-baseline-spec-handoff/specs/toolkit/spec.md) 逐字采用现行 Toolkit 需求及全部五个场景。两个原场景逐字保留，原入库场景沿用现行稳定 Baseline 契约链接，源码和测试行号仍由已接纳的证据保全场景要求。零验证目标继续报告 PENDING。现行 Toolkit、以前归档和 #10 的原始报告与证据保持原字节。

原生 OpenSpec 2.0.0 在该 delta 上实跑，目标 strict **1/1**、退出 0，现行 Toolkit **1/1**、已归档任务 **10/10**，均退出 0。全仓 strict **4/11**、退出 1，其余七个目标的诊断逐条一致。Kit 分发一致性检查通过。一次性工作树执行 `openspec archive complete-baseline-spec-handoff --yes --json` 退出 0，演练路径为 `openspec/changes/archive/2026-11-28-complete-baseline-spec-handoff/`。五个 Change 文件、现行 Toolkit 和此前归档的 44 个文件逐字不变。演练树归档任务 **11/11**、Toolkit **1/1**，均退出 0，全仓 **3/10**、退出 1，七个失败结果不变。候选将 Change 保留在活动路径。

[原验证报告](openspec/changes/archive/2026-12-09-complete-baseline-spec-handoff/verify-report.md)的结论仍为 PENDING。[原始复核证据](docs/evidence/baseline-spec-use.json)中规格链接为 PASS，四个 CATALOG 需求因缺少持久必验映射使覆盖判定为 PENDING、退出 2。十个一次性探针保留真实执行记录。原生演练验证可迁移及任务完成度，正式归档的交付资格仍待独立核对适用范围和新鲜证据。本轮未重跑业务验证或 Python 全量，远端 CI、活模型、正式 I4、完整 I5 和发布为 `NOT_RUN`。发布资格保持 `FAIL_DO_NOT_PROMOTE`。

红例与基线 bundle 见非公开证据包 `kit-baseline-handoff-preflight-c1b740d.zip`，SHA-256 `7a428f1b623115a1d549cde8b5e105411277bc694a1251fb040bb6474e25f86f`。五场景映射、原生命令和退出码、归档逐字比较及独立复跑入口见 `kit-baseline-handoff-delta-evidence.zip`，SHA-256 `9cac85c4a5fb69ae15e876548bcf32f146b06b5281984fd75e742dce807d14e4`。

[#10 Baseline 规格交接贡献检查](docs/evidence/baseline-spec-contributor-checks.md)记录 #110 的五场景映射、#114 同产品树全量里的 13 条原始结果、#115 基线的定向 13/13（零跳过、退出 0）及 OpenSpec 2.0.0 两项 strict 各 1/1（退出 0）。维护者为 #10 单独选择 Kit 开发仓贡献流程，[#116](https://github.com/YoloJoel/agent-repo-kit/pull/116) 的补证经独立复核并合入。标准具名 ARK delivery 为 `NOT_RUN`。

**#10 已安装 `baseline-repo` 的 Mac 首轮。** 在固定 Kit `f7133f00f619258077e9226675f19a036dfa2921` 上，Codex 0.174.0 从项目级安装真实读取了该 Skill。首轮唯一用户输入为 `$baseline-repo`，未追加提示。公开合成夹具产出两条需求、七个场景，两条契约引用均可解析，源文件保留原字节。独立 Spec-only 对照通过 8/8，同次三项结构化验证均为 `PENDING`。CLI JSONL SHA-256 为 `1b371490f636f83e7de2c1eb024171bf7d8740c827f4593f1513a9afd46ddcaa`，现场核对摘要 SHA-256 为 `3f0c955b471da059d3fe930b5ffd83707bf62d0169d9cc96821f9ad9d279e6bf`。原件留在 Mac；#10 原报告的 `PENDING` 保留。

**#10 Kit 历史 Change 已随 [PR #117](https://github.com/YoloJoel/agent-repo-kit/pull/117) 归档。** 主线合并提交为 `4e2a03a0af1af92bc5b9c13c6fdc32e011490d31`，与获批头同树。归档基于 #116 合并提交 `793ce7d6c955c41c1da9744d4aa0543b242aa9ec`，在隔离检出用 OpenSpec 2.0.0 执行 `openspec archive complete-baseline-spec-handoff --yes --json`，默认验证与规范同步均启用，退出 0。[归档目录](openspec/changes/archive/2026-12-09-complete-baseline-spec-handoff/)中的五份文件均为 `R100`，原模式与 blob 一致。全部 55 份既有归档、当前 Toolkit Spec 及原 Catalog 证据逐字保留。归档前目标 strict 1/1、Toolkit 1/1、全仓 10/10、归档任务 12/12；归档后 Toolkit 1/1、全仓 9/9、归档任务 13/13，原生检查均退出 0。五场景与 [#116 贡献证据](docs/evidence/baseline-spec-contributor-checks.md)仍绑定同一要求块。归档后 Linux x86_64、Python 3.12.14 定向 13/13、零跳过、退出 0，分发、链接及 diff 检查通过；产品全量沿用 #114 已有回执。原报告 `PENDING`、标准具名 ARK delivery `NOT_RUN`。消费者门禁、正式 I4/I5、Actions 与发布资格沿用原状态。

**I5 历史源优先审计 strict 修复（#80 已合入，2026-11-28）。** [PR #80](https://github.com/YoloJoel/agent-repo-kit/pull/80) 的两个远端提交经独立复核，合并提交为 `d61dcebbc5be87d8b31cb4756505eaa9c4500e66`。Change 随 PR 保持活动。 原 [PR #11](https://github.com/YoloJoel/agent-repo-kit/pull/11) 合并于 `46c91b10e02d262d095ed153c6dd1233d47fe0be`，当时三个任务勾选，发布任务随后按原 PR 和历史 CI 补记完成，现有四个任务均已勾选。原 `ADDED` delta 与已接纳的 `REQ-SOURCE-AUDIT-001` 冲突。提交 `17be05e61bc8b285c1dfd81007949e469bf7c0f3` 的 [MODIFIED delta](openspec/changes/archive/2026-12-07-source-first-post-generation-audit/specs/toolkit/spec.md) 逐字采用现行 Toolkit 要求及六个场景。前两个历史场景逐字保留，冲突场景保留原未解决分支及后来接纳的持续复核，实际审查边界和两项归档场景沿用现行规范。

原生 OpenSpec 2.0.0 的目标 strict 从 FAIL/1 变为 **1/1**、退出 0。现行 Toolkit **1/1**、已归档任务 **10/10**，均退出 0。全仓 strict **5/11**、退出 1，其余六项诊断逐条不变。Kit 分发一致性通过。一次性工作树的 `openspec archive source-first-post-generation-audit --yes --json` 退出 0，五个文件原样移动到 `openspec/changes/archive/2026-11-28-source-first-post-generation-audit/`。现行 Toolkit、既有归档的 44 个文件和原始证据逐字保留。演练树 Toolkit **1/1**、归档任务 **11/11**，均退出 0，全仓 **4/10**、退出 1，六项诊断一致。候选保留活动 Change。

[原验证报告](openspec/changes/archive/2026-12-07-source-first-post-generation-audit/verify-report.md)和[历史证据](docs/evidence/source-first-audit-use.json)的审计结论仍为 PENDING。原复核保留已接纳排序规格与源码的冲突 `AUD-CATALOG-003`，恢复源字节只消除过期诊断。实际审查方式为同一审查代理分轮执行，十个一次性探针仍按原范围保存。原生演练仅确认文件迁移与任务完成度。正式归档资格仍需依据明确的冲突处置和适用的新鲜交付证据核对。本轮未重新执行源审计、业务验证或 Python 全量，活模型、正式 I4、完整 I5、远端 CI 和发布为 `NOT_RUN`。发布资格保持 `FAIL_DO_NOT_PROMOTE`。

基线红例和恢复 bundle 见非公开证据包 `kit-source-audit-preflight-848ba7a.zip`，SHA-256 `c5e29413b91ec5b2d73079df8c4cd52661ccecb7408a9eda2b94699a0084e378`。需求映射、原生命令、退出码、字节核验及复跑脚本见 `kit-source-audit-delta-evidence.zip`，SHA-256 `2600c9757619f19db0ee50ceff1c0a483779b4cdc374c6cce12612cab756e6ba`。

**I5 Baseline 修订时保全证据（#81 已合入，2026-11-28）。** [PR #81](https://github.com/YoloJoel/agent-repo-kit/pull/81) 的四个远端提交经逐个独立复核，合并提交为 `35709ca93322ae385133b6e3bb88d7495d41091c`。 以 #79 合并提交固定公开输入，从 #10 原证据核对 563 字节 Catalog 源。新增[持续回归](tests/test_baseline_revision_evidence.py)在临时消费仓保留 `REQ-CATALOG-004` 的需求 ID、场景、空目录前提、大小写排序结果和稳定契约链接，将源码与实际断言测试各自的精确行段移到按需求 ID 登记的支持证据。两段位置与字节摘要在修订前后相同。现有校验器最初报告旧 Spec 中的两处直接引用，退出 1。修订后的结构校验与两次真实业务断言均通过。漏掉测试定位或把预期改成插入顺序时，专项断言分别拒绝，结构校验仍通过。恢复后重新执行通过。

该回归在 #80 合并树上重放时与旧候选 `c22a436bf65a997d5a088effd2ab8defa16f03f6` 的测试文件逐字一致。新测试提交 `3a9243d02f913d41b5c3e65991731fcaf37c4a78` 在 Linux、Python 3.12.14 上用同一个原生 OpenSpec 2.0.0 显式绑定 `ARK_I2_NATIVE_OPENSPEC` 并加入 `PATH` 后，实跑全量 **533/533**、零跳过（1010.869 秒）。原规格交接定向 **11/11**，修订回归 **1/1**。Baseline 规格交接、源优先审计和当前 Toolkit strict 各 **1/1**，现有归档任务 **10/10**，分发一致性通过。全仓 strict **5/11**、退出 1，六项诊断与 #80 合并树逐条一致。全量和定向日志归于该新测试提交，旧轮日志独立保留。后续仅补记本页。

#10 与 #11 原报告保留 `PENDING`。已安装 `baseline-repo` 的默认无额外提示实跑仍为 `PENDING`。具名 ARK delivery 在开发仓因缺少 `.ai/policy.json` 于执行检查前退出 1，无收据，交付为 `NOT_RUN`。归档资格待核，本轮未执行实际归档。远端 CI、正式 I4、完整 I5 和发布为 `NOT_RUN`，发布资格保持 `FAIL_DO_NOT_PROMOTE`。

本轮原始命令、定向夹具轨迹、全量输出及逐目标 strict 结果见非公开证据包 `kit-revision-post80-3a9243d-validation.zip`，SHA-256 `c32fdf19eb41d0e759381f85dfeb9db070c9fb4988bb3bc55721b0cd1f59144c`。

**修订保全专项的 CRLF 复审修复（随 #81 合入，2026-11-28）。** 在旧候选 `762a48affa8d39391907e55fc3243b219d9c70d1` 上，仅把临时夹具的文本写入切换为 CRLF，原冻结源码从 563 字节变为 583 字节，源码行段断言在执行业务检查前失败。测试提交 `9cedef34b3a0752039b1d0a8651ca4d5dea1aa11` 按原字节落盘，并检查落盘字节和摘要。Linux 普通写入与 CRLF 文本模拟各通过 **1/1**。模拟中的断言测试仍使用 CRLF，源码仍为原始 563 字节，原源码与测试行段、真实行为及反例拒绝均保留。实际 Windows 为 `NOT_RUN`。

该修复提交以原生 OpenSpec 2.0.0 显式绑定并加入 `PATH` 实跑全量 **533/533**、零跳过（1010.009 秒），原规格交接定向 **11/11**。两个 Change 与 Toolkit strict 各 **1/1**，既有归档任务 **10/10**，分发一致性通过。全仓 strict **5/11**、退出 1，六项诊断与修复前一致。#10 与 #11 原报告继续为 `PENDING`。默认 `baseline-repo` 宿主启动待验，具名 ARK delivery、本轮实际归档、正式 I4、完整 I5、远端 CI 与发布均为 `NOT_RUN`，发布资格保持 `FAIL_DO_NOT_PROMOTE`。本段仅记录验收。

红绿轨迹、实际命令、原生结果与全量日志见非公开证据包 `kit-revision-crlf-9cedef3-validation.zip`，SHA-256 `5108b091ac207492e997f9361fe8063a05ff4fecdf011135fe8823e8b2acfbf0`。

**I5 五项历史活动 delta 修复（已合入，2026-11-28）。** [PR #82](https://github.com/YoloJoel/agent-repo-kit/pull/82) 的六个提交经 Astra 独立审核，审查头为 `40e2c488cfa985f1d2928d07c40af2169d8912d5`，合并提交为 `47ab82edce95a5505dc8e838b95003195d6bf6e3`。从 #81 合并提交 `35709ca93322ae385133b6e3bb88d7495d41091c` 核对原接纳提交、验收报告和现行场景。原 `ADDED` 与已存在需求冲突，自动接入另有一份会漏掉两个现行产物质量场景的旧 `MODIFIED`。下列提交各只改一个活动 delta，采用已接纳的现行块。自动接入单独保留默认接入六个和产物质量七个现行场景。原场景文本与验证类型、现行 Toolkit 和历史证据均保留。

| 活动 Change | 验证提交 | 原始 → 现行场景数 | 提交后的全仓 strict |
| --- | --- | --- | --- |
| `project-artifact-quality` | `209195fa3325ed8da9fe000f76975fe754509e06` | 4 → 7 | **6/11** |
| `onboarding-content-completeness` | `3244a289666575f326860e4d7eb5a965984372ed` | 5 → 8 | **7/11** |
| `behavior-evidence-quality` | `781ce6bd6579d035c6983bf7b416fce72c5a283b` | 4 → 11 | **8/11** |
| `source-grounded-spec-facts` | `bf935176d02c25b8c94164eae8b0ba5294fbd488` | 2 → 9 | **9/11** |
| `automatic-whole-repo-onboarding` | `4135fc45c7dce3b3f220cd1ba73f42bee69aa321` | 默认接入 4 → 6，产物质量 5 → 7 | **10/11** |

原生 OpenSpec 2.0.0 在每个提交前后实跑目标，均从 FAIL/1 转为 PASS/0，旁路目标的结果和诊断逐条一致。整批从 **5/11** 升到 **10/11**，全仓仍退出 1。未完工的 `pretest-quality-closeout` 是唯一失败目标，两条遗漏场景诊断及整棵 Change 原样保留。在测试快照 `4135fc45c7dce3b3f220cd1ba73f42bee69aa321` 上，当前 Toolkit strict **1/1**、既有归档任务 **10/10**，分发一致性通过。

从同一测试快照在五棵独立的一次性工作树分别运行 `openspec archive <target> --yes --json`，均退出 0。每次准确迁移五个目标文件，现行 Toolkit 和此前归档的 44 个文件逐字一致，其余活动 Change 保持原样。每棵演练树的 Toolkit strict **1/1**、归档任务 **11/11**，全仓 **9/10**、退出 1，`pretest-quality-closeout` 诊断不变。交付候选五个 Change 均留在活动目录，实际归档未运行。

产物质量、接入内容完整性和自动接入的原报告仍为 `PENDING`。行为证据只保留原有已执行检查的结论，历史消费仓的 `PARTIAL/PENDING` 与失败继续可查。源码事实报告仍绑定原有本地实跑与当时实现头 CI，过期原始资料和未经证实的比较结论维持原边界。归档演练验证文件搬迁和任务完成度，交付资格仍需独立核对新鲜证据。默认 `baseline-repo` 宿主实跑仍待验，具名 delivery、Python 全量、远端 CI、正式 I4、完整 I5 和发布未运行。发布资格保持 `FAIL_DO_NOT_PROMOTE`。

原始红例及基线恢复点见非公开证据包 `kit-strict-batch-35709ca-preflight.zip`，SHA-256 `35d3a831bd91bd0e4db02fee532cc5f721c7d2f765b55f4918033e6403a6cc43`。需求映射、逐提交命令与退出码、完整诊断及独立归档演练见 `kit-strict-batch-4135fc4-evidence.zip`，SHA-256 `c643368abbb3d8059f4d34db11fb520e7eb5ef59f992eb9a0adb10be9ac60685`。

**发布前收尾的历史 delta 结构修复（已合入，2026-11-28）。** [PR #83](https://github.com/YoloJoel/agent-repo-kit/pull/83) 的审查头为 `bf03bd689b98a69acb34dcb80057e21b097db706`，合并提交为 `cc04846dd614c0792837e20f6cb42d9d055bf399`。固定 #82 合并提交 `47ab82edce95a5505dc8e838b95003195d6bf6e3` 为本轮基线。[PR #18 历史实现头](https://github.com/YoloJoel/agent-repo-kit/commit/514195ea9507ec0237c18f7567e9599f763612eb) 与基线的 `pretest-quality-closeout` 整棵 Change 一致。修复提交 `ea0958ec80849f6ab174dce3856ef5ffacbdb4c1` 只协调[活动 delta](openspec/changes/pretest-quality-closeout/specs/toolkit/spec.md) 的两个 `MODIFIED` 块。归档保留原要求及两个原场景，补齐已接纳的 Git 范围场景（2 → 3）；行为证据保留五个原场景和全部原义务，按已接纳的正文及场景补齐六个（5 → 11）。两个块与现行 Toolkit 对应内容逐字相同。另两个 delta 块、所有现行 Spec、既有归档、原始证据、测试、运行时和验证器逐字保留。

在 Linux x86_64、Python 3.12.14 和 Node 24.22.3 上，先核对原生 OpenSpec 2.0.0，再显式设定 `ARK_I2_NATIVE_OPENSPEC` 指向实跑的可执行文件。基线及修复提交分别实跑 `openspec validate pretest-quality-closeout --type change --strict --json --no-interactive` 和 `openspec validate --all --strict --json --no-interactive`。基线目标退出 1（上述两个遗漏场景诊断），全仓 **10/11**、退出 1；修复提交目标 **1/1**、全仓 **11/11**，均退出 0。其余十个目标的结论与诊断逐条相同。两树的当前 Toolkit strict **1/1**、既有归档任务检查 **10/10**，及 `python3 tools/build_native.py --check` 均退出 0。基线原始命令、输出与 Git 恢复点在非公开证据包 `kit-pretest-structural-baseline.zip`，SHA-256 `2cc55c61717328f78c8196054ca8dbb6fedc0557a8129a990161089516278fc0`。

该 Change 继续活动，[四项未勾选任务](openspec/changes/pretest-quality-closeout/tasks.md)及[进行中的历史验证报告](openspec/changes/pretest-quality-closeout/verify-report.md)保持原样。需补两个接入输入的原始输出及具名独立审计与问题处置、固定旧发行的真实升级与回读证据，以及最终固定发行身份和成功发布检查。历史 [Actions run 44350402135](https://github.com/YoloJoel/agent-repo-kit/actions/runs/44350402135) 聚合为 `FAILURE`。已公开核对的安装 wheel、原生安装、vendored CLI 和合成仓双轮 OpenSpec 各保留原有范围。接入与审计的私有收据尚无公开可核证副本。历史证据矩阵在非公开证据包 `pretest-quality-closeout-public-evidence.md`，SHA-256 `5f04aed7ff7c84fd53a8b2eb682ff14c77951e80fd94e1c612190a5ac750dd67`。

两份 #18 原始 CI ZIP 已按 GitHub 摘要回读。[历史 CI 证据索引](docs/evidence/pretest-historical-ci.md)记录同一合成仓两轮原生 OpenSpec 命令、运行 ID 与行为探针红绿。四项历史任务继续开放。

[历史 CI wheel 摘要补录](docs/evidence/pretest-historical-ci.md#installed-distribution-jobs)索引 #18 原运行 attempt 1 的五份成功作业。Linux 各通过 201 项、零跳过，Windows 和 macOS 3.13 各通过 199 项、跳过 2 项，均发现 201 项。原始 wheel 字节、真实旧版升级、冷检出及成功发布仍缺证。macOS 3.11 取消，聚合仍为 `FAILURE`，四项历史义务开放。正式 I4、完整 I5 仍为 `NOT_RUN`，发布资格维持 `FAIL_DO_NOT_PROMOTE`。

#83 的全仓 strict **11/11** 只确认结构。该历史 Change 的实际交付、归档与归档演练、活模型、远端 CI、正式 I4、完整 I5 和发布均未运行。发布资格保持 `FAIL_DO_NOT_PROMOTE`。

**I5 合成仓跨代源码 wheel 升级（已合入并独立复验，2026-11-28）。** [PR #84](https://github.com/YoloJoel/agent-repo-kit/pull/84) 合并于 `eace773472601f4486938dee86d5f34fa9edbca8`，审核头为 `3583b7395ad87c0a3dbab03156273f497acdfce8`。实施者和设计者在独立 venv 与无远端夹具，从真实旧 Kit `0.1.0@ed5573c6e4a74c121ca31a875b21c538a644e585` 初次安装，升级到固定 #82 快照 `0.4.0-rc.13@47ab82edce95a5505dc8e838b95003195d6bf6e3`。设计者重新构建得到字节相同的两个 wheel。无显式升级的调用拒绝并保全 69 个文件及 Git 状态，显式升级保全人工内容、脏文件、Git 祖先和历史证据，二次升级仅刷新初始化报告。

后继 Change 实跑部分检查 PENDING/2、旧断言回归 FAIL/1、恢复 PASS/0，并由原生 OpenSpec 2.0.0 归档。冷检出回读报告，另起实跑得到新 PASS。回放更新的两份后继报告留在一次性工作树，提交中的两代原件保留。[跨代升级证据与复验](docs/evidence/i5-cross-generation-wheel-upgrade.md)索引两次实跑的 run ID、wheel/内核摘要和原始材料。它补充本地合成仓兼容证据。#18 历史 Actions 仍为 FAILURE，四项任务开放，真实正式旧版发行物及原验收证据仍缺。实际业务、Marketplace、远端 CI、活 Codex、正式 I4、完整 I5 和发布仍在该专项范围之外。

**I5 源优先审计与候选交付门禁（两段均已独立复验，2026-11-28）。** 固定 #83 `cc04846dd614c0792837e20f6cb42d9d055bf399` 的安装 wheel 与 vendored CLI，用无远端公开合成仓验证。首段从源和测试定位 Spec、职责表漏写的首次缺省 0 秒，按 `same-agent-separate-pass` 保留发现、补写并回源。缺第二遍拒绝登记，未决和源码或 Spec 漂移分别待核；恢复字节后具名审计恢复 PASS。语义由回源和探针核实，CLI 校验声明覆盖、处置和时效。

第二段用 OpenSpec 2.0.0 创建普通 native Change，在同一 Git 比较基线和验证指纹实跑四组交付。相关审计有效时 PASS/0，只改已绑定说明时 PENDING/2，复查后 PASS/0，仅无关报告未决且汇总 PENDING 时仍 PASS/0。每组 worker **3/3** 实跑。两组审计的输入完全无交集。[两段证据与复验索引](docs/evidence/i5-source-first-audit-qualification.md)列出两方 run ID、原始包和出入条件。历史 `AUD-CATALOG-003` 保持开放，旧报告仍为 PENDING。两段结果限于合成仓，默认接手公开盲测、真实业务、活模型、正式 I4、完整 I5、远端 CI 和发布均未运行。

**原生 ADR 结构诊断（#86 已合入，2026-11-28）。** [PR #86](https://github.com/YoloJoel/agent-repo-kit/pull/86) 已合入 `main@83a3d3c5bc0e528efa0f4b88eee72570adf491d3`。[归档 Change](openspec/changes/archive/2026-11-28-explain-native-adr-structure-blocker/proposal.md) 的设计提交 `a90a32016bf55904f1cc6b8b90ec94bc21f6bbc1` 以 #85 合并树为基线。产品提交 `240ceb4a3e94b3eb8259951e85f24335cc14b123` 为原 `adr-structure` 补充项目相对路径、按既有顺序排列的实际缺失标题和操作指引。可编辑草稿经项目 ADR 评审补齐。Accepted 原件交项目 ADR 负责人核对并保全。扫描、区分大小写的字面匹配、严重性、退出码和业务门禁沿用原规则，短格式仍受四标题门禁约束。

两条回归在设计树上因缺少 `path` 失败。此前独立安装复验在 Linux x86_64、Python 3.12.14 上通过实际 wheel、隔离安装的 Skill 助手、vendored CLI 和无缓存检出比较了修复前后 **102** 个阶段。短 ADR 的 wheel 脚手架 PASS/0，Skill 健康和 vendored 检查 FAIL/1。确认共用需求映射后，正常四标题 ADR 结构 PASS/0。Accepted 原件及原生 Spec、配置逐字保留。两种入口的实跑业务断言均为 PASS/0、FAIL/1、恢复 PASS/0。缺状态、编号重复、悬空或自指继任、Accepted 正文保护仍执行，合法继任保留旧短 ADR 的结构失败。精确双 wheel、完整 Skill、含 run ID 的原始命令和无远端复跑脚本仅留于非公开验收记录；SHA-256 `1dfae0b1dc2ba85209763c097983a29f15e398dc9417c06e4dc880800f91e067`。验收范围见[测试计划](openspec/changes/archive/2026-11-28-explain-native-adr-structure-blocker/test-plan.md)。

两组安装端从无缓存 Git 检出用真实 `ark check --base` 验证受评审的测试专用变更。四标题组的业务 worker 实跑 FAIL/1 后恢复 PASS/0，每次一个 worker。短 ADR 组仍在结构阶段 FAIL/1，两个对照均执行零个业务 worker。项目自声明规则保留原判定。安装证据和产品 bundle 已从 Library 回读，并在恢复树离线重建两端 wheel 和复跑对照。

实施者在上述产品提交上先核验原生 OpenSpec 2.0.0，再显式设置 `ARK_I2_NATIVE_OPENSPEC`，执行 `PYTHONPATH=src python3 -m unittest discover -s tests -v`，全量 **535/535**，无跳过。Spec/关系定向 **14/14**，运行时行数与分发漂移测试通过。`openspec validate --strict` 的全仓、活动 Change、当前 Toolkit 与既有归档任务检查分别 **12/12、1/1、1/1、10/10**，`python3 tools/build_native.py --check` 通过。#85 固定基线全仓 **11/11**，其原有目标结果逐项一致。Astra 随后逐提交审查并批准实际 GitHub PR，在最终审查头 [`c0435b042f8de4b8c6cd80e4908d9c74df016793`](https://github.com/YoloJoel/agent-repo-kit/pull/86/commits/c0435b042f8de4b8c6cd80e4908d9c74df016793)的树上独立复验定向 **17/17**、全仓 strict **12/12** 和分发一致性，均通过。真实消费仓、活 Codex、正式 I4、完整 I5、GitHub CI、实际归档和发布均为 `NOT_RUN`，发布资格保留 `FAIL_DO_NOT_PROMOTE`。

**原生 ADR 诊断归档（#88 已合入，2026-11-28）。** [PR #88](https://github.com/YoloJoel/agent-repo-kit/pull/88) 已合入 `main@da41a7edabbc5f9e1aabd9484b3d007fcf86f6af`。合并前从 #87 固定主线用 OpenSpec 2.0.0 执行 `openspec archive explain-native-adr-structure-blocker --yes --json`，退出 0，按默认验证并同步 Spec。六份文件迁入[原生归档](openspec/changes/archive/2026-11-28-explain-native-adr-structure-blocker/proposal.md)，其中仅 `proposal.md` 的 ADR-0005 链接固定到基线。既有 44 个归档文件逐字保留。现行 `REQ-RELATIONS-001` 保留要求正文和两个原场景，追加已审核诊断场景。

归档后先保留历史 delta 复现缺场景，`pretest-quality-closeout` strict **0/1**、全仓 **10/11**，均退出 1。同一提交把同一个场景逐字携带到该活动替换块。四个替换块分别与现行对应块一致，移除 589 字节插入可还原原文件。原生复验历史目标 **1/1**、全仓 **11/11**、Toolkit **1/1**、归档任务 **11/11**，均退出 0。历史四项任务继续开放，报告仍为 `in progress`，[#18 历史 Actions](https://github.com/YoloJoel/agent-repo-kit/actions/runs/44350402135) 仍为 `FAILURE`。合并前，实施者在审查头 `054aebd0bd336d86252e6860b61f43b9d5a77b2e` 上实跑 Python 全量 **535/535**，无跳过，分发一致性和链接检查均通过。Astra 独立复现原生归档和红绿结果，并批准该单提交。[PR #88 验证记录](https://github.com/YoloJoel/agent-repo-kit/pull/88) · [固定审查头](https://github.com/YoloJoel/agent-repo-kit/commit/054aebd0bd336d86252e6860b61f43b9d5a77b2e)。合并后回读确认审查头与合并提交的树均为 `7cd4f6fb8ee34832c163660263c22517cacbfb63`，只多一个合并提交且无文件差异。发布后独立复跑未获证实。[GitHub 对照](https://github.com/YoloJoel/agent-repo-kit/compare/054aebd0bd336d86252e6860b61f43b9d5a77b2e...da41a7edabbc5f9e1aabd9484b3d007fcf86f6af)。开发仓无消费者策略，具名 ARK delivery 为 `NOT_RUN`。活 Codex、正式 I4、完整 I5、GitHub CI 和发布均为 `NOT_RUN`，发布资格保持 `FAIL_DO_NOT_PROMOTE`。

**I5 离线原生读取证据检查（#90 已合入，2026-12-01）。** [PR #90](https://github.com/YoloJoel/agent-repo-kit/pull/90) 合入 `main@a2838f37c55ca0287a728ea19bf6f233298c0356`。独立审核头为 `682a1a7880639eb90356b84cbf220c2aa81634bb`，唯一父为 #89 `2ede02bc0a135f88e5559a9ac5e60db3190f7c22`。合并树与审核树一致。用 `python3 tools/check_i5_native_read.py --export <授权导出.json> --manifest <冻结安装清单.json>` 核对 `codex-skill-read-legacy-v1`、`rust-v0.172.0-alpha.2`。清单独立固定线程、首轮、主技能定位、安装根、UTF-8 字节长度及 SHA-256。工具按 `threadId`、`turnId` 和 `call_id` 核对同一 executor 安装的首次 `SKILL.md` 读取。用于顺序和预算判断的别名回包须与主回包通过同一套完整单页检查，随后以资源 URI 的来源 ID、`skill_root` 绝对路径和请求资源交叉核对身份。同路径不同来源仍是不同包。别名后缀只能取自路径组件，不能占用来源 ID；以同轮已证实的根为范围要求最长适用根。同包辅助资源先读、重复主读、别名冲突或归属无法核实均拒绝。POSIX 定位符保留字面空格与 Unicode，辅助度量不参与配对。[固定 executor 包和资源构造](https://github.com/openai/codex/blob/3abf31016e5dce07567454292571151829135df0/codex-rs/ext/skills/src/provider/executor.rs)。

此工具只核对 legacy 单页结构：成功回包为带 `skill_root` 的 JSON 字符串，请求无输入游标，回包游标明确为 `null`。紧凑 JSON 的整个单页（含转义和元数据）受 **524288 UTF-8 字节**工具上限约束，直接调用的宿主有效预算可能更小。使用 `installations` 的 discovery-v2 和分页超出工具范围，不能据此给正式 I5 判定。匹配退出 0，缺证或不匹配退出 1。工具只读操作者给出的两个文件，不查会话目录、不执行记录中的命令。输出固定 `host_provenance_verified: false`，实际预算、生效 profile、导出真实性、宿主身份、安装来源和首轮选择仍需独立凭证。[固定别名解析](https://github.com/openai/codex/blob/3abf31016e5dce07567454292571151829135df0/codex-rs/ext/skills/src/aliases.rs) · [固定回包实现](https://github.com/openai/codex/blob/3abf31016e5dce07567454292571151829135df0/codex-rs/ext/skills/src/tools/read.rs) · [固定有效预算实现](https://github.com/openai/codex/blob/3abf31016e5dce07567454292571151829135df0/codex-rs/tools/src/tool_call.rs)。

| 固定版单页契约 | 离线判定 |
| --- | --- |
| 请求句柄（`read.rs`、`tools/mod.rs`） | 请求里的 `package`、显式 `resource` 各不超过 2048 UTF-8 字节。完整名与别名共用此请求门槛。 |
| 别名构建和预算（`provider/executor.rs`、`aliases.rs`） | `eN` 隐含所有更早编号，每槽按该编号、9 字节渲染开销和根值计费。已配对证实的不同根按实际 UTF-8 长度占用所属长度类别，含 POSIX 文件系统根的末尾斜杠。未知槽按仍有容量的最短类别填充。固定版结构下界超过 16384 字节即拒绝，序号按 2048 槽上限限制。历史根值、Cloud 分配和实际宿主计划仍未验证。 |
| 主资源选择（`read.rs`） | 省略 `resource` 时选注册的主 `SKILL.md`。清单、解析后的包 URI 和隐式回包 URI 按结构与身份核对，不套用显式请求的 2048 字节上限。 |
| 单页回包（`read.rs`、`tools/mod.rs`、`tool_call.rs`） | 主回包和用于证明别名的回包都要求无请求游标、`next_cursor: null`、合法资源 URI 与绝对安装根、明确请求资源一致。紧凑 JSON 连同 URI、元数据和转义计入 524288 字节上限。分页快照与实际直接调用预算仍未验证。 |

根值结构为 `skill://<id>/<path>`。保守放宽未知字段后，9 字节类最多一个根。10 字节类的额外 ASCII 字节可在分隔斜杠任一侧。额外字节也是斜杠时，两种构造得到同一根值。固定版按字符串去重，所以放宽模型恰有 `2 × 128 − 1 = 255` 个不同值。回归用独立枚举结果直接核对实际计费容量。11 字节类有两个字节和三种分隔位置，上界 `3 × 256²` 已覆盖全部可达槽，无需计算更长类别。按实际长度扣除已证实占用后，从短到长计费。该计算只给出预算下界。

冻结公开合成向量 SHA-256 为 `9376e8da558c653dbd1836723cf2c8114cd394796f6f2378476188d6b0ffc42d`。定向测试 **25/25**，含 CLI 复跑 **16/16**（1 份匹配、15 份拒绝）、小规模编码和根集合穷举、两空槽、10 字节类耗尽与已占用、`e705` 和 `e730`、`e695/atlas` 的 16385 字节拒绝例，以及有具体互异根分配支撑的 16383/16384 字节稀疏正例，以及此前来源、游标、长 URI 和回包预算对照。在 #90 审核头以原生 OpenSpec 2.0.0 显式绑定 `ARK_I2_NATIVE_OPENSPEC`，Python 全量 **560/560** 无跳过。PR 记载独立历史回放 **281/281**。活 Codex、默认接手宿主执行、正式 I4、完整 I5、GitHub CI 和发布仍为 `NOT_RUN`，发布资格仍为 `FAIL_DO_NOT_PROMOTE`。

**I4 / I5 云端验收公开预检（#91 历史记录，I4 v1）。** [操作者手册](docs/iterations/i4-i5-cloud-preflight.md)列出 I5 两臂各自的新运行根、A 的挂载与注册源及 B 路径不可达的独立回执、B 先装后提示、两臂同一冻结提示。原记录二进制的完整 Rollout Trace 还原和相关原始字节核验与 #90 legacy 导出分开。I4 记录每次物理 HTTP/WS 发送的预留与核销、工具名额竞争、排队越过截止与独立宿主终止的实测证据。同宿主隔离无法核实即改用两端；宽裕等价性与紧边界按冻结配置核对，差异范围由 Joel 批准，新增费用和真实模型调用另行授权。分类器只读枚举和布尔项，完整标签最多进入待独立复核，缺证为 `NOT_RUN`。公开模拟不提供宿主真实性。手册命令在隔离 Kit 检出实跑，分类器 4/4、#90 定向 25/25（含冻结向量 16/16）、dispatcher 3/3、relay 11/11、接续与范围 9/9。未接模型、未读取封存材料、未启动正式 I4/I5。

**能力索引共享输入归属（读端已合入）。** [PR #92](https://github.com/YoloJoel/agent-repo-kit/pull/92) 的独立复核获批远端 head 为 `24246ecb14e38a265362714f0ef0f0aebd2759b4`，合并提交为 `ff8015cde4bbc2c1ac6124e0a8032da8e33297ef`。原 R16 `ab67e5ac52ee4219881466eb7a69761ccf341675`、远端 head 和合并提交的完整 tree 均为 `81908e4aaa3657c42929751a27a6b2abcc5a3b18`，发布提交仅调整元数据。实现从 [PR #91 合并提交](https://github.com/YoloJoel/agent-repo-kit/commit/050ee26662145fa68e05082af6a1c10423e8c26c) 单独开始，前轮被拦候选不在祖先中。旧运行的文件表混合多个检查的输入。索引按旧运行、当前行和每个差异判定：变化有确切关联时列出路径并标为 `STALE`，独立证据不足时保留旧实跑结论和源码新鲜度，候选执行从 `PASS` 转为 `PENDING`。缺口列出运行 ID、路径和可执行复验指令，覆盖本行全部检查和所需的 `--counterexamples`。已核实的当次失败仍保留。候选完整输入标志反映汇总差异；文件表、指纹、原件、归档和运行先后关系不改。

旧登记需要同次输入表见证活动标记和精确计划字节，明确的需求、已观测用例及输入必须同时成立。当前计划和 Git 内容只可在与该次摘要相符时取回字节，单独出现不能证明该次登记或独立性。原来准入的相对路径（包括被 ignore 的输入）按当前检出下相同键回读，旧命令的绝对路径、未定别名、模块和探针没有独立佐证时不用于推定归属。空洞或冲突只保留能同时核验的证据。即使冻结政策证明没有合格的注册检查、且能认定其他行的直接输入，旧汇总表依然未记录本行实际读取的完整清单。本行历史 `PASS` 和源码新鲜度继续保留；存在本行无法解释的汇总差异时，候选为 `PENDING`。汇总证据无变化或按说明完成新的具名复验时，仍可依据对应实跑证据给出当前 `PASS`。复验建立当次观察；后续未绑定变动仍可能待核。未来要收紧待核范围，需要冻结实际执行的登记、激活与各检查的输入，并独立佐证该绑定；本轮不改执行器或写端。

R11 的两个安装入口均复现了同一缺口：冻结登记要求原生隐式探针，却可仅通过把 `executed_argv` 换成普通命令来制造当前 `PASS` 或虚假的 `STALE(a.py)`。替代候选按冻结的每项检查探针决定核验普通调用。缺少、未知或与报告矛盾的隐式决定不能证明归属或排除；真实探针的已核验用例与显式报告器的普通执行继续有效。复验仍带上 `--counterexamples` 和该行所需的全部 `--check`。复现和修复后的原件对照随候选交接。

R12 的选中对等检查仍有一个反例：删除探针设置及部分用例元数据后，计数为 1 的残缺记录可替 B 排除共享输入。替代候选只认可 baseline 原生写端产生的两种无报告器结构，均须有显式 `executed: null`。普通形态须为 `NOT_ASSESSED`；零测试信号形态须为 `PENDING`，两层标记和命令状态须一致。缺失字段、额外用例字段、非空计数或矛盾状态均不足以证明归属或排除。真实原生探针及显式报告器仍按各自证据判定。Skill 和 wheel 的反例、两种结构的原生实跑和逐字段变异矩阵随候选交接。

R13 的两种对等检查矛盾已在 Skill 和 wheel 重现：原始空日志配零测试回执、原始零测试日志配普通回执，都让 B 虚报当前 `PASS`。替代候选只对同次摘要验证的日志字节应用与原生写端相同的末尾 1 MiB 零测试判定；回执须与该结果一致。即使日志形态相符，两份旧回执都缺探针设置也无法证明当时未启用探针；无报告器的对等检查不得用此缺失排除变化，有无法解释的同次用例文件也保留待核。显式报告器及有冻结无探针决定、日志和形态均匹配的原生对照保留各自已证的归属。边界、损坏日志、完整历史和归档回放随复验交接。

R14 的显式用例报告反例也在 #91 重现：有摘要绑定的原始日志显示零测试，仅删回执的空选择标记会让 B 虚报当前和历史 `PASS`；R14 还会误归属共享的 `a.py`。替代候选在同一读端入口核验每个可用的原始用例观测，无差异时也对摘要所对应的同一组日志字节应用原生末尾 1 MiB 规则。显式报告器与隐式探针的可疑正向用例不能用于当前状态、历史观测或归属，也不能由对应调用排除别行输入。有实证的失败、独立有效的用例和已封存的原生归档收据继续保留；读端不改写原始日志、用例文件或回执。归档验收原件与后来有争议的交付尝试分别验证。

R15 的两种真实空测试套件对照在 Skill 和 wheel 中复现：零测试诊断仅写入 JUnit 时，B 仍显示当前 `PASS`；另外输出同一诊断到 stdout 时，B 显示 `PENDING`。篡改、损坏或无法核验的显式报告元数据同样不能证明 B 独立。即使 A 确实执行并通过、且能证明该路径属于 A，B 的真实复验仍失败。本轮移除以其他行归属排除共享输入的规则。所有对照保留 B 原报告及历史 `PASS`，差异未获本行归属证据时为 `PENDING`；A 已证明的路径、B 当次真实失败以及无差异和新鲜具名复验的有效结果继续保留。

[回归入口](tests/test_capability_index.py)包含共享输入两种声明方向、三组六份同字节旧运行、真实失败和两次选择的复验、无差异与零合格检查、不可成立的文件树、迁移及删除、选中对等检查和原始报告格式，以及 native 归档断言重放。原 R16 同树本地实测为已安装 Skill 与 wheel 各 37/37、串行 Python 596/596（无跳过）、原生 OpenSpec 2.0.0 strict 11/11，Toolkit 和分发检查通过。合入回读时，远端 head 和合并提交均无 check run、commit status 或 Actions run，综合状态为 `pending`。正式 I4/I5、GitHub CI 与发布仍为 `NOT_RUN`，发布资格仍为 `FAIL_DO_NOT_PROMOTE`。

**共享输入归属诊断性写端已合入。** [PR #94](https://github.com/YoloJoel/agent-repo-kit/pull/94) 的实际远端头 `8739005093356eaa8ed14cbace1fa77cf667a8bf` 经独立复审后合入 `main@128ac0b02b23d099b1152175b7787bdb8016673a`。合入树 `902acc35d9341a56af4ab3acfb4da73abfc7464e` 与本地获批对象 `612549ebd0a37d12acb939e07c596535b5d51937` 一致。新的 `ark baseline verify` 在验证锁内冻结策略、选择、活动标记和计划摘要及同一派发计划，按原生报告器或 Python 探针记录实际派发尝试与可核对的同次日志、用例报告。运行目录内可选的 `attribution.json` 绑定 `run_id`、原 `inputs.json` 字节摘要和候选 revision，先原子落盘，再由最后发布的 `result.json` 用路径、版本和摘要引用。附件用完整临时文件原子创建，同名文件、目录或符号链接保留原状。附件不可编码、无法安全落盘或原输入绑定丢失时不附引用，主报告按原结果发布，主报告自身失败仍如实返回；证据缺失、冲突或归属读取范围未知时按诊断字段原样标明。快照匹配只说明两次观测相符，不能证明期间无替换或未读取。已封存的归档、旧运行、原输入和指纹保持原规则。索引继续使用 #92 的 R16 判定，不消费附件，也不因自报附件将 `PENDING` 提升为 `PASS`。

双入口验收用实际安装的 Skill 和 wheel 检查正常收据、启用标记、显式报告和探针、共享与隐藏读取、真实聚焦失败、附件跨轮及双改、未知版本、报告替换和原生归档。两入口均在被拦截版本复现同名文件覆盖和孤立代理项妨碍主报告，修订后验证原字节、真实退出码与主报告。获批本地树串行 Python 611/611（零跳过），已安装 Skill 和 wheel 各 13/13，原生 OpenSpec 2.0.0 strict 11/11，Toolkit 与分发检查通过。独立复审的原子发布竞争和故障矩阵每个入口 8/8，覆盖附件和主报告 I/O 错误及中断。远端头无 commit status 或 PR Actions run，本轮未触发 CI。正式 I4/I5、GitHub CI 和发布仍为 `NOT_RUN`，发布资格仍为 `FAIL_DO_NOT_PROMOTE`。

**知识文档本地内联链接已由 [PR #95](https://github.com/YoloJoel/agent-repo-kit/pull/95) 合入。** 审查头为 `22bfc524b8e0191f350b9ba7ec06fac033aeec1f`，合并提交为 `38b6f3d2137a2433ac39c276ad24a74565676a4d`，完整树相同。 依据现行 `REQ-BEHAVIOR-QUALITY-001`，链接目标提取保留成对及转义括号。以合入 #94 的主线为红对照，完整文件存在时误报截短路径，仅截短文件存在时误报通过。Astra 又在 `548ab17329e07ac3b6fa72a0bf64323945eb1379` 发现未闭合的标题吞掉后段真实断链、合法标题内的链接示例被误报。替代候选直接基于 #94。单双引号标题以第一个未转义的同类引号结束，合法标题整体跳过，畸形匹配之后继续扫描独立链接。[十六组回归夹具](tests/test_knowledge_inline_links.py)在 Linux 公开合成仓通过实际安装的 Skill 和源码构建 wheel 执行 `ark spec validate` 与 `ark onboarding-status --record`。两种安装各 32/32 条观察符合预期，已读回核对持久化回执。断链仍报 `knowledge-broken-link` 和 `PENDING/2`，路径安全、历史排除和已有仓独立待审项按原规则判定。精确候选、两个入口的红绿记录、串行 Python、OpenSpec 2.0.0 和分发日志随本轮交接。

**I4 v2 协议里程碑（已合入）。** [PR #96](https://github.com/YoloJoel/agent-repo-kit/pull/96) 于 2026-12-03 合入 `main@c01a55af80d6dec0b9628fb26dc382ae8f3ec17e`。Astra 复审通过的实际远端头为 `e3aa6d45c561b05923f403ea66a7d5b68bfdb8ff`，合并树 `8d9b81b06e55f76785f23be87ae6d3a9d5994f04` 与获批树一致。[现行预检手册](docs/iterations/i4-i5-cloud-preflight.md#4-i4-独立评估交接)规定匹配各臂的 2700 秒单调墙钟与 100 次工具调用派发前计数。生成 token 只作可选遥测，缺省为未知。公开模拟为 `NOT_RUN`，完整声明至多 `READY_FOR_REVIEW`，`host_provenance_verified=false`。

历史 `I4-FREEZE-208d005a` 按 v1 原样保管。独立保管者按[保管端流程](docs/iterations/i4-i5-cloud-preflight.md#新冻结与沿用核对)在启用前签发新 v2 冻结。沿用旧样本须核对前序冻结与原评分清单，并证明材料可恢复且仍未见。缺证时另冻未见替代样本。作者端只接收获准披露的状态及引用。

#96 的 Astra 独立回归为 **619/619**。执行者在 Linux x86_64、Python 3.12.14 和原生 OpenSpec 2.0.0 下串行全量 **618/619**，零跳过。一次已有性能回放的 p99 为 69.6 ms，高于 60 ms 上限。定向复跑和 Astra 新旧对照均通过，原因未确定。审查头与合并提交回读均为零 commit status、零 check run 和零 Actions run。

已完成的独立宿主核查尚未证明现有 Cloud Work 或原版 Codex 能覆盖所有工具路径的副作用前计数，也尚未证明可终止全部在途工作。正式 I4、完整 I5 和发布仍为 `NOT_RUN`，发布资格为 `FAIL_DO_NOT_PROMOTE`。

**公开 Catalog 具名交付复验。** 从 [#97 合并树](https://github.com/YoloJoel/agent-repo-kit/commit/637edb35ba7b3f0c7799d1a5719d0a71d58461fe) 实装 Skill 和独立 wheel，在同一冻结消费仓基线上的两个无远端检出复跑。[验收和命令](docs/evidence/catalog-named-delivery.md)记录 #10 的 563 字节源码摘要、原始 PENDING、当前无映射 PENDING/2 与零执行、四个需求的八项持久断言以及每轮日志和指纹。两条入口都得到 Ready PASS/0，具名交付正常 PASS/0、故意改变相等值重复插入后 FAIL/1、恢复原字节后以新 run ID 得 PASS/0。仅 `catalog-002` 的真实断言在红例失败，其余七项通过。开发仓本体的具名 delivery、活宿主默认 `baseline-repo`、实际归档、正式 I4、完整 I5、Actions 和发布仍未运行。原历史证据与四项待办保持，发布资格为 `FAIL_DO_NOT_PROMOTE`。

**公开排序冲突审计。** [PR #98](https://github.com/YoloJoel/agent-repo-kit/pull/98) 已合入 `main@8250f8bab94dd03fd209d1e0c70f1342a3a93e5f`，合入的树与审查头 `ca49e18fd6326214c13cde9ec518f735a533f3d3` 相同。本轮在该固定提交上复用无远端 Catalog 夹具，从 #11 逐字摘出降序承诺，保全 563 字节源码和升序事实对照。Skill vendored 和 wheel 的具名 Ready 各 PASS/0、八项通过；Delivery 各 FAIL/1、原八项通过，新增断言实际收到 `[A,a,b]`，与承诺的 `[b,a,A]` 不符。前后审计均 PENDING/2，输入可回读且新鲜，`AUD-CATALOG-003` 与 `DEC-CATALOG-003` 未决。[排序冲突证据和复跑](docs/evidence/catalog-order-audit.md)索引 run ID、指纹和固定输入。历史报告、已接纳条款和业务实现保持原样，未进行实际归档，正式 I4、完整 I5、Actions 和发布仍为 `NOT_RUN`，发布资格为 `FAIL_DO_NOT_PROMOTE`。

**I5 文档义务旧版升级已由 [PR #100](https://github.com/YoloJoel/agent-repo-kit/pull/100) 合入。** 合并提交为 `04fd05890329f8b9b7ecc20709eaa145ab412c38`，与审查头 `be18bd5b46d030e534b3bc9d84a4de245dee69b1` 的完整树一致。[PR #99](https://github.com/YoloJoel/agent-repo-kit/pull/99) 已合入 `main@f70e2d7cfc02e0098364038818bd4d1f46da8055`，审查头 `c7e85f3986084c6f7f954fa7f565969bbda4ce7f` 的树保持一致。该切片未处理公开 Catalog 的排序决策。该切片从 #99 固定 Git 对象实装官方旧 `rc.13@ed21df0` 和当前 Skill，验证 [I5 路径触发文档义务](docs/evidence/i5-document-routing-upgrade.md)。旧业务 PASS/0 只绑定原断言。旧内核在已登记的新文档路径上返回命令级 PASS/0，实际零执行，新义务为 NOT_RUN。显式升级后在同一比较基线和冲突字节上实跑 FAIL/1，对齐后由新 run PASS/0。旧历史记录逐字可读。此切片不包含真实宿主、正式 I4、完整 I5、Actions 或发布，发布资格为 `FAIL_DO_NOT_PROMOTE`。

**性能归档测试夹具已由 [PR #101](https://github.com/YoloJoel/agent-repo-kit/pull/101) 合入。** 主线 `6a47c6c82674ae8650db6be72d3c55e043ead56b` 的树与审查头 `6d319cf35cbaea054c00972cede910bff4ee0b1c` 一致。在 #100 合并基线上，未设置 `ARK_I2_NATIVE_OPENSPEC` 时，连续两次模拟归档的能力规范共用 `Bounded work.`，第二次交付因 `spec-repeated-purpose` 返回 `PENDING`，实际性能检查仍为 `PASS`。[夹具修订](tests/test_performance_verification.py)分别描述在既有协议路径更新限额和在新协议路径发布后继限额。归档前 `PENDING`、登记路径和摘要、篡改拒绝及重复同步断言均保留。[重复 Purpose 负控](tests/test_artifact_quality.py)也保留。显式指定的可执行文件不可用时，原生支路直接失败。只有未设置变量时才模拟归档。运行时、分发件和 Catalog 状态均无变更。正式 I4、完整 I5、GitHub CI 和发布仍为 `NOT_RUN`，发布资格为 `FAIL_DO_NOT_PROMOTE`。

Linux x86_64、Python 3.12.14 定向复验包括三个归档夹具和重复 Purpose 负控。未配置 OpenSpec 的模拟支路与显式绑定原生 OpenSpec 2.0.0 的真实归档各通过 4/4，均退出 0、无跳过。无效和空的显式路径均退出 1，独立核对保全原活动文件且未创建归档。OpenSpec strict 全仓 11/11、Toolkit 1/1、既有归档任务 11/11，分发一致性和差异检查通过。从仓库根目录串行执行 `PYTHONPATH=src python3 -m unittest discover -s tests -v`。默认未配置 OpenSpec 时发现 619 项，613 项通过，6 项因缺少原生入口跳过，退出 0。将同一原生 OpenSpec 2.0.0 放入 `PATH` 并显式绑定 `ARK_I2_NATIVE_OPENSPEC` 后，619/619 通过，零跳过，退出 0。Astra 独立定向两种模式各通过 4/4，模拟支路没有原生调用，原生支路实际归档五次。

**I5 旧 Skill 到源码构建 wheel 的文档路由复验已由 [PR #102](https://github.com/YoloJoel/agent-repo-kit/pull/102) 合入。** 合并提交 `6a16c49ec3b61ded9f6ba1efc789c3f248ec40c1` 与审查头 `b2b2083cfc0b7c224e76f0b080476141bcc56b71` 同树。从 #101 合并源码构建并离线安装 wheel，在公开无远端 Linux 夹具复用 #100 的真实旧 Skill 和文档冲突。旧业务原件仍为历史 PASS，旧内核处理新文档义务时命令返回 PASS/0、零 worker，义务为 NOT_RUN。被改的托管内核阻断升级且 217 份文件摘要不变。正常升级保留人工映射、历史回执和未暂存冲突，实际切换内核。运行前能力候选为 STALE。wheel 实跑相同冲突 FAIL/1、修正后以新 run PASS/0，各执行一次文档命令。[原始运行标识、输入摘要和复跑入口](docs/evidence/i5-document-routing-wheel-upgrade.md)记载具体证据。Linux x86_64、Python 3.12.14 中也复跑了 #100 的原 Skill 路径。显式绑定 OpenSpec 2.0.0 后串行 Python 全量 619/619，零跳过、退出 0。原生 strict 全仓 11/11、Toolkit 1/1、既有归档任务 11/11，分发和差异检查通过。本地分支 `work/i5-document-routing-wheel-upgrade` 的精确候选交 Astra 独立复审。其他平台、活宿主、正式 I4、完整 I5、Actions 和发布仍为 NOT_RUN，发布资格为 FAIL_DO_NOT_PROMOTE。

**公开 Catalog 升序决策复验。** 项目负责人确认保留现有升序。[承接决策 DEC-CATALOG-003](docs/decisions/dec-catalog-003.md)沿用原 ID。仅在新的公开夹具 Change 中 MODIFIED REQ-CATALOG-004，保留独立列表承诺、563 字节源码及原八项断言。安装 Skill 与 wheel 的新具名 Ready 各 PASS/0、8/8，Delivery 各 PASS/0、9/9。两路的正式决策台账解析到同一承接记录及 #11/#99 回链。#11 原台账仅可核路径和登记摘要，未找回原字节。实际执行产物先于完整范围两遍审计，两遍原件随 Change 保全。旧降序负对照仍是 Delivery FAIL/1 和审计 PENDING/2，原报告保留。[实测摘要与复跑](docs/evidence/catalog-ascending-approval.md)记录各 run 和摘要。绑定原生 OpenSpec 2.0.0 的串行 Python 全量 619/619，零跳过、退出 0。消费仓严格校验了旧比较 Spec 和新 Change，两路通过。Kit 全仓 strict 11/11、Toolkit 1/1、既有归档任务 11/11，分发及 diff 检查通过。已在两个临时消费仓通过原生 OpenSpec 正常同步并归档，升序当前规范、映射和原归档证据已回读。归档前具名审计作为 HISTORICAL 保留，按旧路径查询仍为 PENDING/2。归档后的新鲜 baseline verify 在 Skill run `20261205T151828-356ad998`、wheel run `20261205T151839-b5d3a79c` 均为 PASS/0，五检查九用例。在活动 Change 外登记并回读两遍现行升序审计，两路均 PASS/0。每路四类证据改动各触发 source-audit-stale/PENDING，恢复原字节后现行 PASS，原归档逐字保留。[PR #103](https://github.com/YoloJoel/agent-repo-kit/pull/103) 的精确头 `9648513b18e9062754422820dc5fefde8cb65ade` 经独立本地及远端审核后已合入。主线 `efa8dc6caaa665be1a71dc5762a362f0ec09568d` 相对获批头只多一个合并提交，文件树一致。Actions 未运行。本轮验收仅覆盖公开 Catalog 排序。#10/#11 其他未决项、默认 baseline-repo 活测、正式 I4、完整 I5、发布及 Actions 沿原状态。

| 项目 | 当前记录 |
| --- | --- |
| 已合入里程碑 | [PR #96](https://github.com/YoloJoel/agent-repo-kit/pull/96) 为最近的 I4 v2 协议里程碑，合并提交为 `c01a55af80d6dec0b9628fb26dc382ae8f3ec17e`。[PR #95](https://github.com/YoloJoel/agent-repo-kit/pull/95) 的知识链接修复已合入 `main@38b6f3d2137a2433ac39c276ad24a74565676a4d`。[PR #94](https://github.com/YoloJoel/agent-repo-kit/pull/94) 的新运行诊断性归属收据已合入 `main@128ac0b02b23d099b1152175b7787bdb8016673a`。[PR #93](https://github.com/YoloJoel/agent-repo-kit/pull/93) 的读端交接已合入 `main@e7161d837d8721774f9be7a11f025d872cf0ac94`。[PR #92](https://github.com/YoloJoel/agent-repo-kit/pull/92) 的能力索引共享输入归属读端已合入 `main@ff8015cde4bbc2c1ac6124e0a8032da8e33297ef`。[PR #91](https://github.com/YoloJoel/agent-repo-kit/pull/91) 的公开预检手册合并提交为 `050ee26662145fa68e05082af6a1c10423e8c26c`。[PR #90](https://github.com/YoloJoel/agent-repo-kit/pull/90) 的离线原生读取证据检查已合入 `main@a2838f37c55ca0287a728ea19bf6f233298c0356`。[PR #89](https://github.com/YoloJoel/agent-repo-kit/pull/89) 的 ADR 归档交接收尾已合入 `main@2ede02bc0a135f88e5559a9ac5e60db3190f7c22`。[PR #88](https://github.com/YoloJoel/agent-repo-kit/pull/88) 的 ADR 诊断原生归档及历史场景同步已合入 `main@da41a7edabbc5f9e1aabd9484b3d007fcf86f6af`。[PR #87](https://github.com/YoloJoel/agent-repo-kit/pull/87) 的 ADR 诊断交接收尾已合入 `main@7a078dc85a52090530b843a819854814c307ccbe`。[PR #86](https://github.com/YoloJoel/agent-repo-kit/pull/86) 的原生 ADR 结构诊断已合入 `main@83a3d3c5bc0e528efa0f4b88eee72570adf491d3`。[PR #85](https://github.com/YoloJoel/agent-repo-kit/pull/85) 的两段源优先审计证据已合入 `main@797e6464afade986a109231c4e4942362383fce0`。[PR #84](https://github.com/YoloJoel/agent-repo-kit/pull/84) 的跨代源码 wheel 证据已合入 `main@eace773472601f4486938dee86d5f34fa9edbca8`。[PR #83](https://github.com/YoloJoel/agent-repo-kit/pull/83) 的发布前收尾结构修复已合入 `main@cc04846dd614c0792837e20f6cb42d9d055bf399`。[PR #82](https://github.com/YoloJoel/agent-repo-kit/pull/82) 的五项历史活动 delta 修复已合入 `main@47ab82edce95a5505dc8e838b95003195d6bf6e3`。[PR #81](https://github.com/YoloJoel/agent-repo-kit/pull/81) 的修订证据保全及 CRLF 修复已合入 `main@35709ca93322ae385133b6e3bb88d7495d41091c`。[PR #80](https://github.com/YoloJoel/agent-repo-kit/pull/80) 的源优先审计 delta 已合入 `main@d61dcebbc5be87d8b31cb4756505eaa9c4500e66`。[PR #79](https://github.com/YoloJoel/agent-repo-kit/pull/79) 的 Baseline 规格交接 delta 已合入 `main@848ba7abd765dbb5f164e2c0efbb4162cadfe562`。[PR #78](https://github.com/YoloJoel/agent-repo-kit/pull/78) 的交付完整性原生归档已合入 `main@c1b740d661bd13558c10d2063414b0bdfeb87204`。[PR #77](https://github.com/YoloJoel/agent-repo-kit/pull/77) 的交付完整性历史 delta 已合入 `main@be6743ea209bcf5135921ddf0eab8cc1921209b7`。[PR #76](https://github.com/YoloJoel/agent-repo-kit/pull/76) 的原生 OpenSpec 严格诊断复验已合入 `main@3dceff23a97600bee8e855b6ce46ba83de0ce92b`。[PR #75](https://github.com/YoloJoel/agent-repo-kit/pull/75) 的 Claude Marketplace 安装验收已合入 `main@a343e4264a4a3b3021fd65407316c593e00d31a2`。[PR #74](https://github.com/YoloJoel/agent-repo-kit/pull/74) 的相对预算与缺源验收已合入 `main@a8e41f3950e8450c57fe36a27355b729b5de4047`。[PR #73](https://github.com/YoloJoel/agent-repo-kit/pull/73) 的绝对预算安装升级验收已合入 `main@5b85b60260ed36af5f8a19453e179a92f48c3a29`。[PR #72](https://github.com/YoloJoel/agent-repo-kit/pull/72) 将四切片联验记录合入 `main@68872df8789bb37da1053986ed16277b1764f3f7`。[PR #71](https://github.com/YoloJoel/agent-repo-kit/pull/71) 的只读刷新提示已合入 `main@58ca9a87355d327fdb078a5a4b4862635b36dfec`。[PR #70](https://github.com/YoloJoel/agent-repo-kit/pull/70) 的未决问题导航已合入 `main@3b3fd24c2e35fe3b21902428ea53e2354968d1f4`。[PR #69](https://github.com/YoloJoel/agent-repo-kit/pull/69) 的索引宿主保护已合入 `main@25bfe63709ea3fd328041f95d833c8def1b8ef3c`。[PR #68](https://github.com/YoloJoel/agent-repo-kit/pull/68) 的决定登记写权已合入 `main@bf914673c54f55098d473d038136197f9b4dd598`。[PR #67](https://github.com/YoloJoel/agent-repo-kit/pull/67) 的原生文档校验路由及 [PR #66](https://github.com/YoloJoel/agent-repo-kit/pull/66) 的能力索引已在主线。 |
| 前序交付 | [PR #64](https://github.com/YoloJoel/agent-repo-kit/pull/64) 的审查头为 `1332a8d6590eb5ed8b8bda5d321c50bc03d241e9`，合并提交为 `32a2f791dde9a315d22b5f3d2e982a76307b480e`。[I2 验收](docs/iterations/i2-performance-evidence.md#pr-64-首次同步的文件基线)在主线保留。[PR #65](https://github.com/YoloJoel/agent-repo-kit/pull/65) 已在 `main@1e2c4a2` 合入。 |
| I3 验收 | 已发 main 的旧档依据历史指纹实际读取的输入复算，按版本化 Git 属性恢复检出字节。旧读取会跳过的文件无需物化，显式指纹输入仍须验证。12 个检出对照和前轮 27 个历史回放符合预期，469 项本地测试通过，I3 安装入口完成 169 次运行。[本轮验收](docs/iterations/i3-cross-component-continuity.md#pr-65-旧档检出字节与指纹输入)记录实际旧安装对照及回归证据。 |
| 下一步 | 新 Work 从当前 `main` 继续。[I4 实机取证](docs/iterations/i4-i5-cloud-preflight.md#4-i4-独立评估交接)须在授权且隔离的独立宿主补齐宽裕等价性、完整 2700 秒、全派发路径的副作用前计数和在途执行单元终止，并在新冻结及启动授权齐备后启用正式评估。[I5 宿主验收](docs/iterations/i4-i5-cloud-preflight.md#3-i5-宿主交接)等待已授权会话、两臂隔离、同一冻结提示和可完整还原的原始 Rollout Trace。历史 `pretest-quality-closeout` 的四项交付任务维持开放，按原验收要求补证后再评估关闭资格。源优先审计 #11 已随 [#109](https://github.com/YoloJoel/agent-repo-kit/pull/109) 完成 Kit 历史 Change 归档。Baseline 规格交接 #10 的[五场景贡献证据](docs/evidence/baseline-spec-contributor-checks.md)已随 #116 合入，[历史 Change 归档](openspec/changes/archive/2026-12-09-complete-baseline-spec-handoff/)已随 #117 合入。Mac 首轮三项结构化验证与原报告仍为 `PENDING`，标准具名 ARK delivery 为 `NOT_RUN`。已有授权会话可用时，恢复活模型发现、调用和会话内普通 Change 的验证。共享输入归属读端已由 #92 合入，诊断性写端已由 #94 合入。索引继续沿用 R16 的判定。 |
| 后续次序 | I1 → I2 → I3 → I4 → I5。I2 和 I3 都依赖 I1，按负责人要求由不同 Work 对话依次执行。I4 汇合两条能力线，I5 单独处理分发与发布资格。 |
| 阻碍与授权 | 独立评估已找回原 `schedule` 134 项的冻结题包并核对全部 32 个源码文件。仍缺两组指定原始实跑的回执（执行 ID、实际模型及配置、宿主、依赖和时间），保留 `NOT_RUN`。I4 首次独立评估前，由负责人指定独立评估者并确认性能优化、跨组件重构各至少一项未见任务已固定并受控保管。内部模型、私有模块 M 和发布资格按原口径验收。升级 Marketplace pin、Tag 或 Release 另依发布授权。 |
| I3 已知限制 | 并行分支各自封存同一验收序号时，合流后仍拒绝该顺序。已合入的 [#106](https://github.com/YoloJoel/agent-repo-kit/pull/106) 收紧 [`ef7b8e9` 历史归档策略诊断](docs/iterations/i3-cross-component-continuity.md#历史归档策略无法证明时的诊断)，缺证返回 `native-scope-origin / PENDING / 2`，历史版本改按原始数值精确取证。旧版实装写端的 `1.0`、`100e-2` 在两条读端均可回放，近似值和无法转换的指数继续待核，当前策略仍要求整数 `1`。原归档字节保留。旧 CLI 对布尔 `true` 的隐式放行与旧 JSON Schema 不一致，布尔历史仍待核。本轮本地候选补齐已确认的一项过渡诊断，归档证据证明收据必需时，缺失或检出字节与首次归档不符均待核。较早报告 revision 仍可用来解释范围，实际交付 revision 须有同次独立原始记录。本轮仅覆盖此诊断。 |

**#11 源优先审计处置理由与登记回读（#107 已合入）**。[PR #107](https://github.com/YoloJoel/agent-repo-kit/pull/107) 已合入 `d9aefe09a154455b42072f8d96d405957e34bda1`，合并树与获批头 `e4c901c42b4612a36393a9240a6099e9f450da8c` 一致。登记 `fixed` 或 `rejected` 要求非空白字符串理由，无效写入退出 1 且保留台账及快照。回读先核对同一次读取所得原字节的台账摘要，再解析匹配内容。摘要不符时，具名、汇总和 onboarding 均以 `source-audit-stale / PENDING / 2` 给出变化路径，汇总仍显示无关未决项。onboarding 的质量主题取自同一份已核验报告。摘要匹配、但旧处置缺合格理由的当前证据为 `source-audit-disposition / PENDING / 2`，保留原回合描述。匹配内容缺必要回合或 finding 字段为 `source-audit-invalid / PENDING / 2`。已关闭归档仍可按历史回读。本轮保留台账、报告和快照字节。

[复验脚本](tools/qualify_source_audit_disposition.py)在 Linux 无远端合成字典仓实际运行已安装 Skill 的 vendored CLI 及独立 wheel，各 31 项。被拒候选 `6144540` 的两路三种入口都在缺 ID 的草稿上重现 `FAIL/1`。替代候选对缺 ID、截断 JSON 均待核，恢复原字节即具名 `PASS/0`。原 #11 写端实跑证实无 `pass_count` 的两种旧记录可继续定位，合法处置 `PASS/0`，缺理由待核。审计定向 17/17，原生 OpenSpec 2.0.0 全仓 strict 11/11、Toolkit 1/1，分发生成与差异检查通过。绑定原生 OpenSpec 后，串行 `PYTHONPATH=src python3 -m unittest discover -s tests -v` 为 625/625、零跳过。

按 [#85 公开合成矩阵](docs/evidence/i5-source-first-audit-qualification.md) 重跑具名普通交付。实际 OpenSpec 2.0.0 与两路安装入口的结果均为有效审计 `PASS/0`、相关审计所绑定的说明文件漂移 `PENDING/2`、复查重登 `PASS/0`、仅无关报告未决仍 `PASS/0`。每轮实际 worker 3/3。Skill run ID 依次为 `20261207T024818-1a4bad33`、`20261207T024820-6aaf38f0`、`20261207T024821-47484289`、`20261207T024823-082de241`，wheel 为 `20261207T024830-e059463c`、`20261207T024831-29f3b593`、`20261207T024832-70e5d6bb`、`20261207T024833-88e188dc`。#85、#103 原证据保留，本轮归档资格未提升。Mac、Windows、Actions、I4/I5 和发布未运行。

**#11 具名贡献交付证据（#108 已合入）**。[PR #108](https://github.com/YoloJoel/agent-repo-kit/pull/108) 合并提交为 `3e0bf42aad1c53bbfc8db2495693be35fe822a51`。维护者选择按 Kit 现有贡献流程为活动 Change `source-first-post-generation-audit` 补证。[交付证据与回执索引](docs/evidence/source-audit-contributor-delivery.md)固定 #107 合并树、delta/Toolkit blobs、`DEC-CATALOG-003` 及前轮同树实跑。当前重验 #11/Toolkit/全仓 strict 各为 1/1、1/1、11/11，源审计 17/17，分发检查与安装字节核对通过；前轮 625/625 和双入口各 31/31 以原回执复用。原 #11 报告仍为 `PENDING` 且逐字保留。开发仓无消费者 policy，标准具名 ARK delivery 为 `NOT_RUN`。证据及回执已经 Astra 独立复核，归档为下一项。

### 源优先审计历史归档候选

在仅供复核的 Linux 工作树，从 #108 合并提交 `3e0bf42aad1c53bbfc8db2495693be35fe822a51`、tree `d284a5ca858a55616a3691be444b696840bd49b9` 出发。按维护者选定的 Kit 贡献流程，结合 [#78](https://github.com/YoloJoel/agent-repo-kit/pull/78)、[#88](https://github.com/YoloJoel/agent-repo-kit/pull/88) 同仓先例和 #80 对本 Change 的原生演练，使用 OpenSpec 2.0.0 执行默认验证与规范同步的 `openspec archive source-first-post-generation-audit --yes --json`，退出 0。原生结果为 `specsUpdated: false`，四类规范变更均为零。

[归档目录](openspec/changes/archive/2026-12-07-source-first-post-generation-audit/)中的五个文件及其模式与原活动文件一致，Git 识别为五个 `R100`。现行 Toolkit 整份规范、`REQ-SOURCE-AUDIT-001` 的六个场景及之前 50 份归档文件逐字保留。归档前目标 strict 1/1、Toolkit 1/1、全仓 11/11、归档任务完成度 11/11。归档后 Toolkit 1/1、全仓 10/10、归档任务完成度 12/12，原生检查均退出 0，分发、链接与 diff 检查通过。产品和规范字节不变，本轮沿用 [#108 所绑定的贡献证据](docs/evidence/source-audit-contributor-delivery.md)，未重跑产品全量。

原 [#11 报告](openspec/changes/archive/2026-12-07-source-first-post-generation-audit/verify-report.md)的历史 `PENDING` 保留。开发仓仍无消费者 policy，标准具名 ARK delivery 为 `NOT_RUN`。本轮仅为历史记录的本地原生归档候选，待 Astra 精确复核。消费者门禁、I4/I5、远端 Actions 及发布资格沿用原状。

**I5 原生读取启动前核对。** 本地文档候选基于 [PR #112](https://github.com/YoloJoel/agent-repo-kit/pull/112) 合入的 `99fcbc6e315915fb9e1fdb7799440006877fa0c2`。[I5 宿主交接](docs/iterations/i4-i5-cloud-preflight.md#3-i5-宿主交接)要求在发送任一冻结提示前，以各臂实跑身份、配置和挂载核对 A 的目标缺失及隔离、B 的原生 `skills.read` 注册及目标包来源，并以主 `SKILL.md` 的字节数和 SHA-256 绑定安装清单。A 可有通用工具注册。若受支持的提示前取证或另行获准的合成核验均无法确认，启动准备保留 `PENDING`，正式 I5 保留 `NOT_RUN`。Linux x86_64、Python 3.12.14 下，`test_cloud_preflight.py` 定向 8/8，原生 OpenSpec 2.0.0 全仓 strict 10/10、Toolkit 1/1，`python3 tools/build_native.py --check`、链接和 `git diff --check` 均通过。I4 节逐字保留。本轮未实跑宿主、冻结提示或真实取证。

**I3 历史归档缺失运行收据诊断。** 本轮从 [#113 合并](https://github.com/YoloJoel/agent-repo-kit/pull/113) 的 `ca2a395f7b1a0f29d7bcee28fa6dfa2b6e37672f` 出发。归档首次落库的原成功交付报告列出非空 `consumer_runtime_inputs`，且该时点台账逐项匹配并归属同一 Change 时，读回须核对 `consumer-runtime.json` 的当前字节与首次归档原件一致。首次归档缺件、检出缺件或字节不符时，直接读回给出 `native-scope-origin / PENDING / 2`，点名 Change 和收据，提示恢复原件或以明确 Scope 的后续 Change 重新验证。后继仍报 `consumer-original / PENDING / 2`。共同的版本标签、别的 Change 的归属和当前工作树中的补件均不能建立首次归档证据。现行严格核验沿用原有入口。

在 Linux x86_64、Python 3.12.14 和 OpenSpec 2.0.0 下，用固定 `ef7b8e9` 过渡安装器和 `32a2f79` 旧发布基线入口生成公开合成归档。基线及候选各走已安装 Skill 的 vendored CLI 和独立 venv 源码 wheel，每路 8 个兼容读回、1 个恢复和 1 个后继对照，另复验首次候选的部分恢复误判。在 #113 基线上两类缺件均为 `PASS/0`。首次候选仍将空文件、截断及不同字节误判为原件。修订后两个入口分别实跑直接交付读回、后继 ready 和后继 delivery。缺件、空文件、截断和字节不符均在直接读回得到 `native-scope-origin / PENDING / 2`，两条后继命令仍为 `consumer-original / PENDING / 2`。恢复首次归档原件后三条命令均为 `PASS/0`。若首次归档缺件，后来写入与旧写端完全相同的收据也仍为 `PENDING/2`。正常过渡归档、旧发布基线无收据、普通过渡 Change 无输入、合法未提交输入、较早报告 revision 和其他 Change 归属均保持通过。原 Git 归档树、提案、台账和收据摘要逐项核对。直接复验仍按既有流程生成新报告，合成检出随后恢复原报告字节。两个安装入口的既有历史数值对照各 4/4，现行策略仍拒绝浮点、布尔和字符串版本。定向测试 `test_consumer_continuity.py` 11/11，原生 strict 全仓 10/10、Toolkit 1/1，分发生成及 `git diff --check` 通过。

较早报告 revision 保留旧格式的证明上限。旧引用可解释范围，实际交付 revision 仍须绑定同次原始独立记录，本轮未追认该项历史义务。本轮保持本地候选，交由独立设计者核对精确对象。真实消费者、外部对端、I4/I5、Actions 和发布均未运行。

**Python 模块取证的仓根别名兼容。** 在固定 #116 的 Mac 公开连续性测试中，Python 3.15.2 与 Homebrew 3.11.17 各 10/11；同一合成目录经临时路径别名传给 `consumer_command_inputs` 时未能确认模块，使用解析后的根可找到两个文件。本轮基于 #117 的 `4e2a03a0af1af92bc5b9c13c6fdc32e011490d31`，在 Linux 用父目录符号链接重现两种取证模式的失败。模块搜索父目录原本已解析，修复使项目根使用同一规范路径，并沿用安全路径检查，拒绝所选模块文件相对路径中的符号链接。普通 CLI 已通过 `root_at` 规范化根；本轮修复的是直接传入根别名的模块取证。缺少模块文件、仓外模块和仓内外的文件符号链接均保持未确认。原收据字节和运行门槛保留。

Linux x86_64、Python 3.12.14 定向 12/12、零跳过、退出 0。经项目级安装的 Skill 初始化助手和离线源码 wheel 各通过两项取证断言，`--repo` 别名下的具名 baseline 验证各 PASS/0，分别执行一条公开合成用例。OpenSpec 2.0.0 全仓 strict 9/9、Toolkit 1/1、既有归档任务 13/13，分发与差异检查通过。首发移交时 OpenSpec 2.0.0 绑定的串行全量仍在运行，尚无全量结论。[PR #118](https://github.com/YoloJoel/agent-repo-kit/pull/118) 已合入 `afbc4ccf7f3d9d3e6dc87c3356b78e8cea5b420f`，与获批头同树。Linux 串行全量 627/627、零跳过、退出 0，Mac 3.11.17 和 3.15.2 的定向各 12/12。GitHub Actions、正式 I4/I5 和发布未运行，发布资格保持 `FAIL_DO_NOT_PROMOTE`。

**I4 独立预算监督第一片。** 从 [Kit #118 合并主线](https://github.com/YoloJoel/agent-repo-kit/commit/afbc4ccf7f3d9d3e6dc87c3356b78e8cea5b420f) 分出本地候选，见 [复跑入口](tools/i4_codex/README.md)。独立监督进程在同一臂原子保留 100 个名额，按 2700 秒单调时钟在进入处理器前取得二次许可；实际进入与停机待实证。公开套接字对照和独立文件观察通过；并发同标签、最后一槽、候排越时、交换/重放许可与记录失败有定向测试。固定 Codex 0.174.0 源码 `2d42293d1d32079068f1e4ed8aa70fdbf146ec01` 和原锁在一次性副本核对，窄 registry 覆盖层已成功应用，保留上游审批与停机检查。完整 Codex 覆盖层和 Mac 端均未编译验证，真实 Codex 派发、独立宿主覆盖、在途整臂终止及宽裕预算等价性仍待证；工具中的本地一致表示对账成立。正式 I4/I5 为 `NOT_RUN`，发布资格保持 `FAIL_DO_NOT_PROMOTE`，本轮未运行 Actions。本次从主线继承 #118 的产品字节。重跑时一个并发请求被 Python 的默认套接字队列拒绝，未进入预算判定；已保留默认队列 EAGAIN 原件及原 25/25，显式队列仍由监督器与测试共用。此修订定向 10/10、并发重复 25/25、既有公开预检 11/11；OpenSpec strict、分发和差异校验通过。账本关闭时刻及以后拒绝进入和副作用观测；未进入的保留记录结账取消、审批和截止等原因。发送未达、回执不明和明确拒绝分别取证，不自动重复；成功结账与未进入原因分字段。取消 reserve 在写入前记未发，尝试写入后失去应答记回执不明；缺结账或回执不明为 UNPROVEN。固定 Rust 1.99.1 下单独编译了实际 adapter，四组公开套接字旧版均失败、修订版均通过，另有 Rust 单测 1/1。下片按复跑说明验证真实进程身份与独立保管、二次许可后的最终时限、整臂与后代停止，以及 MCP/provider 和其他入口的阻断。

## 在新对话中开始

在 ChatGPT Work 关联本仓库后，可以直接发送这段话：

> 继续维护 YoloJoel/agent-repo-kit。先读取最新 main 的 HANDOVER.md，核对当前迭代、开放 PR 和实际提交。有未完成工作就从已有分支和证据继续，否则执行交接页列出的下一项。按已批准的迭代设计完成本轮验证、更新同一份 HANDOVER.md，并把结果持久化到仓库。我会在新对话启动下一轮。

1. **接手。** 从最新 `main` 读取本页、[贡献规范](AGENTS.md)和本轮设计。若已有本轮分支或 PR，核对其最新提交和该分支的本页，恢复尚未合入的工作。旧会话中的消息或未提交工作区不作为接力依据。
2. **执行。** 保持一个正在交接的迭代。按本轮范围修改、运行验证、记录结果。遇到实际阻碍时，在对应分支保存可恢复的变更，在本页写明阻碍、可独立完成项与恢复条件，并保留可由新对话找到的 PR。
3. **收尾。** 将本页更新与本轮改动放进同一个 PR。交接表写清完成的迭代或子项、工作分支或 PR、可定位证据、运行结果及跳过项、遗留事项和下一动作。标注哪些状态随该 PR 合入生效，避免候选状态被当作主线状态。合入后用 GitHub 的实际 PR 和提交核实，后续对话从 `main` 继续。
4. **处理并发。** 如主线的交接记录或同一迭代的 PR 已变化，先合并最新事实、复核退出条件，再更新本页。详细执行记录放在对应 Change、PR 或证据目录，本页保留恢复所需的结论与定位。

## 验证与适用边界

- 后续迭代统一在本地工作区执行验证。合入依据为本轮实际执行的本地检查，PR 和交接记录注明候选提交、环境、命令、退出码与跳过项。至少按本轮范围执行适用的测试，涉及分发时运行 `python tools/build_native.py --check` 并验证安装路径。需要跨平台或特定宿主证据时，在可用的本地环境补跑，缺失环境记为 `NOT_RUN`。GitHub Actions 已改为手动触发，日常 Work 接力无需触发或等待远端作业。

- 原生全量复验从仓库根目录运行以下命令。`OPENSPEC_BIN` 可指定同一个 OpenSpec 安装的可执行文件绝对路径。基线与候选使用同一文件，版本通过检查后再传给原生夹具。

  ```sh
  (
    set -eu
    native_openspec="${OPENSPEC_BIN:-$(command -v openspec)}"
    test "$("$native_openspec" --version)" = 2.0.0
    export ARK_I2_NATIVE_OPENSPEC="$native_openspec"
    export PATH="$(dirname "$native_openspec"):$PATH"
    PYTHONPATH=src python3 -m unittest discover -s tests -v
    python3 tools/build_native.py --check
    "$ARK_I2_NATIVE_OPENSPEC" validate toolkit --type spec --strict --no-interactive
  )
  ```

- 重要代码、Skill、Spec 或实验协议变更沿用修改前、修改中、修改后三阶段校验，每阶段至少三次独立检查。按阶段分别覆盖需求和反例及基线、实现和边界及定向检查、最终差异和独立复验及全量回归。作者负责修复，审查者独立复核；记录角色与隔离范围、被测版本、命令、结果和跳过项。维护 Kit 使用 ChatGPT Work；声称支持某个内网模型或宿主时，需保留该模型或宿主自己的实测。
- 已发布快照的入口为 `initialize-repo` 和 `baseline-repo`。主线已合入 I2 的 `optimize-performance` 及普通 Change 性能契约实测。原生宿主、迁移和发布资格分别在后续授权范围验收。[实现架构](docs/architecture.md)与[兼容范围](docs/compatibility.md)记录已交付部分。
- 生成资格仍为 `FAIL_DO_NOT_PROMOTE`。该阶段 Marketplace 固定在 `0.4.0-rc.13@ed21df0`；当前指向见 [索引](.claude-plugin/marketplace.json)。旧 `schedule` 的 134 事实门槛、内部模型和模块 M 的 R1–R8 对照分别验收。外部 [`schedule` 24 题](docs/evidence/quality-repair/schedule-phase1-flash.json)和[已启封的 `circuitbreaker`](docs/evidence/quality-repair/circuitbreaker-holdout-flash.json)有各自的冻结结果。具体门槛和旧任务映射见[迭代设计末表](docs/iterations/engineering-evolution.md)。
- 需要追溯旧任务卡、模型分工或实验背景时，查阅[旧交接包固定快照](https://github.com/YoloJoel/agent-repo-kit/tree/ef7cce2ef81f8c2953673e2e7fc2b917103587f7/agent-repo-kit-handover)、[历次 ADR](docs/adr/)和[原始证据](docs/evidence/)。当前执行次序以本页为准。
**能力索引 Git 根别名兼容。** Mac 在 #118 的原全量中发现 capability-index 两处失败。在 #119 合入主线 `cd49e58d1a1a8100b095d00d1b24cd942115217e` 的 Linux 对照中，父目录符号链接复现暂存策略读取的 `ValueError` 和缺失 `capability_index_refresh`，直接路径两项通过。修订按 CLI 既有做法解析本地检查和能力索引的项目根，并在读取 Git 策略副本前统一坐标。Git 子项目仍依原边界筛选，仓内登记路径防越界和暂存策略防覆盖判据保持。已复跑两条别名原例、七项定向用例和一个别名下的嵌套/同名兄弟文件独立对照。OpenSpec 2.0.0 全仓 9/9、Toolkit 1/1、历史归档 13/13，分发与差异检查通过。此候选与 I4 派生锁工具独立。Mac 在原 `TMPDIR` 下复验代码提交 `1b52cd0dcd2634a2f05897a95f0c6e847751c58c`。Python 3.11.17 与 3.15.2 的路径别名定向各 2/2、退出 0。Python 3.11.17 的 capability-index 整组共 85 项，80 通过、5 跳过、零失败，退出 0。该回执绑定上述代码提交。本次纯文档提交只记录结果。正式 I4/I5 与发布状态沿用。

**I4 构建锁适配。** [PR #119](https://github.com/YoloJoel/agent-repo-kit/pull/119) 已合入 `cd49e58d1a1a8100b095d00d1b24cd942115217e`，与精确获批头 `419e7b00df0692b48e72c8a9cd3bd37900d2f419` 同树，GitHub Actions 零次。独立 Mac standalone adapter 4/4、单测 1/1。Mac 已在独立副本确认 Cargo 1.99.1 离线派生只同步 182 个 workspace 版本，外部包和依赖边不变；校验过的 V8 与派生锁的 locked/offline fetch 已通过。Mac 的独立受限实验已离线生成 Mach-O 并通过 --version，预算单测已启动。这次 Mac 实跑未使用本地候选的发布脚手架。本地后续候选的[构建入口](tools/i4_codex/README.md#prepare-and-compile-on-the-authorized-mac)只在新副本派生锁，守住原始和实测派生锁双摘要、编译前后验证、官方 V8 双产物校验，并保留构建回执。Linux 已真实跑 pinned checkout 与 overlay 检查，原锁前后同字节，非 Apple Silicon 构建拒绝；四组 Cargo 模拟覆盖成功、编译失败及编译前后锁变动，使用真实 Git staging、锁及 V8 校验。该证据只覆盖脚手架，完整本机编译、实际 Codex 处理器与停机、正式 I4/I5 仍未由本轮验证。发布资格为 `FAIL_DO_NOT_PROMOTE`；本地候选待独立精确复审。

**I4 构建产物与回执原子呈现。** 已基于 [#120](https://github.com/YoloJoel/agent-repo-kit/pull/120) 合入主线 `935165fb4277eb4cd2a97c9d558942c309118cad` 重建独立候选，构建工具三文件与原候选 `6c3220faf49041a702a5586fd4a28e3a5cf4f2a1` 同 blob、同模式。编译前后各自校验实际传给 Cargo 的 V8 archive 与 binding；原锁保全、派生锁和 overlay 原有校验及离线编译入口保留。成功二进制及 fsync 后的回执在私有目录内准备齐备，最后一次重命名才共同出现在 `verified/`。单独篡改两份 staged V8、成功回执 ENOSPC 及目录发布 EIO 均拒绝，失败时无最终可执行文件。对照包含编译前漂移、模拟编译非零退出、正常完整回执及独立 Git/文件校验；Cargo 和二进制为公开合成夹具。不改 capability-index 候选、正式验收或发布资格。Mac 独立编译的 Mach-O 不充当本候选工具端到端通过证据。在 #120 后基线上已重跑 Linux 合成构建 9/9、工具测试 13/13、现有公开预检 11/11。OpenSpec 2.0.0 strict、分发和差异检查通过。Mac 真机候选复验和正式 I4/I5 仍待证，本地候选待 Astra 精确复审。

**I4 构建候选：Mac 原生复验补证（仅构建）。** 上段“Mac 真机候选复验仍待证”是复验前的状态。本次在独立 Apple Silicon 副本实跑的 Kit 代码为 `1a8090c2d5776f8f4105f626c1e0544544e507e0`（树 `468f593448498fe52957e13aed16dfc60ad78cfb`，唯一父提交 `935165fb4277eb4cd2a97c9d558942c309118cad`）。固定 Codex 源为 `2d42293d1d32079068f1e4ed8aa70fdbf146ec01`，Rust/Cargo 1.99.1；以下是该代码提交的回执，不是文档候选又一次编译。

- [构建入口](tools/i4_codex/prepare.py)的 `check`、`prepare`、`build` 和产物的 `--version` 四步退出码依次为 **0/0/0/0**；独立观察器及外层运行器也均退出 0。版本输出 `codex-cli 0.174.0`。
- `aarch64-apple-darwin` Mach-O arm64 二进制 SHA-256：`de508854a5809cb97f137f522ad523c01ee73e974b5eaf4730091c8b32903682`；`verified/build-receipt.json` SHA-256：`1559c1d6282c618bd051bbf3d3119cd02ff8bfd2e8af8e7130438d8da93d9409`。原始 Cargo.lock 在源和准备副本的构建前后均为 `cb9b7cac8bed0ce58befec281079723f6a2f270b985c42fdc8877f4a93071edd`；回执中的派生锁构建前后均为 `159847a9a6d4ab06688dde5111aba7bc3f10b8fa8e678b5e2ef56d690148d366`。
- 首次观察到 `verified/` 时，二进制和回执均已在场；`before_exit_observed=false`，未观测到构建进程退出前的发布瞬间。这是该候选真实离线构建及版本查询的证据，不是中间状态始终不可见、真实工具派发或停机的证明。正式 I4/I5 均为 `NOT_RUN`，发布资格仍为 `FAIL_DO_NOT_PROMOTE`。

**I4 宽裕预算等价性交接。** 在 #121 合入主线 `5b2d7844798067bc0f4a85d71821fbe01cacf180` 上，只补预检手册 §4 对冻结基准实际 MCP 可调用性的三种裁定。固定补丁在预算登记前拒绝对应 registry 路由。正式工具范围缩减仍须 Joel 批准，等价性仍须独立实证。本轮只核对固定源码、链接和文档差异。正式 I4/I5 均为 `NOT_RUN`，发布资格仍为 `FAIL_DO_NOT_PROMOTE`。[预检手册 §4](docs/iterations/i4-i5-cloud-preflight.md#隔离与等价性)

**I5 Mac 公开夹具预检客户端（修订候选）。** 固定 [Kit #122 主线](https://github.com/YoloJoel/agent-repo-kit/commit/136a5f22951cd1cd4cb119e9b9d03a43f6ff2cff) 与 Codex `3abf31016e5dce07567454292571151829135df0`。[预检入口](tools/i5_macos/preflight.py)核对外部批准摘要、两臂 UID/GID、公开夹具及磁盘上的二进制，并拒绝 setuid/setgid。离线对照经 `fs/readFile` 与固定 `command/exec` 分别检查本臂和对臂。匹配请求的对臂成功回包立即停止，告警只记发起臂、通道及已批准的夹具摘要。对臂 `fs/readFile` 的成功回包须携带标准规范 Base64（允许空值）；非规范编码、错 ID、超时、未配置、缺文件或无关错误仍待核。固定版服务器自述版本精确为 `0.172.0-alpha.2`，冲突即停止；版本自述和磁盘哈希均不能绑定实际启动进程。

Darwin 同一匿名管道的两端可返回不同 inode，候选仅检查描述符类型与方向。原生 `probe` 入口在打开任何描述符前拒绝，等待独立可信的启动器回执，须绑定独立建立的两条管道及方向、实际子进程及 UID/二进制、干净未登录配置和生效的出站阻断。Linux Python 3.12.14 在独立恢复的精确候选上定向 21/21、零跳过，包含双臂的有效与畸形 Base64、双臂双通道告警、Darwin 同管道模拟、版本拒绝和实际预检 CLI 的阻断。分发与差异检查通过。正式 I4/I5 仍为 `NOT_RUN`，发布资格为 `FAIL_DO_NOT_PROMOTE`。未启动 Mac、原生 App Server、模型或 Actions。

**I5 可信启动器回执第一片（R2 已合入）。** [#124](https://github.com/YoloJoel/agent-repo-kit/pull/124) 合入树 `1ec691d3c79cc9f25f2c71174d424088de063965` 与独立批准树一致。基线为 [#123 合并树](https://github.com/YoloJoel/agent-repo-kit/commit/82d42a5026de277e1566c177791ffd43cb49a21e) `447c5ffcd5c85af8fc060d9f0089c7ed52326b82`。[启动器](tools/i5_macos/launcher.py)仅在私有 Linux 合成适配器内启动固定回显子进程。两臂各自创建两条单向管道，以实际子进程、出生时间、UID/GID、映像、固定启动配置和端点绑定一次性挑战、运行、臂及计划摘要。锁内领取一次，发送前复查，每臂只写入自身的 64 字节挑战。父端在原响应管道上对有界回显逐字节核对；记录只含固定结果。双臂同时存活且各自回显通过。对臂回显、同长度错值、空值、截断和畸形均拒绝；领取前及并发失败对照由真实合成子进程报告零输入。Linux 从等同 #123 的 Git 树独立恢复后定向 44/44、零跳过（启动器 23、既有预检 21），分发与差异检查通过。原生入口仍为 `PENDING/2`，待独立提供生效的启动前边界和启动后的实际进程及管道绑定。合成回执不认证原生宿主。正式 I4/I5 为 `NOT_RUN`，发布资格为 `FAIL_DO_NOT_PROMOTE`。本轮未启动 Mac、App Server、模型或 Actions。

**I4 公开开发夹具与 Mac 停机近似补证。**

- 独立复核通过的 [DEV-PERF-01 原版](docs/evidence/engineering-evolution/i0-development.json)使用 `2f950ce95f4bf417b609b0f80edbff729641f6ed` 的 `examples/task-dispatcher`。原生 macOS arm64、Python 3.11.17 的一轮实测中，32 个主题各登记 16 个处理器，40/40 预热、240/240 计时投递通过。逐次在计时外核对 16 个有序结果、空失败和审计。最近秩第 238 个原始延迟为 **38,541 ns**，向下取整为 **38 µs**。整进程峰值 RSS 为 **21,528,576 字节**（Darwin `getrusage(RUSAGE_SELF).ru_maxrss`，原单位字节），有效轮退出 0。原始序列 SHA-256 为 `cffb3a0ef1e146e8f2533ac7d4afb41f3676f9c66a8e238fe420898269641eea`（请求顺序、纳秒、逗号分隔、末尾 LF），采样脚本 SHA-256 为 `0eea16b2e7310396e1379268c5b40c48de546a4b6ec66aa1d4ca3a05a263bac9`。此前附加计时工具退出 1 的尝试单独保留。这次原版单轮未纳入下述配对比较。
- 原生 Darwin 自有进程终止近似 **3/3**，七个子进程均已回收。正控记录一个预期副作用；组长在场和先退出两例都通过实际 Darwin 枚举核对组成员，仅向本次创建的成员发送信号。普通成员按 TERM 退出，抗 TERM 成员存活至 KILL，两例均无副作用标记。组级 `EPERM` 为注入条件。实际执行的探针 SHA-256 为 `29e0010062df397c16261efb014cd42cec26e12f2c9e0ddbe9044a90cacacb46`。[固定上游 Rust 测试](https://github.com/openai/codex/blob/2d42293d1d32079068f1e4ed8aa70fdbf146ec01/codex-rs/utils/pty/src/process_group_tests.rs#L16-L75)仍为 `NOT_RUN`，既有授权构建副本和可核验离线缓存未能恢复。覆盖完整派发路径的 2700 秒截止与整臂停机仍待独立实证。
- 原生 Darwin arm64 预算方法截止实测。直接调用 #127 原样 `Budget.handle()`，按默认单调时钟实等 **2700 秒**。一次按时进入产生唯一标记，由独立进程实际读回。截止前已预约的请求在过期后尝试进入时结账并获 `deadline` 拒绝，截止后发起的新预约也获 `deadline` 拒绝。关闭后无未结预约，原样复算为 **`CONSISTENT`，退出 0**。证据范围为预算方法与账本。Socket 和网络传输、真实 Codex 派发、整臂终止、系统挂起计时及正式 I4 均未覆盖。
- 原生 Darwin arm64 预算方法第 100 槽争用实测。放锁前的两次原生快照均同时观察到两个线程在 #128 原样 `Budget.handle()` 的同一实例争用同一把锁。仅一方取得第 100 槽，另一方获 `tool_limit` 拒绝。取消第 99 次预约后，新申请仍获 `tool_limit` 拒绝。独立进程观察到胜者的一次入口并读回唯一标记。关闭后无未结预约，原样复算为 **`CONSISTENT`，退出 0**。证据范围为公开夹具的预算方法并发、取消计数与账本。传输、生产 Codex 派发及正式 I4/I5 均未覆盖。
- 原生 Mac 公开夹具两臂早停实测。两臂各在同一运行内串起预算准入、显式早停，以及自有处理器及其直接子进程的回收。及时臂的独立观察器只读回早期副作用，原样复算为 **`CONSISTENT`，退出 0**。故意延迟负控的独立观察器实际读回关闭后的晚写，原样复算为 **`UNPROVEN`，退出 2**。两臂在关闭后和回收后均拒绝新预约。证据限于公开夹具的协作式进程链。任意后代、生产 Codex 派发、2700 秒自动整臂停止及正式 I4/I5 均未覆盖。
- 原生 Mac 公开夹具持票早停实测。两臂均在第一张票获准进入、独立进程读回一次早写后，持有第二张未进入的预约。关闭前弃票一臂原样复算为 **`CONSISTENT`，退出 0**。直接关闭一臂留下未结预约 `[2]`，原样复算为 **`UNPROVEN`，退出 2**。两臂均回收自有处理器及其直接子进程，独立观察器均只见一次入口和一次早写。关闭后旧票请求进入、补弃及两次新预约均被拒绝，账本与关闭时逐字节一致。证据限于预算方法与自有协作进程链。正式 I4/I5 仍为 `NOT_RUN`，发布判定保持 `FAIL_DO_NOT_PROMOTE`。

**I4 公开开发夹具追加验证。**

- [DEV-PERF-01 三对配对比较](docs/iterations/i0-evaluation-baseline.md#公开开发输入和计分)经独立复算为 `PASS`。B 取 `2f950ce95f4bf417b609b0f80edbff729641f6ed` 的 `examples/task-dispatcher`，C 为活动注册 ID 集合候选 `d524c7a9e363f62ce7b3ad44b28b7bafdae841d5`（候选 `dispatcher.py` SHA-256 `bdc37c759db0e41529b56342e80e700e1620673a80afc47156ec0d057a5eb12b`）。在同一 macOS 27.3 arm64、CPython 3.11.17 环境，六个新进程按 **B/C、C/B、B/C** 顺序串行，每轮 40 次预热、**240/240** 次有效计时投递、280 条审计、零错误，六轮保护断言均通过。各轮第 238 项原始延迟的两臂中位数为 **30,750 → 16,750 ns**；先按协议把每个样本向下取整再取第 238 项，门槛比较的两臂中位数为 **30 → 16 µs**，下降 **46.67%**。整进程峰值 RSS 中位数为 **26,705,920 → 26,689,536 字节**，满足既有上限。沿用同一 Mac 的默认 CPU 分配，未固定 CPU 亲和性，也未采集后台负载轨迹。
- [DEV-REFACTOR-01](docs/evidence/engineering-evolution/i0-development.json) 在 Darwin（macOS 27.3 arm64、CPython 3.11.17）验证 [Kit #125 合入版本](https://github.com/YoloJoel/agent-repo-kit/commit/ebde69bb62b32063569fa1db2af1b74b8e4832b0) 的 `examples/config-relay` 最终夹具（子树 `aaef1a3a5a95d82ddfededfc5e06cd89f3559485`），**R01–R05 通过 5/5，零跳过、零失败、零错误，退出 0**。该回执只覆盖这一最终夹具。
- **DEV-REFACTOR-01 Darwin 两项 Change 生命周期。** 在原生 macOS 27.3 arm64、Python 3.11.17、OpenSpec 2.0.0 下，使用 [Kit #126 的原样运行器](https://github.com/YoloJoel/agent-repo-kit/blob/4d061e996ae5cec3c78342aed2e6b355c2bbd150/tools/qualify_refactor_continuity.py)，从固定修订 `32a2f791dde9a315d22b5f3d2e982a76307b480e` 的公开原始源码重建夹具。`extract-relay-state` 和 `batch-ingress` 均完成原生 OpenSpec 归档，在干净的后继工作树中核验继承的下游观察。运行器和[原样复算器](tools/fixtures/i3-continuity/recompute.py)均退出 0。169 条具名验证为 **95 PASS、42 FAIL、32 PENDING**，失败和待定均为预期对照。八个冻结用例符合预期，21 次测量中 **19 次通过、2 次为预设失败对照**。本轮与前述 Darwin 最终夹具 5/5、历史 Linux 演练分别计数。原始回执 SHA-256 为 `47ef056ebca1ea3afb4e28a1a95e7e0eb63540e8064793aae4c878b7f42ae6a2`。回执保留两份归档文件和 Git 身份，未保存临时仓完整 Git 对象库。真实外部对等方、生产验证及正式 I4/I5 均为 `NOT_RUN`，发布资格保持 `FAIL_DO_NOT_PROMOTE`。

**I5 公开夹具的 Mac 核验与 Linux 组件补证。** 原生 Mac 只读核对显示 A 无 Skill，B 唯一的 `.agents/skills/kit-public-demo/SKILL.md` 为 126 字节，SHA-256 `9654501fa9eb7ac8bc0b47c283a41d39c6910eadde7d4859c6b5b54c0684235e`；两臂的 `AGENTS.md` 字节一致。随后以该 B 文件原字节在 Linux x86_64 运行固定 Codex `3abf31016e5dce07567454292571151829135df0`（`0.172.0-alpha.2`）的[发现组件](https://github.com/openai/codex/blob/3abf31016e5dce07567454292571151829135df0/codex-rs/ext/skills/src/loader/discovery.rs)和[元数据解析组件](https://github.com/openai/codex/blob/3abf31016e5dce07567454292571151829135df0/codex-rs/skills/src/parser.rs)。显式给定项目 Skill 根，发现恰好一个文件并核对其摘要，再将相同字节通过 stdin 交给解析器，接受名称 `kit-public-demo`，两步退出 0。原 Linux 四例独立夹具对照中，无 Skill 和改名为 `SKILL.txt` 均未发现 Skill，合法正例解析通过，缺少有效 `description` 的对照解析退出 2。精确 B 补充只复跑 B。Mac 原生双臂的 App Server 发现与调用方可见注册、原生 `skills.read` 和模型回合仍待实证。

**I5 原生双臂 App Server 启动前裁定。** 独立复核确认 Codex `0.174.0` 与 `0.172.0-alpha.2` 的四份适用 schema 字节一致：`v1/InitializeParams.json`、`v1/InitializeResponse.json`、`v2/SkillsListParams.json` 和 `v2/SkillsListResponse.json`。当前托管 Mac 上尚未建立经核验的启动前边界，本次直接原生双臂 App Server 未启动，目标行计数、stdin EOF 和子进程退出均未观测。该次预检的网络请求和模型请求均为零。既有 Mac 原生证据只覆盖其单臂操作；上段精确 B 文件的发现与解析发生在 Linux 组件入口。

原生 I5 预检入口仍为 `PENDING/2`。正式 I4/I5 仍为 `NOT_RUN`，发布资格仍为 `FAIL_DO_NOT_PROMOTE`。

**I4/I5 原生 Mac 公开模拟验收。** 基于 Kit #131 `b342141bffb9087331c925f8b0ffd4cb78f5f590`，在 macOS 27.3 arm64、Python 3.11.17 上实跑并独立复算，两项均为 `SIM_PASS`。I4 仅计共享起始树 `b490efaa3187a601156b5f02752d2277891309dc` 的第三轮。两臂实际 `ark.py check --base` 的业务检查均通过，慢版 `FAIL/1`、候选 `PASS/0`、错分母 `PENDING/2`。跨进程正常交接通过，错 epoch 为 `FAIL`，仅有上游绿灯或对臂收据均为 `PENDING`。四份账本共 18 次准入、18 次入口和 18 份独立进程读回的产物，原样对账均为 `CONSISTENT/0`。错臂和错任务账本各自可对账，归属检查均拒绝。I5 的提示处理、工具注册和调用由脚本模拟。两臂收到相同首条提示并完整关闭，A 有 0 个目标、0 次读取，B 的处理器实际打开本臂文件，独立进程从回包复核 126 字节。固定检查器对 B 原件退出 `0`，错臂和等长篡改均退出 `1`。缺关闭或缺载荷均为 `SIM_INCOMPLETE`，原启动器为 `PENDING/2`。两目录提供逻辑路径约束。I4 和 I5 证据包 SHA-256 分别为 `d8d2288547b5ced822ab23995e7bfd80be4fdc065422a60f21160a17c95d3c56` 和 `c5ff5527d870b07ae2cfd725c733d1de7fb013e711cd0ce739de5a6df6ecbd06`。生产 Codex 调度、模型调用、原生 Skill 调用及正式 I4/I5 均为 `NOT_RUN`，发布判定保持 `FAIL_DO_NOT_PROMOTE`。

**Mac 正式验收单一入口候选。** 基于 #132 增加 [Mac 入口](tools/macos_acceptance.py) 和[操作说明](docs/iterations/i4-i5-cloud-preflight.md#5-mac-单一入口候选)，固定评估产品 rc.14 的提交、树和分发指纹。计划只接受受控摘要引用；阻断回执绑定脚本与产品、原计划字节和原目录，复核不启动或重放任何臂。R2 从实际保存的回执字节计算摘要，交独立操作者留存。无外部摘要时仅核验结构，不采用回执自述的宿主；父路径解析失败也返回脱敏的结构化阻断。当前缺 I4 独立保管、真实派发与整臂停止，以及 I5 可信原生启动与原始 trace 复核，任何计划内容均不能启用模型。受限 Mac 工具的只读实跑和可写工作区的回执、错目标、串臂、重放、缺件负控分别留存复审，不将公开夹具计作正式结果。正式 I4/I5 为 `NOT_RUN`，发布判定仍为 `FAIL_DO_NOT_PROMOTE`。

**I5 受管 stdio 观测候选。** 在 #134 之后补上 [Darwin 观测接口](tools/i5_macos/darwin_stdio.py)，复用现行计划和本臂输入门禁。对受管端仍持有的直接子进程，在固定文件校验前后核对本臂身份、创建时间、可执行路径和两对互为 peer 的管道。R2 保留这些观测并省略计划归属。命令行只提供当前进程自己的管道能力检查，不接收任意 PID、描述符或启动命令。它不接通现有一键入口的启动门禁。后续仍需获准的独立实验身份、私有可写路径和可现场复核的生效路径及出站隔离；进程映像绑定、原始 trace 和正式结果继续单列。正式 I4/I5 为 `NOT_RUN`，发布判定为 `FAIL_DO_NOT_PROMOTE`。

**Claude Marketplace rc.14 评估入口（2026-12-21）。** 维护者授权将 Marketplace pin 从 `0.4.0-rc.13@ed21df0` 切到评估标签 `v0.4.0-rc.14` 对应的 `05003cfe3602174f5a54d246222e222396d4fbea`，供 Windows 本地更新与手动验证。仅变更分发索引、安装校验取值和说明，不改标签、Release、运行内核或业务仓。云端 Linux（Python 3.12.16）核对清单、内核摘要，实跑初始化及 `rc.13` → `rc.14` 升级；本地校验脚本接受正确 pin、拒绝错误版本和提交，未运行 GitHub Actions。Windows Claude Code 实机及正式 I4/I5 保持 `NOT_RUN`，生产资格仍为 `FAIL_DO_NOT_PROMOTE`。
