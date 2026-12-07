# #11 源优先审计的 Kit 贡献交付证据

本记录针对 #107 基线时仍活动的 Kit 开发仓 Change [`source-first-post-generation-audit`](../../openspec/changes/archive/2026-12-07-source-first-post-generation-audit/proposal.md)。2026-12-07 03:32 UTC，维护者选择使用 [Kit 现有贡献流程](../../AGENTS.md)补齐此 Change 的证据。记录提交独立复核，正式归档资格另行裁定。

## 被测对象与历史边界

| 对象 | 固定身份 |
| --- | --- |
| 实测基线 | [#107 合并提交](https://github.com/YoloJoel/agent-repo-kit/commit/d9aefe09a154455b42072f8d96d405957e34bda1) `d9aefe09a154455b42072f8d96d405957e34bda1`，tree `41329ff2123dcd929efbc333ea357e3bd8e8184d` |
| 前轮获批头 | [#107 审查头](https://github.com/YoloJoel/agent-repo-kit/commit/e4c901c42b4612a36393a9240a6099e9f450da8c) `e4c901c42b4612a36393a9240a6099e9f450da8c`，同一 tree，`git diff --exit-code <审查头> <合并提交>` 退出 0 |
| [被测 delta](../../openspec/changes/archive/2026-12-07-source-first-post-generation-audit/specs/toolkit/spec.md) | Git blob `2aea3963569773522a482be6ecbdc26d3086c512`，SHA-256 `bff09fe9aa1172b835b59fec6c1a18911ca9a1f67b89a9264e0cd4b65c9ac34d` |
| [现行 Toolkit Spec](../../openspec/specs/toolkit/spec.md) | Git blob `5865dbea2ccd221798a1f827f98f9102b724981c`，SHA-256 `eaddacba6591acca3c66fe5846ecaa653f3cc0ab11dbf08bb6019e4549d72bc3` |
| `REQ-SOURCE-AUDIT-001` | 从 Requirement 标题至下一项要求前，去掉首尾空白后，delta 与现行规范的要求正文及六个场景逐字一致，片段 SHA-256 `f05a8deae58f41d95d64dc1b38c8f264c9b5dfb873b958205c7886ed4503c30c` |
| [#11 原验证报告](../../openspec/changes/archive/2026-12-07-source-first-post-generation-audit/verify-report.md) | Git blob `718eec1fc7db278779829d7942b98be763fda9f0` 与 [#11 首次合入](https://github.com/YoloJoel/agent-repo-kit/commit/46c91b10e02d262d095ed153c6dd1233d47fe0be)一致，原结论 `PENDING`。原 [审计材料](source-first-audit-use.json) blob `5c54bd74bb88f2434992566b0aaea653a67f996d` 也保持原样。 |
| Catalog 冲突处置 | [DEC-CATALOG-003](../decisions/dec-catalog-003.md) Git blob `56e538a595555445b994ba7d7581d39a8d2b63b0` 承接维护者 2026-12-05 的公开合成 Catalog 升序决定。[#103 复验](catalog-ascending-approval.md)记录实际升序、旧降序负对照与独立列表行为。#11 原台账的路径和登记摘要可核，原字节未找回。原 `AUD-CATALOG-003` 仍按历史记录显示当时未决。 |

## 适用贡献检查与原始回执

本轮在云端 Linux x86_64、Python 3.12.14 的干净 #107 检出上绑定原生 OpenSpec 2.0.0。命令表中的 `openspec` 指向同一可执行文件。原始回执包含实际 argv、环境绑定、退出码及 stdout/stderr 摘要。

| 检查 | 命令与观察 | 回执 |
| --- | --- | --- |
| 活动 Change、现行 Spec、仓库规范 | `openspec validate source-first-post-generation-audit --type change --strict --json --no-interactive` 1/1、`openspec validate toolkit --type spec --strict --json --no-interactive` 1/1、`openspec validate --all --strict --json --no-interactive` 11/11，均退出 0。 | `current/strict-change.stdout`、`current/strict-toolkit.stdout`、`current/strict-all.stdout` |
| 源审计运行契约 | `PYTHONPATH=src python3 -m unittest discover -s tests -p test_source_audit.py -v`，17/17、零跳过、退出 0。检查完整且真实声明的两遍范围、保留 finding ID、缺证和过期、旧处置理由、回读实际原字节、追加复核，以及匹配且关闭、未决或损坏的归档回读分类。 | `current/source-audit-focused.stderr`，对应 [定向测试](../../tests/test_source_audit.py) |
| 分发一致性 | `python3 tools/build_native.py --check`，退出 0，无过时或额外生成件。用已安装 Skill 的 `engine.py`、`resources.json`、`initialize.py` 和已构建 wheel 内 `agent_repo_kit/core.py` 分别对照当前检出，字节一致。 | `current/distribution.stdout`、`current/current-receipt.json` |
| #107 全量回归 | 前轮原生 OpenSpec 2.0.0 绑定下的 `PYTHONPATH=src python3 -m unittest discover -s tests -v`，625/625、零跳过、退出 0。前轮以最终代码、测试和生成资产运行，结束后在 HANDOVER 填入结果再提交；该获批提交与当前合并提交的文件树相同。本轮复用该日志。 | 前轮包内 `checks/python-final.log` |
| #107 实装 Skill 与 wheel | 前轮在隔离 Linux 环境用离线 `npx skills@1.8.1 add <检出> --skill '*' -a codex --copy --yes` 安装 Skill，并用 `python3 -m pip wheel --no-index --no-build-isolation --no-deps -w <输出目录> <检出>` 构建、在独立 venv 以 `pip install --no-index --no-deps <wheel>` 安装 wheel。调用 [复验驱动](../../tools/qualify_source_audit_disposition.py)的 `--skill-scripts` 与 `--wheel-ark`，各 31/31、驱动退出 0。坏处置拒绝写入；缺 ID 或被截断的未登记报告在具名、汇总和 onboarding 入口均待核；原件恢复后具名通过，旧有效记录和未决对照仍可回读。 | `prior-sol/build-final-wheel.log`、`prior-sol/install-final-wheel.log`、`prior-sol/install-final-skill.log`，前轮包内 `checks/installed-green.json`、`checks/installed-red.json` |
| #85 合成消费者门禁对照 | 前轮在两条安装路径各执行 `verify --phase delivery --change simplify-integer-doubling --base <该临时仓基线>`，退出依次 0、2、0、0，每轮实际 worker 3/3。只证明该合成 Change 的相关审计门禁、修复和无关未决控制。 | 前轮包内 `scoped-delivery/{skill,wheel}/matrix.json`、各轮 `command.json` 和原始 worker 日志 |

前轮实际构建的是 `agent_repo_kit-0.4.0rc13-py3-none-any.whl`，313,317 字节，SHA-256 `5c96645a72996c98c0f7652a26d8ccd8e4b6d239afe1c11659cb5541c1ec88b1`。其核心和已安装 Skill 的 `engine.py` SHA-256 均为 `467c1c6d6a32c01e9feac851eddb6420645ccc49445bf47652414b538677e839`。#107 的独立审批沿用原审查对象。表内前轮原始回执均来自 Sol，独立审批本身未被计作一组实跑。

私有回执包 `kit-source-audit-contributor-receipts-d9aefe0.zip` 为 74,148 字节，Library ID `libfile_fde3_f-403e9e5cb054819195a94529d0d1dc34_e4612d552810819199b55b040f849b3a`，SHA-256 `83d36256dfba3d98cda93c9126f2842a98f9688d09ffd2012c045205469b3af9`。其中 `prior-sol/kit-source-audit-readback-evidence.zip` 保留原始字节，SHA-256 `5852ae285722e935b3627fcfccdd55a0630e9252a7c399f8291fbcf44a82da23`。

## 交付边界

上述结果是维护者选定的 **具名 Kit 贡献流程证据**。开发仓当前无 `.ai/policy.json`，标准 `ark verify --phase delivery --change source-first-post-generation-audit` 为 **NOT_RUN**，没有有效的具名 ARK 交付回执。#85 合成消费者的验证使用其自身基线和配置。消费仓归档规则沿用原状。此轮贡献证据采集时，Change 保持活动，原 `PENDING` 报告与历史回执保留。原生关闭或归档、GitHub Actions、Mac、Windows、真实消费者、I4/I5 与发布均未在本轮运行或提升。贡献证据已通过独立核对并随 [#108](https://github.com/YoloJoel/agent-repo-kit/pull/108) 合入。[本地归档候选](../../HANDOVER.md#源优先审计历史归档候选)另行复核。
