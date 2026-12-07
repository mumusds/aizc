# T029 第 4 片（第 3 子片第 3 部分前一块，4c-3a）审核记录

Codex（GPT-6.2-Astra，只读，effort xhigh）审核 `8b4627e...HEAD`（4c-2b 的最后一个提交）。审核合同 `reports/runtime/t029-4c3a-mutants/contract-<轮>.txt`，含拆分、本部分的取舍、OpenAPI `AIProvider` 两个字段的原文、T029 的验收与 ADR-036 第 6 条“结果”“写回”的原文。

本部分的改动（ADR-036 第 6 条：“`AIProvider.healthy` 与 `last_checked_at` 只在 `probe` 的指纹等于条目当前的指纹时才给出，否则为 null”）：
- `backend/app/api/ai_settings.py`：`READ_SETTINGS` 对每个条目多取一列 `probe`（`PROBED`）：`capabilities.probe` 合乎写回写下的形状（与写回共用 `probe.WRITTEN_RESULT`）时，由数据库把检查时间换到 UTC。UTC 年份在 1 到 9999 之间（Python 的 `datetime` 表示得了）时，只取 `healthy`、UTC 的检查时间与 `version` 三项；否则为 null。`_probed` 在版本不等于条目当前的指纹时给出两个 null，与从未探测一样。setAISettings 的响应走同一个 `read_settings`。
- 测试（`tests/security/test_ai_probe_api.py`）：十三种已存的形状，以及改价格之后结果不再显示；T029 的整体验收：testAIProvider 入队一个 remote 替身条目的探测，worker 用替身完成，收据的 `status_url` 显示 succeeded，替身被调用一次，条目显示正常，检查时间等于运行记下的时间。

审核之前：变异 `spec1.json`（5 个，在 `0920a3a` 上跑）全部被抓到（`batch1/mutants.log`，SHA-256 `bfde41c7d18940b4e25aad284f3f4eb22d841866a46578ddfa7fd02f57bd875b`）：
- 不核对版本；
- 不核对形状；
- 不换到 UTC；
- 年份溢出时抛出；
- 一律不显示。

回归命令在 `0920a3a` 上退出码 0，1781 个通过（`regress-r0.log`，SHA-256 `ca5e6da0c9b7f287bdb12b276b2ec6f58ae22918093b4ed54d6eee051b7d525d`）。

## 第 1 轮（两遍）

审核 `8b4627e..0920a3a`，合同 `contract-1.txt`。两遍的结果都是 0 高 3 中，三条相同：
- `reports/runtime/codex-review-20261205T133759Z-r1.cmqxkd/review.json`（SHA-256 `225f4c866d9e7a1a0da7a75f4ec4a944955330c7af3c7addc5931fa72dd5dc89`）
- `reports/runtime/codex-review-20261205T133826Z-r1.VHFFzw/review.json`（SHA-256 `c1c46d0dad4f533e27aefdd39ba4576eaa6cc4e42b4a7505370ef1290d1ed4fc`）

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R1-01 | 中 | `10000-01-01T00:30:00+01:00` 与 `9999-12-31T23:30:00Z` 是同一时刻，`_probed` 先按原文解析，五位年份在换到 UTC 之前就失败，同一次探测随写下的偏移不同而显示或不显示 | 成立 | 由数据库换到 UTC 再按 UTC 年份判断；用例：两种写法都显示正常、时间相同；`0001-01-01T00:00:00+14:00`（UTC 下是公元前）不显示 |
| R1-02 | 中 | 整个 `probe` 对象送进 `json_agg`，额外的键（例如超过 Python 整数解码位数上限的数）在核对版本之前就被解码，一个条目就能让整个工作区的 getAISettings 与 setAISettings 失败 | 成立 | 形状核对通过后只取 `healthy`、UTC 的检查时间与 `version` 三项；用例：带一个 5000 位整数的额外键，读取与随后的保存都正常 |
| R1-03 | 中 | 时区偏移的用例按绝对时刻比较，响应原样带 `+05:30` 也通过，测不出“以 UTC 给出”的约定 | 成立 | `shown` 对每个非空的时间断言 `utcoffset()` 为 0 |

修复在 `a8377ae`。撤销这些修复的变异（`spec2.json`，3 个，在 `a8377ae` 上跑）全部被抓到（`batch2/mutants.log`，SHA-256 `6ae104b2d15965a86396dacd1747d1de534c5142b19412e64930e83c74d67ea6`）：
- 整个 `probe` 照旧送出；
- 不限年份；
- 不标 UTC。

## 第 2 轮

审核 `8b4627e..a8377ae`，合同 `contract-2.txt`（第 1 轮之后按实现更新了 `PROBED` 的说明）。结果 `reports/runtime/codex-review-20261205T134611Z-r2.1X68tN/review.json`（SHA-256 `1f2b4cdacc3d44e8a9803c7dc108c7653d31095f557121859c8beccf0b6dcb57`）：通过，没有问题。

回归命令在 `a8377ae` 上退出码 0，1784 个通过（`regress-r1.log`，SHA-256 `42e97f1fb2dea9620cc998647aabcc184472e529fe298eff28188a399cd86891`）。

## 结论

第 2 轮通过（高、中级 3、0）。最后受审的提交是 `a8377ae`，之后只有本记录、README 与 `.ai/state.json` 的提交。4c-3a 叠在 4c-2b 上，4c-2b 叠在 4c-2a（PR #75）上，依次合并。
