# I5 文档义务从旧 Skill 到源码构建 wheel 的升级复验

沿用 [#100 的公开 Linux 合成夹具](i5-document-routing-upgrade.md)，用同一发布者和订阅者冲突验证 [REQ-WORKFLOW-013](../../openspec/specs/toolkit/spec.md#requirement-req-workflow-013-path-triggered-project-document-checks)。本轮将升级端换成在干净 venv 安装的源码构建 wheel，另外验证托管内核冲突拒绝和升级后、文档运行前的能力索引。消费仓无远端。

| 入口 | 固定来源 | 内核 SHA-256 |
| --- | --- | --- |
| 旧 Skill 初始化及 vendored CLI | Marketplace 清单指向的 Git 对象 `ed21df0fa4ec8c8f4e177bb67cd83b999217fdad`，实际用 `npx skills@1.8.1` 离线安装并逐文件回读 | `33ecf46319adbe46df4dbd443104bdf1c146a7cfc65956c0ee05dc3334ba5d46` |
| 安装后的 wheel CLI | [#101 合并源码](https://github.com/YoloJoel/agent-repo-kit/commit/6a47c6c82674ae8650db6be72d3c55e043ead56b) | `358b8f3c638cfe54eb6fe65fbc66371f1c7138c74d8b0e36c51ba31cf862a0d9` |

轮包 `agent_repo_kit-0.4.0rc13-py3-none-any.whl` 为 312,083 字节，SHA-256 为 `0556eb78577525832556e3821c97cfdf185f60d84f8f0d88912ab673a8e795b1`。核对 Git 源、wheel 中的 `core.py` 和干净 venv 实际从 `site-packages/agent_repo_kit/core.py` 导入的文件均为同一字节。发行元数据为 `0.4.0rc13`，CLI 两端都显示 `0.4.0-rc.13`。本轮 wheel 是本地构建输入，未使用历史发行 wheel。

| 对照 | 命令结果 | 可追溯证据 |
| --- | --- | --- |
| 旧 Skill 的业务历史 | PASS/0 | `20261204T113341-d6ae09c7` 实跑一个 `preserved-event-order`。升级前后逐字回读原输入、结果、用例回执与日志。 |
| 新路径已登记，仍用旧内核 | PASS/0 | 新文档义务 `NOT_RUN`，无绑定结果行，文档 worker 和业务执行均为 0。 |
| 修改托管内核的独立副本 | FAIL/1 | wheel 的 `ark init --upgrade` 明确拒绝 `hack/ai/ark.py` 冲突。前后 217 个文件摘要相同，未执行 worker。 |
| 正常副本中的显式升级 | PASS/0 | vendored 内核及托管清单切换到 wheel 内核摘要。原业务回执、人工策略与覆盖映射、脚本及未暂存的文档冲突都保留，Git HEAD 不变。 |
| wheel 只读索引，首个文档运行前 | PASS/0 | `event-order` 能力候选实际为 `STALE`，当前输入未全量绑定，`REQ-ORDER-002` 仍缺可归属用例。查询未写文件，也未启动 worker。 |
| wheel 执行同一文档冲突 | FAIL/1 | `documents-d2d401e8d532`，`verify-subscriber-contract` 实跑一次，实际读到 `stable` 与 `reversed`。 |
| wheel 执行修正后的文档 | PASS/0 | 新 run `documents-b2bde3ee0e2c`，两条登记路径命中而同一 worker 仍只执行一次，两份输入均为 `documented-stable`。 |

两次 wheel 文档验证都运行 `ark check --base bb3cba58a655b79f6fb47b5697028efad8cb4ca9`，业务执行数为 0。证据绑定宿主策略、命令、两个文档、比较提交和日志。红、绿输入 SHA-256 各为 `95105d164060926ae2c988b52190b3505e8de20895faf7eaf16b741c7cb698c5` 和 `3212f3ec6922dd76551d49af343b250db8a3ee42e04548eb189df0d61439b2fd`。

## 复跑

使用包含两个固定 Git 对象的检出、本地 Python wheel 构建工具、已核验的 OpenSpec 2.0.0 和 npm 下载缓存。缓存仅带 `_cacache`，由离线 npx 重建工作目录，不复制旧 `_npx` 安装。wheel 用 `pip wheel --no-index --no-deps --no-build-isolation` 构建，再用 `pip install --no-index --no-deps` 安装。

```sh
python3 -B tools/qualify_i5_document_routing_upgrade.py --target wheel \
  --openspec /path/to/openspec --npm-cache /path/to/download-cache \
  --work /path/to/new-scratch
```

[复跑驱动](../../tools/qualify_i5_document_routing_upgrade.py)保存原始命令、退出码、绑定输入和日志、worker 记录及回执摘要。省略 `--target wheel` 可复跑 #100 的 Skill 到 Skill 对照。本轮仅验收 Linux 公开合成消费仓。其他平台、活宿主、正式 I4、完整 I5、CI 及发布为 `NOT_RUN`。
