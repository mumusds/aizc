# T002 合同 PR（ADR-044）的审核记录

Codex（GPT-6.2-Astra，只读，effort xhigh：改合同与存入管线）审核分支 `agent/t002-split-contract` 相对 `origin/agent/t053-adr-job-id`（ADR-043 的分支，本分支接在它之后）的改动。原始结果复制在 `reports/runtime/t002-contract/raw/`（开发虚拟机上，不入库）。

## 第 1 轮

受审 `6f9f7f9`。`raw/codex-review-20261208T003030Z-r1.DlLeDE/review.json`，SHA-256 `4ce8ad8b8745e4444d1453d71f3cc0c8e6c582150964c1873476ede39f7facaa`。高 2、中 5、低 0。

| 编号 | 级别 | 意见 | 核实 | 处理 |
|---|---|---|---|---|
| T002-01 | 高 | 无链接项没有保存拆出的备注 | 误报：没有链接的项是文字本身（docs/02 第 2.2 节，`pipeline` 的模块说明），整段文字就是它的内容（`resource_sources.raw_input`），备注照旧只有 `hints.note` | 写进 ADR-044 第 1 条、`pipeline` 的模块说明与 docs/31，补用例 `test_a_text_without_a_link_keeps_its_tags_in_it_and_gets_them_too`（`d0ef122`） |
| T002-02 | 高 | 部分项失败时，整段输入按成功项的路由发出 | 成立（合同层面） | ADR-044 第 3 条：每一项都建成或合并才排 `intent` 任务（`d0ef122`） |
| T002-03 | 中 | 参考实现把中文标点后的标签算进链接 | 成立 | 参考实现的链接查找按服务端的写法（大小写不论的 scheme、中文标点、链接前的括号、git@），加 4 条向量（`d0ef122`） |
| T002-04 | 中 | 排队的链接项每次轮询都扫描整段输入 | 成立；实测 2.4M 字符时多约 0.8 ms | 回执的标签改为资源的用户标签，资源建成前为 null，读状态不为标签读原始请求（`d0ef122`） |
| T002-05 | 中 | U+FEFF 隔开的标签留下空格，参考实现在只有标签时抛异常 | 成立，复现 | 两份实现都按命令栏的空白集合判断空片段、先定首尾再裁剪，加 3 条向量（`d0ef122`） |
| T002-06 | 中 | OpenAPI 的说明在 ` #标签` 处被 YAML 当成注释截断 | 成立，解析结果复现 | 说明加引号，重新生成 `openapi.json`（`d0ef122`） |
| T002-07 | 中 | 原输入里没有命令与类型提示 | 成立：网页端把斜杠命令从文字里拿掉、单独发送 | ADR-044 第 3 条：`step` 按 `Request.ingestion_id` 在同一快照读原请求的 `input_text`、`command`、`hints.type_hint`、`hints.subtype`（`d0ef122`） |

修复后：`pytest -W error tests/security/test_intent_tags_api.py tests/security/test_generated_content_api.py tests/security/test_ingestions_api.py tests/integration/test_identity.py tests/unit/test_intent.py tests/unit/test_links.py` 436 passed；`validation/test_reference.py` 121 passed；manifest、docs、reference 三档 PASS；ruff、mypy 通过。
