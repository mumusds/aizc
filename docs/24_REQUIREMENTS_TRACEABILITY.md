# 需求追踪矩阵

> 知藏 · TechVault｜开发规格 2.1｜2026-11-24｜本文件由合同数据生成，以 JSON 为准。

每条需求对应一个任务、一份主文档、一个门禁，以及若干接口操作。`validation/test_contracts.py` 检查这些引用全部存在，且每个接口操作至少被一条需求引用。

| 需求 | 优先级 | 里程碑 | 标题 | 主文档 | 接口操作数 | 门禁 | 任务 | 旅程 |
|---|---|---|---|---|---|---|---|---|
| R001 | P0 | M1 | 命令栏存入 | [02](02_FUNCTIONAL_SPEC.md) | 2 | G4 | T001 | J01、J02 |
| R002 | P0 | M1 | 混合文字意图 | [11](11_ALGORITHMS.md) | 2 | G5 | T002 | J02 |
| R003 | P0 | M2 | 批量链接与拖放文件 | [09](09_INGESTION_PIPELINE.md) | 3 | G4 | T003 | J04 |
| R004 | P0 | M3 | GitHub 元数据与排行 | [02](02_FUNCTIONAL_SPEC.md) | 2 | G3 | T004 | J02 |
| R005 | P0 | M2 | 文章与公众号收藏 | [15](15_FRONTEND_EXTENSION.md) | 2 | G4 | T005 | J03 |
| R006 | P0 | M2 | 原件与媒体归档 | [10](10_CONTENT_READER.md) | 2 | G3 | T006 | J09 |
| R007 | P0 | M2 | 正文清洗与保真 | [10](10_CONTENT_READER.md) | 2 | G5 | T007 | J03 |
| R008 | P0 | M2 | 阅读器 | [14](14_UI_UX.md) | 1 | G4 | T008 | J03、J12 |
| R009 | P0 | M3 | 标签、分类与用户纠正 | [12](12_AI_PROVIDERS_PROMPTS.md) | 7 | G4 | T009 | J02 |
| R010 | P0 | M3 | 提取文中项目与来源关系 | [11](11_ALGORITHMS.md) | 1 | G3 | T010 | — |
| R011 | P0 | M1 | 身份去重与重命名 | [06](06_DATABASE.md) | 1 | G3 | T011 | J04 |
| R012 | P0 | M3 | 中英文关键词检索 | [13](13_SEARCH_RECOMMENDATIONS.md) | 1 | G5 | T012 | J06 |
| R013 | P0 | M3 | 混合语义检索 | [13](13_SEARCH_RECOMMENDATIONS.md) | 1 | G5 | T013 | J06 |
| R014 | P0 | M3 | 带引用问答 | [13](13_SEARCH_RECOMMENDATIONS.md) | 1 | G5 | T014 | J06 |
| R015 | P0 | M1 | 接口写入 AI 文章 | [07](07_API.md) | 6 | G2 | T015 | J07 |
| R016 | P0 | M5 | 接口与本地 MCP | [08](08_MCP_INTEGRATION.md) | 6 | G4 | T016 | J07 |
| R017 | P1 | M3 | 元数据刷新与真实趋势 | [16](16_BACKEND_JOBS.md) | 1 | G3 | T017 | — |
| R018 | P0 | M0 | 隐私与外发策略 | [17](17_SECURITY_PRIVACY.md) | 2 | G6 | T018 | — |
| R019 | P0 | M1 | 持久任务与崩溃恢复 | [16](16_BACKEND_JOBS.md) | 2 | G3 | T019 | J08 |
| R020 | P0 | M1 | 幂等与错误合同 | [07](07_API.md) | 0 | G2 | T020 | J07 |
| R021 | P0 | M6 | 备份与恢复 | [22](22_OPERATIONS_BACKUP.md) | 0 | G8 | T021 | J10 |
| R022 | P0 | M5 | 导出 | [07](07_API.md) | 2 | G3 | T022 | — |
| R023 | P1 | M2 | 外观与阅读偏好 | [14](14_UI_UX.md) | 2 | G4 | T023 | — |
| R024 | P1 | M5 | 批量库管理 | [02](02_FUNCTIONAL_SPEC.md) | 2 | G4 | T024 | — |
| R025 | P0 | M0 | 认证、会话与工作区隔离 | [17](17_SECURITY_PRIVACY.md) | 10 | G6 | T025 | J01、J11 |
| R026 | P0 | M6 | 可观测性与费用透明 | [22](22_OPERATIONS_BACKUP.md) | 1 | G8 | T026 | — |
| R027 | P0 | M2 | 版本、高亮与批注 | [10](10_CONTENT_READER.md) | 6 | G4 | T027 | J25、J10 |
| R028 | P0 | M2 | 浏览器扩展基础 | [15](15_FRONTEND_EXTENSION.md) | 2 | G4 | T028 | J03 |
| R029 | P0 | M1 | 模型可插拔与预算 | [12](12_AI_PROVIDERS_PROMPTS.md) | 3 | G5 | T029 | — |
| R030 | P0 | M6 | 可访问性与性能 | [14](14_UI_UX.md) | 0 | G7 | T030 | J12 |
| R031 | P0 | M5 | 删除、回收站与对象清理 | [06](06_DATABASE.md) | 2 | G6 | T031 | J11 |
| R032 | P0 | M0 | 真实测试与发布门禁 | [18](18_TEST_PLAN.md) | 0 | G9 | T032 | — |
| R033 | P0 | M2 | 文档上传成为笔记 | [10](10_CONTENT_READER.md) | 2 | G4 | T033 | J05 |
| R034 | P0 | M3 | 关联回忆 | [13](13_SEARCH_RECOMMENDATIONS.md) | 2 | G5 | T034 | J06 |
| R035 | P0 | M1 | 失败降级与撤销 | [09](09_INGESTION_PIPELINE.md) | 2 | G4 | T035 | J04 |
| R036 | P0 | M6 | 可复现部署与回滚 | [21](21_DEPLOYMENT.md) | 2 | G8 | T036 | — |
| R037 | P0 | M1 | 命令栏与模式自动识别 | [31](31_COMMAND_BAR.md) | 2 | G2 | T037 | J01、J13 |
| R038 | P0 | M1 | 斜杠命令注册表与别名 | [31](31_COMMAND_BAR.md) | 1 | G2 | T038 | J13 |
| R039 | P0 | M2 | 网址收藏与 /网址 查找 | [02](02_FUNCTIONAL_SPEC.md) | 3 | G4 | T039 | J18 |
| R040 | P0 | M4 | 待看 | [33](33_REMINDERS_READ_LATER.md) | 3 | G4 | T040 | J17 |
| R041 | P0 | M4 | 提醒 | [33](33_REMINDERS_READ_LATER.md) | 5 | G3 | T041 | J16 |
| R042 | P0 | M4 | 通知通道 | [33](33_REMINDERS_READ_LATER.md) | 6 | G3 | T042 | J16 |
| R043 | P0 | M4 | 备忘与片段 | [02](02_FUNCTIONAL_SPEC.md) | 3 | G4 | T043 | J15 |
| R044 | P0 | M4 | 保险箱（客户端加密） | [32](32_VAULT_ENCRYPTION.md) | 7 | G6 | T044 | J14 |
| R045 | P0 | M4 | 自动加密与输入防泄漏 | [32](32_VAULT_ENCRYPTION.md) | 3 | G6 | T045 | J14 |
| R046 | P0 | M2 | 代码块保真 | [36](36_CODE_BLOCK_FIDELITY.md) | 2 | G5 | T046 | J25 |
| R047 | P1 | M4 | 表格文档转换 | [10](10_CONTENT_READER.md) | 2 | G4 | T047 | — |
| R048 | P0 | M4 | 图片收藏与文字识别 | [09](09_INGESTION_PIPELINE.md) | 3 | G4 | T048 | J26 |
| R049 | P0 | M4 | 链接清单文件 | [35](35_IMPORT_CLI.md) | 3 | G3 | T049 | J19 |
| R050 | P0 | M4 | 文件夹导入与命令行工具 | [35](35_IMPORT_CLI.md) | 7 | G3 | T050 | J20 |
| R051 | P0 | M4 | 扩展：四种动作、剪贴板与快捷键命令栏 | [15](15_FRONTEND_EXTENSION.md) | 4 | G4 | T051 | J21 |
| R052 | P0 | M3 | 内网模型连接器 | [34](34_MODEL_CONNECTOR.md) | 7 | G3 | T052 | J22 |
| R053 | P0 | M1 | 三处模型路由 | [12](12_AI_PROVIDERS_PROMPTS.md) | 2 | G6 | T053 | J22 |
| R054 | P0 | M1 | 中英文界面与国际化目录 | [37](37_I18N.md) | 2 | G4 | T054 | J24 |
| R055 | P0 | M5 | 邀请注册与多用户 | [17](17_SECURITY_PRIVACY.md) | 4 | G6 | T055 | J23 |
| R056 | P0 | M5 | 管理后台 | [38](38_ADMIN_CONSOLE.md) | 13 | G6 | T056 | J23 |
| R057 | P0 | M5 | 用量计量与配额 | [38](38_ADMIN_CONSOLE.md) | 3 | G3 | T057 | J23 |
| R058 | P1 | M4 | 自动规则与订阅源 | [09](09_INGESTION_PIPELINE.md) | 8 | G3 | T058 | — |
| R059 | P1 | M4 | 每周回顾 | [13](13_SEARCH_RECOMMENDATIONS.md) | 1 | G4 | T059 | — |
| R060 | P0 | M2 | 视频链接只存元数据 | [09](09_INGESTION_PIPELINE.md) | 1 | G3 | T060 | — |
| R061 | P0 | M1 | 设计令牌与基础组件 | [39](39_DESIGN_SYSTEM.md) | 4 | G4 | T061 | — |
| R062 | P0 | M0 | 自主开发防走偏护栏 | [40](40_AUTONOMOUS_DEV_VM.md) | 0 | G0 | T062 | — |
| R063 | P0 | M2 | 应用外壳与首页：导轨、示例、最近存入与跨标签页退出 | [14](14_UI_UX.md) | 3 | G4 | T063 | — |

合计 63 条需求，其中 P0 57 条、P1 6 条；112 个接口操作中有 112 个被引用。
