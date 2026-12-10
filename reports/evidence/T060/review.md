# T060 审核记录：视频链接只存元数据（R060，D09）

本任务叠在 T039 的 `agent/T039-metadata` 上（审核范围是相对它的三点差异）。

审核合同：T060 的验收（`contracts/vectors/url_kind.json` 全部通过；视频链接存为 website、子类型 video，只有链接、标题、简介；没有任何下载视频或转写的代码路径）与步骤（复用 T001 的 `classify_url`；视频站点只取公开元数据；测试断言没有对视频文件地址的请求）；D09；docs/09 第 58、64 行；ADR-081 第 1 条（元数据任务）。

本任务只加测试（提交 `f330f88`），不改代码、合同，不加 ADR：
- 视频子类型由 T001 的 `classify_url` 判定（`url_kind.json` 的向量在 `tests/unit/test_links.py` 里一直跑着），存成 website、video；网站不抓取（ADR-050 第 1 条）；它的页面由 ADR-081 的元数据任务读一次，取标题、简介、语言；回应本身是视频的不读（`fetching.UNWANTED`，T006 与 ADR-081 的测试已覆盖）。
- `tests/security/test_video_links.py`（新，3 个用例）：YouTube 的 `watch`、`youtu.be`、哔哩哔哩的 `video` 三种视频页链接，经测试控制的本地站点（域名由测试的 DNS 表指到本机）：
  - 存入后是 website、video、`partial`，标题是链接；元数据任务以后 `ready`，标题、简介、语言是页面的；不存原件、不建版本；
  - 页面用 `og:video`、`og:video:url`、`<video src>`、`<source src>` 四处指向同一个视频文件，站点只收到页面那一个请求，从没有人要那个视频文件；取页计数一次；
  - 工作区的任务只有存入、意图与元数据三个，没有抓取、清洗、图片任务。
- `tests/unit/test_no_video_media.py`（新，3 个用例）：后端每个模块的源码里没有导入下载、剪辑、转写音视频的包（yt-dlp、youtube-dl、ffmpeg 的各种封装、PyAV、pydub、moviepy、whisper 一族、vosk、SpeechRecognition、pyannote、librosa、torchaudio 等），没有以字符串写出 ffmpeg、ffprobe、yt-dlp 等程序名；`uv.lock` 里没有这些包。检查本身先用一段写好的源码验过能找到它们。
- 手写约 115 行测试。

R060 的门禁写的是 G3；这条视频的实机测试与它依赖的本地站点、元数据任务的测试一样放在 `tests/security`（G6），扫描放在 `tests/unit`（G2）。`tests/integration` 是数据库与队列的测试，没有站点的夹具。

审核之前的检查：
- `uv run --frozen python -m pytest -q -W error tests/security/test_video_links.py tests/unit/test_no_video_media.py`：6 个通过；`ruff check`、`ruff format --check`、`mypy` 通过。

写测试时的发现：第一版断言工作区只有存入与元数据两个任务，实际还有存入排的意图任务（`queued`，这个账号没开 AI）。改为三个都列出来。

## 审核之前的变异测试

脚本 `reports/runtime/t039-mutants/mutants-t060.py`，在分离的检出里、`f330f88`、工作区干净，每个变异体只跑它的测试；扫描的变异体用检出自己的解释器直接跑 pytest（经 `uv run` 会先读改过的锁文件）。6 个变异体，全部被杀：
- 视频页不排元数据任务；视频存成书签；YouTube 不算视频站：实机测试失败。
- 后端模块里在一个函数中导入 `yt_dlp`（放在函数里，模块照常能加载，只有扫描看得到）；写出 `ffmpeg` 程序名；锁文件里加一个 `faster-whisper`：扫描失败。

脚本 SHA-256 `1fb46a818b227a34503473d49362338d312abd970ec104d6ada18095f8a5666f`，日志 `t060-mutants-f330f88.log`（SHA-256 `692d4de2208974a9c2b2aade6f2ca54cb0761c3786b69cf5d88ddfe8dbd04490`）。第一次跑时导入的变异体写在模块顶层，模块加载就失败（`ModuleNotFoundError`），是为了别的原因失败；改为放进函数里再跑，扫描本身失败。

审核：Codex 的用量最早 2026-12-09 23:41（PST）可以再用，T060 排在 T039 之后。

## 门禁

只改了 `tests/unit` 与 `tests/security`，在 `f330f88` 上跑 `scripts/run_gates.py`（`--gates G0,G2,G6`；分离的检出，工作区干净，机器上没有跑别的测试），2026-12-09 21:42–22:07 PST：G0 PASS；G2 PASS（1364，比 T039 多 3）；G6 PASS（2308，多 3）。G1、G3、G4 沿用 T039 在 `eb060e5` 上的结果（页面、集成、端到端的文件都没有改）。结果 `reports/runtime/20261210T054159-gates/gates.json`（SHA-256 `69316a58d75d4039d9f035d32e693b2f955098381319f1c4aee4e192ae039243`）；副本在 `reports/runtime/t060-gates-f330f88/`（不入库）。
