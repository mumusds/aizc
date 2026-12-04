# T061 设计令牌与基础组件：G4 的 E2E 入口与截图比对（审核记录）

审核者 Codex（只读）。本片改了 CI（`.github/workflows/ci.yml`），是护栏改动，由人合并，审核强度 xhigh；规则见 `.claude/skills/codex-review/SKILL.md`，停审以后的做法同 `reports/evidence/T054/review.md`（T061 第 1 片的审核记录在它自己的分支上）。

分支 `agent/t061-e2e`，从 T054 第 2 片（PR #34）拉出，审核范围是 `f9cd3ab` 之后的改动。交付：
- G4 的入口（ADR-020）：根 `package.json` 加 `@playwright/test` 1.63.0 与 `npm run test:e2e`，用例在 `tests/e2e`；门禁执行器从 `PLAYWRIGHT_JUNIT_OUTPUT_NAME` 读 junit；
- 截图比对：基准图是 `design/screenshots/<主题>/<页面>.png`，差异像素不超过 2%（docs/39 第 9 节），运行时不写基准图；它自己的用例：原型的登录页与两套基准图一致，改动 1% 像素通过、3% 不通过，没有基准图的页面不通过且不写出基准图；
- 第一个 E2E（从 T054 移来）：中文与英文浏览器各走一遍应用外壳，来回切换语言，页面没有刷新；
- CI：新增 e2e 作业，装基准图用的字体（Noto CJK 含各字重、Inter、JetBrains Mono）与锁文件那一版 Playwright 的 Chromium；为同一任务后续的登录页 E2E 带上 PostgreSQL 与 uv。

字体：开发虚拟机原来只有文泉驿正黑，原型自身与基准图差 1.5% 以上（每像素差超过 10% 计）；装上 fonts-noto-cjk、fonts-noto-cjk-extra、fonts-inter、fonts-jetbrains-mono 以后，按 Playwright 的比较只差 2675 像素（约 0.2%）。

开审前的变异检验（受测提交 `c31925e`；命令 `npm run test:e2e`，Node 26.8.1，Chromium 1243）：7 处（基准图放到别处、阈值放宽到 5%、收紧到 1%、允许写入缺的基准图、切换语言时刷新页面、`lang` 不跟、不按浏览器语言），不改入变异时退出码 0；7 处都抓到。“允许写入缺的基准图”那一处确实在 `design/screenshots/light/` 写出了 `no-such-page.png`，用例因此失败；变异结束后已删掉这个文件。日志 `reports/runtime/mutants-20261202T182755Z-t061e/mutants.log`，SHA-256 `6761a210f90a8e68f9ef7cc4952e3dfbdcd00c1124093eb5a1da7bbcb167e3a4`（日志头部的“测试解释器、数据库”是变异脚本的固定头）。

## 第 1 轮

- 审核的提交：`f9cd3ab...56681b1`
- 结论：changes_requested；高 0、中 4、低 0；没有后续待办
- 原始结果：`reports/runtime/codex-review-20261202T182936Z-r1.xgzjcS/review.json`（主工作区也存了一份），SHA-256 `a797bfcd225206d7522976062e3162f800b0532705c981004d84b07cdc2c69e2`

| 编号 | 级别 | 问题 | 核实 | 处理（`b20f2f8`） |
|---|---|---|---|---|
| R1-01 | 中 | 命令行的 `--update-snapshots` 会覆盖配置里的 `updateSnapshots: 'none'`，阈值用例会把加了红块的页面写进设计基准图 | 成立 | `globalSetup`（`no-baseline-writes.ts`）在任何用例之前拒绝 `updateSnapshots` 不是 none 的运行。实测 `npm run test:e2e -- --update-snapshots=all` 退出码 1、`design/screenshots` 不变；用例核对这个函数对 all、changed、missing 都拒绝，并核对配置确实挂上了它 |
| R1-02 | 中 | 1% 与 3% 的红块叠在重新渲染的原型上，字体差异也算进去，锁不住 2% 这条线 | 成立 | 阈值改在基准图本身上核对：按 1:1 显示浅色基准图，在品牌色面板上涂上确定数目的像素：0 与 25,920（1440×900 的 2%）通过，25,921 不通过，失败信息里的差异数正是 25921。原型两套主题的用例保留，用来核对字体与视口 |
| R1-03 | 中 | 所有运行共用 `reports/runtime/e2e-results`，Playwright 每次开始会清空它，上一次失败的差异图与 trace 会丢 | 成立 | 门禁运行时结果放在本次 junit 所在目录下的 `e2e-results`（门禁执行器给每次运行一个目录）。实测连续两个运行编号，第一次的 9 个用例目录仍在 |
| R1-04 | 中 | trace 只在失败时保留，双语外壳通过时没有产品界面的浏览器证据（docs/18 第 6 节） | 成立 | 每个用例都保留 trace 与结束时的截图；用例核对配置 |

变异检验（受测提交 `b20f2f8`）：12 处（开审前的 7 处，加 5 处：去掉 `globalSetup`、只在失败时保留 trace 与截图、阈值改为 2.1% 与 1.9%、守卫放过 all），不改入变异时退出码 0；12 处都抓到，`design/screenshots` 没有多出文件。日志 `reports/runtime/mutants-20261202T184339Z-t061e-r1/mutants.log`，SHA-256 `9b1a6e41566e65ebba47c5527ca097510ad9f23cf56fc29a6cbabcf0f2fbdcfd`。

高、中级条数：4。

## 第 2 轮

- 审核的提交：`f9cd3ab...b7b9081`，重点是 `56681b1..b7b9081`
- 结论：changes_requested；高 0、中 4、低 0；没有后续待办
- 原始结果：`reports/runtime/codex-review-20261202T184550Z-r2.0LGloG/review.json`（主工作区也存了一份），SHA-256 `5d9af8d76a3a858bb61a08c53731e639c5f82ab621ff75ef5a656235d4828e44`

| 编号 | 级别 | 问题 | 核实 | 处理（`d650964`、`cb043bd`） |
|---|---|---|---|---|
| R2-01 | 中 | `--output` 指向 `design/screenshots` 或它的上级时，Playwright 在比较之前就清空输出目录，基准图会被删掉；守卫只看 `updateSnapshots` | 成立，且比说的更早：Playwright 清空输出目录排在 `globalSetup` 之前 | 在配置加载时检查命令行的 `--output`：与 `design/` 重叠（是它、在它里面、或包含它）就抛错，什么都不做。用例：判断函数覆盖四种重叠与两种正常情形；另起一个 `playwright test --list --output design/screenshots`，核对它失败、说明原因、基准图字节不变 |
| R2-02 | 中 | 手工运行 `npm run test:e2e` 时结果目录与 junit 固定，重跑会覆盖上一次的差异图与 trace | 成立 | 手工运行时每次新建 `reports/runtime/e2e-<时间>/`，junit 与结果都放在里面（工作进程继承同一个目录）；门禁运行照旧放在门禁的目录里。本次变异检验的 18 次手工运行各留一个目录 |
| R2-03 | 中 | 只注册了 Chromium，docs/40 第 1 节要求端到端测试三种浏览器都跑 | 成立 | Chromium、Firefox、WebKit 三个项目；截图比对的文件（`screenshots.spec.ts`、`*.look.spec.ts`）只在 Chromium 上跑（基准图是无头 Chrome 渲染的）；CI 装三种引擎。用例核对三个项目与各自的引擎 |
| R2-04 | 中 | 原型服务器只看请求路径的字面位置，`design/` 里指向外面的符号链接会被跟出去 | 成立 | 先取真实路径再判断是否在 `design/` 里面；用例临时在 `design/` 放一个指向仓库 `package.json` 的链接，核对返回 403，结束后删掉 |

变异检验（受测提交 `d650964`）：16 处（第 1 轮的 12 处，加 4 处：不检查输出目录、放过包含 `design/` 的上级目录、只留 Chromium、跟随链接），抓到 14 处；没抓到的两处（不检查输出目录、只留 Chromium）是因为只有判断函数的用例、没有核对配置本身，`cb043bd` 补上，重跑都抓到。日志 `reports/runtime/mutants-20261202T190138Z-t061e-r2/mutants.log`，SHA-256 `b2ee0bf32a9a4a56007e9b7902eb523052797d90419b89752a4b3693301db9fe`；`reports/runtime/mutants-20261202T190541Z-t061e-r2b/mutants.log`，SHA-256 `fc94772b796d9a6a3b59b63ff66c641328bc018a4f82753fdd04414be6508d60`。

高、中级条数：4、4。

## 第 3 轮

- 审核的提交：`f9cd3ab...819829d`，重点是 `b7b9081..819829d`
- 结论：changes_requested；高 1、中 3、低 0；没有后续待办
- 原始结果：`reports/runtime/codex-review-20261202T190621Z-r3.F4oBqv/review.json`（主工作区也存了一份），SHA-256 `f974b7f900601c589290538718d05c35ce71b3b01295e5353b1521289a4dbf60`

| 编号 | 级别 | 问题 | 核实 | 处理（`7e1ae73`、`017c965`） |
|---|---|---|---|---|
| R3-01 | 高 | 输出路径的上级是指向 `design/` 的符号链接时，字符串比较会放行，基准图仍会被清掉 | 成立 | 按真实位置比较：取最近一个存在的上级的真实路径，再接上不存在的部分，与 `design/` 的真实路径双向比较。用例在临时目录里建一个指向“设计目录”的链接，经它写出的输出、junit 都被拒绝 |
| R3-02 | 中 | `PLAYWRIGHT_JUNIT_OUTPUT_NAME` 指向基准图时，比较全部通过以后 junit 报告会把它覆盖成 XML | 成立 | 配置加载时用同一个检查核对 junit 文件与结果目录，重叠就停。子进程用例把 junit 指向 `design/` 里一个不存在的文件，核对运行失败、那里没有写出任何东西 |
| R3-03 | 中 | 符号链接用例在真实的 `design/` 里建链接，进程被杀会留下文件、下次运行失败 | 成立 | 原型服务器可以指定根目录；用例在临时目录建根、一个文件、指向外面文件与目录的两个链接，另起一个服务器核对 403，不再往 `design/` 写任何东西 |
| R3-04 | 中 | G1 的类型检查只覆盖网页端，E2E 的 TypeScript 没有严格检查 | 成立 | `tests/e2e/tsconfig.json`（strict、noEmit）；`npm run typecheck` 在各工作区之后跑它 |

变异检验（受测提交 `7e1ae73`；命令先 `tsc -p tests/e2e` 再 `npm run test:e2e`）：18 处（第 2 轮的 15 处，加 3 处：按字面路径比较、不检查 junit、服务器忽略指定的根），18 处都抓到。**事故：**“不检查 junit”这个变异让当时的用例真的把 junit 写到了 `design/screenshots/light/w19-auth.png` 上（用例把 junit 指向了真实的基准图），用例因此失败，但基准图被改了；同时一次运行把 junit 写成了 `tests/e2e/junit.xml` 并被 `7e1ae73` 误提交。已用 git 还原基准图，SHA-256 `f954fef10f1cb902fc5816ed292cb1a5b3fbf96450e70e7e8aed3e207a88a1c8` 与原来一致；`017c965` 删掉误提交的 junit，子进程用例改为指向 `design/` 里不存在的路径并核对那里什么都没出现，空的 `TV_E2E_RUN` 当作没设。按新用例重跑这 4 处，都抓到，`design/` 没有变化。日志 `reports/runtime/mutants-20261202T191433Z-t061e-r3/mutants.log`，SHA-256 `fbb2cdcf2129bbced001fb847af825961768d4dd7c3f95407609f72d250a9040`；`reports/runtime/mutants-20261202T191946Z-t061e-r3b/mutants.log`，SHA-256 `7cbe9343d7d16df7586e7588ae391c6d47d6fafa9c4136d9548855b66b30f665`。

高、中级条数：4、4、4。第 3 轮不少于第 2 轮，第 2 轮不少于第 1 轮，按规则停审，不再加轮；对本轮的修复差异做收口复核。

## 收口复核：没有通过

- 审核的差异：`819829d..20624a3`（第 3 轮的修复）
- 结论：changes_requested；高 1、中 4、低 0；后续待办 1 条
- 原始结果：`reports/runtime/codex-review-20261202T192057Z-rclosing.PxK2dT/review.json`（主工作区也存了一份），SHA-256 `fc953ac503a6ccb0902225a3bf2479592bd47d41ea0030019d7cdbdde16d0adf`

| 编号 | 级别 | 问题 | 核实 | 处理（`6194935`、`d81a8b2`） |
|---|---|---|---|---|
| C01 | 高 | 守卫按运行目录解释相对的 junit 路径，交给 Playwright 的却是原样的相对路径（按配置目录解释），两者可以落在不同地方 | 成立 | 外面给的 junit 路径先按运行起点变成绝对路径，守卫、报告、结果目录用同一组值。子进程用例用相对路径 |
| C02 | 中 | 目标还不存在的符号链接：`existsSync` 为假，守卫退回上级目录，放过经链接写进 `design/` 的文件 | 成立 | 走到一个不存在的路径分量时，如果它是符号链接，就沿链接的目标继续求真实位置。用例在临时“设计目录”里建一个目标未建的链接，判为重叠 |
| C03 | 中 | junit 子进程用例让结果目录也落进 `design/`，删掉 junit 检查时用例照样通过 | 成立 | 子进程的运行目录放在临时目录里，只有 junit 指向 `design/`；核对错误信息里有探针的完整路径 |
| C04 | 中 | 探针用固定文件名，运行前若已有同名文件会被用例删掉 | 成立 | 探针名带进程号与时间，运行前先确认不存在；运行后若存在，只可能是这次运行写的，删掉并判为失败 |
| C05 | 中 | 服务器用例固定用 4175 端口，可能打到上次留下的进程 | 成立 | 子进程监听端口 0，打印实际端口，用例读到后再请求；没打印就退出直接失败 |

后续待办（基点已有）：`--output /` 这种以根目录为上级的判断会拼出 `//` 而漏报；`6194935` 改用 `path.relative` 判断包含关系，一并修了，用例核对 `--output /` 被拒绝。

变异检验（受测提交 `6194935`）：4 处（不跟随悬空链接、相对 junit 按配置目录解释、不检查 junit、按字符串前缀判断包含），4 处都抓到。其中两处变异让子进程真的写出了探针文件（一个在 `design/screenshots/light/` 里、名字带进程号的新文件，一个在 `tests/e2e/design/` 下），都不是基准图；已删掉，`d81a8b2` 让用例自己删掉这次运行写出的探针。日志 `reports/runtime/mutants-20261202T193022Z-t061e-c/mutants.log`，SHA-256 `2b3ed56bf758734c44e01c2227f72bcd828aff306d8efbc669708c474dbffe00`。

高、中级条数：各轮 4、4、4；收口复核 5。按停审以后的做法，修复后只复核修复差异。

## 收口复核之后的复核，第 1 次：没有通过

- 审核的差异：`20624a3..143d09e`
- 结论：changes_requested；高 1、中 2、低 0；后续待办 1 条
- 原始结果：`reports/runtime/codex-review-20261202T193146Z-rclosing.5ddnpN/review.json`（主工作区也存了一份），SHA-256 `b84e31c5d0c9f86b4838e27c4d49ff4dbdfd0d8f9bddfd4caaa262d752024cde`

| 编号 | 级别 | 问题 | 核实 | 处理（`db340cd`） |
|---|---|---|---|---|
| C1-01 | 高 | 包含关系把所有以 `..` 开头的相对路径当成往上走，`design/..junit.xml` 这样的名字被放过，反方向（输出目录下有 `..work/design`）也一样 | 成立（上一次修复引入的回退） | 只有恰好是 `..` 或以 `..` 加分隔符开头才算往上；用例覆盖两个方向 |
| C1-02 | 中 | 经目录别名访问一个相对目标的悬空链接时，目标按别名所在的目录解释，可能检查到 `design/` 外面 | 成立 | 相对目标从链接真实所在的目录读起（父目录先取真实路径）；用例经别名访问目标含 `..` 的悬空链接 |
| C1-03 | 中 | 相对 junit 用例没有核对报告实际写到哪里，恢复成“交原样相对路径给报告”也照样通过 | 成立 | 加一个合法的相对 junit 运行：报告写在按运行起点算出的位置，按配置目录算的位置没有文件；两处都在临时目录里 |

后续待办：本记录开头引用的第 1 片审核记录不在本分支上；改为引用审核技能与 T054 的记录。

变异检验（受测提交 `db340cd`）：3 处（两个点开头一律算往上、相对目标按别名目录读、相对 junit 原样交给报告），都抓到，`design/` 与工作区都没有变化。日志 `reports/runtime/mutants-20261202T194128Z-t061e-c1/mutants.log`，SHA-256 `ed80f872c94dd600a98bead38c8bee2aecb8a150da00925fb7363e575b5f5552`。

高、中级条数：各轮 4、4、4；收口复核 5，再复核 3。

## 收口复核之后的复核，第 2 次：没有通过

- 审核的差异：`143d09e..6dff2ea`
- 结论：changes_requested；高 0、中 1、低 1；没有后续待办。审核意见：以 `..` 开头的文件名已能正确识别
- 原始结果：`reports/runtime/codex-review-20261202T194219Z-rclosing.DUDfiU/review.json`（主工作区也存了一份），SHA-256 `47fca0e4963234f15feaa63d86b7f3426d9653077e2b966c72e348b8e35aaa87`

| 编号 | 级别 | 问题 | 核实 | 处理（`6518d3f`） |
|---|---|---|---|---|
| C2-01 | 中 | 悬空链接的相对目标里有“目录链接/..”时，`path.resolve` 先把它折掉了，而文件系统是先跟随目录链接再取上级 | 成立 | 求真实位置改为从根目录起逐个分量走：存在的链接就地跟随（链接自己的目标从它真实所在的目录读、按文本接上，不先折叠），遇到 `..` 取当前真实目录的上级，走到第一个不存在的分量后再按文本折叠（那以后不可能有链接）。用例：链接目标是 `current/../junit.xml`、`current` 指向设计目录里的 `screenshots`，判为重叠 |
| C2-02 | 低 | 相对 junit 用例回归时，按配置目录算出的错误落点会留在工作树 | 成立 | 两个可能的落点都在用例自己的目录里：运行目录放在 `reports/runtime` 下，按配置目录算的落点（`tests/e2e/reports`）运行前确认不存在、结束后删掉 |

变异检验（受测提交 `6518d3f`）：2 处（先按文本折叠再跟随、链接目标按给的目录读），都抓到。日志 `reports/runtime/mutants-20261202T195218Z-t061e-c2/mutants.log`，SHA-256 `15ec1d10437c9b9c01468b66c9ca89b086fe41df5e4cbf233113abba856b277a`。

高、中级条数：各轮 4、4、4；收口复核 5，再复核 3、1。

## 收口复核之后的复核，第 3 次：没有通过

- 审核的差异：`6dff2ea..b677a4f`
- 结论：changes_requested；高 1、中 2、低 0；没有后续待办。审核意见：链接目标里的 `..` 已正确处理
- 原始结果：`reports/runtime/codex-review-20261202T195300Z-rclosing.syMAXT/review.json`（主工作区也存了一份），SHA-256 `4379fe95848311bcd9cd8a71d0f3306f3c54a61678b11c8268da145c20289014`

| 编号 | 级别 | 问题 | 核实 | 处理（`ddbcdf7`） |
|---|---|---|---|---|
| C3-01 | 高 | 守卫对命令行给的 `--output` 先跟随链接再取上级，而 Playwright 先按文本折叠再清空：同一个值两边算出的目录可能不同 | 成立（上一次修复引入的回退） | 命令行的值先按 Playwright 的方式折叠（`path.resolve`），再求它的真实位置；链接自己的目标仍按文本逐分量跟随。用例：`work/linkout/../design/screenshots`（`linkout` 指向别处），被拒绝 |
| C3-02 | 中 | 相对 junit 用例的错误落点用固定的 `tests/e2e/reports`，那里原有的东西（悬空链接）会被删掉 | 成立 | 错误落点按本次运行目录的唯一名字算出，结束时只删这个名字 |
| C3-03 | 中 | `reports/runtime` 被 git 忽略，干净检出里不存在，`mkdtempSync` 会失败 | 成立 | 先 `mkdirSync(..., { recursive: true })` |

变异检验（受测提交 `ddbcdf7`）：1 处（命令行的值不折叠），抓到。日志 `reports/runtime/mutants-20261202T195758Z-t061e-c3/mutants.log`，SHA-256 `7a2d91e4efcf08e08d01ef1a3d7f619dd6a58e1c974f388f0948a61abaf37e17`。

高、中级条数：各轮 4、4、4；收口复核 5，再复核 3、1、3。

## 收口复核之后的复核，第 4 次：通过

- 审核的差异：`b677a4f..f600249`
- 结论：pass；高 0、中 0、低 0；没有后续待办。审核意见：上次三项都已修好（`--output` 的折叠与 Playwright 一致；相对 junit 用例只清理本次命名的目录；干净检出时先建 `reports/runtime`），这段差异没有新的高、中级问题，建议由人合并
- 审核没有核对的：按只读约束没有运行 G4，也没有重跑变异检验；审核用的检出里没有 `reports/runtime`，原始日志与哈希没有独立核对
- 原始结果：`reports/runtime/codex-review-20261202T195829Z-rclosing.720PRb/review.json`（主工作区也存了一份），SHA-256 `bc67bbb5e77fc346c91abb68e4335f564b19f20ba499307add418295afda7d2e`

高、中级条数：各轮 4、4、4；收口复核 5，再复核 3、1、3、0。按停审后的做法（复核修复差异直到通过，至多 5 次），第 4 次复核通过，审核结束。
