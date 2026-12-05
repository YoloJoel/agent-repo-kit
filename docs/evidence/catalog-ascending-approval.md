# Catalog 升序决策的公开夹具复验

[DEC-CATALOG-003](../decisions/dec-catalog-003.md) 承接项目负责人的决定。使用固定 #102 合并源码 `6a16c49ec3b61ded9f6ba1efc789c3f248ec40c1`，以实际安装的 Skill/vendored 和独立 venv 的源码构建 wheel 重放公开无远端夹具。两路内核 SHA-256 为 `358b8f3c638cfe54eb6fe65fbc66371f1c7138c74d8b0e36c51ba31cf862a0d9`，本次 wheel SHA-256 为 `362b1393f4f97939c949ba7d98ca7dff2bc3f92663008a18b7bbf65ca617225e`。

临时比较基线 `671b8e0360ef35c2598754212c0b52676afbcbc7` 从 #98 夹具及 #11 的冻结条款重建，在独立消费仓恢复当前降序承诺。新 native Change `correct-catalog-ascending-order` 的 [MODIFIED delta](../../tools/fixtures/catalog-delivery/ascending-spec-delta.md) 只调整排序方向和例子中的数组。SHA-256 为 `addfead4cd525f85e8eec8ff0f37bcd83051ea8bd1a4f8241c742b093257a7b7`。其他三个需求逐字保留。563 字节 `catalog.py` 的 SHA-256 为 `053eea73bdb5851fea3b4a6c8ba6f0fb6acf764885ab08c8d6fdc1807e8e0372`。原八项 worker、原降序断言和历史报告均保留。新 Change 只在两个临时消费仓同步并归档。

| 安装入口 | Ready PASS/0，8/8 | 绑定审计的实际 Delivery PASS/0，9/9 | 登记审计后的 Delivery PASS/0，9/9 |
| --- | --- | --- | --- |
| Skill vendored | `20261205T151821-bfc7b689` | `20261205T151822-e6677c30` | `20261205T151824-ce3f7858` |
| wheel venv | `20261205T151833-8dfc6db5` | `20261205T151835-6b89afaa` | `20261205T151836-23dd9446` |

具名验证固定相同比较基线。新增 delivery-only 断言插入 b、a、A，实际读到 `[A,a,b]`，修改快照后再次读取仍为该序列且返回不同列表。先实跑表中用于审计的 Delivery，再开始两遍审计。两遍均读取相同的决策、源码、测试和已存在的原始运行材料。首次审计以 `source-first.json` 独立保存，仍记载基线降序冲突。源代码复核以同一范围验证方向修订、处置与实际运行，并独立保存 `source-recheck.json`。归档前两路的 `baseline audit-record` 和具名 `audit-status` 均为 PASS/0。回执精确绑定决策、源码、测试文件及表中首个实际 Delivery 的原始日志和用例报告摘要。结论只适用于新具名 Change。另用原 #99 驱动双路复跑，降序负对照仍为 Delivery FAIL/1、原八项通过、历史口径的审计 PENDING/2。 [原 #99 验收](catalog-order-audit.md)

两路归档前后实际运行 `ark decision list`。同一 v1 台账 `docs/baseline/questions.json` 的摘要为 `e05169908783ea10d71bfda522138d0be805211184baf021a7d594b44877660d`，解析到已处置的 `DEC-CATALOG-003`，承接文档及 #11/#99 两条回链均解析到临时仓中逐字保留的固定报告文件。#11 回执只保留当时台账的登记路径及摘要 `ea6ff6a00b69dd52f2c0c73387ed3a4bb710aaca7696a34b5884e43e3e59585e`，原台账字节未找回。

最后一轮新鲜 Delivery 通过后，`ark change close` 返回 PENDING/2 和 `native-archive-required`。随后 `openspec archive correct-catalog-ascending-order --yes --json` 在两路均退出 0，正常同步并归档至 `openspec/changes/archive/2026-12-05-correct-catalog-ascending-order`。14 个 Change 文件逐字保留，包括两遍审计原件及最终 Delivery 回执。升序当前 Spec 的 SHA-256 为 `d1212627c97e18ef8e797c4d031216a5c5f49f336b99c10dc6a91829d8bfb300`。其他需求未变，政策映射原字节保留，`baseline spec-status` 核对规格和映射均为 PASS/0。归档后具名审计回读为 PENDING/2 和 `source-audit-historical`，关闭的审计作为 `HISTORICAL` 保留。

## 归档后现行审计

两路分别执行新的 `ark baseline verify`，各 PASS/0、五项检查及九个用例。Skill run 为 `20261205T151828-356ad998`，wheel run 为 `20261205T151839-b5d3a79c`。两路冻结输入 SHA-256 均为 `cc4091980edbd8d26f1a975944bfe7cc863868dd319a339cb424b2d86bbdf9f9`。新鲜运行与归档前的 Delivery 分别保存。

活动 Change 外的 `docs/baseline/catalog-current-order-audit/report.json` 是现行具名审计。两遍逐项重读已同步升序 Spec、按原策略投影的平面映射、政策、源码、决策、原八项及新增断言，并核验当次验证输入、结果、五组日志及用例回执。两路的登记和具名回读均为 PASS/0。每路独立改动 Spec、政策中的平面映射、旧测试、新测试后，同一现行报告各返回 PENDING/2 和 `source-audit-stale`，且准确指出被改路径。恢复原字节后现行报告重新 PASS/0。归档证据原字节保留，旧具名报告仍返回 PENDING/2 和 `source-audit-historical`，历史条目为 `HISTORICAL`。

从包含相关固定 Git 对象的检出运行，准备本机构建工具、OpenSpec 2.0.0 和包含 `skills@1.8.1` 的离线 npm 下载缓存。

```sh
python3 -B tools/qualify_catalog_ascending.py --openspec /path/to/openspec \
  --npm-cache /path/to/download-cache --work /path/to/new-scratch
```

默认 `baseline-repo` 活会话、真实消费者、#10/#11 的其他未决项、正式 I4、完整 I5、CI 和发布均沿用原状态。
