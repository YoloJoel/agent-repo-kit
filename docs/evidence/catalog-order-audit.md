# 公开 Catalog 排序冲突复验

本轮以 [#98 合并提交](https://github.com/YoloJoel/agent-repo-kit/commit/8250f8bab94dd03fd209d1e0c70f1342a3a93e5f) 固定 Kit。安装 Skill 后使用 vendored CLI，另从同一 Git 提交构建 wheel 并在独立 venv 安装。两路均从无远端的同一消费仓基线 `8c6cca29ee04fb5aad28037290534f43f0182be9` 检出，Change 为 `audit-catalog-order`。CLI 内核 SHA-256 同为 `358b8f3c638cfe54eb6fe65fbc66371f1c7138c74d8b0e36c51ba31cf862a0d9`。

从 [#11 原始审计回执](https://github.com/YoloJoel/agent-repo-kit/blob/46c91b10e02d262d095ed153c6dd1233d47fe0be/docs/evidence/source-first-audit-use.json) 按字节摘出 `REQ-CATALOG-004`。承诺是“keys 必须返回当前键按 Python 字符串降序排列的新列表，修改返回列表必须不改变目录键集合。”场景输入为 b、a、A，要求 `["b", "a", "A"]`。摘录保持原字节。临时 Change 的可执行 delta 去掉规范正文里的源代码行段，保留降序承诺及原场景。已合入的 #98 升序事实用例保持原样。

| 固定输入 | SHA-256 |
| --- | --- |
| #11 原始回执 | `391424044b5d8f5811d4ba19fd5d33d35fb1bb91383891ec373da132bb30f055` |
| 640 字节降序条款摘录 | `c6ab9542baf959464868dd7832954f8ae8582cb2ff2bdf21a811ee8ec1f049de` |
| 563 字节 `catalog.py` | `053eea73bdb5851fea3b4a6c8ba6f0fb6acf764885ab08c8d6fdc1807e8e0372` |
| #98 原八项断言 worker | `ef35f342c8abbbd824a00c86327e673e492d0f085fb57e1060931380c7720dcb` |
| 新增 delivery-only worker | `e2a3137d9476b6e5ca60ed4322ab1a24e4de2260f8e8df589dfe85cf3cff5b88` |

## 实跑结果

两路均执行 `ark verify --phase ready --change audit-catalog-order --base 8c6cca29ee04fb5aad28037290534f43f0182be9`，再执行相同 Change 和基线的 `--phase delivery`。原八项在 Ready 与 Delivery 均通过。只有 Delivery 调用新增的必跑断言。worker 由实际 `Catalog.keys()` 收到 `["A", "a", "b"]`，与 `["b", "a", "A"]` 比较后退出 1。没有变异业务源码，也没有复跑 #98 的 put 负例。

| 安装入口 | Ready PASS/0，8/8 | Delivery FAIL/1，8/9 | 审计登记及交付前后回读 |
| --- | --- | --- | --- |
| Skill → vendored | `20261204T034127-cc1d233e` | `20261204T034129-b198d0cd` | PENDING/2 |
| 独立 venv wheel | `20261204T034132-10f14ebb` | `20261204T034133-493f5ee5` | PENDING/2 |

四次具名运行的指纹均为 `ee0f042d20592bd2499a7c2eee9188012180052999721a66416a9ee09746459a`。Phase、run ID、原始命令日志和用例回执分别核验。追溯到 [现行具名验证逻辑](https://github.com/YoloJoel/agent-repo-kit/blob/8250f8bab94dd03fd209d1e0c70f1342a3a93e5f/src/agent_repo_kit/runtime/08_verification.py#L994) 后，先走正常 `baseline audit-record` 和具名 `audit-status`，确认审计 PENDING 已在交付前建立，再实际走 Delivery。两次 Delivery 均到达 worker，失败来自新增断言。审计各次回读只报告 `source-audit-open` 和 `AUD-CATALOG-003`，所绑定的报告、源码、条款和测试均新鲜。审计的两遍是公开夹具的来源检查与同范围复核。CLI 验证声明及证据绑定。

历史 `DEC-CATALOG-003` 在 #11 的审计报告中仍为待定处置，本轮保留该引用和待定结论。没有补造旧台账、决定升降序、改写历史报告或把审计待核当成交付通过。

## 复跑

使用含两份已固定 Kit Git 对象的检出、原生 OpenSpec 2.0.0、Python 构建工具、Git、Node/npm 和已缓存 `skills@1.8.1` 的离线 npm 缓存。

```bash
python3 -B tools/qualify_catalog_order_audit.py \
  --kit /path/to/kit \
  --openspec /path/to/openspec \
  --npm-cache /path/to/offline-npm-cache \
  --work /path/to/new-disposable-workspace
```

[驱动](../../tools/qualify_catalog_order_audit.py)保存原始命令和退出码、两个阶段的运行目录、日志与用例摘要、审计登记、前后新鲜度、固定历史摘录和两个合成基线 bundle。原始归档、真实消费者、活模型、正式 I4、完整 I5、Actions 和发布未运行。
