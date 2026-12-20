# T006 第 10 片审核记录：使用者重试取不到的图片（ADR-071）

本片叠在第 9 片 `agent/T006-images` 上（审核范围是相对它的三点差异）。

审核合同：
- ADR-071 第 1–5 条；
- 它引用的 ADR-052（`refreshResource` 的 `content` 目标、锁与会话的顺序）、ADR-063、ADR-070，docs/09 第 2 节（`partial` 与 `PARTIAL_MEDIA`）。

本片的改动：
- 合同（提交 `ed82aec`）：ADR-071；docs/29 第五十三批；`MANIFEST.json`。
- 实现（提交 `b5a89cd`）：
  - `backend/app/api/resources.py`：`refreshResource` 的第三种情形（`images_left`、`_images`）。
  - `tests/security/test_images_retry.py`（新）：7 个用例。
  - `tests/security/test_refresh_api.py`：“有了版本”的用例原先写入 `{}` 当作文档。重试图片要读当前版本的块，这个替身让接口出错（`KeyError`）。任何版本写入时都整份核对过，所以改为合格的空文档，不在代码里迁就不合格的文档。
- 手写约 35 行代码与 135 行测试。

审核之前的检查，都通过：
- `tests/security/test_images_retry.py` 7 个，`tests/security/test_refresh_api.py` 与 `tests/security/test_images_job.py` 85 个（`-W error`）；
- `tests/unit` 与 `tests/contract` 1299 个；
- ruff、mypy；
- 规格校验 docs、reference、design、manifest、db 五档 PASS；`gen_docs.py --check` 退出码 0。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用。本片的审核排在 T006 第 4–9 片、T007 第 1–14 片与 T046 之后。审核开始以前先做了变异测试与门禁（下两节）。

## 审核之前的变异测试

脚本 `reports/runtime/t006-mutants/mutants-t006s10.py`（SHA-256 `9537f73263d1e6d727deef10000a997a9bdf30d7cbd67159b3cf04ee0ee239f8`）有 12 个变异体，每个去掉或削弱一条规则：
- 情形：从不排；没有当前版本时出错；回收站里的也排；没有可重试的图片也排；
- 还在进行的任务：不看；只看 `queued`；不看 `running`；不看 `retry_wait`；
- 排什么：每次请求一个自己的键（两个会话同时重试排两个）；键不接在最新任务后面；载荷的版本不对；回执不是这个任务。

下面两处改动测试看不出差别，不在脚本里：
- 找最新图片任务的语句不加锁：同时来的两次请求本来就算出同一个键，只排一个任务（锁是与抓取、读取两种情形共用的语句）。
- 回收站的两个条件（`deleted_at`、`library_state`）只去掉一个：放进回收站时两个一起改。

在分离的检出里，每个变异体各跑一次 `tests/security/test_images_retry.py`（`-x -W error`）。

- `b5a89cd`：日志 `t006s10-mutants-b5a89cd.log`（SHA-256 `0f87b11fc1dabb9ffa987adb0f4548518340e1e64d26e226d25ae94293235e41`）。未变异 7 个通过；12 个变异体全部被杀。这一轮期间机器上没有跑别的测试。

## 门禁

`b5a89cd` 上跑了 `scripts/run_gates.py --established`：分离的检出，工作区干净，2026-12-09 07:26–08:01 PST。

| 门禁 | 结果 |
| --- | --- |
| G0 | PASS |
| G1 | PASS（776 + 3） |
| G2 | PASS（1299） |
| G3 | PASS（386） |
| G4 | PASS（190） |
| G6 | PASS（2197） |

结果在 `reports/runtime/20261209T152640-gates/gates.json`（SHA-256 `89e704167afd3062a8f89409b1a5d962ea2d493676a6c0543e29c96bdb4aa89d`），副本在 `reports/runtime/t006s10-gates-b5a89cd/`（不入库）。


## 移到第九片移植分支第 1 轮修复以后（2026-12-20，审核以前）

原分支 `agent/T006-images-retry` 叠在旧的第九片 `agent/T006-images` 上。第九片另在 `agent/T006-images-land` 上移植，审核第 1 轮 12 条都成立，修复（`dd49825e` ADR-070，`5e969ac0` `imaging.py`）改了本片依赖的几处：图片任务带上存入（`ingestion_id`），去重键接在最新的图片任务后面，结构任务还在进行时图片任务等它。所以本片的 3 个提交挑到 `5e969ac0` 上，新分支 `agent/T006-images-retry-land`，再按第九片修复以后的规则改：

| 原提交 | 新提交 | 冲突与解决 |
|---|---|---|
| `ed82aec` ADR-071 | `85aa4a7e` | `docs/29`：第五十三批按批次号排 |
| `b5a89cd` 代码与用例 | `086d53d4` | 无 |
| `e3c3f37` 记录 | `d060c1a6` | 无 |
| — | `6df422ba` | `MANIFEST.json`（挑过来的提交带的是旧链的） |
| — | `58c65007` | ADR-071 移植补充（下面），docs/29 第五十三批补一句，`MANIFEST.json` |
| — | `e8fb99f0` | `backend/app/api/resources.py`、`tests/security/test_images_retry.py` |
| — | `d09e6dac` | `tests/security/test_images_retry.py`（检查以后补的用例，见下） |

**移植补充**（ADR-071，`58c65007`；代码与用例 `e8fb99f0`）：
- 重试的条件要满足下面每一条，加了两条：不是生成文章（ADR-066 的生成文章不排结构任务，也不排图片任务；图片任务写的版本作者是 `parser`）；没有还在进行的结构任务（图片任务会等它，ADR-070 第 1 条）。
- 重试排的图片任务挂在最新的图片任务所属的存入上，那个存入已撤销时不挂（它的任务已随存入撤销）。撤销存入时，挂在上面的重试任务一起撤销。
- 加锁的顺序与撤销相同：先锁存入的行（`FOR KEY SHARE`），再锁最新的图片任务（`FOR UPDATE`）。等锁以后重新读资源，再按上面的条件判断；键已有任务时，回那个任务。
- 凭据在锁以后再看一次（原来就有，照旧）。

**复现。** 移植的用例写好、`resources.py` 还是挑过来的样子（`6df422ba`，移植的改动暂存起来）时，`tests/security/test_images_retry.py` 16 个用例里 9 个失败，都是断言失败（`reports/runtime/t006s10-land/port-repro/before.out`）：重试排的任务带上存入；没有可归档的图片是 409；结构任务排队、运行、等重试、受阻时都是 409（4 个）；存入还在进行时重试，撤销存入一起撤销（2 个）；重试等存入的锁时撤销提交了，是 409。另外 2 个（等最新图片任务的锁时凭据结束，会话与令牌各一）在移植以前就通过：原来的代码在锁以后已经再看凭据，这两个用例守住这一条不在移植中丢掉。

移植以后先跑过一次快的检查（`port-quick/retry.out`）：`test_images_retry`、`test_refresh_api` 共 88 个通过。

**变异（新的判定）。** `reports/runtime/t006s10-land/mutants-t006s10land.py`：本片原有的 12 个（`t006-mutants/mutants-t006s10.py`，原来只看退出码）按移植以后的写法改了匹配的文字，去掉的规则不变；加移植的 8 个：生成文章也重试；结构任务进行时也重试；任务不挂存入；存入已撤销也挂上；不锁存入；锁以后不重新读资源；键已有任务时不回那个任务；锁以后不再看凭据。判定同第九片：同样的用例全部跑完，以断言失败才算杀死；超时是 ERROR，别的都是 INCONCLUSIVE。

**检查（`e8fb99f0`，2026-12-20 13:39–13:54Z，`reports/runtime/t006s10-land/check-e8fb99f0/`）。** ruff、ruff format、mypy 通过；单元、合同测试与正文、抽取、结构、图片任务、重试、`refreshResource` 等安全测试 3076 个通过。变异 20 个，18 个以断言失败杀死，2 个 INCONCLUSIVE：
- “不看有没有版本”：`test_nothing_left_to_archive_is_409` 里服务端抛出 `NoResultFound`，测试客户端把它直接抛进测试，不是断言失败；
- “键已有任务时不回那个任务”：`test_two_retries_at_once_queue_one` 里回答不合 `JobReceipt`，服务端抛出 `ValidationError`，也不是断言失败。

两处都是变异让服务端出错，而用例没有把出错当成一个回答来断言。

**补的用例（`d09e6dac`）。** 这两个用例改用像浏览器那样把服务端错误当成 500 回答的客户端（`test_content_api.as_a_browser_sees_it`），服务端出错时由回答的断言失败。

**复查（`d09e6dac`，14:04–14:12Z，`check-d09e6dac/`）。** ruff、ruff format、mypy 通过；`test_images_retry` 与 `test_refresh_api` 88 个通过；变异 20/20 以断言失败杀死。前面两个：409 的断言得到 500；`[202, 500] == [202, 202]`。

原始结果的 SHA-256（`reports/runtime/t006s10-land/port-hashes.txt`）：

```
a2f0ad7b5dc88e7a0b0379fca2caf7708f2a99962622ba3df77ddfddf92d92e8  t006s10-land/mutants-t006s10land.py
4c3cc38ad603a4cfda5542109fd720acae0c6583cea4ce3fc0302dba96fe1e14  t006s10-land/port-repro/before.out
7a181063de67a8cb135a29744ad73bd2e986a1509a01bd906430bece03ae7581  t006s10-land/port-quick/retry.out
b648bb8d911d60eeadf55c06d480e9baa1a0872813596a0d90820789b5cce88d  t006s10-land/check-e8fb99f0/head.txt
f8cda27248e413af80fc609ef2c23a1c36b634a953f73cfc44263c30597f5c03  t006s10-land/check-e8fb99f0/exits.txt
32623744fb48b93b9a464ffbd09d55391ebc0cf5f03152277674d95f16eb6cf9  t006s10-land/check-e8fb99f0/tests.out
a2c9cb216e73f1fee4ee5db944399849088f1522792da3468ddb6e9fa559233f  t006s10-land/check-e8fb99f0/mutants.log
df4f3a9f8285d7eb2a6971f3f21959a9f4e5945e1ee95e234e561a0c15267dec  t006s10-land/check-d09e6dac/head.txt
29f601a8f76f1b0615c129587c868ee0995696225f85b611a266330d5609baba  t006s10-land/check-d09e6dac/exits.txt
10942d6731909e68c7fd77d464f1b53252e81c735e915fdfd23e658655004021  t006s10-land/check-d09e6dac/tests.out
2ac696abfd37bd6aa08922ff71350bc3e68e3c015fda8277c8caf9d14f18dd9f  t006s10-land/check-d09e6dac/mutants.log
```
