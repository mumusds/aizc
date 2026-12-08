# T002 回执界面分片的审核记录

Codex（GPT-6.2-Astra，只读，effort high：只动界面与它的用例）审核分支 `agent/t002-receipt-tags` 相对 `agent/t002-split-contract`（合同分支，本分支接在它之后）的改动：回执在已存入的行上显示这一项的资源的用户标签（ADR-044 第 2 条）。原始结果复制在 `reports/runtime/t002-ui/raw/`（开发虚拟机上，不入库）。

## 第 1 轮

受审 `37d9c02`。`raw/codex-review-20261208T014550Z-r1.lHzQ15/review.json`，SHA-256 `8d939d3961006856506893d91d31b247c986596d8a91f323565caab2d7f3bd85`。高 1、中 1、低 0。

| 编号 | 级别 | 意见 | 核实 | 处理 |
|---|---|---|---|---|
| T002-UI-R1-01 | 高 | 同一资源再次存入后，旧回执仍显示合并前的标签 | 成立：已结束的回执不再读，新回执的读取只更新它自己 | 一次读取得到的资源标签同步到页面里其他回执中同一资源的行（服务端给 null 的行不动）；单元用例与端到端用例：同一链接存两次，两行都是合并后的标签（`7854885`） |
| T002-UI-R1-02 | 中 | 有标签的正例没有资源编号，端到端用例可能遇到合并 | 成立：正例的 `resource_id` 为 null（合同要求这时 `tags` 为 null），端到端用例与前面的用例共用账号、也接受“已合并” | 单元用例的已存入行都带资源编号，未存入的行改用合同允许的数据（`needs_action` 带资源）；端到端用例用自己的账号，第一次存入断言“已存入”与 #ai，第二次断言“已合并”与两个标签（`7854885`） |

修复后：`frontend/apps/web/src/receipts.test.tsx` 123 passed（去掉同步的调用时 1 个失败）；`npm run lint`、`npm run typecheck` 通过；`tests/e2e/ingest.spec.ts` 在 `7854885` 上三种引擎 33 passed，退出码 0，日志 `reports/runtime/t002-ui/e2e-1.log`（开发虚拟机上，不入库，SHA-256 `6d16cc00cfa7511d4405cea98b5ec56cda890d0baab0eaea904bda49dfd05b3a`）。

## 第 2 轮

受审 `6f9db39`（第 1 轮的记录）。`raw/codex-review-20261208T015416Z-r2.hqd4NQ/review.json`，SHA-256 `6e995ae6c8201813032afd8b123ebe495a9bd622765a8904b60a7fcea051edb9`。高 0、中 1、低 0（2 → 1）。

| 编号 | 级别 | 意见 | 核实 | 处理 |
|---|---|---|---|---|
| T002-UI-R2-01 | 中 | 较早的读取晚到时会覆盖两行已更新的标签 | 成立：同步按回应到达的顺序，先开始、后回应的旧读取把合并前的标签写回两行 | 读取按开始的先后编号，每个资源的标签取最后开始的那次读取给的，这个资源的每一行（包括读取者自己的）都显示它；回执里不再有的资源不记；单元用例让第一次存入的读取在第二次的之后回应（`b4e2210`） |

修复后：`frontend/apps/web/src/receipts.test.tsx` 124 passed（不按开始的先后、或只同步别的回执时各有用例失败）；`npm run lint`、`npm run typecheck`、prettier 通过。

## 第 3 轮

受审 `3c15b21`（第 2 轮的记录）。`raw/codex-review-20261208T015751Z-r3.DkdGuy/review.json`，SHA-256 `acbf0e697f37a1a2a9e96fcab01405f9949872dd7f4b7fe1b42676731ccf5cac`。高 0、中 1、低 1（2 → 1 → 1）。

| 编号 | 级别 | 意见 | 核实 | 处理 |
|---|---|---|---|---|
| T002-UI-R3-01 | 中 | 回执被挤出后，较新的标签版本被删，晚到的旧读取又把旧标签写回 | 成立：只按现有回执里的资源清理，没有看还没回应的读取 | 不再清理：每个资源的标签版本留到回执清空（换了使用者）为止，条目只与这一页读过的资源一样多（`366da10`） |
| T002-UI-R3-02 | 低 | 窄屏上长标签名被截成省略号，只差结尾的两个标签看起来一样 | 成立：回执沿用附件标签的截断 | 回执里的标签可以换行，名称整个显示（`overflow-wrap: anywhere`）；样式用例检查它（去掉这条规则时用例失败）（`366da10`） |

修复后：`frontend/apps/web/src/receipts.test.tsx`、`css.test.ts` 131 passed；`npm run lint`、`npm run typecheck`、prettier 通过。

## 第 4 轮

受审 `d78acd1`（第 3 轮的记录）。`raw/codex-review-20261208T020113Z-r4.1neMVy/review.json`，SHA-256 `3f6475c42c128bf0bc3b6bfbafda64ab3c4da3290cc89b78aaaa253f5b2721f5`。高 0、中 2、低 0（2 → 1 → 1 → 2）。第 4 轮不少于第 3 轮、第 3 轮不少于第 2 轮，按停审规则停审，修复后做收口复核。

| 编号 | 级别 | 意见 | 核实 | 处理 |
|---|---|---|---|---|
| T002-UI-R4-01 | 中 | 连续空格被折叠，两个不同的用户标签显示成同名 | 成立：`pipeline.tag_key` 只去掉首尾空白，`A B` 与 `A  B` 是两个标签，回执的标签继承 `white-space: normal` | 回执里的标签名称保留写下的每个空格（`white-space: pre-wrap`），仍可换行；样式用例检查它（`9047e82`） |
| T002-UI-R4-02 | 中 | 乱序读取的用例没有覆盖持有最新标签的回执被挤出 | 成立：原用例释放挂起的读取时两条回执都在，恢复第 3 轮去掉的清理代码也通过 | 新用例：较早的回执再读一次得到最新标签，较晚的回执有一个更早开始、挂起的读取；再存 11 条把较早的回执挤出，释放挂起的读取后剩下的一行仍是最新标签。恢复第 3 轮去掉的清理代码时它失败、原用例仍通过（`9047e82`） |

修复后：`npm test --workspace frontend/apps/web` 761 passed；`npm run check`（构建、格式、类型、ruff、mypy）退出码 0。

## 收口复核

对第 4 轮的修复（`d78acd1` 之后）。`raw/codex-review-20261208T021327Z-rclosing.3oMQDi/review.json`，SHA-256 `36cd4f8f86f2e1f05addfe971f4da93ddfaad10071628c478a4b9ed2217f2193`。高 0、中 2、低 0，不通过。

| 编号 | 级别 | 意见 | 核实 | 处理 |
|---|---|---|---|---|
| T002-CLOSE-01 | 中 | `pre-wrap` 在换行处让行尾空格悬挂，一串超过行宽的空格被裁掉，只差空格数的两个名称仍显示一样 | 成立：宽 80px 的回执里，`#A` 与 `B` 之间 20、30、45 个空格，`pre-wrap` 下 `B` 在 Chromium、Firefox、WebKit 里都落在同一处；`break-spaces` 下三处各不相同 | 改用 `white-space: break-spaces`，样式用例检查它（`72065a0`） |
| T002-CLOSE-02 | 中 | 测试替身按调用次数回包，读错存入编号也能通过 | 成立：第 4 轮放宽了路径，回包不核对是哪一次存入 | 只接受测试里的存入编号，回包的 `id` 必须是路径问的那一次，否则这次读取失败（`72065a0`） |

修复后：`npm test --workspace frontend/apps/web` 761 passed；`npm run check` 退出码 0。按规则只对修复差异再复核。

## 复核第 1 次

对收口复核的修复（`d4400ed` 之后）。`raw/codex-review-20261208T021700Z-rclosing.b9aGRI/review.json`，SHA-256 `923abd1a437873092036e02b06813eb822666436ee851b917da2c01918ddc47c`。高 0、中 1、低 0（2 → 1），不通过。

| 编号 | 级别 | 意见 | 核实 | 处理 |
|---|---|---|---|---|
| T002-CLOSE-01（复核） | 中 | 状态读取的替身对错误的方法与带后缀的路径也回包 | 成立：收口复核的修复去掉了 `method === 'GET'`，编号按前缀匹配 | 恢复方法检查，路径必须是 `/ingestions/<编号>`，编号整个是测试里的某次存入；把轮询改成 POST、或在路径后加 `/cancel` 时，四个标签用例都失败（`89907d4`） |

修复后：`npm test --workspace frontend/apps/web` 761 passed；`npm run check` 退出码 0。
