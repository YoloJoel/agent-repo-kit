# I5 仓库 OpenSpec 严格校验复验

2026-11-28 在 Linux x86_64 上复验 [#75 的实际合并提交](https://github.com/YoloJoel/agent-repo-kit/commit/a343e4264a4a3b3021fd65407316c593e00d31a2)。该提交是本轮固定 `main`，树为 `c6ef308886cf9a5a4a0cacabe3944dc37a9766d1`。历史对照为 [#71 的合并提交](https://github.com/YoloJoel/agent-repo-kit/commit/58ca9a87355d327fdb078a5a4b4862635b36dfec)。两个干净检出使用同一原生 OpenSpec `2.0.0`，显式设置 `ARK_I2_NATIVE_OPENSPEC`。执行入口 SHA-256 为 `ca136f0e9fd4951dcf93d8ed729ebc97b2d97d3980cd9dc9d42fc80e32e797c6`。

| 实跑命令 | 固定 `main` | 历史对照 |
| --- | --- | --- |
| `openspec validate --all --strict --report full --json --no-interactive` | 3/12 通过，退出 1 | 3/12 通过，退出 1 |
| `openspec validate toolkit --type spec --strict --json --no-interactive` | 1/1 通过，退出 0 | 1/1 通过，退出 0 |
| `openspec validate --archived --strict --json --no-interactive` | 9/9 已归档任务检查通过，退出 0 | 9/9 已归档任务检查通过，退出 0 |

12 个全仓目标在两树各单独运行一次，逐目标结果和诊断与批量一致。通过项为 `spec/toolkit`、`change/behavior-quality-repair` 和 `change/workflow-contract-pilot`。非零的全仓严格检查仍阻止宣称全仓通过。本轮当前 Toolkit Spec 零诊断，未发现本次候选新增严格失败，也没有待修的当前需求失败项。固定 `main` 的 `python3 tools/build_native.py --check` 通过，退出 0。

## 仍被扫描的历史 Change

两个复验点的完整 `openspec/` 树都是 `79ff247cc305fe88447fe5d0fd4194f956481ee8`，归档树都是 `a51f696478ca05e9b1addbba8cdfb7b34b25233f`。下列九项仍位于 `openspec/changes/` 顶层。复验保留了各 Change 的 Git 对象、首次加入的公开提案提交和原生错误原文。路径仍在以及诊断相同，均不足以确认这些提案的最终处置。

| Change（各退出 1） | 原生诊断摘要 |
| --- | --- |
| `automatic-whole-repo-onboarding` | 新增条款超过 500 字符。`REQ-ARTIFACT-QUALITY-001` 的替换块漏掉 `Curate the project entrance` 与 `Declare actual quality and behavior scope`。 |
| `behavior-evidence-quality` | 新增条款过长。`REQ-BEHAVIOR-QUALITY-001` 已存在。 |
| `complete-baseline-spec-handoff` | 新增条款过长。`REQ-BASELINE-SPEC-001` 已存在。 |
| `fix-local-delivery-integrity` | 没有 Spec delta，原生严格校验要求补 delta 或声明有意不改 Spec。 |
| `onboarding-content-completeness` | 新增条款过长。`REQ-ONBOARDING-CONTENT-001` 已存在。 |
| `pretest-quality-closeout` | `REQ-ARCHIVE-001` 替换块遗漏 1 个现行场景，`REQ-BEHAVIOR-QUALITY-001` 替换块遗漏 6 个。 |
| `project-artifact-quality` | 新增条款过长。`REQ-ARTIFACT-QUALITY-001` 已存在。 |
| `source-first-post-generation-audit` | 新增条款过长。`REQ-SOURCE-AUDIT-001` 已存在。 |
| `source-grounded-spec-facts` | 新增条款过长。`REQ-SOURCE-FACTS-001` 已存在。 |

后续若要关闭全仓诊断，可先为九个历史提案逐项确认处置和仍有效的义务。对重复新增项，核对现行条款及采纳记录。对遗漏场景项，确认仍拟改变哪些场景，并在另行批准的 Change 保全现行行为。对无 delta 项，先核实提案是否有意只改工具，再按已核实的范围选择适用流程。当前已接受的归档保持原样。

`validate --archived` 检查现有归档的任务完成度。另从两份 Git 快照核对了对应九份 `tasks.md` 的摘要和零个未勾选任务。复验前后两个检出均干净。归档重放和模拟归档在本轮为 `NOT_RUN`。

## 证据与 I5 边界

- 首轮检查点 `kit-i5-strict-initial-a343e42.zip` 含原始失败输出和可恢复的基线 Git bundle。Library ID `libfile_fde3_f-be99313bdb148191afccbdb8d042e47d_e4612d552810819199b55b040f849b3a`，SHA-256 `76672c1892fbf8844c81e75e979c12c0198ba5d83206e99020eea92c6f237078`。
- 完整证据 `kit-i5-openspec-strict-evidence-a343e42.zip` 含两树逐目标命令、退出码、标准输出与错误、`comparison.json`、归档任务摘要、Git 来源和复跑脚本。Library ID `libfile_fde3_f-67ed171e9bfc8191a7bf1b62dc872d3d_e4612d552810819199b55b040f849b3a`，SHA-256 `e18008381c629e768bb7bf90026543b73f61c4927a09d28d7bdbcefbc7f78351`。
- 已有 I5 实跑覆盖 [#73 的 Linux Skill/wheel 升级与绝对预算](i5-marketplace-upgrade.json)、[#74 的相对预算与缺源](i5-marketplace-relative.json)及 [#75 的 Linux Claude Marketplace 安装、缓存校对和本地普通 Change](i5-claude-marketplace-install.json)。#75 的两个隔离配置均从 `claude auth status` 得到未登录、退出 1。活模型 Skill 发现、调用和会话内普通 Change 仍为 `NOT_RUN`，本轮未进行登录或再次安装。
- 本轮未重跑 Python 全量回归、其他平台、真实消费仓、共享证据归属、正式 I4、完整 I5、GitHub CI 和发布。发布资格仍为 `FAIL_DO_NOT_PROMOTE`。
