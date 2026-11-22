# Dispatch service 模块与运行边界

## Purpose

README.md:L1-L4 给出项目名称和 make/check。仓库包含三个独立入口：C relay CLI、Python rotate CLI/API、SQL migration；没有证据表明 relay 调用另外两者，也没有外部服务客户端。Makefile 选择 edge 编译配置。能力映射在 capability-map.json，事实表在 contracts/current-behavior.md。

## Flow

relay 从 main 的命令分支进入 push 或 ids，再扫描 show/start 表，未知输入报错。push 在本地格式化事件文本；ids 读取并推进进程内计数；start 同步打印一次状态，不创建线程。rotate 先判断存在性及字节大小，超过1024才 replace，再 touch；CLI 只把布尔结果变成文本。migration 独立创建 counters 并 seed started，没有调度/连接代码。

构建流是 src/relay.c → cc（C11、Wall、Wextra、EDGE_MODE=1、EDGE_MODE_STRING=edge）→ relay；make check 在已构建文件上执行 tests/smoke.py。make clean 只删除 relay。README 不声明发布、分支、CI 或数据库部署流程。

## State and failure

relay sequence 初始化30，发出旧值再递增，>33即重置30，进程结束即丢失。show/start/ids 忽略额外 CLI 参数；atoi 的无数字输入为0，溢出未约束。stderr 订阅失败不会改变 start 的成功退出码。stdout 并非外部消息 delivery；没有600容量消费者、replace注册、真实 retry。文件轮转会覆盖上一备份，没有锁/rollback；with_suffix 结果同路径（如 app.previous）或不同路径指向同一文件的 hard-link 别名，是显式未推广边界；裸文件名 .previous 无 suffix，普通情形移动到 .previous.previous 后重建空文件。数据库只本地脚本证据，已有不相容表与生产引擎未知。

## Evidence

- src/relay.c:L1-L46：完整入口、状态、表、分支、输出。
- ops/rotate.py:L1-L13：文件操作及 CLI。
- migrations/001.sql:L1-L2：两个 SQL 语句。
- Makefile:L1-L9：实际编译、check、clean。
- tests/smoke.py:L1-L4：子进程 show 及两条完整 assert。
- README.md:L1-L4：原始入口文档。
- .gitignore:L1-L4：原生 relay/cache 忽略及接入工具的局部运行证据忽略。

## Gaps

整个原始仓库已静态阅读；.ai、hack/ai、模板属于接入支持资产，非产品实现。没有新业务实现或测试。自动化原生 smoke 只覆盖 show；其他当前要求缺可重复 assertion。生产数据库、系统特殊文件/并发轮转、atoi 溢出、stdout 写失败不受本轮普通路径保证。OpenSpec CLI 未安装，native setup/validate 未执行；Codex hooks 只有配置证据，无 host trust/loading 证据。
