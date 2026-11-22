# Dispatch service 当前行为证据

## Source version and evidence

原始 revision：24029a29ee26776950f76434074bb82324f91927。生产实现和已有 smoke 不作修改。以下事实先于 Spec 写入；完整原始文件 SHA256 与执行环境见 runtime-evidence.json。`src/relay.c:L1-L46`、`Makefile:L1-L9`、`ops/rotate.py:L1-L13`、`migrations/001.sql:L1-L2`、`tests/smoke.py:L1-L4` 为全部行为和调用证据。

## Inputs and outputs

| Trigger / condition | 实际结果与副作用 | 决定性表达式及调用 | 反例 | 处置 / assertion |
| --- | --- | --- | --- | --- |
| CLI 无命令 / 未知命令 / push 参数个数不符 | 无命令静默 code=2；后两者 stderr unsupported command\n、code=2 | main argc<2；push 仅 argc==5；表只有 show/start，另有 ids；src/relay.c:L33-L45 | replace 常量并未注册 | 保留；无 assertion |
| show，Makefile 默认构建 | stdout mode=edge\n，code=0 | Makefile:L5 宏 EDGE_MODE_STRING；src/relay.c:L32-L43 | 不能按 #ifndef EDGE_MODE 的 0 推断默认 server | 保留；tests/smoke.py:L2-L4 仅检查 code/stdout |
| push value global local | global>=0 则取 global，否则 local；仅结果恰为 1 输出 topic=events__edge payload=<原值>\n；其他静默；均 code=0 | src/relay.c:L15-L20、L36-L37；Makefile:L5 | global=0/local=1 静默；global=2 也静默；空字符串仍输出 | 保留；无 assertion |
| CLI 数字参数 | atoi 接受前导空白、符号、数字前缀；无数字得 0；不提供 start 参数得 0 | src/relay.c:L37、L43 | bad 不是参数错误，而是 0 | 保留 int 可表示范围；溢出不作保证 |
| ids 新进程 | 六行 30,31,32,33,30,31；下一个进程再从 30 | src/relay.c:L9-L13 先保存 sequence++，>33 后重置；L38-L40 | 不是 30..32，也没有跨进程唯一性 | 保留；无 assertion |
| start connected=0 / 非零 | 先调用 puts(worker scheduled)，同步 poll_once；零在 stderr 写 subscribe failed; retry=2000ms，非零 stdout subscribed；start 始终返回 0 | src/relay.c:L22-L29、L43 | 日志不建立真实 worker、2000ms timer 或 retry；两个输出流无合并显示顺序保证 | 保留单次报告；无 assertion |
| rotate 缺失路径 / 大小<=1024 | False，不创建/移动；恰好1024不轮转 | ops/rotate.py:L4-L10 的 exists and st_size>1024 | 1025 才进入修改 | 保留；无 assertion |
| rotate 普通文件>1024，目标路径不同且目标不存在或是不同底层文件 | Path.with_suffix(.previous) 替换最后扩展名；replace 覆盖已有目标，再 touch 重建空原文件，True | ops/rotate.py:L6-L9 | app.log -> app.previous，非 app.log.previous；覆盖已有备份 | 保留稳定可写目录、源与目标非同一底层文件的普通文件条件；无 assertion |
| rotate/CLI 失败 | 不捕获 stat/replace/touch 异常；replace 成功后 touch 失败不会回滚；CLI 缺 sys.argv[1] 为 IndexError，没有正常结果行 | ops/rotate.py:L6-L13 | 不能承诺原子交易或自动恢复 | 记录可见失败；无 assertion |
| rotate 的 with_suffix(.previous) 结果等于源路径，例如 app.previous（Path.suffix 恰为 .previous） | source=destination，同路径 replace 后 touch，原内容未清空但 True；mtime 可改变 | ops/rotate.py:L7-L9 | 大文件 app.previous 不会得到空新文件；文件名恰为 .previous 则 suffix 为空，目标是 .previous.previous，并非同路径 | 已观察的危险边界，保留 Baseline/问题，不推广为普通文件轮转承诺 |
| rotate 名字恰为 .previous，1025 字节，备份不存在 | suffix 为空，移动至 .previous.previous，原路径空文件，True | ops/rotate.py:L6-L9；Path.with_suffix 消费点与实际探针 | 与 app.previous 的同路径情形不同 | 普通文件承诺，ROT-06；无 assertion |
| rotate app.log 与 app.previous 是同一文件的两个 hard links，1025 字节 | 两路径不同但 replace 自指同一底层文件而成功无操作；touch 不截断，True，两个路径均仍1025字节 | ops/rotate.py:L6-L9；AUD-001 的隔离实际探针 | 不同 pathname 不等于不同文件对象 | 危险边界留 Baseline/ROTATE-001；不推广空文件保证 |
| SQL 首次 / 重复执行 | CREATE TABLE IF NOT EXISTS counters(name TEXT PRIMARY KEY,value INTEGER NOT NULL DEFAULT 0)；INSERT started=0，name 冲突 DO NOTHING | migrations/001.sql:L1-L2 | 已有 started=7 仍是7；已有错误表结构不被修复 | 保留相容数据库前提；部署引擎未知；无 assertion |
| 构建 / clean / check | 默认 C11 Wall Wextra，edge 两宏；make check 运行唯一 Python smoke；clean 删除 relay | Makefile:L1-L9；.gitignore:L1-L4 | 编译成功不等于所有行为测试通过 | supporting，实际执行另存 |

## Timing and failure

relay 为单进程单次 CLI，退出后 sequence 消失；没有网络发送、队列、真实订阅、持久 worker、定时器、数据库调用或信号处理。`outbound_command="replace"` 和 `DECLARED_QUEUE_CAPACITY=600` 均为无消费者定义；容量、投递、确认、持久化、重试均不作保证。null push 分支在现有 argc==5 的 argv 路径不可达，只作内部防御观察。文件轮转没有锁或 rollback，不保证并发安全、权限/ownership 保留、崩溃恢复。SQL 脚本没有显式 transaction、runner、升级/降级编排；数据库生产版本未知。

## Compatibility and promotion

本轮按用户要求保留源码可达行为，Codex 负责源证据审阅，不代表人类 ADR 批准。当前规范仅推广有明确输入/结果的 CLI、push、IDs、start、普通文件轮转、CLI 错误传播、相容数据库 migration。无消费者定义、with_suffix 同路径或 hard-link 别名异常、数值溢出、并发/部署假设不提升为新保证。单一问题来源：docs/baseline/questions.json。现有 smoke 只证明 show 的退出状态和标准输出；其他自动化 assertion 缺口保持 PENDING。
