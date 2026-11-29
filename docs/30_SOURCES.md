# 技术来源与核验登记

> 知藏 · TechVault｜开发规格 2.1｜2026-11-24｜文档状态：实施基线，不是已上线的产品。

## 核验范围

以下 S01–S20 为 2026-09-14 查阅的第一方文档与项目页面，其中 S08、S09 在 2026-11-23 更新为新的协议修订版；S21 以后为 2026-11-23 为 2.0 规格补充查阅的来源。它们支持技术决策，不构成真实安装、运行、可用性或性能测试。链接与版本未来可能变化，M0再次核验并保存lockfile。用户前述产品需求为本项目需求来源，不另编外部证据。

<a id="s01"></a>

## S01｜Node.js 官方版本周期

来源：<https://nodejs.org/en/about/previous-releases>

核验结论：核验日24为LTS；运行时选24LTS，实际补丁/lockfile由M0记录。

<a id="s02"></a>

## S02｜PostgreSQL 版本支持策略

来源：<https://www.postgresql.org/support/versioning/>

核验结论：核验日17系列为17.11且仍支持；生产保持安全修订，跨大版本升级单独验证。

<a id="s03"></a>

## S03｜PostgreSQL 17 SELECT / SKIP LOCKED

来源：<https://www.postgresql.org/docs/17/sql-select.html>

核验结论：SKIP LOCKED适用于队列类多消费者竞争，不用于一般一致性查询。

<a id="s04"></a>

## S04｜pgvector 官方仓库与更新记录

来源：<https://github.com/pgvector/pgvector>

核验结论：vector ANN索引维度与过滤需专门验证；https://github.com/pgvector/pgvector/blob/master/CHANGELOG.md 核验到0.8.6发布。

<a id="s05"></a>

## S05｜FastAPI Background Tasks

来源：<https://fastapi.tiangolo.com/tutorial/background-tasks/>

核验结论：进程内背景任务不作为本项目持久作业保障；采用独立worker。

<a id="s06"></a>

## S06｜PostgreSQL Text Search Controls

来源：<https://www.postgresql.org/docs/17/textsearch-controls.html>

核验结论：FTS转换/排名由配置与输入控制；本项目额外设计中文预分词。

<a id="s07"></a>

## S07｜GitHub Repository 与 Rate Limits 官方文档

来源：<https://docs.github.com/en/rest/repos/repos>

核验结论：仓库事实来自API；限流见 https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api ，读取响应头并退避，不写死无限吞吐。

<a id="s08"></a>

## S08｜MCP 2026-07-28 规范与变更记录

来源：<https://modelcontextprotocol.io/specification/2026-07-28/changelog>、<https://blog.modelcontextprotocol.io/posts/2026-07-28/>

核验结论（2026-11-23）：2026-07-28 是当前的协议修订版，核心改为无状态（每个请求自带协议版本与能力，不再有协议层会话），远程传输为 Streamable HTTP，并加强了授权要求。本项目 V1 只做本地 stdio 薄适配，以该修订版为基线；远程 MCP 与授权放到 V1.1。

<a id="s09"></a>

## S09｜MCP 2026-07-28 规范正文

来源：<https://modelcontextprotocol.io/specification/2026-07-28>

核验结论（2026-11-23）：工具需要明确的输入结构与调用语义；工具上的说明性标注不能代替服务端鉴权。M5 实现时按所选 SDK 的实际版本再次核对。

<a id="s10"></a>

## S10｜MDN share_target

来源：<https://developer.mozilla.org/en-US/docs/Web/Progressive_web_apps/Manifest/Reference/share_target>

核验结论：分享接收能力有限可用，必须检测与降级，不承诺所有浏览器一致。

<a id="s11"></a>

## S11｜MDN WebExtension Permissions

来源：<https://developer.mozilla.org/en-US/docs/Mozilla/Add-ons/WebExtensions/manifest.json/permissions>

核验结论：activeTab与显式用户动作适配按需收藏；跨域/后台能力需分浏览器验证。

<a id="s12"></a>

## S12｜Mozilla Readability

来源：<https://github.com/mozilla/readability>

核验结论：浏览器正文抽取候选；工程中另外进行安全消毒和保真验证，不把抽取器当安全边界。

<a id="s13"></a>

## S13｜Mammoth DOCX 转换器

来源：<https://github.com/mwilliamson/python-mammoth>

核验结论：官方明确不做输入消毒，外部文件访问应禁用；DOCX不等于旧DOC。

<a id="s14"></a>

## S14｜Docling 支持格式

来源：<https://docling-project.github.io/docling/usage/supported_formats/>

核验结论：支持多类文档输入；本项目仅作为可选重型解析增强，质量/模型下载需实测。

<a id="s15"></a>

## S15｜OWASP SSRF 防护建议

来源：<https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html>

核验结论：URL、DNS、重定向与网络边界必须共同控制，字符串过滤不能完整代替连接层。

<a id="s16"></a>

## S16｜OpenAI Structured Outputs 官方文档

来源：<https://developers.openai.com/api/docs/guides/structured-outputs>

核验结论：结构化输出有Schema/模型边界，不能代替事实与业务验证；实际provider需能力探测。

<a id="s17"></a>

## S17｜Pi goal-list-loop-audit 公开包文档

来源：<https://pi.dev/packages/pi-goal-list-loop-audit>

核验结论：核验到0.38.53；支持/goal含Done when契约、pause/resume/verify等。源码 https://github.com/DraconDev/pi-goal-list-loop-audit 。未在本环境安装运行。

<a id="s18"></a>

## S18｜Docker Compose Networking

来源：<https://docs.docker.com/compose/how-tos/networking/>

核验结论：容器网络、服务地址与宿主连接应显式配置；不把容器localhost等同宿主。

<a id="s19"></a>

## S19｜Vite 官方入门

来源：<https://vite.dev/guide/>

核验结论：运行时有最低Node要求，选择Node24LTS并在M0锁定和编译验证。

<a id="s20"></a>

## S20｜Karakeep 官方文档

来源：<https://docs.karakeep.app/>

核验结论：用于理解收藏/归档/AI整理产品组合；本项目不是fork，不继承其功能完成状态。

<!-- 2.0 增补 -->

<a id="s21"></a>

## S21｜Karakeep 的许可证

来源：<https://github.com/karakeep-app/karakeep>

核验结论（2026-11-23）：项目页写明以 AGPL-3.0 授权，归 Localhost Labs Ltd 所有。AGPL-3.0 要求把修改后的版本作为网络服务提供时向使用者提供对应源码。因此知藏不以它为起点、不复制其源码，只参考功能思路。这不是法律意见；产品化前请专业人士确认。

<a id="s22"></a>

## S22｜libsodium：sealed box、secretbox、密码哈希

来源：<https://doc.libsodium.org/public-key_cryptography/sealed_boxes>、<https://doc.libsodium.org/secret-key_cryptography/secretbox>、<https://doc.libsodium.org/password_hashing/default_phf>

核验结论（2026-11-23）：保险箱信封用到的三种构造均为 libsodium 的标准接口。本包的测试向量由 PyNaCl 1.6.2（libsodium 的 Python 绑定）与 cryptography 50.0.1 实际运行生成并验证，见 `validation/test_vault.py`。浏览器端的 WebAssembly 版本需在 T044 用同一份向量验证。

<a id="s23"></a>

## S23｜Qwen3-Embedding-0.6B

来源：<https://huggingface.co/Qwen/Qwen3-Embedding-0.6B>

核验结论（2026-11-23）：模型卡写明支持 100 多种语言，嵌入维度最高 1024 并可自定义输出维度，上下文长度 32k。作为云主机本机嵌入模型的建议选项；它在目标主机上的实际延迟与检索质量未在本包中测试，属于 T053 与 G5。

<a id="s24"></a>

## S24｜Caddy 自动 HTTPS

来源：<https://caddyserver.com/docs/automatic-https>

核验结论（2026-11-23）：Caddy 默认为配置的域名自动申请与续期证书。部署模板 `ops/Caddyfile` 未在本包制作环境中运行，属于 T036。

<a id="s25"></a>

## S25｜pgvector

来源：<https://github.com/pgvector/pgvector>

核验结论（2026-11-23）：本包的建表脚本在 PostgreSQL 16.15 加 pgvector 0.8.7（内嵌发行版）上实际执行并通过 20 个约束与隔离用例。目标版本 PostgreSQL 17 上的执行未在本包制作环境中进行，属于 T000。
