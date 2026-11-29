# 内容清洗、保真排版与阅读数据格式

> 知藏 · TechVault｜开发规格 2.1｜2026-11-24｜文档状态：实施基线，不是已上线的产品。

## 1. 四层内容而非 LLM 重写

**Raw**：原 URL、响应元信息、原文件/捕获 HTML、捕获时间、内容哈希；不可变，默认不直接渲染。

**Extracted**：解析器抽取的有序原始块，保留 origin locator、图片原址、代码原字符串、表格和公式。

**Canonical**：经校验激活的 Content AST；正文内容保真，语义块清晰，清洗操作可追踪。

**Derived**：AI 摘要、分类、实体、推荐、翻译、解释；单独保存模型/提示词/来源版本，不能回写作者正文。

Markdown 与安全阅读 DOM 从 Canonical 生成，渲染模板改变无需再次调用模型或改写正文。并非“让 AI 每篇写一个统一 Markdown 模板”，而是让 AI 只建议结构操作，阅读器确定性渲染同一模板。

## 2. Content AST

根含 schema_version、title、language、source、blocks。block 具备 id、type、text、attrs、children、origin、content_hash。类型支持 heading、paragraph、list、list_item、code、table、image、math、quote、divider、footnote。代码保留 raw_code 和语言；表格保留单元格与 span；图片引用 artifact_id+alt+caption；链接作为 inline mark 保留 label/href。

合并单元格无法无损导出 GFM 时保留安全 HTML 表格或同时导出 AST，不能悄悄摊平成错误表格。数学保留原始 TeX/MathML 表示；不让模型猜测截图里的公式。

## 3. 清洗策略

确定性解析器优先移除 script/style/表单/导航/推荐容器/追踪像素；基于 DOM 位置、可见性、link density、站点规则识别正文。Mozilla Readability 可作为浏览器侧抽取器，但抽取与安全消毒是两个步骤，不默认其输出就是安全 HTML。[S12](30_SOURCES.md#s12)

图片分类需要上下文：架构图、教程截图、二维码技术说明可能是正文；“有二维码”不能直接等于广告。高置信广告/关注公众号推广可排除，低置信块默认折叠保留，清洗记录允许恢复。来源与作者署名不得当广告删除。

公众号适配器先处理 `data-src` 等懒加载属性与结构，但以真实页面测试为准。不能声称读取渲染 DOM 就保证所有图都可离线：跨域/防盗链/登录/尚未加载仍可能失败。抓取失败保留可解释占位，不在阅读时默认加载远程追踪图。

## 4. AI 结构操作白名单

AI 输入是有限长度 block 摘要+ID，输出 `prompts/structure.md` 指定的操作 Schema。允许的只有 `contracts/structure_ops.schema.json` 里的五种：set_heading（将明显标题块标为 heading 并指定层级）、merge_adjacent（合并被换行误拆的相邻段落）、fold 与 exclude_suggestion（对不确定的推广块提出折叠或排除建议）、set_code_language（只改代码块的语言标注）。禁止：替换正文 text、修改数值/否定词/代码/链接、重排论证顺序、为原文编写新结论。

代码、表格、公式三种块（code、table、math）先冻结，见 [代码块保真](36_CODE_BLOCK_FIDELITY.md) 第 4 节。应用操作后核对：冻结块哈希不变、非排除正文文本守恒、块覆盖完整、链接映射保留、无重复/悬空引用。保真失败回退规则版本，而不是多问模型几次“保证原文准确”。

## 5. 质量度量

正文保留率 = 输出中保留的黄金正文字符数 / 黄金正文字符数；噪声残留率 = 黄金噪声中仍显示的字符数 / 输出总字符数。不得用输出/输入长度比充当保真证明，因为原输入含广告。

冻结代码/公式/关键表格：精确比对规范化换行后的内容哈希；普通正文可忽略空白但必须另外检查数字、代码标识、否定词、链接序列。合成测试通过不代表真实公众号普遍有效；真实样本必须人工核验。

## 6. DOCX/PDF/HTML/Markdown

DOCX：Mammoth 输出 HTML 再统一消毒与 AST 化；外部文件访问禁用。Mammoth 不负责消毒，这一安全边界必须补做。[S13](30_SOURCES.md#s13)

文本型 PDF：解析器输出块与页码，复杂布局置信度低时优先原文件视图。Docling 为可选增强，需独立预热/下载模型与隔离内存，不要默认部署时暗中拉大模型。[S14](30_SOURCES.md#s14)

Markdown：用真正 Markdown parser，不用 regex 全文换标题；禁用内联 HTML 执行，code fences 原样保留。HTML：移除主动脚本并做节点/属性/协议白名单。老 `.doc` 与云端 Docs URL 不混同 DOCX；扫描件 OCR 显式可选并报告误差。

## 7. 阅读安全和版本

默认阅读器只接收 AST，不接收任意 HTML；renderer 使用固定组件映射。原始 HTML 快照放隔离域或 attachment，不与主站同源执行。图片代理也执行 URL 安全验证；禁止直接向任意原图 URL 携带 Cookie/令牌。

高亮锚点记录 version_id、block_id、exact quote、prefix/suffix 和偏移。新版本用 exact quote+上下文重定位；不唯一则标记“需定位”，保留旧版高亮，不能移到错误段落装作成功。


## 8. 审核补充：嵌套保真与结构限额

保真必须遍历完整AST，不只检查顶层；列表、引用、表格中嵌套的代码/公式一律冻结。容器text仅保存自身文字，不能重复存children全文。树深度≤32，总块数≤20,000，block_id在单版本唯一；超限降级并提示，不截断后冒充完整归档。

结构调整前后对所有技术块按原序比对完整载荷，包括代码缩进/换行、数学符号、表格单元格与顺序。普通正文仅允许明确的段落空白变化；删除推广内容必须记录被排除块、规则/模型来源、原位置及恢复入口。知识库问答生成的概述不反写正文。

本包第二轮嵌套测试实际暴露了参考校验器漏检，已修正为有界整树遍历；生产实现还需独立验证解析器、AST渲染器和真实文章，以免把小型参考函数当成通用内容保真证明。

<!-- 2.0 增补 -->

## 2.0 增补

**四层不变**（决定 D10）：原件、抽取结果、清洁正文（Canonical AST）、AI 派生，各自独立保存。AST 是清洁正文的唯一事实源；模型只能提出 `contracts/structure_ops.schema.json` 里的五种结构操作。

**代码块**：2.0 把代码块的还原提前到正文抽取之前，并冻结结果。完整规则见 [代码块保真](36_CODE_BLOCK_FIDELITY.md)。结构操作新增 `set_code_language`，只改语言标注。

**表格文档**：XLSX 与 CSV 转成 AST 的表格块，每个工作表一个小节，保留表头；公式取计算结果并在块属性里标注；超过上限的表截断并在文首说明。

**图片类型**：image 资源的“正文”是识别出的文字。`contracts/content.schema.json` 里块的 origin 只有 locator 与 page，没有表示文字识别的标记；识别出的文字放在 image 块自己的 `text` 里，原图由同一块的 `attrs.artifact_id` 指向。阅读器同时显示原图。

**密文类型**：secret 资源没有任何正文版本，阅读器不处理它。
