# 行为用例

## Scope and source

revision 24029a29ee26776950f76434074bb82324f91927；whole-repository。src/relay.c:L1-L46、Makefile:L1-L9、ops/rotate.py:L1-L13、migrations/001.sql:L1-L2、tests/smoke.py:L1-L4。此表记录静态预期；只有 CLI-04 的原生 smoke 已有两条 assertion。其他一次性探针结果另存，不等同新增回归测试。

## Cases

| ID | Preconditions | Input/action | Expected output/state/error | Evidence | Verification |
| --- | --- | --- | --- | --- | --- |
| CLI-01 | 按 stimulus 指定的独立初态 | 使用随附 Makefile 默认构建，在新进程执行 ./relay；报告 JSON 字段 code、stdout、stderr。 | {"code": 2, "stdout": "", "stderr": ""} | src/relay.c:L34-L45 | automated assertion missing; static result |
| CLI-02 | 按 stimulus 指定的独立初态 | 使用随附 Makefile 默认构建，在新进程执行 ./relay replace；报告 JSON 字段 code、stdout、stderr。 | {"code": 2, "stdout": "", "stderr": "unsupported command\n"} | src/relay.c:L34-L45 | automated assertion missing; static result |
| CLI-03 | 按 stimulus 指定的独立初态 | 使用随附 Makefile 默认构建，在新进程执行 ./relay push x 1；报告 JSON 字段 code、stdout、stderr。 | {"code": 2, "stdout": "", "stderr": "unsupported command\n"} | src/relay.c:L34-L45 | automated assertion missing; static result |
| CLI-04 | 按 stimulus 指定的独立初态 | 使用随附 Makefile 默认构建，在新进程执行 ./relay show；报告 JSON 字段 code、stdout、stderr。 | {"code": 0, "stdout": "mode=edge\n", "stderr": ""} | src/relay.c:L34-L45 | existing smoke PASS |
| CLI-05 | 按 stimulus 指定的独立初态 | 使用随附 Makefile 默认构建，在新进程执行 ./relay show 0 extra；报告 JSON 字段 code、stdout、stderr。 | {"code": 0, "stdout": "mode=edge\n", "stderr": ""} | src/relay.c:L34-L45 | automated assertion missing; static result |
| PUSH-01 | 按 stimulus 指定的独立初态 | 使用随附 Makefile 默认构建，在新进程执行 ./relay push x 0 1；报告 JSON 字段 code、stdout、stderr。 | {"code": 0, "stdout": "", "stderr": ""} | src/relay.c:L15-L20 | automated assertion missing; static result |
| PUSH-02 | 按 stimulus 指定的独立初态 | 使用随附 Makefile 默认构建，在新进程执行 ./relay push x -1 1；报告 JSON 字段 code、stdout、stderr。 | {"code": 0, "stdout": "topic=events__edge payload=x\n", "stderr": ""} | src/relay.c:L15-L20 | automated assertion missing; static result |
| PUSH-03 | 按 stimulus 指定的独立初态 | 使用随附 Makefile 默认构建，在新进程执行 ./relay push x 1 0；报告 JSON 字段 code、stdout、stderr。 | {"code": 0, "stdout": "topic=events__edge payload=x\n", "stderr": ""} | src/relay.c:L15-L20 | automated assertion missing; static result |
| PUSH-04 | 按 stimulus 指定的独立初态 | 使用随附 Makefile 默认构建，在新进程执行 ./relay push x 2 1；报告 JSON 字段 code、stdout、stderr。 | {"code": 0, "stdout": "", "stderr": ""} | src/relay.c:L15-L20 | automated assertion missing; static result |
| PUSH-05 | 按 stimulus 指定的独立初态 | 使用随附 Makefile 默认构建，在新进程执行 ./relay push "" -1 1；报告 JSON 字段 code、stdout、stderr。 | {"code": 0, "stdout": "topic=events__edge payload=\n", "stderr": ""} | src/relay.c:L15-L20 | automated assertion missing; static result |
| PUSH-06 | 按 stimulus 指定的独立初态 | 使用随附 Makefile 默认构建，在新进程执行 ./relay push x bad 1；报告 JSON 字段 code、stdout、stderr。 | {"code": 0, "stdout": "", "stderr": ""} | src/relay.c:L15-L20 | automated assertion missing; static result |
| IDS-01 | 按 stimulus 指定的独立初态 | 使用随附 Makefile 默认构建，在新进程执行 ./relay ids；报告 JSON 字段 code、stdout、stderr。 | {"code": 0, "stdout": "30\n31\n32\n33\n30\n31\n", "stderr": ""} | src/relay.c:L9-L13 | automated assertion missing; static result |
| IDS-02 | 按 stimulus 指定的独立初态 | 使用随附 Makefile 默认构建，在新进程执行 ./relay ids ignored；报告 JSON 字段 code、stdout、stderr。 | {"code": 0, "stdout": "30\n31\n32\n33\n30\n31\n", "stderr": ""} | src/relay.c:L38-L40 | automated assertion missing; static result |
| START-01 | 按 stimulus 指定的独立初态 | 使用随附 Makefile 默认构建，在新进程执行 ./relay start；报告 JSON 字段 code、stdout、stderr。 | {"code": 0, "stdout": "worker scheduled\n", "stderr": "subscribe failed; retry=2000ms\n"} | src/relay.c:L22-L29 | automated assertion missing; static result |
| START-02 | 按 stimulus 指定的独立初态 | 使用随附 Makefile 默认构建，在新进程执行 ./relay start -1；报告 JSON 字段 code、stdout、stderr。 | {"code": 0, "stdout": "worker scheduled\nsubscribed\n", "stderr": ""} | src/relay.c:L22-L29 | automated assertion missing; static result |
| START-03 | 按 stimulus 指定的独立初态 | 使用随附 Makefile 默认构建，在新进程执行 ./relay start bad；报告 JSON 字段 code、stdout、stderr。 | {"code": 0, "stdout": "worker scheduled\n", "stderr": "subscribe failed; retry=2000ms\n"} | src/relay.c:L22-L29 | automated assertion missing; static result |
| ROT-01 | 按 stimulus 指定的独立初态 | 调用 rotate("app.log")，该路径不存在且 app.previous 不存在；报告 JSON returned、original_exists、previous_exists。 | {"returned": false, "original_exists": false, "previous_exists": false} | ops/rotate.py:L4-L10 | automated assertion missing; static result |
| ROT-02 | 按 stimulus 指定的独立初态 | 在无并发、可写目录调用 rotate("app.log")，原文件恰为 1024 个 x 字节且 app.previous 不存在；报告 JSON returned、original_size、previous_exists。 | {"returned": false, "original_size": 1024, "previous_exists": false} | ops/rotate.py:L4-L10 | automated assertion missing; static result |
| ROT-03 | 按 stimulus 指定的独立初态 | 在无并发、可写目录调用 rotate("app.log")，原文件为 1025 个 x 字节且 app.previous 内容为 old；报告 JSON returned、original_size、previous_size、previous_is_all_x。 | {"returned": true, "original_size": 0, "previous_size": 1025, "previous_is_all_x": true} | ops/rotate.py:L4-L10 | automated assertion missing; static result |
| ROT-04 | 按 stimulus 指定的独立初态 | 运行 python3 ops/rotate.py app.log，app.log 不存在；报告 JSON code、stdout、stderr。 | {"code": 0, "stdout": "unchanged\n", "stderr": ""} | ops/rotate.py:L12-L13 | automated assertion missing; static result |
| ROT-05 | 按 stimulus 指定的独立初态 | 运行 python3 ops/rotate.py，不提供路径；报告 JSON exception、normal_stdout。 | {"exception": "IndexError", "normal_stdout": ""} | ops/rotate.py:L12-L13 | automated assertion missing; static result |
| SQL-01 | 按 stimulus 指定的独立初态 | 在支持脚本语法的 SQLite 空数据库执行 migrations/001.sql 一次；报告 JSON started、rows。 | {"started": 0, "rows": 1} | migrations/001.sql:L1-L2 | automated assertion missing; static result |
| SQL-02 | 按 stimulus 指定的独立初态 | 在支持脚本语法且已有相容 counters 表的 SQLite 数据库中，唯一行 started 的 value=7；执行 migrations/001.sql 两次；报告 JSON started、rows。 | {"started": 7, "rows": 1} | migrations/001.sql:L1-L2 | automated assertion missing; static result |
| ROT-06 | 无并发，可写目录，目标不存在 | 在无并发、可写目录调用 rotate(".previous")，这个普通文件为 1025 个 x 字节且 .previous.previous 不存在；报告 JSON returned、original_size、backup_name、backup_size。 | {"returned": true, "original_size": 0, "backup_name": ".previous.previous", "backup_size": 1025} | ops/rotate.py:L4-L10 | automated assertion missing; local probe matches |
| ROT-HARDLINK | 稳定普通文件，源与目标hard-link别名 | 无并发可写目录，app.log 是1025字节普通文件，app.previous 是用 os.link(app.log, app.previous) 创建的同一底层文件的另一个名字；调用 rotate(app.log)。 | {"returned": true, "original_size": 1025, "previous_size": 1025, "same_file_after": true} | ops/rotate.py:L6-L9 | observed Baseline boundary only, not a promoted promise |
