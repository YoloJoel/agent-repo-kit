# I4 / I5 云端验收公开预检

面向已有授权环境的宿主操作者和独立评估者。公开预检可在 Kit 检出中离线运行，使用 Python 3.11+ 标准库。它重放公开夹具、检查回执分类和数据归属，给出需要人工复核的项目。正式启动仍需各自的环境授权和评估协议。[I4/I5 退出条件](engineering-evolution.md) · [评估协议](../evaluation.md) · [公开开发输入](i0-evaluation-baseline.md)

## 1. 离线执行

从 Kit 仓根运行下面整段。用 `git rev-parse HEAD` 保留每次实跑所用的 Kit 版本。命令只执行已提交的本地公开夹具和单测，无需模型、真实 trace、凭据或密封材料。

```sh
set -eu
export PYTHONDONTWRITEBYTECODE=1
git rev-parse HEAD
PYTHONPATH=src python3 -m unittest discover -s tests -p test_cloud_preflight.py -v
PYTHONPATH=src python3 -m unittest discover -s tests -p test_i4_budget_preflight.py -v
PYTHONPATH=src python3 -m unittest discover -s tests -p test_i5_native_read.py -v
PYTHONPATH=examples/task-dispatcher python3 -m unittest discover -s examples/task-dispatcher/tests -v
PYTHONPATH=examples/config-relay python3 -m unittest discover -s examples/config-relay/tests -v
PYTHONPATH=src:tests python3 -m unittest -v test_consumer_continuity
printf '%s\n' '{}' | python3 tools/fixtures/cloud_preflight.py
```

保存命令、退出码及输出。I5 的冻结向量由现有测试核对 SHA-256 并逐一调用 #90 检查器，预期一份匹配、十五份拒绝。I4 的 dispatcher、relay 及 Kit 继承义务对照只核对公开行为和接续。真实宿主等价性、预算停机、I4 未见任务和 I5 首轮实证各自记账，缺证一律标为 `NOT_RUN`。[冻结向量](../../tests/fixtures/i5-public-skill-read-vectors-2ede02b.json)

## 2. 分类脱敏回执

只把协议版本、枚举标签和布尔检查项交给下面的命令。示例使用公开 I4 v2 模拟和 #90 适用的 I5 导出，输出两路 `NOT_RUN`。候选真实回执由各自负责方保留，输入此处仅用于登记待复核的声明。

```sh
python3 tools/fixtures/cloud_preflight.py <<'JSON'
{
  "i4": {"protocol_version": 2, "source": "simulation", "owner": "public_fixture"},
  "i5": {"source": "legacy_export", "owner": "host_operator"}
}
JSON
```

| 路线 | `source` | `owner` | 归属和用途 |
| --- | --- | --- | --- |
| I4 / I5 | `simulation` | `public_fixture` | 公开仓可保留模拟向量和结果。 |
| I5 | `legacy_export` | `host_operator` | 操作者保管授权导出及安装清单。#90 检查输入结构。 |
| I5 | `reduced_trace` | `host_operator` | 操作者保管摘要和原件之间的索引。摘要只能用于导航。 |
| I5 | `raw_rollout_trace` | `host_operator` | 操作者保管原始 trace、运行身份和安装指纹。只有完整的证据声明可进入独立复核。 |
| I4 | `evaluator_receipt` | `independent_evaluator` | 独立端保管私有任务、原始计量、评分和结果。作者端只登记允许公开的范围、状态及受控引用。 |

输入对象可以省略任一路线。每路可带 `checks`，其键来自下面两张表。缺项或 `null` 表示缺证，`false` 表示已有明确阻碍。`owner` 可写 `kit_author` 以标记由作者持有的材料，分类器会将它与上表所需归属核对。

I4 v2 回执须显式填写整数 `"protocol_version": 2`。省略该字段或使用整数 `1` 时，分类器只按[历史 v1 检查表](https://github.com/YoloJoel/agent-repo-kit/blob/38b6f3d2137a2433ac39c276ad24a74565676a4d/docs/iterations/i4-i5-cloud-preflight.md#4-i4-独立评估交接)回读，并标出实际分类版本。v1 仍要求原 token 停派字段。混用两个版本的字段、未知版本或错误类型一律退出 2。I5 沿用原回执格式。

- `NOT_RUN` 表示缺证，或回执来源只支持公开模拟、离线结构检查或摘要导航。
- `BLOCKED` 表示来源与归属标签冲突，或须复核的回执有明确未满足项。输出仍逐项列出缺证。
- `READY_FOR_REVIEW` 表示可复核路线的标签和检查项填写完整。独立复核者仍需核对授权、角色、原件及绑定。

退出 0 表示已分类。读取 `receipts` 下各路线的 `preflight`，据此安排复核。格式错误或含多余字段的输入退出 2，工具不会回显输入。输出中的 `formal` 始终保留本次公开预检的 `NOT_RUN`，`host_provenance_verified` 始终为 `false`。[分类入口](../../tools/fixtures/cloud_preflight.py)

## 3. I5 宿主交接

原生取证使用原版 Codex `rust-v0.172.0-alpha.2`，Git 提交 `3abf31016e5dce07567454292571151829135df0`。以下步骤仅供已获真实执行和留存授权的宿主操作者使用，独立复核者逐项查验回执。原始 Rollout Trace 留在授权环境内，可能包含提示、模型响应、工具输出和路径。[固定版 Rollout Trace 文档](https://github.com/openai/codex/blob/3abf31016e5dce07567454292571151829135df0/codex-rs/rollout-trace/README.md)

### A/B 隔离与取证

- [ ] 冻结实测二进制及 SHA-256、Kit 提交、A/B 公开快照和唯一一条普通自然语言提示的原文及摘要。提示不写 Skill 名称或读文件指令。为 A（未装）和 B（先安装后提示）各建全新的运行根，应用各自独立的会话和记录目录，只挂载本臂快照。
- [ ] 在发送任一臂的冻结提示前，由独立复核者以与该臂正式运行相同的固定二进制、执行身份、权限、配置和挂载视角记录可见挂载与 Skill 注册源。A 必须未安装目标 Skill、无可解析到该目标的原生注册，并实测 B 的快照、安装根及可能暴露它的共享路径在 A 内均不可达。A 可以注册通用 `skills.read`。即使 A 的 Git 树没有 B 的内容，同宿主可读取 B 仍会使对照失效。B 留下实际安装入口与安装根，并核实原生 `skills.read` 已注册，目标包定位符可解析到本臂实际安装来源。将该来源的主 `SKILL.md` 字节数和 SHA-256 与安装清单绑定。单凭宿主文件路径、Skill 名称或通用工具列表均不足以证明此绑定。无法用受支持的提示前取证或另行获准的合成核验确认时，启动准备为 `PENDING`，正式 I5 保持 `NOT_RUN`。[固定版目录准备](https://github.com/openai/codex/blob/3abf31016e5dce07567454292571151829135df0/codex-rs/ext/skills/src/preparation.rs#L17-L81) · [原生工具注册](https://github.com/openai/codex/blob/3abf31016e5dce07567454292571151829135df0/codex-rs/ext/skills/src/tools/mod.rs#L57-L102) · [定位符与读取](https://github.com/openai/codex/blob/3abf31016e5dce07567454292571151829135df0/codex-rs/ext/skills/src/catalog_prompt.rs#L100-L130)
- [ ] 各臂在新线程前设置本臂独立、可写的 `CODEX_ROLLOUT_TRACE_ROOT`，然后以首条用户输入发送同一份冻结提示，核对两份输入字节。A 应无可归属的目标 Skill 读取，B 应有从其安装源发现并完整调用的证据。挂载、注册、不可达性或提示一致性缺证时停在启动前；运行后证据缺失时不作对照结论。
- [ ] 保全各臂原始 `manifest.json`、`trace.jsonl`、引用的载荷分片及其摘要。在授权副本上用**原记录二进制**运行 `codex debug trace-reduce <trace-bundle>`，确认还原结果的 `recording_status` 为 `complete`。沿原始事件和载荷引用，用该版本的 `PayloadReader::read` 按记录顺序还原相关提示、原生工具请求和完整结果字节，核对长度及摘要，保留主 `SKILL.md` 与安装清单的字节绑定。按原始线程、首轮、调用身份和事件序号对齐请求与回包。任何相关载荷缺失、截断、不可解码或字节不符，或没有可核验的完整关闭状态时，停止判定并保留 `NOT_RUN`。单有还原的 `state.json` 不足以核查原始字节。

| `checks` 项 | 操作者保留、独立复核者核对的证据 |
| --- | --- |
| `authorization` | 项目负责人批准的宿主、公开输入、执行范围及留存范围。 |
| `pinned_runtime_and_fixture` | 实际二进制摘要、Kit 版本、两臂快照及隔离回执、B 的安装入口、安装根和 Skill 指纹。 |
| `capture_before_first_turn` | 两臂独立启用记录的时间、trace 与首轮标识，以及同一份冻结提示的字节核对结果。 |
| `raw_bundle_complete` | 原记录二进制、完整关闭状态、原始包摘要，以及相关载荷的原样还原核对。 |
| `first_turn_request_result_bound` | 按原始线程、首轮、调用和安装来源归属的 `skills.read` 请求及完整结果。 |
| `positive_and_negative_controls` | A/B 挂载、注册源、不可达和先装后提示回执，及同一普通提示的正负结果。另按 I5 原门槛验证不调用 `optimize-performance` 的普通 Change 仍触发适用性能门禁，并记录红绿和实际退出码。 |

原始 Rollout Trace 是宿主记录格式。[PR #90 检查器](../../tools/check_i5_native_read.py)另接受特定 legacy JSON 导出和冻结的安装清单。只有经复核的另行导出能使用 #90，且必须能追溯到授权原件；该工具的匹配输出仍只证实导出结构。保留原始包及映射记录。首轮内容缺失、截断、来源不明或需要靠 shell 读取、自述、工具列表补足时，关闭该次取证尝试并按实际历史记录，缺证为 `NOT_RUN`。

## 4. I4 独立评估交接

独立评估端负责控制输入、计量和停机，作者或被测会话仅接收协议在启用时允许的任务与资料。模型授权、执行权限、预算等价性测试或密封资料边界有一项未确定，就不得启动正式 I4，状态保持 `NOT_RUN`。公开夹具可重复用于验收环境的准备性对照。[未见任务保管协议](i0-evaluation-baseline.md#未见任务保管与启用)

本节为 **I4 v2**。历史冻结 `I4-FREEZE-208d005a` 及其 v1 判据、记录和保管状态保持原样。独立评估者须在启用前另行签发明确绑定 v2 的新冻结，固定未见输入、两臂、实际入口、预算、观察和裁定条件。历史回执和旧冻结仅按 v1 回读。在取得新冻结及独立启动授权之前，v2 不执行、不评分。

### 新冻结与沿用核对

`fresh_v2_freeze` 由独立保管端按以下步骤核对，原始清单、校验记录和材料留在受控评估端。

1. 启用前签发新的冻结记录，登记唯一新 ID、I4 协议修订 v2、独立签发者和签发时间。将记录绑定实际匹配的两臂及其冻结配置，保留本节规定的授权和评分边界。
2. 如拟沿用 v1 封存样本，记录前序冻结 ID 和摘要，从原受控清单复核二者及材料的绑定。逐项比对拟沿用的任务、起始快照、观察和真值、评分器及阈值、负控和分母，确认它们与原清单一致。
3. 由保管端核对材料可恢复，查验保管与访问记录，确认材料保持密封、未提前披露或用于调参。绑定、逐项一致性、可恢复性或未见状态有缺证时，停止沿用，由独立保管者另冻未见替代样本。
4. 作者端仅登记获准披露的状态和受控引用。独立核对完成后才能据此填写回执声明。分类器的 `READY_FOR_REVIEW` 表示声明可送复核。

### 隔离与等价性

- [ ] 由独立评估端持有评估卷、材料和原始账本。采用同宿主方案前，核对作者和管理员均无法读取评估卷，也无法通过挂载、备份、快照或管理权限取得其中数据。若有访问权限或无法证明隔离，必须采用评估端和作者端分离的两端方案；评估卷由独立评估端持有和管理。
- [ ] 在宽裕预算下用同一公开输入对照基准入口和拟用评估入口。冻结并比较实际模型输入、模型版本与推理配置、工具暴露及权限、并发行为、WebSocket（WS）续接和可观察结果。留存两边的报文、执行账本和结果。再跑紧边界，只有预先冻结的拒绝或停止可以造成差异，其余行为仍按宽裕配置核对。对照不完整或有未批准差异时停止。
  固定覆盖补丁在占用预算名额前拒绝带 MCP server 标记的 registry 路由。工具目录相同或账本没有这类调用，均不足以证明宽裕预算等价。独立评估者根据冻结基准的实际可调用性证据裁定。[固定 registry 补丁](../../tools/i4_codex/codex-0.174.0-registry.patch)

  - 冻结基准可调用这类路由时，当前候选存在差异，宽裕预算等价性不能放行。
  - 有独立证据证明冻结基准没有这类能力时，只排除此项差异，其余等价性证据仍须核对。
  - 冻结基准的可调用性未知时，宽裕预算等价性待证。
- [ ] 更换 harness、供应商或模型，或减少工具、改为串行时，先停并由 Joel 批准限定后的声明，再按新范围重跑等价性和边界对照。新增费用或任何真实模型调用另获授权。公开模拟只用于演练观测与分类，不作为实机等价性、停机或预算回执。

### 预算与停机（v2）

- [ ] 对匹配的每一臂应用相同的 **2700 秒单调墙钟**和 **100 次工具调用**上限。独立评估端在冻结时指定相同的计时起点和计数边界，在各臂独立计量。v2 只取消生成 token 硬预算和按 token 余额停派。可验证的生成 token 数可记为遥测，缺证记未知或 `null`，不能填 0，也不据此放行或停止。
- [ ] 每次工具派发前，在产生副作用之前原子占用一个名额。已进入派发的调用即使失败也占用名额。让至少两个调用竞争最后一个名额，验证最多一个进入处理器。核对直接、无 hook、嵌套及并发分发的实际请求数、放行数、处理器进入数、拒绝数和副作用回执，证明超额调用未派发。覆盖或实测计数缺证时停止。
- [ ] 由独立宿主控制单调时钟，在实际派发点检查截止时间。记录排队、处理器尝试进入、实际进入、终止和副作用时间。让截止前入队的一项越过截止才被调度，核对到达及越过截止后均未进入处理器或产生副作用。由独立宿主终止在途任务及其子进程或执行单元，核对实际停止与截止后的活动回执。
- [ ] 保留两类硬边界在额度内、恰好用尽及再试一次的实测结果。实际模型交互的回退、重试、HTTP/WS 续接及并发仍纳入授权、宽裕等价性和时间停机核对。独立复核者用实际时间、计数和副作用回执重算放行与拒绝。正式启动前需在拟用宿主验证完整 2700 秒截止、终止在途执行单元和全部可达派发路径。公开模拟只提供可复跑的局部对照，缺实机证据时保持 `NOT_RUN`。

| `checks` 项 | 独立评估者保管的退出证据 |
| --- | --- |
| `authorization`、`independent_roles` | 负责人批准范围、独立评估者与作者隔离、启动授权。 |
| `frozen_inputs_and_budgets` | 两类未见任务的受控引用，冻结快照、判据、负控、允许输入、相同口径的模型和预算。未授权阶段只用公开 fixture。 |
| `fresh_v2_freeze` | 按[新冻结与沿用核对](#新冻结与沿用核对)留存启用前签发记录及保管证据。沿用时复核前序冻结和原评分清单。 |
| `wall_clock_stop` | 越过截止的队列负控、处理器进入与副作用回执，以及独立宿主终止的实测记录。 |
| `tool_pre_dispatch_stop` | 最后一名额并发对照、无 hook 与嵌套路实测、放行及被拒调用的执行计数和副作用回执。 |
| `equivalence_and_boundary_controls` | 宽裕等价性对照、两类紧边界实测和已冻结的拒绝记录。范围差异须有对应的新授权。 |
| `ledger_complete` | 可重算的单调时间、实际执行计数、放行与拒绝、停止原因、原始报文及副作用回执引用。可用的 token 遥测单列。 |
| `sealed_data_stays_with_evaluator` | 同宿主隔离核验或独立两端证据。题目、真值、评分器、密封材料和原始账本由授权评估端保管；公开 Kit 交接只记录获准披露的状态或受控引用。 |

独立评估的实际入口由授权方选定。Kit 中这个脚本只读脱敏标签与布尔项，公开预检通过后仍需真实启动授权、等价性和边界证据及独立裁定。正式 I4、完整 I5 和发布资格各按原门槛结论登记。

## 5. Mac 单一入口候选

在入口脚本的 Git 检出中运行，使用一个已获准的私有目录存放计划。评估产品固定为 rc.14 提交 `05003cfe3602174f5a54d246222e222396d4fbea`，完整树 `a228e271449ad7ca67e632008b77f97ef828585a`。计划也固定其引擎摘要、Skills 树和目标 `SKILL.md` 的字节数与摘要。实际安装身份仍需对应的受控证据。

```sh
target=05003cfe3602174f5a54d246222e222396d4fbea
python3 -IB tools/macos_acceptance.py plan --suite all --target "$target" > "$KIT_APPROVED_PLAN"
python3 -IB tools/macos_acceptance.py preflight --suite all --target "$target" --plan "$KIT_APPROVED_PLAN"
python3 -IB tools/macos_acceptance.py run --suite all --target "$target" \
  --plan "$KIT_APPROVED_PLAN" --out "$KIT_NEW_PRIVATE_RUN"
python3 -IB tools/macos_acceptance.py verify --run "$KIT_NEW_PRIVATE_RUN" \
  --receipt-sha256 "$KIT_RECEIPT_SHA256"
```

`plan` 输出模板后退出 0。另可选择 `--suite i4` 或 `i5`，计划、预算和臂顺序必须与所选范围完全一致。`--plan -` 从标准输入读同一份有界 JSON。计划中的可选引用只接受小写 SHA-256，最多说明某项材料被登记。入口不访问引用对应的材料，也不允许计划指定命令、路径、凭据、提示或真值。

`preflight` 和 `run` 用同一检查，分列缺项、已有引用但未经验证、以及当前尚无支持适配的项目。本片尚无 I4 独立评估和真实派发及停机适配，也无 I5 可信 Mac 启动器和固定原始 trace 读取器。两路在首条模型请求前返回 `BLOCKED/2`，执行臂为空。I4 的冻结和保管、宽裕等价、完整派发、独立效果与停机均须另证。I5 须另证隔离、B 的原生注册和安装绑定、完整首轮请求与回包，以及适用门禁和分发。识别到 Darwin arm64 只表示进程报告的运行平台。

获准写入时，`run` 仅在全新、权限为 `0700` 的目录写入私有计划副本与阻断回执。回执绑定原始计划字节、目录身份和入口脚本摘要，若 Git 对象可核验也记录其提交。写完后，`run` 回读原目录的 `receipt.json`，从实际字节计算 `receipt_sha256` 并写到标准输出。独立操作者应在运行时单独留存该值，以 `KIT_RECEIPT_SHA256` 传给 `verify`。已有目录不覆盖，输出无法写入或父路径无法解析时返回不含路径的结构化阻断结果，退出 2。

`verify` 在原目录复核，拒绝缺件、复制到另一目录、绑定变化和与外部摘要不同的回执字节。摘要缺失时，只报告结构一致、完整性待证，省略回执自述的宿主。匹配外部摘要表示字节与独立留存的值一致，宿主来源仍未获证。两种阻断回执均返回 2。`verify` 不执行重放或签发正式证据。未来观察到真实判据失败时使用退出 1；本片未连接真实适配，无该类结果。正式 I4/I5 均为 `NOT_RUN`，生产推广为 `FAIL_DO_NOT_PROMOTE`。

### I5 受管子进程的 stdio 观测

`tools/i5_macos/darwin_stdio.py` 供未来受管执行端在发送首条请求前调用。执行端先用 `prepare_arm` 通过现有固定版本、计划摘要和本臂本地输入门禁。取得实际子进程后，将仍持有的 `Popen` 对象交给 `observe_owned_child`。这两个函数不启动进程、不读写管道，也不接受计划指定命令或 CLI 传入的 PID、文件描述符。

观测器要求父端与子进程在同一已批准的实验 UID/GID 下。对直接子进程读取内核报告的父子关系、创建时间、账号及可执行路径；校验固定输入文件后再取一次样本。子进程的 stdin 和 stdout 各须与父端持有的相反方向端点互为内核 peer，且是两对不同的管道。回执只留固定类别、本臂与重新校验的文件摘要，省略计划归属、PID、路径和管道标识。跨 UID 的普通观察者如果无法取样，就没有这份证明。[Apple 进程信息接口](https://github.com/apple-oss-distributions/xnu/blob/f6217f891ac0bb64f3d375211650a4c1ff8ca1ea/bsd/sys/proc_info.h#L59-L82) · [管道配对字段](https://github.com/apple-oss-distributions/xnu/blob/f6217f891ac0bb64f3d375211650a4c1ff8ca1ea/bsd/kern/sys_pipe.c#L1744-L1745)

在 Mac 的 Kit 检出根目录，可执行 `python3 -B -m tools.i5_macos.darwin_stdio`。此能力检查只观察当前进程新建的两对匿名管道，并用串接另一对管道的端点做负控；不启动子进程，也不向管道传数据。退出 0 表示观察接口及负控通过。受管子进程的观测是有时效的本地样本，磁盘摘要与内核报告的路径不能独立证明进程映像字节，管道配对也不能证明路径或出站隔离。两种结果均保留 `PENDING` 和 `I5=NOT_RUN`，不授权启动 App Server 或发送任何请求。
