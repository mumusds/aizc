# T029 第 5 片 5b-3：路由面板的 AI 生成开关、两个生成槽位与密文一行，审核记录

Codex（GPT-6.2-Astra，只读，effort high：本小片只动界面与它的测试，按 CLAUDE.md 可用 high）审核本小片相对 5b-2 的改动。本分支叠在 5b-2（`agent/t029-models-delete`）上，5b-2 又叠在 5b-1、5a 上；每轮的基点是 5b-2 当时的最后一个提交 `29ae5cb`，5b-2 及以下不在本次范围。审核合同在 `reports/runtime/t029-5b3-mutants/contract-<轮>.txt`：本小片的范围、拆分、改动，ADR-042 第 6 条前三项与第 7 条相关部分的原文，原型的对应代码。

本小片的改动：
- `frontend/apps/web/src/Models.tsx`：条目表下面的“路由”面板（原型的 setrow）：
  - “使用 AI 生成”：开关，点一下是一次整体保存，只翻转 `enabled`，成功不另提示（原型的 `pref.ai` 也不提示）。
  - “允许云端的内容”（`routing.generation_public`）与“仅内网的内容”（`routing.generation_private`）：各一个受控的 select，第一项“不使用”（保存为 null）；选项是启用、没撤下的生成条目，“仅内网的内容”只列 host 与 connector 的；槽位当前指向的条目不论什么状态都列出来。选项写作“位置 · 名称”。选了就是一次整体保存，只改这个槽位，成功提示 `settings.models.routed`。
  - “密文”：说明一行“不使用任何模型”。
  - 保存在途时开关与两个 select 都停用；嵌入与重排槽位整体保存时原样带回。
- `frontend/apps/web/src/pages.css`：`.setrow__choice`（原型的 select 宽 260px，窄屏不超过这一行）。
- 测试 `models.test.tsx`：六个用例；条目表的 `switches()` 只取表里的开关。

## 第 1 轮（两遍）

审核 `29ae5cb..722734e`。两遍：`reports/runtime/codex-review-20261205T212458Z-r1.dihG3v/review.json`（SHA-256 `a535210ba0d289b263eb7e292161f9b66de643e7748314afbee74c53c3b3eb38`）0 高 3 中；`reports/runtime/codex-review-20261205T212616Z-r1.3leXes/review.json`（SHA-256 `e23136d62019f9ad8e1782f402192e4006d68752b20c259927fbd9bb21a18972`）0 高 3 中。两遍都认为实现与 ADR-042 相符，意见都是测试抓不到的回归；合并去重后 4 条。

| 来源 | 级别 | 问题 | 核实 | 处理（`808f703`，只改测试） |
|---|---|---|---|---|
| 第一遍 R1-03、第二遍 R1-01 | 中 | 选项用例分不出“启用”与“没撤下”两个条件各自被去掉 | 成立 | 加一个只因停用、一个只因撤下而不列出的 host 生成条目，完整选项断言照旧 |
| 两遍的 R1-02 | 中 | AI 生成开关只验证了打开，没验证关闭 | 成立 | 打开的响应之后再点一次，核对第二次请求的 `If-Match` 与只改 `enabled` 的整个请求体 |
| 第一遍 R1-01 | 中 | 私有槽位选中以后没核对实际发出的 ID | 成立 | 截下这次 PUT，核对 `If-Match` 与只改 `routing.generation_private` 的整个请求体 |
| 第二遍 R1-03 | 中 | 生成槽位的保存用例发现不了嵌入与重排槽位被清空 | 成立 | 夹具加本机嵌入与重排条目、两个槽位指向它们，改公开槽位与清空私有槽位时核对它们原样带回 |

## 第 2 轮

审核 `29ae5cb..808f703`，焦点是上一轮之后的修复提交 `808f703`。结果 `reports/runtime/codex-review-20261205T212902Z-r2.s8808I/review.json`（SHA-256 `d4fcecd98b9f0329e023f2d8b918c8b7f89d3b34965e9411039ba7a54f0f9807`）：通过，0 高 0 中 0 低，无跟进意见。

## 变异

`reports/runtime/t029-5b3-mutants/spec1.json` 的 18 个变异在 `808f703` 上跑（AI 开关不翻转、显示反了、在途不停用；选项列出停用的、撤下的、别的用途的、不允许的位置的；当前指向的条目不保留；私有槽位列出 remote；不提示路由已更新；“不使用”不发 null；改错槽位；槽位在途不停用；select 没有标签；密文一行不说明；AI 开关总是打开；整体保存清掉别的槽位；私有槽位总发 null），全部被预期的用例抓到：`reports/runtime/t029-5b3-mutants/batch1/mutants.log`（SHA-256 `bd8dc06e8b52f83df210cdb401f77478192de1c08e2be756cf6bc789e9047049`）。

## 结论

第 2 轮通过（高、中级：第 1 轮两遍各 3 条、合并去重 4 条，第 2 轮 0 条）。最后受审的提交是 `808f703`，之后只有本记录。5b-3 叠在 5b-2 上，5b-1、5b-2 之后的修复提交合进来时不改本小片的代码；按 5a、5b-1、5b-2、5b-3 的顺序合并。
