# T005 合同片审核记录：ADR-084（服务器抓不到的页面，由客户端提交捕获的内容）

本片是合同，由人合并。它叠在 T033 的 `agent/T033-e2e`（`1bcdc42`）上，审核范围是相对它的差异。审核合同：`tasks/BACKLOG.json` 里 T005 的验收与步骤、T028 验收里与服务器有关的一段；ADR-084 全文（背景、发现的矛盾、决定、代价、验收、影响的文件），以及它引用的 ADR-023、ADR-039、ADR-040、ADR-044、ADR-050、ADR-053 第 4 条、ADR-056 至 ADR-060、ADR-083，docs/02 第 1 节、docs/07 的 `uploadAsset`、`createIngestion`、`previewIngestion`，docs/09 第 1 节、docs/12 第 4 节、docs/15 第 2.1 与 2.4 节，`goal.md` 与 `contracts/decisions.json`。

本片的改动：
- ADR-084（`docs/26_ADR.md`）：捕获的上传（`purpose=capture`，只收 HTML）、捕获的存入（`source_url`，一项，新建与合并）、抽取（同一清洗，`capture` 入口）、撤销、不可信的 HTML；docs/29 第六十六批；`MANIFEST.json`。
- `contracts/openapi.yaml` 与生成的 `contracts/openapi.json`：`uploadAsset` 的 `purpose` 与 `Asset.purpose` 加回 `capture`，`IngestionRequest.source_url` 的说明。
- `uploadAsset` 收 `capture`：`backend/app/api/uploads.py`、`backend/app/api/schemas.py`、`backend/app/storage.py`，用例 `tests/security/test_uploads_api.py`。
- 不新增表、列、命令、枚举值、令牌权限。

存入与抽取的实现在后面两片里，叠在本分支上：`agent/T005-save`、`agent/T005-extract`，各自审核，记录在各自分支的 `reports/evidence/T005/`。

## 第 1 轮

审核 `1bcdc42...9440d26`（xhigh）。`reports/runtime/t005-review/contract-r1-review.json`（审核目录里的 `review.json` 的副本，SHA-256 `546b82f53370e3aa407881f0698d6907055d568d3da7309a1339bfc39133e765`）：要修改，5 高 3 中 0 低，没有跟进。8 条都核实成立。规则的改写都在 ADR-084 与 OpenAPI 上（`dbe969d`）；实现的修改落在各条所在的片上：

- **R1-01（高）把 `inherit` 直接写成 `local_only` 会放宽已生效的 `disabled`。** 核实：成员把文章的默认策略设为 `disabled` 时，资源是 `inherit`、有效策略是 `disabled`；第 3 条原来新建写 `local_only`、合并把 `inherit` 改成 `local_only`，资源上写明的策略优先于成员偏好（`backend/app/ai/policy.py`），有效策略反而变宽。改写第 3 条：没写策略的取 `local_only` 与文章此刻继承的有效策略中更严的一个，写在资源上；合并时 `inherit` 同样处理，`remote_allowed` 改成 `local_only`。实现在存入片 `57ad624`（`pipeline._private`）。
- **R1-02（高）共用的清洗仍可能把表单的值与事件属性写进版本。** 核实：`extract.extract` 先定下代码块（`code_first`）再清洗，`code._strings` 读到代码块里 `textarea` 的文字；`_Cleaner.mathml` 原样序列化 MathML，事件属性进 `attrs.mathml`。改写第 6 条：读代码的文字时跳过表单的控件；保留的 MathML 去掉事件属性、`style` 与带地址的属性，抓到的网页也一样。实现在抽取片 `c988221`（`content/code.py`、`content/extract.py`）。
- **R1-03（高）同样字节的两次捕获，`artifact_id` 分不出先后。** 核实：同样的字节是同一个文件，锁下“资源仍指向这个文件”的核对对两次捕获都成立；新建的那次的抽取晚到时，会把合并那次已经写下短正文的文章按 ADR-060 改成网址。改写第 4 条：新建的那次（没有 `merged`）只在资源还没有版本时写，合并进来的照样抽取。实现在抽取片 `c988221`（`extracting.wanted`），`3b98402` 加了合并那次在新建那次读页面时写完的用例（写回在锁下再核对）。
- **R1-04（高）只留链接的捕获合并进已有文章，仍会换掉原件、重新抽取。** 核实：第 3 条只在“新的页面”里看只留链接，“已有的资源”只看是不是文章。改写第 3 条：请求只留链接时，与链接项的合并一样，原件、版本与批注都不动，项 `duplicate`，文件仍是暂存。实现在存入片 `57ad624`（`pipeline._join`、`_link_only`）。
- **R1-05（高）合并的项在抽取以前就结束，存入算作完成，撤销回 409。** 核实：捕获只有一项，项一 `duplicate` 存入就 `completed`，ADR-040 对完成的存入撤销回 409，抽取任务仍在排队。改写第 3、5 条：合并的项是 `processing`，由抽取任务结束为 `duplicate`（与 ADR-083 第 2 条合并进文档、等着转换的项一样），抽取以前可以撤销，运行中的写回整个回滚。实现在存入片 `57ad624`（`pipeline.end_fetch` 的 `merged`、`extracting` 传下去），撤销的用例在抽取片 `c988221`，`962143d` 加了合并的任务晚到、什么都不写时仍把项结束为 `duplicate` 的用例。
- **R1-06（中）同样的 HTML 复用版本时，版本的来源与时间是上一次的。** 核实：版本的唯一键里没有来源（ADR-058 的复用），`artifacts.created_at` 是工作区第一次收到这些字节的时间。改写第 4 条与“代价”：版本属于内容，来源是第一次写下它的那次捕获的，捕获时间是第一次收到这些字节的时间；后来同样字节的捕获，类别与地址在它自己的存入与来源记录里。实现不变（照写下的规则），用例在抽取片 `c988221`：同样的字节从 `api` 与 `extension`、两个地址捕获，一个版本、来源是第一次的，第二次的在它的存入与来源记录里。
- **R1-07（中）通过了链接检查的 `source_url` 仍可能得不出合并用的身份。** 核实：`links_in` 不看端口范围，`http://news.example.org:70000/story` 读出来恰好是整个地址，`pipeline.identity` 得出 `None`，每次存入都新建资源。改写第 3 条：还要按合并用的规范化得出身份，得不出的 422（`body.source_url`），预览相同；OpenAPI 的 `source_url` 说明同步（两份）。实现在存入片 `57ad624`（`api/ingestions._page`）。
- **R1-08（中）拒绝已有的非 HTML 文件以前，已经写过对象存储。** 核实：`_staged` 先调用 `storage.stage`，它会写入或修补不见了的对象，之后才看已有的类型，最终 415 的请求可能写回文件，存储不可写时先回 503。修改（`5ee3fee`）：`storage.stage` 收到这个用途收的类型（`kinds`），锁住文件的行以后、写入或修补对象以前核对已有的类型，不合的抛 `OtherKind`，`uploadAsset` 回 415；`deleted` 的照这次重新暂存。改写第 1 条（`dbe969d`）。用例：同样的字节先以纯文本上传、对象存储里的文件删掉，再以 `capture` 上传：415，不写回；先以纯文本上传、再删除的，照这次暂存为页面；抓取留下的 WARC 记录、文件不见了，以 `upload` 上传同样的字节：415，不写回。前两个用例在修改以前的代码上失败（`reports/runtime/t005-r1/contract-before-fix.out`，SHA-256 `f43e3fede23e98333ec1021dd1b6a5f43beccdd2de13195b313707671e8107ac`，2 个失败）。

检查（`5ee3fee`，工作区干净）：脚本 `reports/runtime/t005-r1/checks/checks.sh`（SHA-256 `17c0b4363704af803c4b234cbd289d0dcf82fcddf909d06dd0583f704521abd6`）的 `contract` 一档，每一步的命令与退出码在 `reports/runtime/t005-r1/checks/summary-contract.txt`（SHA-256 `296d673a46bcef45e76899459946a31b80be920c2f3c67c1661d60bdd2f8227b`），原始输出在同目录：
- `verify.py` 的 docs、reference、design、manifest、db 五档 PASS，`gen_docs.py --check` 一致；
- `tests/contract`、`tests/unit/test_uploads.py`、`tests/security/test_uploads_api.py`、`test_assets_api.py`、`test_resource_api.py` 473 个通过（`contract.pytest.out`，SHA-256 `a02f90d1ffce26675fa9d1add93183013126b4d606aead5e526541ad174ba34c`），`tests/integration/test_storage.py` 39 个通过；
- ruff、ruff format、mypy 通过。

变异测试：脚本 `reports/runtime/t005-mutants/mutants-t005-r1-contract.py`（SHA-256 `af6520df9c132d14296c1e786af2ec69b578890ce5144709917cde60425459ea`），5 个变异体（写入以后才看已有的类型；删除的也按旧类型拒绝；捕获收上传收的任何类型；上传收任何已有的类型；已有别的类型的照已存回答），在 `5ee3fee` 上 5 个都被杀死（`reports/runtime/t005-mutants/t005-r1-contract-mutants-5ee3feea.log`，SHA-256 `644937ab5f29256fd240b1b5c64147c9acc7c4f30b5f9ab203d3e8ecd3eddb4a`）。

第 1 轮：高、中级 8 条，0 条误报，修复带进来的新问题 0 条。第 2 轮审核 `5ee3fee`，重点是这一轮的修复 `9440d26..5ee3fee`（本记录在第 2 轮以后提交）。
