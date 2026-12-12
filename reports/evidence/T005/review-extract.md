# T005 抽取片审核记录：捕获的页面的抽取、版本、标题、图片与结构任务

本片是产品代码，叠在存入片 `agent/T005-save` 上（存入片叠在合同片 `agent/T005-contract` 上）。合同片的五轮审核、收口复核与五次再复核审的是合同与抽取的代码一起（见 `review-contract.md`）；本记录从抽取片自己的第 1 轮算起，审核范围是相对合同片的差异，存入片的改动另审（`review-save.md`）。审核合同：`tasks/BACKLOG.json` 里 T005 的验收与步骤；ADR-084 全文，以及它引用的 ADR-039、ADR-044、ADR-055 至 ADR-060、ADR-062、ADR-063、ADR-070、ADR-071、ADR-078、ADR-083，docs/06 第 8 节，docs/07 的 refreshResource、activateContentVersion、getIngestion、cancelIngestion，`goal.md` 与 `contracts/decisions.json`。

本片的改动：捕获的页面的抽取（`extracting.py`）、共用清洗里代码的读法（`content/code.py`、`content/extract.py`）、结构任务结束时的再排（`structuring.py`）、图片任务的排法（`imaging.py`）、刷新（`api/resources.py`）、换版本（`api/versions.py`）；用例 `tests/security/test_capture_extract.py`（新）与 `test_content_code.py`、`test_images_job.py`、`test_images_retry.py` 等的有关用例。

## 第 1 轮

审核 `0999122c...e79d39f1`（xhigh，gpt-6.2-astra）。`reports/runtime/t005-review/extract-r1-review.json`（审核目录里的 `review.json` 的副本，SHA-256 `1e01145cce2fbcf5b09b302d67951ed162ed62885c5cc93f6ca98537cc32ff07`）：要修改，4 高 4 中 0 低，没有跟进。8 条都核实成立（R1-08 是用例的保真，不是产品代码的错）。

- **R1-01（高）按行读的代码，控件里的行照读。** 核实：`_strings` 从传入的节点往下跳过控件与不显示的元素，`text()` 的分行路径却先由 `_top_lines()`、`find_all("li")` 从整棵子树挑出行，再从每一行往下读：行本身在 `<textarea>`、`<select>`、`<template>` 里时，跳过的边界在它上面，读不到。修改：`_shown` 核对行本身以及它与容器之间的元素都不是控件、不是不显示的（`SILENT`、`CONTROLS`），两种分行都先滤掉；ADR-084 第 6 条写明。用例：`textarea.line`、`select>option.line`、`select>li`、`template>span.line` 夹在两行代码之间，读出的只有那两行。
- **R1-02（高）先后只看另一次捕获的任务成功没有，不看它写了没有。** 核实：`superseded` 只要后受理的那次的任务 `succeeded`；`earlier` 只要先受理的那次的文件是现在的原件，任务结束没有都算。`run()` 对什么都没写的任务（文章在读的时候被编辑，跳过写回）也回 `Done`。一开始判成误报，找到现有用例 `edited()` 的“读的时候被编辑”的情形以后改判成立：后受理的那次成功却没写，挡住先受理、本该写的合并捕获；先受理的那次被撤销，它的文件仍是原件，后受理的那次把页面换到用户的编辑之上。修改：另一次捕获（`l`、它的项 `li`）只在它成功、且资源有一个版本出自它的文件、在它的地址（`raw_artifact_id`、`canonical_ast` 的 `source.url`）时才算读过；ADR-084 第 4 条写明。用例：`test_a_new_article_s_capture_edited_while_its_page_was_read_writes_nothing` 加一种先捕获过同一字节、合并、被撤销的情形；`test_a_capture_accepted_later_that_wrote_nothing_leaves_an_earlier_merged_one_its_page`。
- **R1-03（高）清洗结果相同的两个原件共用派生版本。** 核实：捕获的页面的 `captured_at` 只到秒，同一地址、同一秒收到、清洗后相同的两份字节，基础版本的 AST 哈希相同，`NEWEST` 沿哈希找到的派生版本可能出自另一份字节，`_version()` 跳过切换，下载的原件是另一份。修改：`captured_at` 到微秒（`isoformat()`，与 `app.converting` 给文档的相同），两份文件的基础版本就是两份内容，派生链不再交叉；ADR-084 第 4 条写明。没有采用“派生链每一步核对原件”：派生版本本来就带基础版本的 `raw_artifact_id`，内容身份不同以后不会再找到另一份的。用例：两份字节不同、清洗相同的页面，文件的收到时间相差 0.1 秒，刷新、跑图片任务以后再捕获第一份，下载的原件是第一份的字节。
- **R1-04（高）同一页面已由后来的捕获写下，重试先前失败的合并捕获，回执仍是失败。** 核实：`superseded` 让重试的任务走 `_ended()`，它只结束 `processing` 的项，失败过的项不恢复；ADR-084 第 4 条：“同样的内容已是当前版本”也恢复回执。修改：`_ended` 与 `_kept` 在资源的锁下核对当前版本出自这次捕获的文件、在它的地址（`SAME_CURRENT`），是就 `_recovered`；版本与修订号不变。用例改名 `test_a_merged_capture_failed_for_its_original_and_retried_after_a_later_one_wrote`，加“同一页面”的情形：回执 `completed`、项 `duplicate`，版本与修订号不变。
- **R1-05（中）换版本前后的两次图片刷新各排一个任务。** 核实：`_images()` 的版本由加锁以前的读决定；两次刷新分别读到换版本前后的版本，共享锁下都没找到图片任务，各用自己的版本建键，唯一约束都接受。修改：拿到共享锁以后再读一次资源（一条语句），用那时的当前版本核对缺图、建载荷与键。用例：两次刷新夹着一次 `activateContentVersion`，只排一个任务；刷新等资源的锁时换了版本，排的是换后的版本的任务。
- **R1-06（中）手动换回已有派生版本的基础版本，结构任务结束时又排一个。** 核实：`_skipped()` 只核对版本又是当前的；ADR-084 第 4 条的再排只给“没有东西出自它”的版本。修改：`_skipped()` 在资源的锁下核对版本没有派生版本（`DERIVED`：来源是它的内容、同一解析器、管线是它的加一步），有就不排。用例：结构任务读到版本不是当前、结束以前手动换回已有图片版本的基础版本，结构任务只有原来那一个。
- **R1-07（中）标题按最先受理的项的链接比较。** 核实：`made_by` 取受理最早的项，文章却可能由后受理、首个任务先跑的那一项建，标题是那一项的链接，页面标题比较不上，标题一直是链接。修改：取文章所有项的链接（`links`），标题是其中任何一个的写法时换成页面标题；用户改过的照留。用例：带跟踪参数的项先受理、停住，另一项建文章，页面标题换上；用户改过的标题照留。
- **R1-08（中）结构任务的用例把进了 `_ask` 当成模型收到了请求。** 核实：`asking()` 在调用真正的 `_ask()` 以前记下版本，没有模型时 `generate.step()` 返回 `Skipped`，断言照样通过。修改：用例配一个本机的私有模型（测试里的假端点，不出网），在接收端记下请求，按结构任务的提示词取出 `source_version_id`，并核对成功的 `ai_runs` 数与请求数相同；去掉模拟的 `ran(saver, s0, "succeeded")`。三个用例都改。

修复以前的用例输出：`reports/runtime/t005-r1/extract-review1-before-fix.out`（`tests/security/test_capture_extract.py`、`tests/unit/test_content_code.py`：16 个失败，146 个通过）。R1-01 至 R1-07 的用例各自失败在要核对的那一句上；另有 4 个原有的用例失败，因为它们核对的捕获时间已按 R1-03 写成到微秒。

用例本身前后错了两处，都在修复以前改正，并且确认改正以后的用例仍能抓到那条问题：

- R1-08 的假模型第一次登记成 `local`，`provider_configs.location` 只收 `remote`、`host`、`connector`，五个用例在准备时就出错（`extract-review1-before-fix-fixture-error.out`）。改成 `host`，地址是不连接的 `NOWHERE`，并在交给结构任务的配置里列出它（`outbound.host_listed`）。私有槽位一开始就指向它时，前面不带假模型跑的结构任务调用被拒、任务失败，与用例写的“没有模型”不符；所以改为到 `replying` 时才指向它。
- R1-03 的用例第一次在结构任务结束以前就刷新图片：图片任务把版本留给结构任务，什么都不写，修复前后都停在同一句。改为先跑结构任务、再跑图片任务。放回修复以前的代码，它失败在“原件仍是第二份文件”上（`extract-review1-r103-before-fix.out`）。

修复：`7decf48d`（手写的产品代码 +133 −56）。之前另有变异测试补的用例 `1b678878`、`eb50fe98`（见 `review-contract.md` 再复核 4）。存入片第 1 轮的修复合并进来是 `318e9d42`：`READ_STATUS` 的冲突取本片的写法（按项自己的文件找，本片早已有了，另外还有 R5-06 的那一步）；本片的用例改从 `test_capture` 引入 `Held`、`settled`。

检查：修复以后跑 `tests/unit` 与 `test_capture_extract.py`、`test_content_sandbox.py`、`test_extract_job.py`、`test_versions_api.py`、`test_images_job.py`、`test_images_retry.py`、`test_refresh_api.py`、`test_structure_job.py`、`test_capture.py`、`test_save_files.py`、`test_ingestions_api.py`、`test_cancel_retry_api.py`（`extract-review1-after-fix.out`）：2051 个通过，1 个失败，就是上面 R1-03 那个写错的用例；改正以后 `test_capture_extract.py` 与 `test_content_code.py` 162 个通过（`extract-review1-after-fix-2.out`）。合并以后 `test_capture_extract.py`、`test_capture.py`、`tests/unit/test_links.py` 309 个通过。ruff、格式、mypy 都通过。整片的检查见文末“审完以后的检查”。

变异测试：这一轮没有单独跑（第 1 轮新加的变异体写进了之后的脚本）；都在最后的整批里，在最后的提交上跑，见文末“整批变异测试”。

第 1 轮：高、中级 8 条，0 条误报（R1-02 先判误报、后改判，记在上面），修复带进来的新问题 0 条。

## 第 2 轮

审核 `0999122c...318e9d42`（xhigh，gpt-6.2-astra）。`reports/runtime/t005-review/extract-r2-review.json`（SHA-256 `92ae26444aee1639c1c6405503c4f5c9b5bd32cf65c507158057515e3c7082a0`）：要修改，2 高 7 中 0 低，一条跟进。核实：8 条成立，1 条误报（R2-01）。

- **R2-01（高）同样文件的旧版本让没写的捕获挡住后来的任务。误报。** 审核的情形：同一地址先后受理 A、B、C，A 与 C 的文件相同、B 的不同；C 先建文章，抽取期间文章被编辑，C 成功却没写；A 随后合并、写下自己的文件的版本；B 的 `superseded` 把 A 写的版本当成 C 读过，B 不写，正文与原件停在 A。核实：同样的文件就是同一个 artifact，捕获时间是它收到的时间，同样的地址读出的就是同一份内容（第 1 轮 R1-03 定下的内容身份）；A 写下的版本就是 C 的那一页。受理在最后的是 C，正文停在 C 的那一页正是 ADR-084 第 4 条要的结果（后受理的为准），B 本来就该让给它。ADR-084 第 4 条写的是“看资源有没有用它的文件、按它的地址做出的版本”，没说要它自己写；把这一点写明（“不论是哪一次写下的”），代码不改。
- **R2-02（高）代码块读进了清洗要丢掉的 `iframe` 等的后备文字。** 核实：`_strings`、`_shown` 只跳过 `SILENT` 与 `CONTROLS`；清洗丢掉的还有 `noscript`、`iframe`、`frame`、`frameset`、`object`、`embed`、`applet`、`video`、`audio`、`canvas`、`svg`、`nav`、`dialog`。代码先定下来、再整段换掉原来的元素，清洗再也看不到它们，文字进了冻结的代码块。修改：`content/code.py` 的 `UNREAD` 是页面不当文字显示的元素（`SILENT`、控件，加上框架、对象与媒体的后备、`noscript`、`svg`、对话框），读代码与挑行都用它；`extract.DROPPED` 是它加上 `nav`。审核建议两处共用清洗的整份名单，但 `nav` 是页面显示的文字，ADR-068 的用例 `test_cleaning_never_reaches_into_code` 写明 `<pre>` 里的 `nav` 照留为代码（清洗不伸进代码）；第一次照建议把 `nav` 也放进 `UNREAD`，回归里这个用例失败，按 ADR-068 改回（文档之间的矛盾：审核的建议与 ADR-068，按 ADR-068 与 ADR-084 第 6 条“页面不显示的不进代码”的本意处理，ADR-084 写明）。用例：这 10 种元素各在整段读、按类名分行、按 `li` 分行的代码里，读出的只有前后两行代码（30 个）。
- **R2-03（中）换回旧版本与再捕获同一文件互等成环。** 核实：`activateContentVersion` 先锁文章的行，再写 `source_artifact_id`（外键检查对文件的行取 `KEY SHARE`）；再捕获的首个任务先 `FOR UPDATE` 锁文件、再等文章的行。修改在存入片（第 2 轮 R2-01：文件的行改用 `FOR NO KEY UPDATE`），合并进本片是 `2979d856`。用例：换回 A 的版本停在锁住文章以后，A 再捕获的首个任务等文章的行，放开以后换回成功，首个任务在第一次尝试成功（修复以前首个任务死锁，`retry_wait`）。
- **R2-04（中）同一微秒收到的两份字节仍共用派生版本。** 核实：`artifacts.created_at` 是事务的开始时间，没有唯一约束；两个上传事务在同一微秒开始、地址相同、清洗相同的两份字节内容身份相同，`NEWEST` 沿哈希找到的派生版本可能出自另一份。要分开得改内容的身份（AST 合同）或版本的唯一键，代价大于这个几率的后果（正文相同，只是下载的原件可能是另一份）；写进 ADR-084 第 4 条的代价，代码不改。
- **R2-05（中）原地重试的结构任务与在它之后排下的都问模型。** 核实：`again()` 只在排的时候看整条链；S1 排下以后管理员重试 S0，S0 先运行、得到不改正文的回答，S1 运行时 `_spent()` 只数自己的调用，又问一次。修改：结构任务读到版本是当前的以后、问以前，看这个版本的结构任务（`chain`）有没有别的问过（`_answered`），有就直接结束。两个同时运行、都还没问的仍可能各问一次，协调要放进出站的登记，写进 ADR-084 第 4 条的代价。用例：S0 失败、调用都失败，再捕获排下 S1，管理员重试 S0，两个都排着，模型回答不改正文：模型只收到一次请求，两个任务都成功。
- **R2-06（中）后排的图片任务先结束时，刷新漏看还在运行的早先那个。** 核实：`_images()` 只看最新的图片任务。修改：另看这份资源有没有别的没结束的图片任务（`IMAGES_UNDER_WAY`），有就 409；最新的那个仍用来排先后与算键。这次刷新的键对应的那个任务不算：第一次没有排除它，回归里 ADR-071 的 `test_two_retries_at_once_queue_one`（两次刷新同时等同一个最新的任务，都 202、接上同一个任务）后一个变成 409，改为排除这个键。用例：刷新排下的 I1 被 worker 拿走（运行中），结构任务的结束在它之后排下 I2，I2 先结束，仍缺图：刷新 409，任务数不变。
- **R2-07（中）刷新等过锁以后，资源没了或没有缺图时不核对会话。** 核实：第 1 轮 R1-05 加的再读在 `still_signed_in` 以前就回 404、409，是 R1-05 的修复带进来的。修改：这两种情形先核对会话再回答。用例：刷新等资源的锁期间会话被撤销、资源被删，401，没有排任务。
- **R2-08（中）公式里图片的 `srcset` 照样进了 MathML。** 核实：`mathml()` 按名字的黑名单删属性，`mtext`、`annotation-xml` 里的 HTML 图片带的 `srcset`、`lowsrc`、`data-src`，链接的 `ping`、`xml:base` 都留着。修改：改成白名单 `MATH_KEPT`（MathML Core 与 MathML 3 的呈现、注释属性），别的属性不论名字都去掉。用例：块与段落里的公式各一次，MathML 里没有任何地址，`mathvariant`、`encoding` 照留。
- **R2-09（中）再捕获派生版本的用例伪造了结构与图片任务的结果。** 核实：`derived()` 照抄 AST、按步骤名拼内容哈希，`structured()` 直接把任务改成成功，结构任务与图片任务真的做出的版本没有经过这些用例。修改用例：结构任务真的问模型（本机的假模型，回一个把段落改成标题的操作），图片任务真的从本机的站点取图；别的内容成为当前版本以后再捕获同样的字节：图片任务的版本重新成为当前版本，它的内容哈希就是它的正文的，下载的原件是这一页的字节，不写版本、两种任务都不排。这条用例在修复以前就通过（产品代码没有错，缺的是用例）。

跟进一条：T005 的步骤列了“用扩展收藏”的提示，ADR-084 已交给 T028，T028 验收它与原来失败的回执怎么接上。

修复以前的用例输出：`reports/runtime/t005-r1/extract-review2-before-fix.out`（新用例：37 个失败，3 个通过）。R2-02 当时的 33 个（含 `nav` 的 3 个，后来按 ADR-068 去掉）里 31 个失败在读出的代码上（`iframe` 按类名、按 `li` 分行的两个，因为 `html.parser` 把 `iframe` 里的内容当文字，修复以前就通过）；R2-08 两个失败在 MathML 里的地址上；R2-03 失败在首个任务的状态（`retry_wait`）上，R2-05 在模型收到两次请求上，R2-06 在刷新回 202 上，R2-07 在刷新回 409 上；R2-09 通过。

修复：`96903d6e`（手写的产品代码 +70 −36），存入片的修复合并进来是 `2979d856`；ADR-084 的补充在合同片 `cdee5202`，合并下来是存入片 `76d47e90`、本片 `5e315bb3`。

检查：修复以后跑 `tests/unit` 与 `test_capture_extract.py`、`test_content_sandbox.py`、`test_extract_job.py`、`test_versions_api.py`、`test_images_job.py`、`test_images_retry.py`、`test_refresh_api.py`、`test_structure_job.py`、`test_capture.py`、`test_save_files.py`、`test_ingestions_api.py`、`test_ingestion_preview.py`、`test_cancel_retry_api.py`（`reports/runtime/t005-r1/extract-review2-after-fix.out`）：2122 个通过，2 个失败，都是第一次的修复与已有的规则冲突（见上面 R2-02 的 `nav`、R2-06 的同一个键），改正以后跑 `tests/unit`、`test_images_retry.py`、`test_refresh_api.py`、`test_images_job.py`、`test_capture_extract.py`、`test_content_sandbox.py`、`test_extract_job.py`（`extract-review2-after-fix-2.out`）：1822 个通过（含为变异测试补的 `test_a_structure_job_whose_own_earlier_call_got_no_reply_read_asks_again`）。ruff、格式、mypy 都通过；合同片的 docs、reference、design、manifest 四档通过，`gen_docs.py --check` 一致。整片的检查见文末“审完以后的检查”。

变异测试：这一轮的脚本（`mutants-t005-extract-r2.py`）写好了没有跑，之后几轮只跑新加的与改了目标的；这一轮的变异体都在最后的整批里，在最后的提交上跑，见文末“整批变异测试”。

第 2 轮：高、中级 9 条，1 条误报（R2-01）；修复带进来的新问题：产品代码 1 条（R2-07，R1-05 的修复带进来的），第 1 轮的用例 0 条（R2-09 是原有用例的保真）。从第 1 轮的 8 条变成 9 条，没有下降（成立的是 8 条）。

## 第 3 轮

审核 `76d47e90...5e315bb3`（xhigh，gpt-6.2-astra）。`reports/runtime/t005-review/extract-r3-review.json`（SHA-256 `19ae414bf078199203303cdd8935685168b37e6fe5c4fa66277e947c9aa3b4d3`）：要修改，1 高 4 中 0 低，一条跟进。5 条都核实成立，跟进也一并改了。

- **R3-03（高）合并进来的捕获写进了已进回收站的文章。** 核实：ADR-084 第 4 条写明合并进来的捕获抽取以前在锁下再核对“资源仍是文章、没有删除”，`RESOURCE` 却没有读 `deleted_at`、`library_state`，`wanted()` 对合并的只看 `superseded`。合并以后、写回以前文章进了回收站，任务照样换原件与当前版本、迁移批注、排结构任务。修改：`RESOURCE` 读出 `deleted`（`deleted_at` 不为空或 `library_state` 是 `deleted`），`wanted()` 对合并的要求没有删除；读页面以前与锁下再读都经过它。抓到的网页、新建文章自己的捕获照 ADR-058 在回收站里也照常抽取，不变。用例：文章在任务运行以前、或读页面期间（`sandbox.run` 之后）进回收站：资源、版本与各种任务的数目都不变，项是 `duplicate`。
- **R3-01（中）刷新、再上传与抽取写回三方成环。** 核实：`uploadAsset` 的 `_staged` 先取会话的行（`still_signed_in`，`FOR NO KEY UPDATE`），`storage._put` 再 `FOR UPDATE` 锁同样字节的文件行；抽取写回先 `FOR SHARE` 锁文件（`converting.held`）、再等文章的行；刷新先 `FOR SHARE` 锁文章、再取会话的行。同一个会话里三者同时：上传等写回持有的文件，刷新等上传持有的会话，写回等刷新持有的文章，成环。别的请求都是最后取会话的行，`_staged` 是唯一先取的（T033 起就这样，T005 的抽取写回让它成环）。修改：`storage.lock_same` 先锁同样字节已有的文件行，再 `still_signed_in`，核对过会话才写或修补对象；`_put` 与它共用同一条语句（`SAME`）。用例：文章先捕获过（缺图），另一页合并进来，它的写回停在锁住文件以后；同一会话再上传这一页（等文件），再刷新文章：修复以前上传被数据库当作死锁中止（503）；修复以后刷新 202、上传得到同一个文件，抽取任务第一次尝试就成功。
- **R3-02（中）再捕获选回了缺图的结构版本。** 核实：`NEWEST` 按 `created_at` 选最新的派生版本，`created_at` 是事务开始的时间；图片任务的写回事务先开始、等文章的锁期间结构任务提交了版本，图片任务读到并用的是结构任务的版本，做出的版本反而更早。再捕获同样的字节时选中结构任务的版本（缺图）。修改：先选没有再由它派生出版本的（派生链的末端），其中再按时间；当前版本在不在这条链上仍看整条链。用例：刷新排下图片任务，它的写回在开始以后停住，结构任务真的问模型、提交版本，再放开：图片任务的版本出自结构任务的版本、`created_at` 更早；别的内容成为当前版本以后再捕获同样的字节，当前版本是图片任务的。
- **R3-04（中）MathML 白名单漏了 `maction` 的 `actiontype`、`selection` 与 `mtable` 的 `columnwidth`。** 核实：白名单只列了常用的呈现属性，`selection` 决定显示哪一个候选式子，丢了就显示错的式子。修改：按 MathML 3 的属性索引补齐全部呈现属性（初等数学、换行、已弃用的字体与颜色属性等），加上 MathML 4 的 `intent`、`arg`；带地址的（`href`、`src`、`altimg`、`definitionURL`、`macros`）与指向别的元素的（`id`、`xref`、`indenttarget`）仍去掉。审核建议对 `selection` 这类有值域的属性校验取值；别的保留的属性都不校验取值（值是文字，不运行、不取地址），这里也不校验。用例：`maction` 的 `actiontype="toggle" selection="2"` 与 `mtable` 的 `columnwidth="2em auto"` 照留。
- **R3-05（中）`noembed`、`noframes` 的文字进了代码与正文。** 核实：`UNREAD` 有 `embed`、`frame`，没有专门写后备文字的 `noembed`、`noframes`。修改：两个都加进 `UNREAD`（`DROPPED` 随之）。用例：代码块整段读、按类名分行、按 `li` 分行，正文里各丢掉一次并记下规则 `tag:noembed`、`tag:noframes`。

跟进：类名是 `katex-display` 的元素本身要丢掉（比如按钮）时，`formulas()` 先把它换成公式，按钮里的公式进了正文。修改：`formulas()` 跳过 `_why_dropped` 不为空的这种元素；用例：类名是 `katex-display` 的按钮连同公式丢掉。

修复以前的用例输出：`reports/runtime/t005-r1/extract-review3-before-fix.out`（集成用例 4 个都失败：R3-01 上传 503，R3-02 当前版本不是图片任务的，R3-03 两种时机都多了一个结构任务）；单元用例在修复以前 6 个失败（R3-05 整段读的两个与正文里的两个，R3-04 一个，跟进一个；按行读的四个在修复以前就通过）。

修复：`aa6b76bd`（手写的产品代码 +71 −33）。ADR-084 的补充在合同片 `93cf107e`（与存入片第 4 轮的一起），合并下来是存入片 `7dde7800`、本片 `3adf507b`。

检查：修复以后跑 `tests/security/test_capture_extract.py` 与抽取有关的各套用例（上传、刷新、图片、结构、抽取、抓取、版本、转换、预览、批注、正文、沙箱、文件）与 `tests/unit`（`reports/runtime/t005-r1/extract-review3-after-fix.out`）：2373 个通过。存入片第 4 轮的修复合并下来以后（`3adf507b`），再跑 `tests/security/test_capture.py`、`test_ingestion_preview.py`、`test_ingestions_api.py`（`reports/runtime/t005-r1/extract-merged-save-r4.out`）：172 个通过。ruff、格式、mypy 都通过。这一轮的变异测试只跑新加的 13 个（`reports/runtime/t005-mutants/t005-extract-r3-new-mutants-3adf507b.log`）：13 个都杀死。

第 3 轮：高、中级 5 条，0 条误报；修复带进来的新问题：0 条（R3-02 来自合同里“派生的总在它的来源之后”这句假设，ADR-084 第 4 条已改；R3-01 是 T033 起的锁序与本片的写回相遇）。从第 2 轮的 9 条降到 5 条。

## 第 4 轮

审核 `7dde7800...3adf507b`（xhigh，gpt-6.2-astra）。`reports/runtime/t005-review/extract-r4-review.json`（SHA-256 `44fed36f0b56c1f83e260efc3a2d3b4059b09a97afa0d46a56e57a4993b6b413`）：要修改，2 高 2 中 0 低，两条跟进。4 条都核实成立。

- **R4-01（高）MathML 白名单放过了嵌在公式里的 HTML 的背景图地址。** 核实：`mathml()` 对公式里的每个元素都用同一份 `MATH_KEPT`；第 3 轮 R3-04 补进来的 `background` 在 MathML 上是呈现属性（颜色），在 HTML 的 `table`、`td` 上是背景图的地址。`annotation-xml` 里的 HTML 表格能把外部地址原样存进正文版本的 `mathml`，违反 ADR-084 第 6 条。这是 R3-04 的修复带进来的。修改：白名单只对 MathML 的元素用（`MATH_ELEMENTS`，MathML 3 与 4 的全部元素名）；嵌在公式里的 HTML 元素什么属性都不留。ADR-084 第 6 条写明。用例：块级与段落里的公式，`mstyle` 的 `background` 照留，`annotation-xml` 里 HTML 表格与单元格的 `background` 去掉。
- **R4-02（高）KaTeX 的外层元素把控件里的公式挪进了正文。** 核实：`formulas()` 只看 `katex-display` 外层元素自己要不要丢，再用 `wrapper.find("math")` 取任意深度的第一个公式；这个公式在外层里的按钮中时，先被挪出按钮、换掉外层，按钮本该丢掉的公式成了正文，后面真正显示的公式反而随外层一起被换掉。是第 3 轮跟进的修复修得不全。修改：取公式时跳过从它到外层之间有要丢掉的元素的（`_dropped_within`），取不到就不换。ADR-084 第 6 条写明。用例：外层里先是按钮里的公式、后是显示的公式，正文只有后者。
- **R4-03（中）同一会话再上传旧原件与把版本换回去，可能死锁。** 核实：第 3 轮 R3-01 的修复让上传先 `FOR UPDATE` 锁住同样字节的文件 A，再取会话的行；同一会话里并发的 `activateContentVersion` 先取会话的行，再把当前原件从 B 改回 A，`database/001_initial.sql` 的外键要在 A 上取 `KEY SHARE`，与 `FOR UPDATE` 冲突，成环。这是 R3-01 的修复带进来的。修改：`SAME` 改用 `FOR NO KEY UPDATE`：上传只改文件的状态、类型或名字，不改主键，这个锁照样让同一文件的写排队，而不挡外键的 `KEY SHARE`。ADR-084 第 4 条写明。用例：同一会话里 `activateContentVersion` 停在取过会话的行以后，同时再上传 A；两个都成功，上传得到同一个文件，原件是 A，当前版本是换回的那个。
- **R4-04（中）回收站的用例查不出读页面以前的删除检查被去掉。** 核实：第 3 轮 R3-03 的用例只看最后的数据库与回执；任务对已删除的文章照样读页面、只在写回时跳过，也能通过；用例同时设 `deleted_at` 与 `library_state`，漏看任何一个也不会失败。修改：用例按两个删除标志分别构造（只设 `deleted_at`、只设 `library_state = 'deleted'`），任务开始以前已删除的记下 `storage.read` 的调用、断言没有读页面；读页面期间删除的照旧核对锁下的再查。ADR-084 的验收写明。

跟进两条：一是图片任务写回用同一条 JOIN 语句锁资源、读当前版本，R3-02 的用例停在这条语句以前，没有覆盖语句的快照建立以后才换版本的情形；二是 `extract.py` 读元数据（标题、`base`、作者）在 `drop()` 以前搜整棵树，`template` 等要丢的子树里的 `title`、`base`、`meta` 可能被当成页面的。两条都是本片以前的切片里的代码（图片任务是 T006 第 9 片 `305efef5`，读元数据是 T007 第 3 片 `109d3023` 与 T039 第 2a 片 `f6a27aa9`），不是本片带进来的，记入遗留，不在本片改。

修复以前的用例输出：`reports/runtime/t005-r1/extract-review4-before-fix.out`（4 个失败：R4-03 上传 503，R4-01 块级与段落两个，R4-02 一个；R4-04 改过的用例在修复以前就通过，产品代码本来两处都查，缺的是用例的核对）。

修复：`c15265a9`（手写的产品代码 +30 −6）。ADR-084 的补充在合同片 `31343175`（与存入片第 5 轮的一起），合并下来是存入片 `9bd76287`、本片 `bd411b5c`。

检查：修复以后跑 `tests/security/test_capture_extract.py` 与抽取有关的各套用例与 `tests/unit`（`reports/runtime/t005-r1/extract-review4-after-fix.out`）：2420 个通过。ruff、格式、mypy 都通过。存入片第 5 轮的修复合并下来以后（`bd411b5c`），再跑 `tests/security/test_capture.py`、`test_ingestion_preview.py`、`test_ingestions_api.py`（`reports/runtime/t005-r1/extract-merged-save-r5.out`）：179 个通过。这一轮的变异测试只跑新加的与改了目标的 8 个（`reports/runtime/t005-mutants/t005-extract-r4-new-mutants-bd411b5c.log`），其中一个是 R4-04 所说的“读页面以前不查删除”：8 个都杀死。

第 4 轮：高、中级 4 条，0 条误报；修复带进来的新问题：第 3 轮修复带进来 2 条（R4-01、R4-03），修得不全 1 条（R4-02），第 3 轮的用例 1 条（R4-04）。从第 3 轮的 5 条降到 4 条。

## 第 5 轮

审核 `9bd76287...bd411b5c`（xhigh，gpt-6.2-astra）。`reports/runtime/t005-review/extract-r5-review.json`（SHA-256 `5da761701f32a23492fa78fd056db1beded076854bca5553fcf8bddce07dc1d3`）：要修改，1 高 3 中 0 低，一条跟进。4 条都核实成立。

- **R5-01（高）表单的 `output` 显示的值进了正文与代码。** 核实：`output` 是表单的控件（HTML 的 listed 元素），显示按输入算出的值（比如金额），值就是它的文字；`CONTROLS` 漏了它，正文的 `DROPPED` 与代码的 `_strings` 都按这份集合。ADR-084 第 6 条要表单控件的值不进版本。不是前几轮修复带进来的，是 R1-02 起的控件清单漏了一个。修改：`output` 加进 `CONTROLS`。ADR-084 第 6 条写明。用例：代码块里的 `output` 的文字不进代码；段落里的 `output` 丢掉、记下 `tag:output`，前后的文字照留。
- **R5-02（中）同一会话三次首次上传同样的字节，仍可能互等。** 核实：`lock_same` 只锁得到已提交的行。第一次上传新的字节还没提交时，第二次锁不到行、等会话的行；第一次提交以后第二次取到会话，第三次这时锁住了新提交的文件行、等第二次持有的会话；第二次在 `_put` 里再锁文件行，等第三次。R3-01 的修复（先锁文件、后会话）没有覆盖行还不存在的时候。修改：同样字节的上传在锁任何行以前先取事务级的咨询锁（按工作区与内容哈希，两个 int4 键，键空间与 `ai_probe` 的不同），一次一个。ADR-084 第 4 条写明。用例：同一会话三次上传同样的新字节，第一次写下行以后停住、第二次等它；放开以后第二次取到会话停住、第三次等它；放开：三次都是 201、同一个文件（修复以前一次 503）。
- **R5-03（中）HTML 里与 MathML 同名的元素仍按 MathML 留属性。** 核实：R4-01 的修复按元素名判断，`annotation-xml encoding="text/html"` 里、`mtext` 里名为 `mstyle` 的元素，浏览器按 HTML 解析，`background` 是图片地址，却按白名单留下了。是 R4-01 修得不全。修改：遍历公式时按浏览器的解析带上下文（`_math_elements`）：记号元素（`mi`、`mn`、`mo`、`ms`、`mtext`）里除 `mglyph`、`malignmark` 以外的、编码是 HTML 的 `annotation-xml` 里的（编码不分大小写）、不是 MathML 的元素里的，都不是 MathML 的元素，一个属性都不留。ADR-084 第 6 条写明。用例：同一个公式里，主体的 `mstyle` 留 `background`，`mtext` 里的、HTML 注释里的、HTML 表格单元格里的 `mstyle` 一个属性都不留。
- **R5-04（中）白名单漏了 `mglyph` 的 `alt` 与 `annotation` 的 `cd`、`name`。** 核实：ADR-084 第 6 条要留 MathML 3 的全部呈现属性与注释属性；`alt` 是 `mglyph` 的替代文字（图片地址去掉以后它是仅有的说明），`cd`、`name` 是注释的内容词典与符号名，都是文字、不取地址。是 R3-04 补齐时漏的。对照 MathML 3 的属性索引，其余没留的都是地址（`href`、`src`、`altimg`、`definitionURL`、`cdgroup`）、指向别的元素的（`id`、`xref`、`indenttarget`）、`altimg` 的尺寸（随 `altimg` 去掉）或内容 MathML 的属性（`base`、`closure`、`scope`、`type`、`other`，内容 MathML 的元素不在 `MATH_ELEMENTS` 里）。修改：加上 `alt`、`cd`、`name`。ADR-084 第 6 条写明。用例：`mglyph` 留 `alt`、`width`，去掉 `src`；`annotation` 留 `cd`、`name`、`encoding`，去掉 `src`。

跟进一条：保留第 4 轮的两条（图片任务写回语句快照以后换版本的用例；元数据在 `drop()` 以前搜整棵树），同第 4 轮，记入遗留。

修复以前的用例输出：`reports/runtime/t005-r1/extract-review5-before-fix.out`（6 个失败：R5-01 代码与正文两个，R5-03 块级与段落两个，R5-04 一个，R5-02 的上传 503）。

修复：`8238f239`（手写的产品代码 +49 −17）。ADR-084 的补充在合同片 `af4e41a8`（与存入片第 6 轮的一起），合并下来是存入片 `747f7e7f`、本片 `cd461a93`。

检查：修复以后跑 `tests/security/test_capture_extract.py` 与抽取有关的各套用例与 `tests/unit`（`reports/runtime/t005-r1/extract-review5-after-fix.out`）：2431 个通过。ruff、格式、mypy 都通过。这一轮的变异测试只跑新加的与改了目标的 12 个（`reports/runtime/t005-mutants/t005-extract-r5-new-mutants-cd461a93.log`，脚本 `mutants-t005-extract-r5.py`）：12 个都杀死。

第 5 轮：高、中级 4 条，0 条误报；修复带进来的新问题：第 4 轮修复修得不全 1 条（R5-03），第 3 轮修复留下的 1 条（R5-02），第 3 轮补齐时漏的 1 条（R5-04），控件清单原来漏的 1 条（R5-01）。与第 4 轮的 4 条相同，没有下降（第 3、4 轮下降以后的第一次）。

## 第 6 轮

审核 `747f7e7f...cd461a93`（xhigh，gpt-6.2-astra）。`reports/runtime/t005-review/extract-r6-review.json`（SHA-256 `f55ba8b41b0810b1ed3ce23da8113458ae724bccbdd25cb610a0494aec8872ba`）：要修改，1 高 2 中 0 低，没有跟进。3 条都核实成立。

- **R6-01（高）合并进回收站里的文章、没读页面的捕获，让先受理的捕获丢掉页面。** 核实：R3-03 让文章已删除时合并的捕获跳过，任务以成功结束、什么都不写；`superseded` 看后受理、成功结束的合并任务，R1-02 用“资源有它的文件、按它的地址做出的版本”判断成功结束的任务读没读过页面。同样的字节先前有过版本时，跳过的任务被当成读过，先受理、首个任务延后的捕获 C 文章回到书库以后照样被它压下，C 的页面不写，违反 ADR-084 第 4 条“先受理的不被后受理而没读的压下”。是第 3 轮 R3-03 的跳过加上 R1-02 的推断一起带进来的。jobs 表没有每个任务结果的列，不改合同。修改：文章在回收站里、没读页面的合并捕获以 `resource_deleted` 失败到底（读页面以前看到，`worker.Fail`；读页面期间删除、锁下再查看到，`jobs.Refused`），`superseded` 与 `earlier` 只看成功结束的，不再算它；`_failed` 对它照旧把项结束为 `duplicate`（`pipeline.end_fetch`），不走 `fail_file`。ADR-084 第 4 条写明。用例：A、B 两页先后捕获（B 当前），C 受理、首个任务延后，A 的字节再捕获、合并进来，抽取以前文章进回收站：它的任务 `resource_deleted` 失败、项 `duplicate`；文章放回书库，C 的任务运行，C 的版本当前、原件是 C 的文件。R3-03 的用例（读页面以前与读页面期间删除，两个删除标志分别构造）加上任务以 `resource_deleted` 失败的断言。
- **R6-02（中）HTML 里再写的 `<math>` 不留 MathML 的属性。** 核实：R5-03 的 `_math_elements` 一旦进入 HTML（记号元素里、编码是 HTML 的 `annotation-xml` 里），整棵子树都不再是 MathML；浏览器在 HTML 里遇到 `<math>` 又按 MathML 解析，里面的 `mathvariant` 等呈现属性被去掉，公式显示变了，违反 ADR-084 第 6 条“留 MathML 3 的呈现属性”。是 R5-03 修得不全。修改：子元素是 `math` 的重新算作 MathML，其余照旧要父元素是 MathML。ADR-084 第 6 条写明。用例：`mtext` 里的 `span` 里的 `<math>`、HTML 注释里的 `div` 里的 `<math>`，其中的 `mi` 照留 `mathvariant`，外面的 HTML 不留属性。
- **R6-03（中）前面的结构任务的行被清掉以后，后面的找不到。** 核实：`chain()` 从第一个任务的键一个个找下去；第一个任务结束、过了保留期（docs/16）被清掉以后，排在它之后、还没运行的任务找不到：图片任务以为版本没有结构任务在路上、写下自己的版本，换回版本时又补排一个，与 C5-03 的用意相反。是收口复核 C5-03 的找法带进来的。修改：按键的开头（第一个的键，加上 `:after:` 的）一起找版本的全部结构任务，最后一个是后面没有任务排在它之后的（有空缺时取其中最新的），不按建立时间（排它的写回可能先开事务、等文章的锁，`created_at` 反而早）。ADR-084 第 4 条写明。用例：第一个结构任务结束、它的行被清掉，排在它之后的还在排队：图片任务不写，再换回版本也不再补排；另一支把排在后面的任务的 `created_at` 改早一小时，再换回版本时新的任务仍排在它之后。

修复以前的用例输出：`reports/runtime/t005-r1/extract-review6-before-fix.out`（7 个失败：R6-02 一个；R6-03 一个，图片任务写下了自己的版本；R6-01 一个，任务成功结束；R3-03 加了断言的四个，任务成功结束。补排结构任务的用例 5 支在修复以前都通过：原来一个个找下去，`created_at` 改早的那一支本来就对，它护的是修复以后的排序）。

修复：`7a6ff8e8`（手写的产品代码 +34 −18）。ADR-084 的补充在合同片 `86dacf96`（与存入片第 7 轮的一起），合并下来是存入片 `2ff80a07`、本片 `12b2489f`。

检查：修复以后跑 `tests/security/test_capture_extract.py` 与抽取有关的各套用例与 `tests/unit`（`reports/runtime/t005-r1/extract-review6-after-fix.out`）：2438 个通过。ruff、格式、mypy 都通过。这一轮的变异测试跑新加的、改了目标的与修复动到的代码上的 30 个（R6、R5-03、R3-03、R4-04、R5-07、C5-03-02、C5-02；`reports/runtime/t005-mutants/t005-extract-r6-new-mutants-12b2489f.log`，脚本 `mutants-t005-extract-r6.py`）：30 个都杀死，其中“最后一个只按建立时间排”由 `created_at` 改早的那一支杀死。

第 6 轮：高、中级 3 条，0 条误报；修复带进来的新问题：第 3 轮的跳过加上第 1 轮的推断 1 条（R6-01），第 5 轮修复修得不全 1 条（R6-02），收口复核的找法 1 条（R6-03）。从第 5 轮的 4 条降到 3 条。

## 第 7 轮

审核 `2ff80a07...12b2489f`（xhigh，gpt-6.2-astra）。`reports/runtime/t005-review/extract-r7-review.json`（SHA-256 `a97b6f0b327215a23abb31b843a7f0253ca2750723a2ae6fb6c42914b373647d`）：要修改，1 高 2 中 0 低，一条跟进。3 条都核实成立。

- **R7-01（高）后受理的捕获的任务行被清理以后，迟到的先受理的捕获会盖掉它写下的版本。** 核实：`superseded` 与 `earlier` 只按 `jobs`（与存入、项）的行判断另一次捕获读没读过文章；docs/16 的 retention 定时任务清理过期的任务记录。先受理的 A 的首个任务没结束、迟了保留期以上（最短 7 天，`job_retention_days`）时，后受理、已写下当前版本的 B 的抽取任务行被清掉，A 合并以后照样写回，当前版本、原件换成 A 的，批注迁回旧内容。retention 还没有任务实现，这是对它的约束缺口；与 R6-03 同类（依赖会被清掉的行），是第 3 轮 R3-02 起 `superseded` 的设计留下的。只改代码要另存“读过”的记录（加列或表，要改合同），代价大于这个约束。修改：ADR-084 第 4 条写明，清理任务行的定时任务在工作区里还有没结束的捕获项（有文件，`queued` 或 `processing`）时，不清理这个工作区捕获的抽取任务与它们的存入、项（A 的项在首个任务合并以前还不知道属于哪篇文章，所以按工作区）；docs/16 的 retention 一行指向这里。没有用例：retention 还没有实现，实现它的任务照这条写用例。
- **R7-02（中）回收站里没读的捕获重试以后失败到底，回执仍是完成。** 核实：R6-01 让这种任务以 `resource_deleted` 失败、项 `duplicate`、存入完成；失败了的任务管理员可以重试（`admin_job_action` 的 `retry`）。文章放回书库以后重试，这次因原件被隔离等失败到底时，`_failed` 调 `pipeline.fail_file`，它的 `FAIL_FILE` 只改 `processing` 的项：任务失败、捕获的页面没写，回执仍是 `completed`/`duplicate`，没有 `ITEM_FAILED`。是第 6 轮 R6-01 的修复带进来的（原来任务成功结束，不能重试）。修改：合并的捕获失败到底时，`fail_file` 也改已是 `duplicate` 的项（`ended`：合并的捕获的项在抽取以前不是 `duplicate`，抽取以 `resource_deleted` 结束的才是；成功结束的任务不能重试），存入的状态随之。ADR-084 第 4 条写明。用例：文章进回收站、捕获以 `resource_deleted` 失败（项 `duplicate`、存入完成）；放回书库、原件隔离，管理员重试：任务 `original_unavailable` 失败到底，项 `failed`（`ITEM_FAILED`），存入 `failed`。
- **R7-03（中）段落里的公式的用例接受了公式被拆出段落。** 核实：R2-08 与 R4-01、R5-03 的用例在“段落”一支把单独的公式块与段落里的公式标记合在一起断言；两例公式里的 HTML 有 `img` 或 `table`（都在 `BLOCKS` 里），`blocks_of` 的 `node.find(_is_block)` 找进公式里，把没有 `display="block"` 的公式当成块，句子被拆成三块，用例仍从公式块取到 `mathml`、照样通过。ADR-057 要段落里的公式留在段落的标记里；浏览器里 `annotation-xml`、`mtext` 是作用域的边界，那里的 `<table>` 不关闭外面的 `<p>`。用例的空白是本片第 2、4 轮带进来的；拆段落的 `node.find(_is_block)` 是 T007 第 4 片（`9060137b`）的代码，改动只有一处，在本片一起改。修改：`blocks_of` 找块时不进公式里（`_holds_block`：公式里的 HTML 是公式的，公式本身不含页面的块；`display="block"` 的公式照旧是块）。用例：两例的“段落”一支断言只有一个段落、一个 `math` 标记、落在“设 ”与“ 为正”之间，从这个标记取 `mathml` 再核对。

跟进一条：ADR-084 第 4 条后半（图片任务写回）仍写着结构任务“按上面的键一个个找下去”，与 R6-03 以后的找法不一致。改为“按上面的键的开头一起找”。

修复以前的用例输出：`reports/runtime/t005-r1/extract-review7-before-fix.out`（3 个失败：R7-03 两例的“段落”一支，段落被拆成三块；R7-02 一个，任务 `original_unavailable` 失败到底而存入仍是 `completed`、项仍是 `duplicate`；两例的“块”一支通过）。

修复：`cd72ce56`（手写的产品代码 +36 −7）。ADR-084 的补充（R7-01 的约束、R7-02、跟进的措辞、验收）与 docs/16 的一行在合同片 `6551e972`，合并下来是存入片 `4d14d9f2`、本片 `c4620371`。

检查：修复以后跑抽取有关的各套用例与 `tests/unit`（`reports/runtime/t005-r1/extract-review7-after-fix.out`）：2439 个通过、1 个失败，是 R7-02 的用例：项改成了 `failed`，存入仍是 `completed`。`SETTLE` 只算还没结束的存入，`REOPEN_SAVE` 只重开 `partial`、`failed` 的。补上：项从 `duplicate` 改为失败时，先把已结束的存入（`completed`、`partial`）重开（`REOPEN_ENDED`），再算（与 R5-02 的恢复先重开、后算一样）。再跑用到 `fail_file` 的各套用例与 `tests/unit`（`reports/runtime/t005-r1/extract-review7-after-fix2.out`）：1820 个通过。ruff、格式、mypy 都通过。这一轮的变异测试跑新加的与改了目标的 10 个（R7-02 三个、R7-03 两个，R6-01 三个，改了目标的两个；`reports/runtime/t005-mutants/t005-extract-r7-new-mutants-c4620371.log`，脚本 `mutants-t005-extract-r7.py`）：10 个都杀死。

第 7 轮：高、中级 3 条，0 条误报；修复带进来的新问题：第 6 轮修复带进来 1 条（R7-02），本片第 2、4 轮的用例连同 T007 的拆段落 1 条（R7-03），第 3 轮 `superseded` 的设计对清理的依赖 1 条（R7-01）。与第 6 轮的 3 条相同，没有下降（第 6 轮下降以后的第一次）。

## 第 8 轮（上限）

审核 `4d14d9f2...c4620371`（xhigh，gpt-6.2-astra）。`reports/runtime/t005-review/extract-r8-review.json`（SHA-256 `ad7b86ad7bca2bc5d3ef90bb4ddc29747fbd3c81cabcb168b0a73c603a2e0091`）：要修改，0 高 2 中 0 低，一条跟进。2 条都核实成立。

- **R8-01（中）管理员重试先受理的捕获时，保留的条件放走了后受理的那次的记录。** 核实：R7-01 的约束只在工作区还有 `queued`、`processing` 的捕获项时不清理；先受理的 A 抽取失败（项 `failed`）、后受理的 B 写下当前版本以后，管理员重试 A，`admin_job_action` 只把任务改回排队，项仍是 `failed`，这时可以没有没结束的捕获项，B 的抽取任务过了保留期可以清掉，`superseded` 找不到它，A 的原件仍可读时重试把正文与原件换回 A。是第 7 轮 R7-01 的约束写窄了。
- **R8-02（中）还没抽取的服务器短页面也靠合并的捕获的任务行。** 核实：服务器存下很短的页面（登录页）还没抽取，合并进来的捕获抽取失败到底（项 `failed`、没撤销）；照 ADR-084，服务器的页面写的时候已有没撤销的合并捕获，不按网址保存（`MERGED_IN` 看 `jobs` 里这篇文章的合并任务）。这时还在进行的只有服务器链接的项（没有文件），R7-01 的条件不成立，合并的任务过了保留期被清掉，`MERGED_IN` 为假，文章被改成网站。同样是 R7-01 的约束写窄了，`MERGED_IN` 也是按会被清掉的行判断。

两条一起改：ADR-084 第 4 条的约束改为无条件：清理任务行的定时任务不清理捕获的抽取任务（载荷有 `artifact_id`）与它们的存入、项，留到资源被永久删除；`superseded`、`earlier`、`MERGED_IN` 都按这些行判断，迟到的、管理员重试的捕获，还没抽取的服务器页面，都可能在保留期以后用到。一次捕获一行抽取任务，留着的代价小。docs/16 的 retention 一行随之改。验收写明实现清理任务时要有的两个用例（过了保留期重试先受理的捕获，当前版本、原件与修订号仍是后受理的；短页面过了保留期再抽取，仍是文章、有正文）：清理任务还没有任务实现，用例随那个任务写。本片的代码不改。

跟进一条：`extract.py` 的 `_laid_out` 在单元格的全部后代里找 `table`，公式注释里的 HTML 表格也会让外层的数据表被当成排版表、丢掉单元格的结构，与 R7-03 同类。是 T007 第 4 片（`9060137b`）的代码，不是本片带进来的，记入遗留（与第 4 轮的两条跟进一样）。

修复：只改合同：`51e72416`（ADR-084、docs/16、docs/29），合并下来是存入片 `2ee2207d`、本片 `984c7f4a`。文档的 docs、reference、design、manifest 四档与 `gen_docs.py --check` 都通过。

第 8 轮：高、中级 2 条，0 条误报；修复带进来的新问题：第 7 轮 R7-01 的约束写窄了 2 条（R8-01、R8-02）。从第 7 轮的 3 条降到 2 条。第 8 轮是上限，停审；对第 8 轮的修复差异做一次收口复核。

## 收口复核（第 8 轮以后）

第 8 轮到了上限，停审，只对第 8 轮以后的修复差异（`c4620371..984c7f4a`：合同片 `51e72416` 合并下来，只改了 ADR-084、docs/16、docs/29 与 MANIFEST.json）做一次收口复核（xhigh，gpt-6.2-astra）。`reports/runtime/t005-review/extract-closing-review.json`（SHA-256 `37c1c71d0c383074c99bb6496d117acb7bf48b848b84d6606277727c33724b9a`）：要修改，0 高 2 中 0 低。2 条都核实成立。

- **C8-01（中）“载荷有 `artifact_id`”分不出客户端的捕获与服务器抓到的页面。** 核实：`fetching.py` 存下 WARC 以后同样调 `extracting.queue`，它总在载荷里写 `artifact_id`；照这个条件实现清理，普通网页的抽取任务与它们的存入、项也一直留到资源被永久删除，超出了要保留的范围。应写为：抽取任务的项有文件（`ingestion_items.asset_id` 不为空，新建与合并的捕获都是），保留任务、项与存入；验收加一条已结束、过了保留期的普通网页的抽取任务照样被清理。
- **C8-02（中）验收的两个用例在关键的行被误删时也可能通过。** 核实：第一例若先受理的捕获因原件被隔离而失败，重试时原件仍读不出，后一次的任务行被清掉也只会再失败一次，版本、原件与修订号照样不变；第二例若指定 `type_hint=article`，`as_link` 为假，写回根本不看 `MERGED_IN`。应写为：第一例两次捕获合并进同一篇文章、内容不同，重试以前让前一次的原件恢复可读，跑过清理再重试，断言重试的任务 `succeeded`、后一次的版本、原件与修订号不变；第二例用没指定类型、正文少于 500 字的普通链接。

收口复核没有通过：照停审规则记为 BLOCKED，不再延长复核（不再做再复核）。两条都只是 ADR-084 里给还没实现的清理任务写的约束与验收的措辞，本片的代码与用例不受影响。建议（人来定）：人合并合同片时把上面两处措辞一起改进去，或者合并以后另开一个小的跟进 PR（从第 1 轮审起）改这两处；实现清理任务的那个任务照改过的措辞写用例。

本片的代码审核结束：8 轮加一次收口复核，没有通过（BLOCKED）。各轮高、中级意见 8、9、5、4、4、3、3、2 条，共 38 条，1 条误报（第 2 轮 R2-01），成立 37 条；收口复核 2 条，都成立。

## 审完以后的检查

脚本 `reports/runtime/t005-r8/checks/checks.sh`（SHA-256 `0e32dee513d41e59f0adb7a58e29f8d0a342b5d64195cf26f5f1f71b7de05970`），原始输出在同目录，没有别的测试同时跑（合同片、存入片的结果见 `review-save.md`）：本片 `984c7f4a`，工作区干净（`summary-extract.txt`，SHA-256 `64077645d985d139a836fc2c7751065ef57e2c1033edac935572ab9853a2c970`）：
- manifest PASS；
- `tests/unit` 与 `tests/contract` 1705 个通过（`extract.unit-contract.out`，SHA-256 `f844c753720ae18eeded4a8908558f16db9f00e97b4a7c3b47705e281a714fed`）；
- `tests/security` 2668 个通过（`extract.security.out`，SHA-256 `77e3e1a35bade9eff00143c712ad22049326e8ad2420d89a5e15cffb1716b748`）；
- `tests/integration` 394 个通过（`extract.integration.out`，SHA-256 `61a596686c165a73c53e10b5a2adf31df4cc8ed5e597e2c105a4a98858436e26`）；
- 前端 `npm test --workspace frontend/apps/web` 0 个失败；
- ruff、ruff format、mypy 通过。

遗留（人来定或之后的任务做）：
- 收口复核的两条（C8-01、C8-02）：ADR-084 里给清理任务的约束与验收的措辞，见上。
- 第 4、5 轮的两条跟进（图片任务写回语句快照以后换版本的用例，T006 第 9 片；读元数据在 `drop()` 以前搜整棵树，T007 第 3 片、T039 第 2a 片）与第 8 轮的跟进（`_laid_out` 在公式里找表格，T007 第 4 片）：都是本片以前的切片里的代码。
- 清理任务行的定时任务（docs/16 的 retention）还没有任务实现；实现时照 ADR-084 第 4 条保留捕获的抽取任务与它们的存入、项，并写验收里的用例。
- 整批变异测试的 6 个用例空白（见文末）：补用例要再审，与收口复核的两条一起定。

## 整批变异测试

审完以后在本片最后的代码提交 `984c7f4a` 上跑整批（脚本 `reports/runtime/t005-mutants/mutants-t005-extract-r7.py`，SHA-256 `fa28bcca1d5b76bdcff69bcaac163ab77a86a9010e01727dce21039e2e2d8869`，164 个，各轮的变异体都在里面，含第 1、2 轮没单独跑的）。第一段跑了 42 个停下（`t005-extract-full-mutants-984c7f4a.stopped.log`，SHA-256 `e366f071117ade6bd039cc956c6dc6b19ccf33a0ed14d41b27419960e569a4c5`）：40 个杀死，2 个存活：
- “R3-02 另一篇文章的捕获也算取代”（`superseded` 不看 `resource_id`）：`superseded` 另要这篇文章有用那次捕获的文件、按它的地址做出的版本，另一篇文章的捕获只有在同样的字节与地址也写进过这篇时才满足；要杀死它得让同一地址先后有两篇文章（前一篇进回收站、捕获另建一篇、前一篇再放回），近于等价，待定。
- “C5-01 原件是任何文件时也算先受理的那次读过”（`earlier` 不看原件是不是那次的文件）：用户把当前版本换成原件不是那次捕获的文件的版本（比如服务器抓到的页面的版本）以后，迟到的、新建文章的那次捕获照样写，盖掉用户的选择；没有用例护住，是用例的空白。
其余 122 个分三段跑（脚本的参数 `@extract-chunk-00` 至 `02`，每段一份变异体名单，同在 `reports/runtime/t005-mutants/`），每段先跑一次未变异的代码（都通过）：
- 第 0 段（`extract-chunk-00`，41 个；日志 `t005-extract-full-mutants-984c7f4a-chunk0.log`，SHA-256 `f1a063f45c498e2ca7c0e552a797ffab512249021048da1224f1f76ea69361a8`）：40 个杀死，1 个存活：
  - “R5-06 它自己的任务、不是它最新的那个”（回执里抓取的网页的项找自己的抽取任务时，`AND j.type = :extract_type` 去掉）：等价。这一句只在项是 `processing`、没有自己的文件（`asset_id` 为空，即链接项）、资源已有原件、按原件的哈希找不到抽取任务时才查；链接项的任务只有抓取（`pipeline.py` 按 `fetch_key(item, input_url)` 排，每项一个，重试与 `refreshResource` 都是把同一行重新排队，不另建）与抽取（抓取写下原件以后才排），转换任务只给有文件的项。所以链接项“最新的任务”总是它最新的抽取任务，没有抽取任务时，变异以后取到的是抓取任务，与原来的回退（`fetching_now` 用 `convert_job or extract_job or fetch_job`）取到的是同一个任务、同一个结果。不加用例。
- 第 1 段（`extract-chunk-01`，41 个；日志 `t005-extract-full-mutants-984c7f4a-chunk1.log`，SHA-256 `fdae0a7c13d8992126fe9eb7fd787edc8d96f553e799f96415c8109f4c7c3b51`）：37 个杀死，4 个存活，都是用例的空白：
  - “R1-02 先受理的捕获不论写没写都算”“R1-02 先受理的捕获没结束也算”：这两个改的是 `earlier`（第 5 轮 C5-01 加的，照抄了 `superseded` 的条件），不是第 1 轮审的 `superseded`；第 1 轮为 `superseded` 写的用例护不住 `earlier`。连同第一段存活的“C5-01 原件是任何文件时也算”，`earlier` 的三个条件（那次的文件就是资源现在的原件、那次的任务成功、资源有按那个文件与地址做出的版本）都没有单独的用例：先受理的捕获失败了、或成功但什么也没写（文章其间被改过），迟到的、新建文章的那次捕获仍会当它读过、不写。
  - “R1-04 合并的捕获找到同样的内容已是当前版本，不恢复”（`same` 恒为假）：`same` 只在项此前已经永久失败、管理员重试的时候起作用（`_recovered`：项改成 `duplicate`、存入重新结算）；没有“失败的捕获项重试时，同样的内容已经是当前版本”的用例，项会一直是失败。
  - “R1-04 别的地址的页面也算同样的内容”（`SAME_CURRENT` 不看地址）：只在上一条的情形里起作用（同样的字节在两个地址被捕获、合并进同一篇文章），随上一条的用例一起补。
- 第 2 段（`extract-chunk-02`，40 个；日志 `t005-extract-full-mutants-984c7f4a-chunk2.log`，SHA-256 `d68c8de04f9c30d31b1116c95a18f874a936ebd0ef4c24cb5a074daff8d6aa80`）：39 个杀死，1 个存活：
  - “R2-08 公式里图片的 `srcset` 照留”（`srcset` 加进 `MATH_KEPT`）：用例的空白。第 4 轮 R4-01 以后，`MATH_KEPT` 只对 MathML 的元素用，嵌在公式里的 HTML 元素（第 2 轮用例里 `mtext`、`annotation-xml` 中的图片）什么属性都不留，R2-08 的用例因此不再经过白名单；MathML 元素自己带的 `srcset` 这类写地址的属性去不去掉，没有用例。

合计 164 个，156 个杀死，8 个存活：2 个等价或近于等价（“R5-06 它自己的任务”“R3-02 另一篇文章的捕获”），6 个是用例的空白（`earlier` 的三个条件、合并的捕获失败以后重试时 `same` 与 `SAME_CURRENT` 的地址、MathML 元素上写地址的属性）。补这些用例是审核以后对本片的改动，按 `merge-pr` 第 2 步要再审；本片的审核已经停在收口复核（BLOCKED），所以连同收口复核的两条一起交人定（见上面“遗留”）。
