# cli-dispatch

## Purpose

命令选择、参数数量、show 模式和拒绝路径。规范描述可观察结果，生产源码保持原样。CLI 结果中的 \n 表示换行。

## Requirements

### Requirement: REQ-CLI-001 命令入口
Verification: automated
Baseline: docs/baseline/contracts/current-behavior.md

CLI SHALL 识别 push、ids、show、start 四个命令名，大小写精确匹配；replace 不在命令集合。无命令时返回 2，stdout 和 stderr 都为空。
push SHALL 只接受三个后续参数 value、global、local；缺少或多出参数，以及任何未知命令，均在 stderr 输出 "unsupported command\n"、stdout 为空并返回 2。ids、show、start 接受额外参数；ids 忽略全部额外参数，show/start 只取第一个额外参数作整数解释，缺省为 0。
数字参数 SHALL 按 C atoi 规则在 int 可表示范围内解释：跳过前导空白和可选正负号，读取数字前缀，无数字则为 0；溢出不在保证范围。

#### Scenario: CLI-01 无命令
- WHEN 运行 ./relay，不提供命令
- THEN code=2，stdout=""，stderr=""。

#### Scenario: CLI-02 未注册 replace
- WHEN 运行 ./relay replace
- THEN code=2，stdout=""，stderr="unsupported command\n"。

#### Scenario: CLI-03 push 少一个参数
- WHEN 运行 ./relay push x 1
- THEN code=2，stdout=""，stderr="unsupported command\n"。

### Requirement: REQ-CLI-002 默认 edge 模式
Verification: automated
Baseline: docs/baseline/contracts/current-behavior.md

在随附 Makefile 默认构建、标准输出可写时，show SHALL 输出 "mode=edge\n" 并返回 0，stderr 为空；其可表示的数值参数不改变输出，额外参数被忽略。

#### Scenario: CLI-04 默认模式
- WHEN 运行 ./relay show
- THEN code=0，stdout="mode=edge\n"，stderr=""。

#### Scenario: CLI-05 show 多余参数
- WHEN 运行 ./relay show 0 extra
- THEN code=0，stdout="mode=edge\n"，stderr=""。
