# I5 跨代源码构建 wheel 升级

实施者与设计者各自在 Linux 的独立 venv 和无远端合成消费仓实跑。设计者从两个固定 Git 源重新构建，得到字节完全相同的 wheel，再从实际安装入口独立复跑。实验终点固定为 #82 的合并提交。 [PR #82](https://github.com/YoloJoel/agent-repo-kit/pull/82)

| 安装端 | 固定 Kit commit | 包元数据和实际 CLI 版本 | wheel SHA-256 | 包内、venv 和消费仓内核 SHA-256 |
| --- | --- | --- | --- | --- |
| 旧版 | `ed5573c6e4a74c121ca31a875b21c538a644e585` | `0.1.0` / `0.1.0` | `148b014a64dee9bc072aa89e49a1b0d22d400371c0df2205a8e2ba4187bba3b6` | `3a020baf8fcda94b8852b10ed7b7658215d6ac543d7edea0d02e48f1133f488f` |
| 升级版 | `47ab82edce95a5505dc8e838b95003195d6bf6e3` | `0.4.0rc13` / `0.4.0-rc.13` | `431a6b1a3c63030cd71fa80b8f780ce174b7b08c6e26e86eb8d2541b973f5055` | `04ebfd795079bf92fcd940366cadd0e54c16e0a634f35fa9681ae1bf73f5a3e3` |

wheel 通过各自 venv 的 `ark`（`agent_repo_kit.core:main`）初始化。安装后核对包内 `core.py`、venv 实际导入模块和消费仓 `hack/ai/ark.py` 的字节。旧内核实跑带符号分数断言，保留真实 `verification.json`、运行原件和日志，并走 0.1.0 的旧式关闭流程。

- 新版 `ark init .` 退出 **1** 并要求显式升级。拒绝前后 **69 个已有文件**的字节及模式、Git HEAD 和脏状态完全相同。
- `ark init . --upgrade` 退出 **0**。旧交付提交仍是 Git 祖先。人工 AGENTS 区块、自定义旧 Skill、脏 README、未跟踪笔记、原生配置和 Spec、旧归档和原始运行证据均保留。未定制的旧 Skill 文件正常退役。再次显式升级返回 `changed=[]`，仅刷新 `.ai/init-report.json`。
- 后续 Change `add-score-total` 用 OpenSpec 2.0.0 创建。只有旧 PASS 时，关闭新 Change 退出 **1**。新版 `ready` 重新执行旧行为特征检查，新功能当时仍为 `NOT_RUN`。仅执行新功能检查的部分交付为 `PENDING/2`。故意改变符号行为后，旧断言实际失败，新断言仍通过。还原后，两项均重新实跑并通过。
- 成功交付后，Kit 返回 `native-archive-required`（退出 **2**）。实际执行 `openspec archive add-score-total --yes --json`，退出 **0**。现行 Spec strict **2/2**，既有归档任务 **2/2**。无运行缓存的活动检出即使有提交中的 PASS，也因缺本地对应实跑而拒绝关闭。另一无缓存检出从归档读回两代原件，并生成新实跑 PASS。归档后的 `verify` 会刷新该后继 Change 的 `verification.json` 和 `verify-report.md`，两处差异留在一次性工作树的未暂存状态。Git 提交中两代报告和 0.1.0 工作树原件均保持原字节。

| 检查 | 结论及退出码 | 实施者 run ID | 设计者独立 run ID |
| --- | --- | --- | --- |
| 0.1.0 旧交付 | 旧断言 `PASS/0` | `20261128T094235-ad260a89` | — |
| 部分交付 | 旧断言 `NOT_RUN`，新断言通过，`PENDING/2` | `20261128T094242-d7fff5e5` | `20261128T094611-be14854f` |
| 旧行为回归 | 旧断言失败，新断言通过，`FAIL/1` | `20261128T094243-f5438a81` | `20261128T094612-38148566` |
| 恢复 | 两项实跑 `PASS/0` | `20261128T094245-e2ea3aa8` | `20261128T094614-766ca231` |
| 冷检出后的新实跑 | 两项实跑 `PASS/0` | `20261128T094249-62ecbf47` | `20261128T094617-ac55de1c` |

最终无远端消费仓提交为实施者 `296bae7089ece2d8f778494053991d3ba97d7b25` 和设计者 `840f9c4134faba5e847facade7e0040e33b1639a`。

## 原始证据和复验

| 已回读材料 | Library ID | SHA-256 |
| --- | --- | --- |
| 原始命令、日志、复验脚本及消费仓 Git bundles | `libfile_fde3_f-cbb411b898ac8191bd28f7652b38eedf_e4612d552810819199b55b040f849b3a` | `84e01f27b8a2db45e6e2d1e544d31982b21567e96d3e576a7c5a4b288f24371b` |
| 两个 wheel、构建和安装记录 | `libfile_fde3_f-ec9573ff0d948191bcb1398bc391e09e_e4612d552810819199b55b040f849b3a` | `5951b10f571df03a13a3ee2e451c42fe81e77fdac9950edbcd2e0fe98398cba3` |

在隔离目录校验并解开两个包，以已核验的 OpenSpec 2.0.0 运行 `bash replay.sh <openspec> new-run`。复验脚本检查 wheel 摘要并建立双 venv；原始命令、退出码和运行记录由证据包的 `REVIEW.md` 索引。

资格范围为合成仓的公开 Git 源构建升级。0.1.0 和 0.3.2 仍缺可归属的正式发行物。#18 历史 Actions 整体为 `FAILURE`，四项旧任务保持开放，旧验证报告保留。Marketplace、实际业务、远端 CI、活 Codex、正式 I4、完整 I5 和发布在本专项均为 `NOT_RUN`。发布资格保持 `FAIL_DO_NOT_PROMOTE`。 [#18 Actions](https://github.com/YoloJoel/agent-repo-kit/actions/runs/44350402135) · [原任务](../../openspec/changes/pretest-quality-closeout/tasks.md) · [原验证报告](../../openspec/changes/pretest-quality-closeout/verify-report.md)
