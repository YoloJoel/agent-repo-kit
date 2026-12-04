# I5 路径触发文档义务的旧版升级复验

本轮验证 [I5 的旧记录与新义务门槛](https://github.com/YoloJoel/agent-repo-kit/blob/f70e2d7cfc02e0098364038818bd4d1f46da8055/docs/iterations/engineering-evolution.md#L76)中的一个具体切片。选择 [REQ-WORKFLOW-013](../../openspec/specs/toolkit/spec.md#requirement-req-workflow-013-path-triggered-project-document-checks) 的显式 `also_on_paths` 登记。临时无远端消费仓的 required 命令比较发布者与订阅者文档，双方都是声明输入。无需模型或宿主会话。

| 已有验收 | 本轮区别 |
| --- | --- |
| [#67](https://github.com/YoloJoel/agent-repo-kit/pull/67) | 验证当前文档路由和真实执行。缺少固定发布 pin 上的旧业务 PASS、明确未执行的新义务和显式升级对照。 |
| [#73](https://github.com/YoloJoel/agent-repo-kit/pull/73)、[#74](https://github.com/YoloJoel/agent-repo-kit/pull/74) | 以同一旧 pin 实跑性能义务、缺源和相对预算。#73 已有自定义 evidence 路径。本轮的新义务为文档路由。 |
| [#84](https://github.com/YoloJoel/agent-repo-kit/pull/84) | 验证从 0.1.0 源构建 wheel 的跨代升级及新 Change。没有覆盖同一旧 Skill pin 上的文档路由。 |
| [#92](https://github.com/YoloJoel/agent-repo-kit/pull/92)、[#94](https://github.com/YoloJoel/agent-repo-kit/pull/94) | 验证共享输入归属和可选诊断附件。本轮要求实际执行独立的 required 命令。 |

## 安装身份

实际入口为离线 `npx skills@1.8.1 add … --skill '*' -a codex --copy --yes` 安装后的 `initialize-repo`，随后使用消费仓 vendored CLI。两端安装目录逐文件核对 Git 固定对象，初始化后回读 CLI 版本和内核。旧 SHA 取自现行 Marketplace 清单的官方 Git pin。实验未运行 Claude Marketplace 宿主安装。

| 端点 | Kit commit | CLI 版本 | vendored 内核 SHA-256 |
| --- | --- | --- | --- |
| 旧 Skill | `ed21df0fa4ec8c8f4e177bb67cd83b999217fdad` | `0.4.0-rc.13` | `33ecf46319adbe46df4dbd443104bdf1c146a7cfc65956c0ee05dc3334ba5d46` |
| 当前 Skill | [#99 合并提交](https://github.com/YoloJoel/agent-repo-kit/commit/f70e2d7cfc02e0098364038818bd4d1f46da8055) | `0.4.0-rc.13` | `358b8f3c638cfe54eb6fe65fbc66371f1c7138c74d8b0e36c51ba31cf862a0d9` |

## 资格结果

先在旧消费仓真实运行 `ark baseline verify`。随后提交新命令和精确路径作为受审比较基线 `53de0eb062a23ab838d51561ec5b57d43de5ef05`，再只更改订阅者文本。旧内核、升级后的同字节负例及修正后正例均通过 `ark check --base` 指向该比较基线。升级前后所声明的两份文档、命令、策略和业务源码字节保持一致，保留未暂存的冲突。

| 场景 | CLI 结果 | 实际资格与证据 |
| --- | --- | --- |
| 旧业务历史 | PASS/0 | 真实执行一项原业务断言 `preserved-event-order`，run `20261204T093134-6f700713`。该次报告只涵盖该项。 |
| 旧内核接到新义务 | PASS/0 | 新义务 `NOT_RUN`。旧版没有该路由的结果行，worker 未执行，业务执行数也为 0。只有旧协议的命令结果和已核验的旧业务历史。 |
| 当前内核，同字节冲突 | FAIL/1 | 匹配 `manual/subscriber.md`，实跑一次，run `documents-20c4c4da7629`。日志分别读到 `stable` 和 `reversed`。 |
| 当前内核，修正后 | PASS/0 | 两个已登记路径各自命中，同一 required 命令仍只实跑一次。run `documents-db0f853604b4`，两份文档均为 `documented-stable`。 |

当前两次文档执行分别绑定比较提交、命令、策略及两份输入。输入 SHA-256 分别为 `225e59099355d27ef7d8bc050e4edb7cffc95fa28cd5682896d36162b4a73589` 和 `98c7b36764599ac506e30cfe145be29765fefcf05d9e3efe69390a4a0b4eeb05`。独立 worker 日志记录各自 run ID，且两次业务执行数均为 0。验收从当次已绑定的文档运行判断新义务。旧业务 run 的结果、输入、用例原件与日志四份文件在升级及重跑后逐字回读，仍为原用例历史 PASS。

## 复跑

用包含两个固定 Kit 对象的 Git 检出、Node/npm、缓存了 `skills@1.8.1` 的离线 npm 缓存及已核验的 OpenSpec 2.0.0。夹具使用 Git 的普通文件比较，OpenSpec 只作版本核对。

```bash
python3 -B tools/qualify_i5_document_routing_upgrade.py \
  --kit /path/to/kit \
  --openspec /path/to/openspec \
  --npm-cache /path/to/offline-npm-cache \
  --work /path/to/new-scratch
```

[复跑驱动](../../tools/qualify_i5_document_routing_upgrade.py)在指定临时目录保存命令、实际退出码、安装摘要、合成基线、三次文档检查证据和历史报告。此切片仅含 Linux Skill/vendored。wheel、其他平台、活宿主、正式 I4、完整 I5、CI、实际归档和发布未执行，发布资格保持 `FAIL_DO_NOT_PROMOTE`。
