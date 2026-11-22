# event-emission

## Purpose

global/local 优先级、严格 enabled==1、stdout topic/payload。规范描述可观察结果，生产源码保持原样。CLI 结果中的 \n 表示换行。

## Requirements

### Requirement: REQ-PUSH-001 规则优先级及事件输出
Verification: automated
Baseline: docs/baseline/contracts/current-behavior.md
Depends-On: REQ-CLI-001

在随附 Makefile 默认构建、标准输出可写时，有效 push SHALL 在 global>=0 时选 global，否则选 local；只有选中值恰为 1 才向 stdout 写 "topic=events__edge payload=<value>\n"，其他值不写输出。两种分支均返回 0，stderr 为空。
value SHALL 作为单个 argv 字符串原样插入 payload，允许空字符串且不转义其中字符；此操作只证明本地 stdout 写入，不承诺消息代理投递、队列容量、确认或持久化。数字解析与参数个数遵循 REQ-CLI-001。

#### Scenario: PUSH-01 global 禁用压过 local
- WHEN 运行 ./relay push x 0 1
- THEN code=0，stdout=""，stderr=""。

#### Scenario: PUSH-02 负 global 委托 local
- WHEN 运行 ./relay push x -1 1
- THEN code=0，stdout="topic=events__edge payload=x\n"，stderr=""。

#### Scenario: PUSH-03 global 启用压过 local
- WHEN 运行 ./relay push x 1 0
- THEN code=0，stdout="topic=events__edge payload=x\n"，stderr=""。

#### Scenario: PUSH-04 非一正数不启用
- WHEN 运行 ./relay push x 2 1
- THEN code=0，stdout=""，stderr=""。

#### Scenario: PUSH-05 空 payload
- WHEN 运行 ./relay push "" -1 1
- THEN code=0，stdout="topic=events__edge payload=\n"，stderr=""。

#### Scenario: PUSH-06 非数字 global
- WHEN 运行 ./relay push x bad 1
- THEN code=0，stdout=""，stderr=""。
