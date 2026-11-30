# 开发包的验证工具

这里的东西验证的是**开发包本身**——合同是否自洽、规则是否讲得通、建表脚本能否执行。它们不是产品测试，全部通过也不代表产品完成。

```bash
python scripts/verify.py --profile manifest    # 文件完整性
python scripts/verify.py --profile docs        # test_contracts.py、test_drift.py
python scripts/verify.py --profile reference   # test_reference*.py、test_http_probe.py、test_vault.py、test_connector.py
python scripts/verify.py --profile design      # test_design.py（装了 Node 时还会运行 design/command-core.test.mjs）
python scripts/verify.py --profile prototype   # test_prototype.py，需要 Playwright 与 Chromium 系浏览器
python scripts/verify.py --profile db          # test_database_live.py，需要 PostgreSQL 17（其他大版本判失败）
python scripts/verify.py --profile release     # 现在一定是 BLOCKED
```

每一档的日志、junit 与 result.json 写到 `reports/runtime/<run_id>/`，不进版本库；随提交入库的证据摘要在 `reports/evidence/`（ADR-017）。

| 文件 | 内容 |
|---|---|
| `reference.py`、`test_reference.py` | 1.0 的基础规则：链接规范化、仓库识别、地址检查、融合排序、幂等、租约 |
| `reference_v2.py`、`test_reference_v2.py` | 2.0 的规则：命令、模式识别、敏感检测、提醒解析、链接清单、链接分类、代码块、Obsidian、书签、ENEX |
| `vault_reference.py`、`test_vault.py` | 保险箱信封的参考实现与向量验证 |
| `test_connector.py` | `connector/zhicang_connector.py` 对假服务器与假模型的端到端测试 |
| `test_database_live.py` | 在真实 PostgreSQL 上执行建表脚本并检验隔离与约束 |
| `test_contracts.py` | 合同、示例、需求、任务、文案目录之间的一致性 |
| `test_drift.py` | 决定锁、旧说法、由合同生成的文档表格 |
| `test_design.py` | 界面清单、截图、令牌一致、对比度、原型不依赖外部资源 |
| `test_prototype.py` | 在真的浏览器里操作三个原型：每个路由、每个控件、主要流程、待看与提醒的分工、后台不出现内容 |
| `probe_api.py`、`test_http_probe.py` | 用 FastAPI 做的进程内接口探针（1.0） |

参考实现是“可执行的规格”，不是产品代码：它们的作用是证明规则能实现、向量不自相矛盾，并给正式实现一个可以对照的行为基准。尤其不能据此宣布：应用层的并发与隔离、抓取的地址防护、通用网页的清洗质量、检索质量、浏览器端的加密实现已经通过。

`requirements.txt` 是验证环境的依赖，不是产品的依赖锁。向量、夹具全部是为本包编写的合成内容。
