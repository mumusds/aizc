# T038 斜杠命令注册表与别名：第 1 片（审核记录）

审核者 Codex（只读）。本片动了后端接口与共享规则，审核强度 xhigh；规则见 `.claude/skills/codex-review/SKILL.md`，停审以后的做法同 `reports/evidence/T061/review.md`。

分支 `agent/t038-commands`，叠在 T061 第 3 片（`agent/t061-settings`，PR #39）之上，审核范围是 `f25e41e` 之后的改动。交付：
- `backend/app/commands.py`：注册表就是 `contracts/commands.json`（从源码树读，应用启动时就读）；按 docs/31 第 2.1 节匹配与解析（NFKC 与小写、前缀匹配、完全相等优先、其余按注册表顺序，解析用注册表自己的模式）。
- `listCommands`（R038）：注册表按合同的 `CommandList` 返回，任何已登录的调用方（合同的默认安全要求，不要求作用域）。只返回合同 `Command` 的字段：注册表里的 `empty_action`、`hints`、`options` 不在那个模式里（`additionalProperties: false`）。
- `frontend/packages/command-core`（docs/31 第 8 节，网页与以后的扩展共用；源码目录，它的用例由网页工作区的测试命令运行）：同一套规则的 TypeScript 实现，注册表作为构建输入导入；用例逐条跑向量，并核对每个命令的 id、方向、模式都在接口合同的枚举里。

与任务表步骤的出入：步骤写“后端提供 listCommands 原样返回注册表”，而 OpenAPI 的 `Command` 不允许多余字段，`CommandList` 也只有 `version`、`trigger`、`commands`。两者同为机器合同，这里按 OpenAPI 返回，并在报告里提出：要让接口调用方拿到 `empty_action`，需要改合同（加进 `Command`）。

开审前的变异检验（受测提交 `f692be8`；命令：Python 的向量、接口与合同用例，再 command-core 的用例）：14 处（两边各：不做 NFKC、不转小写、完全相等不排前、只输 `/` 时不列全部、无匹配不标 unknown、余下文字不去空白，以及接口返回全部字段、要求浏览器会话），抓到 12 处；没抓到的两处是“余下文字不去空白”：向量里没有末尾带空白的输入。`6ba817c` 两边各补一个用例，重跑这两处，都抓到。日志 `reports/runtime/mutants-20261202T231227Z-t038a/mutants.log`，SHA-256 `0ae50ba2214fc6ae3f35e23b8461f05cc1aea2d9432ba4e640d38cd561fd0b8e`；`reports/runtime/mutants-20261202T231227Z-t038a2/mutants.log`，SHA-256 `ce99c49946274deb41b2010c0768c15dc9450f81cca42b8d71a355e8f016f34d`。

## 第 1 轮

- 审核的提交：`f25e41e...19108ff`
- 结论：changes_requested；高 1、中 3、低 0；没有后续待办
- 原始结果：`reports/runtime/codex-review-20261202T231250Z-r1.Z0eDhO/review.json`（主工作区也存了一份），SHA-256 `7d6c452f4a25c00bd64baf372c12ed9d1e3825d04fe2841546a03173389aa6fc`

| 编号 | 级别 | 问题 | 核实 | 处理（`fdafaeb`） |
|---|---|---|---|---|
| R1-01 | 高 | 新增的 npm 工作区没有进 G1：合同检查要求每个工作区在 G1 里都有自己的测试命令，G0 因此失败 | 成立 | 不新增工作区（那要改 `quality/gates.json`，是护栏）：`command-core` 是源码目录，网页工作区的测试命令连同它的用例一起跑，类型检查也把它包括进去；扩展以后同样按路径引用。`validation/test_contracts.py` 172 个用例通过 |
| R1-02 | 中 | wheel 的打包配置从项目根之外取文件，从独立的 sdist 构建时取不到注册表 | 成立 | 去掉这段打包配置：仓库里没有任何地方构建 wheel（镜像的构建在 ops 的任务里），只做一半不如不做。API 从源码树读注册表，并在应用创建时就读：缺了它就在启动时停下，而不是第一个请求时。用例：注册表文件不在时 `create_app` 报错。打包随构建镜像的任务一起做 |
| R1-03 | 中 | 同一个正则文本，JavaScript 与 Python 的 `\s` 不同：U+0085 只对 Python 是空白，U+FEFF 只对 JavaScript 是空白，两边对 `/j<它>memo` 的判断相反 | 成立 | 两边都把注册表模式里的 `\s`、`\S` 读成同一个显式集合（两者的并集，按码点列出），`[\s\S]` 照旧表示任意字符；去掉余下文字两端空白也用这个集合。两边的用例：U+0085、U+FEFF 作分隔与末尾 |
| R1-04 | 中 | `empty_action` 在注册表里有七个命令没有，类型却写成必有，还靠类型断言收下 JSON | 成立 | 类型改为可选，方向与模式写成字符串，注册表不经断言直接赋给 `Command[]`，由 TypeScript 核对 JSON 的字段与类型；取值由用例对照接口合同的枚举。用例：没有与有 `empty_action` 的命令各一个 |

变异检验（受测提交 `fdafaeb`；命令：Python 的向量、启动、接口与合同用例，再网页端测试）：5 处（Python 与 TypeScript 各：按本语言的 `\s` 切分、按本语言的空白去两端；应用启动时不读注册表），全部抓到。日志 `reports/runtime/mutants-20261202T231902Z-t038a-r1/mutants.log`，SHA-256 `8bbfdc719af00747da6b8137902dd193f668ca7c87ece64f9195d987aea763ae`。

高、中级条数：4。

## 第 2 轮

- 审核的提交：`f25e41e...8b98cc0`，重点是 `fdafaeb`
- 结论：changes_requested；高 1、中 3、低 0；后续待办 1 条
- 原始结果：`reports/runtime/codex-review-20261202T231923Z-r2.sDrw2B/review.json`（主工作区也存了一份），SHA-256 `dd34a2033ee6ef7e132318eac02f4d4cd6f7bf04b582fa92dd355d38f7f579a9`

| 编号 | 级别 | 问题 | 核实 | 处理（`ac0dcd4`） |
|---|---|---|---|---|
| R2-01 | 高 | 应用启动时按源码目录找注册表，从 wheel 安装以后找不到，整个 API 起不来 | 成立 | 注册表放进包里：`backend/app/contracts/commands.json` 是指向合同文件的链接，与 `app/migrations/sql/0001_initial.sql` 指向 `database/001_initial.sql` 的做法相同，从源码树构建的 wheel 带的是文件本身。核对：`uv build --wheel` 后装进源码树之外的新环境，在那里读到 15 个命令、`create_app` 成功。用例：包里的注册表是指向合同文件的链接 |
| R2-02 | 中 | 两端运行时的 Unicode 版本不同，NFKC 结果不同（U+A7F1 在 Unicode 17 归一为 s，在 Python 3.12 的 Unicode 里未分配），同一输入选到的命令不同 | 成立 | 命令词只在由 ASCII、全角 ASCII 与基本平面的中日韩统一表意文字组成时才参与匹配：这些字符的 NFKC 在各版本里相同，其他字符的命令词在两端都不调出任何命令。两边的用例：U+A7F1、带圈的 g |
| R2-03 | 中 | 去尾部空白的正则在正文内部有长段空白时是平方时间 | 成立 | 改为从两端各扫描一次再切片。用例：内部 10 万个空格的正文，内部空白原样保留 |
| R2-04 | 中 | 手写的 `Command` 类型丢了字面量与部分字段，模式传不给命令栏 | 成立 | `registry.generated.ts` 由 `generate.ts` 从合同文件生成（保留字面量的常量），类型从它推出；用例核对生成的文件与合同一致（合同改了没重新生成就失败）。网页端的用例：每个命令的模式都能直接当作命令栏的 `InputMode`，导入命令可以读 `accepts_folder`。生成的文件里有合同里的中文，lint 对 `*.generated.ts` 只查样式规则，与 `contracts/i18n` 一样当作合同数据 |

后续待办：`validation/reference_v2.py` 与 `design/command-core.js` 仍按各自语言的空白规则解析；以后同步参考实现时核对 U+0085、U+FEFF 与本片显式空白集合的差异（参考实现与原型是护栏与设计，不在本片改）。

另：从 sdist 构建 wheel 在 T025 起就不成：sdist 里没有 `app/migrations/sql/0001_initial.sql` 链接指向的文件；注册表的链接同样如此。仓库里还没有任何地方构建 sdist 或 wheel，打包随构建镜像的任务（ops）一起做。

变异检验（受测提交 `ac0dcd4`）：5 处（Python 与 TypeScript 各：任何字符都参与匹配；只去开头的空白；生成的注册表与合同不一致；按源码目录找注册表），全部抓到。日志 `reports/runtime/mutants-20261202T232755Z-t038a-r2/mutants.log`，SHA-256 `bb821db1f91af13f737232a8b1e0c4c0dd64392b074615ed373069c781b55f5a`。

高、中级条数：4、4。第 2 轮没有比第 1 轮少；若第 3 轮仍不少于 4，按规则停审。

## 第 3 轮

- 审核的提交：`f25e41e...c2b3c29`，重点是 `ac0dcd4`
- 结论：changes_requested；高 1、中 2、低 1；后续待办 2 条
- 原始结果：`reports/runtime/codex-review-20261202T232803Z-r3.uAhrwU/review.json`（主工作区也存了一份），SHA-256 `bcc80a6be107a2e00234cbdb242ff8f258e40b7685c998eab8e75810ead3c329`

| 编号 | 级别 | 问题 | 核实 | 处理（`00e4e10`） |
|---|---|---|---|---|
| R3-01 | 高 | 归一化之前按字符范围过滤，漏掉了合法的情形：`ⓙ` 的 NFKC 就是加密的别名 `j`，两端却都当成未知命令（原型解析为加密） | 成立（第 2 轮的修法把规则改窄了） | 去掉字符范围的限制，改为把 NFKC 固定在一个 Unicode 版本上：`backend/app/command_fold.json` 由 API 用 Python 3.12 的数据（Unicode 15.0，项目固定的版本）一次写出，内容是 NFKC 结果全由键的字符（ASCII 字母数字与中日韩统一表意文字）组成的每个字符及其结果，共 2410 条；两端都按这份文件折叠，再把 ASCII 字母转小写，不用各自运行时的归一化。不在表里的字符折叠不成键里的字符，原样保留，与按 NFKC 判断的结果相同。用例（两端）：`/ⓙ 会议纪要` 与 `/j 会议纪要` 结果相同；U+A7F1（Unicode 17 起才归一为 s）不调出命令；康熙部首“⾏”折成“行”，`排⾏` 是排行。Python 的用例还核对这份文件就是当前 Python 算出的表（换了 Unicode 版本就失败，按注释重新写出） |
| R3-02 | 中 | 网页构建只用已提交的生成文件，合同改了别名，单独构建网页仍是旧值 | 成立 | 网页工作区加 `prebuild`：构建前先从合同重新生成 `registry.generated.ts`。核对：临时给 `/回顾` 加一个别名，构建以后生成文件里有它；随后还原合同与生成文件 |
| R3-03 | 中 | lint 对 `frontend/**/*.generated.ts` 一概豁免文案检查，别的生成文件也能放进界面文案 | 成立 | 只豁免 `frontend/packages/command-core/src/registry.generated.ts` 这一个有用例逐字核对的文件。lint 用例：这个文件放行，别处同名、别的 `.generated.ts` 照样拒绝 |
| R3-04 | 低 | 网页端的模式用例里，长度比较恒真 | 成立 | 改为核对导入命令的模式是 `import`、模式里有加密的 `secret`；编译期的 `InputMode` 检查保留 |

后续待办：（一）步骤要求“原样返回注册表”，接口按 OpenAPI 的封闭模式投影；调用方要 `empty_action` 等字段，先按 ADR 流程改合同（报告里提出）。（二）以后的打包任务要一并核对迁移 SQL 与命令注册表都进了分发产物。

变异检验（受测提交 `00e4e10`）：6 处（Python：不按表折叠、不转小写；TypeScript：不按表折叠、改用运行时的 NFKC；表与当前 Python 算出的不一致；lint 豁免全部生成文件），全部抓到（“运行时的 NFKC”由 U+A7F1 的用例抓到：Node 26 带的是 Unicode 17）。日志 `reports/runtime/mutants-20261202T233503Z-t038a-r3/mutants.log`，SHA-256 `c48460a08a10c84ffcbc7f5c043f0e95900ab9ece7c352bd8e2e99fda2fc0a2b`。

高、中级条数：4、4、3。

## 第 4 轮

- 审核的提交：`f25e41e...3db5549`，重点是 `00e4e10`
- 结论：changes_requested；高 0、中 1、低 1；后续待办 2 条（同前：接口按 OpenAPI 投影；打包任务核对分发产物）。审核意见：两端都通过全部 39 条向量
- 原始结果：`reports/runtime/codex-review-20261202T233503Z-r4.OidkGl/review.json`（主工作区也存了一份），SHA-256 `a35b598f8374f6b7c316638e4cac2a011b26e66fb646e3adccdd920fa03c8fe5`

| 编号 | 级别 | 问题 | 核实 | 处理（`6688144`、`31308a7`） |
|---|---|---|---|---|
| R4-01 | 中 | 已不可能匹配的长命令词仍逐字符折叠全文：2 MiB 无空白的粘贴，前端解析一次 95–154 毫秒，超过一帧 | 成立 | 从注册表算出最长的键（8 个字符，discover）；命令词的字符数超过它就不再折叠，直接不调出命令（折叠不会变短：每个字符折成一个或更多）。前端按 UTF-16 单元先粗判，超过时再按码点数（代理对算一个）。两端的用例：2 MiB 的输入照样判为未知、原文完整保留，耗时不到 50 毫秒（Python 约 5 毫秒，不提前停是一百多毫秒）；九个字符的词不调出命令；七个数学粗体字母（14 个 UTF-16 单元）仍折成 kaiyuan |
| R4-02 | 低 | 解析结果的命令类型是 `string`，丢了生成的 `CommandId` | 成立 | `Parsed.command` 改为 `CommandId \| null`；网页端用例在编译期核对 |

变异检验：受测提交 `6688144`，3 处（前端不提前停、前端按 UTF-16 单元数判断、Python 不提前停），抓到 2 处；“Python 不提前停”没抓到：结果对、只是慢，Python 的用例没有量时间。`31308a7` 给它加上耗时上限，重跑这一处，抓到。日志 `reports/runtime/mutants-20261202T234643Z-t038a-r4/mutants.log`，SHA-256 `5e0d524516ac0e7b9a5fbd61b1356cff587b383349560d8342cb69e6daa6817e`；`reports/runtime/mutants-20261202T234643Z-t038a-r4b/mutants.log`，SHA-256 `47a5ae4aeaad208289613b392140bbd914b433c1765e49b9cac42cf0504c0102`。

高、中级条数：4、4、3、1。

## 第 5 轮

- 审核的提交：`f25e41e...f953be8`，重点是 `6688144`、`31308a7`
- 结论：changes_requested；高 0、中 1、低 0；后续待办 2 条（同前）。审核意见：两端都通过 39 条向量，77 个名称与别名都命中所属的命令
- 原始结果：`reports/runtime/codex-review-20261202T234643Z-r5.AulnXI/review.json`（主工作区也存了一份），SHA-256 `addfbedf73a4084541a2103e05f87e20cac875ebafa0faef2ac2c36291f8af89`

| 编号 | 级别 | 问题 | 核实 | 处理（`e3e9483`、`0b7b277`） |
|---|---|---|---|---|
| R5-01 | 中 | 前端数字符时把每个低代理项都当作前一个字符的后半，不看它前面是否真有高代理项：大量孤立的低代理项仍能绕过提前返回，逐字符折叠全文 | 成立 | 一个字符至多两个 UTF-16 单元：超过最长键两倍单元数（16）的词直接算超长；不超过的按字符串迭代器数码点（孤立代理项各算一个）。用例：`discover` 加一个孤立低代理项不调出命令；一百万个孤立低代理项的词，`matchCommands` 不到 10 毫秒（只数码点而不先按单元判断要 30 毫秒左右） |

变异检验：受测提交 `e3e9483`，2 处（数码点时跳过低代理项、去掉按单元数的判断），都没抓到。前一处等价：不超过 16 个单元时，少数一个孤立代理项只会让折叠多走几个字符，结果相同（这样的词不可能是键的前缀）。后一处只是慢：用例当时量的是整个解析、上限 50 毫秒太松。`0b7b277` 改为只量 `matchCommands`、上限 10 毫秒，重跑后一处，抓到。日志 `reports/runtime/mutants-20261202T235219Z-t038a-r5/mutants.log`，SHA-256 `c9964c35d956f70749c69108df314c6ac12cb266d908e776f1b94c60b606adcb`；`reports/runtime/mutants-20261202T235219Z-t038a-r5b/mutants.log`，SHA-256 `eca4b4b9cade73f2a4dd8aca4b40023f5ff0e505fe323248a9c02d166af00677`。

高、中级条数：4、4、3、1、1。第 5 轮没有比第 4 轮少；第 4 轮比第 3 轮少，停审规则还没到，进第 6 轮。

## 第 6 轮

- 审核的提交：`f25e41e...6e9154f`，重点是 `e3e9483`、`0b7b277`
- 结论：changes_requested；高 0、中 1、低 0；后续待办 2 条（同前）。审核意见：第 5 轮的长度修复有效，两端都通过 39 条向量与 77 个键的前缀排序检查
- 原始结果：`reports/runtime/codex-review-20261202T235219Z-r6.2h8ndL/review.json`（主工作区也存了一份），SHA-256 `88b04667a83d5965672c37256e5974ee716dbb5eb1a669a6da95232116aaba75`

| 编号 | 级别 | 问题 | 核实 | 处理（`b4f8e03`） |
|---|---|---|---|---|
| R6-01 | 中 | 注册表的用例要求导入模块旁的文件是链接、且解析到仓库的合同文件：装好的 wheel 带的是文件本身，内容正确也会判失败 | 成立 | 源码树的链接按仓库里的路径核对（是链接、指向合同文件）；导入模块实际读的注册表按内容与合同文件逐字节比较。核对：装在源码树之外的 wheel 读的文件不是链接、内容与合同一致，源码树的链接正确；把源码树的链接换成复制的文件，用例失败 |

高、中级条数：4、4、3、1、1、1。第 6 轮不少于第 5 轮，第 5 轮不少于第 4 轮，按规则停审，不再加轮；对本轮的修复差异做收口复核。

## 收口复核：通过

- 审核的差异：`6e9154f..4004478`（第 6 轮的修复）
- 结论：pass；高 0、中 0、低 0；后续待办 2 条（同前：打包任务核对从 sdist 构建的分发产物里有注册表与迁移 SQL；接口按 OpenAPI 投影，调用方要 `empty_action` 等字段须先改合同）。审核意见：源码树的断言仍会拒绝用普通副本替代链接，运行时的断言逐字节核对导入模块用的注册表，消除了对 wheel 里文件类型的误判；没有新的高、中级问题
- 原始结果：`reports/runtime/codex-review-20261202T235746Z-rclosing.38jec0/review.json`（主工作区也存了一份），SHA-256 `041373835b3d8e1f9b22ae1bc3bef854a5988d7581eadc926dbeddcb772f42ed`

高、中级条数：各轮 4、4、3、1、1、1；收口复核 0。收口复核通过，审核结束。
