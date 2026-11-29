# 测试数据集、标注与度量定义

> 知藏 · TechVault｜开发规格 2.1｜2026-11-24｜文档状态：实施基线，不是已上线的产品。

## 1. 本包提供的数据

`fixtures/dirty_article.html`：受控广告/代码/图片清洗样例；`fixtures/links.md`：Markdown正文与代码链接边界；`fixtures/canonical_article.json`：规范内容AST样例。混合输入、URL规范化、GitHub边界、IP地址、RRF、Stars、嵌套保真及幂等用例在`validation/test_reference.py`参数化定义。所有仓库名/文章/数字为合成，不代表真实热门项目。

合成样本只能验证确定性规则和对抗边界，不足以证明公众号可抓率、LLM 分类准确率、真实视觉体验与生产检索性能。

## 2. 清洗标注格式

每个文档保存 source_artifact_hash、license/授权依据、source_type、raw blocks、gold_keep_blocks、gold_drop_blocks、uncertain_blocks、frozen_code/table/math、expected_links、expected_captions。两人/两次独立检查争议块，无法判断时保留而非默认删除。

防止过拟合：同一网站模板不能同时大比例占训练/验证集；按站点/来源分组切分。公众号页面选择普通文本、多代码、复杂表格、多图、推广尾部、引用/脚注、受限页面等不同类型。

## 3. 搜索标注格式

query_id、query、explicit_filters、relevant_resource_ids、graded_relevance(0–3)、evidence_blocks、must_not_return、has_answer、expected_temporal_scope。对“我以前收藏过”必须来自测试账户真实导入轨迹，而不是模型虚构收藏历史。

Recall@10 计算正例命中占全部已标注正例；nDCG@10 使用 graded relevance；MRR 评估首个正确答案位置。无答案正确率单独报告，不用全是正例的数据宣称“不幻觉”。

## 4. 内容质量门槛

冻结块精确一致 100%；正文保留率 ≥ 99%；明确广告噪声残留 ≤ 1%；清洁器误删正文严重事件=0。字数率之外必须人工核对数字、否定、代码缩进、表格行列和图注；单一平均分不能掩盖严重技术错误。

标签与意图：显式用户字段保存率 100%；AI 分类 macro-F1 初始目标 ≥ 0.85；歧义不强行判断率要报告。置信度只是模型输出，不直接当已校准概率；高置信错误重点抽查。

## 5. 安全样本

私网 IPv4、IPv6/映射、localhost、DNS 重绑定、重定向到 metadata、用户名密码 URL、危害图片外链、data/javascript、SVG/script、文档 ZIP bomb、源代码中的 prompt injection、跨工作区 ID、CSV 公式、游标复用、已撤销 token。

网络类在本地受控服务器/隔离网络测试，不扫描外部系统。不得把本包“IP 字符串策略通过”写成“SSRF 已完整防住”。

## 6. 发布评测操作

冻结数据 manifest hash → 锁定 prompt/model/profile → dry-run 本地确定性检查 → 经批准运行真实 provider → 计算指标与置信区间 → 人工审查错误 → 只对开发集调参 → holdout 单独报告。最终报告保留失败案例与已知限制，不只留汇总好看数字。

<!-- 2.0 增补 -->

## 2.0 增补

**双语**：检索评测集里中文查询、英文查询、跨语言查询（中文问、答案在英文内容里，以及反过来）各占不少于四分之一。

**代码保真**：不少于 30 个来自不同博客程序与平台的技术文章页面，人工核对每个代码块；指标是逐字符一致的代码块比例，目标 100%。不一致的样本归类原因并补进 `contracts/vectors/code_block.json`。

**敏感检测**：除向量外，准备不少于 200 条真实风格的短输入（一半敏感、一半不敏感），统计漏判与误判。漏判（敏感内容没加密）的容忍度为零：出现即加规则与向量。误判的目标不超过 3%。

**提醒解析**：不少于 100 条中英文口语化的提醒说法，统计规则解析的覆盖率与正确率；规则给出的结果必须全部正确（宁可解析不了交给模型，也不给错的时间）。

所有评测材料必须是合成的或使用者有权使用的；不把评测集用于调参后再拿它验收。
