# T032 真实测试与发布门禁 — 证据

- 日期：2026-11-29；分支 `agent/t062-guardrails`（PR #7），实现提交 `9d9f186`
- 环境：Ubuntu 26.04 虚拟机，Python 3.12.14（uv），Node 24.22.3，PostgreSQL 17.12 + pgvector 0.8.7（容器 tv-pg17）

## 验收对照

| 验收条件 | 证据 |
|---|---|
| G0–G9 各登记了真实命令，由执行器判定（ADR-020 修订后的验收） | 每个门禁都是不经 shell 的参数列表（ADR-017；`validation/test_contracts.py::test_gate_commands_run_in_this_repository`）。G4、G5、G7、G8、G9 的测试入口按 ADR-020 由 T061、T029、T030、T021、T099 建立，在那之前执行器判它们为 NOT_RUN |
| 缺入口、没有用例、有跳过、未运行、未授权的真实模型门禁都判为未通过 | `scripts/run_gates.py` 的判定；`validation/test_guardrails.py` 的 15 个判定用例、真实 pytest 运行（通过、跳过、没有用例、缺目录、未授权的真实模型门禁、命令失败）、里程碑证据只在干净且全部通过时写入 |
| release 档在产品完成前保持 BLOCKED | `verify.py --profile release` → BLOCKED，退出码 2 |
| 门禁结果写入 reports/runtime/<run_id>/，含命令、退出码、提交号、用例数与跳过数 | `reports/runtime/<run_id>/gates.json`，另含工作区是否干净、环境、日志路径与 SHA-256 |
| 门禁脚本里没有无条件成功的分支，并有自检测试 | 判定函数的每条通过路径都要求退出码 0 与用例或结果状态；6 处故意改坏（允许跳过、允许零用例、允许 PARTIAL、忽略缺目录、脏工作区也写证据、接受任意提交的证据）都被测试抓到 |

## 在仓库上的真实运行（提交 `9d9f186`，工作区干净）

```
run_gates.py --milestone M0
G0   PASS     docs、reference、design 三档 verify.py 结果 PASS
G1   PASS     npm run check 退出码 0；npm test 6 个用例通过
G2   PASS     44 个用例通过
G3   PASS     db 档 PASS；集成 37 个用例通过
G6   PASS     26 个用例通过

run_gates.py --gates G4,G5,G7,G8,G9   退出码 1
G4 NOT_RUN 缺少 tests/e2e；G5 NOT_RUN 缺少 tests/evaluation；G7 NOT_RUN 缺少 tests/performance；
G8 NOT_RUN 缺少 tests/operations；G9 NOT_RUN 缺少 scripts/audit_release.py 与 reports/evidence/independent-audit.json
```

M0 的任务没有全部完成（T018 未做），所以这次没有写 `reports/evidence/milestone-M0.gates.json`。

原始结果在 `reports/runtime/`，不进版本库。SHA-256：

```
88f20c170158279292ed9a740150a7e178d3b17350291bd4189bb6f195435046  t032-m0-gates/gates.json
54634efcdaec26274b7d2597fdcba38ab1cfe0fbf4e09898782b0d6389177f9c  t032-rest-gates/gates.json
ff0307cec09feaf81151940cb2409afc3c394396fb64b8a37ddf139aa02a8241  t032-m0-gates/G0-1.log
5a5d0cba6db6d9a1e30e565cd3dbf386f1b494c14317bdd1024ac86125efb14f  t032-m0-gates/G0-2.log
ef78be03ad47931711d228f42884c5bf64c94c5327f8a24256067b133b3aa2c7  t032-m0-gates/G0-3.log
285a0b002a89748f5fd06c781e3e887e79517582f2a4f108a47a154bfee78a56  t032-m0-gates/G1-1.log
9afd7bb4ba651ccc2a09233cf5fd5cf0ece92d009aba00356c5c42759c861320  t032-m0-gates/G1-2.log
5beabd5fc602dcd45f2f83d5bc05e80290df035c691ce0928776a032a4d0196e  t032-m0-gates/G2-1.log
2c236d8d5cd71feb96cdfaa5d3f3dca0923c3a9f5280345089db553de0837957  t032-m0-gates/G3-1.log
e43e5e8390bb2c5100ca654fe81f70c04887a80365bb9afd368148ba4cd678ed  t032-m0-gates/G3-2.log
f9baa0fa562b4de3556bf8b6cc7f429c7d12b73da8191d190851792845ecf6f1  t032-m0-gates/G6-1.log
```

## 偏航自检

1. 对应任务：T032（与 T062 同一个 PR，审核报告第 7 节步骤 2）。
2. 合同外新增：没有。只加了验证工具与证据文件，不涉及接口、表、命令、类型、枚举值。
3. 绕开规则向量：不涉及。
4. 界面令牌与文案：不涉及。
5. 为了通过改测试：没有。没有建空的测试目录或占位测试来让 G4–G9 变绿。
6. 顺手做任务外的事：没有。

## 遗留

没有测试的门禁由需要它们的任务建立入口，在那之前是 NOT_RUN，挡住列了它们的里程碑出关：

- G4（`npm run test:e2e`、`tests/e2e`）：M1 出关要它，第一个做界面的任务（T061、T037）建立。Firefox 与 WebKit 已装在虚拟机里。
- G5（`tests/evaluation`、`--run-live`）：真实模型评测，要人授权，只在 M7 要求。
- G7（`npm run test:quality`、`tests/performance`）：T030，M6 起要求。
- G8（`tests/operations`）：T021、T036，M6 起要求。
- G9（`scripts/audit_release.py`、独立审计）：T099，M7。
