# T001 跟进修复：主机名里的大写 Σ，审核记录

来源：T029 第 3 片第 3 小片第 4 轮审核的跟进意见（`reports/evidence/T029/README.md` 的后续事项）。`links.openable` 把 `urlsplit` 转成小写的主机名交给 UTS #46，Python 的 `str.lower` 把词尾（连字符前、标签末尾）的大写 Σ 变成词尾 ς，浏览器按 URL 标准的 domain to ASCII（UTS #46 非过渡处理）把它映射成 σ：`https://ΟΣ-model.example/` 在浏览器里是 `xn---model-h0e6a.example`，存下的可打开链接却是 `xn---model-h0ey.example`，另一个域名。

改动：
- `backend/app/links.py`：`_written_host(parts)` 取 `urlsplit` 主机名在 `str.lower` 之前的写法（`@` 之后、`:` 之前，与 `urlsplit` 的切法相同），IP 字面量仍用 `parts.hostname`；`openable` 用它。
- `classify_url` 仍读 `parts.hostname`：它的规则只认 ASCII 主机，σ 与 ς 都变成 `xn--` 标签，不会让任何一条规则改判；变异显示这处改动没有用例能区分，所以撤回，只在注释里说明。判断 GitHub 项目那一步本来就用 `openable(url)`。
- `tests/unit/test_links.py`：大写 Σ 在连字符前、标签末尾、带用户信息与端口；写成 ς 的主机保持 ς；带用户信息与端口的 IPv6 字面量照原样。

审核用 Codex（GPT-6.2-Astra，只读，effort xhigh），基准 `54217d5`（合并了 #67 的 main），合同在 `reports/runtime/t001-sigma-mutants/contract-<轮>.txt`。

## 第 1 轮

审核 `54217d5..266353b`。按规定跑两次：

| 运行 | 审核结果 | SHA-256 | 结论 |
|---|---|---|---|
| A | `reports/runtime/codex-review-20261204T233545Z-r1.BZtxkQ/review.json` | `eb120ada64ba291ccc3d54742e05a7468d33279393d6b231851eb80e5a631bf4` | 通过，没有问题 |
| B | `reports/runtime/codex-review-20261204T233629Z-r1.V7cBM6/review.json` | `12e3eb515d9066435c000a526cfbd78eafc7ca6f9dd46931243bbbf5d96c25fc` | 1 中 |

两次没有共同的问题，捕获—再捕获估计无从计算；两次各自对照了两千多组 netloc，都没有发现主机名切分偏差或非 Σ 输入的输出变化。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| F1（B） | 中 | 用例 `ΣΑΣ.example` 区分不了新旧实现：`str.lower` 判断词尾时越过 `.`（可忽略大小写的字符）看到 `e`，所以旧实现也得到 `σασ.example` | 成立：`"ΣΑΣ.example".lower()` 是 `σασ.example`，`"ΣΑΣ.123.example".lower()` 是 `σας.123.example` | 改为 `https://ΣΑΣ.123.example/` → `https://xn--mxa9ab.123.example/`（`2bcfd9f`）；变异“只对含连字符的主机按写法取”被它抓到 |

两次都提到的后续事项（改动前后一样，不是本次的回归）：
- 不含冒号的 IPvFuture 字面量 `https://[v1.Host]/` 存成 `https://v1.host/`，方括号丢了，被当作普通域名；
- 用户信息里有没转义的 `@`（`https://u:p@q@EXAMPLE.org/a b`）时回退到原样保存，路径里的空格不转义。

测试：`uv run --frozen python -m pytest tests/unit/test_links.py -q` 159 个通过（`2bcfd9f`）；`tests/unit`、`tests/contract`、`tests/security/test_ingestions_api.py` 合跑 807 个通过（`266353b`）；ruff 与 mypy 通过。

变异：`spec1.json` 5 个，在 `aa86e5f` 上抓到 3 个；没抓到的“IP 字面量也按写法取”补了 IPv6 用例，“classify_url 改回小写”撤回了改动（见上）。`spec2.json` 4 个在 `266353b` 上全部被抓到，`spec3.json` 1 个在 `2bcfd9f` 上被抓到。日志 `reports/runtime/t001-sigma-mutants/batch1/mutants.log`（SHA-256 `1632d1fead425582f53d3d7f610c8a95a1f5da6cc27ca686416acad7cc8aca45`）、`batch2/mutants.log`（`568663748e0808165a9f8a276f5cd5efbc6434c709ebc87fae1f311bed2a5ea1`）、`batch3/mutants.log`（`0fe0d09f9521a052188aaf9b018c17e0db3055b22a582c2512b65ff9afe30ae8`）。

## 第 2 轮

审核 `54217d5..ce15a2f`，合同 `contract-2.txt`。结果 `reports/runtime/codex-review-20261204T234442Z-r2.Prwkrf/review.json`（SHA-256 `c80877bf45c24c92233190c338d7c32501c3fd933e337d15888fba5a27554440`）：**通过**，没有高、中级问题，1 个低级问题。审核者对照了 18,315 组 URL，只有含大写 Σ 的输入改变了 `openable` 的输出；改过的 `ΣΑΣ.123.example` 用例能区分新旧实现。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| F1 | 低 | IPv6 用例 `[::1]` 看不出方括号分支是否保留了 `parts.hostname` 的小写：改成取方括号里的原文，`[2001:DB8::A]` 会按大写保存，现有用例仍全部通过 | 成立 | 用例改为 `https://u@[2001:DB8::A]:8080/a b` → `https://u@[2001:db8::a]:8080/a%20b`（`bbfef38`）；变异“方括号里按原文取”被它抓到，日志 `batch4/mutants.log`（SHA-256 `a1018b50046b91317459a468b1e9679094fbbba44c1127715e46b694a510eacf`） |

后续事项同第 1 轮（IPvFuture 丢方括号、用户信息里没转义的 `@`），改动前后输出相同。

`tests/unit/test_links.py` 159 个通过（`bbfef38`）。审核在第 2 轮通过，低级问题已改。
