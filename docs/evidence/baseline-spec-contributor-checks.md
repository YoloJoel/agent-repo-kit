# #10 Baseline 规格交接补充检查

本记录补充 Kit 活动 Change [`complete-baseline-spec-handoff`](../../openspec/changes/complete-baseline-spec-handoff/proposal.md) 的贡献证据。被测 Linux 云端检出为 [#109 合并提交](https://github.com/YoloJoel/agent-repo-kit/commit/aa8f2b71588891dfa1e8905fa3893c71e1e33da0) `aa8f2b71588891dfa1e8905fa3893c71e1e33da0`，tree `e3306cafc38486d770f2fbb6e95a5d188c3f043a`，Python 3.12.14，x86_64。

| 对象 | 固定 Git blob |
| --- | --- |
| [活动 delta](../../openspec/changes/complete-baseline-spec-handoff/specs/toolkit/spec.md) | `6aa907e8791b520bfbc783a5ce5aba8f5286fa77` |
| [当前 Toolkit Spec](../../openspec/specs/toolkit/spec.md#L504) | `5865dbea2ccd221798a1f827f98f9102b724981c` |
| [#10 原报告](../../openspec/changes/complete-baseline-spec-handoff/verify-report.md) | `21796194517239743446377ab24408e37140c874`，结论 `PENDING` |
| [#10 原 Catalog 证据](baseline-spec-use.json) | `c68cd48a5ee1e5857b82e93a65059575ac299170` |

取两份规范的 `REQ-BASELINE-SPEC-001` 要求块，去除首尾空白后逐字相等，包含五个场景，SHA-256 为 `3cd4fe6be60f508006831eaa81aafa57bb99439f8aa9cf5bd29c67435f869c63`。原报告和 Catalog 证据与 #10 合并提交 `bd49e8de698db920136359060df3a99bfeed995e` 字节相同。

## 场景与可执行断言

| 场景 | 可执行断言与证据边界 |
| --- | --- |
| Ungoverned existing repository | [映射路径夹具](../../tests/test_baseline_specs.py#L45)直接写入 `requirements/current/math/spec.md`，以 `REQ-DOUBLE-001` 引用稳定的 Baseline 契约并写入场景。规范状态 PASS，测试确认默认 `openspec/specs` 未创建。该作者动作由夹具执行，未调用原生 OpenSpec CLI 初始化。当前已安装 `baseline-repo` 在普通首轮无追加提示下自主写入或复用规格，仍缺活模型结果，状态 `PENDING`。 |
| Preserve implementation evidence when revising a specification | [行号诊断夹具](../../tests/test_baseline_specs.py#L138)检查直接源码行引用的实际文件与行号，并确认校验保留原稿。[修订保全](../../tests/test_baseline_revision_evidence.py#L91)记录源码和测试行段的原字节与摘要，移动到按稳定 ID 登记的支持证据，保持前置条件、可观察结果及可解析的契约链接。改前改后业务断言均实跑，输出一致。缺测试定位与改排序结果各由独立夹具断言发现，即使结构状态可以通过。 |
| Missing specification or verification | [清单和契约前置](../../tests/test_baseline_specs.py#L37)保持 PENDING，缺规格产生 `baseline-spec-missing`。[缺链接对照](../../tests/test_baseline_specs.py#L131)要求 `baseline-spec-evidence`，[vendored 范围查询](../../tests/test_baseline_specs.py#L165)在缺规格时返回 PENDING 并保持规格目录缺失。[映射与执行分离](../../tests/test_baseline_specs.py#L45)先验证规格 PASS、映射 PENDING、目标数 1，再单独执行新断言，退出 0，移除测试后映射回到 PENDING。 |
| Changed evidence or removed promises | [新鲜度对照](../../tests/test_baseline_specs.py#L156)分别改变契约、实现及保全说明，均观察到 `baseline-spec-stale`。删除已链接规范后为 FAIL。仍有可评估目标时，[原生移除的已晋升需求](../../tests/test_baseline_specs.py#L101)仍阻止整体通过。 |
| Empty verification target set | [未晋升与范围隔离](../../tests/test_baseline_specs.py#L63)在无选中目标时验证 PENDING、0 项及空列表，其他范围有已晋升目标也无法填补。非空映射检查单独报告实际计数，业务执行由另一个 subprocess 证明。[整仓 onboarding 对照](../../tests/test_onboarding_completeness.py#L10)断言零目标 PENDING 且缺映射数为 0，加入未晋升的现行要求后目标变 1；有无映射改变覆盖结果。[REMOVED/RENAMED 对照](../../tests/test_baseline_specs.py#L87)验证无有效目标且拒绝晋升，[后续真实当前段落](../../tests/test_baseline_specs.py#L117)仍有 1 项。 |

## 当前检查与复用记录

| 归属 | 命令或回执与观察 |
| --- | --- |
| 当前固定树实跑 | `openspec --version` 为 2.0.0，退出 0。 `openspec validate complete-baseline-spec-handoff --type change --strict --json --no-interactive` 和 `openspec validate toolkit --type spec --strict --json --no-interactive` 各 1/1、退出 0。原生校验覆盖规范结构。 |
| 前轮执行，当前输入核对后复用 | [#107 获批头](https://github.com/YoloJoel/agent-repo-kit/commit/e4c901c42b4612a36393a9240a6099e9f450da8c) `e4c901c42b4612a36393a9240a6099e9f450da8c`、tree `41329ff2123dcd929efbc333ea357e3bd8e8184d` 的 Linux 原生 OpenSpec 2.0.0 绑定全量 `PYTHONPATH=src python3 -m unittest discover -s tests -v` 为 625/625、零跳过、退出 0。取原始日志中 Baseline 规格 11 项、修订保全 1 项及 onboarding 零目标 1 项，13 项均通过、零跳过。范围内的测试（含共用 `RepositoryCase`）、`src/` 运行时及资产、`skills/`、`tools/`、包配置、#10 Change、Toolkit Spec 与固定 Catalog 输入的 Git 差异为空。两树之间的改动是交接和证据文档及 #11 归档迁移。所选测试使用一次性根目录与固定输入。本轮复用这 13 条原始结果。 |

原始证据索引包含当前 `target.stdout`、`toolkit.stdout` 及退出码，前轮 `prior-full-python.log`（SHA-256 `b3e6a30b179bcb3ea3dc49038904b15cc3ab8b866c66d6ce2e87647ba6d4c1c2`）、带原日志行号的 `reused-focused-lines.txt`、输入绑定 `binding.json` 与两树的 `intervening-paths.txt`。

## #10 历史 CI 与实际范围

[历史 Actions 运行 43782627515](https://github.com/YoloJoel/agent-repo-kit/actions/runs/43782627515) 的 attempt 1 在 head `d2ce51639bb87f1aba2312baa750298317ed1a7f` 完成，7/7 作业成功。[GitHub 工件 14188684545](https://github.com/YoloJoel/agent-repo-kit/actions/runs/43782627515/artifacts/14188684545) `native-openspec-qualification` 的 ZIP 为 3,079 字节，GitHub SHA-256 `e6dd230f478b86badf91c232aa75f21c53bf383ef008b4bdadd6cc1ee44f0738` 与保全副本回读一致。

ZIP 内唯一成员 `openspec-qualification.json` 记录 OpenSpec 2.0.0、Python 3.11.18、17 条 subprocess 记录均退出 0，以及六个不同的 Kit run ID。两次 Change 为合成新仓的 `add-event-journal` 和 `list-event-identities`。第二项开始前 baseline `20261116T004942-b12085e2` 为 PASS。故意负控 `20261116T004943-34ae7710` 的 regression 为 FAIL、acceptance 为 PASS；恢复 `20261116T004944-7d46cfd1` 后两项均 PASS。这组历史工件支持合成新仓的原生流程和回归对照，当前默认 `baseline-repo` 首轮活模型证据仍缺。

## 交接边界

#10 保持活动，原报告 `PENDING`。开发仓无 `.ai/policy.json`，标准 `ark verify --phase delivery --change complete-baseline-spec-handoff` 为 `NOT_RUN`，无具名 ARK 交付回执。已安装 Skill 的普通首轮默认实跑仍为 `PENDING`，#10 正式归档为 **NO-GO**。本轮只补充检查记录与场景对应关系。#11 的决定保留原范围。未重跑产品全量、当前 Actions、Mac、Windows 或活模型，正式 I4/I5 与发布资格沿用原状态。
