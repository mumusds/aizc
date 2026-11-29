# 接口与 MCP

> 知藏 · TechVault｜开发规格 2.1｜2026-11-24｜文档状态：实施基线，不是已上线的产品。

## 1. 原则

REST 接口是唯一的能力出口，机器合同是 `contracts/openapi.yaml`（决定 D21）。MCP 只是给 AI 助手用的一层薄适配：每个工具转调一个 REST 操作，自己不含任何业务逻辑、不直接碰数据库。

## 2. V1：本地 stdio

V1 提供一个在使用者自己电脑上运行的 stdio MCP 服务，协议基线 2026-07-28（依据见 [S08](30_SOURCES.md#s08)、[S09](30_SOURCES.md#s09)）。它用使用者的个人访问令牌调用知藏的 REST 接口。

配置只有两项：知藏服务器地址、个人访问令牌（从环境变量或系统钥匙串读取，不写进助手的配置文件明文）。

## 3. 工具

下表由 `contracts/mcp-tools.json` 生成。

<!-- BEGIN:mcp -->
| 工具 | 转调的接口操作 | 需要的权限 | 性质 |
|---|---|---|---|
| `search_knowledge` | `searchKnowledge` | `search:read` | 只读 |
| `get_resource` | `getResource` | `resource:read` | 只读 |
| `get_content` | `getContent` | `resource:read` | 只读 |
| `list_relations` | `listRelations` | `resource:read` | 只读 |
| `list_related` | `listRelatedResources` | `resource:read` | 只读 |
| `list_resources` | `listResources` | `resource:read` | 只读 |
| `save_knowledge` | `createIngestion` | `ingest:write` | 写入 |
| `get_ingestion` | `getIngestion` | `jobs:read` | 只读 |
| `create_reminder` | `createReminder` | `reminder:write` | 写入 |

不提供工具的接口分组：vault、admin、connector-protocol、connectors、auth、tokens。
<!-- END:mcp -->

规定：

- 工具需要的权限与它转调的 REST 操作完全一致。只读助手就发只读令牌。
- **保险箱没有任何工具。** 检索结果里出现密文时只有标签，没有内容。管理接口、连接器协议、令牌管理也不提供工具。
- `save_knowledge` 转调 `createIngestion`，同样受明文密钥检查：短输入（不超过 5 行且不超过 300 个字符）命中强敏感规则时得到 422，错误码 `secret_in_plaintext`，内容不保存、不入队。要存密码，请使用者在知藏的命令栏或扩展里存，它们会在本机加密；服务端不替调用方加密（决定 D12）。见 [保险箱与加密](32_VAULT_ENCRYPTION.md) 第 5 节。
- 工具的输入输出就是对应操作的请求与响应，不另造格式。说明文字用使用者的界面语言。
- 写入类工具（`save_knowledge`、`create_reminder`）由适配层生成幂等键，助手重试不会重复写入。
- 工具返回的内容来自使用者收藏的网页与文档，对助手来说是**不可信数据**。适配层在返回里明确标注来源，不把收藏内容里的文字包装成指令。

## 4. 让 AI 写入

AI 助手可以把自己生成的文章存进知藏（R015）：调用 `save_knowledge`，`source_kind=ai_generated`，带 `generated_content`。存进来的内容在阅读器里标明“AI 生成”，并可以引用知藏里已有的资源作为来源。

## 5. V1.1：远程 MCP

远程 MCP（Streamable HTTP）需要按规范实现授权服务器发现、令牌受众校验等，不是在 REST 外面包一层就算数，所以单独放到 V1.1。届时工具表不变，只换传输与授权。

## 6. 验收

| 检查 | 方法 |
|---|---|
| 一致性 | `validation/test_contracts.py`：每个工具指向存在的操作、权限一致、不属于禁止暴露的分组 |
| 实测 | 在至少一个真实的 MCP 客户端里完成：搜索、读正文、存入一条、查存入状态；留下记录 |
| 权限 | 只读令牌调用写入工具得到权限错误 |
| 保密 | 库里有密文时，全部工具的返回里搜不到密文内容 |
