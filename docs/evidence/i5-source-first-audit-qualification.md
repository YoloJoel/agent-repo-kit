# I5 源优先审计与交付门禁

两段实跑和 Astra 独立复验均以 [#83 合并提交](https://github.com/YoloJoel/agent-repo-kit/commit/cc04846dd614c0792837e20f6cb42d9d055bf399) 为实验端点。#84 合并提交是本文的文档基线。两段均使用从固定 Git 源构建的 wheel，在新 venv 实际安装并初始化无远端合成仓，再使用 vendored CLI。wheel SHA-256 为 `f9c9c2e4e419eedf479a72d60dbf09362ad78b785968552ecc008cb127588b6f`。包内、已安装及消费仓内核 SHA-256 均为 `04ebfd795079bf92fcd940366cadd0e54c16e0a634f35fa9681ae1bf73f5a3e3`。包元数据为 `0.4.0rc13`，CLI 为 `0.4.0-rc.13`。

## 1. 源码复查、漏写与时效对照

`retry.py:L6-L7` 在首次尝试且无覆盖时返回 0 秒，`tests/test_retry.py:L6-L7` 实际断言该分支。原 Spec 和职责表只覆盖了后续默认值与覆盖参数等行为。业务测试原本 **4/4 PASS**，单独的产物探针因欠缺首次默认值而失败。第一遍把 `AUD-DELAY-001` 记为未决。补齐两份产物后，第二遍回读源码、测试与产物，复跑业务测试和探针，保留该 ID 并登记已修。修订产物期间，业务源码和测试字节未变。

| 对照 | vendored CLI 和实际检查结果 |
| --- | --- |
| 缺第二遍复查 | `audit-record` 为 `FAIL/1`，拒绝登记，台账和快照原样保留 |
| 完成两遍但保留未决发现 | `audit-record` 和具名 `audit-status` 为 `PENDING/2`，`source-audit-open` |
| 修订后回源复查 | 登记和具名 `audit-status --report` 均为 `PASS/0`，核对源码、测试、职责表、Spec 和报告五项摘要 |
| 只改绑定源码，从返回 0 改成 5 | 业务断言 `FAIL/1`，具名审计 `PENDING/2`，`source-audit-stale` 只列出源码 |
| 恢复源码，只撤回 Spec 中的补写 | 业务仍 **4/4 PASS**，产物探针失败，具名审计 `PENDING/2`，只列出 Spec |
| 恢复原字节 | 具名审计 `PASS/0`，业务和产物探针通过，台账和不可变快照逐字保留。汇总仍保留未决对照 |

实际审查模式为 `same-agent-separate-pass`。漏写由审查者读源码和夹具探针辨认。CLI 校验声明的两遍覆盖、处置和输入时效。独立复验确认相同的状态与绑定结论。

## 2. 普通 native Change 的候选审计门禁

OpenSpec 2.0.0 实际创建合成 Change `simplify-integer-doubling`，当前 Spec 和 Change 严格校验各 **1/1**。将整数乘二改成与自身相加，保持有符号结果，同时让零值场景显式可读。已持久登记需求到 worker 的映射、行为清单和 ready 基线。交付采用 `ark verify --phase delivery --change simplify-integer-doubling --base <consumer-base>`。保留指向相关报告的候选复查登记，由 `behavior-change-record` 关联到该 Change。

| 对照 | 交付结果 | 实施者 run ID | Astra 独立 run ID |
| --- | --- | --- | --- |
| 相关报告有效 | `PASS/0` | `20261128T100644-51cc10ea` | `20261128T100947-6270c1da` |
| 只改相关报告绑定的说明文件 | `PENDING/2` | `20261128T100645-6b3e9207` | `20261128T100948-2d8b37de` |
| 两遍复查并重新登记 | `PASS/0` | `20261128T100647-e3ee8f95` | `20261128T100949-b6ff5339` |
| 仅无关报告留有未决，汇总为 `PENDING/2` | `PASS/0` | `20261128T100649-730444d5` | `20261128T100951-29fbf6f7` |

每组 worker 实跑 **3/3 PASS**、退出 **0**，并留有与各自 run ID 绑定的用例报告和原始日志。实施者四组同用 Git 比较基线和 HEAD `5306b761cd627ecdb0ab7f8574619dbdedc3cd83`，验证指纹同为 `6a85b722d96ff20f01ea266099770671958f63bdfe245b9b01ce41f2e30e6dcc`。相关审计漂移前后，除 Git 元数据和运行输出外的全部文件摘要对比只发现 `assertion-review-notes.md` 改动。具名审计指出该文件触发 `source-audit-stale`，交付指出 `score.py` 的 `behavior-impact-stale`。复查后生成当次新实跑证据。最后一组无关报告绑定的 **3** 项与相关报告绑定的 **10** 项完全无交集，相关具名审计仍为 PASS。适用规则见[现行 Toolkit Spec](../../openspec/specs/toolkit/spec.md)。

## 原始证据与范围

| 已回读材料 | Library ID | SHA-256 |
| --- | --- | --- |
| 第 1 段原始命令、退出码、前后文件、wheel 和复验脚本 | `libfile_fde3_f-a92e572f80c881919682a905c3fe106d_e4612d552810819199b55b040f849b3a` | `7688d07fcc9c15db3ed9a7dd72ff83797884712b534425058cc324dbb1138f48` |
| 第 2 段原始命令、运行 ID、用例报告、控制差异、wheel、夹具基线 bundle 和复验脚本 | `libfile_fde3_f-f31cbf87126c81919c25cce5792369e0_e4612d552810819199b55b040f849b3a` | `1773f9f908c722a67a70ea26a5a4c626f61a85c0292057fc5285297380eb531c` |

复验先核对包及成员摘要，再按各包的 `REVIEW.md` 在无远端夹具中运行。历史 `AUD-CATALOG-003` 排序冲突继续开放，原报告仍为 `PENDING`。#18 Actions 历史整体为 `FAILURE`，四项任务维持开放。本专项的业务实跑限于合成夹具。活模型、真实业务仓、公开盲测、正式 I4、完整 I5、远端 CI 和发布均未运行，发布资格保持 `FAIL_DO_NOT_PROMOTE`。 [历史审计证据](source-first-audit-use.json) · [原验证报告](../../openspec/changes/archive/2026-12-07-source-first-post-generation-audit/verify-report.md) · [#18 Actions](https://github.com/YoloJoel/agent-repo-kit/actions/runs/44350402135)
