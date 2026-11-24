# 阶段 1 技术方案：高信噪比生成链路与作者减负设计

> 状态：阶段 1 工程实现（PR-1A `#46`、PR-1B `#47`、PR-1C 工作流瘦身与默认根路径写盘修复）已落地。双 `flash` 子代理在 `examples/task-dispatcher` 微基准上的隔离盲测结果见 [phase1c-micro-eval.json](../evidence/quality-repair/phase1c-micro-eval.json)（`entailed 4/8`，其中 `M3–M6` 全中、`M7–M8` 全部状态字段一致仅 `raised_exception` 格式串与类名差异、`M1–M2` 因题目未约定 `fn` 返回值而保留 `ambiguous`）。`schedule`（`>= 121/134`）、封存留出仓 `circuitbreaker` 与模块 M 仍保持明确待验门禁，不因工程落地或微基准冒烟而提前宣称达标。

## 1. 量化设计目标

- **主路径必读文档瘦身**：将默认生成主路径必读文档从当前 `1,632` 行（16 个文件）压缩至 `<= 280` 行（`WORKFLOW.md` + 1 份核心作者参考 `references/authoring-core.md`），其余高级/长尾协议改为按条件懒加载。
- **作者手写 JSON 减负**：通过精简录入编译器，将单能力作者手写 JSON 字段行数减少 `>= 65%`，消除手工计算 Scenario SHA-256、展开 7 大维度占位对象与重复拷贝引用。
- **门禁零降级**：编译产物继续复用并严格通过既有的 `behavior-record`、`behavior-status`、`readback` 与 `audit-status` 校验，不弱化任何诚实性或未运行标记要求。

---

## 2. 子方案 A：`ark baseline behavior-compile`（作者界面与校验账本分离）

### 2.1 精简作者录入 Schema（`draft.json`）

作者仅需维护最小源码事实与规范映射，不再手写 `evidence_catalog`、`surfaces` 汇总表、`normative_quote` 原文复制或 7 大维度全展开：

```json
{
  "schema_version": 1,
  "capability": "task-dispatch",
  "sources": ["dispatcher.py", "config.py"],
  "units": [
    {
      "id": "BEH-DISP-001",
      "surface": "api",
      "requirement": "REQ-DISP-001",
      "scenarios": ["Register duplicate handler"],
      "trigger": "register(topic, handler, retries=...)",
      "condition": "retries is valid and topic is non-empty",
      "outcome": "Appends new entry_id without deduplicating (topic, handler).",
      "confidence": "verified",
      "disposition": "current",
      "anchors": [
        {
          "path": "dispatcher.py",
          "reference": "dispatcher.py:L22-L28",
          "role": "effect",
          "explains": "Appends entry unconditionally without checking existing pairs."
        }
      ],
      "applicable_dimensions": ["normal", "boundary"],
      "not_applicable_dimensions_reason": {
        "concurrency": "Single-threaded in-memory dispatcher; no locks or threads."
      },
      "challenge": {
        "counterexample": "Register same (topic, fn) twice and dispatch once.",
        "alternative": "Second registration could overwrite or deduplicate.",
        "result": "supported",
        "reason": "Two distinct entry_id entries remain active and both run on dispatch."
      },
      "tests": [
        {
          "path": "tests/test_dispatcher.py",
          "reference": "tests/test_dispatcher.py:L15",
          "input": "register('t', fn) twice then dispatch('t', 1)",
          "expected": "2 calls",
          "assertion": "assert len(res['delivered']) == 2",
          "detects": "Deduplicating (topic, handler) returns 1 call.",
          "checks": ["unit"],
          "counterexample_case": "tests/test_dispatcher.py:L15"
        }
      ]
    }
  ]
}
```

### 2.2 编译器确定性行为（`ark baseline behavior-compile --draft <draft.json> [--output <inventory.json>] [--write]`）

1. **Spec 原文与 Scenario 哈希自动解析**：按 `requirement` ID 从当前映射的 `spec.md` 中解析 `spec_path`、完整 `normative_quote` 以及指定 `scenarios` 名称的完整块内容与 `sha256`（若名称不存在或重复，直接报错而非静默跳过）。
2. **维度诚实展开**：`applicable_dimensions` 映射为 `{"status": "reviewed", "reason": ...}`；`not_applicable_dimensions_reason` 中的键映射为 `{"status": "not-applicable", "reason": ...}`；**其余未声明维度一律保持 `{"status": "unknown", "reason": null}`，绝不自动伪造为 `reviewed`**。
3. **自动归并锚点与增量合并**：将重复 `anchors` 提取至 `evidence_catalog`，按 `unit.surface` 回填 `surfaces` 列表，并按 `unit.id` 增量更新目标 `behavior-inventory.json`（保留既有未触及能力的单元与历史 `acceptance_cases`）。
4. **预览优先**：默认输出编译预览与差异摘要；加 `--write` 后才落盘，不自动调用 `behavior-record`（仍需实际审阅后登记）。

---

## 3. 子方案 B：`discovery_scan` 与 `work-packet` 状态及回调重入线索增强

针对 `schedule` 与同类有状态库反复失分的四类模式，在 [core.py](file:///Users/jianjunzu/Code/agent-repo-kit/src/agent_repo_kit/core.py) 的 `discovery_scan`（Python AST 遍历）与 `baseline_work_packet` 中新增确定性风险线索（仅作导航提示，不替代可达性或语义判断）：

1. **`state-mutation` 候选**：识别函数内对 `self.<attr>` 的赋值/增广赋值以及对容器属性的 `.append` / `.extend` / `.insert` / `.remove` / `.pop` / `.clear` / `.update` / `del` / 下标写入，并标记当前函数体在写之前是否存在成员检查守卫（如 `not in`）。
2. **`callback-or-reentrancy` 候选**：识别循环或条件内对回调/处理器/属性可调用对象的调用，标记两类高危上下文：
   - 循环迭代可变集合本身 vs 先切片/拷贝快照；
   - 回调调用之后是否继续读取同一状态或进行重试（提示“回调内部可能反过来修改该状态”）。
3. **`exception-side-effect` 候选**：识别 `try` 块中在外部调用（或 `raise`）之前已经发生的状态写入，提示检查异常发生时是保留已提交状态还是回滚。
4. **`work-packet` 汇总输出**：在 `baseline work-packet` 返回 JSON 中增加 `decision_hazards` 摘要数组（每条含 `kind`, `reference`, `owner`, `prompt`），让作者在写草稿前一眼看到高危分支。

---

## 4. 子方案 C：单文件 `challenge-packet` 与前置反例探针

1. **单文件自包含审查包 `ark baseline challenge-packet [--capability <ID>] [--output <path>]`**：
   - 将指定能力关联的当前 `spec.md` 条款原文、对应源码切片、`decision_hazards` 及结构化问题输出契约打包为单个只读 JSON 文件。
   - **明确剥离作者自己的 `challenge` 结论、自评与测试答案**，彻底解决新鲜审查子代理（如 Q4 出现的问题）因路径搜索失败或上下文不足而读不到草稿的工程故障。
2. **反例探针前移至单能力定稿前**：
   - 当 `.ai/policy.json` 已配置可执行 `checks` 时，在 `behavior-tasks` 的 `challenge` 阶段完成条件中要求对已映射反例执行一次 `ark baseline verify --counterexamples`，将结果直接绑定到当前能力草稿核对，避免拖到最后导致全量 `NOT_RUN`。

---

## 5. 子方案 D：工作流分层瘦身与 L1/L2 渐进模型

1. **双层文档结构**：
   - **主路径（必读，`<= 280` 行）**：`assets/skills/baseline-repo/WORKFLOW.md`（~110 行，只保留范围锁定 → `work-packet` → `spec.md` + 精简 `draft.json` → `behavior-compile` → `challenge-packet` 质询 → `verify --counterexamples` → `readback` → 最终审计登记）与 `references/authoring-core.md`（~150 行，浓缩源码五步链、四类状态重入自检表与 Spec 盲读自足检查表）。
   - **按需懒加载参考**：跨仓 `external` 快照、历史知识 `promote/retire`、活动变更 `behavior-change-record`、旧版 schema 兼容迁移等文档移出默认主循环，仅在触发对应条件时按提示读取。
2. **L1 全仓薄导航 + L2 能力级深度基线**：
   - **L1（全仓薄基线）**：`coverage-record` 全仓能力地图 + `entry refresh` 七段入口 + 已确认 `policy.checks`；足以在日常开发中支撑 `check --base` 与变更影响识别。
   - **L2（深度行为基线）**：按能力逐批推进至通过 `behavior-compile` + `challenge-packet` + 独立 `readback` 的自足 Spec；大仓允许分批达到 L2，未完成能力保持诚实 `PARTIAL`/`PENDING` 而不阻断其它能力的日常变更。

---

## 6. 建议拆分实施顺序

为保持小步可验证与可回滚，建议拆为三个独立 PR 顺序推进：

1. **PR-1A（零破坏基础设施）**：实现 `discovery_scan` 三类风险线索、`work-packet` 中的 `decision_hazards` 摘要，以及 `ark baseline challenge-packet` 只读打包命令 + 单元测试。
2. **PR-1B（精简编译器）**：实现 `ark baseline behavior-compile` 及增量合并逻辑 + 诚实维度/反例回归测试（验证其不会自动标记 `reviewed` 或伪造证据）。
3. **PR-1C（工作流瘦身与基准实测）**：裁剪 `baseline-repo` 主路径文档、运行 `build_native.py`，在微基准（`examples/task-dispatcher`）完成冒烟后，启动 `schedule` 新一轮受控对照实验检验是否跨越 `121/134` 门槛。
