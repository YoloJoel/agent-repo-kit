# counters-migration

## Purpose

counters 表结构、started seed、重复迁移不覆盖已有计数。规范描述可观察结果，生产源码保持原样。CLI 结果中的 \n 表示换行。

## Requirements

### Requirement: REQ-SQL-001 counters 初始化与保留
Verification: automated
Baseline: docs/baseline/contracts/current-behavior.md

在支持脚本语法的数据库上执行 migration 时，若 counters 表不存在，脚本 SHALL 创建 name TEXT PRIMARY KEY、value INTEGER NOT NULL DEFAULT 0 的表；已有相容表则保持原结构。脚本 SHALL 插入 name="started"、value=0 的行；若 name="started" 已冲突则不改变既有行，重复执行不重置其 value。
脚本没有数据库连接/runner、显式事务、rollback 或自动升级已有不相容表的保证。SQLite 是本轮可用的局部语法观察环境，部署数据库及版本未声明。

#### Scenario: SQL-01 新库 seed
- WHEN 在支持该脚本语法的 SQLite 空数据库执行 migrations/001.sql 一次
- THEN started=0，rows=1。

#### Scenario: SQL-02 重复迁移保留计数
- WHEN 在支持该脚本语法、已有相容 counters 表的 SQLite 数据库中，唯一行 started 的 value=7；执行 migrations/001.sql 两次
- THEN started=7，rows=1。
