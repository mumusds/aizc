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
