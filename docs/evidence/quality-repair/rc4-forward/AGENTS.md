<!-- agent-repo-kit:start -->
# AGENTS.md — AI 工程规则入口

使用用户的语言。本文件是项目入口；详细流程以工程规范为准。

## 1. 项目定位与技术栈
Dispatch service：一个用于输出 dispatch 状态/事件的 relay CLI，附带独立的日志轮转工具与 counters migration。未发现网络 dispatch 客户端。

C（Makefile 默认 -std=c11 -Wall -Wextra）、Python 标准库、SQL。实际工具：GCC 14.2.0、GNU Make 4.4.1、Python 3.12.14，Linux x86_64；仓库未锁定这些版本。

## 2. 架构约束
保持命令分派、global>=0 优先级、enabled==1、ID 30..33 回绕及轮转 >1024 字节阈值。启动日志不证明 worker/retry；600 和 replace 无有效消费者。普通文件轮转不保证并发/原子恢复。

## 3. 资产导航
| 资产 | 位置 |
| --- | --- |
| 当前规格 | `openspec/specs` |
| 变更 | `openspec/changes` |
| 决策 | `docs/adr` |
| 源码基线 | `docs/baseline` |
| 工程规范 | `docs/engineering-standard.md` |
| 项目上下文 | `docs/project-context.md` |
| 检查入口 | `hack/ai/ark.py` |

## 4. 代码与模块边界
src/relay.c 是单次 relay CLI；ops/rotate.py 独立维护日志；migrations/001.sql 独立初始化 counters；tests/smoke.py 只检查 show；Makefile 选择 edge 构建。

## 5. 工程命令
- `build`: `make` (command; 实际执行结果另行记录)
- `smoke`: `{python} tests/smoke.py` (command; 实际执行结果另行记录)

## 6. 开发流程
原生入口为 make、make check、make clean。接入仅补知识与配置；可观察行为变更维护同一 openspec/changes Change、Spec/任务/验证，涉及并发/数据模型/接口需 Design，长期架构决策需 ADR；OpenSpec、Superpowers 和直接请求采用同一规则。仓库未声明分支、发布和部署流程。

## 7. 规则优先级
显式用户指令优先；当前 Spec 约束行为、被接受 ADR 约束决定，工程标准约束过程，本入口提供导航；源码冲突记入单一 questions.json，不伪造历史批准。

通过 OpenSpec、Superpowers 或普通对话开发时，沿用同一 Change、当前规格、ADR 与仓内检查。见 `hack/ai/assets/engineering-standard.md` 的跨工具流程；交付前运行 `python hack/ai/ark.py check`。
<!-- agent-repo-kit:end -->
