# Dispatch service 接入结果

已完成本轮可访问的默认接入工作；最终整体声明为 **PARTIAL / PENDING**，不代表全部业务已自动化验证。范围仅限 consumer，基于原始提交 `24029a29ee26776950f76434074bb82324f91927`。

| 维度 | 实际结果 |
| --- | --- |
| 实际完成 | 安装仓内 `hack/ai/ark.py`、策略/模板与 Codex hooks 配置；形成项目专属七节 AGENTS、OpenSpec `spec-driven` context/rules、Baseline、当前 Spec 和单一问题记录。未配置 CI。 |
| 语义范围 | 阅读全部 7 个原始输入，覆盖 5 个生产/构建输入、6 项业务能力及构建支持；记录 8 个 Requirement、12 个 behavior unit、全部 11 个 behavior surface。CLI、push、IDs、start、rotate、SQL migration 均纳入。24 个当前 source case 完成独立 Spec-only 预测及同输入源码核对。 |
| 实际执行 | `make`、`make -B`、`make check`、`python3 tests/smoke.py` 通过。原生测试只有一个 `show` smoke、两条 assertion（退出码、stdout）。临时错误 mode 编译产物使同一 smoke 在 stdout assertion 失败，恢复后通过。24 个采样输入本地观察一致，另执行轮转别名/失败边界探针；探针不等于原生回归覆盖。 |

独立审计覆盖 7 个原始输入和 24 个当前产物，完成 source-first 与两次 source-recheck；AUD-001～004 全部 fixed，无新增 open finding。修正内容包括轮转的底层文件身份前提、裸 `.previous` 与扩展名区别、单条 assertion 检测范围及 hard-link 证据说明。三项质量检查均 PASS。

Baseline status/validate/coverage/discovery、当前 readback、audit、OpenSpec 内容审阅及规则检查 PASS；Spec 内容与链接 PASS。`doctor`、`verify --phase structure`、Spec/behavior verification 因七项 Requirement 缺现有 assertion 映射保持 PENDING。`engineering-status` 另提示没有原生 C/C++ 测试源；已执行的测试是 Python 调用 C 二进制。

生产源码、Makefile、README 和既有测试与原提交逐字节一致；新增接入资产，`.gitignore` 仅追加本地运行证据规则。保留现有 unused `outbound_command` 编译警告；错误 mode 实验只替换可重建二进制，已恢复。

剩余条件：七项 Requirement 无现有自动化 assertion，`show` 的 stderr/额外参数也未被原生 smoke 断言。生产 SQL 引擎/版本/runner、发布流程未声明；SQLite 探针不证明生产执行。OpenSpec CLI 缺失，native setup/validation 为 NOT_RUN，PyYAML 配置语法解析通过。hook 手动入口退出 0，host live loading/trust 仍 NOT_VERIFIED。额外尝试 `verify --phase delivery` 因没有 `--change` 返回 FAIL，未执行测试；本轮无候选 Change，原生检查直接执行。

后续行为变更前按 VERIFY-001 补充 characterization/regression；ROTATE-001 保留 hard-link/同路径危险边界的产品选择，SQL-ENGINE-001 保留部署信息缺口。本轮只修正资料，未修复或推广这些源码边界。

证据：[Baseline 导航](baseline/README.md)、[独立审计](baseline/source-audit.json)、[运行环境与原生检查](baseline/runtime-evidence.json)、[探针](baseline/probe-evidence.json)、[smoke 敏感性](baseline/smoke-sensitivity.json)、[配置审阅](baseline/configuration-review.json)、[问题记录](baseline/questions.json)。最终输入绑定声明见 `.ai/runtime/final-onboarding.json`；完整检查输出见 `.ai/runtime/onboarding-validation.json`。声明检查与业务执行分别记录。
