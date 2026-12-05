## MODIFIED Requirements

### Requirement: REQ-CATALOG-004 有序键列表快照
Verification: automated
Baseline: docs/baseline/contracts/catalog.md
The Catalog MUST return a fresh ascending snapshot.
Decision: docs/baseline/preservation.md
keys 必须返回当前键按 Python 字符串升序排列的新列表，修改返回列表必须不改变目录键集合。

#### Scenario: 排序与隔离
- WHEN 依次插入 b、a、A，取得 keys() 后向返回列表添加 x
- THEN 取得列表原始内容为 ["A", "a", "b"]，再次 keys() 仍为 ["A", "a", "b"]
