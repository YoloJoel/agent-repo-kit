# identifier-cycle

## Purpose

进程内 ID 递增回绕、固定六次输出和进程重启。规范描述可观察结果，生产源码保持原样。CLI 结果中的 \n 表示换行。

## Requirements

### Requirement: REQ-IDS-001 进程内循环编号
Verification: automated
Baseline: docs/baseline/contracts/current-behavior.md

在新进程且标准输出可写时，ids SHALL 依次输出六行 30、31、32、33、30、31，每行以换行结尾，返回 0，stderr 为空；额外参数不影响结果。编号在同一进程按 30..33 回绕，每个新进程从 30 开始，不提供跨进程持久化或唯一性。

#### Scenario: IDS-01 回绕和六次输出
- WHEN 在新进程运行 ./relay ids
- THEN code=0，stdout="30\n31\n32\n33\n30\n31\n"，stderr=""。

#### Scenario: IDS-02 重启及额外参数
- WHEN 在另一个新进程运行 ./relay ids ignored
- THEN code=0，stdout="30\n31\n32\n33\n30\n31\n"，stderr=""。
