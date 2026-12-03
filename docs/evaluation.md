# 质量评测协议

当前实现、历史候选及验收范围见 [quality-status.md](quality-status.md)。以下记录协议与边界，不预填真实模型分数。性能优化与跨组件重构的公开开发输入、独立留出保管和工程任务计分见 [I0 基线与评估输入](iterations/i0-evaluation-baseline.md)。

[正式 I4 v2 操作协议](iterations/i4-i5-cloud-preflight.md#4-i4-独立评估交接)要求独立评估者在启用前签发新冻结。匹配的各臂分别使用 2700 秒单调墙钟和 100 次派发前计数的工具调用上限。生成 token 仅为可选遥测，缺证为未知，不参与停派或评分。历史 I4 v1 按原冻结维护。下表适用于既有成对质量试验清单和校验器。

运行 `python hack/ai/assets/quality_trial.py <manifest.json> --output <report.json>` 校验成对实测记录。
仓内开发也可直接运行 `src/agent_repo_kit/assets/quality_trial.py`。输入均相对 manifest 所在目录，
`inputs` 保存每个原始文件的 SHA256；判定不能仅提交汇总分数。

| manifest 字段 | 内容 |
| --- | --- |
| schema_version / source_revision | 1 / 冻结源码版本，另在 inputs 保存实际源码快照摘要与任务材料 |
| protocol / reference | 预先冻结的 JSON 协议与独立事实参照路径；协议保存相同 source_revision、dataset、release_gate |
| dataset | split 为 development 或 holdout；case_ids 是独立建立的完整分母 |
| inputs | 所有输入、Spec、预测、裁定、原始执行日志的文件路径→SHA256 |
| runs | 每个 method(manual/kit)、stage(initial/source-audit/recheck)、repeat 的原始记录 |
| runs.settings | model、model_version、host、tool_permissions、context_budget、generation_budget；同一对必须相同 |
| runs 的产物 | spec、execution_log、predictions、judgments 路径；review_mode 明确 same-agent-separate-pass 或 separate-context-attested |
| predictions | answers，每个 id 有 status 和 expected；无法推导时记录 ambiguous，而不是猜测 |
| judgments | predictions_sha256 和 rows；每个 id 的 result、reason、evidence、observed；result 为 entailed/contradicted/ambiguous/unasked/source-unknown |
| runs.cost | wall_seconds、input_tokens、output_tokens、manual_minutes、reminders、repair_rounds、false_blocks；缺失不能填 0 冒充测得 |
| release_gate | 预先确定 minimum_entailed_ratio 和 minimum_repeats；关键项零缺口；不能读完结果后改门槛 |

输出分开显示 accounting status、各阶段分母/结果/成本、每组成对差值和 product_quality。
开发集、补审成绩、缺初稿、混模型预算、缺分母或缺成本不能冒充初稿留出集资格。
评测器核对所提供记录的一致性；不能验证日志来源真实性、阅读上下文隔离或裁定者的语义判断。
产品发布还必须满足真实连续变更、关键反例及宿主/运行环境的验收，不能由该文件的 PASS 单独批准。

模块 M 的下一次对比应冻结相同 R1–R8 范围、同一人工 baseline 与 Kit 初稿，并由不看作者标签的
读者回答同一组独立问题。报告分别列事实错误、遗漏、不可推导、矛盾、外部待验和成本；
上述真实材料尚未在当前修复输入中提供，公开夹具不得替代这项结果。

评测同时看生成产物与后续修改结果，禁止把文件数、格式 PASS、测试 ID 数和审计次数当成语义分数。

| 评测层 | 输入和观察 | 输出 |
| --- | --- | --- |
| 确定性反例 | 缺行为、横切遗漏、定义代替使用、猜测晋升、反证未闭、同条件契约冲突、注释代替断言、降级、漂移 | 检查是否准确拒绝/待定，合法差异是否误报 |
| 原生执行 | C/C++、Java、Python 实际命令；同一断言对正确/故意错误/恢复实现运行 | 构建和行为测试分别记录，缺工具 NOT_RUN |
| 模型任务 | 新会话只获得原始仓库、用户任务、发布 Skill | 原始源码保留、行为清单、实际规格、审计问题、测试结果、可接续状态 |
| 真实项目 | 不同规模/技术栈、已有资产/无规范仓；有意义的后续修改 | 从源码独立评审、实施前/后证据、剩余缺口和生产依赖 |
| 运行器与发行 | 已安装包、两个 Skills、升级/幂等/人工冲突，宿主加载与 Hook 分开 | 版本/内核哈希一致性、实际支持等级 |

`tests/test_behavior_quality.py` 是确定性反例，不是泛化业务评测；
`python tools/qualify_behavior.py --output <隔离证据目录>` 实际运行原生正反探针，
不会安装依赖。Java 需要可用 javac/java；只有 JRE 时保持 NOT_RUN。
CI 为该探针提供 JDK，运行结果以实际记录为准，配置不等于通过。

`examples/config-relay` 是可复现的小型跨模块项目，包含配置生效、去重、容量、
配置通知、设备断开和 best-effort 消息路径。用来暴露方法问题，不能替代大仓。
新仓/已有仓的模型任务必须隔离目录，不能向执行者泄露预期答案/问题清单。
评估者从实际源码独立建立参照行为，再对比产物；不得只沿生成文档自检。

每次记录：工具版本/内核哈希、原始输入提交与工作区哈希、任务、运行环境、
真正使用的命令/筛选范围/日志、产物、审阅方式、问题和复验、未运行条件。
指标分列：发现行为数、已复核/未知行为、规范条款映射、真实断言关联、实际执行范围、
跨规格冲突、失效知识、修复后重复问题、后续修改回归效果。行为覆盖分母是已发现清单，
仍需外部独立评审发现清单本身是否遗漏。不得给出无依据的“全仓理解百分比”。

开放待验收：私有大规模 C/C++/Java 工程、真实 Redis/DB/设备/协议依赖、长期多次
演进与各宿主可信 Hook。工具不访问用户内部源码，本轮输入摘要不能代替这些执行证据。

`examples/control-hub` 提供有实际注册表、配置路径、消息字段、规则顺序、窗口和信号的 C 项目。
`python tools/qualify_source_facts.py --output <隔离证据目录>` 在 Linux 上实际构建并运行这些路径，
核对实际的容量拒绝边界，再改变规则行为并复跑同一批原测试。
原测试对错误规则仍通过，记录的是断言缺口。每条观察对应实际输出，执行日志与哈希保留。
探针依赖 Linux 上的 cc、make、python3，缺条件按真实 NOT_RUN 记录。

模型任务从原始项目和实际安装的 Skill 开始，生成者看不到探针预期和审阅结论。
相同源码、测试和任务分别使用发行前后的安装资源。审阅者独立从源码核对最终条款、
缺陷处置和断言映射，并记录两版各自的问题。样例审阅和原生探针结果按各自范围报告。


## Readback version replay and cross-module fact change

Run `python tools/replay_readback.py` in a checkout containing rc.13 and commit
`78173e7`. Compare stdout with [the recorded results](evidence/readback-version-replay.json).
Both versions use the same fixed drafts. The all-entailed control passes. A round with
one ambiguous question stays pending while the number of saved acceptance cases rises
from zero to fourteen. Both versions reject a false claim of entailment before writing a
judgment or its receipt. Recording the contradiction yields FAIL. The newer diagnostic
identifies the question and JSON difference. A predeclared field also catches a mismatched
prediction before it can be frozen. These are deterministic protocol observations.

Run `PYTHONPATH=src:tests python -m unittest test_behavior_views.BehaviorViewTests.test_linked_cross_module_failure_updates_both_views_and_reopens_only_its_clause`
to replay the source mutation. The caller passes offline input to transport. Its failure
still returns false, but now increments an attempt counter. A subprocess observes both
states. Both derived views pick up the changed count together, and the old Spec stays
pending until its failure scenario and the independent comparison are reconciled.

## Phase 0/1 single-capability micro-benchmark (examples/task-dispatcher)

Run `python tools/qualify_micro_eval.py --probe-only --output <empty-dir>` to verify the
deterministic 8-question probe and 4 mutation controls on `examples/task-dispatcher`.
Use `--prepare-workspace <dir>`, `--questions`, and `--score --spec <spec.md> --answers <answers.json> --output <dir>`
for blind Spec-only evaluation under the four-bucket attribution framework
(`budget-or-unanswered`, `discovery-missed`, `state-reentrancy-error`, `spec-underdetermined`).

The PR `#48` two-`flash` smoke trial is frozen in [phase1c-micro-eval.json](evidence/quality-repair/phase1c-micro-eval.json)
(`4/8 entailed`, `M3–M6` passed, `M7–M8` matched all state fields with `raised_exception` class-name vs repr formatting difference, `M1–M2` `ambiguous` due to omitted `fn` return value in stimulus). After clarifying `M1`/`M2` `fn` return values and `M7`/`M8` `raised_exception` class-name wording in `tools/qualify_micro_eval.py` without altering the frozen PR `#48` evidence file, a fresh two-`flash` blind trial scored `8/8 entailed` (`PASS`, see [micro-eval-v2-flash.json](evidence/quality-repair/micro-eval-v2-flash.json)). This micro-benchmark is a rapid diagnostic only and does not replace internal model (`DeepSeek V4.1 Flash` / `GLM 5.3`) checks, `schedule >= 121/134`, the frozen `circuitbreaker` blind qualification, or Module M comparison.

## External pinned `dbader/schedule@82a43db` 24-probe blind trial

Following PR `#52` (`db64d0c`), two independent external `flash` Author replicates and two isolated `flash` Spec-only Readers ran against clean initialized copies of `dbader/schedule@82a43db1b938d8fdf60103bd41f329e06c8d3651` under a 24-question sealed deterministic executable probe (`S01`–`S24`). Both replicates scored `23/24 entailed` (`status: FAIL` on the strict harness check; `budget-or-unanswered: 0`, `discovery-missed: 0`, `spec-underdetermined: 0`, `state-reentrancy-error: 1` on `S03` where the stimulus wording `"recording executed job names in order"` led both blind readers to return `["j2", "j1"]` instead of `["fn2", "fn1"]` while matching all ordering and reentrancy semantics across `24/24` probes; upstream files remained 100% unchanged). See [schedule-phase1-flash.json](evidence/quality-repair/schedule-phase1-flash.json). This public 24-probe external trial keeps `FAIL_DO_NOT_PROMOTE` active and does not substitute for internal `DeepSeek V4.1 Flash` / `GLM 5.3` validation, the historical `121/134` slice comparison, the frozen `circuitbreaker` result, or Module M parity.

## External three-entry continuous two-change evolution (`examples/config-relay`)

Following PR `#54` (`397bda6`), three independent external `flash` subagent sessions executed two sequential related business changes (`add-offline-queue-metric` -> `add-reset-metrics-on-reconfigure`) on clean initialized copies of `examples/config-relay` across `OpenSpec`, `Superpowers` (`Workflow-Source:`), and `Direct` (file-native without calling `openspec` CLI). All three passed `ark check` on both changes with `0` false blocks, `0` `ark.json`, `0` `deliver-change`, untouched Change 1 archives, and separate `regression`/`acceptance-c1`/`acceptance-c2` execution, while four isolated negative controls caught injected regression mutation, archive tampering (`archive-history`), unfinished Superpowers plan (`unfinished-tasks`), and missing required ADR (`required-adr`). See [phase2-three-entry-evolution.json](evidence/quality-repair/phase2-three-entry-evolution.json). This external `flash` verification covers this engineering specimen. Internal `DeepSeek V4.1 Flash` / `GLM 5.3` validation, the once-unsealed `circuitbreaker` generation results below and Module M parity use their respective evidence.

## One-shot external blind holdout (`fabfuel/circuitbreaker@f7f216c`)

Following PR `#56` (`701458f`), the sealed holdout `fabfuel/circuitbreaker@f7f216c05abf8eac3e024b859bf0e7fb0245b835` (`2.1.3`) was unsealed once against frozen `main` under a 24-question sealed deterministic executable probe (`C01`–`C24`, verified with 24/24 deterministic parity and 4/4 mutation self-checks). Two independent external `flash` Authors and two isolated `flash` Spec-only Readers scored **`23/24 PASS`** (`rep1`, `C18` honestly marked `ambiguous` because `_circuit_breaker` attribute name was not stated) and **`24/24 PASS`** (`rep2`), with `0` behavioral/reentrancy contradictions across `48/48` evaluations, `0` discovery misses, `0` budget timeouts, and 100% untouched upstream production/test files. See [circuitbreaker-holdout-flash.json](evidence/quality-repair/circuitbreaker-holdout-flash.json). This external one-shot holdout keeps `FAIL_DO_NOT_PROMOTE` active pending internal `DeepSeek V4.1 Flash` / `GLM 5.3` validation, private Module M parity, and explicit release approval.
