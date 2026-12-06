# T029 第 6 片：G5 的入口，审核记录

Codex（GPT-6.2-Astra，只读，effort xhigh：G5 会产生费用、涉及计费授权与密钥，按 CLAUDE.md 是高风险改动）审核本片。基点 `2d95830`（main）。审核合同在 `reports/runtime/t029-g5/contract-<轮>.txt`，收口复核是 `contract-closing*.txt`：范围、改动与取舍，ADR-036 第 12 条、docs/18、docs/40、ADR-025 的相关原文；从第 2 轮起另附上一轮的处理。

本片只改测试与文档，不改产品代码。按 ADR-036 第 12 条，G5 的入口属护栏改动，由人合并：
- `tests/live_model.py`（G5 与 G6 共用）：
  - `refusal`：不能运行 tests/evaluation 的理由，或 None。依次要求 `--run-live`；不带 `--showlocals`；不用 `python -O`；`TECHVAULT_RUN_LIVE_TESTS=1`；模型与金额都给了；地址是 https；密钥不在地址或模型名里；金额是 setAISettings 收的数（接口自己的 Price 与 Budget 校验器）；最后才问计费授权。理由里不引用所给的值，环境以 `Env` 传递。
  - `filtered`：带 `--run-live` 的运行只运行 tests/evaluation，并且运行全部（REQUIRED 的用例各一次，每个 .py 文件都有条目，插件筛选前后条目相同）。
  - `approved`：按 scripts/run_gates.py 在启动 G5 之前的做法判定（main_billing、load_approvals、remote_main）。只问本仓库自己配置的 origin。三步期间去掉 git 的本地变量与 TECHVAULT_LIVE_*。git、文件或验签出错都不批准。
  - `exercise`：经 setAISettings 存下唯一的条目，再经 egress 发一次合成文本的调用，不给替身。保存与调用抛出的异常只以类型传出。`_watched` 记下每次网络发送的结果。
  - `check`：核对用的是正式适配器而不是替身，服务商的回复写明模型版本，`send` 交给调用方的回复与服务商的一致，运行记下用量与费用，记下的内容里没有密钥（原样、JSON 转义或百分号编码）。
  - `record`：把调用结果写到 `reports/runtime/g5/`，已发出却失败的调用也写。写之前查密钥。
- `tests/conftest.py`：`--run-live` 选项；`pytest_collection_modifyitems` 是最外层的包装，按 `filtered` 与 `refusal` 判定，有理由就以用法错误（退出码 4）结束；LiveDatabase 的连接串不进 repr。
- `tests/evaluation/test_live_model.py`（G5 的连通性用例）与 `tests/evaluation/test_evaluation_set.py`：人签名的评测集（ADR-025，T099）接入之前，后者一直失败，所以 G5 不会只凭一次调用通过。
- `tests/security/test_live_model_entry.py`（G6，不连真实模型、不产生费用）。
- `docs/20_DEVELOPMENT_GUIDE.md` 第 4 节：G5 怎么运行、要什么、证据写在哪里。

变异的命令是 `reports/runtime/t029-g5/run.sh`（只跑 `tests/security/test_live_model_entry.py`，`-W error`）。每批的 `mutants.log` 第一行写着它在哪个提交上跑。

审核之前：变异 `spec1.json`（15 个，在 `4e95453` 上跑）全部被抓到（`batch1/mutants.log`，SHA-256 `4d7f21feca5c780fa154b2c5c6d430f1a60a71101155a3d43ff05e9da3fb0b26`）。

## 第 1 轮（两遍）

审核 `2d95830..4e95453`，合同 `contract-1.txt`。按规定跑两次：

| 运行 | 审核结果 | SHA-256 | 结论 |
|---|---|---|---|
| A | `reports/runtime/codex-review-20261206T051826Z-r1.iNUnnc/review.json` | `567e601ae2cf13b3da7d4be599fb57a5e2e05b90509adedeb363f813918285d1` | 4 高 4 中 |
| B | `reports/runtime/codex-review-20261206T051846Z-r1.wch3CS/review.json` | `c8983f7dcbb9afc58aab8e1d94b69a3d0f432636a263c867b4d6fd8ed7a3a63d` | 4 高 5 中 |

A 的 8 条 B 都报了（编号有两处对调：A 的 R1-06、R1-07 是 B 的 R1-07、R1-06），B 另有 1 条（R1-09）。捕获—再捕获估计总数 8×9/8 = 9，合起来见到 9 条，没看到的大约 0 条。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R1-01 | 高 | `approved()` 只调用 `approvals.check(root)`，读本地引用、不刷新远端：人在别处把撤权合进 main 后，直接运行 pytest 仍按旧的 origin/main 进入真实调用（A、B） | 成立 | 按 scripts/run_gates.py 在启动 G5 之前的做法判定：先取 origin 的 main 现在的样子（`main_billing`），再看本分支（`load_approvals`），最后核对 origin 的 main 没有前进（`remote_main`）；放在最后问（`95429c4`）。G6 用替身的 run_gates 逐步验证三步各自拒绝、三步都同意才批准（`803212e`） |
| R1-02 | 高 | 识别 tests/evaluation 用的是收集到的路径的拼写，经符号链接收集时漏判，用例本身又不再检查（A、B） | 成立 | 收集钩子先解析链接再判断；G5 的用例在调用前自己再判一次（`95429c4`）。第 2 轮起换成 `filtered` 的整体比较 |
| R1-03 | 高 | 设置接口返回 422 时，`--showlocals` 的回溯打印持有明文密钥的局部变量（A、B） | 成立 | 拒绝 `--showlocals`；持有密钥的帧不进回溯；`check` 失败时不显示密钥（`95429c4`） |
| R1-04 | 高 | tests/evaluation 只有这一条用例，它通过，run_gates 就把 G5 记为 PASS，不需要人签名的评测集（ADR-025）（A、B） | 成立 | `tests/evaluation/test_evaluation_set.py` 在评测集（T099）接入之前一直失败（`95429c4`） |
| R1-05 | 中 | 成功的调用不留模型版本与用量的证据，数据库随会话删除（docs/18 第 5 节）（A、B） | 成立 | `record` 把模型、回复写明的版本、词元与费用写进 `reports/runtime/g5/`，不含密钥（`95429c4`） |
| R1-06 | 中 | 守卫接受的正价格（如 `1e-400`）保存时下溢为 0（A 的 R1-06、B 的 R1-07） | 成立 | 金额必须经得起按 JSON 数发送（`95429c4`）；第 2 轮改用接口自己的校验器 |
| R1-07 | 中 | 只看 scheme，没有主机的 `https://` 也通过；非法方括号主机让 `urlsplit` 抛出带输入值的 `ValueError`（A 的 R1-07、B 的 R1-06） | 成立 | 用 `app.config.plain_http_url`（不抛异常）：https、有主机、不带凭据、查询与片段（`95429c4`） |
| R1-08 | 中 | 指南把工作区每日预算写成计费的硬上限；ADR-036 第 3 条说预留之外实际费用可能更高（A、B） | 成立 | docs/20 改为预算约束的是预留，服务商可能多收；`check` 核对预留不超过预算，不核对实际费用（`95429c4`） |
| R1-09 | 中 | G6 的脱敏断言在整个输出里找 `0.05` 这类普通数字，pytest 的“no tests ran in 0.05s”会让正确的拒绝偶发失败（B） | 成立 | G6 改用不会碰巧出现的数（价格 0.1513、0.6029，预算 8093.71）（`95429c4`） |

修复在 `95429c4`，加测试在 `803212e`。变异 `spec2.json`（15 个，在 `95429c4` 上跑）12 个被抓到（`batch2/mutants.log`，SHA-256 `f836218ed10b95811fecfe93541c82a6251e402efbdea1df1537d9146f795c82`）：没抓到的是不取 origin 的 main、不核对它前进、`check` 用断言显示密钥。`803212e` 补了替身 run_gates 的三步用例，并让 `_script` 每次重新加载脚本（复用另一个根目录加载过的模块会在旧的 `__file__` 下跑新代码）。`spec3.json`（4 个，在 `803212e` 上跑）抓到 3 个（`batch3/mutants.log`，SHA-256 `e51163e99bcc375ecedf29a877f6adc9f2ff8eba7070013ef04012dc3b194526`）；仍没抓到的“`check` 用断言显示密钥”在第 3 轮 R3-05 改成显式 `raise` 后由 `batch6` 的 `record-check-asserted` 抓到。

## 第 2 轮

审核 `2d95830..803212e`，合同 `contract-2.txt`。审核结果 `reports/runtime/codex-review-20261206T053358Z-r2.gr83U2/review.json`（SHA-256 `ff58e3bcc1ed7bd963a7837455e7870aca4a3dde6a3c2dfd2ed9dbbbdb567414`）：4 高 3 中。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R2-01 | 高 | 用 `-k`、`-m`、`--deselect`、`--lf` 或 `--ignore` 筛掉评测集的用例后，G5 仍可能只凭连通性用例判为 PASS | 成立 | 根 conftest 里 `pytest_collection_modifyitems` 的最外层包装比较任何筛选前后的条目，tests/evaluation 的每个测试文件都必须收集到（`2ecbd06`）；变异发现只比文件不比条目，`46d6578` 补了逐条比较的用例 |
| R2-02 | 高 | 保存设置抛出异常时，回溯仍可能显示密钥 | 成立 | setAISettings 与调用抛出的异常只以类型传出（`Blocked` 带它的固定原因），在 `except` 之外抛出；环境以 `Env` 传递，repr 不显示内容（`2ecbd06`） |
| R2-03 | 高 | G6 的临时仓库继承调用方的 `GIT_*` 变量，可能改写调用方的 Git 索引 | 成立 | 临时仓库不带调用方的任何 `GIT_*` 变量；用例核对诱饵索引与配置没有变化（`2ecbd06`） |
| R2-04 | 高 | 序列化之后再找密钥，漏掉 JSON 转义的明文 | 成立 | 写证据之前在每个原始值里找密钥原样与 JSON 转义的形式；运行与条目解码后再找（`2ecbd06`） |
| R2-05 | 中 | 已经发出却失败的计费请求不留 G5 证据 | 成立 | 发出后抛出的调用照样得出结果，在 `check` 失败之前写下（`2ecbd06`） |
| R2-06 | 中 | 守卫认定有效的三项金额都会被设置接口拒绝 | 成立 | 用接口自己的 Price 与 Budget 校验器；G6 的值是 setAISettings 收的数（`2ecbd06`） |
| R2-07 | 中 | 服务商不返回模型版本时，检查仍然通过 | 成立 | `check` 要求回复写明模型版本（`2ecbd06`） |

跟进意见：执行器启动 G5 之后才发现撤权（收集阶段的复核），pytest 以退出码 4 结束，`scripts/run_gates.py` 把它记为 FAIL；ADR-036 第 12 条要求未授权记为 NOT_RUN。改执行器是护栏改动，不在本片范围，记在“遗留”。第 3 轮、第 4 轮、收口复核都重复了这一条。

修复在 `2ecbd06`、`46d6578`。变异 `spec4.json`（20 个，在 `2ecbd06` 上跑）19 个被抓到（`batch4/mutants.log`，SHA-256 `7fe2222dda4ef722be62243229e9b202d7b9d80cacf103018ea07a873c859a0f`）：没抓到的是筛选只比文件不比条目。`46d6578` 补了直接调用 `filtered` 的用例，`spec5.json` 在 `46d6578` 上抓到它（`batch5/mutants.log`，SHA-256 `9e704dd45ae42c051da92cb038fd90edbaf6944b1c3386660f55c635d83472bd`）。

## 第 3 轮

审核 `2d95830..46d6578`，合同 `contract-3.txt`。审核结果 `reports/runtime/codex-review-20261206T055953Z-r3.9iLjhd/review.json`（SHA-256 `4ad9af0f04c2965bf994fcf294e8c6f0285b0e0d3896b2dd2117782c106b7e5c`）：5 高 2 中。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R3-01 | 高 | `-o python_files=...` 覆盖 pytest 的文件发现规则，应运行的评测清单跟着缩小 | 成立 | `filtered` 按 REQUIRED（各一次）与 tests/evaluation 下每个 .py 文件判定，不依赖 pytest 的发现规则（`8f20b2d`）；子进程用例在 `c57e9c7` |
| R3-02 | 高 | 评测用例全部筛掉时，同一次运行里的其他测试可以替 G5 通过门禁 | 成立 | 带 `--run-live` 时只许运行 tests/evaluation，且必须有它的条目（`8f20b2d`） |
| R3-03 | 高 | `Seen` 默认的 repr 包含回复里的模型名：服务商回显密钥时，`record` 正确拒写，pytest 的长回溯却把 `seen` 参数打印出来 | 成立 | `Seen` 显示为 `Seen(...)`（`8f20b2d`） |
| R3-04 | 高 | 真实的授权核验继承调用方的 Git 仓库定位变量（`GIT_DIR` 等） | 成立 | `approved()` 在没有 `git rev-parse --local-env-vars` 所列变量的环境里跑执行器的三步，之后放回（`8f20b2d`）；子进程用例在 `c57e9c7` |
| R3-05 | 高 | 写证据之前的密钥检查是断言，`python -O` 会去掉它 | 成立 | 用 `-O` 运行在任何测试之前被拒绝；`record` 与 `check` 以显式 `raise` 拒绝密钥（`8f20b2d`）；子进程用例匹配只有本守卫才说的“its checks are assertions”（`c57e9c7`：pytest 自己在 `-O` 下也会提示“are you using python -O?”） |
| R3-06 | 中 | 收到却没通过输出校验的回复丢了服务商的模型版本 | 成立 | 出口拒绝回复时仍保留网络上收到的状态与版本，写进证据（`8f20b2d`） |
| R3-07 | 中 | G6 没有单独核对计费请求的 16 个词元上限 | 成立 | G6 单独断言请求的 `max_tokens` 为 16 与合成消息原文（`8f20b2d`） |

跟进意见：共用夹具 `LiveDatabase` 默认的 repr 含 `admin_url`，带着测试库超级用户的口令。随本轮修复把三个连接串设为 `field(repr=False)`（`8f20b2d`）。

修复在 `8f20b2d`、`c57e9c7`。变异 `spec6.json`（15 个，在 `8f20b2d` 上跑）12 个被抓到（`batch6/mutants.log`，SHA-256 `571df88d2033b5484ea954cbd7fa580e234e90919a0c5c3d44ec428c01c85917`）：没抓到的是按 `python_files` 找文件、不问 git 有哪些本地变量、不把 `sys.flags.optimize` 传给守卫。最后一个本来就被一条用例“抓到”，但那条用例匹配的是 pytest 自己的提示，而且守卫被跳过后核验去取了真实的 origin。`c57e9c7` 补了用例，子进程带 `GIT_ALLOW_PROTOCOL=none`（跳过的检查不会再连到远端），并匹配守卫自己的措辞。`spec7.json`（3 个，在 `c57e9c7` 上跑）全部被抓到（`batch7/mutants.log`，SHA-256 `887f720ade92a221450abc003056bb51a821bb209c1fb9042e74c0feafef3ac1`）。

## 第 4 轮

审核 `2d95830..c57e9c7`，合同 `contract-4.txt`。审核结果 `reports/runtime/codex-review-20261206T061843Z-r4.YWiyl6/review.json`（SHA-256 `753484cdfc787e539589062c9db4692dc245c25ddcea525876639da584ec3387`）：3 高 4 中。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R4-01 | 高 | 授权核验仍受调用方全局或系统配置里 `url.<base>.insteadOf` 的影响，问的不是本仓库的 origin | 成立 | `_origin_as_configured`：本仓库配置里恰好一个 `remote.origin.url`，各级配置合起来也只有它，`git ls-remote --get-url origin` 也是它；否则不批准。保留全局配置的凭据助手（私有 origin 需要它）（`0507c05`） |
| R4-02 | 高 | 密钥混在模型名或地址路径里时，拒绝发生在明文存进数据库之后 | 成立 | `refusal` 在保存任何东西之前拒绝地址或模型名里含密钥（原样或百分号编码）的配置；`LiveModel` 显示为 `LiveModel(...)`（`0507c05`） |
| R4-03 | 高 | 嵌套过深的回复再解析时抛出 `RecursionError`，证据丢失，回溯可能打印原始回复 | 成立 | 回复按 `adapter.parse` 的方式读（它接住 `RecursionError`）；`_holds` 不用递归，密钥以 `SecretStr` 传入（`0507c05`）；十万层的用例在 `beb8c76` |
| R4-04 | 中 | 真实的授权脚本抛出系统异常时，长回溯里的帧可能带着计费密钥 | 成立 | 三步期间环境里没有模型的变量；git、文件或验签出错一律不批准（`0507c05`） |
| R4-05 | 中 | 失败证据把还没写出的请求记为已发送，也丢了已经收到的 HTTP 状态 | 成立 | 在 `outbound.post_json` 外记下每次网络发送的结果：连接之前被拒（`Refused`）不算发送；回复被截断（`Unavailable`）保留它的状态（`0507c05`） |
| R4-06 | 中 | G6 的临时仓库删掉全部 `GIT_*` 变量，也就去掉了 `GIT_ALLOW_PROTOCOL` 的限制，并读用户的全局配置（钩子、地址改写） | 成立 | 临时仓库不读用户与系统的 git 配置，只连本地仓库（`GIT_CONFIG_GLOBAL=/dev/null`、`GIT_CONFIG_NOSYSTEM=1`、`GIT_ALLOW_PROTOCOL=file`）（`0507c05`） |
| R4-07 | 中 | 未签名的用例在推送时已经更新了 `refs/remotes/origin/main`，“取到的是目标仓库”的断言在调用 `approved` 之前就成立 | 成立 | 推送之后删掉跟踪引用，只有核验时的取回能把它带回来（`0507c05`） |

另外，临时仓库现在带着 `contracts/decisions.json` 与一个合成的签名人：未签名的授权因为签名不对而被拒，不是因为读不到文件或仓库“未配置”（`0507c05`）。

修复在 `0507c05`、`beb8c76`。变异 `spec8.json`（15 个，在 `0507c05` 上跑）13 个被抓到（`batch8/mutants.log`，SHA-256 `7ba13f61d10d3f8d8fc4833f6162e0fb30f69eb7a2c985f99e44c4f9b129cfd4`）。没抓到的两个：
- `origin-added-allowed`（只比 `ls-remote --get-url` 与本仓库的那一个，不比各级配置合起来的列表）判为等价：取回用的是列表里的第一个地址；在本仓库配置之前加进来的地址（全局、系统）会让 `ls-remote --get-url` 不同而被拒；之后的（命令行、环境里的配置）随 git 的本地变量一起去掉；本仓库配置里经 `include` 加在后面的不是第一个，取回的仍是本仓库自己的 origin。
- `holds-recursive-key-arg` 的触发条件写错了（没有走到要变异的代码）。改成真正的递归写法 `holds-recursive`，`beb8c76` 加了十万层嵌套的用例，`spec9.json` 在 `beb8c76` 上抓到它（`batch9/mutants.log`，SHA-256 `86a9f106974e68d688ce661e24f49ea0162dea143c17463a1fb60ab878f7fe34`）。

收敛检查：第 2、3、4 轮的高、中级条数是 7、7、7，第 4 轮不少于第 3 轮、第 3 轮不少于第 2 轮，按规定停审，对第 4 轮的修复差异（`c57e9c7..beb8c76`）做收口复核。

## 收口复核

审核 `c57e9c7..beb8c76`，合同 `contract-closing.txt`。审核结果 `reports/runtime/codex-review-20261206T064054Z-rclosing.U4Z6Gd/review.json`（SHA-256 `bc0bde3915b4cbc44bfafc1566cb09feba1cf2509d5217b8c95ba603e3755a9d`）：1 高 3 中，不通过。按用户定下的做法，修复之后只复核修复差异，直到通过。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| C-01 | 高 | 模型名里只把密钥的一个字符写成百分号编码，仍会进数据库与评测报告 | 成立 | `refusal` 用 `_holds` 在地址与模型名里找密钥：原样、JSON 转义或百分号解码一次后；`_holds`（因而 `record`）也找百分号编码的密钥（`eaf1c17`） |
| C-02 | 中 | 授权核验仍把模型的环境变量传给第一个 git 调用 | 成立 | `approved()` 在第一个 git 调用之前去掉所有 `TECHVAULT_LIVE_` 变量，直到结束（`eaf1c17`） |
| C-03 | 中 | 最后一次数据库检查（出口的最后决定）在写出任何东西之前失败时，证据把请求记为已发送 | 成立 | 只有 `outbound` 调用了 `ready()` 之后才算写出（`eaf1c17`） |
| C-04 | 中 | 成功路径丢掉了调用方实际收到的回复，核对的是网络上的回复 | 成立 | 成功时状态与版本取 `send` 交给调用方的回复，`send` 抛出时才取服务商的（`eaf1c17`）；第 1 次复核认为这样仍不完整，见下 |

跟进意见：回复的 `model` 含 JSON 转义的孤立代理码点时，`record()` 以 `ensure_ascii=False` 生成的字符串无法按 UTF-8 写入，已发出的调用可能留下空证据文件。随修复改成 ASCII 的 JSON（`eaf1c17`）。

变异 `spec10.json`（7 个，在 `eaf1c17` 上跑）全部被抓到（`batch10/mutants.log`，SHA-256 `824b91ce8eee08d4ec2efcf6b2593c2dcbb1f454d211937b4bb3ee1032071220`）。

### 第 1 次复核

审核 `beb8c76..eaf1c17`，合同 `contract-closing2.txt`。审核结果 `reports/runtime/codex-review-20261206T065233Z-rclosing.zSlKhz/review.json`（SHA-256 `5dd244b2edb2c06e7a58d4d8f2d02f836206c8d29e40f1ff43eb2957a3816b74`）：0 高 1 中，不通过。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| C-04 | 中 | 成功路径混用调用方的回复与服务商的回复：`send` 正常返回却漏了 `return reply`（返回 `None`）时，回退到网络记录，200 与模型版本让 `check` 通过；`send` 把服务商的 `m-g5-2026-12-01` 换成非空的别名 `m-g5` 时 `check` 也通过，`record` 把别名写成服务商的版本 | 成立 | 两边分开保留：`Seen` 的 `status`、`reply_model` 只取网络上最后一次回复（服务商说的）；新加的 `given_status`、`given_model` 只在 `send` 交回 `outbound.Reply` 时取它的。`check` 要求两边的状态与版本一致；证据保留服务商的，另在 `given` 下写 `send` 交回的；docs/20 同步（`3e6e73a`）。G6：服务商正常回复后，`send` 交回状态 502、没有版本、别名 `m-g5` 或 `None`，四种 `check` 都失败，证据里仍是 200 与 `m-g5-2026-12-01` |

变异 `spec11.json`（5 个，在 `3e6e73a` 上跑）全部被抓到（`batch11/mutants.log`，SHA-256 `899b09f182bb45803176795f8cedbf32ba2348016e117d86b6ef98874a36543b`）：不核对交回的状态、不核对交回的版本、服务商的版本改取交回的、`send` 交回 `None` 时退回网络记录、证据不写 `given`。

### 第 2 次复核

审核 `eaf1c17..3e6e73a`，合同 `contract-closing3.txt`。审核结果 `reports/runtime/codex-review-20261206T070546Z-rclosing.4jstKT/review.json`（SHA-256 `d0c52edf3093975a06490b51080c86613f73956adbfe3bd0adf4702bca6bb662`）：0 高 1 中，不通过。Codex 认为 C-04 的实现正确，没有新的运行时问题。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| C-04-TEST | 中 | 四个不一致的反例只核对证据里服务商的状态与版本，不核对 `given`：证据把服务商的两个字段复制到 `given`（`send` 交回 `None` 时也写 200 与正式版本），G6 照样通过 | 成立 | 每个反例给出 `given` 的预期（502 与正式版本；200 与 null；200 与别名 `m-g5`；两个 null），读回证据后断言精确相等（`1462b23`） |

变异 `spec12.json`（3 个，在 `1462b23` 上跑）全部被抓到（`batch12/mutants.log`，SHA-256 `14fdde3f36633ae89f6420b1053e7426a2f936c31c8086396b1469cd609290e8`）：证据的 `given` 复制服务商的两个字段、只有状态取交回的、只有版本取交回的。

`3e6e73a` 上的 tests/security 运行在这次修复之前停掉（`g6-3e6e73a-stopped-superseded.log`，不作证据），在 `1462b23` 上重跑。

### 第 3 次复核

审核 `3e6e73a..1462b23`，合同 `contract-closing4.txt`。审核结果 `reports/runtime/codex-review-20261206T071028Z-rclosing.zcuIRC/review.json`（SHA-256 `aa69d97aeb39db2ac3802e66bb27acc346e03372195ea98d599140a6a2f65fe8`）：0 高 0 中 0 低，通过。Codex 的结论：四个反例都从 `record` 写出的 JSON 核对 `given` 的状态与版本，同时核对服务商的原始回复，任一字段误写为服务商的值都会触发断言；本次差异没有引入高、中级问题。

## 统计

| 轮 | 高 | 中 | 低 | 误报 | 出自上一轮修复 |
|---|---|---|---|---|---|
| 1（A ∪ B） | 4 | 5 | 0 | 0 | — |
| 2 | 4 | 3 | 0 | 0 | 2（R2-03 出自 `803212e` 的临时仓库，R2-04 出自 `95429c4` 的证据） |
| 3 | 5 | 2 | 0 | 0 | 4（R3-01、R3-02 出自 `2ecbd06` 的 `filtered`，R3-05 出自 `2ecbd06` 的密钥检查，R3-06 出自 `2ecbd06` 的失败证据） |
| 4 | 3 | 4 | 0 | 0 | 4（R4-03 出自 `2ecbd06` 读回复版本，R4-05 出自 `8f20b2d` 保留网络回复，R4-06 出自 `2ecbd06` 的临时仓库环境，R4-07 出自 `803212e` 的未签名用例） |
| 收口复核 | 1 | 3 | 0 | 0 | 3（C-01 出自 `0507c05` 的模型名检查，C-03 出自 `0507c05` 的 `_watched`，C-04 出自 `2ecbd06` 的失败证据） |
| 第 1 次复核 | 0 | 1 | 0 | 0 | 1（C-04 的修复不完整） |
| 第 2 次复核 | 0 | 1 | 0 | 0 | 1（C-04 修复的测试不完整） |
| 第 3 次复核 | 0 | 0 | 0 | 0 | 0 |

## 最终验证

在 `1462b23`（最后受审的提交）上，`TECHVAULT_TEST_DATABASE_URL` 指向容器 `tv-pg17`（PostgreSQL 17），`-W error -p no:cacheprovider`：

| 命令 | 结果 | 日志 | SHA-256 |
|---|---|---|---|
| `uv run --frozen python -m pytest tests/unit tests/contract` | 退出码 0，723 个通过 | `reports/runtime/t029-g5/g2-1462b23.log` | `7abf3535b704f79c6897f0a394d602434d4c74191c569e7205fa27b70c19360d` |
| `uv run --frozen python -m pytest tests/security` | 退出码 0，1341 个通过 | `reports/runtime/t029-g5/g6-1462b23.log` | `41ae00b7249da804fb2da3805bf2fc613560fd032271ea2e83b9d221accffc7f` |
| `uv run --frozen ruff check`、`ruff format --check`（改动的文件） | 通过 | — | — |
| `uv run --frozen mypy`（全部 98 个文件，新的缓存目录） | 通过 | — | — |

此前 `eaf1c17` 上同样两条命令也是 723 与 1339 个通过（`g2-eaf1c17.log` SHA-256 `4685f493ad21701c5d30d9c1f2c37daec9656dc83248b0cc2a22451e25180e75`，`g6-eaf1c17.log` SHA-256 `b5830e1283c839a13b82a1c919d3f93122218d03ad3fae9d8adae38dcf9d322a`）。`beb8c76` 上的 tests/security 与编辑重叠、`3e6e73a` 上的在修复之前停掉，两份都不作证据。

G5 本身（`--run-live`、真实模型）没有运行：没有人签名的计费授权，按 ADR-036 第 12 条是 NOT_RUN；它要到评测集（T099）接入之后才可能通过。

## 结论

4 轮后按收敛检查停审（高、中级 9、7、7、7），收口复核 1 高 3 中，修复后第 1 次复核 1 中、第 2 次复核 1 中，第 3 次复核通过。最后受审的提交是 `1462b23`，之后只有本记录、README 与 `.ai/state.json` 的提交，以及按 merge-pr 第 3 步验证时 G0 发现的一处文档问题（低级）：docs/20 把 `scripts/run_gates.py --gates G5` 整个写在反引号里，`validation/test_contracts.py::test_paths_mentioned_in_docs_exist` 把它当成不存在的路径；改为 `scripts/run_gates.py`（`--gates G5`），并按 `scripts/verify.py --write-manifest` 重新生成 `MANIFEST.json`（只有 docs/20 一项变化）。本片属护栏改动（ADR-036 第 12 条），PR 由人合并。

## 遗留

- 执行器：启动 G5 之后才在收集阶段发现撤权，pytest 退出码 4，`scripts/run_gates.py` 记为 FAIL；ADR-036 第 12 条要求未授权记为 NOT_RUN。需要在执行器里约定可识别的撤权结果，属护栏改动，交给人决定（第 2、3、4 轮与收口复核的跟进意见）。
- G5 要到评测集（ADR-025，T099）由人签名接入之后才可能通过；在那之前带授权运行 G5 会真实调用一次模型、产生费用，然后因 `test_evaluation_set.py` 失败。
