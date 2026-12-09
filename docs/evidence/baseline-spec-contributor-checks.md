# #10 Baseline 规格交接补充检查

本记录补充当时仍活动的 Kit 开发仓 Change [`complete-baseline-spec-handoff`](../../openspec/changes/archive/2026-12-09-complete-baseline-spec-handoff/proposal.md) 的贡献证据。被测 Linux 云端检出为 [#109 合并提交](https://github.com/YoloJoel/agent-repo-kit/commit/aa8f2b71588891dfa1e8905fa3893c71e1e33da0) `aa8f2b71588891dfa1e8905fa3893c71e1e33da0`，tree `e3306cafc38486d770f2fbb6e95a5d188c3f043a`，Python 3.12.14，x86_64。

| 对象 | 固定 Git blob |
| --- | --- |
| [被测 delta](../../openspec/changes/archive/2026-12-09-complete-baseline-spec-handoff/specs/toolkit/spec.md) | `6aa907e8791b520bfbc783a5ce5aba8f5286fa77` |
| [当前 Toolkit Spec](../../openspec/specs/toolkit/spec.md#L504) | `5865dbea2ccd221798a1f827f98f9102b724981c` |
| [#10 原报告](../../openspec/changes/archive/2026-12-09-complete-baseline-spec-handoff/verify-report.md) | `21796194517239743446377ab24408e37140c874`，结论 `PENDING` |
| [#10 原 Catalog 证据](baseline-spec-use.json) | `c68cd48a5ee1e5857b82e93a65059575ac299170` |

取两份规范的 `REQ-BASELINE-SPEC-001` 要求块，去除首尾空白后逐字相等，包含五个场景，SHA-256 为 `3cd4fe6be60f508006831eaa81aafa57bb99439f8aa9cf5bd29c67435f869c63`。原报告和 Catalog 证据与 #10 合并提交 `bd49e8de698db920136359060df3a99bfeed995e` 字节相同。

## 场景与可执行断言

| 场景 | 可执行断言与证据边界 |
| --- | --- |
| Ungoverned existing repository | [映射路径夹具](../../tests/test_baseline_specs.py#L45)直接写入 `requirements/current/math/spec.md`，以 `REQ-DOUBLE-001` 引用稳定的 Baseline 契约并写入场景。规范状态 PASS，测试确认默认 `openspec/specs` 未创建。该作者动作由夹具执行，未调用原生 OpenSpec CLI 初始化。该轮尚缺已安装 `baseline-repo` 的普通首轮证据，后续 Mac 实跑见下节。 |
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

ZIP 内唯一成员 `openspec-qualification.json` 记录 OpenSpec 2.0.0、Python 3.11.18、17 条 subprocess 记录均退出 0，以及六个不同的 Kit run ID。两次 Change 为合成新仓的 `add-event-journal` 和 `list-event-identities`。第二项开始前 baseline `20261116T004942-b12085e2` 为 PASS。故意负控 `20261116T004943-34ae7710` 的 regression 为 FAIL、acceptance 为 PASS；恢复 `20261116T004944-7d46cfd1` 后两项均 PASS。这组历史工件支持合成新仓的原生流程和回归对照，该历史 CI 未覆盖已安装 `baseline-repo` 的普通首轮。

## #115 合入后的贡献流程补证

维护者单独选择以 Kit 贡献流程补证，范围仅为开发仓的 `complete-baseline-spec-handoff`。在 GitHub [#115 合并提交](https://github.com/YoloJoel/agent-repo-kit/commit/c72468398dd6b08370fca54d4d4bd5c07a67d2cf) `c72468398dd6b08370fca54d4d4bd5c07a67d2cf`、tree `088b022caf14a147c15a9ab0632fb78ca3e2238e` 上核对。此前 #114 获批头 `63283accbbe4046c6289086a5bc66abfc4a0916a` 与 [#114 合并提交](https://github.com/YoloJoel/agent-repo-kit/commit/f7133f00f619258077e9226675f19a036dfa2921) `f7133f00f619258077e9226675f19a036dfa2921` 同为 tree `1e9c90b1db108ab65401ddb2cb815833e2067ecb`。从该被测树到 #115 仅有 `HANDOVER.md` 改动。上述规范与原始证据 blob 均仍相同，两份要求块仍含同样的五个场景并逐字一致。

| 归属 | 实际回执 |
| --- | --- |
| #114 已有产品树全量 | Linux x86_64、Python 3.12.14、原生 OpenSpec 2.0.0。执行 `PYTHONPATH=src python3 -m unittest discover -s tests -v`，626/626、零跳过，unittest 汇总为 `OK`，SHA-256 `d20b7b403018f03e26f87f759336929d1c8995eb282fc28aedf0c325e3e36825`。现存日志未单列进程退出码。下列 13 条均可从该日志按全名匹配。 |
| #115 精确基线实跑 | 同一 Linux/Python 版本执行 `PYTHONPATH=src:tests python3 -m unittest -v test_baseline_specs test_baseline_revision_evidence test_onboarding_completeness.OnboardingCompletenessTests.test_zero_current_targets_are_pending_without_inventing_missing_mappings`，13/13、零跳过、退出 0，日志 SHA-256 `a9e1d1efcc8aaaf3ba5c72449e718b747d6234ef39307934c062d7f8a05495bb`。 |
| #115 原生结构校验 | OpenSpec 2.0.0 实跑。沿用上节两条 strict 命令，Change 和 Toolkit 各 1/1、均退出 0。Change JSON SHA-256 `6f4b1c15234aacd513c2cd6a2be46edd5cedb58544e2190e4e79f55dc69360d7`，Toolkit JSON SHA-256 `0f233dc86a71d563729765849fa4392294191f7243972820493ce06096960ed7`。 |
| #115 登记的 Mac 首轮 | 在 #114 固定树上，Codex 0.174.0 读取项目级安装的 Skill。唯一首轮输入为 `$baseline-repo`，无追加提示。公开合成夹具生成两条需求、七个场景，两条契约引用均解析，源码字节不变；独立 Spec-only 对照 8/8，同次三项结构化验证为 `PENDING`。CLI JSONL SHA-256 `1b371490f636f83e7de2c1eb024171bf7d8740c827f4593f1513a9afd46ddcaa`，现场核对摘要 SHA-256 `3f0c955b471da059d3fe930b5ffd83707bf62d0169d9cc96821f9ad9d279e6bf`。原件留在 Mac，本轮沿用 [#115 登记结论](../../HANDOVER.md)，未重新读取 Mac 原件或重跑首轮。 |

| #110 原用例（两轮均 `ok`） | #114 原始日志行 | #115 定向日志行 |
| --- | ---: | ---: |
| `test_revision_preserves_boundary_and_both_evidence_locations` | 30 | 12 |
| `test_active_target_does_not_hide_a_removed_promoted_requirement` | 31 | 1 |
| `test_bare_inventory_and_contract_are_not_specification_completion` | 32 | 2 |
| `test_contract_and_decision_edits_make_handoff_stale` | 33 | 3 |
| `test_created_specs_separate_missing_verification_from_specification` | 34 | 4 |
| `test_empty_scope_does_not_borrow_outside_promoted_verification_targets` | 35 | 5 |
| `test_line_evidence_stays_in_contract_on_existing_mapped_spec` | 36 | 6 |
| `test_native_removal_or_rename_cannot_count_as_a_current_promise` | 37 | 7 |
| `test_plain_current_section_after_native_removal_remains_evaluable` | 38 | 8 |
| `test_promoted_id_alone_cannot_hide_missing_baseline_link_or_spec` | 39 | 9 |
| `test_scoped_vendored_cli_reports_missing_specs_without_creating_fakes` | 40 | 10 |
| `test_unpromoted_current_clause_cannot_produce_zero_target_verification_pass` | 41 | 11 |
| `test_zero_current_targets_are_pending_without_inventing_missing_mappings` | 423 | 13 |

五场景按上表及原场景映射核对。Mac 首轮补齐已安装 Skill 的实际作者动作；源码与测试定位保全、缺证、证据漂移和空验证目标的判定仍各由对应的本地断言支持。#116 补证合入时保留活动路径。本归档候选以原生 OpenSpec 迁移五个文件，模式和 blob 原样保留；现行 Toolkit 与原 Catalog 证据逐字保留。

## 交接边界

维护者选择的 Kit 开发仓贡献流程证据经 [#116](https://github.com/YoloJoel/agent-repo-kit/pull/116) 独立复核并合入，本地原生归档候选待精确复核。原报告结论仍为 `PENDING`。开发仓无 `.ai/policy.json`，标准 `ark verify --phase delivery --change complete-baseline-spec-handoff` 为 `NOT_RUN`，无具名 ARK 交付回执。消费者具名交付门槛及 #11 的决定保持原范围。正式 I4/I5 与发布资格沿用原状态。
