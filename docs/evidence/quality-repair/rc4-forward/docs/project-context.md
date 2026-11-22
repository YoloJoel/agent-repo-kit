# Dispatch service 项目上下文

原始 revision：24029a29ee26776950f76434074bb82324f91927。README.md:L1-L4 命名 Dispatch service。实际为独立 relay CLI、文件轮转和 SQL migration；并无三者运行时集成证据。

C 源码 src/relay.c:L1-L46 由 Makefile:L1-L9 用默认 C11/Wall/Wextra 和 edge 两宏构建；Python 标准库脚本 ops/rotate.py:L1-L13 维护文件，migrations/001.sql:L1-L2 建表和 seed。源码/测试根为 src、ops、migrations、tests，Makefile/.gitignore 也是支持输入。SQL 引擎、生产版本、runner、发布/分支规则未声明。

本轮实际执行 make -B、make check、python3 tests/smoke.py，全都退出0；编译有现存 unused outbound_command 警告。测试只启动 show，检查 code=0 和 stdout=mode=edge\n；不代表其他行为通过。环境 GCC 14.2.0、GNU Make 4.4.1、Python 3.12.14、Linux x86_64，未打源码补丁；原始 SHA256、精确 argv/cwd/stdout/stderr 在 docs/baseline/runtime-evidence.json。

当前能力/规范入口见 docs/baseline/README.md；所有未决定事实和验证债务只记 docs/baseline/questions.json。原生 OpenSpec CLI 不在 PATH，native setup/validation NOT_RUN；配置与文件规范仍可维护。Codex hook 文件存在，但 host trust/live loading NOT_VERIFIED；无 CI/remote 配置请求。
