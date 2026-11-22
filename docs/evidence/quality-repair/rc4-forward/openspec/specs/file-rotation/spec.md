# file-rotation

## Purpose

按字节阈值移动日志、重建原路径、CLI 输出及失败传播。规范描述可观察结果，生产源码保持原样。CLI 结果中的 \n 表示换行。

## Requirements

### Requirement: REQ-ROTATE-001 普通文件阈值轮转
Verification: automated
Baseline: docs/baseline/contracts/current-behavior.md

对不存在的路径或大小不超过 1024 字节的文件，rotate SHALL 返回 false，不创建备份或新原文件，已有内容保持不变；恰好 1024 字节不轮转。
对大小超过 1024 字节的普通文件，在目录可写、没有并发修改、所有文件操作成功、源路径与备份路径不同，且备份路径不存在或与源路径指向不同底层文件（不是同一文件的 hard links）的前提下，rotate SHALL 将文件移动至把最后扩展名替换为 .previous 的路径（无扩展名则添加 .previous），覆盖已有目标文件，再在原路径创建空文件并返回 true；例如 app.log 对应 app.previous；文件名恰为 .previous 没有扩展名，目标是 .previous.previous。
rotate SHALL 传播文件系统操作异常，不执行回滚；若移动已成功而重建原路径失败，则备份已保存原内容、原路径可能缺失。with_suffix(.previous) 产生同一路径（例如 app.previous）、源与目标为同一底层文件的 hard-link 别名、目录、符号链接和并发修改不在普通文件清空承诺范围；不保证锁、原权限继承、崩溃恢复或多次备份。

#### Scenario: ROT-01 缺失文件
- WHEN 调用 rotate("app.log")，app.log 与 app.previous 都不存在
- THEN returned=false，original_exists=false，previous_exists=false。

#### Scenario: ROT-02 等于阈值
- WHEN 无并发且目录可写，app.log 恰为 1024 个 x 字节，app.previous 不存在；调用 rotate("app.log")
- THEN returned=false，original_size=1024，previous_exists=false。

#### Scenario: ROT-03 超过阈值并覆盖备份
- WHEN 无并发且目录可写，app.log 为 1025 个 x 字节，app.previous 内容为 old；调用 rotate("app.log")
- THEN returned=true，original_size=0，previous_size=1025，previous_is_all_x=true。

#### Scenario: ROT-06 裸 dotfile 没有扩展名
- WHEN 无并发且目录可写，普通文件 .previous 为 1025 个 x 字节，.previous.previous 不存在；调用 rotate(".previous")
- THEN returned=true，original_size=0，backup_name=".previous.previous"，backup_size=1025。

### Requirement: REQ-ROTATE-002 轮转 CLI 结果和错误
Verification: automated
Baseline: docs/baseline/contracts/current-behavior.md
Depends-On: REQ-ROTATE-001

轮转 CLI SHALL 以第一个参数作为 rotate 的路径，忽略其余参数；rotate 正常返回 true 时 stdout 为 "rotated\n"，false 时为 "unchanged\n"，两者正常退出 0、stderr 为空。文件效果遵循 REQ-ROTATE-001。
未提供路径时 CLI SHALL 抛出未捕获的 IndexError；rotate 抛出的异常同样向外传播，两者都不输出 rotated/unchanged 正常结果行。

#### Scenario: ROT-04 CLI 未改变
- WHEN 运行 python3 ops/rotate.py app.log，app.log 不存在
- THEN code=0，stdout="unchanged\n"，stderr=""。

#### Scenario: ROT-05 CLI 缺少路径
- WHEN 运行 python3 ops/rotate.py，不提供路径
- THEN 抛出未捕获的 IndexError；normal_stdout=""，没有正常结果行。
