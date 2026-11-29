# 设计：三个可以直接用的原型

用浏览器打开 `index.html`，或者直接打开下面三个入口。说明文档是 [docs/39_DESIGN_SYSTEM.md](../docs/39_DESIGN_SYSTEM.md)。

| 入口 | 内容 |
|---|---|
| `web/index.html` | 网页端：首页与命令栏、资料库、开源、网址、备忘、待看、提醒、保险箱、发现、回顾、导入、设置、登录 |
| `extension/index.html` | 浏览器扩展：弹窗、页面上的命令栏、采集回执、选项。画了一个假的浏览器窗口来演示 |
| `admin/index.html` | 管理后台：总览、用户与邀请、工作区与配额、任务、模型与连接器、审计、系统设置 |

| 文件 | 内容 |
|---|---|
| `index.html` | 总览：色彩与全部界面的缩略图，点缩略图进入对应界面 |
| `tokens.css` | 设计令牌（与 `contracts/design-tokens.json` 同源） |
| `app.css` | 组件样式的基准实现 |
| `core.js` | 三个原型共用的界面工具：路由、对话框、提示条、命令栏组件、本机存储 |
| `seed.js` | 演示数据。人名、仓库、域名、数字全部是虚构的 |
| `command-core.js` | 命令栏规则的 JavaScript 实现（命令匹配、模式识别、敏感检测、提醒解析），通过了 `contracts/vectors/` 的相关向量 |
| `command-core.test.mjs` | 上面那个文件的向量测试：`node design/command-core.test.mjs` |
| `commands.js` | 由 `contracts/commands.json` 生成的数据，供页面在本地直接打开时使用 |
| `pages.json` | 界面清单：编号、标题、入口文件、路由、视口、对应的需求 |
| `screenshots/dark/`、`screenshots/light/` | 每个界面明暗两套截图 |

## 怎么用

- 命令栏能输入：试试 `/`、`/ky`、`ai 编程 https://github.com/xxx/xxx`、`/提醒 明天下午三点 续域名`、`/待看 https://example.com/a`、`root Abc@12345 测试机`、`pgvector 怎么建索引？`。
- 数据存在这台浏览器的本机存储里，刷新还在。“设置 → 导入导出”里可以恢复演示数据；地址加 `?fresh=1` 也可以。
- 地址加 `?theme=dark` 或 `?theme=light` 指定主题，加 `?lang=en` 看英文界面。
- 扩展原型与网页端原型共用一份数据：在扩展里收藏之后，网页端马上能看到。
- 演示保险箱的主密码是 `zhicang-demo`。

## 原型不是产品

原型没有后端，这些事它不会做，界面上也都写明了：真的抓取网页、语义检索（只做关键词匹配）、调用模型写简介与回答、发送邮件与 webhook、多人与权限、文字识别。
保险箱用浏览器自带的 WebCrypto 真的加解密（ECDH P-256、AES-GCM、PBKDF2），流程与界面和正式实现一致，算法不同；正式算法见 [docs/32_VAULT_ENCRYPTION.md](../docs/32_VAULT_ENCRYPTION.md)。

截图由无头 Chrome 按 `pages.json` 的视口渲染。字体用的是渲染机器上的系统字体，在其他系统上字形会略有不同，这是预期内的。
