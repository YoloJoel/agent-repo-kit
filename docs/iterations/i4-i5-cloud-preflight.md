# I4 / I5 云端验收公开预检

面向已有授权环境的宿主操作者和独立评估者。公开预检可在 Kit 检出中离线运行，使用 Python 3.11+ 标准库。它重放公开夹具、检查回执分类和数据归属，给出需要人工复核的项目。正式启动仍需各自的环境授权和评估协议。[I4/I5 退出条件](engineering-evolution.md) · [评估协议](../evaluation.md) · [公开开发输入](i0-evaluation-baseline.md)

## 1. 离线执行

从 Kit 仓根运行下面整段。用 `git rev-parse HEAD` 保留每次实跑所用的 Kit 版本。命令只执行已提交的本地公开夹具和单测，无需模型、真实 trace、凭据或密封材料。

```sh
set -eu
export PYTHONDONTWRITEBYTECODE=1
git rev-parse HEAD
PYTHONPATH=src python3 -m unittest discover -s tests -p test_cloud_preflight.py -v
PYTHONPATH=src python3 -m unittest discover -s tests -p test_i5_native_read.py -v
PYTHONPATH=examples/task-dispatcher python3 -m unittest discover -s examples/task-dispatcher/tests -v
PYTHONPATH=examples/config-relay python3 -m unittest discover -s examples/config-relay/tests -v
PYTHONPATH=src:tests python3 -m unittest -v test_consumer_continuity
printf '%s\n' '{}' | python3 tools/fixtures/cloud_preflight.py
```

保存命令、退出码及输出。I5 的冻结向量由现有测试核对 SHA-256 并逐一调用 #90 检查器，预期一份匹配、十五份拒绝。I4 的 dispatcher、relay 及 Kit 继承义务对照只核对公开行为和接续。真实宿主等价性、预算停机、I4 未见任务和 I5 首轮实证各自记账，缺证一律标为 `NOT_RUN`。[冻结向量](../../tests/fixtures/i5-public-skill-read-vectors-2ede02b.json)

## 2. 分类脱敏回执

只把枚举标签和布尔检查项交给下面的命令。示例故意混合公开 I4 模拟与 #90 适用的 I5 导出，输出两路 `NOT_RUN`。候选真实回执由各自负责方保留，输入这里的标签和布尔值只记录待复核的声明。

```sh
python3 tools/fixtures/cloud_preflight.py <<'JSON'
{
  "i4": {"source": "simulation", "owner": "public_fixture"},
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

- `NOT_RUN` 表示缺证，或回执来源只支持公开模拟、离线结构检查或摘要导航。
- `BLOCKED` 表示来源与归属标签冲突，或须复核的回执有明确未满足项。输出仍逐项列出缺证。
- `READY_FOR_REVIEW` 表示可复核路线的标签和检查项填写完整。独立复核者仍需核对授权、角色、原件及绑定。

退出 0 表示已分类。读取 `receipts` 下各路线的 `preflight`，据此安排复核。格式错误或含多余字段的输入退出 2，工具不会回显输入。输出中的 `formal` 始终保留本次公开预检的 `NOT_RUN`，`host_provenance_verified` 始终为 `false`。[分类入口](../../tools/fixtures/cloud_preflight.py)

## 3. I5 宿主交接

原生取证使用原版 Codex `rust-v0.172.0-alpha.2`，Git 提交 `3abf31016e5dce07567454292571151829135df0`。以下步骤仅供已获真实执行和留存授权的宿主操作者使用，独立复核者逐项查验回执。原始 Rollout Trace 留在授权环境内，可能包含提示、模型响应、工具输出和路径。[固定版 Rollout Trace 文档](https://github.com/openai/codex/blob/3abf31016e5dce07567454292571151829135df0/codex-rs/rollout-trace/README.md)

### A/B 隔离与取证

- [ ] 冻结实测二进制及 SHA-256、Kit 提交、A/B 公开快照和唯一一条普通自然语言提示的原文及摘要。提示不写 Skill 名称或读文件指令。为 A（未装）和 B（先安装后提示）各建全新的运行根，应用各自独立的会话和记录目录，只挂载本臂快照。
- [ ] 在启动会话前，由独立复核者使用与各臂运行进程相同的权限和挂载视角记录可见挂载及 Skill 注册源。为 A 留下目标 Skill 未安装且未被注册的证据，并实测 B 的快照、安装根和可能暴露它的共享路径在 A 内均不可达。即使 A 的 Git 树没有 B 的内容，同宿主可读取 B 仍会使对照失效。为 B 留下实际安装入口、安装根、注册结果和主 `SKILL.md` 的 SHA-256 与长度。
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

### 隔离与等价性

- [ ] 由独立评估端持有评估卷、材料和原始账本。采用同宿主方案前，核对作者和管理员均无法读取评估卷，也无法通过挂载、备份、快照或管理权限取得其中数据。若有访问权限或无法证明隔离，必须采用评估端和作者端分离的两端方案；评估卷由独立评估端持有和管理。
- [ ] 在宽裕预算下用同一公开输入对照基准入口和拟用评估入口。冻结并比较实际模型输入、模型版本与推理配置、工具暴露及权限、并发行为、WebSocket（WS）续接和可观察结果。留存两边的报文、执行账本和结果。再跑紧边界，只有预先冻结的拒绝或停止可以造成差异，其余行为仍按宽裕配置核对。对照不完整或有未批准差异时停止。
- [ ] 更换 harness、供应商或模型，或减少工具、改为串行时，先停并由 Joel 批准限定后的声明，再按新范围重跑等价性和边界对照。新增费用或任何真实模型调用另获授权。公开模拟只用于演练观测与分类，不作为实机等价性、停机或预算回执。

### 预算与停机

- [ ] 对每一次物理 HTTP 或 WS 发送，在实际发报前按当时余额原子预留。发送口径包括原请求、回退、重试和续接。按冻结协议核算应计输入和拟授权输出，余额扣除已核销用量及未结清预留。核对**实际发出**的顶层报文及上限字段，并记录发送序号、余额、预留和终态核销。剩余 15 必须最多授权 15；发送方无法表示该上限就拒绝发出。终态未知时保留预留，暂停任何新的物理发送，包括重试、回退或续接，直到独立端核实终态和用量。仅有配置项、逻辑请求序号或事后 token 报表时缺证。
- [ ] 在工具产生副作用前原子扣取名额。让至少两个调用竞争最后一个名额，验证最多一个进入处理器。核对直接、无 hook 和嵌套路径以及并发分发的实测请求数、放行数、处理器进入数、拒绝数和副作用回执，证明被拒调用无副作用。路径覆盖或实测计数缺证时停止。
- [ ] 由独立宿主控制单调时钟和截止点，记录排队、处理器尝试进入、实际进入、终止和副作用时间。让截止前入队的一项越过截止才被调度，核对截止后未进入处理器、未发生副作用。由独立宿主终止在途任务及其子进程或执行单元，核对实际停止与截止后的活动回执。单靠 worker、插件或模型声称停机不足以判定。
- [ ] 对三类预算分别保留额度内、恰好用尽、再试一次的实测结果。独立复核者用物理发送件、实际计数和副作用回执重算放行与拒绝，逐项确认。缺实机证据时保留 `NOT_RUN`，公开模拟只留作对照。

| `checks` 项 | 独立评估者保管的退出证据 |
| --- | --- |
| `authorization`、`independent_roles` | 负责人批准范围、独立评估者与作者隔离、启动授权。 |
| `frozen_inputs_and_budgets` | 两类未见任务的受控引用，冻结快照、判据、负控、允许输入、相同口径的模型和预算。未授权阶段只用公开 fixture。 |
| `wall_clock_stop` | 越过截止的队列负控、处理器进入与副作用回执，以及独立宿主终止的实测记录。 |
| `tool_pre_dispatch_stop` | 最后一名额并发对照、无 hook 与嵌套路实测、放行及被拒调用的执行计数和副作用回执。 |
| `token_pre_dispatch_stop` | 每个物理发送的余额、预留、顶层报文与终态核销，含回退、重试、续接、余额 15 和未知终态的停发记录。 |
| `equivalence_and_boundary_controls` | 宽裕等价性对照、三类紧边界实测和已冻结的拒绝记录。范围差异须有对应的新授权。 |
| `ledger_complete` | 可重算的单调时间、实际发送与执行计数、放行/拒绝、停止原因、原始报文及副作用回执引用。 |
| `sealed_data_stays_with_evaluator` | 同宿主隔离核验或独立两端证据。题目、真值、评分器、密封材料和原始账本由授权评估端保管；公开 Kit 交接只记录获准披露的状态或受控引用。 |

独立评估的实际入口由授权方选定。Kit 中这个脚本只读脱敏标签与布尔项，公开预检通过后仍需真实启动授权、等价性和边界证据及独立裁定。正式 I4、完整 I5 和发布资格各按原门槛结论登记。
