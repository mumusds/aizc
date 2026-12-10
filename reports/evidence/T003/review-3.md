# T003 第 3 片审核记录：命令栏先预览（ADR-082 第 2 条）

本片叠在第 2 片（`agent/T003-preview`）上，审核范围是相对它的差异。审核合同：ADR-082 第 2 条，以及它引用的 ADR-037（存入的输入与草稿）、docs/09 第 5 节；设计 `w03-receipts` 与 `design/tokens.css`。

本片的改动（`202162d`、`c67ef11`）：
- 新文件 `frontend/apps/web/src/batch.ts`：可能开始一个链接的地方的计数（与存入拆链接的起点相同：不分大小写的 `http://`、`https://`，`git@主机:`）、请求体字节数的检查、`previewIngestion` 的调用与回答的归类（项、过多、被拒绝、没回答）、字节数的写法。
- 新文件 `frontend/apps/web/src/BatchPreview.tsx`：预览对话框：三个数、每一项（类型标记、标题、状态）、“取消”与“存入 N 项”。
- `frontend/apps/web/src/App.tsx`：回车时请求体超过 2 MiB 不发、多于 20 处起点先预览（30 秒没回答算没回答；命令栏换了内容的回答丢掉）、多于 20 项显示对话框、否则直接存入；确认用同一个请求体存入，取消什么都不存；过多、过长、被拒绝、没回答各有提示，输入留在命令栏，换了内容提示就去掉。
- `frontend/apps/web/src/api.ts`：`ApiFailure.limit`（`details.limit`）。`frontend/apps/web/src/pages.css`：三个数的样式（只用设计令牌）。
- 测试：新文件 `frontend/apps/web/src/batch.test.tsx`（9 个用例）。
- 手写约 560 行（其中测试约 290 行），超过每个 PR 400 行的建议：对话框、命令栏的流程与它们的测试分不开。

审核之前的检查：`npm run check` 与网页的全部测试通过。

写测试时的发现：失败的 `assert.equal(元素, null)` 会打印整个 jsdom 元素，变异测试时把进程的内存用完（整个文件约 25 秒以后崩掉，看不出是哪个用例）；改为 `assert.ok(page.dialog() === null, …)`（`c67ef11`）。

## 审核之前的变异测试

脚本 `reports/runtime/t003-mutants/mutants-t003s3.py`（SHA-256 `ca5e091e1f4dca5b85f45ce37c31ddbfee6a71d841cbcfdf5dcb39fa288c7363`），在分离的检出里、`c67ef11`、工作区干净，跑 `batch.test.tsx`，日志记下失败的用例名。18 个变异全部被杀，日志 `t003s3-mutants-c67ef11.log`（SHA-256 `a8a6991d42fa4897edacd910b0da61c46b08f8a404e565c106c22fbe29db4783`）。在 `202162d` 上的那一次（`t003s3-mutants-202162d.log`）因上面的内存问题作废。

## 门禁（审核之前）

在分离的检出里对整摞的顶端 `a602762`（第 5 片，含第 1–4 片）跑 `scripts/run_gates.py --established`，工作区干净，真实 PostgreSQL 17：G0、G1（883 + 3 个用例）、G2（1368）、G3（387）、G4（端到端 214）、G6（2324）全部 PASS。结果复制在 `reports/runtime/t003-gates/gates-a602762.json`（SHA-256 `f3db6b42c7bf9f9a966ae1c9a2eaa9f903fefe6514fd1684ed7c19ecfef77539`），终端输出 `reports/runtime/t003-gates/gates-a602762.out`（SHA-256 `89416872918aadc0bf18a540b8ef6160bdfb35900d3b844ac09f3981f88c9cff`）。
