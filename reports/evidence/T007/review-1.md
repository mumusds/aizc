# T007 第 1 片审核记录：Canonical AST 的校验、哈希与保真核对（ADR-054）

本片叠在 T006 第 7 片 `agent/T006-blocked-receipt` 上（审核范围是相对它的三点差异），审核合同是 ADR-054 第 1–5 条，以及它引用的 `contracts/content.schema.json`、docs/10 第 2、4、8 节、docs/36 第 2 节、`validation/reference.py` 的 `block_hash`、`frozen_hash`、`flatten_blocks`、`validate_preservation`。

本片的改动：
- 合同（提交 `1fa8ba5`）：ADR-054；docs/29 第三十六批；`MANIFEST.json`。
- 实现（提交 `2c87aa8`，变异测试以后 `2d87f56`）：新文件 `backend/app/content/__init__.py`、`canonical.py`（`checked`、`walk`、`block_hash`、`document_hash`、`canonical_json`）、`fidelity.py`（`frozen_hash`、`frozen`、`preserved`）；新测试 `tests/unit/test_content_canonical.py`。

审核之前：`tests/unit/test_content_canonical.py` 78 个通过（`-W error`）；ruff、mypy 通过。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用；T006 第 4–7 片的审核排在前面，本片随后。审核开始以前先做了变异测试（下一节）。

## 审核之前的变异测试

脚本 `reports/runtime/t007-mutants/mutants-t007s1.py`：31 个变异体，每个去掉或削弱一条规则（模式整串匹配、深度与块数的界及其边界、循环、遍历子块、id 唯一、哈希核对、块哈希的范围、规范 JSON 的键排序、严格类型、不许别的字段、各类型块的属性、`language`/`caption` 不能是 null、`archived` 要有 `artifact_id`、三种格式、标题层级的范围、冻结块的范围与 `language` 例外、冻结属性、冻结块的顺序、文字核对、空白不算改动），在分离的检出里各跑一次 `tests/unit/test_content_canonical.py`（`-x -W error`）。

- `2c87aa8`：日志 `t007s1-mutants-2c87aa8.log`（SHA-256 `255123656540b4f8fe0d2cb8a738bb144bdd4534c408583b8ebfaf18fff501a0`）。未变异 72 个通过；31 个里 28 个被杀，3 个存活：
  - “不严格”（`strict=False`）：测试里没有能被宽松模式转换的值（例如写成文字的页码）。
  - “`caption` 可以是 null”：测试没有给 null 的说明。
  - “冻结块的顺序不算”：调换冻结块的测试同时改变了文字的顺序，文字核对先发现了。
- 修复 `2d87f56`：`REFUSED` 加上页码写成文字、`true`、`3.5`，作者不是文字，说明与 `alt` 是 null；新增两个文字相同、属性不同的表格调换顺序的用例。脚本不变。
- `2d87f56`：日志 `t007s1-mutants-2d87f56.log`（SHA-256 `9bd35f8e70b6e940c4541011417fb5a5a055d91d0ab7a34edae6c804e1ca830c`），脚本 SHA-256 `954bb7a972bbc59c251a05513f1264171dc36f59aa673487bc209b63b62abbf7`。未变异 78 个通过；31 个全部被杀。
