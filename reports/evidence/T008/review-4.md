# T008 第 4 片审核记录：目录跟随阅读、阅读器的 j、k、o 键（ADR-076）

本片叠在第 3 片 `agent/T008-images` 上（审核范围是相对它的三点差异）。

审核合同：
- ADR-076 第 1–3 条；
- 它引用的：
  - docs/14 第 4 节（阅读器里 `j` `k` 滚动、`o` 打开原文；组词期间不触发快捷键）、第 5 节（目录跟随滚动高亮当前小节）、第 9 节（减少动态效果）；
  - 原型 `w08-reader` 的 `.toc a.is-on`（`design/app.css`）；
  - ADR-074（目录只在清洁正文视图里有；原文视图只有原网页的链接）。

本片的改动（不改合同）：
- ADR（提交 `d120ab1`、`7b29e86`）：ADR-076；docs/29 第五十八批；`MANIFEST.json`。
- 实现（提交 `e0717bd`；`67119ea` 去掉两处测不出差别的判断并补测试；第 3 片的修正经合并 `344d30f` 带上来）：
  - `frontend/apps/web/src/Reader.tsx`：目录的当前项；按键。
  - `frontend/apps/web/src/reader.css`：`.toc a.is-on`。
  - `frontend/apps/web/src/reader.test.tsx`：3 个用例；目录用例的第 3 级检查改为看 `l3` 这个类，不看整个 `className`。
- 手写约 60 行代码与 130 行测试。

审核之前的检查，都通过：
- `frontend/apps/web` 的全部测试 794 个；
- `npm run check`；
- 规格校验 docs、reference、design、manifest、db 五档 PASS；`gen_docs.py --check` 退出码 0。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用。本片的审核排在第 3 片之后。审核开始以前先做了变异测试与门禁（下两节）。

## 审核之前的变异测试

脚本 `reports/runtime/t008-mutants/mutants-t008s4.py`（SHA-256 `0e84c4374bd30ba7dff8876bed623046d7718847269b8b475adaa71f5177cd16`）有 27 个变异体，每个去掉或削弱一条规则：
- 目录：
  - 没有当前项；取第一个而不是最后一个过线的；线在一半处；正好在线上的不算过线；到底部不取最后一项；没滚动也算到底；滚动时不判断；窗口大小变化时不判断；
  - 没有 `aria-current`；没有 `is-on`；当前项的样式不是原型的。
- 按键：
  - 没有 `j`；`k` 往下滚；一次滚半个窗口；不管减少动态效果；`o` 不带 `noopener`；没有原址也按 `o`；
  - 组词时起作用；`keyCode` 229 时起作用；带 Ctrl、Meta、Alt 时各自起作用；在输入框里起作用；在文本框与可编辑区域里起作用；对话框开着时起作用；被别的处理拦下以后仍起作用；离开页面以后仍起作用。

在分离的检出里，每个变异体各跑一次 `node --max-old-space-size=600 --import tsx --test src/reader.test.tsx`（在 `frontend/apps/web` 下）。

- `67119ea`：日志 `t008s4-mutants-67119ea.log`（SHA-256 `a8d9a1567d6df2e54d59071ccae10ce98456b8f3b3669851d2c8b4889d830aae`）。未变异 18 个通过；27 个变异体全部被杀。
- `344d30f`（合并了第 3 片的修正）：日志 `t008s4-mutants-344d30f.log`（SHA-256 `b86a0822d30c05addb2f795f7b70698078263f12110e083ba4e51f13bb0c79ab`）。未变异 18 个通过；27 个变异体全部被杀。这一轮期间机器上没有跑别的测试。

## 门禁

`344d30f`（第 4 片的顶端，含第 2、3 片）上跑了 `scripts/run_gates.py --established`：分离的检出，工作区干净，2026-12-09 11:11–11:46 PST。

| 门禁 | 结果 |
| --- | --- |
| G0 | PASS |
| G1 | PASS（794 + 3） |
| G2 | PASS（1328） |
| G3 | PASS（386） |
| G4 | PASS（190） |
| G6 | PASS（2203） |

结果在 `reports/runtime/20261209T191150-gates/gates.json`（SHA-256 `b69a2fd77b69110d47186711501620cc3b7550c168ba021630daa1e4a22737ea`），副本在 `reports/runtime/t008s2-4-gates-344d30f/`（不入库）。
