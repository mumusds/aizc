# T001 第 3 片：端到端测试与证据（审核记录）

审核者 Codex（只读）。这一片只有测试、测试夹具与证据，审核强度 high；规则见 `.claude/skills/codex-review/SKILL.md`。

分支 `agent/t001-e2e`，审核范围是第 2 片（`agent/t001-receipts`，`a0dae44`）之后的改动。范围里还有 ADR-038 分支的提交（#51，另行审核），每轮都请审核者把那部分的意见只放进后续事项。本片自己的文件：

- `tests/e2e/ingest.spec.ts`（新）：中文与英文、三种引擎的存入流程
- `tests/e2e/backend.py`：
  - API 旁边跑 worker 的线程，存入用的两个账号；
  - worker 做完第一个周期 API 才开始监听，worker 出错就停掉 API；
  - 测试能按进程暂时扣住 worker；
  - 停机控制在 Playwright 的宽限内。
- `tests/conftest.py` 的 `build_database`：
  - 库与角色的名称带完整的 UUID；
  - 只删自己建的；
  - 删库要等建库的会话结束；
  - 给了 `drop_within` 时删库有上限，失败时写出可能留下的库与角色。
- `tests/integration/test_test_database.py`、`tests/unit/test_e2e_holds.py`（新）：上面两项的测试
- `tests/e2e/accounts.ts`、`tests/e2e/playwright.config.ts`
- `reports/evidence/T001/README.md`（新）、`tasks/BACKLOG.json`（T001 记为完成）、`.ai/state.json`

## 每轮之外的检查

- **端到端测试**：每轮修复后在三种引擎里跑 `tests/e2e/ingest.spec.ts`（10 个用例 × 3）。
- **变异检查**：确认新加的断言真能发现问题。
  - 产品代码的变异在 Chromium 里跑同一个文件，`tests/conftest.py` 与夹具的变异跑 `tests/integration/test_test_database.py` 与 `tests/unit/test_e2e_holds.py`。
  - 14 批，一共 34 个变异，都被抓到。逐批见各轮。
  - 规格、执行脚本、日志，以及夹具结束方式的检查脚本 `lifecycle.py` 与它各轮的输出，都在 `reports/runtime/t001-slice3-mutants/`（主工作区也存了一份）。各文件的 SHA-256 在同目录的 `SHA256SUMS` 里，这个文件自身的 SHA-256 是 `bd53ae49e3f11c586271ff1c5b55fe197095e44f5ffa513e295501d8739f691b`。
  - `lifecycle.py` 只保留了最后的版本，各轮的输出是当时版本跑出来的：第 1 轮两种结束，第 2 轮三种，第 3、4 轮四种。

## 第 1 轮

- 审核的提交：`a0dae44...40943c1`
- 结论：changes_requested；中 7、低 1。
- 原始结果：`reports/runtime/codex-review-20261203T154617Z-r1.AAvgSY/review.json`，SHA-256 `dd0801424ab3025f0acf26101d9d03f5c5c45836e689af917c14718435cc1fa5`

| 编号 | 级别 | 问题 | 处理（`7641d57`） |
|---|---|---|---|
| R1-01 | 中 | 延迟 202 的用例实际拦住了尚未发出的请求 | 路由先用 `route.fetch()` 把请求真的发给服务器，确认 202 以后扣住回应；这时断言回执行只有“正在存入”、没有说明，放行后说明才出现 |
| R1-02 | 中 | 回执显示“完成”没有与同一笔存入的 worker 终态核对 | 测试先扣住 worker（夹具认一个暂停文件，没有周期在跑时才回应），回执行先显示排队，放开后跟到完成；三次存入都按 202 给的编号读回存入记录，状态 completed、各项 succeeded；两条链接逐行比对标记、标题、说明与状态 |
| R1-03 | 中 | 重复执行时，旧资源可以满足刷新搜索断言 | 每次执行用自己的随机词，只出现在链接旁边的文字里，链接也带同一串；搜索结果必须恰好是这一条 |
| R1-04 | 中 | worker 的退出等待超过 Playwright 的强制终止期限 | API 最多等 5 秒、worker 最多 10 秒，Playwright 的宽限改为 30 秒；库用 `WITH (FORCE)` 删除，还在事务里的 worker 留不住它 |
| R1-05 | 中 | worker 线程异常退出后，API 仍会向测试报告就绪 | worker 做完第一个周期 API 才开始监听；worker 出错就打印原因、停掉 API、删库，进程以非零状态退出 |
| R1-06 | 中 | 离线用例漏查延迟发送和恢复联网后的自动补发 | 草稿带本次执行的标记，记录所有带标记的请求；恢复联网后再等 6.5 秒（页面自己的计时器都已走过），断言没有请求、输入与“没有存入”都还在 |
| R1-07 | 中 | 手机宽度断言允许用户看不见状态文字 | 状态胶囊要可见（`toBeVisible`），并且整个在屏幕里（`toBeInViewport({ ratio: 1 })`） |
| R1-08 | 低 | 证据表扩大了 OpenAPI 校验的覆盖范围 | 照实写：拿到 202 或 409 的请求按合同校验，每个 202 回应、冲突用例的 409 回应按合同校验 |

高、中级条数：7。

修复以后的验证：

- `tests/e2e/ingest.spec.ts` 在三种引擎里 30 个通过。
- 4 个产品变异都被抓到（`mut-e2e-r1`，Chromium）：
  - `sending-says-saved`：正在存入时就显示说明；
  - `queued-drawn-done`：排队画成完成；
  - `no-follow-after-first-read`：读过一次就不再跟；
  - `narrow-state-hidden`：窄屏把状态藏起来（`visibility: hidden`）。
  手工重跑 `sending-says-saved`：两种语言里“已存入 only after the server answered”各失败一个，其余 8 个通过，失败的正是回执行那一处断言。
- **夹具的两种结束**（`t001s3/lifecycle.py`，照 Playwright 的方式启动 `tests/e2e/backend.py`）：
  - SIGTERM：0.4 秒退出，退出码 0，临时库与两个角色都删掉了；
  - worker 出错（改它的角色不许登录，并断开它的连接）：0.3 秒退出，退出码 1，打印了原因，库与角色同样删掉了。

## 第 2 轮

- 审核的提交：`a0dae44...7641d57`
- 结论：changes_requested；中 5。
- 原始结果：`reports/runtime/codex-review-20261203T160446Z-r2.D5DF30/review.json`，SHA-256 `fd3daf8438ee801f9b54c710dd05a5eb3be1bb2b341d913a2471ae95c9fa5532`

| 编号 | 级别 | 问题 | 处理（`76ad798`） |
|---|---|---|---|
| R2-01 | 中 | 长文只存下首行时，端到端用例仍会通过 | 第三次存入的请求体逐字核对；长文最后加本次执行独有的词，完成后用它搜索，只找到这一条片段 |
| R2-02 | 中 | 并行用例可以解除彼此持有的 worker 暂停 | 每次扣住各用一个 `<id>.hold`，worker 在两个周期之间逐一回应 `<id>.held`，还有一个就不取任务；每个用例只放开自己的 |
| R2-03 | 中 | 离线断言会漏掉只携带部分草稿的请求 | 从离线回车到恢复联网后 6.5 秒，记录浏览器上下文发出的全部请求，断言一个也没有 |
| R2-04 | 中 | 回执类型、标题和说明被隐藏时，原型比对仍会通过 | 读回执行以前，先断言每一行的标记、标题、说明与状态都看得见（`toBeVisible`） |
| R2-05 | 中 | 30 秒停机预算没有约束最后的数据库清理 | 删库前经 libpq 的环境给连接（3 秒）与每条语句（3 秒）设上限，12 秒还没删完就说明留下了什么并以非零状态退出；API 5 秒、worker 10 秒、删库 12 秒，合计在 30 秒的宽限内 |

高、中级条数：5。

修复以后的验证：

- `tests/e2e/ingest.spec.ts` 在三种引擎里 30 个通过。
- 两个 Playwright worker、Chromium 与 Firefox、每条重复两次跑“扣住 worker”的用例：8 个通过。
- 夹具的三种结束（`lifecycle.py` 加了第三种）：
  - SIGTERM 与 worker 出错，同第 1 轮。
  - 删库被挡住（另一个会话在未提交的事务里锁着应用角色）：3.3 秒退出，退出码 1。日志写明“database … roles … may be left”。检查脚本随后自己清掉了留下的角色。
- 产品变异（`mut-e2e-r2`，Chromium），两个都被抓到：
  - `long-text-first-line-only`：只发长文的第一行；
  - `mark-hidden`：类型标记看不见（`visibility: hidden`）。

## 第 3 轮

- 审核的提交：`a0dae44...76ad798`
- 结论：changes_requested；中 3。
- 原始结果：`reports/runtime/codex-review-20261203T161515Z-r3.0UEPIj/review.json`，SHA-256 `52414701782e1fb624183ef5dcb1c2b42cbe37331a83131c427dd0c20210e160`

| 编号 | 级别 | 问题 | 处理（`7558a8c`） |
|---|---|---|---|
| R3-01 | 中 | 回执提前显示完成也可能通过轮询验收 | 记录页面自己对这笔存入的每次读取。扣住 worker 时，页面至少读两次，每次都是 accepted、条目 queued，回执行仍显示排队。放开后，页面自己最后一次读到 completed、条目 succeeded，回执行才显示完成 |
| R3-02 | 中 | 离线请求监听开始得晚，漏掉填写草稿触发的请求 | 监听在断网与填写草稿之前就开始，输入、回车与恢复联网后的观察期都在里面 |
| R3-03 | 中 | worker 启动前退出会绕过删库时限和残留提示 | 删库的时限放在整段运行之外的 `finally` 里，正常停、启动出错、worker 出错都经过它。库还没交出来时收到的 SIGTERM，由信号处理先装上时限；这时还不知道库名，提示只能笼统地说“正在建的库与它的角色” |

高、中级条数：3。

修复以后的验证：

- `tests/e2e/ingest.spec.ts` 在三种引擎里 30 个通过。扣住 worker 时，页面自己读到的确实是 accepted 与 queued。
- 夹具的四种结束（`lifecycle.py` 加了第四种）：
  - 前三种同第 2 轮。
  - 启动中途（角色已建、API 还没起来，启动后 0.5 秒）收到 SIGTERM，删库又被挡住：3.2 秒退出，退出码 1，提示可能留下正在建的库与角色。
- 产品变异（`mut-e2e-r3`），3 个都被抓到：
  - `queued-drawn-done`：排队画成完成；
  - `no-follow-after-first-read`：读过一次就不再跟；
  - `done-locally-after-one-read`：读到一次排队，就在本地把它改成完成。

## 第 4 轮

- 审核的提交：`a0dae44...7558a8c`
- 结论：changes_requested；中 5（比第 3 轮多。第 2、3、4 轮是 5、3、5，没有连续三轮不减，按规则继续）。
- 原始结果：`reports/runtime/codex-review-20261203T162343Z-r4.HIIDWp/review.json`，SHA-256 `9358f006ba6a5960cd785d2d18125761f1e827c5ea7c7cbcb5a25689fdc02a70`

| 编号 | 级别 | 问题 | 处理（`c2243a1`） |
|---|---|---|---|
| R4-01 | 中 | 数据库交付前发生初始化错误时，删除操作没有 12 秒上限 | 时限改在 `tests/conftest.py` 的 `build_database` 里：新参数 `drop_within`，删库的连接与每条语句各占四分之一。交付前出错也走同一个 `finally`。夹具不再改环境变量，也不再用计时器 |
| R4-02 | 中 | 在 CREATE DATABASE 成功后收到 SIGTERM 可能遗留数据库并返回成功 | `build_database` 的 `try` 提前到 CREATE DATABASE 之前，名称预先生成，删除用 `IF EXISTS`。删库失败时抛出的错误写明库与两个角色的名称 |
| R4-03 | 中 | 继承的 PGOPTIONS 可以意外关闭删除计时器 | 不再经环境变量；时限作为删库连接自己的参数 |
| R4-04 | 中 | 多链接和长文回执可以在 worker 完成前显示“完成”而通过 E2E | 三次存入都扣住 worker。页面自己对各自存入至少读两次，每项都排队，回执行也显示排队。放开后，页面自己最后一次读到 completed，项数与 succeeded 逐项对上（两条链接是两项），回执行显示完成。`every` 对空数组为真的问题随之去掉 |
| R4-05 | 中 | 扣住 202 的用例看不到回执行之外提前出现的“已存入” | 放行 202 之前，整页可见文字里不能有 `receipt.saved`、`receipt.saved_processing`、`receipt.saved_snippet` 中的任何一句 |

高、中级条数：5。

修复以后的验证：

- `tests/e2e/ingest.spec.ts` 在三种引擎里 30 个通过。
- 新加的 `tests/integration/test_test_database.py` 有两个用例，都通过：
  - 交付前迁移出错，库与角色照样删掉；
  - 删库被挡住时，在时限内失败，并写出库与角色的名称。
- 夹具的四种结束都重跑了。启动中途被停、删库又被挡住的那种，现在写得出确切的库名与角色名。
- 变异检查：
  - `mut-testdb-r4` 有 3 个变异，都被抓到：`drop-unbounded-statements`、`drop-failure-unnamed`、`drop-skipped`。`drop-skipped` 让测试留下了一个库和两个角色，按创建时间确认是这一批留下的，已经删掉。
  - `mut-e2e-r4` 的 `non-project-queued-drawn-done` 被抓到：只有项目按排队画，视频、网址与片段在排队时就画成完成。

## 第 5 轮

- 审核的提交：`a0dae44...c2243a1`
- 结论：changes_requested；中 5、低 1。
- 原始结果：`reports/runtime/codex-review-20261203T163529Z-r5.Wixe6j/review.json`，SHA-256 `edadaf2135bc4605acdc72d6f28017aa3d75a255cf42b940af081af3f3adeb21`

| 编号 | 级别 | 问题 | 处理（`25bcee2`） |
|---|---|---|---|
| R5-01 | 中 | 建库遇到重名时会强制删除已有数据库 | 服务器说库名已被占用（`DuplicateDatabase`），库就是别人的，库和角色都不删；角色重名（`DuplicateObject`）同理，只是角色不删。用例：先用同一名称建一个库，`build_database` 失败以后，那个库还在 |
| R5-02 | 中 | 数据库连接建立后，清理可能超过 12 秒且没有残留报告 | 给了 `drop_within` 时，删库在单独的线程里跑，最多等 `drop_within`，到时就失败，并写出可能留下的库与角色。用例：中继在客户端发出 DROP DATABASE 以后不再转发任何回应，4 秒的上限在 4 到 5 秒之间失败；放开中继以后，库与角色照样删掉 |
| R5-03 | 中 | 测试进程异常退出会让后续用例一直等不到 worker | 扣住 worker 的文件名带持有进程的编号（`<pid>-<id>.hold`），worker 丢弃进程已经不在的那些。单元测试：已退出进程的扣住被丢弃，自己进程的仍然扣住；放开以后 worker 继续 |
| R5-04 | 中 | 扣住 202 的测试只检查一个时刻，可能漏过提前出现的成功提示 | 回车之前就在页面里挂上 `MutationObserver`，页面每次变化、绘制以前都看一遍可见文字，记下出现过的“已存入”类文案。放行前记录必须为空；放行后记录里必须有，证明它一直在看 |
| R5-05 | 中 | 只比较列表前缀，重复回执行或旧回执丢失都能通过 | 每次存入以后比较整张回执列表，依次是 1、3、4 行，排队与完成两个阶段都比 |
| R5-06 | 低 | 证据表扩大了 202 响应的 OpenAPI 校验范围 | 改成“经 `Saver.save` 返回的 202 回应都由 `contract.check` 校验” |

高、中级条数：5。第 3、4、5 轮是 3、5、5，后两轮都没有减少（第 5 轮不少于第 4 轮，第 4 轮不少于第 3 轮），按规则停审，转入收口复核。

修复以后的验证：

- `tests/e2e/ingest.spec.ts` 在三种引擎里 30 个通过。
- `tests/integration/test_test_database.py` 的 4 个用例连跑三次都通过，`tests/unit/test_e2e_holds.py` 的 2 个用例也通过。之后服务器上只剩一个这一批以前就有的测试库。
- 变异检查：
  - `mut-testdb-r5` 有 3 个变异，都被抓到：`taken-name-dropped`、`drop-waited-past-its-bound`、`every-holder-alive`。
  - `mut-e2e-r5` 有 2 个变异，都被抓到：`second-item-twice`、`saved-flash-before-202`。后一个跑的时候我在同一个工作区里改了 `tests/conftest.py`，所以它的结果不算数；收口复核以后在干净的树上重跑，仍然被抓到（`mut-e2e-c1`、`mut-e2e-k1`）。见“过程中的失误”。

## 收口复核

- 审核的提交：`c2243a1...25bcee2`（第 5 轮的修复）
- 结论：changes_requested；高 1、中 3。
- 原始结果：`reports/runtime/codex-review-20261203T164747Z-rclosing.XniUA4/review.json`，SHA-256 `313e1995e2d5627218905bfc3f9829112a44a572d37d39966abe373066a2f37a`

| 编号 | 级别 | 问题 | 处理（`56fae5d`） |
|---|---|---|---|
| C-01 | 高 | 清理代码在确认所有权之前就允许强制删库 | 当时改成只删确认建成的对象，建成与记下之间暂挡 SIGTERM 与 SIGINT；复核 1 指出这样做的毛病，又改了（见复核 1） |
| C-02 | 中 | 202 放行前的最后一段时间没有检查提前出现的成功提示 | 当时在路由放行处取记录；复核 1 认为仍早于页面收到应答，又改了（见复核 1） |
| C-03 | 中 | 数据库超时测试依赖单次 TCP 读取能看到完整的明文 SQL | 改用数据库锁判断时机：DROP DATABASE 被另一个会话的锁挡住，说明它已经到了服务器；这时中继停止转发，再放开锁。中继不看内容，用不用 TLS 都一样 |
| C-04 | 中 | 等待上限发生回归时，超时测试自身会一直等待 | 中继停止转发 15 秒以后自己恢复，不管被测代码怎样；上限退化成一直等时，用例约 18 秒失败，不会挂住 |

高、中级条数：4。没有通过，对修复差异复核。

## 复核 1

- 审核的提交：`25bcee2...56fae5d`
- 结论：changes_requested；中 3。
- 原始结果：`reports/runtime/codex-review-20261203T165655Z-rclosing.LsYCn5/review.json`，SHA-256 `3e1cb23ae29a3fe42c154e0ebffe06d383b79fbd45a12f83ee79f75a405737eb`

| 编号 | 级别 | 问题 | 处理（`e012872`） |
|---|---|---|---|
| K1-01 | 中 | 创建数据库时等待应答会阻塞停机 | 不再暂挡信号。库名与角色名带完整的随机 UUID（32 个十六进制字符），别的运行不会用到。只有服务器说名称已被占用，才算别人的；其余情况，包括建到一半被停，都按自己的删（`IF EXISTS`） |
| K1-02 | 中 | 主线程的信号掩码无法保护多线程进程中的归属记录 | 同上，不再依赖信号掩码 |
| K1-03 | 中 | 202 放行前的快照仍早于页面收到应答 | 在页面里包一层 `fetch`：存入的应答交给页面代码以前，先同步读一次记录 |

高、中级条数：3，比收口复核少，继续复核。

## 复核 2

- 审核的提交：`56fae5d...e012872`
- 结论：changes_requested；中 2。
- 原始结果：`reports/runtime/codex-review-20261203T170608Z-rclosing.WdfTV5/review.json`，SHA-256 `b1db5120cc256bd044f9d9d3cee4841cacbaa1f3cfc08674f007c18fb5dfc0d5`

| 编号 | 级别 | 问题 | 处理（`88d9a6a`） |
|---|---|---|---|
| K2-01 | 中 | 建库尚未提交时，清理可能成功返回却留下数据库 | 建库的会话在 CREATE 以前，按库名取一把会话级 advisory lock，会话结束才放；删库先取同一把锁（受语句时限约束），所以服务器还在建的库不会在删库之后才提交。用例：用 `template1` 上的锁把 CREATE 挡在服务器里，客户端停下，库最后照样被删 |
| K2-02 | 中 | 首次连接丢失超时，数据库握手停滞会拖住启动 | 给了 `drop_within` 时，建库的连接重新带上 `connect_timeout`。用例：中继收下连接后一个字节也不转发，6 秒内失败 |

高、中级条数：2，比复核 1 少，继续复核。

## 复核 3

- 审核的提交：`e012872...88d9a6a`
- 结论：changes_requested；中 2。
- 原始结果：`reports/runtime/codex-review-20261203T171431Z-rclosing.vKlrI7/review.json`，SHA-256 `1a287203fe5fa90fd3eae75f30fc9771fa818d69e8d8dd067f0306bc0d54daf2`

| 编号 | 级别 | 问题 | 处理（`cd2323b`） |
|---|---|---|---|
| K3-01 | 中 | 竞态测试没有确认清理会话已被建库会话阻塞 | 按建库会话的后端 PID 确认：它的 CREATE 在等锁，而且有会话正被它挡住（`pg_blocking_pids`，即删库在等 advisory lock），这时才放开 `template1`。确认库已建成，再结束建库会话。看到的每一步都在主线程上断言 |
| K3-02 | 中 | 清理锁超时会跳过测试自己的兜底删库 | 这次运行的库的兜底删除放进外层 `finally`，在取到夹具的结果以后执行 |

高、中级条数：2，与复核 2 相同，第一次没有减少。

## 复核 4

- 审核的提交：`88d9a6a...cd2323b`
- 结论：changes_requested；中 2。
- 原始结果：`reports/runtime/codex-review-20261203T172020Z-rclosing.FUBqJ6/review.json`，SHA-256 `5a20b65ebd2bda0d866af40f3cfeeab0549be7bd9390b9e81b523e14ac2aad20`

| 编号 | 级别 | 问题 | 处理（`3bcac15`） |
|---|---|---|---|
| K4-01 | 中 | 锁等待断言没有识别本次清理连接 | 记下 `build_database` 打开的建库会话与删库会话的后端 PID。只有这次删库的会话在等 advisory lock，而且挡住它的是这次建库的会话，才放开 `template1` |
| K4-02 | 中 | 兜底删除可能早于仍在执行的建库操作 | 兜底删除以前先结束建库会话（`pg_terminate_backend`，有界地等它退出），服务器还没做完的 CREATE 随之作废，然后再删 |

高、中级条数：2，连续第二次没有减少。按我定的规则停止复核：把仍有争议的范围写成已知边界，写进审核合同，再按它复核一次。这是第 5 次复核，也是上限。已知边界是：这些清理测试与别的运行共用一个 PostgreSQL；它们按后端 PID 认出自己的会话，但防不住别的运行故意在 `template1` 上、或在同一把 advisory lock 上加锁；遇到这种情况，等待超时会让测试失败，不会让它通过。

## 复核 5

- 审核的提交：`cd2323b...3bcac15`，按写进合同的已知边界审核。
- 结论：pass；没有高、中级问题。
- 原始结果：`reports/runtime/codex-review-20261203T172545Z-rclosing.0LC1r4/review.json`，SHA-256 `cca543bb47bf317fb9c4366b4567827c4165793401161c06513e3317b31e6127`

复核通过，审核结束。高、中级条数：五轮依次是 7、5、3、5、5；收口复核 4；五次复核依次是 3、2、2、2、0。

修复以后的验证：

- `tests/integration/test_test_database.py` 的 7 个用例连跑三次都通过。
- `mut-testdb-k4` 的 3 个变异都被抓到：`drop-does-not-wait-for-the-making`、`making-holds-no-lock`、`first-connect-unbounded`。
- 服务器上没有留下这些测试的库或角色；`template1` 的说明没有变。

## 通过以后的一处修复

审核通过以后，对 `cd8c70b` 跑门禁，G3 失败了 2 个用例。原始结果在 `reports/runtime/20261203T173401-gates/gates.json`，SHA-256 `bc32f497e55fd6f48987093cfe874beb4ac9c0fdf9002434de602b6bfe68780a`。

- **原因**：G3 用 `-W error` 运行。测试用的中继在管道结束以后没有关闭它开的套接字，被回收时发出 `ResourceWarning`。所以失败的是中继的用例，和恰好在回收时运行的另一个用例（`test_worker.py` 的看门狗用例）。
- **修复**（`2c53f46`）：中继记下它开的每个套接字，关闭时一起关掉。
- **验证**：
  - G3 的命令 `uv run --frozen python -m pytest tests/integration -q -W error` 232 个通过；
  - `tests/integration/test_test_database.py` 单独加 `-W error` 连跑三次，都通过。

只改了测试代码，没有再送审。

## 过程中的失误

两次在变异批跑着的时候，改了同一个工作区里的文件。按 `codex-review-rounds` 里记下的做法，这是不该做的：

- **第一次**（第 3 轮的产品变异批，`mut-e2e-r3`）：我改 `tests/conftest.py` 时，这一批的最后一个变异已经跑完，日志最后写入在 08:28:55，我的改动在 08:29:04。结果不受影响。
- **第二次**（第 5 轮的产品变异批，`mut-e2e-r5`）：`saved-flash-before-202` 跑的时候，我改了 `tests/conftest.py` 与 `tests/integration/test_test_database.py`，端到端后端用的正是前者。这个结果不算数，在干净的树上重跑了两次（`mut-e2e-c1`、`mut-e2e-k1`），都被抓到。第二次重跑保留了 Playwright 的输出：这个变异让页面在 202 以前闪一下“已存入”，扣住 202 的用例失败在“nothing said saved”那一处，记录里有“已存入”与“已存入，正在后台整理”。

从那以后，后台跑变异的时候，同一个工作区里不再改东西。

另有一处与本片无关：PostgreSQL 上有一个测试库 `tvtest_6b7c083f6b` 及其两个角色，创建于 12 月 3 日 01:56（本地时间），早于这一片的所有变异批。不能确定是这次会话留下的，所以没有删，在报告里交给人看。
