# DEC-CATALOG-003 · 公开 Catalog 的键排序

项目负责人于 2026-12-05 决定，公开合成 Catalog 保留现有 Python 字符串升序。通过新 OpenSpec Change 修正 `REQ-CATALOG-004` 的排序方向。原决策台账无法定位，本记录沿用原 ID 并承接已知处置。 [#11 原审计回执](../evidence/source-first-audit-use.json) · [#99 冲突对照](../evidence/catalog-order-audit.md)

#11 回执原登记台账为 `docs/baseline/questions.json`，登记 SHA-256 为 `ea6ff6a00b69dd52f2c0c73387ed3a4bb710aaca7696a34b5884e43e3e59585e`。可核实该路径与摘要，原文件字节未找回。临时消费仓的 v1 台账是新承接记录。

`keys()` 继续返回新列表。更改返回值不会影响目录。该修订保留已有调用的实际行为，也明确原降序承诺与该行为不相容。本决定只覆盖公开进程内夹具，未发现或重新验收外部调用方。保留 563 字节源码、历史降序失败断言及原报告。其余要求和历史验收按原记录。
