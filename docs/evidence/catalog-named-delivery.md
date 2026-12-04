# 公开 Catalog 具名交付记录

在 Kit [#97 合并提交](https://github.com/YoloJoel/agent-repo-kit/commit/637edb35ba7b3f0c7799d1a5719d0a71d58461fe) 上，用两个无远端临时检出演练普通 OpenSpec Change `verify-public-catalog`。从 [#10 的原始回执](https://github.com/YoloJoel/agent-repo-kit/blob/bd49e8de698db920136359060df3a99bfeed995e/docs/evidence/baseline-spec-use.json)恢复 563 字节的 `catalog.py`，SHA-256 为 `053eea73bdb5851fea3b4a6c8ba6f0fb6acf764885ab08c8d6fdc1807e8e0372`。原回执、契约、案例、模块说明与旧探针逐字保留。仅在一次性夹具的现行 Spec 副本中调整格式并登记持久断言，保留四个需求、八个场景及原契约链接。

无持久映射时，`baseline spec-status --scope catalog.py` 的规范项为 PASS、映射为 PENDING、退出 2。随后的 `baseline verify` 为 PENDING/2，未运行任何业务检查，run ID `20261204T023902-49f9ba74`。建立四条必跑检查和映射后，`spec-status` 返回 PASS/0。这一步只核对声明，业务实绩由后续具名运行提供。

| 需求 | 实际检查 | 观察 |
| --- | --- | --- |
| REQ-CATALOG-001 | `catalog-001`，1 项 | 空状态、实例隔离 |
| REQ-CATALOG-002 | `catalog-002`，4 项 | 无效键被拒、合法含空格键可插入、相等值重复返回 False 且保持对象身份、冲突保留旧值 |
| REQ-CATALOG-003 | `catalog-003`，2 项 | 原对象身份与后续修改可见、缺失键抛 KeyError 且不插入 |
| REQ-CATALOG-004 | `catalog-004`，1 项 | 升序、每次新列表、修改返回值不改变存储 |

两条入口从同一消费仓提交 `cb7ce8c9d01e774ada341bc5473e7ea492de5454` 独立检出。Skill 路径用离线 `npx skills@1.8.1` 安装后执行真实初始化助手，并从 vendored CLI 验证。wheel 路径从固定 Kit 提交本地构建，在独立 venv 离线安装后用该 venv 的 `ark` 验证。两者加载的内核 SHA-256 均为 `358b8f3c638cfe54eb6fe65fbc66371f1c7138c74d8b0e36c51ba31cf862a0d9`，CLI 版本均为 `0.4.0-rc.13`。本次 wheel SHA-256 为 `83e1b0947f537f27b5ace07e18526a268061db82f49fe109e6fca28642667082`。

每次交付均执行 `ark verify --phase delivery --change verify-public-catalog --base cb7ce8c9d01e774ada341bc5473e7ea492de5454`。先在原字节上执行 `--phase ready`，两条入口各得八项通过。负例只把相等重复插入的返回值改成 True。两次红例中，002 的 `test_equal_repeat_preserves_original_identity` 在真实 `unittest` 进程记录 `AssertionError: True is not False`；另外七项均通过。红例同时报告三个知识文档的过期提示。恢复原字节后，以新 run ID 重跑八项通过。

| 入口 | Ready PASS/0 | 正常 PASS/0 | 回归 FAIL/1 | 恢复 PASS/0 |
| --- | --- | --- | --- | --- |
| 已安装 Skill → vendored | `20261204T023904-f0e55ab9` | `20261204T023905-f11f36b6` | `20261204T023906-7016ad42` | `20261204T023908-856ac3ee` |
| 独立 venv wheel | `20261204T023910-a36c49da` | `20261204T023911-2f48375a` | `20261204T023912-50be3e87` | `20261204T023913-9f76a9a3` |

交付指纹在两条入口对应状态间一致。正常与恢复为 `97c8dd2e90560c48d427bfc27ab8927dda216919fdca0d16cb0296b3e78415a7`，回归为 `b3c6b4b03bc153ea552ac91b86c13464bb96c4270b0bd67ef295e57e0e31709e`。原生 OpenSpec 2.0.0 对夹具 Spec 和两份临时 Change 的严格检查均通过。

## 复跑

准备含固定 Kit Git 对象的检出、Python 3.11+（含构建用 setuptools 和 wheel）、Git、Node/npm、已缓存 `skills@1.8.1` 的 npm 缓存及原生 OpenSpec 2.0.0。使用新工作目录。

```bash
python3 tools/qualify_catalog_delivery.py \
  --kit /path/to/kit \
  --openspec /path/to/openspec \
  --npm-cache /path/to/offline-npm-cache \
  --work /path/to/new-disposable-workspace
```

[复跑驱动](../../tools/qualify_catalog_delivery.py)保留每条命令、退出码、检查日志、原生用例报告、SHA-256、无映射原始收据、消费仓基线 bundle 和恢复后的 Change 回执。它按收到的 worker 回调记录本次实际断言。受控变异只发生在临时消费仓。

旧 CASE-CATALOG-009/010 保持历史范围。#10 历史 PENDING、#18 FAILURE 和四项待办不变。本次未运行活宿主默认 `baseline-repo`、真实消费仓、实际归档、正式 I4、完整 I5、GitHub Actions 或发布。发布资格仍为 `FAIL_DO_NOT_PROMOTE`。
