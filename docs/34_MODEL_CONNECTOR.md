# 内网模型连接器

> 知藏 · TechVault｜开发规格 2.1｜2026-11-24｜文档状态：实施基线，不是已上线的产品。

## 1. 要解决的问题

知藏部署在境外云主机上，使用者的大模型跑在自己内网的机器上（Ollama、vLLM、LM Studio 等）。云主机连不进内网，使用者也不想在路由器上开端口。

连接器是一个在内网机器上运行的小程序，**由它主动向云主机发起连接**，把云主机排队的请求取回来交给内网模型，再把结果送回去（决定 D16）。内网不需要开放任何入站端口。

参考实现在 `connector/zhicang_connector.py`，只依赖 Python 标准库，可以直接使用，也是产品版连接器的行为基准。

## 2. 使用

1. 在知藏的“设置 → 模型”里点“添加内网连接器”，起个名字。页面显示一次令牌与启动命令。
2. 在内网那台机器上：

```bash
export ZHICANG_SERVER_URL=https://你的知藏域名
export ZHICANG_CONNECTOR_TOKEN=刚才显示的令牌
export ZHICANG_MODEL_URL=http://127.0.0.1:11434/v1
export ZHICANG_MODEL_NAME=qwen2.5:14b
python3 zhicang_connector.py --check    # 自检：模型可用、服务器可连接
python3 zhicang_connector.py            # 常驻运行；建议用 systemd 或容器托管
```

3. 设置页显示“在线”。在路由表里把“私有内容用的生成模型”指向这个连接器。

内网机器必须经代理才能访问外网时，另设 `ZHICANG_SERVER_PROXY`。这个代理只用于连接知藏服务器；访问模型永远直连，也不理会环境变量里的代理设置。

配置文件的格式见 `contracts/connector-config.schema.json`，启动时按它校验，不合法就拒绝启动：server_url 不能带路径，只有 localhost 与 127.0.0.1 允许 http；令牌长度 40 到 200；model_timeout_seconds 不超过 3600；context_window 不小于 1024。

## 3. 协议

三个接口操作，都在 `contracts/openapi.yaml` 的 connector-protocol 标签下，只接受连接器令牌：

| 操作 | 作用 |
|---|---|
| `connectorPoll` | 长轮询。服务器最多挂起 `wait_seconds`（上限 30 秒）；有请求就返回一个，没有就返回空。每次调用刷新在线状态并上报模型名与上下文长度 |
| `connectorSubmitResult` | 回传结果或错误，带租约令牌 |
| `connectorExtendLease` | 生成时间长时续租 |

一次请求的经过：

```
worker 需要为一条 local_only 内容生成简介
  → 写入 connector_requests（state=queued，带过期时间）
连接器 poll
  → 服务器把一条 queued 改为 leased（租约令牌、租约到期时间），返回请求
连接器调用内网模型（期间每 20 秒续租）
连接器 submit result
  → 令牌相符且租约未过期：state=succeeded，清空请求体，结果交给 worker
  → 否则 409，结果丢弃
租约过期而没有结果 → 回到 queued，尝试次数加一；超过上限或超过过期时间 → failed 或 expired
```

期限与大小：

| 项目 | 规定 |
|---|---|
| 租约 | 60 秒；连接器生成期间每 20 秒续租 |
| 领取期限 `expires_at` | 后台请求 7 天；交互式请求 30 秒 |
| 交互式请求入队前 | 先看连接器是否在线（`last_seen_at` 在 45 秒以内）；不在线就不入队，直接按第 5 节降级 |
| 请求体 | 服务端保证一条 ConnectorWork 序列化后不超过 1 MiB，超出就分段或少选上下文；参考连接器的接收上限是 2 MiB |
| 模型结束原因 | finish_reason 不是 stop、length（缺省按 stop）时，连接器回报 status=error、error_code=model_error，不把被过滤或异常结束的输出当作正常结果 |

## 4. 安全规定

**连接器一侧**（参考实现已做到，`validation/test_connector.py` 有对应测试）：

- 只发起出站请求，不监听任何端口。
- 只访问配置里写定的两个地址：知藏服务器与模型地址。不跟随重定向。
- 服务器地址必须是 https（本机调试地址除外）；校验证书。
- 只接受 chat 能力的请求；其他一律拒绝。不执行命令、不读写配置之外的文件。
- 知藏的令牌不会发给模型；模型自己的密钥不会发给知藏。
- 日志只记录请求 ID、耗时、是否成功，不记录请求与回答的内容。
- 令牌被吊销（401、403）时退出，不重试。

参考实现还差一条，由 T052 补上并测试（[ADR-028](26_ADR.md)）：每次发送正文时，实际连接的对端都必须是本机或内网地址（回环、私有、链路本地），连接绑定校验过的地址；指向公网地址的配置拒绝启动；启动之后解析结果变成公网地址时，这次请求不发。免得 local_only 的正文经连接器转发到云端。

**服务器一侧**（由 T052 实现并测试）：

- 连接器令牌只存哈希；只能访问 connector 协议的三个操作，不能访问任何用户数据接口。
- 请求到达时还没有工作区上下文：认证中间件把令牌的 SHA-256 写进 `app.connector_token_hash`，`connector_token_lookup` 策略只放行哈希相符的那一个连接器；取得它的工作区后再设置 `app.workspace_id`，之后的读写照常受工作区隔离（ADR-011）。
- 连接器只能领取自己工作区的请求。
- 发给连接器的请求体只包含完成这次生成所需的文字，不包含资源 ID 之外的元数据。
- 请求进入 succeeded、expired、cancelled 时，请求体在同一次更新里清空，由建表脚本的 CHECK 约束强制；failed 的请求允许暂留请求体，由定时的 retention 任务清理（见 [后台任务](16_BACKEND_JOBS.md) 的 2.0 增补）。结果写入它该去的地方后清空。
- 轮换令牌后旧令牌立即失效。
- 模型返回的内容是不可信数据：按与云端模型输出相同的方式校验（JSON 结构、白名单操作），不当作指令。

## 5. 离线时的行为

工作区没有配置任何连接器时，local_only 内容的生成任务直接跳过（不排队），内容照样可以按关键词与向量检索，只是没有模型整理出的简介与标签；问答按下面连接器离线的方式处理。

连接器不在线时，需要它的任务停在等待状态，界面显示“等待内网模型”。**绝不改发云端模型**——这是硬性规定，有安全测试专门验证（R053）。

等待连接器期间任务状态为 `blocked`，error_code 为 `waiting_connector`。请求过期或失败后任务为 `failed`，error_code 为 `connector_timeout`，可以由使用者或管理员重试。

交互式请求（问答涉及 local_only 内容）在连接器离线时不入队：先返回检索结果，answer 为 null，degraded_reasons 带 `connector_offline`；界面提示并给出“只用公开内容回答”（界面文案；公开内容指 ai_policy=remote_allowed 的内容），用 `SearchRequest.answer_sources=remote_allowed_only` 重问。ai_policy=disabled 的内容（含全部密文）在任何情况下都不进入回答的上下文，只出现在结果列表里。

等待中的后台任务不阻塞其他流程：内容照常可读、可搜（嵌入在云主机本机完成，不依赖连接器），只是暂时没有 AI 生成的标签与简介。

## 6. 只支持 chat 的原因

嵌入与重排放在云主机本机（决定 D15）：检索时每次查询都要算向量，如果依赖内网机器，连接器一离线搜索就坏了；而且同一个工作区的向量必须来自同一个模型，不能时而本机时而内网。所以连接器只承担生成类任务，离线只影响“有没有 AI 简介”，不影响“能不能搜到”。

## 7. 以后

用户多了之后，可以在带显卡的云主机上部署大模型，作为 location=host 的生成模型加入路由表，协议与数据结构不需要改。
