# startup-reporting

## Purpose

start 的单次连接报告、调用者退出状态、日志与真实执行边界。规范描述可观察结果，生产源码保持原样。CLI 结果中的 \n 表示换行。

## Requirements

### Requirement: REQ-START-001 单次连接报告
Verification: automated
Baseline: docs/baseline/contracts/current-behavior.md
Depends-On: REQ-CLI-001

在输出流可写时，start SHALL 先向 stdout 写 "worker scheduled\n"，然后同步进行一次报告：connected 为 0 时向 stderr 写 "subscribe failed; retry=2000ms\n"；任何非零整数则向 stdout 写 "subscribed\n"。两种分支均返回 0；缺省或无数字的 connected 为 0，解析遵循 REQ-CLI-001。
start SHALL 在这次同步报告后返回，不创建持续 worker、不等待 2000ms、不安排后续 retry；日志中的 worker scheduled 和 retry=2000ms 是文本。stdout/stderr 各自内容确定，但不保证外部合并两个流后的显示顺序。

#### Scenario: START-01 默认未连接
- WHEN 运行 ./relay start
- THEN code=0，stdout="worker scheduled\n"，stderr="subscribe failed; retry=2000ms\n"；进程在本次报告后返回，不建立重试。

#### Scenario: START-02 负数也连接
- WHEN 运行 ./relay start -1
- THEN code=0，stdout="worker scheduled\nsubscribed\n"，stderr=""。

#### Scenario: START-03 非数字视为未连接
- WHEN 运行 ./relay start bad
- THEN code=0，stdout="worker scheduled\n"，stderr="subscribe failed; retry=2000ms\n"。
